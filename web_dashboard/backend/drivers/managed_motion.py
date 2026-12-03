"""Bounded subprocess bridge for transactional Nav2 and box-alignment steps.

Only one motion helper may be active.  The ROS helpers own action cancellation
and controller hand-off; this module makes backend script cancellation deliver
SIGINT and waits for their cleanup before the graph advances.
"""
from __future__ import annotations

from collections import deque
import json
import os
import signal
import subprocess
import threading
import time

from drivers.ros_env import get_ros_cli_env

_lock = threading.RLock()
_active: subprocess.Popen | None = None
_active_kind: str | None = None
_alignment_active = False
_alignment_owner: int | None = None
_alignment_stop_event: threading.Event | None = None


def _signal_group(proc: subprocess.Popen, sig: signal.Signals) -> None:
    try:
        os.killpg(proc.pid, sig)
    except ProcessLookupError:
        pass


# Không phải mọi helper đều emit JSON qua stdout như g1_nav_goal (n.emit(...)).
# alignment_commission.py in ra CHỮ THƯỜNG (print(f"result=...")), rồi in
# THÊM một dòng "cleanup=OK/BLOCKED: ..." SAU dòng result đó khi dọn dẹp mux —
# nên "lấy dòng cuối cùng" (lines[-1]) cũ đây LUÔN vớ trúng dòng cleanup (hoặc
# tệ hơn, dòng "[ros2run]: Process exited with failure N" của chính ros2run
# in sau khi tiến trình đã thoát) chứ không phải lý do THẬT của thất bại —
# đúng là thông tin, nhưng vô dụng cho người vận hành đang muốn biết "sao nó
# fail". Bỏ qua các dòng nhiễu đã biết này, ưu tiên dòng thực chất gần cuối.
_FALLBACK_NOISE_PREFIXES = ("[ros2run]", "cleanup=", "cleanup:")


def _fallback_detail(lines: "deque[str]") -> str:
    for line in reversed(lines):
        if line and not line.startswith(_FALLBACK_NOISE_PREFIXES):
            return line
    return lines[-1] if lines else "motion helper exited with no output"


def _run(argv: list[str], stop_event: threading.Event | None, timeout: float,
         *, kind: str, event_callback=None) -> dict:
    global _active, _active_kind
    with _lock:
        if kind == "nav_goal":
            from drivers import joint_control
            payload = joint_control.payload_navigation_state()
            if payload["state"] in {"pending", "failed"}:
                return {"ok": False, "error_code": "payload_navigation_not_ready",
                        "error": payload.get("error") or "Đang chuẩn bị vùng thùng trên bản đồ"}
        if _alignment_active and _alignment_owner != threading.get_ident():
            return {
                "ok": False,
                "error_code": "motion_busy",
                "error": "một bước chuyển động khác đang chạy",
            }
        if _active is not None and _active.poll() is None:
            return {
                "ok": False,
                "error_code": "motion_busy",
                "error": "một bước chuyển động khác đang chạy",
            }
        try:
            proc = subprocess.Popen(
                argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1, env=get_ros_cli_env(), start_new_session=True,
            )
        except Exception as error:
            return {
                "ok": False,
                "error_code": "motion_launch_failed",
                "error": f"could not start motion helper: {error}",
            }
        _active = proc
        _active_kind = kind
    lines: deque[str] = deque(maxlen=80)

    def read_output():
        for line in iter(proc.stdout.readline, ""):
            line = line.rstrip()
            lines.append(line)
            if event_callback is None:
                continue
            try:
                event = json.loads(line)
            except (TypeError, json.JSONDecodeError):
                continue
            try:
                event_callback(event)
            except Exception:
                # UI/status observers must never break motion cleanup.
                pass

    reader = threading.Thread(target=read_output, daemon=True)
    reader.start()
    deadline = time.monotonic() + max(1.0, timeout)
    try:
        while proc.poll() is None:
            if stop_event is not None and stop_event.is_set():
                _signal_group(proc, signal.SIGINT)
                try:
                    proc.wait(timeout=8.0)
                except subprocess.TimeoutExpired:
                    _signal_group(proc, signal.SIGTERM)
                return {"ok": False, "error_code": "stopped", "error": "đã dừng kịch bản"}
            if time.monotonic() >= deadline:
                _signal_group(proc, signal.SIGINT)
                try:
                    proc.wait(timeout=8.0)
                except subprocess.TimeoutExpired:
                    _signal_group(proc, signal.SIGTERM)
                return {"ok": False, "error_code": "motion_timeout", "error": "bước chuyển động quá thời gian"}
            time.sleep(0.05)
        reader.join(timeout=0.5)
        events = []
        for line in lines:
            try:
                events.append(json.loads(line))
            except (TypeError, json.JSONDecodeError):
                pass
        if proc.returncode == 0:
            return {"ok": True, "events": events}
        # A successful preflight emits e.g. ready/message="source already
        # active". If the action later aborts without its own message, using
        # the last arbitrary message falsely reports that healthy mux state as
        # the failure. Prefer terminal action events and synthesize a precise
        # reason when Nav2 only supplied a status code.
        terminal = next((
            e for e in reversed(events)
            if e.get("event") in {
                "blocked", "error", "rejected", "timeout", "canceled", "result",
            }
        ), None)
        if terminal and terminal.get("message"):
            detail = terminal["message"]
        elif terminal and terminal.get("event") == "result":
            detail = f"Nav2 result status {terminal.get('status', 'unknown')}"
        elif terminal:
            detail = f"navigation {terminal.get('event')}"
        else:
            detail = _fallback_detail(lines)
        return {"ok": False, "error_code": "motion_failed", "error": detail, "events": events}
    finally:
        with _lock:
            if _active is proc:
                _active = None
                _active_kind = None


def _with_controller_params(overrides: dict[str, float], fn):
    """Temporarily set /controller_server params for the duration of fn(),
    always restoring the previous values afterward — even on exception.

    overrides: {param_name: new_value}. Returns fn()'s result, or a failure
    dict if a param couldn't be read/set (fn is never called in that case).
    """
    env = get_ros_cli_env()

    def param_command(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["ros2", "param", *args], env=env, text=True,
            capture_output=True, timeout=5.0, check=False,
        )

    previous: dict[str, float] = {}
    for name, value in overrides.items():
        current = param_command("get", "/controller_server", name)
        if current.returncode != 0:
            detail = (current.stderr or current.stdout).strip()
            for done_name, done_value in previous.items():
                param_command("set", "/controller_server", done_name, str(done_value))
            return {"ok": False, "error_code": "motion_launch_failed",
                    "error": f"không đọc được tham số Nav2 {name}: {detail}"}
        try:
            previous[name] = float(current.stdout.strip().rsplit(" ", 1)[-1])
        except (ValueError, IndexError):
            for done_name, done_value in previous.items():
                param_command("set", "/controller_server", done_name, str(done_value))
            return {"ok": False, "error_code": "motion_launch_failed",
                    "error": f"Nav2 trả tham số {name} không hợp lệ: {current.stdout.strip()}"}
        changed = param_command("set", "/controller_server", name, str(value))
        if changed.returncode != 0 or "successful" not in changed.stdout.lower():
            detail = (changed.stderr or changed.stdout).strip()
            for done_name, done_value in previous.items():
                param_command("set", "/controller_server", done_name, str(done_value))
            return {"ok": False, "error_code": "motion_launch_failed",
                    "error": f"không đặt được tham số Nav2 {name}: {detail}"}
    try:
        return fn()
    finally:
        for name, value in previous.items():
            restored = param_command("set", "/controller_server", name, str(value))
            if restored.returncode != 0:
                print(f"[managed-motion] không khôi phục được {name}: "
                      f"{(restored.stderr or restored.stdout).strip()}", flush=True)


def run_nav_goal(x: float, y: float, yaw: float, timeout: float, stop_event=None,
                 event_callback=None, require_ready: bool = False,
                 xy_goal_tolerance: float | None = None,
                 progress_checker_radius: float | None = None,
                 behavior_tree: str | None = None,
                 frame: str = "map") -> dict:
    from drivers import joint_control
    payload = joint_control.payload_navigation_state()
    if payload["state"] in {"pending", "failed"}:
        return {"ok": False, "error_code": "payload_navigation_not_ready",
                "error": payload.get("error") or "Đang chuẩn bị footprint cho tư thế ôm thùng"}
    argv = [
        "ros2", "run", "g1_nav_tools", "g1_nav_goal", "--x", str(x), "--y", str(y),
        "--yaw", str(yaw), "--timeout", str(timeout), "--frame", str(frame),
    ]
    if require_ready:
        argv.append("--require-ready")
    if behavior_tree:
        argv.extend(["--behavior-tree", str(behavior_tree)])

    def send() -> dict:
        return _run(argv, stop_event, timeout + 15.0, kind="nav_goal",
                    event_callback=event_callback)

    # Goal căn thùng có thể chỉ 5-15cm hoặc thuần quay tại chỗ, nhỏ hơn
    # ngưỡng Nav2 mặc định (goal 10cm, progress_checker 5cm) — hạ runtime
    # parameter chỉ trong lúc goal này chạy rồi luôn khôi phục; các khối "Đi
    # tới điểm" vẫn dùng cấu hình Nav2 bình thường.
    overrides: dict[str, float] = {}
    if xy_goal_tolerance is not None:
        overrides["goal_checker.xy_goal_tolerance"] = xy_goal_tolerance
    if progress_checker_radius is not None:
        overrides["progress_checker.required_movement_radius"] = progress_checker_radius
    if not overrides:
        return send()
    return _with_controller_params(overrides, send)


# 2026-08-29 (theo yêu cầu người vận hành): robot cần đi rất sát thùng
# trong lúc canh (tâm mục tiêu 0.30m) — vùng đệm costmap bình thường
# (_NORMAL_NAV2_INFLATION_RADIUS_M) quá rộng cho khoảng cách đó, dù giờ
# chuyển động không còn qua Nav2 planner/controller (xem run_alignment's
# docstring) thì costmap VẪN đang chạy song song và có thể coi khu vực gần
# thùng là "trong vùng đệm nguy hiểm" cho các block Nav2 khác. Hạ xuống gần
# 0 khi bắt đầu canh, LUÔN khôi phục lại giá trị bình thường khi kết thúc
# (thành công hay thất bại) — không bao giờ để costmap kẹt ở giá trị hẹp.
_ALIGNMENT_INFLATION_RADIUS_M = 0.01
_NORMAL_NAV2_INFLATION_RADIUS_M = 0.1


def run_alignment(distance: float, stop_event=None,
                  event_callback=None, distance_tolerance=0.05,
                  lateral_tolerance=0.05, yaw_tolerance=0.052,
                  settle_time=1.0) -> dict:
    """Chạy state machine alignment ngay trong backend.

    2026-08-29: đã thử gửi THẲNG vx/vy/omega qua
    drivers.locomotion.set_velocity(_force=True), bỏ qua Nav2/costmap/
    collision_monitor — sống cho thấy sai số PHÂN KỲ (đo được xa thùng hơn
    sau mỗi correction thay vì gần hơn) và cuối cùng phải "lateral_step_timeout"
    tự dừng an toàn. BỎ LẠI Nav2 NavigateToPose goal (như trước 2026-08-29):
    mỗi correction giờ là MỘT goal (frame base_footprint — xem
    box_alignment.py) qua managed_motion.run_nav_goal(), dùng
    alignment_goal_checker (0.02m/0.03rad, xem nav2.yaml) + progress_checker
    hạ tạm thời để chấp nhận các bước rất ngắn/xoay tại chỗ.

    Thu nhỏ CẢ footprint (Nav2 goal cần vào sát 0.30m tâm thùng, vượt biên
    footprint bình thường) VÀ inflation_radius (vùng đệm nguy hiểm quanh vật
    cản, ảnh hưởng mọi block Nav2 khác chạy song song) quanh phiên canh,
    luôn khôi phục khi kết thúc (thành công hay thất bại).
    """
    global _alignment_active, _alignment_owner, _alignment_stop_event
    owner = threading.get_ident()
    owned_stop_event = stop_event or threading.Event()
    with _lock:
        if _alignment_active or (_active is not None and _active.poll() is None):
            return {
                "ok": False,
                "error_code": "motion_busy",
                "error": "một bước chuyển động khác đang chạy",
            }
        _alignment_active = True
        _alignment_owner = owner
        _alignment_stop_event = owned_stop_event
    try:
        lowered = set_nav2_inflation_radius(
            _ALIGNMENT_INFLATION_RADIUS_M, owned_stop_event)
        if not lowered.get("ok"):
            return {
                "ok": False,
                "error_code": lowered.get("error_code") or "inflation_update_failed",
                "error": lowered.get("error") or "không hạ được vùng đệm Nav2 để canh thùng",
            }
        footprint = set_footprint_profile("alignment", owned_stop_event)
        if not footprint.get("ok"):
            return {
                "ok": False,
                "error_code": footprint.get("error_code") or "footprint_update_failed",
                "error": footprint.get("error") or "không thu nhỏ được footprint Nav2 để canh thùng",
            }
        from drivers import box_alignment
        return box_alignment.run_alignment(
            distance, owned_stop_event, event_callback=event_callback,
            distance_tolerance=distance_tolerance,
            lateral_tolerance=lateral_tolerance,
            yaw_tolerance=yaw_tolerance,
            settle_time=settle_time,
        )
    finally:
        restore_fp = set_footprint_profile("robot")
        if not restore_fp.get("ok"):
            print(f"[managed-motion] không khôi phục được Nav2 footprint "
                  f"sau canh thùng: {restore_fp.get('error')}", flush=True)
        restore = set_nav2_inflation_radius(
            _NORMAL_NAV2_INFLATION_RADIUS_M, continue_on_error=True)
        if not restore.get("ok"):
            print(f"[managed-motion] không khôi phục được Nav2 inflation_radius "
                  f"sau canh thùng: {restore.get('error')}", flush=True)
        with _lock:
            if _alignment_owner == owner:
                _alignment_active = False
                _alignment_owner = None
                _alignment_stop_event = None


def set_footprint_profile(profile: str, stop_event=None,
                          inflation_radius: float | None = None,
                          cost_scaling_factor: float | None = None,
                          cost_weight: float | None = None,
                          critical_cost: float | None = None,
                          refresh_costmaps: bool = False) -> dict:
    if profile not in {"robot", "carrying", "alignment"}:
        return {
            "ok": False,
            "error_code": "invalid_footprint_profile",
            "error": f"unknown footprint profile: {profile}",
        }
    argv = [
        "ros2", "run", "g1_nav_tools", "g1_footprint_profile",
        "--profile", profile,
    ]
    if inflation_radius is not None:
        argv.extend(["--inflation-radius", str(float(inflation_radius))])
    if cost_scaling_factor is not None:
        argv.extend(["--cost-scaling-factor", str(float(cost_scaling_factor))])
    if cost_weight is not None:
        argv.extend(["--cost-weight", str(float(cost_weight))])
    if critical_cost is not None:
        argv.extend(["--critical-cost", str(float(critical_cost))])
    if refresh_costmaps:
        argv.append("--refresh-costmaps")
    result = _run(argv, stop_event, 20.0, kind="footprint")
    if result.get("ok") and profile in {"robot", "carrying"}:
        from drivers import joint_control
        joint_control.acknowledge_payload_profile(profile)
    return result


def set_nav2_inflation_radius(radius_m: float, stop_event=None,
                              *, continue_on_error: bool = False) -> dict:
    """Set the same inflation radius on both Nav2 costmaps.

    Retained for explicit Nav2 maintenance only. Box alignment deliberately
    never calls this helper. ``continue_on_error`` is intended for cleanup:
    restoration must still be attempted if one costmap is unavailable.
    """
    try:
        radius = float(radius_m)
    except (TypeError, ValueError):
        radius = -1.0
    if not (0.0 <= radius <= 4.0):
        return {
            "ok": False,
            "error_code": "invalid_inflation_radius",
            "error": f"invalid Nav2 inflation radius: {radius_m}",
        }

    failures = []
    for node in ("/local_costmap/local_costmap", "/global_costmap/global_costmap"):
        result = _run([
            "ros2", "param", "set", node,
            "inflation_layer.inflation_radius", str(radius),
        ], stop_event, 8.0, kind="inflation")
        if not result.get("ok"):
            failures.append(f"{node}: {result.get('error') or 'parameter update failed'}")
            if not continue_on_error:
                break
    if failures:
        return {
            "ok": False,
            "error_code": "inflation_update_failed",
            "error": "; ".join(failures),
        }
    return {"ok": True, "inflation_radius_m": radius}


def cancel_active() -> None:
    with _lock:
        proc = _active
        alignment_stop = _alignment_stop_event
    if alignment_stop is not None:
        alignment_stop.set()
    if proc is not None and proc.poll() is None:
        _signal_group(proc, signal.SIGINT)


def cancel_nav_goal(wait_s: float = 3.0) -> dict:
    """Cancel any managed NavigateToPose helper, including box alignment."""
    with _lock:
        proc, kind = _active, _active_kind
        alignment_stop = _alignment_stop_event
    if alignment_stop is not None:
        alignment_stop.set()
    if proc is None or proc.poll() is not None or kind != "nav_goal":
        if alignment_stop is not None:
            return {"ok": True, "cancel_requested": True, "confirmed": True}
        return {"ok": True, "cancel_requested": False, "message": "no active navigation goal"}
    _signal_group(proc, signal.SIGINT)
    try:
        proc.wait(timeout=max(0.1, wait_s))
        return {"ok": True, "cancel_requested": True, "confirmed": True}
    except subprocess.TimeoutExpired:
        return {"ok": False, "cancel_requested": True, "confirmed": False,
                "error": "navigation goal cancellation was not confirmed in time"}


def status() -> dict:
    """Expose shared motion ownership without leaking subprocess internals."""
    with _lock:
        helper_active = _active is not None and _active.poll() is None
        return {
            "active": bool(_alignment_active or helper_active),
            "kind": "alignment" if _alignment_active else (_active_kind if helper_active else None),
            "helper_kind": _active_kind if helper_active else None,
        }
