"""Catalog câu thoại của robot, tách khỏi logic phát âm thanh.

Event chỉ giữ một key ổn định. Nội dung có thể sửa/biên dịch tại đây mà không
phải đổi các driver đang phát event hay tên file trong thư viện âm thanh.
"""

from __future__ import annotations

from typing import Dict


DEFAULT_LOCALE = "vi"

# Câu ngắn, có chủ ngữ và nhịp nghỉ tự nhiên hơn các nhãn UI dịch từng chữ.
MESSAGES: Dict[str, Dict[str, str]] = {
    "vi": {
        "navigationStarted": "Robot bắt đầu di chuyển. Vui lòng giữ khoảng cách an toàn.",
        "planningRoute": "Robot đang tính đường đi. Vui lòng chờ một chút.",
        "obstacleDetected": "Phát hiện vật cản phía trước. Robot đang giảm tốc.",
        "routeReplanning": "Đường đi đang bị cản. Robot sẽ tìm một lộ trình khác.",
        "pathNotFound": "Không tìm thấy đường đi an toàn. Robot đã dừng lại.",
        "tooCloseToObstacle": "Robot đang ở quá gần vật cản. Vui lòng giữ khoảng cách.",
        "obstacleCleared": "Vật cản đã được dọn. Robot tiếp tục di chuyển.",
        "destinationReached": "Robot đã đến nơi.",
        "emergencyStop": "Đã kích hoạt dừng khẩn cấp. Vui lòng kiểm tra khu vực xung quanh.",
        "detectionStarted": "Robot đang nhận dạng vật thể.",
        "targetAcquired": "Robot đã nhận dạng được mục tiêu.",
        "targetLost": "Robot đã mất dấu mục tiêu.",
        "alignmentMeasuring": "Tôi đang xác định vị trí và hướng của thùng. Vui lòng chờ một chút.",
        "alignmentAdjusting": "Tôi đã xác định được vị trí. Robot đang tính bước căn chỉnh phù hợp.",
        "alignmentRecalculating": "Kết quả chưa ổn định. Tôi đang kiểm tra và tính toán lại.",
        "alignmentVerifying": "Robot đang kiểm tra lại vị trí để bảo đảm thùng đã được căn chính xác.",
        "solvingArmIk": "Robot đang tính vị trí cánh tay. Vui lòng chờ một chút.",
        "graspStarted": "Robot đang thực hiện thao tác gắp vật thể.",
        "graspCompleted": "Robot đã gắp vật thể thành công.",
        "graspFailed": "Robot chưa thể gắp vật thể. Vui lòng kiểm tra lại vị trí.",
        "taskStarted": "Robot bắt đầu thực hiện nhiệm vụ.",
        "taskCompleted": "Robot đã hoàn thành nhiệm vụ.",
        "taskFailed": "Robot không thể hoàn thành nhiệm vụ. Vui lòng kiểm tra lại.",
        "batteryLow": "Pin của robot sắp hết. Vui lòng đưa robot về trạm sạc.",
        "batteryCritical": "Mức pin đang rất thấp. Robot cần được sạc ngay.",
        "chargingStarted": "Robot đã bắt đầu sạc.",
        "chargingComplete": "Pin đã được sạc đầy.",
        "wifiConnectionLost": "Robot đã mất kết nối Wi-Fi. Vui lòng kiểm tra mạng.",
        "wifiConnectionRestored": "Kết nối Wi-Fi đã được khôi phục.",
        "cameraConnectionLost": "Robot đã mất kết nối với camera. Vui lòng kiểm tra thiết bị.",
        "cameraConnectionRestored": "Kết nối camera đã được khôi phục.",
        "robotConnectionLost": "Dashboard đã mất kết nối với robot.",
        "robotConnectionRestored": "Kết nối với robot đã được khôi phục.",
        "localizationLost": "Robot không xác định được vị trí hiện tại. Vui lòng kiểm tra bản đồ.",
        "localizationRestored": "Robot đã xác định lại được vị trí.",
        "motorTempHigh": "Nhiệt độ động cơ đang quá cao. Vui lòng cho robot dừng để kiểm tra.",
    },
    "en": {
        "navigationStarted": "The robot is moving. Please keep a safe distance.",
        "planningRoute": "The robot is calculating a route. Please wait.",
        "obstacleDetected": "An obstacle was detected ahead. The robot is slowing down.",
        "routeReplanning": "The route is blocked. The robot is finding another way.",
        "pathNotFound": "No safe route was found. The robot has stopped.",
        "tooCloseToObstacle": "The robot is too close to an obstacle. Please stand clear.",
        "obstacleCleared": "The obstacle has cleared. The robot is resuming motion.",
        "destinationReached": "The robot has reached its destination.",
        "emergencyStop": "Emergency stop is active. Please check the surrounding area.",
        "detectionStarted": "The robot is detecting objects.",
        "targetAcquired": "The robot has acquired the target.",
        "targetLost": "The robot has lost the target.",
        "alignmentMeasuring": "I am measuring the box position and orientation. Please wait a moment.",
        "alignmentAdjusting": "I found the box position. The robot is calculating the best alignment step.",
        "alignmentRecalculating": "The result is not stable yet. I am checking it and calculating again.",
        "alignmentVerifying": "The robot is verifying its position to make sure the box is aligned accurately.",
        "solvingArmIk": "The robot is calculating the arm position. Please wait.",
        "graspStarted": "The robot is grasping the object.",
        "graspCompleted": "The object was grasped successfully.",
        "graspFailed": "The robot could not grasp the object. Please check its position.",
        "taskStarted": "The robot is starting the task.",
        "taskCompleted": "The robot has completed the task.",
        "taskFailed": "The robot could not complete the task. Please check the system.",
        "batteryLow": "The robot battery is low. Please return it to the charging station.",
        "batteryCritical": "The battery level is critical. Please charge the robot now.",
        "chargingStarted": "The robot has started charging.",
        "chargingComplete": "The battery is fully charged.",
        "wifiConnectionLost": "The robot lost its Wi-Fi connection. Please check the network.",
        "wifiConnectionRestored": "The Wi-Fi connection has been restored.",
        "cameraConnectionLost": "The robot lost its camera connection. Please check the device.",
        "cameraConnectionRestored": "The camera connection has been restored.",
        "robotConnectionLost": "The dashboard lost its connection to the robot.",
        "robotConnectionRestored": "The robot connection has been restored.",
        "localizationLost": "The robot cannot determine its current position. Please check the map.",
        "localizationRestored": "The robot has determined its position again.",
        "motorTempHigh": "A motor is too hot. Please stop the robot and inspect it.",
    },
}


def normalize_locale(locale: str | None) -> str:
    value = (locale or DEFAULT_LOCALE).lower().replace("_", "-").split("-", 1)[0]
    return value if value in MESSAGES else DEFAULT_LOCALE


def _override_key(locale: str, key: str) -> str:
    return f"{locale}:{key}"


def _get_overrides() -> Dict[str, str]:
    # Lazy import: state_store.py chỉ nhắc tới speech_catalog trong comment,
    # không import thật, nhưng vẫn tránh import ở module scope cho chắc —
    # cùng kiểu lazy-import state_store.py đã dùng cho audio_events.py.
    from state_store import get_section
    return get_section("speechOverrides") or {}


def get_message(key: str, locale: str | None = None) -> str:
    """Câu thoại ĐANG DÙNG cho event này — override đã lưu (nếu có, không
    rỗng) nếu không thì câu mặc định trong MESSAGES."""
    lang = normalize_locale(locale)
    override = _get_overrides().get(_override_key(lang, key))
    if override:
        return override
    try:
        return MESSAGES[lang][key]
    except KeyError as exc:
        raise KeyError(f"không có câu thoại cho event: {key}") from exc


def list_event_keys() -> list[str]:
    """Toàn bộ event key đã định nghĩa câu thoại, theo đúng thứ tự khai báo."""
    return list(MESSAGES[DEFAULT_LOCALE].keys())


def get_catalog() -> Dict[str, Dict[str, Dict[str, str]]]:
    """Toàn bộ catalog cho trang chỉnh text: mỗi event × mỗi ngôn ngữ có
    default (câu gốc trong code), override (đã lưu, "" nếu chưa chỉnh) và
    effective (câu ĐANG DÙNG thật — override nếu có, không thì default)."""
    overrides = _get_overrides()
    result: Dict[str, Dict[str, Dict[str, str]]] = {}
    for key in list_event_keys():
        entry: Dict[str, Dict[str, str]] = {}
        for lang in MESSAGES:
            default_text = MESSAGES[lang].get(key, "")
            override_text = overrides.get(_override_key(lang, key)) or ""
            entry[lang] = {
                "default": default_text,
                "override": override_text,
                "effective": override_text or default_text,
            }
        result[key] = entry
    return result
