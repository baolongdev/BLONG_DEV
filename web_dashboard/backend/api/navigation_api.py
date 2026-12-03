"""Nav2 dashboard API.

GET routes read cached DDS/admin state and never block on ROS calls. POST routes
run allow-listed ROS commands outside the event loop. Business rejections use
``{"ok": false}``; malformed request bodies use FastAPI validation errors.
"""

import asyncio
import base64
import json
import math
import os
import re
import secrets
import threading
import time

from fastapi import APIRouter, Query
from fastapi.responses import Response
from pydantic import BaseModel, field_validator

import config
from drivers import (
    audio_events, locomotion, managed_motion, nav2_admin, nav2_mode, nav2_dds,
    nav2_localization,
)

router = APIRouter(tags=["navigation"])
_COSTMAP_EPOCH = secrets.token_hex(8)

# ``make start`` opts into starting the robot's SLAM source at backend boot.
# Keep the default disabled for unit tests and for callers that import the API
# outside the production launcher; the Makefile supplies the explicit runtime
# policy.  Starting SLAM is not a motion command, but it does change the
# robot's mapping session, so it must remain an explicit deployment choice.
AUTO_START_MAPPING = os.environ.get("G1_NAV_AUTO_START_MAPPING", "0").strip().lower() in {
    "1", "true", "yes", "on",
}
_auto_mapping_lock = threading.Lock()
_auto_mapping_started = False
_auto_mapping_thread = None


# Shared regex atoms for the tolerant parsers below (`ros2 service call` prints
# a Python-repr-ish response line, not JSON/YAML).
_NUM = r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?"
_QUOTED = r"(?:'([^']*)'|\"([^\"]*)\")"


def _require_finite(value: float, name: str) -> float:
    """Reject non-finite coordinates before building ROS CLI arguments."""
    if not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number (got {value!r})")
    return value


# ─── Request bodies (Pydantic style copied from locomotion_api.py) ───


class GoalRequest(BaseModel):
    x: float
    y: float
    yaw: float
    frame_id: str
    auto_prepare: bool = False

    @field_validator("x", "y", "yaw")
    @classmethod
    def _finite(cls, v, info):
        return _require_finite(v, info.field_name)


class MapFilenameRequest(BaseModel):
    filename: str


class MapLoadRequest(MapFilenameRequest):
    """Load a map at a planar pose; the UI currently defaults to map origin."""

    x: float = 0.0
    y: float = 0.0
    yaw: float = 0.0

    @field_validator("x", "y", "yaw")
    @classmethod
    def _finite(cls, v, info):
        return _require_finite(v, info.field_name)


# ─── Admin helpers ───


async def _admin_call(service_key: str, yaml_request: str) -> dict:
    """Blocking nav2_admin call pushed off the event loop (Global Constraints).
    nav2_admin serializes internally and enforces its own timeout."""
    return await asyncio.to_thread(
        nav2_admin.run_service_call, service_key, yaml_request)


def _admin_response(res: dict) -> dict:
    """Ruling R1: upstream failure/timeout passes through as HTTP 200 +
    ok:false — never a 5xx, never an exception.

    ok:true requires BOTH the subprocess exiting 0 AND — when the response
    actually carries one — a `success=True` field; a robot-side rejection is
    a failure even though the CLI itself worked (see
    nav2_admin.parse_service_success)."""
    if res.get("ok"):
        stdout = res.get("stdout") or ""
        svc_ok, svc_msg = nav2_admin.parse_service_success(stdout)
        if svc_ok is False:
            return {
                "ok": False,
                # Surface the robot's OWN rejection reason, not a generic
                # "ros2 service call failed" (the CLI call didn't fail).
                "error": svc_msg or "robot rejected the request (success=False)",
                "stdout": stdout.strip()[-2000:],
                "timed_out": False,
                "returncode": res.get("returncode"),
            }
        return {
            "ok": True,
            "stdout": stdout.strip()[-2000:],
            "timed_out": False,
        }
    error = (res.get("stderr") or "").strip() or "ros2 service call failed"
    return {
        "ok": False,
        "error": error,
        "timed_out": bool(res.get("timed_out")),
        "returncode": res.get("returncode"),
    }


# ─── GET /state: background GetControlState poll + cache ───

# ROS CLI startup takes about 2.3 seconds on the target. Use a separate
# read-only lock and enough timeout headroom to keep control state responsive.
CONTROL_POLL_S = 3.0
CONTROL_CALL_TIMEOUT_S = 8.0
CONTROL_MAX_AGE_S = 15.0

# How long a fresh costmap ceases to be "recently seen". Mirrors the
# costmaps_seen test (<= 15.0) used in the lifecycle auto-start branch.
LIFECYCLE_COSTMAP_FRESH_S = 15.0
# Sustained duration (s) for which BOTH costmaps can be stale before we treat
# the Nav2 stack as having silently restarted. Active Nav2 costmaps publish
# continuously even with the robot idle, so a multi-second both-stale window is
# a strong "publishers died" signal (service restart / lifecycle inactive) —
# never a normal idle state. Once elapsed, the one-shot lifecycle latch is
# reset so the FSM==500 auto-start branch re-activates Nav2. Software-only
# (no motion), hence safe to do unattended. Configurable for field tuning.
LIFECYCLE_RESTART_STALE_S = float(os.environ.get("NAV2_LIFECYCLE_RESTART_STALE_S", "30"))
# Goal submission must not hold an HTTP request long enough for the browser to
# abort and then start a robot goal in the background. Nav2 lifecycle is owned
# by g1-nav-controller.service (autostart=true); this endpoint only waits for
# its already-published costmaps.
GOAL_PREPARE_TIMEOUT_S = float(os.environ.get("NAV2_GOAL_PREPARE_TIMEOUT_S", "4"))

# Mirror of READY_BRIDGE_STATES in frontend/.../nav2/Nav2ControllerPanel.jsx's
# canRun() — keep these two sets textually identical if either changes.
READY_BRIDGE_STATES = {"ready", "idle", "stopped", "stale_stopped", "active"}

_poll_stop = threading.Event()
_poll_thread = None
_poll_start_lock = threading.Lock()
_control_lock = threading.Lock()
_control_cache = None   # last successfully parsed GetControlState dict
_control_ts = 0.0       # monotonic of the last SUCCESSFUL parse (never a bare attempt)
_iface_configured = False  # R5: configure() exactly once

# One tolerant regex per field over ros2 CLI's Python-repr-ish response line,
# e.g. `response:\ng1_nav_interfaces.srv.GetControlState_Response(ready=True,
# armed=False, fsm_id=500, owner='ai', ...)`.
_CONTROL_FIELDS = (
    ("ready", re.compile(r"\bready\s*=\s*(True|False)\b"), "bool"),
    ("armed", re.compile(r"\barmed\s*=\s*(True|False)\b"), "bool"),
    ("fsm_id", re.compile(r"\bfsm_id\s*=\s*(" + _NUM + ")"), "int"),
    ("owner", re.compile(r"\bowner\s*=\s*" + _QUOTED), "str"),
    ("bridge_state", re.compile(r"\bbridge_state\s*=\s*" + _QUOTED), "str"),
    ("command_age_s", re.compile(r"\bcommand_age_s\s*=\s*(" + _NUM + ")"), "float"),
    ("last_rpc_code", re.compile(r"\blast_rpc_code\s*=\s*(" + _NUM + ")"), "int"),
    ("fault", re.compile(r"\bfault\s*=\s*" + _QUOTED), "str"),
)


def _parse_control_state(stdout: str):
    """Full pinned field set parsed → dict; ANY missing/unparseable field →
    None (caller keeps the previous cache instead of half-truths)."""
    text = stdout or ""
    out = {}
    for name, pattern, kind in _CONTROL_FIELDS:
        m = pattern.search(text)
        if m is None:
            return None
        raw = next((g for g in m.groups() if g is not None), "")
        try:
            if kind == "bool":
                out[name] = raw == "True"
            elif kind == "int":
                out[name] = int(float(raw))
            elif kind == "float":
                out[name] = float(raw)
            else:
                out[name] = raw
        except ValueError:
            return None
    return out


_lifecycle_auto_started = False  # see the FSM==500 auto-trigger note below
# ── Lifecycle "silent restart" watchdog ──
# The one-shot _lifecycle_auto_started latch above is reset only when the robot
# LEAVES FSM 500. If g1-nav-controller.service restarts while the robot stays at
# FSM 500 (confirmed in the field 2026-08-29: a service restart returns Nav2
# lifecycle to INACTIVE with autostart:=false), the costmap publishers die but
# the latch never re-fires → costmaps go stale forever → frozen map. These two
# watch only that scenario:
#   _lifecycle_saw_active   — True once we've ever seen both costmaps fresh at
#                             FSM 500 (proves the lifecycle was really activated
#                             in this backend epoch; a fresh backend starts False).
#   _costmaps_stale_since   — monotonic when the current both-stale episode
#                             began (None = not in one). Once this exceeds
#                             LIFECYCLE_RESTART_STALE_S we reset the latch so the
#                             startup branch re-activates Nav2, then re-arm.
_lifecycle_saw_active = False
_costmaps_stale_since = None
_lifecycle_restart_armed = True
# See the FSM==500 auto-clear note below — same latch-once-per-transition
# shape as _lifecycle_auto_started, for stop_latched instead of lifecycle.
_stop_latch_auto_cleared = False
# Set by api_navigation_disarm(), cleared only by api_navigation_arm() — an
# explicit operator choice, NOT reset on FSM leaving/re-entering 500 (unlike
# the two latches above, whose job is "once per 500-entry"). Without this,
# _poll_once()'s auto-arm branch below re-armed unconditionally on the very
# next poll tick (~3s) any time FSM==500 and not stop_latched, making Disarm
# a no-op during normal operation — found in this session's flow audit.
_operator_disarmed = False
# Robot-side rejection message from the background stop_latched auto-clear
# below (e.g. PrepareLocomotion's own "robot NOT ready for locomotion:
# currently FSM 1 (soft/lying/damping)..." — see robot_interface_node.cpp).
# None once cleared or once the robot leaves stop_latched. Surfaced via
# GET /api/navigation/state so the dashboard can toast it — this auto-retry
# runs unattended every poll tick with no operator click to read a response
# from, so without this the rejection reason was silently discarded.
_stop_latch_notice = None


def _poll_once():
    try:
        res = nav2_admin.run_service_call(
            "get_control_state", "{}", timeout_s=CONTROL_CALL_TIMEOUT_S)
    except Exception as e:
        res = {"ok": False, "stdout": "", "stderr": repr(e),
               "timed_out": False, "returncode": None}
    # Parse failure or non-ok result → keep the previous cached dict but do NOT
    # stamp: null is served once the last SUCCESS ages past CONTROL_MAX_AGE_S.
    parsed = _parse_control_state(res.get("stdout") or "") if res.get("ok") else None
    global _control_cache, _control_ts, _lifecycle_auto_started, _stop_latch_auto_cleared
    global _stop_latch_notice, _lifecycle_saw_active, _costmaps_stale_since
    global _lifecycle_restart_armed
    with _control_lock:
        # Failed polls must not refresh the cache age.
        if parsed is not None:
            _control_cache = parsed
            _control_ts = time.monotonic()

    # Mapping is manual. A transient pose gap must never call StartMapping:
    # Unitree begins a new mapping session at its origin, which silently rebases
    # a map that may already have been in use for hours. Only the explicit
    # /start_mapping and /stop_mapping endpoints may change SLAM state.

    # Entering FSM 500 starts the Nav2 software lifecycle once. Leaving the
    # state resets the trigger for the next transition.
    if parsed is not None and parsed.get("fsm_id") == 500:
        # Shared costmap-freshness read for both the normal auto-start branch
        # below and the "silent restart" watchdog that follows.
        health = nav2_dds.get_navigation_health()
        costmaps_fresh = all(
            (health.get(name) or {}).get("age_s") is not None
            and (health.get(name) or {}).get("age_s") <= LIFECYCLE_COSTMAP_FRESH_S
            for name in ("global_costmap", "local_costmap")
        )
        # Observe lifecycle freshness only.  The systemd Nav2 service is the
        # single owner of lifecycle transitions; the dashboard poller must
        # never call startup/restart after a transient DDS or ROS2 read gap.
        # The old watchdog reset a latch and made the next poll race the
        # lifecycle manager, producing "No transition ... active" errors.
        if costmaps_fresh:
            _lifecycle_saw_active = True
            _costmaps_stale_since = None
            _lifecycle_restart_armed = True

        # Entering FSM 500 must not start Nav2's lifecycle or SLAM implicitly.
        # Map/lifecycle activation is an explicit operator action; otherwise a
        # Walk transition could unexpectedly publish a new map origin. We only
        # observe already-running costmaps here.
        if costmaps_fresh:
            _lifecycle_auto_started = True
        # Localization recovery is manual. Restarting the complete Nav2 unit
        # rebuilds map->odom and can visibly reset/rebase the robot pose, so the
        # background poll must never do it. The explicit, confirmed
        # /restart_localization endpoint remains available to the operator.
        # bridge_state==stop_latched at FSM 500 is exactly the case
        # api_navigation_clear_stop_latch() already allows (PrepareLocomotion
        # sends no FSM transition here, only drops the latch) — so the
        # operator no longer has to click "Xoá chốt dừng" by hand every time
        # a Nav2/robot_interface restart re-latches it under an already-500
        # FSM. Latched once per stop_latched episode so a REAL stop_latched
        # (something tripped safety) doesn't get silently spammed-cleared
        # every poll if PrepareLocomotion itself is failing for another reason.
        if parsed.get("bridge_state") == "stop_latched":
            if not _stop_latch_auto_cleared:
                clear_result = nav2_admin.run_service_call(
                    "prepare_locomotion", "{}")
                # A CLI/DDS-level failure (timeout, process error) is not a
                # completed clear — keep retrying next tick, same as before.
                if clear_result.get("ok"):
                    # The CLI ran, but PrepareLocomotion itself reports
                    # success=False when the robot is not actually in
                    # Locomotion yet (soft/lying/damping) — see
                    # robot_interface_node.cpp's prepare_locomotion(). That is
                    # NOT a completed clear either: retry next tick, but this
                    # time surface the robot's own reason to the dashboard
                    # instead of silently spinning forever.
                    svc_ok, svc_msg = nav2_admin.parse_service_success(
                        clear_result.get("stdout") or "")
                    _stop_latch_auto_cleared = svc_ok is not False
                    _stop_latch_notice = None if svc_ok is not False else \
                        (svc_msg or "robot rejected the stop-latch clear request")
                else:
                    _stop_latch_auto_cleared = False
        else:
            _stop_latch_auto_cleared = False
            _stop_latch_notice = None
            # Watchdog state is tied to the robot's current FSM==500 episode;
            # leaving 500 clears it so a later re-entry starts from a clean
            # slate (backend injected/synthetic FSM is handled by the enclosing
            # `parsed is not None` guard).
            _lifecycle_saw_active = False
            _costmaps_stale_since = None
            _lifecycle_restart_armed = True
            # Same "one click the operator shouldn't have to repeat after every
            # restart" idea as the two auto-triggers above — Arm only flips an
            # in-process dashboard flag (see api_navigation_arm: no RPC, no
            # motion), so it is safe to do here unconditionally once the latch
            # is actually clear. nav2_mode.is_active() is itself the
            # idempotency check for the "already armed" case — but an
            # explicit Disarm must NOT be overridden by this auto-arm on the
            # next poll tick, hence the _operator_disarmed check.
            if not nav2_mode.is_active() and not _operator_disarmed:
                locomotion.stop_follow()
                nav2_mode.set_active(True)
    elif parsed is not None:
        _lifecycle_auto_started = False
        _stop_latch_auto_cleared = False
        _stop_latch_notice = None


def _poll_loop():
    # Sleep FIRST: a freshly started thread must not fire an admin RPC during
    # the request that started it (keeps first GET side-effect-free for tests).
    while not _poll_stop.wait(CONTROL_POLL_S):
        _poll_once()


def _ensure_background_started():
    """Lazy startup on the first DDS-backed GET (Ruling R5): hand nav2_dds the
    UP interface ONCE (idempotent), then start the poll thread. Never runs at
    import time — TestClient imports must not spawn threads. Never raises."""
    global _poll_thread, _iface_configured
    with _poll_start_lock:
        if _poll_thread is not None and _poll_thread.is_alive():
            return
        if not _iface_configured:
            _iface_configured = True
            try:
                iface, _note = config.resolve_iface(None)
                nav2_dds.configure(iface)
                nav2_localization.configure(iface)
            except Exception as e:
                print(f"[navigation_api] nav2_dds iface configure skipped: {e!r}")
        _poll_stop.clear()
        t = threading.Thread(target=_poll_loop, daemon=True,
                             name="nav2-control-poll")
        _poll_thread = t
        t.start()


def start_background() -> None:
    """Start Nav2 state/lifecycle synchronization in the real backend.

    Routes still call the idempotent lazy initializer, but server.py invokes
    this during process startup so navigation readiness no longer depends on
    whether the operator happened to open the Nav2 panel first.
    """
    _ensure_background_started()


def start_mapping_on_boot() -> bool:
    """Schedule one guarded SLAM start for the production dashboard startup.

    Nav2's lifecycle autostart only activates Nav2 nodes; it does not start
    Unitree SLAM or create the ``map -> odom`` transform.  Without that
    transform the global costmap cannot publish, even while the local
    costmap is healthy.  This worker waits for the ROS service endpoint and
    then starts mapping exactly once, unless live global costmap/pose data is
    already present.

    The function is deliberately opt-in through ``G1_NAV_AUTO_START_MAPPING``
    and is idempotent, so frontend polling or a repeated lifespan hook cannot
    create duplicate SLAM sessions.
    """
    global _auto_mapping_started, _auto_mapping_thread
    if not AUTO_START_MAPPING:
        return False
    with _auto_mapping_lock:
        if _auto_mapping_started:
            return False
        _auto_mapping_started = True

        def worker():
            # Give systemd/Nav2 and the robot interface time to expose the
            # allow-listed service after the backend starts.
            deadline = time.monotonic() + 30.0
            while time.monotonic() < deadline:
                try:
                    health = nav2_dds.get_navigation_health()
                    global_ready = (health.get("global_costmap") or {}).get("available")
                    pose_ready = (health.get("pose") or {}).get("available")
                    if global_ready and pose_ready:
                        print("[nav2] global costmap already ready; skip auto mapping")
                        return
                except Exception as exc:  # keep startup non-fatal
                    print(f"[nav2] auto mapping health probe failed: {exc}")

                result = nav2_admin.run_service_call("start_mapping", "{}", timeout_s=5.0)
                if result.get("ok"):
                    svc_ok, svc_msg = nav2_admin.parse_service_success(result.get("stdout") or "")
                    if svc_ok is not False:
                        print("[nav2] auto-started SLAM mapping at backend boot")
                        return
                    print(f"[nav2] robot rejected auto mapping: {svc_msg or 'unknown reason'}")
                else:
                    print(f"[nav2] waiting for start_mapping service: {result.get('stderr') or 'unavailable'}")
                time.sleep(3.0)
            print("[nav2] auto mapping did not become ready within 30s")

        _auto_mapping_thread = threading.Thread(
            target=worker, daemon=True, name="nav2-auto-mapping",
        )
        _auto_mapping_thread.start()
    return True


def _stop_poll_for_tests():
    """Test helper: stop the poll thread and reset every module cache so tests
    neither leak into each other nor leave lingering threads behind."""
    global _poll_thread, _control_cache, _control_ts, _iface_configured
    global _lifecycle_auto_started, _stop_latch_auto_cleared, _operator_disarmed
    global _stop_latch_notice
    global _auto_mapping_started, _auto_mapping_thread
    with _poll_start_lock:
        _poll_stop.set()
        t = _poll_thread
        _poll_thread = None
        _iface_configured = False
    if t is not None and t.is_alive() and t is not threading.current_thread():
        t.join(timeout=5.0)
    with _control_lock:
        _control_cache = None
        _control_ts = 0.0
    _lifecycle_auto_started = False
    _stop_latch_auto_cleared = False
    _operator_disarmed = False
    _stop_latch_notice = None
    _auto_mapping_started = False
    _auto_mapping_thread = None
    _reset_goal_state_for_tests()


def _serve_control_state():
    """Cache read ONLY — this is what keeps GET /state non-blocking."""
    with _control_lock:
        cached, ts = _control_cache, _control_ts
    if cached is None or (time.monotonic() - ts) > CONTROL_MAX_AGE_S:
        return None
    return dict(cached)


# ─── Managed goal state ───

GOAL_TIMEOUT_S = 300.0
# A terminal goal.state (aborted/failed/blocked/rejected/timed_out/cancelled/
# succeeded) otherwise stays displayed indefinitely — navigationSummary.js
# deliberately keeps error tones sticky until a new goal or manual clear, but
# with no elapsed-time cue an old event reads identically to a live one (a
# real incident this session: a collision-abort from ~14 minutes earlier was
# still shown as the current block). Decay it back to "idle" server-side
# after this many seconds so every client benefits, not just one UI fix.
GOAL_STALE_TERMINAL_S = 60.0
_goal_lock = threading.Lock()
_goal_sequence = 0
_goal_state = {"state": "idle", "active": False}
_goal_cancel_event = None


def _build_goal_yaml(x: float, y: float, yaw: float) -> str:
    # frame_id is hardcoded "map" because the handler rejects anything else;
    # planar geometry: yaw → quaternion z=sin(yaw/2), w=cos(yaw/2) (geometry,
    # not velocity math). repr() keeps floats round-trippable.
    qz = math.sin(yaw / 2.0)
    qw = math.cos(yaw / 2.0)
    return (
        "{pose: {header: {frame_id: map}, pose: {position: {x: "
        + repr(float(x)) + ", y: " + repr(float(y)) + ", z: 0.0}, "
        "orientation: {x: 0.0, y: 0.0, z: " + repr(qz)
        + ", w: " + repr(qw) + "}}}}"
    )


def _goal_snapshot() -> dict:
    global _goal_state
    with _goal_lock:
        terminal_at = _goal_state.get("_terminal_at")
        if (terminal_at is not None
                and time.monotonic() - terminal_at > GOAL_STALE_TERMINAL_S):
            _goal_state = {"state": "idle", "active": False}
        out = dict(_goal_state)
    started = out.pop("_started", None)
    out.pop("_terminal_at", None)
    if started is not None:
        out["elapsed_s"] = round(max(0.0, time.monotonic() - started), 1)
    return out


def _reset_goal_state_for_tests() -> None:
    global _goal_sequence, _goal_state, _goal_cancel_event
    with _goal_lock:
        _goal_sequence = 0
        _goal_state = {"state": "idle", "active": False}
        _goal_cancel_event = None


def _apply_goal_event(goal_id: int, event: dict) -> None:
    name = event.get("event")
    audio_event = None
    state_map = {
        "ready": "sending", "accepted": "navigating", "blocked": "blocked",
        "rejected": "rejected", "error": "failed", "canceled": "cancelled",
        "timeout": "timed_out",
    }
    with _goal_lock:
        if _goal_state.get("id") != goal_id:
            return
        previous_state = _goal_state.get("state")
        _goal_state["last_event"] = name
        if name == "feedback":
            _goal_state["distance_remaining"] = event.get("distance_remaining")
            _goal_state["recoveries"] = event.get("recoveries")
        elif name == "result":
            _goal_state["state"] = "succeeded" if event.get("success") else "aborted"
            _goal_state["active"] = False
            _goal_state["result_status"] = event.get("status")
            _goal_state["_terminal_at"] = time.monotonic()
        elif name in state_map:
            _goal_state["state"] = state_map[name]
            _goal_state["active"] = state_map[name] in {"sending", "navigating"}
            if not _goal_state["active"]:
                _goal_state["_terminal_at"] = time.monotonic()
        if event.get("message"):
            _goal_state["message"] = event["message"]
        if name == "accepted" and previous_state != "navigating":
            audio_event = "navigationStarted"
        elif name == "result" and event.get("success") and previous_state != "succeeded":
            audio_event = "destinationReached"
    if audio_event:
        audio_events.emit(audio_event)


def _managed_goal_worker(goal_id: int, x: float, y: float, yaw: float,
                         cancel_event: threading.Event) -> None:
    try:
        result = managed_motion.run_nav_goal(
            x, y, yaw, GOAL_TIMEOUT_S, stop_event=cancel_event,
            event_callback=lambda e: _apply_goal_event(goal_id, e),
            require_ready=True,
        )
    except Exception as error:
        # A daemon worker must never leave the operator-facing state latched at
        # queued merely because process creation or an observer unexpectedly
        # raised. Keep this final guard even though managed_motion also returns
        # structured launch failures.
        result = {"ok": False, "error": f"navigation worker failed: {error}"}
    with _goal_lock:
        if _goal_state.get("id") != goal_id:
            return
        if _goal_state.get("active") or _goal_state.get("state") in {"queued", "sending"}:
            _goal_state["state"] = "failed"
            _goal_state["active"] = False
            _goal_state["message"] = result.get("error", "navigation helper exited")
            _goal_state["_terminal_at"] = time.monotonic()


def _start_managed_goal(x: float, y: float, yaw: float) -> dict:
    global _goal_sequence, _goal_state, _goal_cancel_event
    with _goal_lock:
        if _goal_state.get("active"):
            return {"ok": False, "error": "a navigation goal is already active"}
        _goal_sequence += 1
        goal_id = _goal_sequence
        cancel_event = threading.Event()
        _goal_cancel_event = cancel_event
        _goal_state = {
            "id": goal_id, "state": "queued", "active": True,
            "target": {"x": float(x), "y": float(y), "yaw": float(yaw)},
            "_started": time.monotonic(),
        }
    audio_events.emit("planningRoute")
    threading.Thread(
        target=_managed_goal_worker, args=(goal_id, x, y, yaw, cancel_event), daemon=True,
        name=f"nav2-managed-goal-{goal_id}",
    ).start()
    return {"ok": True, "queued": True, "goal": _goal_snapshot()}


async def _prepare_navigation_for_goal() -> dict:
    """Wait briefly for the already-running Nav2 data plane, without side effects.

    Do not invoke ``start_mapping`` or lifecycle ``startup`` here.  Both are
    independent operations and the latter returns an "already active" error
    when the systemd Nav2 service is already active. More importantly, a slow
    preparation request can outlive a browser cancellation and dispatch a goal
    after the operator believes it was cancelled.
    """
    loc = nav2_localization.get_health()
    streams = nav2_dds.get_navigation_health()
    costmaps_ready = all((streams.get(name) or {}).get("available")
                         for name in ("global_costmap", "local_costmap"))
    adapter = loc.get("adapter") or {}
    if adapter.get("ready") and loc.get("map_to_odom_ok") \
            and (loc.get("velocity_guard") or {}).get("ready") and costmaps_ready:
        return {"ok": True, "prepared": False}
    if loc.get("adapter_stuck"):
        return {"ok": False, "stage": "localization",
                "error": "localization adapter is unhealthy; recover localization before sending a goal"}

    deadline = time.monotonic() + GOAL_PREPARE_TIMEOUT_S
    while time.monotonic() < deadline:
        loc = nav2_localization.get_health()
        streams = nav2_dds.get_navigation_health()
        costmaps_ready = all((streams.get(name) or {}).get("available")
                             for name in ("global_costmap", "local_costmap"))
        adapter = loc.get("adapter") or {}
        velocity = loc.get("velocity_guard") or {}
        if adapter.get("ready") and loc.get("map_to_odom_ok") \
                and velocity.get("ready") and costmaps_ready:
            return {"ok": True, "prepared": True}
        await asyncio.sleep(0.5)
    reason = adapter.get("reason") or velocity.get("reason") \
        or "Nav2 costmap/localization is not ready"
    return {"ok": False, "stage": "navigation_ready", "error": reason}


def _cancel_managed_goal() -> dict:
    with _goal_lock:
        active = bool(_goal_state.get("active"))
        cancel_event = _goal_cancel_event
        if active:
            _goal_state["state"] = "cancelling"
    if cancel_event is not None:
        cancel_event.set()
    result = managed_motion.cancel_nav_goal()
    # The event covers cancellation before the map worker spawns ROS. Calling
    # cancel_nav_goal unconditionally also reaches an alignment-owned Nav2 goal,
    # which is deliberately absent from this endpoint's map-goal state.
    if active:
        result["cancel_requested"] = True
    return result


# ─── Filename rule (Ruling R2) ───


def _reject_filename(name: str):
    """None when acceptable; else a user-facing reason. Bare basenames only."""
    if not name:
        return "filename required"
    if os.path.basename(name) != name or ".." in name:
        return (f"filename must be a bare basename without path separators "
                f"or '..': {name!r}")
    return None


# ─── Routes ───

# Streams that are supposed to publish CONTINUOUSLY regardless of goal state —
# the only ones whose staleness is a safety signal. /plan is deliberately NOT
# here: see api_navigation_state().
SAFETY_STREAMS = ("global_costmap", "local_costmap", "pose")


@router.get("/api/navigation/state")
async def api_navigation_state():
    _ensure_background_started()
    streams = nav2_dds.get_navigation_health()
    global_costmap = streams.get("global_costmap") or {}
    local_costmap = streams.get("local_costmap") or {}
    pose = streams.get("pose") or {}
    costmaps_available = bool(global_costmap.get("available")) and \
        bool(local_costmap.get("available"))
    localization_fresh = bool(pose.get("available"))
    # A stale /plan is normal while idle, so only continuously published
    # streams contribute to navigation health.
    any_stale = any(bool((streams.get(k) or {}).get("stale"))
                    for k in SAFETY_STREAMS)
    return {
        "nav2_mode_active": nav2_mode.is_active(),
        # Compatibility alias derived from costmap availability.
        "lifecycle_active": costmaps_available,
        "costmaps_available": costmaps_available,
        "localization_fresh": localization_fresh,
        # Localization-adapter + map→odom TF health, from the background
        # g1_nav_doctor probe (nav2_localization.py). The data-plane
        # `localization_fresh` above only measures the SLAM odom/costmap
        # topics, which stay healthy while g1_localization_adapter is wedged —
        # this field is the one that actually catches a lost map→odom TF.
        "localization": nav2_localization.get_health(),
        "safety_healthy": not any_stale,
        "navigation_data_fresh": not any_stale,
        "control_state": _serve_control_state(),
        "goal": _goal_snapshot(),
        "motion": managed_motion.status(),
        "streams": streams,
        # Robot's own rejection reason from the background stop_latched
        # auto-clear (e.g. "robot NOT ready for locomotion: currently FSM 1
        # (soft/lying/damping)...") — None once cleared/not applicable. See
        # _stop_latch_notice above for why this needs to be pushed here
        # instead of only returned from a button click's response body.
        "stop_latch_notice": _stop_latch_notice,
    }


@router.post("/api/navigation/goal")
async def api_navigation_goal(req: GoalRequest):
    _ensure_background_started()
    if req.frame_id != "map":
        return {"ok": False,
                "error": (f"unsupported frame_id {req.frame_id!r} — "
                          "NavigateToPose goals require frame_id='map'")}
    if not nav2_mode.is_active():
        return {"ok": False,
                "error": "nav2 mode is inactive — enable Nav2 before sending goals"}
    control_state = _serve_control_state()
    if control_state is None or not control_state.get("ready"):
        return {"ok": False,
                "error": "robot is not reported ready — /arm may still be completing or may have failed; check /api/navigation/state"}
    if control_state.get("fsm_id") != 500 or control_state.get("owner") != "ai" \
            or control_state.get("fault"):
        return {"ok": False, "error": "robot control contract is not ready for navigation"}
    # Mirror the frontend's canRun()/READY_BRIDGE_STATES gate (Nav2ControllerPanel.jsx)
    # — that panel's Send-goal button is disabled outside this same set, but until
    # this check existed the backend accepted a goal even while bridge_state was
    # e.g. "stop_latched" if a client bypassed the UI's disabled button (stale
    # render, or any other caller hitting this endpoint directly).
    if control_state.get("bridge_state") not in READY_BRIDGE_STATES:
        return {"ok": False,
                "error": f"bridge_state={control_state.get('bridge_state')!r} is not "
                         "ready to accept a goal"}
    if req.auto_prepare:
        prepared = await _prepare_navigation_for_goal()
        if not prepared.get("ok"):
            return prepared
    return _start_managed_goal(req.x, req.y, req.yaw)


@router.delete("/api/navigation/goal")
async def api_navigation_goal_cancel():
    result = await asyncio.to_thread(_cancel_managed_goal)
    result["goal"] = _goal_snapshot()
    return result


class LifecycleRequest(BaseModel):
    command: str


class LocalizationTfRequest(BaseModel):
    enabled: bool


@router.post("/api/navigation/lifecycle")
async def api_navigation_lifecycle(req: LifecycleRequest):
    """Control Nav2 software lifecycle without changing the robot FSM."""
    if req.command not in nav2_admin.LIFECYCLE_COMMANDS:
        return {"ok": False, "error":
                f"'{req.command}' not a known lifecycle command "
                f"(know: {sorted(nav2_admin.LIFECYCLE_COMMANDS)})"}
    result = await asyncio.to_thread(nav2_admin.run_lifecycle_command, req.command)
    return _admin_response(result)


@router.post("/api/navigation/stop")
async def api_navigation_stop():
    # Cancel the action first so clearing the robot's stop latch cannot revive
    # an old destination. StopMotion remains the independent fail-safe zero.
    cancel = await asyncio.to_thread(_cancel_managed_goal)
    out = _admin_response(await _admin_call("stop_motion", "{}"))
    out["goal_cancel"] = cancel
    out["goal"] = _goal_snapshot()
    return out


@router.post("/api/navigation/start_mapping")
async def api_navigation_start_mapping():
    return _admin_response(await _admin_call("start_mapping", "{}"))


@router.post("/api/navigation/stop_mapping")
async def api_navigation_stop_mapping():
    return _admin_response(await _admin_call("close_slam", "{}"))


@router.post("/api/navigation/arm")
async def api_navigation_arm():
    global _operator_disarmed
    _ensure_background_started()
    # Stop every legacy follower before transferring ownership to Nav2. The
    # join may block, so keep it off the event loop.
    await asyncio.to_thread(locomotion.stop_follow)
    # Arming only changes dashboard ownership; FSM changes stay in the sidebar.
    mode_res = nav2_mode.set_active(True)  # in-process flag only, no RPC
    _operator_disarmed = False  # explicit re-arm — poll-loop auto-arm may resume
    return {"ok": True, "mode_activated": bool(mode_res.get("ok")),
            "nav2_mode_active": bool(mode_res.get("active"))}


@router.post("/api/navigation/prepare_locomotion")
async def api_navigation_prepare_locomotion():
    """Prepare the velocity bridge only when the robot is already in Walk.

    At FSM 500 ``PrepareLocomotion`` has an empty FSM transition plan; it only
    revalidates ownership/control state and clears the velocity stop latch.
    Other FSM values remain pinned to the dedicated FSM sidebar so this route
    can never stand up or otherwise transition the robot implicitly.
    """
    cached = _serve_control_state()
    fsm_id = cached.get("fsm_id") if cached else None
    if fsm_id != 500:
        return {"ok": False,
                "error": (
                    f"Refusing preparation: FSM is "
                    f"{fsm_id if fsm_id is not None else 'unknown'}, not 500. "
                    "Bring the robot to Walk (FSM 500) via the FSM sidebar first."
                )}
    return _admin_response(await _admin_call("prepare_locomotion", "{}"))


@router.post("/api/navigation/clear_stop_latch")
async def api_navigation_clear_stop_latch():
    """Clear ``stop_latched`` only when the cached FSM is already 500.

    PrepareLocomotion clears the latch and has an empty FSM plan when the
    current state is 500. Reject every other state to avoid an implicit FSM
    transition outside the sidebar.
    """
    cached = _serve_control_state()
    fsm_id = cached.get("fsm_id") if cached else None
    if fsm_id != 500:
        return {"ok": False,
                "error": (
                    f"Refusing: FSM is {fsm_id if fsm_id is not None else 'unknown'}, "
                    "not 500 — clearing the latch here would send a real FSM "
                    "transition, which is pinned to the FSM sidebar panel. Bring "
                    "the robot to Walk (FSM 500) via the FSM sidebar first."
                )}
    return _admin_response(await _admin_call("prepare_locomotion", "{}"))


@router.post("/api/navigation/disarm")
async def api_navigation_disarm():
    global _operator_disarmed
    cancel_res = await asyncio.to_thread(_cancel_managed_goal)
    stop_res = await _admin_call("stop_motion", "{}")
    mode_res = nav2_mode.set_active(False)  # in-process flag, non-blocking
    _operator_disarmed = True  # withstand the poll loop's auto-arm until re-Armed
    out = _admin_response(stop_res)
    out["mode_deactivated"] = bool(mode_res.get("ok"))
    out["nav2_mode_active"] = bool(mode_res.get("active"))
    out["goal_cancel"] = cancel_res
    return out


@router.post("/api/navigation/maps/save")
async def api_navigation_maps_save(req: MapFilenameRequest):
    rejected = _reject_filename(req.filename)
    if rejected:
        return {"ok": False, "error": rejected}
    # VERIFIED against g1_nav_interfaces/srv/SaveMap.srv: the request field is
    # `string filename`. It was "map_filename" here on an unverified guess,
    # which made every save fail on the robot side.
    yaml_req = json.dumps({"filename": req.filename})
    return _admin_response(await _admin_call("save_map", yaml_req))


@router.post("/api/navigation/maps/load")
async def api_navigation_maps_load(req: MapLoadRequest):
    rejected = _reject_filename(req.filename)
    if rejected:
        return {"ok": False, "error": rejected}
    # VERIFIED against g1_nav_interfaces/srv/LoadMap.srv: `string filename` +
    # `geometry_msgs/Pose initial_pose` (both required; the old payload sent
    # neither field correctly). Same planar yaw→quaternion convention as
    # _build_goal_yaml(): z=sin(yaw/2), w=cos(yaw/2).
    #
    # initial_pose defaults to the identity/origin pose because there is NO
    # "pick the initial pose on the map" UI yet — a documented, deliberate v1
    # limitation, see MapLoadRequest's docstring.
    yaml_req = json.dumps({
        "filename": req.filename,
        "initial_pose": {
            "position": {"x": float(req.x), "y": float(req.y), "z": 0.0},
            "orientation": {
                "x": 0.0, "y": 0.0,
                "z": math.sin(float(req.yaw) / 2.0),
                "w": math.cos(float(req.yaw) / 2.0),
            },
        },
    })
    return _admin_response(await _admin_call("load_map", yaml_req))


@router.get("/api/navigation/map")
async def api_navigation_map(since: str | None = Query(default=None)):
    """Return the Nav2 costmap used for read-only display and goal selection.

    ``occupancy_2d`` is intentionally not a fallback here.  It is an odom/world
    frame accumulation used by legacy/manual planning paths, and mixing it into
    the Nav2 map view would make a displayed goal use the wrong frame.  A goal
    may only be selected from a current Nav2 costmap and is still submitted
    separately after the operator confirmation and backend readiness checks.
    """
    _ensure_background_started()
    costmap = nav2_dds.get_global_costmap()
    if costmap is None:
        return {
            "ok": False,
            "error": "Nav2 costmap unavailable",
            "map_source": "nav2_costmap",
        }
    out = dict(costmap)
    source = "nav2_costmap"
    if out.get("stale"):
        return {
            "ok": False,
            "error": "Nav2 costmap is stale",
            "map_source": source,
        }
    out["map_source"] = source
    raw_version = out.get("version")
    if raw_version is None:
        raw_version = 0
    # Include a process epoch so a browser holding a version from before a
    # backend restart cannot receive a false 204 when the DDS counter resets.
    version = f"{_COSTMAP_EPOCH}:{source}:{raw_version}"
    if since is not None and since == version:
        return Response(status_code=204, headers={"X-Map-Version": version})
    out["version"] = version
    out["data"] = base64.b64encode(bytes(out.get("data") or b"")).decode("ascii")
    return out


@router.get("/api/navigation/pose")
async def api_navigation_pose():
    _ensure_background_started()
    pose = nav2_dds.get_robot_pose()
    if pose is None:
        return {"ok": False, "error": "pose unavailable"}
    return pose


@router.get("/api/navigation/plan")
async def api_navigation_plan():
    _ensure_background_started()
    plan = nav2_dds.get_plan()
    if plan is None:
        return {"ok": False, "error": "plan unavailable"}
    return plan


@router.get("/api/navigation/health")
async def api_navigation_health():
    _ensure_background_started()
    return nav2_dds.get_navigation_health()


@router.post("/api/navigation/diagnose")
async def api_navigation_diagnose():
    """Explicit read-only deep diagnosis; never called by periodic polling."""
    return await asyncio.to_thread(nav2_admin.run_nav_doctor)


@router.post("/api/navigation/restart_localization")
async def api_navigation_restart_localization():
    """Operator-invoked recovery for a wedged ``g1_localization_adapter``.

    This is THE fix for the "map → odom TF silently lost while SLAM topics stay
    healthy" stall: restarting the Nav2 systemd unit re-initializes the adapter
    from scratch (confirmed in the field 2026-08-29). The button is deliberately
    manual (safety-relevant, and only meaningful when Nav2 is being used), and
    the frontend doubles as an explicit confirmation gate before calling.

    Blocking systemd call runs off the event loop. After the restart, forces a
    fresh adapter probe so the response reflects the new state, and returns it
    as ``localization`` for the dashboard to render immediately.
    """
    _ensure_background_started()
    if not nav2_mode.is_active():
        return {"ok": False,
                "error": "Nav2 mode is inactive — enable Nav2 before recovering localization"}
    result = await asyncio.to_thread(nav2_localization.restart_service)
    # Always re-probe on the way out: on success the adapter just restarted;
    # on failure it shows the current (stuck) reading for the banner.
    result["localization"] = await asyncio.to_thread(nav2_localization.probe_now)
    return result


@router.post("/api/navigation/localization/publish_tf")
async def api_navigation_localization_publish_tf(req: LocalizationTfRequest):
    """Manual on/off for map->odom publication (operator request 2026-08-29:
    a soft pause/resume, distinct from restart_localization's hard service
    restart). Re-enabling always clears both costmaps first — see
    nav2_localization.set_publish_tf()'s docstring."""
    _ensure_background_started()
    result = await asyncio.to_thread(nav2_localization.set_publish_tf, req.enabled)
    result["localization"] = await asyncio.to_thread(nav2_localization.probe_now)
    return result


@router.post("/api/navigation/localization/reset")
async def api_navigation_localization_reset():
    """Soft-reset map->odom publication without restarting SLAM or Nav2.

    Toggling the adapter parameter off/on clears rolling costmaps and makes the
    adapter publish a fresh transform. It does not create a new map session.
    """
    _ensure_background_started()
    off = await asyncio.to_thread(nav2_localization.set_publish_tf, False)
    if not off.get("ok"):
        return off
    on = await asyncio.to_thread(nav2_localization.set_publish_tf, True)
    on["localization"] = await asyncio.to_thread(nav2_localization.probe_now)
    return on
