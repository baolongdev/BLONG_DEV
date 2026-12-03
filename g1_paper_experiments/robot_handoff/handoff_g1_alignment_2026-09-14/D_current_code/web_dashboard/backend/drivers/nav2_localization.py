"""nav2_localization.py — localization-adapter health + recoverable restart.

The root cause found in the field (2026-08-29): node ``g1_localization_adapter``
inside the ``g1-nav-controller.service`` systemd unit occasionally wedges at
startup (a ``kFault`` "discontinuous map-to-odom correction" / stale
localization input) and never recovers on its own — the ``map -> odom`` TF it
publishes silently disappears while the SLAM odom/costmap topics stay healthy.
The dashboard's data-plane streams (nav2_dds.py) measure only those SLAM
topics, so the stall was invisible to /api/navigation/state until the operator
manually restarted the service.

This driver bridges that gap by re-running the packaged diagnostic
``g1_nav_doctor --json`` (nav2_admin.run_nav_doctor) in a background thread and
exposing, from its report:

  * ``adapter.ready`` / ``adapter.reason``  — g1_localization_adapter health
  * ``map_to_odom_ok`` — whether the "map→odom transform is unavailable or
    stale" blocker is ABSENT (the transform reliably appears/disappears with
    the adapter)
  * a derived ``adapter_stuck`` flag the dashboard uses to raise a recovery
    banner.

Like nav2_dds.py the probe is lazy (idle-start/stop, touch() keeps it alive)
and non-blocking on the read path: get_health() returns the last cached probe,
never spawns a subprocess. restart_service() is the only mutating path —
bounded, executed off the event loop, and it requires the operator's explicit
intent (the dashboard's recovery button).
"""

import os
import subprocess
import threading
import time

from . import nav2_admin
from .ros_env import get_ros_cli_env

# Node name confirmed live via `ros2 node list` (matches the C++ node's
# Node("g1_localization_adapter", ...) ctor arg).
LOCALIZATION_ADAPTER_NODE = "/g1_localization_adapter"
_COSTMAP_CLEAR_SERVICES = (
    "/local_costmap/clear_entirely_local_costmap",
    "/global_costmap/clear_entirely_global_costmap",
)
_PARAM_TIMEOUT_S = 5.0
_CLEAR_TIMEOUT_S = 5.0

# Probe cadence. The doctor spawns a ros2 subprocess (~2s cold start), so it
# must run on a long interval and serve cached data between probes. 6s gives
# the operator a sub-10s worst-case delay before a banner appears.
PROBE_INTERVAL_S = float(os.environ.get("NAV2_LOC_PROBE_S", "6"))
# Too-tired serialized probes sharing nav2_admin's admin lock.
PROBE_TIMEOUT_S = 12.0
# Stop the background thread after this long with no touch() client.
IDLE_STOP_S = 15.0

# The systemd unit that hosts g1_localization_adapter (plus the rest of the
# Nav2 stack). Restart target — pinned constant, never user input.
SERVICE_NAME = "g1-nav-controller.service"

_lock = threading.Lock()
_state = {
    # {adapter: {...}, map_to_odom_ok: bool, velocity_guard: {...},
    #  adapter_stuck: bool, available: bool, stale: bool, age_s: float|None,
    #  source_error: str|None}
}

_probe_ts = 0.0      # monotonic of the last COMPLETED probe
_start_ts = 0.0      # monotonic of when the thread started
_thread = None
_stop_event = threading.Event()
_last_touch = 0.0
_iface_configured = None


def _extract(report: dict) -> dict:
    """Turn a g1_nav_doctor report into the monitor's state dict."""
    safety = report.get("safety") or {}
    adapter = safety.get("localization_adapter") or {}
    vguard = safety.get("velocity_guard") or {}
    blockers = report.get("blockers") or []
    map_ok = not any("map→odom transform" in (b or "") for b in blockers)
    adapter_ready = bool(adapter.get("ready"))
    intentionally_disabled = (
        adapter.get("reason") == "map-to-odom publication is disabled")
    waiting_for_slam = adapter.get("reason") == "waiting for SLAM localization"
    return {
        "adapter": {
            "ready": adapter_ready,
            "reason": adapter.get("reason"),
            "age_s": adapter.get("age_s"),
        },
        "velocity_guard": {
            "ready": bool(vguard.get("ready")),
            "reason": vguard.get("reason"),
            "age_s": vguard.get("age_s"),
        },
        "map_to_odom_ok": map_ok,
        "intentionally_disabled": intentionally_disabled,
        # A stall is when the adapter itself reports unhealthy OR the map→odom
        # transform it is responsible for has vanished. Either is recoverable
        # only by restarting the unit.
        # Chưa có SLAM là trạng thái chờ hợp lệ (ví dụ vừa boot hoặc đang
        # tắt mapping), không phải adapter bị kẹt cần restart. Chỉ báo stuck
        # khi adapter đã có nguồn nhưng mất health/TF bất thường.
        "adapter_stuck": False if intentionally_disabled or waiting_for_slam else (
            not adapter_ready or not map_ok),
    }


def _probe():
    """Run the doctor once, blocking (off the event loop / bg thread).
    Never raises — always stores a result."""
    try:
        res = nav2_admin.run_nav_doctor(timeout_s=PROBE_TIMEOUT_S)
    except Exception as e:  # noqa: BLE001 — keep the monitor alive
        res = {"ok": False, "error": repr(e)}
    with _lock:
        global _probe_ts
        _probe_ts = time.monotonic()
        if not res.get("ok"):
            _state["available"] = False
            _state["stale"] = True
            _state["age_s"] = None
            _state["adapter_stuck"] = None
            _state["source_error"] = (res.get("error") or "doctor failed")
            _state["adapter"] = {}
            _state["velocity_guard"] = {}
            _state["map_to_odom_ok"] = None
            return
        report = res.get("report") or {}
        monitor = _extract(report)
        _state["available"] = True
        _state["stale"] = False
        _state["age_s"] = None
        _state["source_error"] = None
        _state.update(monitor)


def _runner(iface):
    # Probe immediately so a client never waits a full interval on first read.
    _probe()
    while not _stop_event.wait(PROBE_INTERVAL_S):
        if _stop_event.is_set():
            return
        with _lock:
            idle = time.monotonic() - _last_touch > IDLE_STOP_S
        if idle:
            print(f"[nav2_localization] idle {IDLE_STOP_S:.0f}s — dừng probe")
            return
        _probe()


def configure(iface=None):
    """Record the DDS iface for the child probe env (same trick as
    nav2_dds.configure). Called once at backend startup."""
    global _iface_configured
    _iface_configured = iface


def start(iface=None):
    global _thread, _last_touch, _start_ts
    if _thread is not None and _thread.is_alive():
        _last_touch = time.monotonic()
        return True
    _last_touch = time.monotonic()
    _start_ts = _last_touch
    _stop_event.clear()
    _thread = threading.Thread(
        target=_runner, args=(iface or _iface_configured,),
        daemon=True, name="nav2-localization",
    )
    _thread.start()
    return True


def stop():
    global _thread
    _stop_event.set()
    if _thread is not None and _thread is not threading.current_thread():
        _thread.join(timeout=2.0)
    _thread = None


def touch():
    global _last_touch
    _last_touch = time.monotonic()
    return start(_iface_configured)


def get_health():
    """Cached, non-blocking snapshot. If no probe has completed yet (thread
    just started or not running) report stale so the dashboard doesn't show a
    false green."""
    touch()
    with _lock:
        age = None
        if _probe_ts > 0:
            age = round(time.monotonic() - _probe_ts, 2)
        out = dict(_state)
        out["age_s"] = age
        # Probe thread stopped running but cache left behind from an earlier
        # run — surface as stale rather than silently fresh.
        if not (_thread is not None and _thread.is_alive()):
            out["stale"] = True
            out["adapter_stuck"] = out.get("adapter_stuck") or None
        return out


def probe_now():
    """Force a fresh doctor run (the recovery button calls this first so the
    operator sees a just-in-time reading, and tests use it to avoid threads)."""
    touch()
    _probe()
    return get_health()


def restart_service(timeout_s=30.0):
    """Blocking. Restart the Nav2 systemd unit, which re-initializes
    g1_localization_adapter from scratch (the confirmed fix).

    Requires a scoped passwordless sudo rule so the unprivileged backend can
    run exactly this one command — see deploy/install-nav-restart-sudoers.sh.
    Without it (or when sudo prompts), this returns a structured failure the
    dashboard surfaces to the operator.
    """
    cmd = ["sudo", "-n", "systemctl", "restart", SERVICE_NAME]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"restart timed out after {timeout_s}s",
                "timed_out": True, "returncode": None}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e), "timed_out": False,
                "returncode": None}
    err = (r.stderr or "").strip()
    if r.returncode != 0:
        return {"ok": False, "returncode": r.returncode,
                "error": err or f"systemctl restart failed (rc={r.returncode})",
                "permission_required": "sudo: a password is required" in err
                or "password" in err.lower(),
                "stdout": (r.stdout or "").strip()}
    return {"ok": True, "returncode": 0,
            "stdout": (r.stdout or "").strip(),
            "stderr": err}


def clear_costmaps(timeout_s: float = _CLEAR_TIMEOUT_S) -> dict:
    """Blocking. Wipe both rolling costmaps (nav2_msgs/srv/ClearEntireCostmap,
    empty request) so no cell marked before a map->odom change lingers
    mispositioned in the window — the two costmaps here are pure
    rolling_window obstacle_layer grids (no static/persistent map layer, see
    nav2.yaml), so a full clear is a cheap, safe reset: they repopulate from
    live sensor data within one update cycle."""
    env = get_ros_cli_env()
    failures = []
    for service in _COSTMAP_CLEAR_SERVICES:
        try:
            r = subprocess.run(
                ["ros2", "service", "call", service, "nav2_msgs/srv/ClearEntireCostmap", "{}"],
                env=env, capture_output=True, text=True, timeout=timeout_s,
            )
        except subprocess.TimeoutExpired:
            failures.append(f"{service}: timeout")
            continue
        if r.returncode != 0:
            failures.append(f"{service}: {(r.stderr or r.stdout).strip()}")
    if failures:
        return {"ok": False, "error": "; ".join(failures)}
    return {"ok": True}


def set_publish_tf(enabled: bool, timeout_s: float = _PARAM_TIMEOUT_S) -> dict:
    """Blocking. Manual on/off for g1_localization_adapter's map->odom TF
    publication (existing ``publish_tf`` parameter — see
    localization_adapter_node.cpp's publish_health(), which already reports
    a distinct "map-to-odom publication is disabled" health reason while
    off). Every operator toggle clears both rolling costmaps first: on disable
    the TF is still available while the clear services run; on enable this
    removes any cells accumulated against the previous correction. This never
    touches the dashboard occupancy map or its odometry origin.
    """
    env = get_ros_cli_env()
    cleared = clear_costmaps()
    # Costmap services chỉ tồn tại khi lifecycle đã active và có đủ TF map.
    # Sau restart hoặc lúc đang đổi map, chúng có thể timeout dù adapter vẫn
    # đổi publish_tf bình thường được. Không để một thao tác dọn rolling
    # window chặn nút map→odom; trả cảnh báo để UI biết lần clear bị bỏ qua.
    clear_warning = None
    if not cleared.get("ok"):
        clear_warning = f"không xoá được Nav2 costmap (bỏ qua): {cleared.get('error')}"
    try:
        r = subprocess.run(
            ["ros2", "param", "set", LOCALIZATION_ADAPTER_NODE, "publish_tf",
             "true" if enabled else "false"],
            env=env, capture_output=True, text=True, timeout=timeout_s,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "đặt tham số publish_tf quá thời gian"}
    if r.returncode != 0 or "successful" not in (r.stdout or "").lower():
        detail = (r.stderr or r.stdout).strip()
        return {"ok": False, "error": detail or "không đặt được publish_tf"}
    result = {"ok": True, "enabled": enabled}
    if clear_warning:
        result["warning"] = clear_warning
    return result
