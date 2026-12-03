"""Điều phối lời nói TTS hoặc file âm thanh theo sự kiện robot.

Mọi driver chỉ phát *event id* qua :func:`emit`; module này chịu trách nhiệm
đọc file người dùng đã chọn, chống lặp, xếp ưu tiên và không để một thông báo
thường che cảnh báo an toàn. Hàng đợi cố ý ngắn và mỗi mục có hạn dùng: robot
không được đọc lại một trạng thái đã xảy ra từ nhiều giây trước.
"""

from __future__ import annotations

import heapq
import threading
import time
from dataclasses import dataclass, field
from typing import Dict, Optional


@dataclass(frozen=True)
class EventSpec:
    default_file: str
    cue: str = "info"
    priority: int = 30
    cooldown_s: float = 2.0
    ttl_s: float = 8.0


# priority >= INTERRUPT_PRIORITY được quyền dừng file/PTT đang chiếm loa.
INTERRUPT_PRIORITY = 80
MAX_QUEUE = 16

TTS_VALUE = "__tts__"

# Chỉ dùng để nâng cấp state.json đã lưu từ phiên bản phát voice-pack WAV.
# So khớp từng event giúp giữ nguyên mọi file người dùng đã tự chọn.
LEGACY_DEFAULT_FILES = {
    "navigationStarted": "Stand clear robot is moving",
    "obstacleDetected": "Obstacle detected ahead",
    "routeReplanning": "Replanning route",
    "pathNotFound": "No safe path found motion stopped",
    "tooCloseToObstacle": "Robot is too close to an obstacle",
    "obstacleCleared": "Obstacle cleared resuming motion",
    "planningRoute": "Calculating a route please wait",
    "destinationReached": "Destination reached",
    "emergencyStop": "Emergency stop activated",
    "detectionStarted": "Detecting objects",
    "targetAcquired": "Target acquired",
    "targetLost": "Target lost",
    "graspStarted": "Grasping object",
    "graspCompleted": "Object grasped",
    "graspFailed": "Unable to grasp object",
    "solvingArmIk": "Solving arm position please wait",
    "taskStarted": "Task started",
    "taskCompleted": "Task completed",
    "taskFailed": "Task failed",
    "batteryLow": "Low battery",
    "batteryCritical": "Critical battery level",
    "chargingStarted": "Charging started",
    "chargingComplete": "Charging complete",
    "wifiConnectionLost": "Wi-Fi connection lost",
    "wifiConnectionRestored": "Wi-Fi connection restored",
    "cameraConnectionLost": "Camera connection lost",
    "cameraConnectionRestored": "Camera connection restored",
    "robotConnectionLost": "Robot connection lost",
    "robotConnectionRestored": "Robot connection restored",
    "localizationLost": "Localization lost",
    "localizationRestored": "Localization restored",
    "motorTempHigh": "Motor temperature high",
}

EVENT_SPECS: Dict[str, EventSpec] = {
    # Di chuyển / lập đường
    "navigationStarted": EventSpec(TTS_VALUE, "warning", 50, 4, 8),
    "obstacleDetected": EventSpec(TTS_VALUE, "warning", 75, 3, 6),
    "routeReplanning": EventSpec(TTS_VALUE, "warning", 55, 2, 5),
    "pathNotFound": EventSpec(TTS_VALUE, "critical", 85, 5, 12),
    "tooCloseToObstacle": EventSpec(TTS_VALUE, "warning", 75, 5, 8),
    "obstacleCleared": EventSpec(TTS_VALUE, "success", 45, 3, 6),
    # Câu chêm khi robot đứng yên chờ tính toán (path_planner.plan_to()) — im
    # lặng quá lâu dễ khiến người vận hành tưởng máy treo.
    "planningRoute": EventSpec(TTS_VALUE, "info", 30, 3, 6),
    "destinationReached": EventSpec(TTS_VALUE, "success", 35, 3, 8),
    "emergencyStop": EventSpec(TTS_VALUE, "critical", 100, 2, 15),
    # Nhận dạng / thao tác vật thể
    "detectionStarted": EventSpec(TTS_VALUE, "info", 25, 3, 6),
    "targetAcquired": EventSpec(TTS_VALUE, "success", 35, 3, 6),
    "targetLost": EventSpec(TTS_VALUE, "warning", 55, 5, 8),
    # Câu chêm trong các pha đứng chờ đo/tính của căn thùng. Cooldown dài để
    # feedback nhiều lần không biến thành lời nói lặp liên tục.
    "alignmentMeasuring": EventSpec(TTS_VALUE, "info", 22, 30, 10),
    "alignmentAdjusting": EventSpec(TTS_VALUE, "info", 22, 30, 10),
    "alignmentRecalculating": EventSpec(TTS_VALUE, "info", 24, 30, 10),
    "alignmentVerifying": EventSpec(TTS_VALUE, "info", 22, 30, 8),
    "graspStarted": EventSpec(TTS_VALUE, "info", 40, 3, 8),
    "graspCompleted": EventSpec(TTS_VALUE, "success", 35, 3, 8),
    "graspFailed": EventSpec(TTS_VALUE, "warning", 75, 3, 10),
    # Câu chêm khi đứng yên chờ giải IK theo thùng (box_grip_ik.solve()).
    "solvingArmIk": EventSpec(TTS_VALUE, "info", 30, 3, 8),
    # Kịch bản
    "taskStarted": EventSpec(TTS_VALUE, "info", 20, 2, 5),
    "taskCompleted": EventSpec(TTS_VALUE, "success", 25, 2, 8),
    "taskFailed": EventSpec(TTS_VALUE, "warning", 70, 2, 10),
    # Trạng thái hệ thống
    "batteryLow": EventSpec(TTS_VALUE, "warning", 65, 300, 20),
    "batteryCritical": EventSpec(TTS_VALUE, "critical", 90, 120, 30),
    "chargingStarted": EventSpec(TTS_VALUE, "info", 30, 10, 10),
    "chargingComplete": EventSpec(TTS_VALUE, "success", 30, 60, 15),
    "wifiConnectionLost": EventSpec(TTS_VALUE, "critical", 85, 10, 8),
    "wifiConnectionRestored": EventSpec(TTS_VALUE, "success", 40, 10, 10),
    "cameraConnectionLost": EventSpec(TTS_VALUE, "critical", 85, 10, 8),
    "cameraConnectionRestored": EventSpec(TTS_VALUE, "success", 40, 10, 10),
    "robotConnectionLost": EventSpec(TTS_VALUE, "critical", 85, 10, 8),
    "robotConnectionRestored": EventSpec(TTS_VALUE, "success", 40, 10, 10),
    "localizationLost": EventSpec(TTS_VALUE, "critical", 85, 10, 15),
    "localizationRestored": EventSpec(TTS_VALUE, "success", 40, 10, 10),
    "motorTempHigh": EventSpec(TTS_VALUE, "critical", 90, 120, 20),
}


def default_mappings() -> dict:
    return {event: spec.default_file for event, spec in EVENT_SPECS.items()}


@dataclass(order=True)
class _QueuedEvent:
    sort_priority: int
    seq: int
    event: str = field(compare=False)
    file_name: str = field(compare=False)
    priority: int = field(compare=False)
    expires_at: float = field(compare=False)


_cond = threading.Condition()
_queue = []
_pending = set()
_last_accepted: Dict[str, float] = {}
_playing_event: Optional[str] = None
_seq = 0
_thread: Optional[threading.Thread] = None
_stop_event = threading.Event()

# Debounce mất target: một frame/poll lỗi thoáng qua không được đọc "Target
# lost". Acquired được báo ngay khi tracking xuất hiện trở lại.
TARGET_LOST_CONFIRM_S = 2.0
_target_visible: Optional[bool] = None
_target_missing_since: Optional[float] = None

# Cờ tắt/mở TOÀN BỘ audio events (khối "Tắt âm thanh" trong Kịch bản, xem
# script_runner.py's _run_audio_mute). CHỦ Ý để in-memory, KHÔNG lưu vào
# state_store: restart backend luôn về unmuted, tránh kẹt câm vĩnh viễn nếu
# quên bật lại. Không đụng tới audioAlerts (file-cho-từng-sự-kiện) — chỉ là
# một cổng chặn thêm vào trước khi emit() xét tới file/cooldown/queue.
_muted = False


def set_muted(flag: bool) -> None:
    global _muted
    _muted = bool(flag)


def _configured_file(event: str) -> Optional[str]:
    try:
        import state_store
        mapping = state_store.get_section("audioAlerts") or {}
    except Exception:
        mapping = {}
    value = mapping.get(event, EVENT_SPECS[event].default_file)
    return value if isinstance(value, str) and value.strip() else None


def start() -> None:
    global _thread
    with _cond:
        if _thread is not None and _thread.is_alive():
            return
        _stop_event.clear()
        _thread = threading.Thread(
            target=_worker, daemon=True, name="audio-events",
        )
        _thread.start()


def stop() -> None:
    global _thread, _target_visible, _target_missing_since, _playing_event
    _stop_event.set()
    with _cond:
        _cond.notify_all()
        thread = _thread
    if thread is not None and thread is not threading.current_thread():
        thread.join(timeout=2.0)
    with _cond:
        _thread = None
        _queue.clear()
        _pending.clear()
        _last_accepted.clear()
        _playing_event = None
        _target_visible = None
        _target_missing_since = None


def emit(event: str, *, force: bool = False) -> dict:
    """Xếp một sự kiện để phát, trả ngay và không chặn driver gọi nó."""
    spec = EVENT_SPECS.get(event)
    if spec is None:
        return {"ok": False, "error": f"sự kiện âm thanh không hợp lệ: {event}"}
    if _muted:
        return {"ok": True, "queued": False, "muted": True, "event": event}
    file_name = _configured_file(event)
    if not file_name:
        return {"ok": True, "queued": False, "muted": True, "event": event}

    start()
    now = time.monotonic()
    global _seq
    # ``audio.play_pcm`` returns as soon as its worker is started.  Therefore
    # _playing_event may already be cleared while the G1 is still speaking.
    # Check the actual playback name too, otherwise a repeated sensor event
    # can queue the same first/last sentence behind the one currently playing.
    try:
        from . import audio
        playing_name = str(audio.get_play_state().get("name") or "")
        if playing_name == f"tts:{event}":
            return {"ok": True, "queued": False, "playing": True, "event": event}
    except Exception:
        pass
    with _cond:
        # A long TTS/file must not be queued again just because the producer
        # keeps reporting the same state while the first announcement is
        # still playing.  The existing cooldown protects the queue; this
        # guard also covers the interval after the item leaves `_pending`.
        if event == _playing_event:
            return {"ok": True, "queued": False, "playing": True, "event": event}
        if not force and now - _last_accepted.get(event, float("-inf")) < spec.cooldown_s:
            return {"ok": True, "queued": False, "cooldown": True, "event": event}
        if event in _pending:
            return {"ok": True, "queued": False, "pending": True, "event": event}
        if len(_queue) >= MAX_QUEUE:
            # Bỏ mục ít quan trọng nhất; nếu mục mới còn thấp hơn thì bỏ mục mới.
            lowest = max(_queue, key=lambda item: item.sort_priority)
            if spec.priority <= lowest.priority:
                return {"ok": True, "queued": False, "queue_full": True, "event": event}
            _queue.remove(lowest)
            heapq.heapify(_queue)
            _pending.discard(lowest.event)
        _seq += 1
        heapq.heappush(_queue, _QueuedEvent(
            -spec.priority, _seq, event, file_name, spec.priority, now + spec.ttl_s,
        ))
        _pending.add(event)
        _last_accepted[event] = now
        _cond.notify()
    return {"ok": True, "queued": True, "event": event, "file": file_name}


def _interrupt_current_audio() -> None:
    from . import audio
    # Cảnh báo khẩn thắng cả file thường lẫn push-to-talk.
    try:
        if audio.get_audio().get("user_mic_streaming"):
            audio.stop_mic_stream()
    except Exception:
        pass
    try:
        if audio.get_play_state().get("playing"):
            audio.stop_play()
    except Exception:
        pass


def _worker() -> None:
    from . import audio, tts
    global _playing_event

    while not _stop_event.is_set():
        with _cond:
            while not _queue and not _stop_event.is_set():
                _cond.wait(timeout=1.0)
            if _stop_event.is_set():
                return
            item = heapq.heappop(_queue)
            _pending.discard(item.event)

        while not _stop_event.is_set():
            now = time.monotonic()
            if now >= item.expires_at:
                break
            # Một cảnh báo quan trọng hơn có thể tới trong lúc mục hiện tại
            # đang chờ loa rảnh. Đổi sang mục đó ngay để E-stop/path failure
            # không bị kẹt sau thông báo thường đã pop khỏi heap.
            with _cond:
                if _queue and _queue[0].priority > item.priority:
                    heapq.heappush(_queue, item)
                    _pending.add(item.event)
                    item = heapq.heappop(_queue)
                    _pending.discard(item.event)
            play = audio.get_play_state()
            mic_active = bool(audio.get_audio().get("user_mic_streaming"))
            if (audio.is_xiaozhi_conversation_active()
                    and (item.priority < INTERRUPT_PRIORITY
                         or item.event in {"cameraConnectionLost", "cameraConnectionRestored"})):
                _stop_event.wait(0.1)
                continue
            if not play.get("playing") and not mic_active and not audio.is_xiaozhi_playback_active():
                with _cond:
                    _playing_event = item.event
                    # Collapse an event that was emitted again while the
                    # previous copy was starting/playing.  This is especially
                    # important for polling-based warnings such as obstacle,
                    # localization and connection alerts.
                    duplicates = [queued for queued in _queue if queued.event == item.event]
                    for queued in duplicates:
                        _queue.remove(queued)
                        _pending.discard(queued.event)
                    if duplicates:
                        heapq.heapify(_queue)
                if item.file_name == TTS_VALUE:
                    try:
                        import state_store
                        locale = state_store.get_section("locale") or "vi"
                        pcm, meta = tts.render_event(
                            item.event, EVENT_SPECS[item.event].cue, locale,
                        )
                        # Rendering may take seconds. Recheck ownership after
                        # it completes so a newly started conversation wins.
                        if (audio.is_xiaozhi_conversation_active()
                                and (item.priority < INTERRUPT_PRIORITY
                                     or item.event in {"cameraConnectionLost", "cameraConnectionRestored"})):
                            _stop_event.wait(0.1)
                            continue
                        result = audio.play_pcm(pcm, name=f"tts:{item.event}")
                        result.update(meta)
                    except Exception as exc:
                        result = {"ok": False, "error": f"TTS lỗi: {exc}"}
                else:
                    result = audio.play_from_library(item.file_name)
                if result.get("ok"):
                    break
                error = str(result.get("error") or "")
                # Một nguồn khác vừa chiếm loa giữa hai lần kiểm tra — thử lại
                # tới TTL; lỗi file/AudioClient thì không lặp vô ích.
                transient = (
                    "đang phát" in error
                    or "stream mic" in error
                    or "AudioClient chưa sẵn sàng" in error
                    or "đang phát Xiaozhi" in error
                )
                if not transient:
                    print(f"[audio-events] {item.event}: {error or 'không phát được'}")
                    break
            elif play.get("playing") and (item.priority >= INTERRUPT_PRIORITY or (
                play.get("playing")
                and not str(play.get("name") or "").startswith("tts:")
            )):
                # User/library audio is deliberately lowest priority. Any
                # queued robot event may preempt it; safety events still use
                # INTERRUPT_PRIORITY to preempt other system playback too.
                _interrupt_current_audio()
                continue
            _stop_event.wait(0.1)
        with _cond:
            if _playing_event == item.event:
                _playing_event = None


def observe_target(visible: bool, *, now: Optional[float] = None) -> None:
    """Nhận trạng thái FoundationPose từ proxy và phát acquired/lost theo cạnh."""
    global _target_visible, _target_missing_since
    ts = time.monotonic() if now is None else now
    visible = bool(visible)
    if visible:
        if _target_visible is not True:
            emit("targetAcquired")
        _target_visible = True
        _target_missing_since = None
        return
    if _target_visible is None:
        return  # chưa từng thấy target — startup/offline không phải "mất target"
    if _target_visible is True:
        if _target_missing_since is None:
            _target_missing_since = ts
            return
        if ts - _target_missing_since < TARGET_LOST_CONFIRM_S:
            return
        _target_visible = False
        _target_missing_since = None
        emit("targetLost")
