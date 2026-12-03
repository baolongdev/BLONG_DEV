"""Run one persisted script graph in a backend worker thread.

Blocks call Python drivers directly. Navigation steps reuse locomotion's
``owner="script"`` follower so manual and scripted paths cannot overlap.
"""

from __future__ import annotations

import threading
import time
import math
import re
from typing import Optional

from drivers import (
    arm, audio, audio_events, box_alignment, foundationpose_dds, inspire_hand,
    joint_control, livox_ros2, locomotion, managed_motion,
)

# Cùng khuôn poll với bản JS cũ (GESTURE_POLL_MS/ACTION_POLL_MS = 300ms).
_POLL_S = 0.3
_GESTURE_TIMEOUT_S = 15.0
_ACTION_TIMEOUT_S = 15.0
_DETECTION_ACK_TIMEOUT_S = 8.0
# Engage khớp tay ramp weight 0→1 ~3s; Engage tay Inspire seed_from_measured()
# gần tức thời — dùng chung một trần rộng rãi, đủ cho cả hai (xem bản JS cũ).
_ENGAGE_TIMEOUT_S = 8.0

# Bị chặn giữa đường (vật cản) — chờ rồi tính lại đường + đi tiếp thay vì dừng
# hẳn kịch bản ngay, vật cản (người đi ngang…) thường tự hết chắn sau vài giây.
_BLOCKED_RETRY_DELAY_S = 2.0
_BLOCKED_MAX_RETRIES = 5

_GOTO_OWNER = "script"
_MAX_SCRIPT_STEPS = 100_000
_VARIABLE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,31}$")

_lock = threading.RLock()
_graph: Optional[dict] = None
_thread: Optional[threading.Thread] = None
_running: bool = False
_active_node_id: Optional[str] = None
_run_msg: Optional[str] = None
_run_msg_code: Optional[str] = None
_run_error: Optional[str] = None
_run_error_code: Optional[str] = None
_run_error_params: Optional[dict] = None
# Feedback SỐNG của bước "Căn chỉnh robot lấy vật" (khối alignBox) đang chạy —
# None ngoài lúc đó. side: "left"/"right"/"center" (dựa vào dấu lateral_error_m)
# để UI hiện mũi tên lệch trái/phải mà không cần biết đơn vị mét.
#
# 2026-08-26: DÙNG CHUNG box_alignment._LATERAL_TOLERANCE_M làm vùng chết —
# TRƯỚC ĐÂY có hằng số riêng ở đây (0.02m, độc lập hẳn với tolerance thật dùng
# để quyết định robot đã căn giữa hay chưa). 0.02m nhỏ hơn cả nhiễu đo
# FoundationPose, nên khi lateral_error thật còn NGOÀI tolerance (robot chưa
# hề di chuyển), riêng nhiễu đo dao động qua lại quanh 0.02m làm label UI tự
# nhảy "center"/"lệch" liên tục — ĐÃ QUAN SÁT SỐNG. Dùng chung một ngưỡng loại
# hẳn khả năng 2 nơi lệch nhau như vậy.
#
# 2026-08-27: cùng triệu chứng, nguyên nhân khác — box_alignment.py's
# measure() gọi feedback() (nên emit event ở đây) SAU MỖI mẫu FoundationPose
# đơn lẻ để bar/số trên UI mượt (xem measure()'s comment "Feedback UI dùng
# ngay pose hợp lệ mới nhất"), NHƯNG quyết định robot có thật sự căn giữa hay
# chưa đòi hỏi khắt khe hơn nhiều: 5 mẫu liên tiếp hợp lệ (quorum, loại nhiễu/
# nhảy) RỒI giữ trong ngưỡng đủ _SETTLE_TIME_S (state SETTLE/ALIGNED).
# Một mẫu đơn lẻ nhiễu vừa lọt ngưỡng 0.05m vẫn có thể emit
# ở các state khác (ACQUIRE, GOAL_n, RETRY_NAV_GOAL, ...) — trước đây side vẫn
# báo "center" ngay tại đó, khiến operator thấy "Centered" dù vật thật vẫn
# lệch (quan sát sống). Chỉ báo "center" khi ĐANG ở một trong các state đã
# qua quorum/settle thật — các state khác vẫn báo đúng hướng lệch dù độ lớn
# đang nằm trong ngưỡng.
_CONFIRMED_CENTER_STATES = frozenset({"SETTLE", "ALIGNED"})
_align_progress: Optional[dict] = None
_align_motion_logs: list[str] = []
# Event dừng THEO LƯỢT CHẠY (không phải cờ global dùng chung như trước): mỗi
# lần start() tạo Event mới — thread của lượt TRƯỚC nếu còn kẹt sẽ không bao
# giờ bị start() mới "hồi sinh" khi tự reset cờ dừng toàn cục.
_stop_event: Optional[threading.Event] = None
_audio_muted_by_script: bool = False


def _stopped() -> bool:
    ev = _stop_event
    return bool(ev and ev.is_set())


def _sleep_cancellable(seconds: float) -> None:
    deadline = time.monotonic() + max(0.0, seconds)
    while not _stopped() and time.monotonic() < deadline:
        time.sleep(min(0.1, deadline - time.monotonic()))


def _failure(code: str, error: str, **params) -> dict:
    """Keep the legacy diagnostic text while exposing a locale-neutral UI code."""
    result = {"ok": False, "error": error, "error_code": code}
    if params:
        result["error_params"] = params
    return result


def _next_target(node_id: str, handle: Optional[str]) -> Optional[str]:
    edges = (_graph or {}).get("edges") or []
    for e in edges:
        if e.get("source") == node_id and (handle is None or e.get("sourceHandle") == handle):
            return e.get("target")
    return None


def _find_node(node_id: str) -> Optional[dict]:
    for n in (_graph or {}).get("nodes") or []:
        if n.get("id") == node_id:
            return n
    return None


# ---------------------------------------------------------------------------
# Per-block: port 1:1 hành vi useScriptRunner.js (timeout/retry giữ nguyên số)
# ---------------------------------------------------------------------------


def _run_goto(params: dict) -> dict:
    x = float(params.get("x") or 0)
    y = float(params.get("y") or 0)
    yaw_deg = params.get("yaw")
    yaw = 0.0 if yaw_deg is None else float(yaw_deg) * 3.141592653589793 / 180.0
    audio_events.emit("planningRoute")
    announced_start = False

    def on_nav_event(event: dict) -> None:
        nonlocal announced_start
        # g1_nav_goal emits "accepted" only after Nav2 accepts the goal. Do
        # not announce motion before this point: a rejected goal never moved.
        if event.get("event") == "accepted" and not announced_start:
            announced_start = True
            audio_events.emit("navigationStarted")

    result = managed_motion.run_nav_goal(
        x, y, yaw, 300.0, _stop_event, event_callback=on_nav_event)
    if result.get("ok"):
        audio_events.emit("destinationReached")
    return result


def _on_align_event(event: dict) -> None:
    global _align_progress, _align_motion_logs
    if event.get("event") != "feedback":
        return
    lateral = event.get("lateral_error_m")
    state = event.get("state")
    # None (KHÔNG phải "center") khi chưa có hình học nào cả — vd FoundationPose
    # mất dấu thùng/chưa từng thấy (measure() reset last_geometry=None rồi gọi
    # feedback("ACQUIRE"), xem box_alignment.py). Mặc định "center" ở đây từng
    # khiến UI báo "Centered" (xanh) ngay giữa lúc "Measuring box position…"
    # dù thật ra KHÔNG CÓ số đo nào — sai gấp đôi so với bug mẫu-đơn-lẻ đã sửa
    # ở dưới (quan sát sống: side="center" khi state="ACQUIRE" không kèm số).
    side = None
    if isinstance(lateral, (int, float)):
        # "center" chỉ báo khi state hiện tại đã qua quorum/settle thật (xem
        # _CONFIRMED_CENTER_STATES's comment) — một mẫu đơn lẻ lọt ngưỡng ở
        # state khác (ACQUIRE/GOAL_n/...) vẫn báo đúng hướng đang lệch, không
        # vội báo "Centered".
        if abs(lateral) > box_alignment._LATERAL_TOLERANCE_M or state not in _CONFIRMED_CENTER_STATES:
            # 2026-08-25: ĐÃ KIỂM CHỨNG bằng quan sát thực tế — suy đoán ban
            # đầu từ đọc code alignment_core.cpp (lateral_error>0 => trái) bị
            # NGƯỢC. lateral_error_m > 0 => thùng đang lệch về bên PHẢI robot
            # thật.
            side = "right" if lateral > 0 else "left"
        else:
            side = "center"
    with _lock:
        motion_log = event.get("motion_log")
        if isinstance(motion_log, str) and motion_log:
            if not _align_motion_logs or _align_motion_logs[-1] != motion_log:
                _align_motion_logs.append(motion_log)
                _align_motion_logs = _align_motion_logs[-8:]
        _align_progress = {
            "state": state,
            "face": event.get("face"),
            "distance_error_m": event.get("distance_error_m"),
            "lateral_error_m": lateral,
            "yaw_error_deg": event.get("yaw_error_deg"),
            "side": side,
            "goal_x": event.get("goal_x"),
            "goal_y": event.get("goal_y"),
            "goal_yaw_deg": event.get("goal_yaw_deg"),
            "motion_logs": list(_align_motion_logs),
        }


def _numeric_param(params: dict, key: str, default: float) -> float:
    """params.get(key) or default} sai khi giá trị là NaN (ô nhập bị để trống
    → NumberField gửi Number.NaN, xem ScriptNode.jsx) — NaN là "truthy" trong
    Python nên `or` không rơi về default, làm min()/max() bên dưới kẹp im
    lặng về đầu mút SAI (2s cho maxDuration) thay vì dùng default hợp lý.
    """
    raw = params.get(key)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return default
    return default if not math.isfinite(value) else value


def _run_align_box(params: dict) -> dict:
    global _align_progress, _align_motion_logs
    announced_audio_phases = {"alignmentMeasuring"}

    # Phát ngay trước khi gom quorum FoundationPose; đây là khoảng
    # đứng im đầu tiên khiến người xem dễ tưởng robot chưa nhận lệnh.
    audio_events.emit("alignmentMeasuring")

    def on_align_event(event: dict) -> None:
        _on_align_event(event)
        if event.get("event") != "feedback":
            return
        state = str(event.get("state") or "")
        speech_event = None
        if state.startswith("GOAL_"):
            speech_event = "alignmentAdjusting"
        elif state in {"RETRY_NAV_GOAL", "VERIFY_LATERAL_REVERSAL"}:
            speech_event = "alignmentRecalculating"
        elif state in {"SETTLE", "STOPPING_TO_REMEASURE", "REMEASURE"}:
            speech_event = "alignmentVerifying"
        if speech_event and speech_event not in announced_audio_phases:
            announced_audio_phases.add(speech_event)
            audio_events.emit(speech_event)

    # 2026-08-26: box alignment không còn qua ROS2 action server nữa (xem
    # drivers/box_alignment.py's module docstring) — sàn PHẢI khớp
    # box_alignment.GeometryConfig.minimum_center_distance, dưới mức đó
    # run_alignment() tự reject ("invalid_distance"), không liên quan kẹt
    # trạng thái. Profile tiếp cận hiện cho phép tâm mục tiêu 0.30m. Graph cũ
    # đã lưu default 0.35/0.05 trực tiếp trong params, nên migrate đúng cặp
    # default cũ; nếu không, đổi default UI/backend sẽ không tác động lên các
    # kịch bản đang dùng thực tế.
    requested_distance = _numeric_param(params, "distance", 0.30)
    distance = 0.30 if math.isclose(requested_distance, 0.35, abs_tol=1e-9) \
        else min(1.0, max(0.30, requested_distance))
    # Các ngưỡng tolerance + settle time từ block (UI) — mặc định khớp
    # box_alignment.py's hằng số module (_DISTANCE_TOLERANCE_M=0.03,
    # _LATERAL_TOLERANCE_M=0.04, góc UI=5° (backend đổi nội bộ sang rad),
    # _SETTLE_TIME_S=3.0).
    requested_dist_tol = _numeric_param(params, "distanceTolerance", 0.03)
    dist_tol = 0.03 if math.isclose(requested_dist_tol, 0.05, abs_tol=1e-9) \
        else max(0.001, min(0.2, requested_dist_tol))
    lat_tol = max(0.001, min(0.2, _numeric_param(params, "lateralTolerance", 0.04)))
    if "yawToleranceDeg" in params:
        yaw_tol_deg = max(
            0.1, min(30.0, _numeric_param(params, "yawToleranceDeg", 5.0)))
        yaw_tol = math.radians(yaw_tol_deg)
    else:
        # Tương thích graph cũ đã lưu yawTolerance theo radian. UI mới tự
        # hiển thị giá trị này dưới dạng độ và mọi graph mới dùng ...Deg.
        yaw_tol = max(
            0.001, min(0.5, _numeric_param(params, "yawTolerance", 0.052)))
    settle = max(0.0, min(5.0, _numeric_param(params, "settleTime", 3.0)))
    # Để trống "Thời gian tối đa" = không muốn bị dừng SỚM vì hết giờ — dùng
    # Xoá tiến độ của LẦN CANH TRƯỚC (nếu có) — nhưng giữ nguyên tiến độ của
    # LẦN NÀY sau khi kết thúc, để UI còn thấy trạng thái cuối (đã vào tâm
    # hay chưa) thay vì tự xoá ngay khi bước xong.
    with _lock:
        _align_progress = None
        _align_motion_logs = []
    try:
        return managed_motion.run_alignment(
            distance, _stop_event, event_callback=on_align_event,
            distance_tolerance=dist_tol, lateral_tolerance=lat_tol,
            yaw_tolerance=yaw_tol, settle_time=settle)
    except Exception as error:
        return _failure("alignment_failed", str(error))


def _optional_float_param(params: dict, key: str) -> Optional[float]:
    """Ô trống trong UI gửi Number.NaN (xem NumberField/ScriptNode.jsx), không
    phải "0" hay "không có" — coi NaN/thiếu là "giữ nguyên giá trị hiện tại",
    chỉ trả số hợp lệ."""
    raw = params.get(key)
    if raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _run_footprint_profile(params: dict) -> dict:
    profile = str(params.get("profile") or "")
    if profile not in {"robot", "carrying"}:
        return _failure(
            "invalid_footprint_profile",
            f"cấu hình footprint không hợp lệ: {profile}",
        )
    return managed_motion.set_footprint_profile(
        profile, _stop_event,
        inflation_radius=_optional_float_param(params, "inflationRadius"),
        cost_scaling_factor=_optional_float_param(params, "costScalingFactor"),
        cost_weight=_optional_float_param(params, "costWeight"),
        critical_cost=_optional_float_param(params, "criticalCost"))


def _run_wait(params: dict) -> dict:
    _sleep_cancellable(max(0.0, float(params.get("seconds") or 0)))
    return _failure("stopped", "đã dừng kịch bản") if _stopped() else {"ok": True}


def _run_gesture(params: dict) -> dict:
    name = params.get("name")
    if not name:
        return _failure("gesture_required", "chưa chọn cử chỉ tay")
    res = arm.request_execute(name)
    if not res.get("ok"):
        return _failure("gesture_failed", res.get("error") or "không chạy được cử chỉ")
    deadline = time.monotonic() + _GESTURE_TIMEOUT_S
    while not _stopped():
        _sleep_cancellable(_POLL_S)
        st = arm.status()
        if st.get("ok") and not st.get("busy"):
            last = st.get("last_result") or {}
            if last.get("ok") is False:
                return _failure("gesture_failed", last.get("error") or "cử chỉ tay thất bại")
            return {"ok": True}
        if time.monotonic() >= deadline:
            break
    if _stopped():
        return _failure("stopped", "đã dừng kịch bản")
    return _failure("gesture_timeout", "hết thời gian chờ cử chỉ tay hoàn tất")


def _run_audio(params: dict) -> dict:
    name = params.get("name")
    if not name:
        return _failure("audio_required", "chưa chọn file âm thanh")
    deadline = time.monotonic() + _ACTION_TIMEOUT_S
    # Event tự động (vd. "Task started") có thể vừa chiếm loa. Khối Audio là
    # lệnh có chủ ý trong graph nên chờ slot rảnh thay vì làm hỏng cả kịch bản
    # chỉ vì va đúng một thông báo nền.
    while not _stopped():
        res = audio.play_from_library(name)
        if res.get("ok"):
            break
        error = str(res.get("error") or "")
        if "đang phát" not in error and "stream mic" not in error:
            return _failure("audio_failed", error or "không phát được âm thanh")
        if time.monotonic() >= deadline:
            return _failure("audio_failed", error or "loa đang bận")
        _sleep_cancellable(_POLL_S)
    else:
        return _failure("stopped", "đã dừng kịch bản")

    deadline = time.monotonic() + _ACTION_TIMEOUT_S
    while not _stopped():
        _sleep_cancellable(_POLL_S)
        st = audio.get_audio()
        if st.get("ready") and st.get("play", {}).get("playing") is False:
            return {"ok": True}
        if time.monotonic() >= deadline:
            break
    if _stopped():
        return _failure("stopped", "đã dừng kịch bản")
    return _failure("audio_timeout", "hết thời gian chờ âm thanh phát xong")


def _run_inspire_hand(params: dict) -> dict:
    action = params.get("action")
    side = params.get("side")
    preset_name = params.get("presetName")

    if action == "engage":
        res = inspire_hand.engage()
        if not res.get("ok"):
            return _failure("inspire_engage_failed", res.get("error") or "không Engage được tay Inspire")
        deadline = time.monotonic() + _ENGAGE_TIMEOUT_S
        while not _stopped():
            _sleep_cancellable(_POLL_S)
            st = inspire_hand.status()
            if st.get("engaged") and not st.get("busy"):
                last = st.get("last_result") or {}
                if last.get("ok") is False:
                    return _failure("inspire_engage_failed", last.get("error") or "Engage tay Inspire thất bại")
                return {"ok": True}
            if time.monotonic() >= deadline:
                break
        if _stopped():
            return _failure("stopped", "đã dừng kịch bản")
        return _failure("inspire_engage_timeout", "hết thời gian chờ Engage tay Inspire")

    if action == "release":
        res = inspire_hand.release()
        if not res.get("ok"):
            return _failure("inspire_release_failed", res.get("error") or "không Release được tay Inspire")
        deadline = time.monotonic() + _ACTION_TIMEOUT_S
        while not _stopped():
            _sleep_cancellable(_POLL_S)
            st = inspire_hand.status()
            if st and not st.get("busy"):
                last = st.get("last_result") or {}
                if last.get("ok") is False:
                    return _failure("inspire_release_failed", last.get("error") or "Release tay Inspire thất bại")
                return {"ok": True}
            if time.monotonic() >= deadline:
                break
        if _stopped():
            return _failure("stopped", "đã dừng kịch bản")
        return _failure("inspire_release_timeout", "hết thời gian chờ Release tay Inspire")

    if action == "preset":
        if not preset_name:
            return _failure("hand_preset_required", "chưa chọn preset tay")
        res = inspire_hand.go_preset(preset_name, side=None if side == "both" else side)
        if not res.get("ok"):
            return _failure("hand_preset_failed", res.get("error") or "không áp dụng được preset tay")
        deadline = time.monotonic() + _ACTION_TIMEOUT_S
        while not _stopped():
            _sleep_cancellable(_POLL_S)
            st = inspire_hand.status()
            if st and not st.get("busy"):
                last = st.get("last_result") or {}
                if last.get("ok") is False:
                    return _failure("hand_preset_failed", last.get("error") or "áp dụng preset tay thất bại")
                return {"ok": True}
            if time.monotonic() >= deadline:
                break
        if _stopped():
            return _failure("stopped", "đã dừng kịch bản")
        return _failure("hand_preset_timeout", "hết thời gian chờ áp dụng preset tay")

    return _failure("invalid_inspire_action", f"hành động tay Inspire không hợp lệ: {action}", action=action)


def _run_arm_joints(params: dict) -> dict:
    action = params.get("action")
    pose_name = params.get("poseName")
    settle_s = max(0.0, float(params.get("settleS") or 0))

    if action == "engage":
        res = joint_control.engage()
        if not res.get("ok"):
            return _failure("arm_engage_failed", res.get("error") or "không Engage được khớp tay")
        deadline = time.monotonic() + _ENGAGE_TIMEOUT_S
        while not _stopped():
            _sleep_cancellable(_POLL_S)
            st = joint_control.status()
            if st.get("engaged") and not st.get("busy"):
                return {"ok": True}
            last = st.get("last_result") or {}
            if last.get("op") == "engage" and last.get("ok") is False:
                return _failure("arm_engage_failed", last.get("error") or "Engage khớp tay thất bại")
            if time.monotonic() >= deadline:
                break
        if _stopped():
            return _failure("stopped", "đã dừng kịch bản")
        return _failure("arm_engage_timeout", "hết thời gian chờ Engage khớp tay")

    if action == "release":
        res = joint_control.release()
        if not res.get("ok"):
            return _failure("arm_release_failed", res.get("error") or "không Release được khớp tay")
        deadline = time.monotonic() + _ACTION_TIMEOUT_S
        while not _stopped():
            _sleep_cancellable(_POLL_S)
            st = joint_control.status()
            if st and not st.get("busy"):
                last = st.get("last_result") or {}
                if last.get("ok") is False:
                    return _failure("arm_release_failed", last.get("error") or "Release khớp tay thất bại")
                return {"ok": True}
            if time.monotonic() >= deadline:
                break
        if _stopped():
            return _failure("stopped", "đã dừng kịch bản")
        return _failure("arm_release_timeout", "hết thời gian chờ Release khớp tay")

    if action == "goto_pose":
        if not pose_name:
            return _failure("pose_required", "chưa chọn tư thế")
        res = joint_control.goto_pose(pose_name)
        if not res.get("ok"):
            return _failure("goto_pose_failed", res.get("error") or "không đi tới được tư thế")
        deadline = time.monotonic() + _ACTION_TIMEOUT_S
        while not _stopped():
            _sleep_cancellable(_POLL_S)
            st = joint_control.status()
            if st and not st.get("busy"):
                last = st.get("last_result") or {}
                if last.get("ok") is False:
                    return _failure("goto_pose_failed", last.get("error") or "đi tới tư thế thất bại")
                break
            if time.monotonic() >= deadline:
                return _failure("goto_pose_timeout", "hết thời gian chờ tay đi tới tư thế")
        if _stopped():
            return _failure("stopped", "đã dừng kịch bản")
        if settle_s > 0:
            _sleep_cancellable(settle_s)
        if _stopped():
            return _failure("stopped", "đã dừng kịch bản")
        return {"ok": True}

    if action == "box_grip_ik":
        # Y HỆT nút "Giải IK theo thùng detect" + "Áp dụng" ở panel Khớp tay
        # gộp làm một bước — xem drivers/box_grip_ik.py. KHÔNG tự Engage — cần
        # một khối "Bật (Engage)" TRƯỚC bước này trong kịch bản.
        audio_events.emit("graspStarted")
        try:
            status0 = joint_control.status()
            if not status0.get("engaged"):
                result = _failure(
                    "arm_engage_required",
                    "chưa Engage khớp tay — thêm khối Bật (Engage) trước bước này",
                )
            else:
                from drivers import box_grip_ik
                solved = box_grip_ik.solve()
                if not solved.get("ok"):
                    result = _failure(
                        "box_ik_failed", solved.get("error") or "không giải được IK theo thùng"
                    )
                else:
                    res = joint_control.goto_targets(solved["targets"], duration_s=2.0)
                    if not res.get("ok"):
                        result = _failure(
                            "send_ik_failed", res.get("error") or "không gửi được nghiệm IK xuống tay"
                        )
                    else:
                        result = {"ok": True}
                        deadline = time.monotonic() + _ACTION_TIMEOUT_S
                        while not _stopped():
                            _sleep_cancellable(_POLL_S)
                            st = joint_control.status()
                            if st and not st.get("busy"):
                                last = st.get("last_result") or {}
                                if last.get("ok") is False:
                                    result = _failure("send_ik_failed", last.get("error") or "áp dụng nghiệm IK thất bại")
                                break
                            if time.monotonic() >= deadline:
                                result = _failure("box_ik_timeout", "hết thời gian chờ áp dụng nghiệm IK")
                                break
                        if _stopped():
                            result = _failure("stopped", "đã dừng kịch bản")
                        elif result.get("ok") and settle_s > 0:
                            _sleep_cancellable(settle_s)
                            if _stopped():
                                result = _failure("stopped", "đã dừng kịch bản")
        except Exception:
            audio_events.emit("graspFailed")
            raise
        audio_events.emit("graspCompleted" if result.get("ok") else "graspFailed")
        return result

    return _failure("invalid_arm_action", f"hành động khớp tay không hợp lệ: {action}", action=action)


def _run_detection(params: dict) -> dict:
    action = params.get("action")
    if action not in ("start", "stop"):
        return _failure("invalid_detection_action", f"hành động nhận dạng không hợp lệ: {action}", action=action)
    res = foundationpose_dds.send_command(action)
    if not res.get("ok"):
        return _failure("detection_failed", res.get("error") or "không gửi được lệnh nhận dạng")
    if _stopped():
        return _failure("stopped", "đã dừng kịch bản")
    ack = foundationpose_dds.wait_for_command_ack(
        res["command_id"], _DETECTION_ACK_TIMEOUT_S, _stop_event,
    )
    if ack.get("stopped"):
        return _failure("stopped", "đã dừng kịch bản")
    if not ack.get("ok"):
        return _failure(
            "detection_worker_unavailable",
            ack.get("error") or "dịch vụ nhận dạng không phản hồi lệnh",
        )
    # The manual /foundationpose/start route emits this event itself. Script
    # execution calls the DDS driver directly, so it must restore the same
    # notification after the matching worker acknowledgement arrives.
    if action == "start":
        audio_events.emit("detectionStarted")
    return {"ok": True}


def _run_audio_mute(params: dict) -> dict:
    global _audio_muted_by_script
    action = params.get("action")
    if action not in ("mute", "unmute"):
        return _failure("invalid_mute_action", f"hành động tắt/mở âm thanh không hợp lệ: {action}", action=action)
    audio_events.set_muted(action == "mute")
    _audio_muted_by_script = action == "mute"
    return {"ok": True}


def _run_camera(params: dict) -> dict:
    action = params.get("action")
    if action not in ("on", "off"):
        return _failure("invalid_camera_action", f"hành động camera không hợp lệ: {action}", action=action)
    # D435i has no software power switch; keep an explicit error for old graphs.
    return _failure(
        "camera_control_unsupported",
        "camera không hỗ trợ bật/tắt bằng phần mềm; hãy dùng khối nhận dạng vật thể",
    )


def _run_livox_processing(params: dict) -> dict:
    """Bật/tắt voxel-downsample + density filter của LiDAR point cloud (xem
    drivers/livox_ros2.py's PROCESSING_ENABLED — mặc định TẮT). Đồng bộ,
    không cần chờ ack như khối "Nhận dạng vật thể" (chỉ đổi một cờ module,
    không qua DDS round-trip)."""
    action = params.get("action")
    if action not in ("on", "off"):
        return _failure(
            "invalid_livox_processing_action",
            f"hành động xử lý LiDAR không hợp lệ: {action}", action=action,
        )
    livox_ros2.set_processing_enabled(action == "on")
    return {"ok": True}


def _eval_condition(params: dict, variables: Optional[dict] = None) -> dict:
    condition_type = params.get("conditionType")
    condition_params = params.get("conditionParams") or {}
    if condition_type == "fsm_equals":
        try:
            st = locomotion.get_status()
            return {"ok": True, "value": st.get("fsm") == condition_params.get("fsmId")}
        except Exception:
            return {"ok": True, "value": False}
    if condition_type == "battery_below":
        try:
            from drivers import battery
            st = battery.get_battery()
            soc = st.get("soc")
            return {
                "ok": True,
                "value": isinstance(soc, (int, float)) and soc < condition_params.get("percent", 20),
            }
        except Exception:
            return {"ok": True, "value": False}
    if condition_type == "variable_compare":
        name = condition_params.get("name")
        if not _VARIABLE_NAME_RE.fullmatch(str(name or "")):
            return _failure("invalid_condition", "tên biến trong điều kiện không hợp lệ")
        if variables is None or name not in variables:
            return _failure("variable_not_found", f"biến chưa được tạo: {name}", name=name)
        operator = condition_params.get("operator")
        try:
            left = float(variables[name])
            right = float(condition_params.get("value"))
        except (TypeError, ValueError):
            return _failure("invalid_condition", "giá trị so sánh biến không hợp lệ")
        comparisons = {
            "eq": left == right,
            "ne": left != right,
            "lt": left < right,
            "lte": left <= right,
            "gt": left > right,
            "gte": left >= right,
        }
        if operator not in comparisons:
            return _failure("invalid_condition", f"phép so sánh không hợp lệ: {operator}")
        return {"ok": True, "value": comparisons[operator]}
    if condition_type == "always_true":
        return {"ok": True, "value": True}
    return _failure("invalid_condition", f"điều kiện không được hỗ trợ: {condition_type}")


def _run_vacuum_system(enabled):
    from drivers.extended_vacuum_hand import client
    result = client.set_system(enabled)
    if not result["ok"]:
        return _failure("vacuum_command_failed", f"Vacuum System {'ON' if enabled else 'OFF'} failed: {result['error']}", reason=result["error"])
    return result


_BLOCK_RUNNERS = {
    "vacuumSystemOn": lambda _params: _run_vacuum_system(True),
    "vacuumSystemOff": lambda _params: _run_vacuum_system(False),
    "goto": _run_goto,
    "alignBox": _run_align_box,
    "footprintProfile": _run_footprint_profile,
    "wait": _run_wait,
    "gesture": _run_gesture,
    "audio": _run_audio,
    "inspireHand": _run_inspire_hand,
    "armJoints": _run_arm_joints,
    "detection": _run_detection,
    "audioMute": _run_audio_mute,
    "camera": _run_camera,
    "livoxProcessing": _run_livox_processing,
}


def _validate_graph(graph: dict) -> dict:
    """Reject ambiguous, unreachable, cyclic, or unsupported client graphs."""
    nodes = graph.get("nodes")
    edges = graph.get("edges")
    if not isinstance(nodes, list) or not isinstance(edges, list):
        return _failure("invalid_graph", "kịch bản phải có nodes và edges dạng danh sách")

    by_id = {}
    starts = []
    special_blocks = {"if", "repeat", "while", "setVariable", "changeVariable"}
    supported = {"start", "stop", *special_blocks, *_BLOCK_RUNNERS.keys()}
    for node in nodes:
        node_id = node.get("id") if isinstance(node, dict) else None
        data = node.get("data") if isinstance(node, dict) else None
        block_type = data.get("blockType") if isinstance(data, dict) else None
        if not isinstance(node_id, str) or not node_id or not isinstance(block_type, str):
            return _failure("invalid_graph", "khối thiếu id hoặc blockType")
        if node_id in by_id:
            return _failure("duplicate_node", f"mã khối bị trùng: {node_id}", id=node_id)
        if block_type not in supported:
            return _failure("unsupported_block", f"loại khối không được hỗ trợ: {block_type}", block=block_type)
        by_id[node_id] = node
        params = data.get("params") or {}
        if block_type == "repeat":
            times = params.get("times")
            if isinstance(times, bool) or not isinstance(times, int) or not 0 <= times <= 1000:
                return _failure("invalid_loop_limit", "số lần lặp For phải từ 0 đến 1000")
        if block_type == "while":
            limit = params.get("maxIterations")
            if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 10000:
                return _failure("invalid_loop_limit", "giới hạn While phải từ 1 đến 10000")
        if block_type in ("setVariable", "changeVariable"):
            name = params.get("name")
            value = params.get("value" if block_type == "setVariable" else "delta")
            if not _VARIABLE_NAME_RE.fullmatch(str(name or "")):
                return _failure("invalid_variable_name", f"tên biến không hợp lệ: {name}")
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                return _failure("invalid_block_params", "giá trị biến không hợp lệ")
        if block_type == "footprintProfile" and params.get("profile") not in {"robot", "carrying"}:
            return _failure("invalid_footprint_profile", "cấu hình footprint không hợp lệ")
        if block_type == "start":
            starts.append(node_id)
    if len(starts) != 1:
        return _failure("no_start", "kịch bản phải có đúng một khối Bắt đầu")

    adjacency = {node_id: [] for node_id in by_id}
    output_keys = set()
    for edge in edges:
        if not isinstance(edge, dict):
            return _failure("invalid_edge", "cạnh kịch bản không hợp lệ")
        source, target = edge.get("source"), edge.get("target")
        if source not in by_id or target not in by_id or target == starts[0]:
            return _failure("invalid_edge", "cạnh trỏ tới khối không tồn tại hoặc quay về Bắt đầu")
        source_type = (by_id[source].get("data") or {}).get("blockType")
        handle = edge.get("sourceHandle")
        if source_type == "if":
            if handle not in ("true", "false"):
                return _failure("invalid_edge", "cạnh của khối Nếu phải thuộc nhánh Đúng hoặc Sai")
            output_key = (source, handle)
        elif source_type in ("repeat", "while"):
            if handle not in ("body", "done"):
                return _failure("invalid_edge", "cạnh của vòng lặp phải thuộc thân loop hoặc nhánh hoàn tất")
            output_key = (source, handle)
        else:
            if source_type == "stop" or handle not in (None, "out"):
                return _failure("invalid_edge", "cạnh ra của khối không hợp lệ")
            output_key = (source, "out")
        if output_key in output_keys:
            return _failure("invalid_edge", "mỗi đầu ra chỉ được nối tới một khối")
        output_keys.add(output_key)
        adjacency[source].append(target)

    for node_id, node in by_id.items():
        block_type = (node.get("data") or {}).get("blockType")
        if block_type in ("repeat", "while") and (node_id, "body") not in output_keys:
            return _failure("invalid_edge", "vòng lặp thiếu cạnh thân loop")

    visited = set()
    visiting = set()

    def walk(node_id: str) -> bool:
        if node_id in visiting:
            # Only Repeat/While nodes may close a cycle in the compiled tree.
            block_type = (by_id[node_id].get("data") or {}).get("blockType")
            return block_type in ("repeat", "while")
        if node_id in visited:
            return True
        visiting.add(node_id)
        for target in adjacency[node_id]:
            if not walk(target):
                return False
        visiting.remove(node_id)
        visited.add(node_id)
        return True

    if not walk(starts[0]):
        return _failure("graph_cycle", "kịch bản chứa vòng lặp")
    unreachable = next((node_id for node_id in by_id if node_id not in visited), None)
    if unreachable:
        return _failure("unreachable_node", f"không thể chạy tới khối: {unreachable}", id=unreachable)

    # Arm joint Engage giữ publisher rt/arm_sdk và subscriber lowstate sống
    # trong suốt thời gian được bật. Một kịch bản để quên Release sẽ giữ cứng
    # tay sau khi chạy xong và có thể tranh chấp với locomotion, vì vậy kiểm tra
    # theo từng đường chạy trước khi cho phép khởi động. Duyệt theo cặp
    # (node,state) để vòng Repeat/While hữu hạn không bị lặp vô hạn.
    def walk_arm(node_id: str, engaged: bool, seen: set) -> Optional[dict]:
        key = (node_id, engaged)
        if key in seen:
            return None
        seen.add(key)
        node = by_id[node_id]
        data = node.get("data") or {}
        block_type = data.get("blockType")
        params = data.get("params") or {}
        if block_type == "armJoints":
            action = params.get("action")
            if action == "engage":
                if engaged:
                    return _failure("arm_engage_without_release", "khối Engage khớp tay bị lặp trước khi Release", id=node_id)
                engaged = True
            elif action == "release":
                if not engaged:
                    return _failure("arm_release_without_engage", "khối Release khớp tay không có Engage tương ứng", id=node_id)
                engaged = False
        outgoing = adjacency[node_id]
        if not outgoing:
            if engaged:
                return _failure("arm_release_required", "kịch bản có Engage khớp tay nhưng thiếu khối Release", id=node_id)
            return None
        for target in outgoing:
            error = walk_arm(target, engaged, seen)
            if error:
                return error
        return None

    arm_error = walk_arm(starts[0], False, set())
    if arm_error:
        return arm_error
    return {"ok": True}


def _run_loop() -> None:
    global _thread, _running, _active_node_id, _run_msg, _run_msg_code
    global _run_error, _run_error_code, _run_error_params, _stop_event
    global _audio_muted_by_script

    try:
        start_node = next(
            (n for n in (_graph or {}).get("nodes") or [] if (n.get("data") or {}).get("blockType") == "start"),
            None,
        )
        if start_node is None:
            with _lock:
                _run_error = "Chưa có khối Bắt đầu"
                _run_error_code = "no_start"
            return

        current_id = _next_target(start_node["id"], None)
        if current_id is None:
            # Trước đây kết thúc ÂM THẦM khi khối Bắt đầu chưa nối sang bước
            # nào — người dùng bấm Chạy xong không có gì xảy ra cũng chẳng biết
            # vì sao. Báo lỗi rõ ra panel.
            with _lock:
                _run_error = "Khối Bắt đầu chưa nối sang bước kế tiếp"
                _run_error_code = "start_not_connected"
            return

        variables = {}
        loop_counts = {}
        executed_steps = 0
        while current_id and not _stopped():
            executed_steps += 1
            if executed_steps > _MAX_SCRIPT_STEPS:
                with _lock:
                    _run_error = "kịch bản vượt quá giới hạn số bước an toàn"
                    _run_error_code = "script_step_limit"
                    _run_error_params = {"count": _MAX_SCRIPT_STEPS}
                return
            node = _find_node(current_id)
            if node is None:
                with _lock:
                    _run_error = f"Đồ thị đứt cạnh — không tìm thấy khối '{current_id}'"
                    _run_error_code = "missing_node"
                    _run_error_params = {"id": current_id}
                return
            with _lock:
                _active_node_id = current_id

            data = node.get("data") or {}
            block_type = data.get("blockType")
            params = data.get("params") or {}
            handle = None
            outcome = {"ok": True}

            runner = _BLOCK_RUNNERS.get(block_type)
            if runner is not None:
                if block_type == "armJoints":
                    managed_motion.cancel_active()
                    locomotion.stop_follow(owner=_GOTO_OWNER)
                    deadline = time.monotonic() + 2.0
                    while managed_motion.status().get("active") and time.monotonic() < deadline:
                        time.sleep(0.05)
                    if managed_motion.status().get("active"):
                        outcome = _failure("motion_not_stopped", "không thể xác nhận robot đã đứng yên trước khi di chuyển khớp tay")
                    else:
                        outcome = runner(params)
                else:
                # Exception từ driver/lời gọi network KHÔNG được phép giết thread
                # mà quên trả `_running=False` (trước đây status() kẹt "running"
                # vĩnh viễn, start() bị chặn tới khi restart backend).
                    try:
                        outcome = runner(params)
                    except Exception as exc:  # noqa: BLE001
                        outcome = _failure("step_exception", f"lỗi không mong muốn ở bước '{block_type}': {exc}", block=block_type)
            elif block_type == "if":
                condition = _eval_condition(params, variables)
                if condition.get("ok"):
                    handle = "true" if condition.get("value") else "false"
                else:
                    outcome = condition
            elif block_type == "repeat":
                times = int(params.get("times", 0))
                count = loop_counts.get(current_id, 0)
                if count < times:
                    loop_counts[current_id] = count + 1
                    handle = "body"
                else:
                    loop_counts.pop(current_id, None)
                    handle = "done"
            elif block_type == "while":
                condition = _eval_condition(params, variables)
                if not condition.get("ok"):
                    outcome = condition
                elif condition.get("value"):
                    count = loop_counts.get(current_id, 0) + 1
                    limit = int(params.get("maxIterations", 100))
                    if count > limit:
                        outcome = _failure(
                            "loop_limit_exceeded",
                            f"vòng While đạt giới hạn an toàn {limit} lần",
                            count=limit,
                        )
                    else:
                        loop_counts[current_id] = count
                        handle = "body"
                else:
                    loop_counts.pop(current_id, None)
                    handle = "done"
            elif block_type == "setVariable":
                variables[params.get("name")] = float(params.get("value", 0))
            elif block_type == "changeVariable":
                name = params.get("name")
                if name not in variables:
                    outcome = _failure("variable_not_found", f"biến chưa được tạo: {name}", name=name)
                else:
                    variables[name] += float(params.get("delta", 0))
            elif block_type != "stop":
                outcome = _failure(
                    "unsupported_block", f"loại khối không được hỗ trợ: {block_type}", block=block_type,
                )

            if not outcome.get("ok"):
                with _lock:
                    _run_error = outcome.get("error") or "Lỗi khi chạy bước"
                    _run_error_code = outcome.get("error_code") or "step_failed"
                    _run_error_params = outcome.get("error_params")
                return
            current_id = _next_target(current_id, handle)
    except Exception as exc:  # noqa: BLE001
        with _lock:
            _run_error = f"Lỗi không mong muốn khi chạy kịch bản: {exc}"
            _run_error_code = "script_exception"
            _run_error_params = None
    finally:
        if _audio_muted_by_script:
            audio_events.set_muted(False)
            _audio_muted_by_script = False
        with _lock:
            finished_error = _run_error
            was_stopped = _stopped()
            _active_node_id = None
            _running = False
            _stop_event = None
            _thread = None
        if finished_error:
            audio_events.emit("taskFailed")
        elif not was_stopped:
            audio_events.emit("taskCompleted")


def start(graph: dict) -> dict:
    """Chạy một kịch bản mới. graph = {"nodes": [...], "edges": [...]}."""
    global _graph, _thread, _running, _active_node_id, _run_msg, _run_msg_code
    global _run_error, _run_error_code, _run_error_params, _stop_event, _align_progress

    if not isinstance(graph, dict):
        return _failure("invalid_graph", "kịch bản không hợp lệ")
    validation = _validate_graph(graph)
    if not validation.get("ok"):
        return validation

    with _lock:
        # Cờ _running chỉ trả False khi thread cũ THẬT SỰ đã kết thúc (xem
        # finally trong _run_loop + stop()) — nếu thread trước còn kẹt ở lời
        # gọi driver dài thì chặn start mới, tuyệt đối không chạy hai kịch
        # bản song song cùng điều khiển robot.
        if _running:
            return _failure("already_running", "kịch bản khác đang chạy — dừng trước")
        _graph = graph
        _stop_event = threading.Event()
        _running = True
        _active_node_id = None
        _run_msg = None
        _run_msg_code = None
        _run_error = None
        _run_error_code = None
        _run_error_params = None
        _align_progress = None
        _thread = threading.Thread(target=_run_loop, daemon=True)
        thread = _thread

    # Xếp "Task started" trước khi thread có thể hoàn thành một graph rất
    # ngắn, giữ đúng thứ tự thông báo.
    audio_events.emit("taskStarted")
    thread.start()

    return {"ok": True}


def stop() -> dict:
    global _thread, _running, _run_msg, _run_msg_code
    with _lock:
        ev = _stop_event
        t = _thread
    if ev is not None:
        ev.set()
    if t is not None and t.is_alive():
        managed_motion.cancel_active()
        t.join(timeout=2.0)
    locomotion.stop_follow(owner=_GOTO_OWNER)
    with _lock:
        if t is None or not t.is_alive():
            # Thread đã chết thật — dọn trạng thái sạch.
            _thread = None
            _running = False
        else:
            # Vẫn sống sau timeout join (kẹt ở lời gọi driver/network dài):
            # GIỮ nguyên _running=True/_thread để status() trung thực và
            # start() tiếp tục bị chặn tới khi thread tự thoát. Event đã set
            # nên thread sẽ kết thúc ngay khi thoát khỏi lời gọi kẹt — KHÔNG
            # ép _running=False ở đây như bản cũ (từng cho phép start() mới
            # chạy song song thread zombie còn giữ owner="script").
            _run_msg = "Đang dừng kịch bản…"
            _run_msg_code = "stopping"
    return {"ok": True}


def status() -> dict:
    with _lock:
        return {
            "running": _running,
            "active_node_id": _active_node_id,
            "msg": _run_msg,
            "msg_code": _run_msg_code,
            "error": _run_error,
            "error_code": _run_error_code,
            "error_params": _run_error_params,
            "align_progress": _align_progress,
        }
