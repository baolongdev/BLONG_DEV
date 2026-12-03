#!/usr/bin/env python3
"""
sensors.py — Đọc dữ liệu cảm biến lowstate và phân tích (parse).

Hai nguồn (start_reader tự chọn):
  1. Binary C++ g1_read_sensors_example (nếu tìm thấy — config.BIN): parse stdout.
  2. Fallback IN-PROCESS: subscribe DDS rt/lowstate bằng unitree_sdk2py
     (không cần build binary — dùng chung DDS factory với robot_control).

Chứa:
  - Trạng thái snapshot mới nhất (_latest) + khoá, truy cập qua get_latest()/set_error()
  - Các hàm parse thuần (test được, không cần phần cứng): safe_float/safe_int/parse_block…
"""

import math
import os
import struct
import subprocess
import threading
import time

from config import BIN
from constants import TOTAL_MOTOR_COUNT

# Snapshot mới nhất, bảo vệ bằng lock.
_latest = {"connected": False, "ts": 0.0, "error": None}
_lock = threading.Lock()


def get_latest():
    """Bản sao snapshot hiện tại (an toàn luồng)."""
    with _lock:
        return dict(_latest)


def set_error(msg):
    """Đặt trạng thái lỗi (mất kết nối)."""
    global _latest
    with _lock:
        _latest = {"connected": False, "ts": time.time(), "error": msg}


# === Parse helpers (thuần — mục tiêu unit test) ===

def safe_float(val):
    """Ép về float hữu hạn; 0.0 nếu NaN/Inf/không hợp lệ."""
    try:
        v = float(val)
        return v if math.isfinite(v) else 0.0
    except (ValueError, TypeError):
        return 0.0


def safe_int(val):
    """Ép về int an toàn; 0 nếu không hợp lệ."""
    try:
        return int(float(val))
    except (ValueError, TypeError, OverflowError):
        return 0


def parse_nums(line, parser):
    """Parse 'key: a,b,c,' thành list số bằng `parser`. Chịu được output lỗi."""
    try:
        body = line.split(":", 1)[1].strip()
        return [parser(x) for x in body.split(",") if x.strip() != ""]
    except Exception:
        return []


def floats(line):
    return parse_nums(line, safe_float)


def ints(line):
    return parse_nums(line, safe_int)


# Bit order khớp example/g1/low_level/gamepad.hpp → xKeySwitchUnion.components
_GAMEPAD_BUTTON_BITS = (
    "R1", "L1", "start", "select", "R2", "L2", "F1", "F2",
    "A", "B", "X", "Y", "up", "right", "down", "left",
)


def parse_wireless_remote_bytes(raw_bytes):
    """Giải mã buffer wireless_remote 40 byte (xRockerBtnDataStruct)."""
    if len(raw_bytes) < 24:
        return None

    btn_mask = struct.unpack_from("<H", raw_bytes, 2)[0]
    lx, rx, ry, l2_axis, ly = struct.unpack_from("<fffff", raw_bytes, 4)

    buttons = {
        name: 1 if (btn_mask >> bit) & 1 else 0
        for bit, name in enumerate(_GAMEPAD_BUTTON_BITS)
    }
    axes = {
        "lx": safe_float(lx),
        "rx": safe_float(rx),
        "ry": safe_float(ry),
        "ly": safe_float(ly),
        "l2": safe_float(l2_axis),
    }
    return {"buttons": buttons, "axes": axes}


def finalize_gamepad(gamepad):
    """Chuẩn hóa gamepad: buttons + axes + khóa phẳng A/B/X/Y."""
    if not gamepad:
        return None

    buttons = dict(gamepad.get("buttons") or {})
    axes = dict(gamepad.get("axes") or {})

    for key in _GAMEPAD_BUTTON_BITS:
        if key in gamepad and key not in buttons:
            buttons[key] = safe_int(gamepad[key])

    out = {"buttons": buttons, "axes": axes}
    for key in ("A", "B", "X", "Y"):
        out[key] = buttons.get(key, safe_int(gamepad.get(key)))
    return out


def parse_block(block):
    """Chuyển một khối text từ binary C++ thành dict cảm biến."""
    data = {}
    wireless_nums = None

    for line in block:
        if line.startswith("IMU.rpy:"):
            body = line.split(":", 1)[1].strip()
            data["rpy"] = [safe_float(x) for x in body.split()]
        elif line.startswith("wireless_remote:"):
            wireless_nums = parse_nums(line, safe_int)
        elif line.startswith("gamepad_.") and ".pressed:" in line:
            # gamepad_.A.pressed: 1 — fallback khi binary cũ
            body = line[len("gamepad_.") :]
            name, _, raw = body.partition(".pressed:")
            btn = data.setdefault("gamepad", {}).setdefault("buttons", {})
            btn[name] = safe_int(raw)
        elif line.startswith("gamepad_.") and ":" in line:
            # gamepad_.lx: 0.12
            name, raw = line[len("gamepad_.") :].split(":", 1)
            data.setdefault("gamepad", {}).setdefault("axes", {})[name] = safe_float(raw)
        elif line.startswith("mode:"):
            data["mode"] = ints(line)
        elif line.startswith("pos:"):
            data["pos"] = floats(line)
        elif line.startswith("vel:"):
            data["vel"] = floats(line)
        elif line.startswith("tau_est:"):
            data["tau_est"] = floats(line)
        elif line.startswith("temperature:"):
            # "t0,t1;t0,t1;..." -> list các cặp [motor, driver]
            body = line.split(":", 1)[1].strip()
            pairs = []
            for grp in body.split(";"):
                grp = grp.strip()
                if not grp:
                    continue
                parts = [safe_int(x) for x in grp.split(",") if x.strip() != ""]
                pairs.append(parts)
            data["temperature"] = pairs
        elif line.startswith("vol:"):
            data["vol"] = floats(line)
        elif line.startswith("motorstate:"):
            data["motorstate"] = ints(line)

    # wireless_remote là nguồn đầy đủ nhất (16 nút + 5 trục analog).
    if wireless_nums and len(wireless_nums) >= 24:
        raw = bytes(n & 0xFF for n in wireless_nums[:40])
        decoded = parse_wireless_remote_bytes(raw)
        if decoded:
            data["gamepad"] = finalize_gamepad(decoded)
    elif "gamepad" in data:
        data["gamepad"] = finalize_gamepad(data["gamepad"])

    return data


def json_safe(obj):
    """Đổi float không hữu hạn thành None (JSON null) để dumps không ném lỗi."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [json_safe(v) for v in obj]
    return obj


# === Luồng đọc subprocess ===

def _reader_loop(iface):
    """Chạy liên tục binary C++, parse output, cập nhật _latest. Bền với dữ liệu lỗi."""
    global _latest
    current_proc = None
    while True:
        if current_proc is not None:
            try:
                current_proc.terminate()
                current_proc.wait(timeout=1.0)
            except Exception:
                try:
                    current_proc.kill()
                except Exception:
                    pass
            current_proc = None

        if not BIN:
            set_error(
                "binary not found: g1_read_sensors_example\n"
                "Expected at SDK_ROOT/build/bin/ (one level above web_dashboard/).\n"
                "Build it with: mkdir -p build && cd build && cmake .. && make\n"
                "Or set G1_SENSOR_BIN=/absolute/path/to/g1_read_sensors_example"
            )
            time.sleep(2)
            continue

        try:
            current_proc = subprocess.Popen(
                [BIN, iface],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
        except FileNotFoundError:
            set_error(f"binary not found: {BIN}")
            time.sleep(2)
            continue
        except Exception as e:
            set_error(f"failed to start DDS reader: {e}")
            time.sleep(2)
            continue

        block = []
        try:
            for raw in current_proc.stdout:
                line = raw.rstrip("\n")
                if line.startswith("-----"):
                    parsed = parse_block(block)
                    block = []
                    if parsed:
                        parsed["connected"] = True
                        parsed["ts"] = time.time()
                        with _lock:
                            _latest = parsed
                elif line.strip():
                    block.append(line)

            set_error(
                f"DDS reader stopped on {iface} — "
                f"try: python3 server.py eth1 --port 8080"
            )
        except Exception as e:
            set_error(f"reader error on {iface}: {e}")
        finally:
            if current_proc is not None:
                try:
                    current_proc.terminate()
                    current_proc.wait(timeout=0.5)
                except Exception:
                    try:
                        current_proc.kill()
                    except Exception:
                        pass
                current_proc = None

        time.sleep(1)


# === Fallback: subscribe rt/lowstate in-process (không cần binary C++) ===

# lowstate ~500Hz — snapshot xuống tần số vừa đủ cho SSE realtime.
# 50Hz khớp với throttle 16ms ở frontend (streamThrottle) → pose mượt.
# Hạ xuống bằng G1_SENSOR_HZ nếu CPU/mạng eo hẹp.
_DDS_SNAPSHOT_HZ = max(1.0, float(os.environ.get("G1_SENSOR_HZ", "50")))
_NUM_MOTORS = TOTAL_MOTOR_COUNT  # hợp đồng với frontend: đúng 29 motor (motor_state DDS dài 35)


def snapshot_from_lowstate(msg):
    """LowState_ (unitree_hg) → dict snapshot cùng format với parse_block."""
    data = {}
    try:
        rpy = msg.imu_state.rpy
        data["rpy"] = [safe_float(rpy[0]), safe_float(rpy[1]), safe_float(rpy[2])]
    except Exception:
        pass
    pos, vel, tau, temps, vols, modes, mstates = [], [], [], [], [], [], []
    try:
        for m in list(msg.motor_state)[:_NUM_MOTORS]:
            pos.append(safe_float(m.q))
            vel.append(safe_float(m.dq))
            tau.append(safe_float(m.tau_est))
            t = getattr(m, "temperature", None)
            if isinstance(t, (list, tuple)) or hasattr(t, "__len__"):
                temps.append([safe_int(x) for x in t])
            else:
                temps.append([safe_int(t)])
            vols.append(safe_float(getattr(m, "vol", 0.0)))
            modes.append(safe_int(getattr(m, "mode", 0)))
            mstates.append(safe_int(getattr(m, "motorstate", 0)))
    except Exception:
        pass
    if pos:
        data.update(pos=pos, vel=vel, tau_est=tau, temperature=temps,
                    vol=vols, mode=modes, motorstate=mstates)
    try:
        raw = bytes(n & 0xFF for n in list(msg.wireless_remote)[:40])
        decoded = parse_wireless_remote_bytes(raw)
        if decoded:
            data["gamepad"] = finalize_gamepad(decoded)
    except Exception:
        pass
    return data


def _dds_reader_loop(iface):
    """Fallback: đọc rt/lowstate qua unitree_sdk2py, cập nhật _latest ~50Hz."""
    global _latest
    from drivers import dds

    retries = 0
    MAX_RETRIES = 5

    while retries < MAX_RETRIES:
        # Suppress CycloneDDS C library stdout spam during init
        old_stdout = os.dup(1)
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, 1)
        try:
            ok, err = dds.ensure_factory(iface)
        finally:
            os.dup2(old_stdout, 1)
            os.close(old_stdout)
            os.close(devnull)

        if not ok:
            retries += 1
            set_error(f"DDS init lỗi trên {iface}: {err}")
            time.sleep(3)
            continue
        break
    else:
        set_error(f"DDS init thất bại sau {MAX_RETRIES} lần trên {iface} — bỏ qua lowstate DDS")
        return

    try:
        from unitree_sdk2py.core.channel import ChannelSubscriber
        from unitree_sdk2py.idl.unitree_hg.msg.dds_ import LowState_
    except Exception as e:
        set_error(f"thiếu unitree_sdk2py: {e}")
        return

    state = {"last_pub": 0.0, "last_rx": 0.0}

    def _on_lowstate(msg):
        now = time.time()
        state["last_rx"] = now
        if now - state["last_pub"] < 1.0 / _DDS_SNAPSHOT_HZ:
            return
        snap = snapshot_from_lowstate(msg)
        if not snap:
            return
        snap["connected"] = True
        snap["ts"] = now
        state["last_pub"] = now
        global _latest
        with _lock:
            _latest = snap

    try:
        with dds.entity_lock:
            sub = ChannelSubscriber(TOPIC_LOWSTATE, LowState_)
            sub.Init(_on_lowstate, 10)
    except Exception as e:
        set_error(f"không subscribe được rt/lowstate: {e}")
        return
    print(f"[sensors] đọc rt/lowstate IN-PROCESS trên {iface} (không dùng binary C++)")
    print(f"[sensors] DDS snapshot rate: {_DDS_SNAPSHOT_HZ:.0f} Hz")

    # Giữ thread sống + báo mất dữ liệu (robot tắt / rớt mạng).
    while True:
        time.sleep(1.0)
        if state["last_rx"] and time.time() - state["last_rx"] > 3.0:
            set_error(f"mất dữ liệu rt/lowstate trên {iface} — robot tắt / rớt mạng?")
            state["last_rx"] = 0.0
        elif not state["last_rx"] and time.time() - state["last_pub"] > 5.0 \
                and not get_latest().get("connected"):
            set_error(f"chưa nhận được rt/lowstate trên {iface} — kiểm tra robot bật / iface")


TOPIC_LOWSTATE = "rt/lowstate"


def start_reader(iface):
    """Khởi động luồng đọc nền (daemon): binary C++ nếu có, không thì DDS in-process."""
    target = _reader_loop if BIN else _dds_reader_loop
    t = threading.Thread(target=target, args=(iface,), daemon=True)
    t.start()
    return t
