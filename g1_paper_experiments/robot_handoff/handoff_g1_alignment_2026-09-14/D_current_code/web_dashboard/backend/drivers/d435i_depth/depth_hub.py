"""Depth stream hub — librealsense or V4L2 fallback with post-processing."""

import threading
import time
from typing import Any, Dict, Optional, Tuple

import numpy as np

try:
    import cv2
except ImportError:
    cv2 = None

from .constants import (
    DEPTH_HEIGHT,
    DEPTH_WIDTH,
    MAX_DEPTH_M,
    MIN_DEPTH_M,
    STALE_SEC,
    STREAM_FPS,
)
from .colorize import TURBO_LUT, colorize_depth_m, turbo_colorize
from .discovery import get_rs_hub
from .jpeg import encode_jpeg_rgb, encode_jpeg_rgb_bytes
from .v4l2 import find_depth_node, read_video_sysfs_name, list_video_indices, is_capture_node, enum_pixel_formats


class V4l2DepthReader:
    """Đọc raw Z16 từ node depth qua v4l2-ctl."""

    def __init__(self, width, height, fps=STREAM_FPS):
        self._w, self._h, self._fps = width, height, fps
        self._frame_bytes = width * height * 2
        self._proc = None
        self._latest = None
        self._latest_ts = 0.0
        self._lock = threading.Lock()
        self._running = False

    @staticmethod
    def _reap_orphans(video_id):
        import os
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
                    # Kill if parent is init (1) OR parent is dead (no /proc/<ppid>)
                    parent_alive = os.path.isdir(f"/proc/{ppid}")
                    if ppid == 1 or not parent_alive:
                        print(f"[depth] dọn v4l2-ctl mồ côi pid={pid} ppid={ppid} (giữ /dev/video{video_id})")
                        os.kill(int(pid), 9)
                except (OSError, ValueError, IndexError):
                    continue
        except OSError:
            pass

    def start(self, video_id):
        import subprocess
        self.stop()
        self._reap_orphans(video_id)
        cmd = [
            "v4l2-ctl", "-d", f"/dev/video{video_id}",
            f"--set-fmt-video=width={self._w},height={self._h},pixelformat=Z16 ",
            f"--set-parm={self._fps}",
            "--stream-mmap=8",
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

    def _read_loop(self):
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

    def read_latest(self):
        with self._lock:
            return self._latest, self._latest_ts

    @property
    def alive(self):
        return self._running and (time.time() - self._latest_ts) < STALE_SEC

    def stop(self):
        import os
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
    """Depth cache — librealsense hub hoặc V4L2 Z16 fallback."""

    def __init__(self):
        self._depth_mode = "simulated"
        self._depth_error = None
        self._device_name = None
        self._device_serial = None
        self._latest_rgb = None
        self._latest_stats = {}
        self._latest_ts = 0.0
        self._frame_id = 0
        self._fps = 0.0
        self._last_fps_ts = 0.0
        self._teleimager_holds_camera = False
        self._last_probe_ts = 0.0
        self._last_open_ts = 0.0
        self._v4l2 = V4l2DepthReader(DEPTH_WIDTH, DEPTH_HEIGHT)
        self._depth_source = None
        self._z16_unit = None
        self._pp_last = None
        self._pp_age = None
        self._running = True
        self._powered = True
        self._latest_depth_m = None
        self._latest_depth_valid = None
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    @property
    def powered(self):
        return self._powered

    def set_power(self, on: bool) -> bool:
        """Bật/tắt depth — TRƯỚC ĐÂY không tồn tại: nút tắt camera ở UI chỉ
        tắt RgbCameraHub (RGB), _loop() ở đây vẫn tự ensure_running() lại
        RealSense pipeline mỗi 2s vô điều kiện, nên depth (và cả D435i vật
        lý — depth+color dùng CHUNG một pipeline librealsense, xem
        RealSenseD435iHub) không bao giờ thật sự nhả thiết bị. _loop() tự
        gọi stop() ngay vòng lặp kế tiếp khi thấy _powered=False (không đợi
        _last_open_ts, xem nhánh đầu _loop())."""
        self._powered = bool(on)
        return True

    def stop(self):
        self._running = False
        self._thread.join(timeout=2.0)
        self._v4l2.stop()
        from .discovery import get_rs_hub
        hub = get_rs_hub()
        if hub is not None:
            hub.stop()

    def _read_rs_hub(self):
        arr, ts = get_rs_hub().read_depth_m()
        if arr is None or time.time() - ts > STALE_SEC:
            return None, {}
        valid = arr > 0
        self._latest_depth_m = arr
        self._latest_depth_valid = valid
        return colorize_depth_m(arr, valid=valid)

    def _postprocess_depth(self, depth):
        d = depth[::2, ::2]
        valid = d > 0
        if self._pp_last is None or self._pp_last.shape != d.shape:
            self._pp_last = np.zeros_like(d, dtype=np.float32)
            self._pp_age = np.full(d.shape, 255, dtype=np.uint8)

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

        vf = v2.astype(np.float32)
        num = cv2.boxFilter(d2 * vf, -1, (5, 5), normalize=False)
        den = cv2.boxFilter(vf, -1, (5, 5), normalize=False)
        has_nb = den > 6.0
        sm = np.where(has_nb, num / np.maximum(den, 1e-6), 0.0)
        out = np.zeros_like(d2)
        out[v2] = 0.5 * d2[v2] + 0.5 * np.where(has_nb[v2], sm[v2], d2[v2])
        fill = (~v2) & has_nb
        out[fill] = sm[fill]
        return out, (v2 | fill)

    def _estimate_z16_unit(self, raw):
        if self._z16_unit is not None:
            return self._z16_unit
        nz = raw[raw > 0]
        if nz.size < 1000:
            return 0.001
        med = float(np.median(nz))
        for unit in (0.001, 0.00025, 0.0001):
            if 0.25 <= med * unit <= 8.0:
                self._z16_unit = unit
                print(f"[depth] Z16 unit ≈ {unit * 1000:.2f} mm/đơn-vị (median raw={med:.0f})")
                return unit
        return 0.001

    def _read_v4l2(self):
        arr, ts = self._v4l2.read_latest()
        if arr is None or time.time() - ts > STALE_SEC:
            return None, {}
        unit = self._estimate_z16_unit(arr)
        depth, valid = self._postprocess_depth(arr.astype(np.float32) * unit)
        self._latest_depth_m = depth
        self._latest_depth_valid = valid
        return colorize_depth_m(depth, valid=valid)

    def _read_simulated(self):
        from .constants import DEPTH_RANGE_HI_M, DEPTH_RANGE_LO_M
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
        return turbo_colorize(depth_m, valid, float(depth_m.min()), float(depth_m.max())), stats

    def _loop(self):
        from .teleimager import probe_zmq_once
        while self._running:
            now_probe = time.time()
            if not self._powered:
                # Nhả thiết bị NGAY (không đợi mốc 2s của _last_open_ts bên
                # dưới) — đây là nhánh duy nhất chạy khi tắt camera, xem
                # set_power(). hub.stop()/v4l2.stop() rẻ khi đã dừng sẵn
                # (tự kiểm tra bên trong), lặp lại mỗi tick không tốn gì.
                hub = get_rs_hub()
                if hub is not None:
                    hub.stop()
                self._v4l2.stop()
                self._depth_mode = "off"
                self._depth_source = None
                time.sleep(1.0 / STREAM_FPS)
                continue
            if now_probe - self._last_probe_ts >= 2.0:
                self._last_probe_ts = now_probe
                self._teleimager_holds_camera = probe_zmq_once(200)
            if self._teleimager_holds_camera:
                hub = get_rs_hub()
                if hub is not None:
                    hub.stop()
                self._v4l2.stop()
                self._depth_mode = "simulated"
                self._depth_source = None
            elif self._depth_mode != "live" and now_probe - self._last_open_ts >= 2.0:
                self._last_open_ts = now_probe
                # Kill stale v4l2-ctl BEFORE trying librealsense
                from .v4l2 import list_video_indices
                for _vid in list_video_indices():
                    self._v4l2._reap_orphans(_vid)
                hub = get_rs_hub()
                if hub.ensure_running():
                    # Clear stale depth data from simulated mode
                    self._latest_depth_m = None
                    self._latest_depth_valid = None
                    self._depth_mode = "live"
                    self._depth_source = "realsense"
                    self._depth_error = None
                    self._device_name = hub._name
                    self._device_serial = hub._serial
                else:
                    depth_node = find_depth_node()
                    if depth_node is not None and self._v4l2.start(depth_node):
                        # Clear stale depth data from simulated mode
                        self._latest_depth_m = None
                        self._latest_depth_valid = None
                        self._depth_mode = "live"
                        self._depth_source = "v4l2"
                        self._depth_error = None
                        self._device_name = read_video_sysfs_name(depth_node)
                        print(f"[depth] V4L2 Z16 live (fallback) — /dev/video{depth_node}")
                    else:
                        self._depth_error = hub.error or self._depth_error

            rgb, stats = (None, {})
            if self._depth_mode == "live":
                if self._depth_source == "realsense":
                    rgb, stats = self._read_rs_hub()
                    if rgb is None and not get_rs_hub().depth_alive:
                        self._depth_mode = "simulated"
                        self._depth_source = None
                        self._depth_error = get_rs_hub().error or "mất stream depth"
                else:
                    rgb, stats = self._read_v4l2()
                    if rgb is None and not self._v4l2.alive:
                        self._v4l2.stop()
                        self._depth_mode = "simulated"
                        self._depth_source = None
                        self._depth_error = "mất stream Z16 — thử mở lại"
            if rgb is None:
                rgb, stats = self._read_simulated()

            # (2026-08-13) ĐÃ BỎ bước cv2.resize phóng to ảnh depth ở đây —
            # người dùng không muốn ảnh hiển thị bị "scale giả" (phóng to
            # bằng INTER_NEAREST không thêm chi tiết thật). Ảnh depth THẬT
            # (RealSense) giờ hiện ĐÚNG kích thước sau decimation filter
            # (xem realsense_hub.py's magnitude, hiện=2) — nhỏ hơn
            # DEPTH_WIDTH×DEPTH_HEIGHT nhưng là pixel thật, không giả tạo.
            # get_frame()/status() đọc width/height từ rgb.shape (không phải
            # hằng số DEPTH_WIDTH/DEPTH_HEIGHT) nên tự báo đúng kích thước
            # thật này — point cloud (get_depth_points*, dùng _latest_depth_m
            # riêng, chưa từng qua resize) không bị ảnh hưởng gì bởi thay đổi
            # này.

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

    def _off_payload(self):
        return {
            "sensor": "Intel RealSense D435i",
            "stream": "depth",
            "mode": "off",
            "connected": False,
            "powered": False,
            "note": "Depth đang tắt — bật camera lại để xem",
        }

    def get_frame(self):
        if not self._powered:
            return self._off_payload()
        rgb = self._latest_rgb
        stats = self._latest_stats
        if rgb is None:
            rgb, stats = self._read_simulated()

        payload = {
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
        payload["powered"] = True
        try:
            payload["image_jpeg_base64"] = encode_jpeg_rgb(rgb)
        except Exception as exc:
            payload["image_error"] = str(exc)
        return payload

    def latest_jpeg(self):
        if not self._powered:
            return None
        rgb = self._latest_rgb
        if rgb is None:
            rgb, _ = self._read_simulated()
        try:
            return encode_jpeg_rgb_bytes(rgb)
        except Exception:
            return None
