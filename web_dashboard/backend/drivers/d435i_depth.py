"""
d435i_depth.py — Intel RealSense D435i depth + RGB color streams.

RGB realtime: teleimager ZMQ :55555 khi teleimager giữ camera.
Fallback: V4L2 (tự dò node /dev/videoN capture đúng) hoặc RealSense SDK khi rảnh.
HTTP handlers chỉ đọc cache — không mở camera trên request thread.
"""

from __future__ import annotations

import atexit
import base64
import fcntl
import io
import os
import re
import select
import struct
import subprocess
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

try:
    import cv2  # type: ignore
except ImportError:
    cv2 = None  # type: ignore

try:
    import pyrealsense2 as rs  # type: ignore
except ImportError:
    rs = None

try:
    from PIL import Image
except ImportError:
    Image = None  # type: ignore

DEPTH_WIDTH = 848
DEPTH_HEIGHT = 480
COLOR_WIDTH = 1280
COLOR_HEIGHT = 720
STREAM_FPS = 30
MIN_DEPTH_M = 0.2
MAX_DEPTH_M = 10.0
STALE_SEC = 2.0

TELEIMAGER_ZMQ_HOST = os.environ.get("TELEIMAGER_ZMQ_HOST", "127.0.0.1")
TELEIMAGER_ZMQ_PORT = int(os.environ.get("TELEIMAGER_ZMQ_PORT", "55555"))
TELEIMAGER_PYTHON = os.environ.get(
    "TELEIMAGER_PYTHON",
    "/home/unitree/miniforge3/envs/tv_conda/bin/python",
)
HEAD_CAMERA_VIDEO_ID = int(os.environ.get("D435I_VIDEO_ID", "-1"))  # -1 = tự dò
DEFAULT_CAMERA_ID = os.environ.get("DEFAULT_CAMERA_ID", "d435i_head")

# Template camera QUEN THUỘC — match theo tên thiết bị (sysfs name, lowercase).
# Cam quen luôn hiện trong danh sách (available=False khi chưa cắm).
# Cam LẠ cắm thêm được tự thêm vào danh sách với id sinh từ tên.
CAMERA_TEMPLATES: Tuple[Dict[str, Any], ...] = (
    {
        "match": "realsense",
        "id": "d435i_head",
        "label": "D435i Head",
        "kind": "d435i",
        "width": 640,
        "height": 480,
        "horizontal_fov_deg": 87.0,
        "vertical_fov_deg": 58.0,
    },
    {
        "match": "ugreen",
        "id": "ugreen_2k",
        "label": "UGREEN 2K",
        "kind": "uvc",
        "width": 1280,
        "height": 720,
        "horizontal_fov_deg": 90.0,
        "vertical_fov_deg": 60.0,
    },
)

# Mặc định cho cam lạ (không có trong template).
_GENERIC_CAMERA = {
    "kind": "uvc",
    "width": 1280,
    "height": 720,
    "horizontal_fov_deg": 78.0,
    "vertical_fov_deg": 45.0,
}

_lock = threading.Lock()
# Serialize mọi truy cập librealsense (query_devices/pipeline.start/stop). Depth +
# color RealSense dùng chung một thiết bị; gọi đồng thời sẽ SIGSEGV trong native lib.
_rs_lock = threading.Lock()
_color_hub: Optional["RgbCameraHub"] = None
_depth_hub: Optional["DepthStreamHub"] = None


def _read_video_sysfs_name(video_id: int) -> str:
    path = f"/sys/class/video4linux/video{video_id}/name"
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


# --- Auto-detect V4L2: quét node, nhóm theo thiết bị USB, chọn node MÀU -------
# Một camera vật lý tạo nhiều /dev/videoN (capture + metadata; RealSense thêm
# depth Z16 + IR GREY). Chỉ node capture CÓ FORMAT MÀU mới mở được RGB — tin
# index cứng (video4/video6) là sai ngay khi cắm lại/cắm thêm thiết bị.
_VIDIOC_QUERYCAP = 0x80685600          # _IOR('V', 0, struct v4l2_capability) (104 bytes)
_VIDIOC_ENUM_FMT = 0xC0405602          # _IOWR('V', 2, struct v4l2_fmtdesc) (64 bytes)
_V4L2_CAP_VIDEO_CAPTURE = 0x00000001
_V4L2_CAP_DEVICE_CAPS = 0x80000000
_V4L2_BUF_TYPE_VIDEO_CAPTURE = 1

# FourCC màu (RGB/YUV/nén). LƯU Ý: node IR của RealSense cũng khai UYVY —
# phải loại node có BẤT KỲ format IR/depth nào (GREY/Y8I/Y12I/Y16/Z16),
# nếu không sẽ nhận nhầm node IR làm RGB (D435i: video2=IR, video4=RGB).
_COLOR_FOURCC = {
    "MJPG", "JPEG", "YUYV", "UYVY", "YVYU", "VYUY", "NV12", "NV21",
    "YU12", "YV12", "RGB3", "BGR3", "RG24", "BG24", "H264", "HEVC",
}
_NON_COLOR_FOURCC = {"Z16", "GREY", "Y8I", "Y12I", "Y16", "Y8", "Y10", "Y12"}


def _v4l2_effective_caps(video_id: int) -> int:
    """Cờ capability hiệu lực của /dev/videoN (0 nếu không đọc được)."""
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


def _is_capture_node(video_id: int) -> bool:
    return bool(_v4l2_effective_caps(video_id) & _V4L2_CAP_VIDEO_CAPTURE)


def _enum_pixel_formats(video_id: int) -> List[str]:
    """FourCC các format node hỗ trợ (VIDIOC_ENUM_FMT). [] nếu không đọc được."""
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
            # offset pixelformat = index(4) + type(4) + flags(4) + description(32)
            fourcc = bytes(buf[44:48]).decode("ascii", "replace").strip("\x00 ")
            if fourcc:
                out.append(fourcc)
    finally:
        os.close(fd)
    return out


def _is_color_capture_node(video_id: int) -> bool:
    if not _is_capture_node(video_id):
        return False
    fmts = _enum_pixel_formats(video_id)
    if any(f in _NON_COLOR_FOURCC for f in fmts):
        return False  # node depth/IR (kể cả khi có thêm UYVY)
    return any(f in _COLOR_FOURCC for f in fmts)


def _list_video_indices() -> List[int]:
    out: List[int] = []
    try:
        for n in os.listdir("/dev"):
            if n.startswith("video") and n[5:].isdigit():
                out.append(int(n[5:]))
    except OSError:
        pass
    return sorted(out)


def _usb_device_path(video_id: int) -> str:
    """Đường dẫn sysfs THIẾT BỊ VẬT LÝ (nhóm các videoN cùng camera)."""
    try:
        p = os.path.realpath(f"/sys/class/video4linux/video{video_id}/device")
    except OSError:
        return ""
    # device trỏ tới USB *interface* (…/2-1.3:1.0) → cha là thiết bị vật lý.
    return os.path.dirname(p) if ":" in os.path.basename(p) else p


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (name or "").lower()).strip("_")
    return s[:32]


def _scan_rgb_cameras() -> List[Dict[str, Any]]:
    """Quét /dev/video*: nhóm node theo thiết bị vật lý, chọn node MÀU đầu tiên.
    Trả [{name, video_id, usb}] — mỗi camera vật lý đúng 1 entry."""
    groups: Dict[str, Dict[str, Any]] = {}
    for vid in _list_video_indices():
        usb = _usb_device_path(vid) or f"video{vid}"
        g = groups.setdefault(usb, {"name": "", "nodes": []})
        g["nodes"].append(vid)
        if not g["name"]:
            g["name"] = _read_video_sysfs_name(vid)
    out: List[Dict[str, Any]] = []
    for usb, g in groups.items():
        rgb = next((v for v in sorted(g["nodes"]) if _is_color_capture_node(v)), None)
        if rgb is None:
            continue  # thiết bị không có node màu (vd chỉ metadata) → bỏ
        out.append({"name": g["name"], "video_id": rgb, "usb": usb})
    return sorted(out, key=lambda c: c["video_id"])


# Cache TTL ngắn: /api/sensors/cameras bị poll — không ioctl toàn bộ /dev mỗi request.
_scan_cache: Dict[str, Any] = {"ts": 0.0, "result": []}
_scan_lock = threading.Lock()


def discover_cameras(force: bool = False) -> List[Dict[str, Any]]:
    """Danh sách camera HIỆN TẠI (hot-plug tự cập nhật, cache 1.5s).

    - Cam quen (CAMERA_TEMPLATES, match theo tên): luôn hiện; chưa cắm →
      available=False (frame mô phỏng + hướng dẫn).
    - Cam lạ cắm thêm: tự thêm entry mới (id sinh từ tên thiết bị).
    """
    now = time.time()
    with _scan_lock:
        if not force and now - _scan_cache["ts"] < 1.5:
            return [dict(c) for c in _scan_cache["result"]]

        found = _scan_rgb_cameras()
        cameras: List[Dict[str, Any]] = []
        used = set()

        for tpl in CAMERA_TEMPLATES:
            match = next(
                (f for f in found
                 if tpl["match"] in (f["name"] or "").lower() and f["usb"] not in used),
                None,
            )
            cam = {k: v for k, v in tpl.items() if k != "match"}
            cam["name_hint"] = tpl["match"]
            if match:
                used.add(match["usb"])
                cam.update(
                    video_id=match["video_id"],
                    device_path=f"/dev/video{match['video_id']}",
                    available=True,
                    sysfs_name=match["name"],
                )
            else:
                cam.update(video_id=None, device_path=None, available=False, sysfs_name="")
            cameras.append(cam)

        for f in found:
            if f["usb"] in used:
                continue
            base = _slug(f["name"]) or f"cam_video{f['video_id']}"
            cam_id, n = base, 2
            while any(c["id"] == cam_id for c in cameras):
                cam_id, n = f"{base}_{n}", n + 1
            cam = dict(_GENERIC_CAMERA)
            cam.update(
                id=cam_id,
                label=f["name"] or f"Camera video{f['video_id']}",
                name_hint=(f["name"] or "").lower()[:24],
                video_id=f["video_id"],
                device_path=f"/dev/video{f['video_id']}",
                available=True,
                sysfs_name=f["name"],
            )
            cameras.append(cam)

        _scan_cache.update(ts=now, result=[dict(c) for c in cameras])
        return cameras


def _camera_by_id(camera_id: str) -> Optional[Dict[str, Any]]:
    for cam in discover_cameras():
        if cam["id"] == camera_id:
            return cam
    return None


def candidate_capture_ids(preferred: Optional[int], name_hint: str = "") -> List[int]:
    """Thứ tự index nên thử: preferred → cùng tên (gần nhất) → node MÀU bất kỳ.
    Chỉ gồm node capture có format màu (bỏ metadata/depth/IR)."""
    pref = -1 if preferred is None else int(preferred)
    indices = _list_video_indices()
    caps = [i for i in indices if _is_color_capture_node(i)]
    hint = (name_hint or (_read_video_sysfs_name(pref) if pref >= 0 else "") or "").lower()
    named = [i for i in caps if hint and hint in _read_video_sysfs_name(i).lower()]

    ordered: List[int] = []
    if pref in caps:
        ordered.append(pref)
    for i in sorted(named, key=lambda i: abs(i - pref)):
        if i not in ordered:
            ordered.append(i)
    # Fallback node màu bất kỳ CHỈ khi không có hint tên — có hint mà không match
    # nghĩa là camera đó chưa cắm, đừng "mượn" camera khác.
    if not named and not hint:
        for i in sorted(caps, key=lambda i: abs(i - pref)):
            if i not in ordered:
                ordered.append(i)
    return ordered


def _build_simulated_color_payload(
    camera: Dict[str, Any],
    err_bits: Optional[List[str]] = None,
) -> Dict[str, Any]:
    t = time.time()
    ys = np.linspace(0, 1, COLOR_HEIGHT, dtype=np.float32)
    xs = np.linspace(0, 1, COLOR_WIDTH, dtype=np.float32)
    xx, yy = np.meshgrid(xs, ys)
    r = (0.5 + 0.5 * np.sin(xx * 6 + t)).astype(np.float32)
    g = (0.5 + 0.5 * np.sin(yy * 5 + t * 0.8)).astype(np.float32)
    b = (0.5 + 0.5 * np.cos((xx + yy) * 4 - t * 1.1)).astype(np.float32)
    rgb = (np.stack([r, g, b], axis=-1) * 255).astype(np.uint8)

    if not camera.get("available", True) or not camera.get("device_path"):
        note = (
            f"Chưa phát hiện {camera.get('label', 'camera')} trên USB — "
            "cắm camera vào là tự nhận (không cần restart)"
        )
    else:
        note = (
            f"Không đọc được {camera.get('label', 'camera')} — kiểm tra "
            f"{camera.get('device_path', '/dev/video?')}"
        )
    if err_bits and any("busy" in e.lower() for e in err_bits if e):
        note = "Camera bận — đổi sang camera khác hoặc dừng teleimager-server"

    payload: Dict[str, Any] = {
        "sensor": camera.get("label", "Camera"),
        "stream": "color",
        "mode": "simulated",
        "connected": False,
        "camera_id": camera["id"],
        "camera_label": camera["label"],
        "device_path": camera.get("device_path"),
        "width": int(camera.get("width", COLOR_WIDTH)),
        "height": int(camera.get("height", COLOR_HEIGHT)),
        "fps": STREAM_FPS,
        "target_fps": STREAM_FPS,
        "horizontal_fov_deg": camera.get("horizontal_fov_deg", 87.0),
        "vertical_fov_deg": camera.get("vertical_fov_deg", 58.0),
        "ts": t,
        "frame_id": int(t * 1000),
        "note": note,
    }
    try:
        payload["image_jpeg_base64"] = _encode_jpeg_rgb(rgb, quality=85)
    except Exception as exc:
        payload["image_error"] = str(exc)
    return payload


def _build_turbo_lut() -> np.ndarray:
    """LUT Turbo colormap 256 màu (học từ ip-camera-viewer/localDevice.js).

    index 0 = ĐEN (pixel không có dữ liệu depth); gần = xanh dương/lục, xa = đỏ.
    Xấp xỉ đa thức Turbo (Anton Mikhailov / Google).
    """
    lut = np.zeros((256, 3), dtype=np.uint8)
    t = np.arange(1, 256, dtype=np.float64) / 255.0
    r = 34.61 + t * (1172.33 + t * (-10793.56 + t * (33300.12 + t * (-38394.49 + t * 14825.05))))
    g = 23.31 + t * (557.33 + t * (1225.33 + t * (-3574.96 + t * (1073.77 + t * 707.56))))
    b = 27.2 + t * (3211.1 + t * (-15327.97 + t * (27814 + t * (-22569.18 + t * 6838.66))))
    lut[1:] = np.clip(np.stack([r, g, b], axis=-1), 0, 255).astype(np.uint8)
    return lut


_TURBO_LUT = _build_turbo_lut()


def _build_hot_lut() -> np.ndarray:
    """LUT 'hot' 256 màu — SÁNG/TỐI đơn điệu theo khoảng cách ("Cách 1" có màu):
    index 255 = trắng (GẦN nhất) → vàng → cam → đỏ sậm → index 1 tối (XA nhất);
    index 0 = đen (không có dữ liệu). Nhìn độ sáng là đọc được độ sâu."""
    lut = np.zeros((256, 3), dtype=np.uint8)
    t = np.arange(1, 256, dtype=np.float64) / 255.0
    r = np.clip(3.0 * t, 0.0, 1.0)
    g = np.clip(3.0 * t - 1.0, 0.0, 1.0)
    b = np.clip(3.0 * t - 2.0, 0.0, 1.0)
    lut[1:] = (np.stack([r, g, b], axis=-1) * 255).astype(np.uint8)
    return lut


_HOT_LUT = _build_hot_lut()
_GRAY_LUT = np.stack([np.arange(256)] * 3, axis=-1).astype(np.uint8)

# Kiểu hiển thị depth (đều map TUYẾN TÍNH trên dải cố định — màu ổn định):
#   "turbo" (mặc định) — 7 màu: GẦN xanh dương → lục → vàng → XA đỏ
#   "gray"             — thang xám: gần sáng, xa tối (kiểu camera công nghiệp)
#   "hot"              — gần trắng/vàng sáng, xa đỏ sậm
_DEPTH_STYLE = os.environ.get("D435I_DEPTH_STYLE", "turbo").lower()


def _parse_depth_range() -> Tuple[float, float]:
    """Dải màu depth CỐ ĐỊNH (m) — như RealSense Viewer: thang màu không co
    giãn theo frame → cùng khoảng cách luôn cùng màu, mặt phẳng đồng đều,
    không nhấp nháy. Chỉnh qua env D435I_DEPTH_RANGE="0.4:1.8" (quét carton)."""
    raw = os.environ.get("D435I_DEPTH_RANGE", "0.3:3.0")
    try:
        lo, hi = (float(x) for x in raw.split(":"))
        if hi <= lo:
            raise ValueError
        return lo, hi
    except (ValueError, TypeError):
        return 0.3, 3.0


DEPTH_RANGE_LO_M, DEPTH_RANGE_HI_M = _parse_depth_range()


def _turbo_colorize(depth_m: np.ndarray, valid: np.ndarray, lo_m: float, hi_m: float) -> np.ndarray:
    """Z (m) → RGB Turbo tuyến tính trong dải [lo_m, hi_m]. Pixel không valid = đen."""
    span = max(hi_m - lo_m, 1e-3)
    idx = np.zeros(depth_m.shape, dtype=np.uint8)
    if valid.any():
        v = (depth_m[valid] - lo_m) / span * 254.0 + 1.0
        idx[valid] = np.clip(v, 1, 255).astype(np.uint8)
    return _TURBO_LUT[idx]


def _turbo_colorize_histeq(depth: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Z → RGB Turbo qua HISTOGRAM EQUALIZATION (như rs.colorizer).

    Map tuyến tính nén cả cảnh vào một khúc thang màu → nhìn không ra tầng
    sâu. Hist-eq chia thang màu theo CDF: dải sâu nào nhiều pixel chiếm nhiều
    màu → tương phản gần/xa rõ ở MỌI khoảng cách. Gần = xanh, xa = đỏ, đen = no data.
    """
    idx = np.zeros(depth.shape, dtype=np.uint8)
    if valid.any():
        vals = depth[valid]
        hist, edges = np.histogram(vals, bins=1024)
        cdf = np.cumsum(hist).astype(np.float64)
        if cdf[-1] > 0:
            cdf /= cdf[-1]
            bin_idx = np.clip(np.searchsorted(edges, vals) - 1, 0, 1023)
            idx[valid] = (cdf[bin_idx] * 254.0 + 1.0).astype(np.uint8)
    return _TURBO_LUT[idx]


def _encode_jpeg_rgb_bytes(rgb: np.ndarray, quality: int = 82) -> bytes:
    if Image is None:
        raise RuntimeError("PIL not available for JPEG encode")
    img = Image.fromarray(rgb, mode="RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def _encode_jpeg_rgb(rgb: np.ndarray, quality: int = 82) -> str:
    return base64.b64encode(_encode_jpeg_rgb_bytes(rgb, quality)).decode("ascii")


def _probe_zmq_once(timeout_ms: int = 400) -> bool:
    """Kiểm tra nhanh xem teleimager có publish ZMQ không."""
    if not os.path.isfile(TELEIMAGER_PYTHON):
        return False
    script = f"""
import zmq
ctx = zmq.Context.instance()
sock = ctx.socket(zmq.SUB)
sock.connect("tcp://{TELEIMAGER_ZMQ_HOST}:{TELEIMAGER_ZMQ_PORT}")
sock.setsockopt_string(zmq.SUBSCRIBE, "")
sock.setsockopt(zmq.RCVTIMEO, {timeout_ms})
try:
    data = sock.recv()
    print(len(data))
except Exception:
    print(0)
"""
    try:
        out = subprocess.run(
            [TELEIMAGER_PYTHON, "-c", script],
            capture_output=True,
            text=True,
            timeout=max(1.0, timeout_ms / 1000.0 + 0.5),
        )
        return out.stdout.strip().isdigit() and int(out.stdout.strip()) > 0
    except Exception:
        return False


class TeleimagerColorBridge:
    """Drain ZMQ trong subprocess; parent đọc stdout không block."""

    _WORKER = f"""
import time, zmq
ctx = zmq.Context.instance()
sock = ctx.socket(zmq.SUB)
sock.connect("tcp://{TELEIMAGER_ZMQ_HOST}:{TELEIMAGER_ZMQ_PORT}")
sock.setsockopt_string(zmq.SUBSCRIBE, "")
sock.setsockopt(zmq.RCVHWM, 1)
sock.setsockopt(zmq.CONFLATE, 1)
poller = zmq.Poller()
poller.register(sock, zmq.POLLIN)
while True:
    events = dict(poller.poll(80))
    if sock not in events:
        continue
    try:
        data = sock.recv(zmq.NOBLOCK)
    except Exception:
        continue
    if not data:
        continue
    import sys
    sys.stdout.buffer.write(len(data).to_bytes(4, "big"))
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()
"""

    def __init__(self) -> None:
        self._proc: Optional[subprocess.Popen] = None
        self._latest_jpeg: Optional[bytes] = None
        self._latest_ts = 0.0
        self._frame_id = 0
        self._fps = 0.0
        self._last_fps_ts = 0.0
        self._error: Optional[str] = None
        self._running = True
        self._spawn_worker()
        self._pump_thread = threading.Thread(target=self._pump_loop, daemon=True)
        self._pump_thread.start()

    def _spawn_worker(self) -> None:
        if self._proc and self._proc.poll() is None:
            try:
                if self._proc.stdin:
                    self._proc.stdin.close()
                self._proc.kill()
            except Exception:
                pass
        if not os.path.isfile(TELEIMAGER_PYTHON):
            self._error = f"teleimager python not found: {TELEIMAGER_PYTHON}"
            self._proc = None
            return
        try:
            self._proc = subprocess.Popen(
                [TELEIMAGER_PYTHON, "-c", self._WORKER],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
            )
            self._error = None
        except Exception as exc:
            self._error = str(exc)
            self._proc = None

    def _pump_loop(self) -> None:
        while self._running:
            proc = self._proc
            if not proc or proc.poll() is not None:
                time.sleep(0.5)
                self._spawn_worker()
                continue
            stdout = proc.stdout
            if not stdout:
                time.sleep(0.1)
                continue
            try:
                ready, _, _ = select.select([stdout], [], [], 0.12)
                if not ready:
                    continue
                hdr = stdout.read(4)
                if len(hdr) < 4:
                    continue
                size = int.from_bytes(hdr, "big")
                if size <= 0 or size > 5_000_000:
                    continue
                data = stdout.read(size)
                if len(data) != size:
                    continue
                now = time.time()
                self._latest_jpeg = data
                self._latest_ts = now
                self._frame_id += 1
                if self._last_fps_ts > 0:
                    dt = now - self._last_fps_ts
                    if dt > 0.01:
                        self._fps = round(1.0 / dt, 1)
                self._last_fps_ts = now
            except Exception as exc:
                self._error = str(exc)
                time.sleep(0.2)

    def get_latest(self) -> Tuple[Optional[bytes], Dict[str, Any]]:
        jpg = self._latest_jpeg
        meta: Dict[str, Any] = {
            "frame_id": self._frame_id,
            "ts": self._latest_ts,
            "fps": self._fps or float(STREAM_FPS),
        }
        if jpg and cv2 is not None:
            arr = np.frombuffer(jpg, dtype=np.uint8)
            bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if bgr is not None:
                h, w = bgr.shape[:2]
                meta["width"] = w
                meta["height"] = h
        return jpg, meta

    @property
    def error(self) -> Optional[str]:
        return self._error

    @property
    def alive(self) -> bool:
        return self._latest_jpeg is not None and (time.time() - self._latest_ts) < STALE_SEC

    def stop(self, join: bool = True) -> None:
        """Dừng pump thread + kill subprocess worker.

        join=False cho lối switch camera (không chặn request thread ~1s);
        join=True cho lối thoát process (đảm bảo thread đã thoát hẳn).
        """
        self._running = False
        proc = self._proc
        if proc is not None:
            try:
                proc.kill()  # kill trước → select/read trong pump unblock ngay
            except Exception:
                pass
            self._proc = None
        if join and self._pump_thread is not None:
            self._pump_thread.join(timeout=1.0)


class OpenCvColorCapture:
    """Đọc /dev/videoN qua V4L2 — bật/tắt theo camera đang chọn.

    HOT-PLUG: không bỏ cuộc khi thiết bị vắng mặt — retry backoff (tối đa 5s),
    mỗi lần dò lại node theo tên → rút ra cắm lại (kể cả đổi index) tự nhận.
    """

    def __init__(
        self,
        video_id: Optional[int] = None,
        width: int = 640,
        height: int = 480,
        *,
        autostart: bool = False,
        name_hint: str = "",
    ) -> None:
        self._video_id = video_id
        self._name_hint = name_hint
        self._resolved_id: Optional[int] = None  # index đã auto-detect (cache)
        self._width = width
        self._height = height
        self._cap = None
        self._cap_lock = threading.Lock()
        self._open_fails = 0
        self._latest_jpeg: Optional[bytes] = None
        self._latest_wh: Tuple[int, int] = (width, height)
        self._latest_ts = 0.0
        self._frame_id = 0
        self._fps = 0.0
        self._last_fps_ts = 0.0
        self._error: Optional[str] = None
        self._running = True
        self._disabled = True
        self._thread_started = False
        self._thread = threading.Thread(target=self._loop, daemon=True)
        if autostart:
            self.enable()

    def enable(self, video_id: Optional[int] = None) -> None:
        if video_id is not None:
            self._video_id = video_id  # discovery mới nhất biết node hiện tại
        self._disabled = False
        self._open_fails = 0  # power-on / switch → cho phép thử mở lại
        self._resolved_id = None  # dò lại node (thiết bị có thể đổi index sau khi cắm lại)
        if not self._thread_started:
            self._thread_started = True
            self._thread.start()

    def disable(self) -> None:
        self._disabled = True
        # Khoá cùng _cap_lock với _loop → release() không bao giờ chồng lấn read().
        with self._cap_lock:
            if self._cap is not None:
                try:
                    self._cap.release()
                except Exception:
                    pass
                self._cap = None

    def _try_open(self, idx: int):
        """Thử mở 1 node theo index rồi theo device-path (index đôi khi mở lỗi)."""
        for target in (idx, f"/dev/video{idx}"):
            try:
                cap = cv2.VideoCapture(target, cv2.CAP_V4L2)
            except Exception:
                cap = None
            if cap is not None and cap.isOpened():
                return cap
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass
        return None

    def _open_locked(self) -> bool:
        """Mở node V4L2 capture (auto-detect index đúng). Gọi khi đang giữ _cap_lock."""
        if self._disabled or cv2 is None:
            if cv2 is None:
                self._error = "opencv not available"
            return False
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None

        # Dùng index đã resolve; nếu chưa có thì dò danh sách ứng viên (node MÀU).
        if self._resolved_id is not None:
            candidates = [self._resolved_id]
        else:
            candidates = candidate_capture_ids(self._video_id, self._name_hint)
        if not candidates:
            hint = self._name_hint or f"/dev/video{self._video_id}"
            self._error = f"chưa thấy camera ({hint}) — chờ cắm thiết bị"
            return False

        for idx in candidates:
            cap = self._try_open(idx)
            if cap is None:
                continue
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self._width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self._height)
            cap.set(cv2.CAP_PROP_FPS, STREAM_FPS)
            self._cap = cap
            self._error = None
            if idx != self._video_id and self._resolved_id != idx:
                print(f"[camera] auto-detect: hint video{self._video_id} → /dev/video{idx}")
            self._resolved_id = idx
            return True

        self._resolved_id = None  # cho phép dò lại lần sau
        self._error = f"cannot open capture node (thử: {candidates})"
        return False

    def _loop(self) -> None:
        while self._running:
            if self._disabled:
                time.sleep(0.5)
                continue
            # Giữ _cap_lock quanh cả open + read: disable() sẽ chờ read() xong
            # rồi mới release, tránh use-after-free trong V4L2 native.
            open_failed = False
            with self._cap_lock:
                if self._disabled:
                    continue
                if self._cap is None or not self._cap.isOpened():
                    if not self._open_locked():
                        open_failed = True
                        ok, frame = False, None
                    else:
                        ok, frame = self._cap.read()
                else:
                    ok, frame = self._cap.read()
            if open_failed:
                # HOT-PLUG: không disable vĩnh viễn — backoff tăng dần (tối đa 5s)
                # và dò lại node mỗi lần → cắm camera vào là tự nhận.
                self._open_fails += 1
                self._resolved_id = None
                time.sleep(min(5.0, 1.0 + 0.5 * self._open_fails))
                continue
            self._open_fails = 0
            if not ok or frame is None:
                if "busy" in (self._error or "").lower():
                    self._disabled = True
                time.sleep(0.05)
                continue
            ok_enc, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            if not ok_enc:
                continue
            now = time.time()
            self._latest_jpeg = buf.tobytes()
            self._latest_wh = (frame.shape[1], frame.shape[0])  # cache dims: khỏi imdecode mỗi request
            self._latest_ts = now
            self._frame_id += 1
            if self._last_fps_ts > 0:
                dt = now - self._last_fps_ts
                if dt > 0.01:
                    self._fps = round(1.0 / dt, 1)
            self._last_fps_ts = now

    def get_latest(self) -> Tuple[Optional[bytes], Dict[str, Any]]:
        w, h = self._latest_wh
        return self._latest_jpeg, {
            "frame_id": self._frame_id,
            "ts": self._latest_ts,
            "fps": self._fps or float(STREAM_FPS),
            "width": w,
            "height": h,
        }

    @property
    def error(self) -> Optional[str]:
        return self._error

    @property
    def alive(self) -> bool:
        return (
            not self._disabled
            and self._latest_jpeg is not None
            and (time.time() - self._latest_ts) < STALE_SEC
        )

    def stop(self) -> None:
        """Dừng loop + join trước khi release cap → không release khi đang read()."""
        self._running = False
        self._disabled = True
        if self._thread_started:
            self._thread.join(timeout=1.5)
        with self._cap_lock:
            if self._cap is not None:
                try:
                    self._cap.release()
                except Exception:
                    pass
                self._cap = None


class D435iHeadColorSource:
    """D435i head: teleimager ZMQ → librealsense hub (chung với depth) → V4L2."""

    def __init__(self) -> None:
        self._teleimager: Optional[TeleimagerColorBridge] = None
        self._opencv: Optional[OpenCvColorCapture] = None
        self._realsense: Optional[RealSenseD435iHub] = None
        self._active_mode = "starting"
        self._enabled = False

    def enable(self) -> None:
        if self._enabled:
            return
        self._enabled = True
        # Node RGB hiện tại của D435i từ discovery (None nếu chưa cắm — capture
        # sẽ tự retry/hot-plug theo name_hint).
        cam = _camera_by_id("d435i_head") or {}
        video_id = cam.get("video_id")
        if video_id is None and HEAD_CAMERA_VIDEO_ID >= 0:
            video_id = HEAD_CAMERA_VIDEO_ID  # override thủ công qua env D435I_VIDEO_ID
        self._teleimager = TeleimagerColorBridge()
        # KHÔNG autostart OpenCV — nếu OpenCV giữ node RGB trước, librealsense
        # hub (depth+color) sẽ không claim được thiết bị. OpenCV chỉ bật ở
        # nhánh fallback trong _select_source_loop.
        self._opencv = OpenCvColorCapture(video_id, autostart=False, name_hint="realsense")
        threading.Thread(target=self._select_source_loop, daemon=True).start()

    def disable(self) -> None:
        self._enabled = False
        if self._teleimager:
            self._teleimager.stop(join=False)  # switch nhanh, không chặn request
            self._teleimager = None
        if self._opencv:
            self._opencv.disable()
            self._opencv = None
        if self._realsense:
            self._realsense.disable()
            self._realsense = None

    def stop(self) -> None:
        """Dừng hẳn (join thread + release native) cho lối thoát process."""
        self._enabled = False
        if self._teleimager:
            self._teleimager.stop()
            self._teleimager = None
        if self._opencv:
            self._opencv.stop()
            self._opencv = None
        if self._realsense:
            self._realsense.stop()
            self._realsense = None

    def _ensure_realsense(self) -> RealSenseD435iHub:
        if self._realsense is None:
            self._realsense = _get_rs_hub()
        return self._realsense

    def _select_source_loop(self) -> None:
        while self._enabled:
            time.sleep(0.15)
            # Chụp ref local: disable()/stop() có thể set None đồng thời từ thread khác.
            opencv = self._opencv
            teleimager = self._teleimager
            if not self._enabled or opencv is None:
                return
            if _probe_zmq_once(500):
                self._active_mode = "teleimager"
                opencv.disable()
                return

            # 1) librealsense hub — chung pipeline với depth, filter Intel.
            rs_cap = self._ensure_realsense()
            rs_cap.enable()
            deadline = time.time() + 3.0
            while time.time() < deadline and self._enabled:
                if rs_cap.alive:
                    self._active_mode = "live"
                    opencv.disable()
                    if teleimager:
                        teleimager.stop(join=False)
                    return
                time.sleep(0.15)

            # 2) Fallback V4L2/OpenCV (thiếu pyrealsense2 / pipeline lỗi).
            opencv.enable()
            deadline = time.time() + 2.5
            while time.time() < deadline and self._enabled:
                if opencv.alive:
                    self._active_mode = "opencv"
                    if teleimager:
                        teleimager.stop(join=False)
                    return
                time.sleep(0.1)

            if teleimager and teleimager.alive:
                self._active_mode = "teleimager"
                opencv.disable()
                return

            # Không nguồn nào sống → mô phỏng, NHƯNG giữ opencv retry (hot-plug):
            # cắm D435i vào là build_payload tự chuyển sang nguồn thật.
            self._active_mode = "simulated"
            return

    def latest_jpeg(self) -> Optional[bytes]:
        """JPEG thô của nguồn RGB đang sống (cho MJPEG stream).
        Fallback: simulated frame nếu không có nguồn thật."""
        for src in (self._teleimager, self._realsense, self._opencv):
            if not src:
                continue
            jpg, _ = src.get_latest()
            if jpg and src.alive:
                return jpg
        cam = _camera_by_id("d435i_head") or {}
        payload = _build_simulated_color_payload(cam)
        b64 = payload.get("image_jpeg_base64")
        if b64:
            return base64.b64decode(b64)
        return None

    def build_payload(self, camera: Dict[str, Any]) -> Dict[str, Any]:
        sources = [
            ("teleimager", self._teleimager),
            ("live", self._realsense),
            ("opencv", self._opencv),
        ]
        for mode, src in sources:
            if not src:
                continue
            jpg, meta = src.get_latest()
            if jpg and src.alive:
                note = (
                    f"RGB realtime — teleimager ZMQ :{TELEIMAGER_ZMQ_PORT}"
                    if mode == "teleimager"
                    else (
                        f"RGB realtime — {camera.get('device_path') or 'V4L2'}"
                        if mode == "opencv"
                        else "RGB realtime — RealSense trực tiếp"
                    )
                )
                serial = meta.get("device_serial")
                payload: Dict[str, Any] = {
                    "sensor": camera.get("label", "Camera"),
                    "stream": "color",
                    "mode": mode,
                    "connected": True,
                    "source": mode if mode != "live" else "realsense",
                    "camera_id": camera["id"],
                    "camera_label": camera["label"],
                    "device_path": camera.get("device_path"),
                    "width": meta.get("width", camera.get("width", 640)),
                    "height": meta.get("height", camera.get("height", 480)),
                    "fps": meta.get("fps", STREAM_FPS),
                    "target_fps": STREAM_FPS,
                    "horizontal_fov_deg": camera.get("horizontal_fov_deg", 87.0),
                    "vertical_fov_deg": camera.get("vertical_fov_deg", 58.0),
                    "ts": meta.get("ts", time.time()),
                    "frame_id": meta.get("frame_id", 0),
                    "image_jpeg_base64": base64.b64encode(jpg).decode("ascii"),
                    "note": note,
                }
                if serial:
                    payload["device_serial"] = serial
                return payload

        err_bits = [
            *( [self._teleimager.error] if self._teleimager and self._teleimager.error else [] ),
            *( [self._opencv.error] if self._opencv and self._opencv.error else [] ),
            *( [self._realsense.error] if self._realsense and self._realsense.error else [] ),
        ]
        return _build_simulated_color_payload(camera, err_bits=err_bits)


class RgbCameraHub:
    """Quản lý nhiều camera RGB — chỉ mở một camera tại một thời điểm."""

    def __init__(self) -> None:
        self._switch_lock = threading.Lock()
        self._active_id = DEFAULT_CAMERA_ID
        self._powered = True
        self._d435i: Optional[D435iHeadColorSource] = None
        self._uvc: Dict[str, OpenCvColorCapture] = {}
        if _camera_by_id(self._active_id):
            self._activate_locked(self._active_id)

    @property
    def active_camera_id(self) -> str:
        return self._active_id

    @property
    def powered(self) -> bool:
        return self._powered

    def set_power(self, on: bool) -> bool:
        """Bật/tắt camera active: tắt = release thiết bị (hết spam mở), bật = mở lại."""
        with self._switch_lock:
            if on == self._powered:
                return True
            if on:
                self._activate_locked(self._active_id)
            else:
                self._deactivate_locked(self._active_id)
            self._powered = on
        return True

    def _off_payload(self) -> Dict[str, Any]:
        camera = _camera_by_id(self._active_id) or {}
        return {
            "sensor": camera.get("label", "Camera"),
            "stream": "color",
            "mode": "off",
            "connected": False,
            "powered": False,
            "camera_id": self._active_id,
            "camera_label": camera.get("label"),
            "note": "Camera đang tắt — bật lại để xem",
        }

    def set_active_camera(self, camera_id: str) -> bool:
        if not _camera_by_id(camera_id):
            return False
        with self._switch_lock:
            if camera_id == self._active_id:
                return True
            self._deactivate_locked(self._active_id)
            self._active_id = camera_id
            self._activate_locked(camera_id)
        return True

    def _deactivate_locked(self, camera_id: str) -> None:
        cam = _camera_by_id(camera_id)
        if not cam:
            return
        if cam["kind"] == "d435i":
            if self._d435i:
                self._d435i.disable()
        elif camera_id in self._uvc:
            self._uvc[camera_id].disable()

    def _activate_locked(self, camera_id: str) -> None:
        cam = _camera_by_id(camera_id)
        if not cam:
            return
        if cam["kind"] == "d435i":
            if self._d435i is None:
                self._d435i = D435iHeadColorSource()
            self._d435i.enable()
        else:
            video_id = cam.get("video_id")  # None nếu chưa cắm — capture tự hot-plug
            if camera_id not in self._uvc:
                self._uvc[camera_id] = OpenCvColorCapture(
                    video_id=video_id,
                    width=int(cam.get("width", 640)),
                    height=int(cam.get("height", 480)),
                    name_hint=str(cam.get("name_hint", "")),
                )
            self._uvc[camera_id].enable(video_id)

    def _live_payload(
        self,
        camera: Dict[str, Any],
        mode: str,
        jpg: bytes,
        meta: Dict[str, Any],
        note: str,
        serial: Optional[str] = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "sensor": camera.get("label", "Camera"),
            "stream": "color",
            "mode": mode,
            "connected": True,
            "source": mode if mode != "live" else "realsense",
            "camera_id": camera["id"],
            "camera_label": camera["label"],
            "device_path": camera.get("device_path"),
            "width": meta.get("width", camera.get("width", 640)),
            "height": meta.get("height", camera.get("height", 480)),
            "fps": meta.get("fps", STREAM_FPS),
            "target_fps": STREAM_FPS,
            "horizontal_fov_deg": camera.get("horizontal_fov_deg", 87.0),
            "vertical_fov_deg": camera.get("vertical_fov_deg", 58.0),
            "ts": meta.get("ts", time.time()),
            "frame_id": meta.get("frame_id", 0),
            "image_jpeg_base64": base64.b64encode(jpg).decode("ascii"),
            "note": note,
        }
        if serial:
            payload["device_serial"] = serial
        return payload

    def shutdown(self) -> None:
        """Dừng mọi nguồn RGB (d435i + uvc) cho lối thoát process."""
        with self._switch_lock:
            if self._d435i:
                self._d435i.stop()
            for cap in self._uvc.values():
                cap.stop()

    def get_latest_jpeg(self) -> Optional[bytes]:
        """JPEG thô của camera active (cho MJPEG — không base64, không JSON).
        Fallback: simulated frame nếu không có nguồn thật."""
        if not self._powered:
            return None
        camera = _camera_by_id(self._active_id)
        if camera and camera["kind"] == "d435i" and self._d435i:
            return self._d435i.latest_jpeg()
        capture = self._uvc.get(self._active_id)
        if capture:
            jpg, _ = capture.get_latest()
            if jpg and capture.alive:
                return jpg
        cam = camera or {}
        payload = _build_simulated_color_payload(cam)
        b64 = payload.get("image_jpeg_base64")
        if b64:
            return base64.b64decode(b64)
        return None

    def _no_camera_payload(self) -> Dict[str, Any]:
        return {
            "sensor": "Camera",
            "stream": "color",
            "mode": "disconnected",
            "connected": False,
            "powered": self._powered,
            "camera_id": self._active_id,
            "note": "Không tìm thấy camera RGB (kiểm tra /dev/video*)",
        }

    def get_frame(self) -> Dict[str, Any]:
        if not self._powered:
            return self._off_payload()
        camera = _camera_by_id(self._active_id)
        if camera is None:
            cams = discover_cameras()
            camera = cams[0] if cams else None
        if camera is None:
            return self._no_camera_payload()
        if camera["kind"] == "d435i" and self._d435i:
            payload = self._d435i.build_payload(camera)
        else:
            capture = self._uvc.get(self._active_id)
            if capture:
                jpg, meta = capture.get_latest()
                if jpg and capture.alive:
                    payload = self._live_payload(
                        camera,
                        "opencv",
                        jpg,
                        meta,
                        f"RGB realtime — {camera.get('device_path', '/dev/video?')}",
                    )
                else:
                    payload = _build_simulated_color_payload(camera, err_bits=[capture.error])
            else:
                payload = _build_simulated_color_payload(camera)
        payload["powered"] = True
        return payload


class RealSenseD435iHub:
    """MỘT rs.pipeline duy nhất làm chủ D435i — xuất cả DEPTH + COLOR.

    Giải quyết tận gốc xung đột thiết bị: trước đây OpenCV giữ node RGB còn
    librealsense cố claim cả camera → VIDIOC_S_FMT errno=5. Giờ librealsense
    là chủ duy nhất; V4L2/OpenCV chỉ còn là fallback khi thiếu pyrealsense2.

    Depth đi qua bộ lọc CHÍNH THỨC của Intel (đúng khuyến nghị):
      decimation(2) → spatial(mag 2, α 0.5, δ 20) → temporal → hole_filling(1)
    Kèm emitter ON + laser power MAX (mục 4 checklist).
    """

    # Không ai hỏi ảnh trong ngần này giây thì _loop() ngừng xử lý frame (vẫn
    # giữ pipeline sống). 2 s đủ để một client poll 1 Hz không bị ngắt quãng.
    IDLE_SEC = float(os.environ.get("D435I_IDLE_SEC", "2.0"))

    def __init__(self) -> None:
        self._pipeline = None
        self._filters: Tuple = ()
        self._scale = 0.001
        self._serial: Optional[str] = None
        self._name: Optional[str] = None
        self._depth_m: Optional[np.ndarray] = None
        self._depth_ts = 0.0
        # Lần cuối có client hỏi ảnh — _loop() dùng để bỏ xử lý khi không ai xem.
        self._last_demand_ts = 0.0
        self._color_jpg: Optional[bytes] = None
        self._color_ts = 0.0
        self._color_meta: Dict[str, Any] = {}
        self._frame_id = 0
        self._fps = 0.0
        self._last_fps_ts = 0.0
        self._error: Optional[str] = None
        self._running = False
        self._lock = threading.Lock()

    @property
    def error(self) -> Optional[str]:
        return self._error

    @property
    def depth_alive(self) -> bool:
        return self._running and (time.time() - self._depth_ts) < STALE_SEC

    @property
    def alive(self) -> bool:  # RGB (giao diện chung với các color source khác)
        return self._running and (time.time() - self._color_ts) < STALE_SEC

    def ensure_running(self) -> bool:
        """Bảo đảm pipeline chạy. Trả True khi depth frame đầu đã về."""
        if rs is None:
            self._error = "pyrealsense2 not installed"
            return False
        if self.depth_alive:
            return True
        return self._start()

    def _start(self) -> bool:
        self.stop()
        with _rs_lock:
            try:
                ctx = rs.context()
                devs = ctx.query_devices()
                if len(devs) == 0:
                    raise RuntimeError("No RealSense device found")
                dev = devs[0]
                self._serial = dev.get_info(rs.camera_info.serial_number)
                self._name = dev.get_info(rs.camera_info.name)
                cfg = rs.config()
                cfg.enable_device(self._serial)
                cfg.enable_stream(rs.stream.depth, DEPTH_WIDTH, DEPTH_HEIGHT,
                                  rs.format.z16, STREAM_FPS)
                cfg.enable_stream(rs.stream.color, 640, 480, rs.format.bgr8, STREAM_FPS)
                pipe = rs.pipeline()
                profile = pipe.start(cfg)
                sensor = profile.get_device().first_depth_sensor()
                self._scale = float(sensor.get_depth_scale())
                # Emitter ON + laser MAX — carton/mặt phẳng không mất depth.
                try:
                    if sensor.supports(rs.option.emitter_enabled):
                        sensor.set_option(rs.option.emitter_enabled, 1)
                    if sensor.supports(rs.option.laser_power):
                        rng = sensor.get_option_range(rs.option.laser_power)
                        sensor.set_option(rs.option.laser_power, rng.max)
                except Exception:
                    pass
                # Bộ lọc chính thức Intel — thông số khuyến nghị.
                dec = rs.decimation_filter()
                dec.set_option(rs.option.filter_magnitude, 2)
                spat = rs.spatial_filter()
                spat.set_option(rs.option.filter_magnitude, 2)
                spat.set_option(rs.option.filter_smooth_alpha, 0.5)
                spat.set_option(rs.option.filter_smooth_delta, 20)
                temp = rs.temporal_filter()
                hole = rs.hole_filling_filter()
                hole.set_option(rs.option.holes_fill, 1)
                self._filters = (dec, spat, temp, hole)
                self._pipeline = pipe
                self._error = None
            except Exception as exc:
                self._error = str(exc)
                self._pipeline = None
                return False
        self._running = True
        # Cho phép xử lý ngay lúc khởi động: vòng dưới chờ _depth_ts > 0 để xác
        # nhận camera thật sự có frame. Không mark thì _loop bỏ qua mọi frame,
        # _depth_ts đứng ở 0 và start() luôn báo thất bại.
        self._mark_demand()
        threading.Thread(target=self._loop, daemon=True).start()
        deadline = time.time() + 3.0
        while time.time() < deadline:
            if self._depth_ts > 0:
                print(f"[rs-hub] D435i live qua librealsense (depth+color, filter Intel)")
                return True
            time.sleep(0.05)
        self.stop()
        self._error = self._error or "pipeline chạy nhưng không có frame"
        return False

    def _loop(self) -> None:
        while self._running and self._pipeline is not None:
            idle = (time.time() - self._last_demand_ts) > self.IDLE_SEC
            try:
                if idle:
                    # poll_for_frames() KHÔNG chặn — trả None ngay nếu chưa có
                    # frame. wait_for_frames() thì chặn tới 1000 ms trong code
                    # C và GIỮ GIL suốt thời gian đó, khiến callback DDS của
                    # LiDAR không được lịch chạy: đo được backend chỉ nhận 14-17
                    # frame rồi connected=false vĩnh viễn, trong khi LiDAR vẫn
                    # phát đủ 10 Hz. Chặn import pyrealsense2 -> LiDAR chạy
                    # >150 frame liên tục. Nhàn rỗi thì poll + ngủ ngắn để nhả
                    # GIL, vẫn rút frame nên pipeline không dồn buffer.
                    frames = self._pipeline.poll_for_frames()
                    if not frames:
                        time.sleep(0.03)
                        continue
                    time.sleep(0.03)
                    continue
                frames = self._pipeline.wait_for_frames(timeout_ms=1000)
            except Exception as exc:
                self._error = str(exc)
                break
            now = time.time()

            try:
                d = frames.get_depth_frame()
                if d:
                    f = d
                    for filt in self._filters:
                        f = filt.process(f)
                    arr = np.asanyarray(f.get_data()).astype(np.float32) * self._scale
                    with self._lock:
                        self._depth_m = arr
                        self._depth_ts = now
                c = frames.get_color_frame()
                if c and cv2 is not None:
                    bgr = np.asanyarray(c.get_data())
                    ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
                    if ok:
                        self._frame_id += 1
                        if self._last_fps_ts > 0:
                            dt = now - self._last_fps_ts
                            if dt > 0.01:
                                self._fps = round(1.0 / dt, 1)
                        self._last_fps_ts = now
                        with self._lock:
                            self._color_jpg = buf.tobytes()
                            self._color_ts = now
                            self._color_meta = {
                                "frame_id": self._frame_id,
                                "ts": now,
                                "fps": self._fps or float(STREAM_FPS),
                                "width": int(bgr.shape[1]),
                                "height": int(bgr.shape[0]),
                                "device_serial": self._serial,
                            }
            except Exception as exc:
                self._error = str(exc)
        running = self._running
        self._running = False
        if running:
            self._close()

    def _close(self) -> None:
        with _rs_lock:
            if self._pipeline is not None:
                try:
                    self._pipeline.stop()
                except Exception:
                    pass
                self._pipeline = None

    def _mark_demand(self) -> None:
        """Có client hỏi ảnh — cho _loop() xử lý frame trở lại."""
        self._last_demand_ts = time.time()

    def read_depth_m(self) -> Tuple[Optional[np.ndarray], float]:
        self._mark_demand()
        with self._lock:
            return self._depth_m, self._depth_ts

    def get_latest(self) -> Tuple[Optional[bytes], Dict[str, Any]]:
        """RGB JPEG + meta — cùng giao diện với các color source khác."""
        self._mark_demand()
        with self._lock:
            return self._color_jpg, dict(self._color_meta)

    # Giao diện enable/disable/stop cho D435iHeadColorSource
    def enable(self) -> None:
        self.ensure_running()

    def disable(self) -> None:
        pass  # hub do depth dùng chung — không tắt theo RGB

    def stop(self) -> None:
        self._running = False
        self._close()
        with self._lock:
            self._depth_m = None
            self._depth_ts = 0.0
            self._color_jpg = None
            self._color_ts = 0.0


_rs_hub: Optional[RealSenseD435iHub] = None


def _get_rs_hub() -> RealSenseD435iHub:
    global _rs_hub
    with _lock:
        if _rs_hub is None:
            _rs_hub = RealSenseD435iHub()
        return _rs_hub


def _find_depth_node() -> Optional[int]:
    """Node V4L2 có format Z16 (depth) — RealSense D435i tách node depth/RGB."""
    for vid in _list_video_indices():
        if _is_capture_node(vid) and "Z16" in _enum_pixel_formats(vid):
            return vid
    return None


class V4l2DepthReader:
    """Đọc raw Z16 từ node depth qua v4l2-ctl (học từ ip-camera-viewer).

    KHÔNG dùng librealsense → không claim cả thiết bị USB, nên chạy SONG SONG
    với node RGB (OpenCV) được — librealsense mở depth khi OpenCV đang giữ
    node màu sẽ lỗi VIDIOC_S_FMT errno=5.
    fourcc phải là 'Z16 ' (có space padding) đúng như RealSense khai báo.
    """

    def __init__(self, width: int, height: int, fps: int = STREAM_FPS) -> None:
        self._w, self._h, self._fps = width, height, fps
        self._frame_bytes = width * height * 2
        self._proc: Optional[subprocess.Popen] = None
        self._latest: Optional[np.ndarray] = None  # uint16 (mm)
        self._latest_ts = 0.0
        self._lock = threading.Lock()
        self._running = False

    @staticmethod
    def _reap_orphans(video_id: int) -> None:
        """Kill v4l2-ctl MỒ CÔI (ppid=1) còn giữ node — sót lại khi backend
        trước bị SIGKILL. Không đụng v4l2-ctl có cha (phiên người dùng)."""
        try:
            for pid in os.listdir("/proc"):
                if not pid.isdigit():
                    continue
                try:
                    with open(f"/proc/{pid}/cmdline", "rb") as f:
                        cmdline = f.read().decode("utf-8", "replace")
                    if "v4l2-ctl" not in cmdline or f"/dev/video{video_id}" not in cmdline:
                        continue
                    with open(f"/proc/{pid}/stat") as f:
                        ppid = int(f.read().split()[3])
                    if ppid == 1:
                        print(f"[depth] dọn v4l2-ctl mồ côi pid={pid} (giữ /dev/video{video_id})")
                        os.kill(int(pid), 9)
                except (OSError, ValueError, IndexError):
                    continue
        except OSError:
            pass

    def start(self, video_id: int) -> bool:
        self.stop()
        self._reap_orphans(video_id)
        cmd = [
            "v4l2-ctl", "-d", f"/dev/video{video_id}",
            f"--set-fmt-video=width={self._w},height={self._h},pixelformat=Z16 ",
            f"--set-parm={self._fps}",
            "--stream-mmap=8",  # 8 buffer — mặc định 4 dễ tearing khi backpressure
            "--stream-to=-",
        ]
        try:
            self._proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
            )
        except Exception:
            self._proc = None
            return False
        self._running = True
        threading.Thread(target=self._read_loop, daemon=True).start()
        # Chờ frame đầu (xác nhận node stream được, không phải chỉ spawn được).
        deadline = time.time() + 3.0
        while time.time() < deadline:
            if self._latest_ts > 0:
                return True
            if self._proc.poll() is not None:
                self._running = False
                return False
            time.sleep(0.05)
        self.stop()
        return False

    def _read_loop(self) -> None:
        proc = self._proc
        stdout = proc.stdout if proc else None
        buf = b""
        while self._running and proc and proc.poll() is None and stdout:
            try:
                chunk = stdout.read(self._frame_bytes - len(buf))
            except Exception:
                break
            if not chunk:
                break
            buf += chunk
            if len(buf) < self._frame_bytes:
                continue
            arr = np.frombuffer(buf, dtype=np.uint16).reshape(self._h, self._w)
            buf = b""
            with self._lock:
                self._latest = arr
                self._latest_ts = time.time()
        self._running = False

    def read_latest(self) -> Tuple[Optional[np.ndarray], float]:
        with self._lock:
            return self._latest, self._latest_ts

    @property
    def alive(self) -> bool:
        return self._running and (time.time() - self._latest_ts) < STALE_SEC

    def stop(self) -> None:
        self._running = False
        proc = self._proc
        self._proc = None
        if proc is not None:
            try:
                proc.kill()
                proc.wait(timeout=1.0)
            except Exception:
                pass
        with self._lock:
            self._latest = None
            self._latest_ts = 0.0


class DepthStreamHub:
    """Depth cache — ưu tiên librealsense hub (filter Intel chính thức),
    fallback V4L2 Z16 + filter numpy khi thiếu pyrealsense2."""

    def __init__(self) -> None:
        self._depth_mode = "simulated"
        self._depth_error: Optional[str] = None
        self._device_name: Optional[str] = None
        self._device_serial: Optional[str] = None
        self._latest_rgb: Optional[np.ndarray] = None
        self._latest_stats: Dict[str, Any] = {}
        self._latest_ts = 0.0
        self._frame_id = 0
        self._fps = 0.0
        self._last_fps_ts = 0.0
        self._teleimager_holds_camera = False
        self._last_probe_ts = 0.0
        self._last_open_ts = 0.0
        self._v4l2 = V4l2DepthReader(DEPTH_WIDTH, DEPTH_HEIGHT)
        self._depth_source = None  # "realsense" | "v4l2" khi live
        self._z16_unit = None      # m/đơn-vị Z16 — ước lượng 1 lần từ cảnh
        # Post-processing state (temporal persistency) — CHỈ cho đường V4L2;
        # đường librealsense đã có filter chính thức của Intel.
        self._pp_last = None       # giá trị depth cuối cùng còn valid / pixel
        self._pp_age = None        # số frame liên tiếp pixel bị mất depth
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Dừng loop depth + join trước khi close nguồn."""
        self._running = False
        self._thread.join(timeout=2.0)
        self._v4l2.stop()
        if _rs_hub is not None:
            _rs_hub.stop()

    def _read_rs_hub(self) -> Tuple[Optional[np.ndarray], Dict[str, Any]]:
        """Depth ĐÃ QUA filter Intel từ librealsense hub → colorize."""
        arr, ts = _get_rs_hub().read_depth_m()
        if arr is None or time.time() - ts > STALE_SEC:
            return None, {}
        return self._colorize_depth_m(arr)

    def _colorize_depth_m(self, depth_m: np.ndarray, valid=None) -> Tuple[np.ndarray, Dict[str, Any]]:
        """Z (m) → RGB Turbo + stats. Auto-range percentile 2–98% + EMA —
        dải màu trải đều cảnh thực, miễn nhiễm pixel nhiễu gần/xa.
        Gần = xanh, xa = đỏ, đen = no data.

        valid=None → lọc theo [MIN_DEPTH_M, MAX_DEPTH_M] (đường librealsense,
        đơn vị chắc chắn đúng). Đường V4L2 truyền valid=raw>0 vì đơn vị Z16
        tùy firmware (1mm hay 0.1mm) — percentile tự trải màu, không cần đơn vị."""
        if valid is None:
            valid = (depth_m > MIN_DEPTH_M) & (depth_m < MAX_DEPTH_M)
        # Cache mảng mét cho /depth/points (point cloud 3D) — colorize xong
        # không vứt nữa.
        self._latest_depth_m = depth_m
        self._latest_depth_valid = valid
        h, w = depth_m.shape
        stats = {
            "min_depth_m": float(np.min(depth_m[valid])) if valid.any() else 0.0,
            "max_depth_m": float(np.max(depth_m[valid])) if valid.any() else 0.0,
            "center_depth_m": float(depth_m[h // 2, w // 2]) if depth_m.size else 0.0,
        }
        stats["range_lo_m"] = DEPTH_RANGE_LO_M
        stats["range_hi_m"] = DEPTH_RANGE_HI_M
        stats["color_style"] = _DEPTH_STYLE
        # Map TUYẾN TÍNH trên DẢI CỐ ĐỊNH (D435I_DEPTH_RANGE) — như RealSense
        # Viewer: cùng khoảng cách luôn cùng màu, mặt phẳng ra màu đều, không
        # co giãn/nhấp nháy theo frame. Đen = không có dữ liệu.
        span = DEPTH_RANGE_HI_M - DEPTH_RANGE_LO_M
        idx = np.zeros(depth_m.shape, dtype=np.uint8)
        if valid.any():
            t01 = (depth_m[valid] - DEPTH_RANGE_LO_M) / span  # 0 = gần, 1 = xa
            if _DEPTH_STYLE in ("gray", "hot"):
                t01 = 1.0 - t01  # gray/hot: GẦN SÁNG, xa tối
            # turbo: GẦN XANH DƯƠNG (idx thấp) → lục/vàng → XA ĐỎ (idx cao)
            idx[valid] = np.clip(t01 * 254.0 + 1.0, 1, 255).astype(np.uint8)
        lut = (_GRAY_LUT if _DEPTH_STYLE == "gray"
               else _HOT_LUT if _DEPTH_STYLE == "hot"
               else _TURBO_LUT)
        return lut[idx], stats

    def _postprocess_depth(self, depth: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """Bản numpy của chuỗi filter Intel khuyến nghị cho D435i:

        1. Decimation 2× — giảm nhiễu stereo + CPU.
        2. Temporal persistency — pixel mất depth giữ giá trị cũ tối đa 4 frame
           (như Temporal Filter "valid in 2/last 4"); pixel ổn định được EMA.
        3. Spatial (normalized box 5×5) + Hole Filling — mặt phẳng (carton,
           bàn) láng lại, hết răng cưa/dải màu; lỗ nhỏ được vá từ láng giềng,
           vùng bóng lớn vẫn đen (không bịa dữ liệu).

        Trả (depth_sạch, valid) ở kích thước 1/2.
        """
        d = depth[::2, ::2]
        valid = d > 0
        if self._pp_last is None or self._pp_last.shape != d.shape:
            self._pp_last = np.zeros_like(d, dtype=np.float32)
            self._pp_age = np.full(d.shape, 255, dtype=np.uint8)

        # Temporal: pixel valid liên tục → EMA (mượt); pixel mới có lại → nhận thẳng.
        stable = valid & (self._pp_age == 0)
        self._pp_last[stable] = 0.5 * d[stable] + 0.5 * self._pp_last[stable]
        fresh = valid & (self._pp_age > 0)
        self._pp_last[fresh] = d[fresh]
        self._pp_age[valid] = 0
        inv = ~valid
        self._pp_age[inv] = np.minimum(
            self._pp_age[inv].astype(np.int16) + 1, 255
        ).astype(np.uint8)
        keep = self._pp_age <= 4
        d2 = np.where(keep, self._pp_last, 0.0).astype(np.float32)
        v2 = keep

        if cv2 is None:
            return d2, v2

        # Spatial + hole fill: normalized convolution 5×5 (bỏ qua pixel invalid).
        vf = v2.astype(np.float32)
        num = cv2.boxFilter(d2 * vf, -1, (5, 5), normalize=False)
        den = cv2.boxFilter(vf, -1, (5, 5), normalize=False)
        has_nb = den > 6.0  # cần ≥6/25 láng giềng valid mới tin
        sm = np.where(has_nb, num / np.maximum(den, 1e-6), 0.0)
        out = np.zeros_like(d2)
        out[v2] = 0.5 * d2[v2] + 0.5 * np.where(has_nb[v2], sm[v2], d2[v2])
        fill = (~v2) & has_nb
        out[fill] = sm[fill]  # vá lỗ nhỏ; vùng bóng lớn vẫn invalid
        return out, (v2 | fill)

    def _estimate_z16_unit(self, raw: np.ndarray) -> float:
        """Ước lượng đơn vị Z16 (m/đơn-vị) từ median cảnh — firmware D435i có
        thể xuất 1mm HOẶC 0.1mm (tùy depth-unit đã cấu hình). Chọn đơn vị đưa
        median cảnh vào khoảng trong phòng hợp lý; chốt 1 lần cho phiên."""
        if self._z16_unit is not None:
            return self._z16_unit
        nz = raw[raw > 0]
        if nz.size < 1000:
            return 0.001  # chưa đủ dữ liệu — tạm mm, thử lại frame sau
        med = float(np.median(nz))
        for unit in (0.001, 0.00025, 0.0001):
            if 0.25 <= med * unit <= 8.0:
                self._z16_unit = unit
                print(f"[depth] Z16 unit ≈ {unit * 1000:.2f} mm/đơn-vị (median raw={med:.0f})")
                return unit
        return 0.001

    def _read_v4l2(self) -> Tuple[Optional[np.ndarray], Dict[str, Any]]:
        """Frame Z16 raw mới nhất từ v4l2-ctl → colorize. None nếu stale/chết.

        Tô màu theo valid = raw > 0 (0 = no data trong Z16) — KHÔNG lọc theo
        mét, vì đơn vị Z16 tùy firmware; percentile auto-range lo phần còn lại
        (đây là cách ip-camera-viewer hiển thị đúng mọi camera)."""
        arr, ts = self._v4l2.read_latest()
        if arr is None or time.time() - ts > STALE_SEC:
            return None, {}
        unit = self._estimate_z16_unit(arr)
        depth, valid = self._postprocess_depth(arr.astype(np.float32) * unit)
        return self._colorize_depth_m(depth, valid=valid)

    def _read_simulated(self) -> Tuple[np.ndarray, Dict[str, Any]]:
        t = time.time()
        ys = np.linspace(-1.0, 1.0, DEPTH_HEIGHT, dtype=np.float32)
        xs = np.linspace(-1.0, 1.0, DEPTH_WIDTH, dtype=np.float32)
        xx, yy = np.meshgrid(xs, ys)
        dist = np.sqrt(xx * xx + yy * yy)
        wave = 0.12 * np.sin(4.0 * xx + t * 1.4) * np.cos(3.0 * yy - t * 0.9)
        depth_m = np.clip(1.2 + dist * 2.8 + wave, MIN_DEPTH_M, MAX_DEPTH_M)
        stats = {
            "min_depth_m": float(depth_m.min()),
            "max_depth_m": float(depth_m.max()),
            "center_depth_m": float(depth_m[DEPTH_HEIGHT // 2, DEPTH_WIDTH // 2]),
        }
        valid = np.ones_like(depth_m, dtype=bool)
        self._latest_depth_m = depth_m
        self._latest_depth_valid = valid
        return _turbo_colorize(depth_m, valid, float(depth_m.min()), float(depth_m.max())), stats

    def _loop(self) -> None:
        while self._running:
            # Probe ZMQ tối đa mỗi 2s — mỗi lần spawn 1 subprocess, đừng chạy 30x/giây.
            now_probe = time.time()
            if now_probe - self._last_probe_ts >= 2.0:
                self._last_probe_ts = now_probe
                self._teleimager_holds_camera = _probe_zmq_once(200)
            if self._teleimager_holds_camera:
                if _rs_hub is not None:
                    _rs_hub.stop()
                self._v4l2.stop()
                self._depth_mode = "simulated"
                self._depth_source = None
            elif self._depth_mode != "live" and now_probe - self._last_open_ts >= 2.0:
                # Thử mở lại mỗi 2s (không phải mỗi frame) — hot-plug D435i
                # tự lên depth live khi cắm vào.
                # Ưu tiên librealsense hub (1 pipeline depth+color, filter Intel
                # chính thức); V4L2 Z16 + filter numpy là fallback.
                self._last_open_ts = now_probe
                hub = _get_rs_hub()
                if hub.ensure_running():
                    self._depth_mode = "live"
                    self._depth_source = "realsense"
                    self._depth_error = None
                    self._device_name = hub._name
                    self._device_serial = hub._serial
                else:
                    depth_node = _find_depth_node()
                    if depth_node is not None and self._v4l2.start(depth_node):
                        self._depth_mode = "live"
                        self._depth_source = "v4l2"
                        self._depth_error = None
                        self._device_name = _read_video_sysfs_name(depth_node)
                        print(f"[depth] V4L2 Z16 live (fallback) — /dev/video{depth_node}")
                    else:
                        self._depth_error = hub.error or self._depth_error

            rgb, stats = (None, {})
            if self._depth_mode == "live":
                if self._depth_source == "realsense":
                    rgb, stats = self._read_rs_hub()
                    if rgb is None and not _get_rs_hub().depth_alive:
                        self._depth_mode = "simulated"
                        self._depth_source = None
                        self._depth_error = _get_rs_hub().error or "mất stream depth"
                else:
                    rgb, stats = self._read_v4l2()
                    if rgb is None and not self._v4l2.alive:
                        self._v4l2.stop()
                        self._depth_mode = "simulated"
                        self._depth_source = None
                        self._depth_error = "mất stream Z16 — thử mở lại"
            if rgb is None:
                rgb, stats = self._read_simulated()

            now = time.time()
            self._latest_rgb = rgb
            self._latest_stats = stats
            self._latest_ts = now
            self._frame_id += 1
            if self._last_fps_ts > 0:
                dt = now - self._last_fps_ts
                if dt > 0.01:
                    self._fps = round(1.0 / dt, 1)
            self._last_fps_ts = now
            time.sleep(1.0 / STREAM_FPS)

    def get_frame(self) -> Dict[str, Any]:
        rgb = self._latest_rgb
        stats = self._latest_stats
        if rgb is None:
            rgb, stats = self._read_simulated()

        payload: Dict[str, Any] = {
            "sensor": "Intel RealSense D435i",
            "stream": "depth",
            "mode": self._depth_mode,
            "connected": self._depth_mode == "live",
            "width": int(rgb.shape[1]),
            "height": int(rgb.shape[0]),
            "fps": self._fps or float(STREAM_FPS),
            "target_fps": STREAM_FPS,
            "horizontal_fov_deg": 87.0,
            "vertical_fov_deg": 58.0,
            "min_range_m": MIN_DEPTH_M,
            "max_range_m": MAX_DEPTH_M,
            "ts": self._latest_ts or time.time(),
            "frame_id": self._frame_id,
            **stats,
        }
        if self._depth_source:
            payload["source"] = self._depth_source
        if self._device_name:
            payload["device_name"] = self._device_name
        if self._device_serial:
            payload["device_serial"] = self._device_serial
        if self._depth_mode != "live":
            if self._teleimager_holds_camera:
                payload["note"] = (
                    "Depth mô phỏng — camera thật đang dùng bởi teleimager (RGB live)"
                )
            elif self._depth_error:
                payload["note"] = self._depth_error
        try:
            payload["image_jpeg_base64"] = _encode_jpeg_rgb(rgb)
        except Exception as exc:
            payload["image_error"] = str(exc)
        return payload

    def latest_jpeg(self) -> Optional[bytes]:
        """JPEG thô của depth frame mới nhất (cho MJPEG stream)."""
        rgb = self._latest_rgb
        if rgb is None:
            rgb, _ = self._read_simulated()
        try:
            return _encode_jpeg_rgb_bytes(rgb)
        except Exception:
            return None


# ── MJPEG (multipart/x-mixed-replace) — luồng JPEG thô, thấp trễ nhất ──────────
def _mjpeg_part(jpg: bytes) -> bytes:
    return (
        b"--frame\r\n"
        b"Content-Type: image/jpeg\r\n"
        b"Content-Length: " + str(len(jpg)).encode("ascii") + b"\r\n\r\n"
        + jpg + b"\r\n"
    )


def color_mjpeg_frames(camera_id: Optional[str] = None, max_fps: int = 25):
    hub = _get_color_hub()
    if camera_id:
        hub.set_active_camera(camera_id)
    interval = 1.0 / max(1, max_fps)
    last = None
    while True:
        jpg = hub.get_latest_jpeg()
        if jpg is not None and jpg is not last:  # dedupe theo identity: bỏ frame lặp
            last = jpg
            yield _mjpeg_part(jpg)
        time.sleep(interval)


def depth_mjpeg_frames(max_fps: int = 25):
    hub = _get_depth_hub()
    interval = 1.0 / max(1, max_fps)
    while True:
        jpg = hub.latest_jpeg()
        if jpg is not None:
            yield _mjpeg_part(jpg)
        time.sleep(interval)


def shutdown() -> None:
    """Dừng thread nền + giải phóng camera native TRƯỚC khi interpreter teardown.
    Không có bước này, C++ global dtor (OpenCV/librealsense) chạy khi daemon thread
    còn giữ VideoCapture/pipeline → 'terminate called without an active exception'."""
    global _color_hub, _depth_hub
    with _lock:
        color, depth = _color_hub, _depth_hub
        _color_hub = None
        _depth_hub = None
    if color is not None:
        color.shutdown()
    if depth is not None:
        depth.stop()


atexit.register(shutdown)


def _get_color_hub() -> RgbCameraHub:
    global _color_hub
    with _lock:
        if _color_hub is None:
            _color_hub = RgbCameraHub()
        return _color_hub


def _get_depth_hub() -> DepthStreamHub:
    global _depth_hub
    with _lock:
        if _depth_hub is None:
            _depth_hub = DepthStreamHub()
        return _depth_hub


def get_depth_frame() -> Dict[str, Any]:
    return _get_depth_hub().get_frame()


def get_depth_points(stride: int = 8) -> Dict[str, Any]:
    """Lưới depth thưa (mét) cho point cloud 3D trên trang Pose.

    stride ăn trên mảng đã decimate 2× — stride=8 ⇒ ~53×30 điểm (~1.6k),
    đủ mượt cho viz mà JSON vẫn nhẹ. 0 = không có dữ liệu.
    """
    hub = _get_depth_hub()
    arr = getattr(hub, "_latest_depth_m", None)
    valid = getattr(hub, "_latest_depth_valid", None)
    if arr is None:
        return {"ok": False, "message": "chưa có depth frame"}
    s = max(2, int(stride))
    d = arr[::s, ::s]
    v = valid[::s, ::s] if valid is not None else (d > 0)
    rows, cols = d.shape
    grid = np.where(v, d, 0.0)
    return {
        "ok": True,
        "mode": hub._depth_mode,
        "rows": int(rows),
        "cols": int(cols),
        "depth_m": [[round(float(x), 3) for x in row] for row in grid],
        "ts": hub._latest_ts,
    }


def set_camera_power(on: bool) -> bool:
    return _get_color_hub().set_power(bool(on))


def get_camera_power() -> bool:
    return _get_color_hub().powered


def list_cameras() -> Dict[str, Any]:
    hub = _get_color_hub()
    cameras = discover_cameras()
    return {
        "active_camera_id": hub.active_camera_id,
        "powered": hub.powered,
        "cameras": [
            {
                "id": cam["id"],
                "label": cam["label"],
                "video_id": cam["video_id"],
                "device_path": cam.get("device_path"),
                "sysfs_name": cam.get("sysfs_name", ""),
                "kind": cam.get("kind", "uvc"),
                "width": cam.get("width"),
                "height": cam.get("height"),
                "available": cam.get("available", True),
                "active": cam["id"] == hub.active_camera_id,
            }
            for cam in cameras
        ],
    }


def get_active_camera_id() -> str:
    return _get_color_hub().active_camera_id


def set_active_camera(camera_id: str) -> bool:
    return _get_color_hub().set_active_camera(camera_id)


def get_color_frame(camera_id: Optional[str] = None) -> Dict[str, Any]:
    hub = _get_color_hub()
    if camera_id and camera_id != hub.active_camera_id:
        hub.set_active_camera(camera_id)
    return hub.get_frame()