#!/usr/bin/env python3
"""
battery.py — Trạng thái pin (BMS) của G1, đọc từ DDS.

Nguồn: topic `rt/lf/bmsstate`, kiểu unitree_hg BmsState_.

Vì sao là unitree_hg chứ không phải unitree_go: SDK có HAI kiểu BmsState_ trùng
tên. Bản `go` (Go2) chỉ có soc/current/cycle/cell_vol; bản `hg` (dòng humanoid,
G1) có thêm bmsvoltage, soh, temperature. Đọc bằng kiểu sai thì deserialize ra
số rác chứ không báo lỗi — đã đối chiếu field trên robot thật để chọn `hg`.

Đơn vị THÔ từ BMS (đã đo trên robot, không đoán):
    cell_vol    mV mỗi cell   [3516, 3517, ...]  -> 3.516 V
    bmsvoltage  mV tổng       [45666, 45644, 0]  -> 45.67 V
    current     mA, ÂM = đang xả  -4020          -> -4.02 A
    soc         %             28
    soh         %             95
    temperature °C            [45, 44, 42, 46, 0, 0, 0, 0]

Phần tử 0 của temperature/cell_vol có thể là 0 khi cảm biến đó không tồn tại —
lọc bỏ số 0 trước khi tính min/max, nếu không nhiệt độ luôn hiện 0°C.
"""

import threading
import time
from typing import List, Optional

from . import dds

TOPIC_BMS = "rt/lf/bmsstate"

# Không có tin mới quá lâu = mất kết nối BMS, chứ không phải pin 0%.
STALE_S = 5.0

_lock = threading.Lock()
_thread: Optional[threading.Thread] = None
_stop_event = threading.Event()
_subscriber = None

_latest: dict = {}
_ts: float = 0.0
_count: int = 0
_err: Optional[str] = None


def _clean(vals) -> List[float]:
    """Bỏ phần tử 0 — đó là cảm biến/cell không tồn tại, không phải giá trị thật."""
    return [float(v) for v in vals if v]


def _on_bms(msg):
    global _latest, _ts, _count
    try:
        cells = _clean(msg.cell_vol)
        temps = _clean(msg.temperature)
        volts = _clean(msg.bmsvoltage)

        # Dòng âm = đang xả. Đảo dấu cho "power_w" đọc thuận: dương = đang tiêu thụ.
        current_a = float(msg.current) / 1000.0
        volt_v = (volts[0] / 1000.0) if volts else (sum(cells) / 1000.0 if cells else 0.0)

        snap = {
            "soc": int(msg.soc),                     # % còn lại
            "soh": int(msg.soh),                     # % sức khoẻ pin
            "voltage_v": round(volt_v, 2),
            "current_a": round(current_a, 2),        # âm = xả
            "power_w": round(abs(volt_v * current_a), 1),
            "charging": current_a > 0.05,
            "cycle": int(msg.cycle),
            "cell_count": len(cells),
            "cell_min_v": round(min(cells) / 1000.0, 3) if cells else None,
            "cell_max_v": round(max(cells) / 1000.0, 3) if cells else None,
            # Chênh lệch giữa cell cao nhất và thấp nhất. Pin khoẻ thì rất nhỏ
            # (vài mV); lệch lớn là dấu hiệu một cell đang yếu đi.
            "cell_delta_mv": round(max(cells) - min(cells), 1) if cells else None,
            "temp_max_c": round(max(temps), 1) if temps else None,
            "temp_min_c": round(min(temps), 1) if temps else None,
            "cells_v": [round(c / 1000.0, 3) for c in cells],
            "temps_c": [round(t, 1) for t in temps],
        }
        with _lock:
            _latest = snap
            _ts = time.time()
            _count += 1
    except Exception as e:
        global _err
        _err = f"{type(e).__name__}: {e}"


def _reader_thread(iface: Optional[str]):
    global _subscriber, _err

    if iface:
        for _ in range(30):
            if _stop_event.is_set():
                return
            ok, err = dds.ensure_factory(iface)
            if ok:
                break
            _stop_event.wait(1.0)
        else:
            _err = f"DDS chưa sẵn sàng trên {iface}: {err}"
            print(f"[bms] {_err}")
            return
    else:
        for _ in range(30):
            if _stop_event.is_set():
                return
            if dds._factory_iface is not None:
                break
            _stop_event.wait(1.0)
        else:
            print("[bms] DDS factory chưa init — bỏ qua pin")
            return

    dds.ensure_sdk_path()
    try:
        from unitree_sdk2py.core.channel import ChannelSubscriber
        from unitree_sdk2py.idl.unitree_hg.msg.dds_ import BmsState_
    except ImportError as e:
        _err = f"unitree_sdk2py không dùng được: {e}"
        print(f"[bms] {_err}")
        return

    try:
        with dds.entity_lock:
            _subscriber = ChannelSubscriber(TOPIC_BMS, BmsState_)
            _subscriber.Init(_on_bms, 10)
        print(f"[bms] subscribed to {TOPIC_BMS} (unitree_hg/BmsState_)")
    except Exception as e:
        _err = str(e)
        print(f"[bms] subscribe error: {e}")
        return

    _stop_event.wait()


def start(iface: Optional[str] = None) -> bool:
    global _thread
    if _thread is not None and _thread.is_alive():
        return True
    _stop_event.clear()
    _thread = threading.Thread(
        target=_reader_thread, args=(iface,), daemon=True, name="bms-dds",
    )
    _thread.start()
    return True


def stop():
    global _subscriber
    _stop_event.set()
    sub, _subscriber = _subscriber, None
    if sub is not None:
        try:
            sub.Close()
        except Exception:
            pass


def get_battery() -> dict:
    """Trạng thái pin. connected=False khi tin cuối đã quá cũ.

    KHÔNG trả soc=0 khi mất kết nối — 0% và "không biết" là hai chuyện khác
    nhau, gộp lại thì UI báo hết pin trong khi thực ra chỉ mất tín hiệu.
    """
    with _lock:
        snap = dict(_latest)
        ts, n, err = _ts, _count, _err
    age = (time.time() - ts) if ts else float("inf")
    connected = bool(snap) and age < STALE_S
    return {
        "connected": connected,
        "age_s": round(age, 1) if ts else None,
        "msg_count": n,
        "error": err,
        **({k: v for k, v in snap.items()} if snap else {}),
    }
