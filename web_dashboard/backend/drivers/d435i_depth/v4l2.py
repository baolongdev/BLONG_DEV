"""V4L2 helpers: node scanning, format detection, USB grouping."""

import fcntl
import os
import re
import struct
from typing import Any, Dict, List, Optional

_VIDIOC_QUERYCAP = 0x80685600
_VIDIOC_ENUM_FMT = 0xC0405602
_V4L2_CAP_VIDEO_CAPTURE = 0x00000001
_V4L2_CAP_DEVICE_CAPS = 0x80000000
_V4L2_BUF_TYPE_VIDEO_CAPTURE = 1

_COLOR_FOURCC = {
    "MJPG", "JPEG", "YUYV", "UYVY", "YVYU", "VYUY", "NV12", "NV21",
    "YU12", "YV12", "RGB3", "BGR3", "RG24", "BG24", "H264", "HEVC",
}
_NON_COLOR_FOURCC = {"Z16", "GREY", "Y8I", "Y12I", "Y16", "Y8", "Y10", "Y12"}


def read_video_sysfs_name(video_id: int) -> str:
    path = f"/sys/class/video4linux/video{video_id}/name"
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def v4l2_effective_caps(video_id: int) -> int:
    path = f"/dev/video{video_id}"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return 0
    try:
        buf = bytearray(104)
        fcntl.ioctl(fd, _VIDIOC_QUERYCAP, buf)
        caps = int.from_bytes(buf[84:88], "little")
        device_caps = int.from_bytes(buf[88:92], "little")
        return device_caps if (caps & _V4L2_CAP_DEVICE_CAPS) else caps
    except OSError:
        return 0
    finally:
        os.close(fd)


def is_capture_node(video_id: int) -> bool:
    return bool(v4l2_effective_caps(video_id) & _V4L2_CAP_VIDEO_CAPTURE)


def enum_pixel_formats(video_id: int) -> List[str]:
    path = f"/dev/video{video_id}"
    out: List[str] = []
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return out
    try:
        for index in range(32):
            buf = bytearray(64)
            struct.pack_into("<II", buf, 0, index, _V4L2_BUF_TYPE_VIDEO_CAPTURE)
            try:
                fcntl.ioctl(fd, _VIDIOC_ENUM_FMT, buf)
            except OSError:
                break
            fourcc = bytes(buf[44:48]).decode("ascii", "replace").strip("\x00 ")
            if fourcc:
                out.append(fourcc)
    finally:
        os.close(fd)
    return out


def is_color_capture_node(video_id: int) -> bool:
    if not is_capture_node(video_id):
        return False
    fmts = enum_pixel_formats(video_id)
    if any(f in _NON_COLOR_FOURCC for f in fmts):
        return False
    return any(f in _COLOR_FOURCC for f in fmts)


def list_video_indices() -> List[int]:
    out: List[int] = []
    try:
        for n in os.listdir("/dev"):
            if n.startswith("video") and n[5:].isdigit():
                out.append(int(n[5:]))
    except OSError:
        pass
    return sorted(out)


def usb_device_path(video_id: int) -> str:
    try:
        p = os.path.realpath(f"/sys/class/video4linux/video{video_id}/device")
    except OSError:
        return ""
    return os.path.dirname(p) if ":" in os.path.basename(p) else p


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (name or "").lower()).strip("_")
    return s[:32]


def _usb_alive(usb_path: str) -> bool:
    """Check if USB device sysfs path still exists."""
    if not usb_path or usb_path.startswith("video"):
        return True
    return os.path.isdir(usb_path)


def scan_rgb_cameras() -> List[Dict[str, Any]]:
    """Quét /dev/video*: nhóm node theo thiết bị vật lý, chọn node MÀU đầu tiên."""
    groups: Dict[str, Dict[str, Any]] = {}
    for vid in list_video_indices():
        usb = usb_device_path(vid) or f"video{vid}"
        g = groups.setdefault(usb, {"name": "", "nodes": []})
        g["nodes"].append(vid)
        if not g["name"]:
            g["name"] = read_video_sysfs_name(vid)
    out: List[Dict[str, Any]] = []
    for usb, g in groups.items():
        if not _usb_alive(usb):
            continue
        rgb = next((v for v in sorted(g["nodes"]) if is_color_capture_node(v)), None)
        if rgb is None:
            continue
        out.append({"name": g["name"], "video_id": rgb, "usb": usb})
    return sorted(out, key=lambda c: c["video_id"])


def candidate_capture_ids(preferred: Optional[int], name_hint: str = "") -> List[int]:
    """Thứ tự index nên thử: preferred → cùng tên → node MÀU bất kỳ."""
    pref = -1 if preferred is None else int(preferred)
    indices = list_video_indices()
    caps = [i for i in indices if is_color_capture_node(i)]
    hint = (name_hint or (read_video_sysfs_name(pref) if pref >= 0 else "") or "").lower()
    named = [i for i in caps if hint and hint in read_video_sysfs_name(i).lower()]

    ordered: List[int] = []
    if pref in caps:
        ordered.append(pref)
    for i in sorted(named, key=lambda i: abs(i - pref)):
        if i not in ordered:
            ordered.append(i)
    if not named and not hint:
        for i in sorted(caps, key=lambda i: abs(i - pref)):
            if i not in ordered:
                ordered.append(i)
    return ordered


def find_depth_node() -> Optional[int]:
    """Node V4L2 có format Z16 (depth)."""
    for vid in list_video_indices():
        if is_capture_node(vid) and "Z16" in enum_pixel_formats(vid):
            return vid
    return None
