"""
aligned_rgbd_subscriber.py — DDS subscriber cho aligned RGB-D publish bởi
realsense_rgbd_service (ROS 2 C++ node, repo unitreeg1_ws) — xem
docs/REALSENSE_RGBD_SERVICE_AND_DASHBOARD.md (unitreeg1_ws) cho toàn bộ kiến
trúc. Service đó là chủ sở hữu D435i DUY NHẤT (nhận diện qua serial
242322075905, không qua /dev/videoN dễ đổi) — dashboard ở đây CHỈ subscribe
qua DDS, KHÔNG được mở cv2.VideoCapture/OpenCvColorCapture/
D435iHeadColorSource/RealSenseD435iHub hay publish lại rt/dashboard/camera_rgb
(xem __init__.py — các đường cũ đó đã bỏ hẳn).

Type definitions + logic decode JPEG/depth COPY NGUYÊN VĂN từ
unitreeg1_ws/scripts/foundationpose_dds.py's DdsRgbdSource (đã kiểm chứng
sống thật trên robot 2026-08-14, xem "Live validation" trong docs trên) —
không tự đoán lại IDL. Khác file gốc: dùng drivers.dds.ensure_factory()/
entity_lock có sẵn của backend (đã xử lý B1 - sys.path unitree_sdk2py source
- và khoá tạo entity DDS đa luồng) thay vì tự ChannelFactoryInitialize() +
tự vá SharedMemory XML (bản unitree_sdk2py backend dùng không cần vá đó).

Ảnh màu (CompressedImage.data) đã LÀ JPEG sẵn — KHÔNG decode/encode lại để
serve HTTP/MJPEG (giữ nguyên bytes, chỉ base64 cho JSON) — xem
get_color_payload()/color_mjpeg_frames(). Ảnh sâu (Image, encoding 16UC1) mới
cần decode ra mét thật (xem _on_depth()); muốn XEM depth (JPEG tô màu) thì tự
colorize on-the-fly từ mảng mét đó (xem get_depth_payload()), KHÔNG có sẵn
JPEG depth từ service (service không publish depth đã tô màu).
"""

import base64
import threading
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

import numpy as np

from .. import dds
from .colorize import colorize_depth_m
from .constants import ALIGNED_HEIGHT, ALIGNED_WIDTH, STALE_SEC
from .jpeg import encode_jpeg_rgb_bytes
from .mjpeg import _mjpeg_part

TOPIC_COLOR = "rt/camera/aligned/color/compressed"
TOPIC_DEPTH = "rt/camera/aligned/depth/image_raw"
TOPIC_INFO = "rt/camera/aligned/camera_info"

CAMERA_ID = "d435i_head"
CAMERA_LABEL = "D435i Head (realsense_rgbd_service)"


def _build_idl_types():
    """Định nghĩa các dataclass IDL ROS 2 chuẩn — tách hàm riêng (không phải
    module-level trực tiếp) vì cyclonedds/unitree_sdk2py chỉ import được lúc
    dds.ensure_sdk_path() đã chạy (xem start()).

    QUAN TRỌNG: file này KHÔNG được có `from __future__ import annotations`
    — PEP 563 biến annotation kiểu `stamp: RosTime` thành CHUỖI "RosTime",
    và cyclonedds resolve chuỗi đó qua globals() của MODULE, không thấy được
    biến cục bộ trong hàm này → lỗi "Type X ... cannot be resolved" (đã gặp
    thật lúc test — xem git blame/lịch sử nếu cần đối chiếu)."""
    from cyclonedds.idl import IdlStruct
    import cyclonedds.idl.types as types

    @dataclass
    class RosTime(IdlStruct, typename="builtin_interfaces::msg::dds_::Time_"):
        sec: types.int32
        nanosec: types.uint32

    @dataclass
    class Header(IdlStruct, typename="std_msgs::msg::dds_::Header_"):
        stamp: RosTime
        frame_id: str

    @dataclass
    class CompressedImage(IdlStruct, typename="sensor_msgs::msg::dds_::CompressedImage_"):
        header: Header
        format: str
        data: types.sequence[types.uint8]

    @dataclass
    class Image(IdlStruct, typename="sensor_msgs::msg::dds_::Image_"):
        header: Header
        height: types.uint32
        width: types.uint32
        encoding: str
        is_bigendian: types.uint8
        step: types.uint32
        data: types.sequence[types.uint8]

    @dataclass
    class RegionOfInterest(IdlStruct, typename="sensor_msgs::msg::dds_::RegionOfInterest_"):
        x_offset: types.uint32
        y_offset: types.uint32
        height: types.uint32
        width: types.uint32
        do_rectify: bool

    @dataclass
    class CameraInfo(IdlStruct, typename="sensor_msgs::msg::dds_::CameraInfo_"):
        header: Header
        height: types.uint32
        width: types.uint32
        distortion_model: str
        d: types.sequence[types.float64]
        k: types.array[types.float64, 9]
        r: types.array[types.float64, 9]
        p: types.array[types.float64, 12]
        binning_x: types.uint32
        binning_y: types.uint32
        roi: RegionOfInterest

    return CompressedImage, Image, CameraInfo


class AlignedRgbdSubscriber:
    """Singleton (giữ ở __init__.py) — cache JPEG màu mới nhất + mảng độ sâu
    (mét) mới nhất + CameraInfo, tất cả bảo vệ bằng lock. KHÔNG mở thiết bị
    nào — chỉ ChannelSubscriber trên 3 topic aligned đã publish sẵn."""

    def __init__(self):
        self._lock = threading.Lock()
        self._rgb_jpeg: Optional[bytes] = None
        self._rgb_ts = 0.0
        self._rgb_frame_id = 0
        self._rgb_fps = 0.0
        self._last_rgb_ts_wall = 0.0

        self._depth_m: Optional[np.ndarray] = None
        self._depth_valid: Optional[np.ndarray] = None
        self._depth_ts = 0.0
        self._depth_frame_id = 0
        self._depth_shape = None
        self._depth_fps = 0.0
        self._last_depth_ts_wall = 0.0
        # JPEG depth tô màu được dùng bởi endpoint latest-frame. Cache theo
        # frame_id để nhiều viewer không encode lại cùng một mảng depth.
        self._depth_jpeg: Optional[bytes] = None
        self._depth_jpeg_frame_id = 0
        self._depth_encode_lock = threading.Lock()

        # set() ở _on_color()/_on_depth() — color_mjpeg_frames()/
        # depth_mjpeg_frames() chờ theo sự kiện thay vì time.sleep(interval)
        # mù, khung mới tới được đẩy ra gần như ngay lập tức thay vì đợi thêm
        # tới interval kế tiếp.
        self._rgb_event = threading.Event()
        self._depth_event = threading.Event()

        self._camera_info: Optional[Dict[str, Any]] = None
        self._error: Optional[str] = None

        self._rgb_sub = None
        self._depth_sub = None
        self._info_sub = None
        self._started = False

    # --------------------------------------------------------------- DDS

    def start(self, iface: Optional[str] = None) -> bool:
        with self._lock:
            if self._started:
                return True
            ok, err = dds.ensure_factory(iface)
            if not ok:
                self._error = err
                print(f"[aligned-rgbd] DDS chưa sẵn sàng: {err}")
                return False
            try:
                CompressedImage, Image, CameraInfo = _build_idl_types()
                from unitree_sdk2py.core.channel import ChannelSubscriber

                with dds.entity_lock:
                    self._rgb_sub = ChannelSubscriber(TOPIC_COLOR, CompressedImage)
                    self._rgb_sub.Init(self._on_color, 1)
                    self._depth_sub = ChannelSubscriber(TOPIC_DEPTH, Image)
                    self._depth_sub.Init(self._on_depth, 1)
                    self._info_sub = ChannelSubscriber(TOPIC_INFO, CameraInfo)
                    self._info_sub.Init(self._on_camera_info, 1)
                self._started = True
                self._error = None
                print(f"[aligned-rgbd] subscribed {TOPIC_COLOR} + {TOPIC_DEPTH} + {TOPIC_INFO}")
                return True
            except Exception as e:
                self._error = f"{type(e).__name__}: {e}"
                print(f"[aligned-rgbd] lỗi subscribe: {self._error}")
                return False

    def stop(self) -> None:
        with self._lock:
            for sub in (self._rgb_sub, self._depth_sub, self._info_sub):
                if sub is None:
                    continue
                try:
                    sub.Close()
                except Exception as e:
                    print(f"[aligned-rgbd] lỗi đóng subscriber: {e}")
            self._rgb_sub = None
            self._depth_sub = None
            self._info_sub = None
            self._started = False

    # ------------------------------------------------------------ callbacks

    def _on_color(self, message) -> None:
        try:
            fmt = (message.format or "").lower()
            if "jpeg" not in fmt and "jpg" not in fmt:
                raise ValueError(f"định dạng nén lạ: {message.format!r}")
            jpg = bytes(message.data)
            stamp = message.header.stamp
            ts = float(stamp.sec) + float(stamp.nanosec) * 1e-9
            frame_id = int(stamp.sec) * 1_000_000_000 + int(stamp.nanosec)
            now = time.time()
            with self._lock:
                if self._last_rgb_ts_wall > 0:
                    dt = now - self._last_rgb_ts_wall
                    if dt > 0.01:
                        self._rgb_fps = round(1.0 / dt, 1)
                self._last_rgb_ts_wall = now
                self._rgb_jpeg = jpg
                self._rgb_ts = ts
                self._rgb_frame_id = frame_id
                self._error = None
            self._rgb_event.set()
        except Exception as e:
            with self._lock:
                self._error = f"color: {type(e).__name__}: {e}"

    def _on_depth(self, message) -> None:
        try:
            if message.encoding.lower() not in ("16uc1", "mono16"):
                raise ValueError(f"encoding depth lạ: {message.encoding!r}")
            rows, cols, step = int(message.height), int(message.width), int(message.step)
            raw = bytes(message.data)
            if rows <= 0 or cols <= 0 or step < cols * 2 or len(raw) < rows * step:
                raise ValueError(f"payload {len(raw)} bytes không khớp {cols}x{rows} step {step}")
            dtype = ">u2" if message.is_bigendian else "<u2"
            depth_mm = np.ndarray((rows, cols), dtype=dtype, buffer=raw, strides=(step, 2))
            depth_m = depth_mm.astype(np.float32) * 0.001  # mm -> m, xem docstring module
            valid = depth_mm > 0  # 0 = không hợp lệ, xem bảng topic trong docs
            stamp = message.header.stamp
            ts = float(stamp.sec) + float(stamp.nanosec) * 1e-9
            frame_id = int(stamp.sec) * 1_000_000_000 + int(stamp.nanosec)
            now = time.time()
            with self._lock:
                if self._last_depth_ts_wall > 0:
                    dt = now - self._last_depth_ts_wall
                    if dt > 0.01:
                        self._depth_fps = round(1.0 / dt, 1)
                self._last_depth_ts_wall = now
                self._depth_m = depth_m
                self._depth_valid = valid
                self._depth_ts = ts
                self._depth_frame_id = frame_id
                self._depth_shape = (rows, cols)
                self._depth_jpeg = None
                self._depth_jpeg_frame_id = 0
                self._error = None
            self._depth_event.set()
        except Exception as e:
            with self._lock:
                self._error = f"depth: {type(e).__name__}: {e}"

    def _on_camera_info(self, message) -> None:
        try:
            k = [float(x) for x in message.k]
            with self._lock:
                self._camera_info = {
                    "width": int(message.width),
                    "height": int(message.height),
                    "k": k,
                    "fx": k[0] if len(k) >= 1 else None,
                    "fy": k[4] if len(k) >= 5 else None,
                    "cx": k[2] if len(k) >= 3 else None,
                    "cy": k[5] if len(k) >= 6 else None,
                }
        except Exception as e:
            with self._lock:
                self._error = f"camera_info: {type(e).__name__}: {e}"

    # -------------------------------------------------------------- readers

    def get_latest_jpeg(self) -> Optional[bytes]:
        with self._lock:
            if self._rgb_jpeg is None or (time.time() - self._last_rgb_ts_wall) > STALE_SEC:
                return None
            return self._rgb_jpeg

    def get_latest_color_jpeg(self) -> Optional[Tuple[bytes, float, int]]:
        """JPEG RGB mới nhất + timestamp/frame_id, không tạo hàng đợi."""
        with self._lock:
            stale = self._last_rgb_ts_wall == 0 or (time.time() - self._last_rgb_ts_wall) > STALE_SEC
            if self._rgb_jpeg is None or stale:
                return None
            return self._rgb_jpeg, self._rgb_ts, self._rgb_frame_id

    def get_latest_depth_jpeg(self) -> Optional[Tuple[bytes, float, int]]:
        """JPEG depth tô màu mới nhất, encode tối đa một lần cho mỗi frame."""
        with self._depth_encode_lock:
            with self._lock:
                stale = (
                    self._last_depth_ts_wall == 0
                    or (time.time() - self._last_depth_ts_wall) > STALE_SEC
                )
                if self._depth_m is None or stale:
                    return None
                if self._depth_jpeg is not None and self._depth_jpeg_frame_id == self._depth_frame_id:
                    return self._depth_jpeg, self._depth_ts, self._depth_frame_id
                depth_m = self._depth_m
                valid = self._depth_valid
                ts = self._depth_ts
                frame_id = self._depth_frame_id

            rgb, _stats = colorize_depth_m(depth_m, valid=valid)
            jpg = encode_jpeg_rgb_bytes(rgb)

            # Chỉ cache nếu trong lúc encode chưa có frame mới hơn tới. Dù có
            # frame mới, vẫn trả snapshot vừa encode; request kế tiếp sẽ lấy
            # frame mới và không bao giờ phải phát lại một chuỗi frame cũ.
            with self._lock:
                if self._depth_frame_id == frame_id:
                    self._depth_jpeg = jpg
                    self._depth_jpeg_frame_id = frame_id
            return jpg, ts, frame_id

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            now = time.time()
            rgb_age = (now - self._last_rgb_ts_wall) if self._last_rgb_ts_wall else None
            depth_age = (now - self._last_depth_ts_wall) if self._last_depth_ts_wall else None
            return {
                "started": self._started,
                "error": self._error,
                "rgb_connected": rgb_age is not None and rgb_age < STALE_SEC,
                "depth_connected": depth_age is not None and depth_age < STALE_SEC,
                "rgb_age_s": rgb_age,
                "depth_age_s": depth_age,
                "depth_shape": self._depth_shape,
                "camera_info": self._camera_info,
            }

    def get_color_payload(self, meta: bool = False) -> Dict[str, Any]:
        with self._lock:
            jpg, ts, frame_id, fps = self._rgb_jpeg, self._rgb_ts, self._rgb_frame_id, self._rgb_fps
            stale = self._last_rgb_ts_wall == 0 or (time.time() - self._last_rgb_ts_wall) > STALE_SEC
            info = dict(self._camera_info) if self._camera_info else None
        if jpg is None or stale:
            return {
                "sensor": CAMERA_LABEL, "stream": "color", "mode": "disconnected",
                "connected": False, "camera_id": CAMERA_ID, "camera_label": CAMERA_LABEL,
                "note": "Chưa nhận ảnh từ realsense_rgbd_service — kiểm tra "
                        "'systemctl status realsense-rgbd.service'",
            }
        width = info["width"] if info else ALIGNED_WIDTH
        height = info["height"] if info else ALIGNED_HEIGHT
        payload = {
            "sensor": CAMERA_LABEL, "stream": "color", "mode": "live", "connected": True,
            "source": "realsense_rgbd_service", "camera_id": CAMERA_ID, "camera_label": CAMERA_LABEL,
            "width": width, "height": height, "fps": fps, "target_fps": 15,
            "ts": ts, "frame_id": frame_id,
            "note": "RGB-D thật từ realsense_rgbd_service qua DDS — dashboard không mở /dev/video*",
        }
        # fx/fy/cx/cy — frontend (CameraPanel.jsx) dùng để CHIẾU thẳng pose
        # FoundationPose (camera_T_object, hệ optical) lên ảnh RGB/Depth bằng
        # canvas, thay cho stream overlay riêng từ service (đã bỏ khỏi trang
        # Camera, xem docstring CameraPanel.jsx). None nếu camera_info topic
        # chưa nhận được — frontend tự bỏ qua vẽ trục khi thiếu.
        if info:
            payload["fx"] = info.get("fx")
            payload["fy"] = info.get("fy")
            payload["cx"] = info.get("cx")
            payload["cy"] = info.get("cy")
        if not meta:
            payload["image_jpeg_base64"] = base64.b64encode(jpg).decode("ascii")
        return payload

    def get_depth_payload(self, meta: bool = False) -> Dict[str, Any]:
        """Ảnh depth TÔ MÀU (JSON base64) — xem docstring module: service
        không publish sẵn JPEG depth, tự colorize từ mảng mét ở đây."""
        with self._lock:
            depth_m, valid, ts, frame_id, shape = (
                self._depth_m,
                self._depth_valid,
                self._depth_ts,
                self._depth_frame_id,
                self._depth_shape,
            )
            stale = self._last_depth_ts_wall == 0 or (time.time() - self._last_depth_ts_wall) > STALE_SEC
            fps = self._depth_fps
            info = dict(self._camera_info) if self._camera_info else None
        if depth_m is None or stale:
            return {
                "sensor": CAMERA_LABEL, "stream": "depth", "mode": "disconnected",
                "connected": False,
                "note": "Chưa nhận depth từ realsense_rgbd_service — kiểm tra "
                        "'systemctl status realsense-rgbd.service'",
            }
        rgb, stats = colorize_depth_m(depth_m, valid=valid)
        payload = {
            "sensor": CAMERA_LABEL, "stream": "depth", "mode": "live", "connected": True,
            "source": "realsense_rgbd_service",
            "width": shape[1], "height": shape[0], "fps": fps, "target_fps": 15,
            "ts": ts, "frame_id": frame_id, "min_range_m": 0.2, "max_range_m": 10.0,
            **stats,
        }
        # fx/fy/cx/cy — xem comment ở get_color_payload(). Depth đã ALIGN vào
        # hệ color (cùng service publish), nên dùng CHUNG intrinsics color để
        # chiếu pose lên ảnh depth tô màu, không cần bộ fx/fy riêng cho depth.
        if info:
            payload["fx"] = info.get("fx")
            payload["fy"] = info.get("fy")
            payload["cx"] = info.get("cx")
            payload["cy"] = info.get("cy")
        if not meta:
            payload["image_jpeg_base64"] = base64.b64encode(encode_jpeg_rgb_bytes(rgb)).decode("ascii")
        return payload

    def get_depth_points(self, stride: int = 8) -> Dict[str, Any]:
        with self._lock:
            depth_m, valid, ts = self._depth_m, self._depth_valid, self._depth_ts
            stale = self._last_depth_ts_wall == 0 or (time.time() - self._last_depth_ts_wall) > STALE_SEC
        if depth_m is None or stale:
            return {"ok": False, "message": "camera disconnected", "connected": False}
        s = max(1, int(stride))
        d = depth_m[::s, ::s]
        v = valid[::s, ::s] if valid is not None else (d > 0)
        rows, cols = d.shape
        grid = np.where(v, d, 0.0)
        return {
            "ok": True, "mode": "live", "rows": int(rows), "cols": int(cols),
            "depth_m": [[round(float(x), 3) for x in row] for row in grid], "ts": ts,
        }

    def get_depth_points_binary(self, stride: int = 8) -> Optional[bytes]:
        with self._lock:
            depth_m, valid = self._depth_m, self._depth_valid
            stale = self._last_depth_ts_wall == 0 or (time.time() - self._last_depth_ts_wall) > STALE_SEC
        if depth_m is None or stale:
            return None
        s = max(1, int(stride))
        d = depth_m[::s, ::s]
        v = valid[::s, ::s] if valid is not None else (d > 0)
        rows, cols = d.shape
        grid = np.where(v, d, 0.0).astype(np.float32)
        header = np.array([rows, cols], dtype=np.uint16).tobytes()
        return header + grid.tobytes()

    def color_mjpeg_frames(self, max_fps: int = 25):
        """Chờ theo self._rgb_event thay vì time.sleep(interval) mù — khung
        mới (service publish ~15Hz, xem constants.py) được đẩy ra ngay khi
        _on_color() nhận được, không cộng thêm tới interval kế tiếp.
        timeout=interval giữ nguyên vai trò trần chờ cũ khi mất kết nối
        service (event không bao giờ set)."""
        interval = 1.0 / max(1, max_fps)
        last = None
        while True:
            self._rgb_event.wait(timeout=interval)
            self._rgb_event.clear()
            jpg = self.get_latest_jpeg()
            if jpg is not None and jpg is not last:
                last = jpg
                yield _mjpeg_part(jpg)

    def depth_mjpeg_frames(self, max_fps: int = 15):
        """Xem docstring color_mjpeg_frames() — cùng cơ chế chờ sự kiện."""
        interval = 1.0 / max(1, max_fps)
        last_frame_id = None
        while True:
            self._depth_event.wait(timeout=interval)
            self._depth_event.clear()
            snapshot = self.get_latest_depth_jpeg()
            if snapshot is not None:
                jpg, _ts, frame_id = snapshot
                if frame_id != last_frame_id:
                    last_frame_id = frame_id
                    yield _mjpeg_part(jpg)
