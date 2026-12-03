"""Theo dõi các kết nối/cảm biến chậm và chuyển cạnh thành audio event."""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Optional
from urllib.request import urlopen

from . import audio_events, battery, odometry, sensors

POLL_S = 1.0
LOW_BATTERY_PCT = int(os.environ.get("AUDIO_LOW_BATTERY_PCT", "20"))
CRITICAL_BATTERY_PCT = int(os.environ.get("AUDIO_CRITICAL_BATTERY_PCT", "10"))
MOTOR_TEMP_HIGH_C = float(os.environ.get("AUDIO_MOTOR_TEMP_HIGH_C", "70"))
MOTOR_TEMP_HYSTERESIS_C = 5.0
CAMERA_PROC_PORT = int(os.environ.get("CAMERA_PROC_PORT", "8091"))
CAMERA_STATUS_URL = f"http://127.0.0.1:{CAMERA_PROC_PORT}/api/sensors/cameras"
CAMERA_STATUS_TIMEOUT_S = 0.5
CAMERA_AUDIO_ALERTS_ENABLED = os.environ.get("AUDIO_CAMERA_ALERTS_ENABLED", "1").strip().lower() not in {"0", "false", "off", "no"}
SYS_CLASS_NET = Path("/sys/class/net")
CONNECTION_LOST_REPEAT_S = 30.0
INITIAL_CONNECTION_GRACE_S = 5.0

_thread: Optional[threading.Thread] = None
_stop_event = threading.Event()


def _max_temperature(value) -> Optional[float]:
    values = []

    def visit(item):
        if isinstance(item, (list, tuple)):
            for child in item:
                visit(child)
        elif isinstance(item, (int, float)) and item > 0:
            values.append(float(item))

    visit(value)
    return max(values) if values else None


def _battery_zone(soc) -> Optional[str]:
    if not isinstance(soc, (int, float)):
        return None
    if soc <= CRITICAL_BATTERY_PCT:
        return "critical"
    if soc <= LOW_BATTERY_PCT:
        return "low"
    return "normal"


def _wifi_connected(sys_class_net: Path = SYS_CLASS_NET) -> Optional[bool]:
    """Trạng thái link của các interface Wi-Fi; None nếu máy không có Wi-Fi.

    Chỉ theo dõi interface có ``/sys/class/net/<name>/wireless`` nên Ethernet
    dùng cho DDS robot không bị đọc nhầm thành Wi-Fi.
    """
    try:
        interfaces = [
            path for path in sys_class_net.iterdir()
            if (path / "wireless").exists()
        ]
    except OSError:
        return None
    if not interfaces:
        return None
    for interface in interfaces:
        try:
            state = (interface / "operstate").read_text(encoding="utf-8").strip()
            carrier_path = interface / "carrier"
            carrier = (
                carrier_path.read_text(encoding="utf-8").strip()
                if carrier_path.exists() else "1"
            )
            if state == "up" and carrier == "1":
                return True
        except OSError:
            continue
    return False


def _camera_connected() -> bool:
    """Camera RGB-D có đang cấp frame, không chỉ camera_process còn sống."""
    try:
        with urlopen(CAMERA_STATUS_URL, timeout=CAMERA_STATUS_TIMEOUT_S) as response:
            payload = json.load(response)
    except (OSError, ValueError):
        return False
    cameras = payload.get("cameras") if isinstance(payload, dict) else None
    return bool(
        isinstance(cameras, list)
        and any(
            isinstance(camera, dict) and camera.get("available")
            for camera in cameras
        )
    )


def _observe_connection(
    previous: dict,
    announced_lost: set,
    last_loss_at: dict,
    missing_since: dict,
    key: str,
    connected: Optional[bool],
    lost_event: str,
    restored_event: str,
    *,
    now: Optional[float] = None,
    loss_confirm_s: float = 0.0,
) -> None:
    """Phát theo cạnh và nhắc lại ``lost`` mỗi 10 giây khi vẫn bị mất.

    Một câu khôi phục chỉ được xếp nếu câu mất kết nối tương ứng trước đó đã
    được nhận vào hàng đợi. Interface không tồn tại (``None``) được bỏ qua.
    """
    if connected is None:
        return
    ts = time.monotonic() if now is None else now
    connected = bool(connected)
    old = previous.get(key)
    if not connected and old is True and loss_confirm_s > 0:
        since = missing_since.setdefault(key, ts)
        if ts - since < loss_confirm_s:
            return
    previous[key] = connected
    if old is None:
        if not connected:
            missing_since[key] = ts
        return
    if not connected:
        first_loss = old is True
        initial_loss = (
            old is False
            and key not in announced_lost
            and ts - missing_since.get(key, ts) >= INITIAL_CONNECTION_GRACE_S
        )
        repeat_due = (
            old is False
            and key in announced_lost
            and ts - last_loss_at.get(key, ts) >= CONNECTION_LOST_REPEAT_S
        )
        if not first_loss and not initial_loss and not repeat_due:
            return
        result = audio_events.emit(lost_event)
        if result.get("queued"):
            announced_lost.add(key)
            last_loss_at[key] = ts
        return
    missing_since.pop(key, None)
    if old is False and key in announced_lost:
        audio_events.emit(restored_event)
        announced_lost.discard(key)
        last_loss_at.pop(key, None)


def _run() -> None:
    previous = {
        "wifi_connected": None,
        "camera_connected": None,
        "robot_connected": None,
        "localization_connected": None,
        "charging": None,
        "battery_zone": None,
        "charge_complete": False,
        "motor_hot": False,
    }
    announced_lost = set()
    last_loss_at = {}
    missing_since = {}

    while not _stop_event.wait(POLL_S):
        _observe_connection(
            previous, announced_lost, last_loss_at, missing_since,
            "wifi_connected", _wifi_connected(),
            "wifiConnectionLost", "wifiConnectionRestored",
        )

        lowstate = sensors.get_latest()
        robot_connected = bool(lowstate.get("connected"))
        _observe_connection(
            previous, announced_lost, last_loss_at, missing_since,
            "robot_connected", robot_connected,
            "robotConnectionLost", "robotConnectionRestored",
        )

        camera_connected = _camera_connected()
        if CAMERA_AUDIO_ALERTS_ENABLED and (camera_connected or robot_connected):
            _observe_connection(
                previous, announced_lost, last_loss_at, missing_since,
                "camera_connected", camera_connected,
                "cameraConnectionLost", "cameraConnectionRestored",
                loss_confirm_s=3.0,
            )
        else:
            # Camera DDS cũng im khi mất toàn bộ robot LAN. Khi đó câu robot
            # lost đã đủ rõ; cập nhật baseline để không phát camera restored
            # giả ngay lúc mạng robot quay lại.
            previous["camera_connected"] = camera_connected

        odom_connected = bool(odometry.get_status().get("connected"))
        old = previous["localization_connected"]
        if old is not None and odom_connected != old:
            # Khi toàn bộ robot đã rớt kết nối, "Robot connection lost" đủ rõ;
            # không xếp thêm "Localization lost" ngay sau đó.
            if odom_connected or robot_connected:
                audio_events.emit(
                    "localizationRestored" if odom_connected else "localizationLost"
                )
        previous["localization_connected"] = odom_connected

        batt = battery.get_battery()
        if batt.get("connected"):
            charging = bool(batt.get("charging"))
            old_charging = previous["charging"]
            if old_charging is not None and charging and not old_charging:
                audio_events.emit("chargingStarted")
            previous["charging"] = charging

            zone = _battery_zone(batt.get("soc"))
            if zone is not None and zone != previous["battery_zone"]:
                if zone == "critical":
                    audio_events.emit("batteryCritical")
                elif zone == "low":
                    audio_events.emit("batteryLow")
            previous["battery_zone"] = zone

            charge_complete = charging and (batt.get("soc") or 0) >= 99
            if charge_complete and not previous["charge_complete"]:
                audio_events.emit("chargingComplete")
            previous["charge_complete"] = charge_complete

        temp = _max_temperature(lowstate.get("temperature"))
        if temp is not None:
            if not previous["motor_hot"] and temp >= MOTOR_TEMP_HIGH_C:
                previous["motor_hot"] = True
                audio_events.emit("motorTempHigh")
            elif previous["motor_hot"] and temp <= MOTOR_TEMP_HIGH_C - MOTOR_TEMP_HYSTERESIS_C:
                previous["motor_hot"] = False


def start() -> None:
    global _thread
    if _thread is not None and _thread.is_alive():
        return
    _stop_event.clear()
    audio_events.start()
    _thread = threading.Thread(target=_run, daemon=True, name="audio-monitor")
    _thread.start()


def stop() -> None:
    global _thread
    _stop_event.set()
    if _thread is not None and _thread is not threading.current_thread():
        _thread.join(timeout=2.0)
    _thread = None
