"""
state_store.py — Persistent application state (JSON file) with revision tracking.

Manages a single state.json file with debounced auto-save.
Backend is the single source of truth. Frontend syncs via SSE.

State categories:
  - shared: synced across all frontends (camera, processing, visual, etc.)
  - meta: revision counter, timestamps (never sent to frontend as-is)
  - sensor: transient data from robot (NOT persisted, NOT in state.json)
"""

import copy
import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

import httpx

_STATE_DIR = Path(__file__).parent
_STATE_FILE = _STATE_DIR / "state.json"
_lock = threading.Lock()
_revision: int = 0
_dirty = False
_save_timer: Optional[threading.Timer] = None
_on_state_change: Optional[Callable] = None  # broadcast callback

# Keys that are persisted to state.json
_PERSISTED_KEYS = {"locale", "visual", "sidebar", "partColors", "camera", "processing", "maps", "audioAlerts",
                    "boxTargetSizeM", "mappingVisual", "mappingPanels", "cloudAlign", "speechOverrides"}

# Default state — all sections with sane defaults
_DEFAULTS: Dict[str, Any] = {
    "locale": "vi",
    "visual": {
        "autoRotate": True,
        "rotateSpeed": 0.5,
        "fov": 50,
        "robotMesh": "G1.urdf",
        "modelEdges": True,
        "bodyColor": "#d4d4d8",
        "darkColor": "#27272a",
        "edgeColor": "#000000",
        "bgColor": "#1a1a2e",
        "exposure": 1.32,
        "envIntensity": 0.72,
        "sparkles": True,
        "sparklesOpacity": 0.4,
        "showGrid": True,
        "gridCellSize": 0.3,
        "gridCellThickness": 0.6,
        "gridCellColor": "#ffffff",
        "gridSectionSize": 1.5,
        "gridSectionThickness": 1.2,
        "gridSectionColor": "#ffffff",
        "gridFadeDistance": 15,
        "gridFadeStrength": 1.2,
        "gridInfinite": True,
        "gridFollowCamera": False,
        "showSkeleton": False,
        "showJointLabels": False,
        "showJointAxes": False,
        "jointAxisScale": 0.03,
        "trail": {"enabled": False, "opacity": 0.4, "duration": 2000},
        "arrows": False,
        "legend": True,
        "showMid360Fov": True,
        "showD435iFov": True,
        "showD435iColorFov": False,
        "showFovFaces": True,
        "showFovLabels": True,
        "showMergedFov": False,
        "showPerceptionFloorRings": True,
        "showDepthPoints": False,
        "showLivoxPoints": True,
        "showOccupancyGrid": False,
        "showObstacles": True,
        "showObstacleBBox": False,
        "showSegmentation": False,
        "showMap": True,
        "showD435iDepthHud": True,
        "perceptionRange": 10,
        "perceptionOpacity": 0.6,
    },
    "sidebar": {"open": True, "width": 320},
    "partColors": {},
    "camera": {
        "activeId": "d435i_head",
        "power": False,
    },
    "processing": {
        "obstacle_min_height": 0.05,
        "obstacle_max_distance": 8.0,
        "obstacle_min_distance": 0.20,
    },
    # Thư viện map — đồng bộ giữa mọi frontend qua SSE.
    #   activeId: map đang xem (None = xem map live của SLAM)
    #   mode: "live" | "archive"
    #   libraryRev: tăng mỗi khi thư viện đổi → client refetch danh sách
    "maps": {
        "activeId": None,
        "mode": "live",
        "sessionName": "",
        "sessionStartedAt": 0,
        "libraryRev": 0,
    },
    # Nguồn âm thanh theo sự kiện. "__tts__" = câu trong speech_catalog.py;
    # None/"" = tắt; tên khác = WAV người dùng chọn trong thư viện.
    "audioAlerts": {
        "navigationStarted": "__tts__",
        "obstacleDetected": "__tts__",
        "routeReplanning": "__tts__",
        "pathNotFound": "__tts__",
        "tooCloseToObstacle": "__tts__",
        "obstacleCleared": "__tts__",
        "planningRoute": "__tts__",
        "destinationReached": "__tts__",
        "emergencyStop": "__tts__",
        "detectionStarted": "__tts__",
        "targetAcquired": "__tts__",
        "targetLost": "__tts__",
        "alignmentMeasuring": "__tts__",
        "alignmentAdjusting": "__tts__",
        "alignmentRecalculating": "__tts__",
        "alignmentVerifying": "__tts__",
        "graspStarted": "__tts__",
        "graspCompleted": "__tts__",
        "graspFailed": "__tts__",
        "solvingArmIk": "__tts__",
        "taskStarted": "__tts__",
        "taskCompleted": "__tts__",
        "taskFailed": "__tts__",
        "batteryLow": "__tts__",
        "batteryCritical": "__tts__",
        "chargingStarted": "__tts__",
        "chargingComplete": "__tts__",
        "wifiConnectionLost": "__tts__",
        "wifiConnectionRestored": "__tts__",
        "cameraConnectionLost": "__tts__",
        "cameraConnectionRestored": "__tts__",
        "robotConnectionLost": "__tts__",
        "robotConnectionRestored": "__tts__",
        "localizationLost": "__tts__",
        "localizationRestored": "__tts__",
        "motorTempHigh": "__tts__",
    },
    # Kích thước thùng [x,y,z] mét dùng chung Arm IK/Mapping (client, xem
    # frontend/src/core/robot/boxTargetSize.js) — nhân bản ở đây CHỈ để
    # drivers/box_grip_ik.py (chạy trong script kịch bản, không có trình
    # duyệt để đọc localStorage) đọc được cùng giá trị người dùng đã chỉnh ở
    # trang Arm IK. Mặc định KHỚP armIk.js's DEFAULT_BOX_SIZE.
    "boxTargetSizeM": [0.24, 0.36, 0.15],
    # Cài đặt hiển thị trang Mapping (panel "Lớp hiển thị", MappingViewer3D.jsx).
    # KHÔNG chung với "visual" của trang Pose — hai trang có thể muốn giá trị
    # khác nhau. Mặc định KHỚP MAPPING_VISUAL_DEFAULTS (mappingVisualDefaults.js).
    # Giờ lưu/đồng bộ trên BACKEND (nguồn sự thật) thay vì localStorage.
    "mappingVisual": {
        "showLivox": False,
        "showFov": False,
        "showGrid": False,
        "showRobot": False,
        "showSkeleton": False,
        "showCostmap3d": False,
        "livoxOpacity": 0.9,
        "depthOpacity": 0.9,
        "fovOpacity": 0.45,
        "fovShowLabels": False,
        "fovShowFloorRings": True,
        "robotEdges": False,
        "bodyColor": "#5c6b7f",
        "skeletonBoneGlow": False,
        "skeletonJointRadius": 0.0065,
        "skeletonShowLabels": False,
        "showJointAxes": False,
        "jointAxisScale": 0.08,
        "gridCellSize": 0.5,
        "gridFadeDistance": 30,
        "costmapOpacity": 0.75,
    },
    # Trạng thái mở/đóng các panel trang Mapping (Map 2D, Điều khiển, Camera,
    # Lớp hiển thị, Âm thanh, Khớp tay, Tay Inspire, Kịch bản) — MappingViewer3D.jsx.
    # Mặc định KHỚP MAPPING_PANELS_DEFAULTS (mappingPanelsDefaults.js). Lưu trên
    # BACKEND (nguồn sự thật) để giữ nguyên khi tải lại trang.
    "mappingPanels": {
        "showMap2d": True,
        "showDrive": False,
        "showCamera": False,
        "showLayers": False,
        "showAudio": False,
        "showJoints": False,
        "showHand": False,
        "showVacuumHand": False,
        "showScript": False,
    },
    # Câu thoại TTS tuỳ chỉnh theo sự kiện — xem drivers/speech_catalog.py's
    # get_message()/get_catalog(). Key phẳng "{locale}:{eventKey}" (KHÔNG lồng
    # 2 cấp) vì apply_patch() chỉ merge nông một cấp — lồng 2 cấp sẽ làm patch
    # một ngôn ngữ XOÁ SẠCH override của ngôn ngữ đó thay vì chỉ sửa một event.
    # Rỗng/thiếu key = dùng câu mặc định trong speech_catalog.MESSAGES.
    "speechOverrides": {},
    # Căn chỉnh cloud (useCloudAlign.js) — vị trí/hướng gốc cảm biến trong scene
    # mapping. Đặc trưng theo máy (phụ thuộc cách lắp LiDAR/dashcam vật lý) nên
    # giờ lưu/đồng bộ trên BACKEND thay vì localStorage. Mặc định KHỚP DEFAULT_ALIGN.
    "cloudAlign": {
        "x": -0.00396,
        "y": 0.0,
        "z": 0.84086,
        "rollDeg": 0.0,
        "pitchDeg": 0.0,
        "yawDeg": 0.0,
        "useImu": True,
    },
}


def _load_raw() -> Dict[str, Any]:
    """Load raw state from disk, merging with defaults."""
    try:
        with open(_STATE_FILE, "r", encoding="utf-8") as f:
            saved = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        saved = {}

    merged = dict(_DEFAULTS)
    for key, default_val in _DEFAULTS.items():
        if key in saved:
            if isinstance(default_val, dict) and isinstance(saved[key], dict):
                saved_section = saved[key]
                # Schema âm thanh cũ chỉ có 3 key và thường đang trỏ vào
                # notification/file dài không đúng nghĩa. Khi nhận đúng dấu
                # vết schema đó, chuyển trọn bộ sang mapping sự kiện mới; các
                # cấu hình schema mới vẫn merge bình thường và giữ tuỳ chọn
                # mute/file riêng của người dùng.
                if (key == "audioAlerts"
                        and "obstacleBlocked" in saved_section
                        and "navigationStarted" not in saved_section):
                    saved_section = {}
                elif key == "audioAlerts":
                    # Voice-pack cũ được thay bằng TTS theo key. Chỉ đổi đúng
                    # tên mặc định cũ; WAV do người dùng chọn vẫn được giữ.
                    try:
                        from drivers.audio_events import LEGACY_DEFAULT_FILES
                        saved_section = dict(saved_section)
                        for event, old_file in LEGACY_DEFAULT_FILES.items():
                            if saved_section.get(event) == old_file:
                                saved_section[event] = "__tts__"
                    except ImportError:
                        pass
                merged[key] = {**default_val, **saved_section}
            else:
                merged[key] = saved[key]
    return merged


def _schedule_save():
    """Debounced save — waits 500ms after last mutation, then writes."""
    global _dirty, _save_timer
    _dirty = True
    if _save_timer is not None:
        _save_timer.cancel()
    _save_timer = threading.Timer(0.5, _do_save)
    _save_timer.daemon = True
    _save_timer.start()


def _do_save():
    """Write current shared state to disk (atomic write)."""
    global _dirty
    with _lock:
        state = _load_raw()
        _dirty = False
    try:
        tmp = _STATE_FILE.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2, ensure_ascii=False)
        tmp.replace(_STATE_FILE)
    except OSError as exc:
        print(f"[state] save failed: {exc}")


def _broadcast(patch: Dict[str, Any], revision: int, full_state: Dict[str, Any]):
    """Notify the event bus of a state change."""
    if _on_state_change is not None:
        try:
            _on_state_change(patch, revision, full_state)
        except Exception as e:
            print(f"[state] broadcast error: {e}")


# --- Public API ---

def set_change_callback(callback: Optional[Callable]):
    """Set the broadcast callback. Called when shared state changes.

    Signature: callback(patch, revision, full_state)
    """
    global _on_state_change
    _on_state_change = callback


def get_revision() -> int:
    """Get current state revision."""
    with _lock:
        return _revision


def get_full_snapshot() -> Dict[str, Any]:
    """Get full state including revision. Thread-safe copy."""
    with _lock:
        state = _load_raw()
        return {
            "revision": _revision,
            "sharedState": copy.deepcopy(state),
            "updatedAt": datetime.now(timezone.utc).isoformat(),
        }


def get_shared_state() -> Dict[str, Any]:
    """Get shared state as a deep copy."""
    with _lock:
        return copy.deepcopy(_load_raw())


def get_section(section: str) -> Any:
    """Read a single section. Returns a copy."""
    with _lock:
        state = _load_raw()
    val = state.get(section)
    if isinstance(val, dict):
        return copy.deepcopy(val)
    return val


def apply_patch(patch: Dict[str, Any],
                expected_revision: Optional[int] = None,
                client_id: str = "") -> Tuple[Dict[str, Any], Optional[str]]:
    """Apply a merge-patch to shared state with revision tracking.

    Args:
        patch: Fields to merge into shared state.
        expected_revision: If provided, conflict if current revision != expected.
        client_id: Identifier for the originating client.

    Returns:
        (result_dict, error_or_none)
        On success: {"ok": True, "revision": N, "sharedState": {...}, "updatedAt": "..."}
        On conflict: {"ok": False, "revision": N, "sharedState": {...},
                      "error": "revision conflict"}
        On failure: {"ok": False, "error": "message"}
    """
    global _revision
    with _lock:
        # Check expected revision
        if expected_revision is not None and expected_revision != _revision:
            state = copy.deepcopy(_load_raw())
            return {
                "ok": False,
                "revision": _revision,
                "sharedState": state,
                "error": "revision conflict",
                "updatedAt": datetime.now(timezone.utc).isoformat(),
            }, None

        # Validate: don't allow overwriting revision or meta fields
        forbidden = {"revision", "updatedAt", "_meta"}
        for key in forbidden:
            if key in patch:
                del patch[key]

        # Load current state
        state = _load_raw()
        old_state = copy.deepcopy(state)

        # Apply patch (deep merge for dict values)
        actual_patch: Dict[str, Any] = {}
        for key, val in patch.items():
            if key not in _PERSISTED_KEYS and key not in state:
                continue  # skip unknown keys
            if isinstance(val, dict) and isinstance(state.get(key), dict):
                merged = {**state[key], **val}
                if merged != state[key]:
                    state[key] = merged
                    actual_patch[key] = val
            else:
                if state.get(key) != val:
                    state[key] = val
                    actual_patch[key] = val

        if not actual_patch:
            # No actual change
            return {
                "ok": True,
                "revision": _revision,
                "sharedState": copy.deepcopy(state),
                "updatedAt": datetime.now(timezone.utc).isoformat(),
            }, None

        # Commit
        _revision += 1
        revision = _revision
        updated_at = datetime.now(timezone.utc).isoformat()

        # Persist
        try:
            tmp = _STATE_FILE.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2, ensure_ascii=False)
            tmp.replace(_STATE_FILE)
        except OSError as exc:
            print(f"[state] save failed: {exc}")

    # Broadcast OUTSIDE the lock
    _broadcast(actual_patch, revision, copy.deepcopy(state))

    return {
        "ok": True,
        "revision": revision,
        "sharedState": copy.deepcopy(state),
        "updatedAt": updated_at,
    }, None


def replace_section(section: str, data: Any,
                    expected_revision: Optional[int] = None) -> Tuple[Any, Optional[str]]:
    """Replace a single section entirely.

    Returns:
        (result_dict, error_or_none)
    """
    global _revision
    with _lock:
        if expected_revision is not None and expected_revision != _revision:
            state = copy.deepcopy(_load_raw())
            return {
                "ok": False,
                "revision": _revision,
                "sharedState": state,
                "error": "revision conflict",
            }, None

        state = _load_raw()
        old_val = state.get(section)
        if old_val == data:
            return {"ok": True, "revision": _revision, "value": data}, None

        state[section] = data
        _revision += 1
        revision = _revision
        updated_at = datetime.now(timezone.utc).isoformat()

        try:
            tmp = _STATE_FILE.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2, ensure_ascii=False)
            tmp.replace(_STATE_FILE)
        except OSError as exc:
            print(f"[state] save failed: {exc}")

    _broadcast({section: data}, revision, copy.deepcopy(state))

    return {
        "ok": True,
        "revision": revision,
        "value": copy.deepcopy(data),
        "updatedAt": updated_at,
    }, None


# --- Legacy API (backward compatible) ---

def get_state() -> Dict[str, Any]:
    """Read full state (legacy API, backward compatible)."""
    with _lock:
        return _load_raw()


def update_state(patch: Dict[str, Any]) -> Dict[str, Any]:
    """Merge-patch state (legacy API). Returns new full state.

    NOTE: This does NOT increment revision or broadcast.
    Use apply_patch() for new code that needs sync.
    """
    global _revision
    with _lock:
        state = _load_raw()
        for key, val in patch.items():
            if isinstance(val, dict) and isinstance(state.get(key), dict):
                state[key] = {**state[key], **val}
            else:
                state[key] = val
        try:
            tmp = _STATE_FILE.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2, ensure_ascii=False)
            tmp.replace(_STATE_FILE)
        except OSError as exc:
            print(f"[state] save failed: {exc}")
    return state


def update_section(section: str, data: Any) -> Any:
    """Replace a single section (legacy API). Returns the section value."""
    global _revision
    with _lock:
        state = _load_raw()
        state[section] = data
        try:
            tmp = _STATE_FILE.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2, ensure_ascii=False)
            tmp.replace(_STATE_FILE)
        except OSError as exc:
            print(f"[state] save failed: {exc}")
    return data


def init_state():
    """Load state from disk and apply to runtime modules. Called on startup."""
    global _revision
    state = get_state()

    # Initialize revision from state file if present, otherwise start at 0
    _revision = 0

    # Apply obstacle detection params
    try:
        from drivers import obstacle_detection
        proc = state.get("processing", {})
        if "obstacle_min_height" in proc:
            obstacle_detection.MIN_HEIGHT = float(proc["obstacle_min_height"])
        if "obstacle_max_distance" in proc:
            obstacle_detection.MAX_DISTANCE = float(proc["obstacle_max_distance"])
        if "obstacle_min_distance" in proc:
            obstacle_detection.MIN_DISTANCE = float(proc["obstacle_min_distance"])
    except ImportError:
        pass

    # Apply camera config — camera_process.py là TIẾN TRÌNH RIÊNG (xem
    # docstring ở đó), khôi phục trạng thái phải qua HTTP loopback thay vì
    # gọi thẳng d435i_depth như trước khi tách process. Vừa được
    # camera_supervisor.start() spawn (main() gọi TRƯỚC uvicorn.run(), tức
    # trước khi lifespan startup này chạy) nhưng có thể CHƯA kịp bind cổng —
    # thử lại vài lần thay vì bỏ cuộc ngay ở lần đầu.
    #
    # (2026-08-14) d435i_depth giờ chỉ subscribe DDS (realsense_rgbd_service,
    # xem docs/REALSENSE_RGBD_SERVICE_AND_DASHBOARD.md) — "power" không còn
    # điều khiển phần cứng thật (luôn no-op ở set_camera_power(), xem
    # drivers/d435i_depth/__init__.py), "activeId" cũng chỉ còn MỘT camera cố
    # định nên set_active_camera() cũng gần như no-op. Vẫn gọi lại cho tương
    # thích ngược (không hại gì, hai route đó không lỗi khi không có gì để đổi).
    cam = state.get("camera", {})
    if cam.get("activeId") or cam.get("power"):
        port = int(os.environ.get("CAMERA_PROC_PORT", "8091"))
        base = f"http://127.0.0.1:{port}"
        with httpx.Client(timeout=2.0) as client:
            for attempt in range(10):
                try:
                    if cam.get("activeId"):
                        client.post(f"{base}/api/sensors/cameras/active",
                                    json={"camera_id": cam["activeId"]})
                    if cam.get("power"):
                        client.post(f"{base}/api/sensors/cameras/power", json={"on": True})
                    break
                except httpx.RequestError:
                    if attempt == 9:
                        print("[state] camera process chưa lên kịp — bỏ qua khôi phục camera")
                    else:
                        time.sleep(0.5)

    print(f"[state] loaded from {_STATE_FILE} ({os.path.getsize(_STATE_FILE) if _STATE_FILE.exists() else 0} bytes)")
    return state
