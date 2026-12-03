#!/usr/bin/env python3
"""
drivers/dds.py — Khởi tạo DDS (unitree_sdk2py) dùng chung cho cả tiến trình.

- ensure_sdk_path(): unitree_sdk2py trên máy này là bản SOURCE tại
  ~/projects/unitree_sdk2_python (không pip install) → thêm sys.path
  (giống arm_ctrl/joint_controller.py). Override bằng UNITREE_SDK2PY_PATH.
- ensure_factory(iface): ChannelFactoryInitialize đúng 1 lần / tiến trình
  (gọi lần 2 với iface khác sẽ raise).
"""

import os
import sys
import threading

_lock = threading.Lock()
_factory_iface = None

# Serialize việc TẠO entity DDS (subscriber/client Init) giữa các thread —
# cyclonedds encode TypeObject không thread-safe khi 2 thread cùng tạo
# entity lần đầu (lỗi "Failed to encode union ... RequestIdentity_").
entity_lock = threading.Lock()


def ensure_sdk_path():
    """Thêm đường dẫn source unitree_sdk2py vào sys.path nếu import chưa được."""
    try:
        import unitree_sdk2py  # noqa: F401
        return
    except ImportError:
        pass
    candidates = [
        os.environ.get("UNITREE_SDK2PY_PATH"),
        os.path.expanduser("~/projects/unitree_sdk2_python"),
    ]
    for c in candidates:
        if c and os.path.isdir(c) and c not in sys.path:
            sys.path.insert(0, c)


def iface_ready(iface):
    """Interface UP và đã có IPv4 chưa? (err|None).

    QUAN TRỌNG: CycloneDDS bind theo IP tại thời điểm init — init khi iface
    chưa UP/chưa có IP thì subscriber sẽ CÂM VĨNH VIỄN kể cả khi mạng lên sau.
    Vì vậy phải chặn ở đây và để caller retry.
    """
    try:
        with open(f"/sys/class/net/{iface}/operstate") as f:
            state = f.read().strip()
    except OSError:
        return f"không thấy interface {iface}"
    if state != "up":
        return f"{iface} chưa UP (đang {state}) — cắm/chờ mạng robot"
    try:
        import socket
        import struct as _struct
        import fcntl as _fcntl
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            _fcntl.ioctl(  # SIOCGIFADDR
                s.fileno(), 0x8915,
                _struct.pack("256s", iface[:15].encode()),
            )
        finally:
            s.close()
    except OSError:
        return f"{iface} UP nhưng chưa có IP — chờ DHCP/link robot"
    return None


def iface_drifted():
    """Cáp robot đã chuyển sang interface KHÁC cái DDS đang bind chưa?

    Trả (đã_lệch, thông_báo). (False, None) khi mọi thứ bình thường.

    Vì sao cần: CycloneDDS bind theo IP tại thời điểm init và KHÔNG đổi được
    sau đó. Rút/cắm lại cáp làm IP 192.168.123.x nhảy từ eth1 sang eth0 là
    chuyện đã xảy ra trên máy này — lúc đó subscriber câm vĩnh viễn mà không
    báo lỗi gì, nhìn hệt như LiDAR hỏng. Không tự sửa được (phải khởi động lại
    tiến trình), nhưng ít nhất phải NÓI RA thay vì để người dùng đi mò.
    """
    if _factory_iface is None:
        return False, None
    try:
        import sys as _sys
        import os as _os
        _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
        import config
    except Exception:
        return False, None

    hit = config.find_robot_lan_iface()
    if hit is None:
        # Không thấy LAN robot ở đâu cả — mất mạng chứ không phải đổi interface.
        return False, None
    name, ip = hit
    if name == _factory_iface:
        return False, None
    return True, (
        f"cáp robot đã chuyển sang {name} ({ip}) nhưng DDS đang bind "
        f"{_factory_iface} — khởi động lại backend để nhận lại dữ liệu"
    )


def ensure_factory(iface):
    """Init DDS factory 1 lần (chỉ khi iface sẵn sàng). Trả (ok, err|None).
    Lần sau cùng iface → ok luôn. Caller nên retry khi (False, err)."""
    global _factory_iface
    ensure_sdk_path()
    with _lock:
        if _factory_iface is not None:
            if _factory_iface != iface:
                return False, f"DDS đã init trên {_factory_iface}, không đổi được sang {iface}"
            return True, None
        err = iface_ready(iface)
        if err:
            return False, err
        try:
            from unitree_sdk2py.core.channel import ChannelFactoryInitialize
            ChannelFactoryInitialize(0, iface)
            _factory_iface = iface
            return True, None
        except Exception as e:
            return False, str(e)
