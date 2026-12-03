#!/usr/bin/env python3
"""
config.py — Network interface detection and binary path resolution.

Chỉ phụ thuộc thư viện chuẩn (os).
"""

import os

# === Đường dẫn ===
HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(HERE)                 # web_dashboard/
SDK_ROOT = os.path.dirname(PROJECT_ROOT)             # cha của web_dashboard/

# Robot DDS thường ở eth1 khi eth0 không có link (G1 onboard PC).
ROBOT_IFACE_CANDIDATES = ("eth2", "eth1", "eth0", "enP8p1s0", "enp2s0")


def find_g1_binary():
    """Tìm binary `g1_read_sensors_example` (env G1_SENSOR_BIN ưu tiên, rồi build/bin)."""
    env_bin = os.environ.get("G1_SENSOR_BIN") or os.environ.get("UNITREE_G1_SENSOR_BIN")
    candidates = [
        env_bin,
        os.path.join(SDK_ROOT, "build_rebuild", "bin", "g1_read_sensors_example"),
        os.path.join(PROJECT_ROOT, "build", "bin", "g1_read_sensors_example"),
        os.path.join(SDK_ROOT, "build", "bin", "g1_read_sensors_example"),
    ]
    for c in candidates:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return os.path.abspath(c)
    return None


BIN = find_g1_binary()


def iface_state(name):
    """Trạng thái interface (Linux/sysfs). Trả None trên OS khác / không đọc được."""
    try:
        with open(f"/sys/class/net/{name}/operstate") as f:
            return f.read().strip()
    except Exception:
        return None


ROBOT_LAN_PREFIX = "192.168.123."


def iface_ipv4(name):
    """IPv4 của interface, hoặc None. Không raise."""
    try:
        import socket
        import struct
        import fcntl
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            ip_bytes = fcntl.ioctl(
                sock.fileno(),
                0x8915,  # SIOCGIFADDR
                struct.pack("256s", name[:15].encode()),
            )
        finally:
            sock.close()
        return socket.inet_ntoa(ip_bytes[20:24])
    except Exception:
        return None


def list_net_ifaces():
    """Mọi interface hệ thống thấy được (trừ loopback)."""
    try:
        return sorted(n for n in os.listdir("/sys/class/net") if n != "lo")
    except Exception:
        return []


def find_robot_lan_iface():
    """Interface đang UP và có IP 192.168.123.x, hoặc None.

    QUÉT TOÀN BỘ interface chứ không chỉ ROBOT_IFACE_CANDIDATES: trên máy này
    cáp robot đã tự đổi giữa eth0 và eth1 (eth1 chuyển NO-CARRIER, IP nhảy sang
    eth0), và tên interface còn phụ thuộc thứ tự kernel đánh số. Danh sách cứng
    chỉ dùng để XẾP ƯU TIÊN khi có nhiều ứng viên, không dùng để giới hạn.
    """
    found = []
    for name in list_net_ifaces():
        if iface_state(name) != "up":
            continue
        ip = iface_ipv4(name)
        if ip and ip.startswith(ROBOT_LAN_PREFIX):
            found.append((name, ip))
    if not found:
        return None
    # Nhiều interface cùng ở LAN robot: ưu tiên theo danh sách quen thuộc.
    def rank(item):
        try:
            return ROBOT_IFACE_CANDIDATES.index(item[0])
        except ValueError:
            return len(ROBOT_IFACE_CANDIDATES)
    found.sort(key=rank)
    return found[0]


def auto_detect_iface():
    """Interface nói chuyện được với robot.

    Ưu tiên TUYỆT ĐỐI interface có IP 192.168.123.x. Bản cũ duyệt theo danh
    sách và `return cand` ngay khi gặp interface UP đầu tiên — nên chỉ cần eth1
    UP với IP mạng thường (cắm dây internet) là nó chọn eth1 và bỏ qua eth0
    đang giữ đúng LAN robot. DDS bind theo IP lúc init, chọn sai thì subscriber
    câm vĩnh viễn mà không báo lỗi gì.
    """
    hit = find_robot_lan_iface()
    if hit:
        return hit[0], f"auto-detected robot LAN: {hit[1]} ({hit[0]})"

    # Không thấy LAN robot — lấy tạm interface UP đầu tiên trong danh sách quen
    # và nói rõ là chưa thấy robot, để người dùng biết mà đi kiểm tra dây.
    for cand in ROBOT_IFACE_CANDIDATES:
        if iface_state(cand) == "up":
            ip = iface_ipv4(cand) or "chưa có IP"
            return cand, (f"CẢNH BÁO: không thấy interface nào ở {ROBOT_LAN_PREFIX}x "
                          f"— tạm dùng {cand} ({ip})")

    return ROBOT_IFACE_CANDIDATES[0], (
        f"CẢNH BÁO: không interface nào UP — dùng tạm {ROBOT_IFACE_CANDIDATES[0]}")


def resolve_iface(requested=None):
    """Chọn interface đang UP. Nếu requested=None thì auto-detect.
    Trả (iface, note) — note != None nghĩa là có cảnh báo/chuyển đổi.
    """
    if requested is None:
        return auto_detect_iface()

    if iface_state(requested) == "up":
        return requested, None

    reason = f"{requested} is not UP"
    for cand in ROBOT_IFACE_CANDIDATES:
        if cand == requested:
            continue
        if iface_state(cand) == "up":
            return cand, f"{reason} — auto-using {cand}"

    return requested, reason
