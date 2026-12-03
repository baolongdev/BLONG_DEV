"""
map3d.py — Bản đồ điểm 3D CỐ ĐỊNH trong world frame (odom).

VẤN ĐỀ ĐANG SỬA
---------------
`livox_ros2._frames` là ring buffer 5 frame **toạ độ cảm biến thô**, và
`LivoxPointCloud3D` nhân cả buffer đó với pose HIỆN TẠI của mid360_link. Nghĩa là
toàn bộ cloud luôn được vẽ tương đối so với thân robot: robot quay 90° thì cả bản
đồ quay theo 90°, tường vừa quét xong trượt đi mất. Không có bất kỳ chỗ nào neo
điểm cũ vào world — đúng như mô tả "quay thì map vẫn di chuyển theo".

CÁCH LÀM
--------
Mỗi frame LiDAR được đưa qua `robot_frame.to_world()` NGAY LÚC NHẬN, rồi mới gộp
vào bản đồ. Sau khi đã ở world frame thì điểm không còn phụ thuộc hướng thân
robot nữa:

  * robot quay tại chỗ  → điểm cũ ĐỨNG YÊN, vùng mới quét được BỔ SUNG thêm
  * robot đi tới        → điểm cũ ĐỨNG YÊN, bản đồ nở ra theo đường đi

Lưu theo lưới voxel (mặc định 5 cm) nên quét lại cùng bức tường 100 lần vẫn chỉ
tốn đúng một điểm — đây là thứ giữ cho bộ nhớ hữu hạn khi chạy hàng giờ.

Vị trí điểm là TÂM Ô VOXEL, không phải toạ độ điểm đo đầu tiên. Nhờ vậy bản đồ
tất định (cùng ô luôn ra cùng chỗ) và không bị rung khi cùng bề mặt được đo lại
với nhiễu khác nhau.

CHỈ SỐ Ô → KHOÁ int64
---------------------
Ép (ix, iy, iz) về một int64 duy nhất để dùng được np.unique/np.searchsorted —
nhanh hơn np.unique(axis=0) cả bậc độ lớn. 21 bit mỗi trục = 63 bit, tầm
±1.048.576 ô ≈ ±52 km ở ô 5 cm, thừa sức cho mọi phiên chạy.

CẤU TRÚC TRA CỨU (vì sao không dùng set/dict)
---------------------------------------------
Mỗi frame có ~20-40k điểm cần hỏi "ô này có chưa?". Vòng lặp Python trên set là
~400k phép/giây ở 10 Hz — quá chậm trên Jetson. Thay vào đó dùng mảng khoá đã
sắp xếp + np.searchsorted (vector hoá hoàn toàn).

Nhưng chèn vào mảng đã sắp xếp thì phải sort lại: np.sort 500k int64 mất ~30-40 ms,
chạy 10 Hz là ăn đứt 1/3 lõi CPU. Nên tách hai tầng:

    _keys_sorted   — mảng lớn, đã sắp xếp, tra bằng searchsorted (O(log n))
    _keys_pending  — mảng nhỏ mới thêm, tra bằng np.isin (nhỏ nên rẻ)

Chỉ khi pending vượt PENDING_MAX mới sort gộp một lần. Chi phí sort được khấu hao
trên hàng nghìn điểm thay vì trả mỗi frame.

VERSION CHỈ TĂNG KHI THỰC SỰ CÓ Ô MỚI
-------------------------------------
Không tăng theo mỗi lần integrate. Frontend poll `?since=<version>` và nhận 204
khi version không đổi, nên robot đứng yên trong vùng đã quét xong = 0 byte truyền
đi. Nếu tăng mỗi frame thì client tải lại toàn bộ bản đồ (150k điểm ≈ 4 MB) mỗi
700 ms — 6 MB/s cho dữ liệu y hệt lần trước.
"""

import os
import struct
import threading
import time
from typing import Optional, Tuple

import numpy as np

from drivers import livox_ros2, robot_frame

# --- Cấu hình -----------------------------------------------------------------
VOXEL_M: float = max(0.01, float(os.environ.get("MAP3D_VOXEL_M", "0.05")))

# Lọc theo CHIỀU CAO SO VỚI SÀN (world z), không phải so với cảm biến.
Z_MIN: float = float(os.environ.get("MAP3D_Z_MIN", "-0.30"))
Z_MAX: float = float(os.environ.get("MAP3D_Z_MAX", "3.00"))

# Cự ly ngang tối đa tính từ cảm biến. Điểm xa hơn thì sai số góc đã đủ lớn để
# bôi tường thành vệt dày, gộp vào chỉ làm bản đồ nhoè.
MAX_RANGE: float = float(os.environ.get("MAP3D_MAX_RANGE", "20.0"))

# Điểm dưới ngưỡng này = sàn (label 0, tô xanh lá). Trên = vật cản (label 1).
GROUND_Z: float = float(os.environ.get("MAP3D_GROUND_Z", "0.12"))

# Trần số ô. 1.2M ô ≈ 30 MB (vox 12B + rgb 12B + label 1B + ver 4B + key 8B).
MAX_VOXELS: int = int(os.environ.get("MAP3D_MAX_VOXELS", "1200000"))

# Ngưỡng gộp pending vào mảng đã sắp xếp.
PENDING_MAX: int = int(os.environ.get("MAP3D_PENDING_MAX", "40000"))

# Tần số của thread gộp nền. MID360 ~10 Hz; gộp nhanh hơn thì chỉ tốn CPU vô ích
# vì _frame_seq chưa đổi.
INTEGRATE_HZ: float = max(1.0, float(os.environ.get("MAP3D_INTEGRATE_HZ", "10")))

# Khoá voxel gói 3 trục vào một int64, lệch tâm để chỉ số âm vẫn dương sau dịch.
#
# 20 bit (KHÔNG phải 21): 3 × 21 = 63 bit, cộng thêm bit dấu là tràn đúng vào
# bit 63 của int64 — đo được khoá chạm 9223372036854775807. 20 bit cho 60 bit
# tổng, còn thừa 3 bit an toàn, và vẫn phủ ±(2^19) ô = ±524288 ô; ở voxel 5 cm
# là ±26 km mỗi trục, thừa sức cho mọi bản đồ trong nhà.
_KEY_BITS = 20
_KEY_OFF = 1 << (_KEY_BITS - 1)
_KEY_MASK = (1 << _KEY_BITS) - 1

_lock = threading.Lock()

# Lưu theo THỨ TỰ CHÈN (không sắp xếp) — đây là mảng phát ra cho client.
_vox: Optional[np.ndarray] = None      # (cap, 3) int32 — chỉ số ô
_rgb: Optional[np.ndarray] = None      # (cap, 3) float32 — màu 0..1
_label: Optional[np.ndarray] = None    # (cap,) uint8 — 0 sàn, 1 vật cản
_added_ver: Optional[np.ndarray] = None  # (cap,) int32 — version lúc thêm ô
_count: int = 0

# Cấu trúc tra cứu thành viên (xem docstring).
_keys_sorted: np.ndarray = np.empty(0, dtype=np.int64)
_keys_pending: np.ndarray = np.empty(0, dtype=np.int64)

_map_version: int = 0
_last_seq: int = -1
_update_count: int = 0
_integrate_ms: float = 0.0
_last_pose: dict = {}
_dropped_full: int = 0

_thread: Optional[threading.Thread] = None
_stop_event = threading.Event()


def _encode_keys(vox: np.ndarray) -> np.ndarray:
    """(N, 3) chỉ số ô → (N,) khoá int64."""
    k = vox.astype(np.int64) + _KEY_OFF
    return (k[:, 0] << (2 * _KEY_BITS)) | (k[:, 1] << _KEY_BITS) | k[:, 2]


def _decode_keys(keys: np.ndarray) -> np.ndarray:
    """(N,) khoá int64 → (N, 3) chỉ số ô."""
    out = np.empty((len(keys), 3), dtype=np.int32)
    out[:, 0] = ((keys >> (2 * _KEY_BITS)) & _KEY_MASK) - _KEY_OFF
    out[:, 1] = ((keys >> _KEY_BITS) & _KEY_MASK) - _KEY_OFF
    out[:, 2] = (keys & _KEY_MASK) - _KEY_OFF
    return out


def _hue2rgb(p: np.ndarray, q: np.ndarray, t: np.ndarray) -> np.ndarray:
    """Một kênh của HSL→RGB, vector hoá — đúng như THREE.Color.setHSL."""
    t = np.mod(t, 1.0)
    return np.where(
        t < 1.0 / 6.0, p + (q - p) * 6.0 * t,
        np.where(
            t < 0.5, q,
            np.where(t < 2.0 / 3.0, p + (q - p) * 6.0 * (2.0 / 3.0 - t), p),
        ),
    )


def _intensity_to_rgb(intens: np.ndarray) -> np.ndarray:
    """Cường độ phản xạ → RGB, khớp thang màu của LivoxPointCloud3D.

    JS dùng `setHSL(0.33 + 0.33 * (1 - t), 1.0, 0.4 + 0.3 * t)`.

    Dùng HSL→RGB tổng quát, KHÔNG rút gọn theo sector. Bản rút gọn trước đó giả
    định h*6 chỉ rơi vào sector 2–3, nhưng 0.33 nhỏ hơn 1/3 nên t=1 cho
    h6 = 1.98 — tức sector 1 — và màu lệch hẳn (đo được sai 0.012, hai kênh
    lục/lam đảo nhau ở đầu thang).
    """
    t = np.clip(np.asarray(intens, dtype=np.float32) / 255.0, 0.0, 1.0)
    h = 0.33 + 0.33 * (1.0 - t)
    lum = 0.4 + 0.3 * t
    # s = 1 ⇒ q = lum + c/2 với c = 1 - |2·lum - 1|
    q = np.where(lum < 0.5, lum * 2.0, 1.0)
    p = 2.0 * lum - q

    rgb = np.empty((len(t), 3), dtype=np.float32)
    rgb[:, 0] = _hue2rgb(p, q, h + 1.0 / 3.0)
    rgb[:, 1] = _hue2rgb(p, q, h)
    rgb[:, 2] = _hue2rgb(p, q, h - 1.0 / 3.0)
    return np.clip(rgb, 0.0, 1.0)


def _ensure_capacity(extra: int) -> int:
    """Nới mảng lưu trữ cho `extra` ô mới. Trả số ô thực sự nhận được.

    Gọi trong _lock. Nhân đôi capacity thay vì nới sát để tổng chi phí copy là
    O(n) khấu hao chứ không phải O(n²) khi bản đồ lớn dần từng frame.
    """
    global _vox, _rgb, _label, _added_ver, _dropped_full

    room = MAX_VOXELS - _count
    if room <= 0:
        _dropped_full += extra
        return 0
    if extra > room:
        _dropped_full += extra - room
        extra = room

    cap = 0 if _vox is None else len(_vox)
    need = _count + extra
    if need <= cap:
        return extra

    new_cap = max(need, 65536, cap * 2)
    new_cap = min(new_cap, MAX_VOXELS)

    def grow(old, shape, dtype):
        arr = np.empty(shape, dtype=dtype)
        if old is not None and _count:
            arr[:_count] = old[:_count]
        return arr

    _vox = grow(_vox, (new_cap, 3), np.int32)
    _rgb = grow(_rgb, (new_cap, 3), np.float32)
    _label = grow(_label, (new_cap,), np.uint8)
    _added_ver = grow(_added_ver, (new_cap,), np.int32)
    return extra


def _find_new(keys: np.ndarray) -> np.ndarray:
    """Mặt nạ các khoá CHƯA có trong bản đồ. Gọi trong _lock."""
    unknown = np.ones(len(keys), dtype=bool)

    if len(_keys_sorted):
        i = np.searchsorted(_keys_sorted, keys)
        # Clip để tra an toàn; khoá lớn hơn mọi phần tử sẽ so sánh không khớp.
        hit = _keys_sorted[np.clip(i, 0, len(_keys_sorted) - 1)] == keys
        unknown &= ~hit

    if len(_keys_pending) and unknown.any():
        unknown &= ~np.isin(keys, _keys_pending)

    return unknown


def _merge_pending():
    """Gộp pending vào mảng đã sắp xếp. Gọi trong _lock."""
    global _keys_sorted, _keys_pending
    if not len(_keys_pending):
        return
    _keys_sorted = np.sort(np.concatenate([_keys_sorted, _keys_pending]))
    _keys_pending = np.empty(0, dtype=np.int64)


def integrate_frame() -> bool:
    """Gộp frame LiDAR mới nhất vào bản đồ world. Trả True nếu có ô MỚI.

    Trả False khi: chưa có cloud, frame này gộp rồi, không có pose (thiếu cả odom
    lẫn IMU), hoặc mọi điểm đều rơi vào ô đã biết (robot đứng trong vùng quét
    xong — trường hợp phổ biến nhất và là lý do version không tăng).
    """
    global _last_seq, _count, _map_version, _update_count
    global _integrate_ms, _last_pose, _keys_pending

    seq = livox_ros2._frame_seq
    with _lock:
        if seq == _last_seq:
            return False

    pts = livox_ros2.get_pointcloud_points()
    if pts is None or len(pts) == 0:
        return False

    t0 = time.perf_counter()

    # --- sensor frame → world: BƯỚC KHOÁ ĐIỂM VÀO KHÔNG GIAN ------------------
    # Sau dòng này điểm không còn phụ thuộc hướng thân robot. Đây chính là thứ
    # mà pipeline cũ thiếu, khiến quay người là cả bản đồ quay theo.
    world, sensor_origin, pose_used = robot_frame.to_world(pts[:, :3])
    if world is None or len(world) == 0:
        return False

    # Không có nguồn hướng nào thì bỏ frame: gộp mà coi yaw = 0 sẽ dồn mọi lần
    # quét về cùng một hướng, ra bản đồ chồng chéo còn tệ hơn bản đồ trống.
    if not pose_used.get("valid"):
        with _lock:
            _last_seq = seq
            _last_pose = pose_used
        return False

    ox = float(sensor_origin[0])
    oy = float(sensor_origin[1])

    # --- lọc cao độ + cự ly ngang --------------------------------------------
    z = world[:, 2]
    keep = (z >= Z_MIN) & (z <= Z_MAX)
    dx = world[:, 0] - ox
    dy = world[:, 1] - oy
    keep &= (dx * dx + dy * dy) <= MAX_RANGE * MAX_RANGE

    world = world[keep]
    if len(world) == 0:
        with _lock:
            _last_seq = seq
            _last_pose = pose_used
        return False
    intens = pts[keep, 3] if pts.shape[1] > 3 else np.zeros(len(world), np.float32)

    # --- world → ô voxel ------------------------------------------------------
    vox = np.floor(world / VOXEL_M).astype(np.int64)
    keys = _encode_keys(vox)

    # Gộp trùng TRONG frame trước, rồi mới hỏi bản đồ: một bức tường trong 5
    # frame cộng dồn có thể cho hàng trăm điểm cùng một ô.
    keys_u, first_idx = np.unique(keys, return_index=True)

    with _lock:
        new_mask = _find_new(keys_u)
        n_new = int(new_mask.sum())
        _last_seq = seq
        _last_pose = pose_used
        _update_count += 1

        if n_new == 0:
            # Không có gì mới — KHÔNG tăng version, client giữ nguyên buffer.
            _integrate_ms = (time.perf_counter() - t0) * 1000.0
            return False

        take = first_idx[new_mask]           # chỉ số điểm đại diện cho ô mới
        accepted = _ensure_capacity(n_new)
        if accepted <= 0:
            _integrate_ms = (time.perf_counter() - t0) * 1000.0
            return False
        if accepted < n_new:
            take = take[:accepted]
            keys_new = keys_u[new_mask][:accepted]
        else:
            keys_new = keys_u[new_mask]

        _map_version += 1
        s = slice(_count, _count + len(take))

        # Vị trí = TÂM ô (xem docstring): tất định và không rung theo nhiễu đo.
        _vox[s] = vox[take].astype(np.int32)
        _rgb[s] = _intensity_to_rgb(intens[take])
        _label[s] = (world[take, 2] >= GROUND_Z).astype(np.uint8)
        _added_ver[s] = _map_version
        _count += len(take)

        _keys_pending = np.concatenate([_keys_pending, keys_new])
        if len(_keys_pending) >= PENDING_MAX:
            _merge_pending()

        _integrate_ms = (time.perf_counter() - t0) * 1000.0
        return True


def pack_map(max_points: int = 150000) -> Optional[Tuple[bytes, int]]:
    """Đóng gói bản đồ: `[uint32 n][float32 x,y,z,r,g,b,label] × n`.

    Trả (payload, version) hoặc None khi bản đồ còn rỗng.

    Giảm mẫu bằng bước đều thay vì cắt đuôi: cắt `[:max]` chỉ giữ vùng quét ĐẦU
    TIÊN, càng đi càng thấy bản đồ đứng im ở chỗ cũ. Bước đều giữ nguyên phạm vi
    không gian, chỉ thưa hơn.
    """
    with _lock:
        if _count == 0:
            return None
        n = _count
        step = 1 if max_points <= 0 or n <= max_points else -(-n // max_points)

        vox = _vox[:n:step]
        rgb = _rgb[:n:step]
        label = _label[:n:step]
        version = _map_version

    m = len(vox)
    out = np.empty((m, 7), dtype=np.float32)
    # Tâm ô: (i + 0.5) * voxel.
    out[:, 0:3] = (vox.astype(np.float32) + 0.5) * VOXEL_M
    out[:, 3:6] = rgb
    out[:, 6] = label
    return struct.pack("<I", m) + out.tobytes(), version


def get_map_version() -> int:
    with _lock:
        return _map_version


def reset():
    """Xoá sạch bản đồ. Version vẫn tăng để client biết phải tải lại."""
    global _vox, _rgb, _label, _added_ver, _count
    global _keys_sorted, _keys_pending, _map_version, _last_seq
    global _update_count, _dropped_full
    with _lock:
        _vox = _rgb = _label = _added_ver = None
        _count = 0
        _keys_sorted = np.empty(0, dtype=np.int64)
        _keys_pending = np.empty(0, dtype=np.int64)
        _last_seq = -1
        _update_count = 0
        _dropped_full = 0
        _map_version += 1


def get_status() -> dict:
    with _lock:
        pose = dict(_last_pose) if _last_pose else {}
        return {
            "points": _count,
            "max_points": MAX_VOXELS,
            "version": _map_version,
            "updates": _update_count,
            "integrate_ms": round(_integrate_ms, 2),
            "dropped_full": _dropped_full,
            "voxel_m": VOXEL_M,
            "z_min": Z_MIN,
            "z_max": Z_MAX,
            "max_range": MAX_RANGE,
            "keys_sorted": len(_keys_sorted),
            "keys_pending": len(_keys_pending),
            "pose": pose,
            "running": _thread is not None and _thread.is_alive(),
        }


def _worker():
    """Gộp mọi frame LiDAR, không chờ client hỏi.

    Bản đồ tích luỹ phải chạy độc lập với người xem: nếu chỉ gộp khi có request
    (như bản đồ 2D) thì poll 700 ms sẽ bỏ mất 6/7 frame, và tệ hơn là robot đi
    một quãng lúc không ai mở tab sẽ để lại lỗ hổng vĩnh viễn trong bản đồ.
    """
    gap = 1.0 / INTEGRATE_HZ
    while not _stop_event.wait(gap):
        try:
            integrate_frame()
        except Exception as e:
            print(f"[map3d] integrate error: {e}")


def start() -> bool:
    global _thread
    if _thread is not None and _thread.is_alive():
        return True
    _stop_event.clear()
    _thread = threading.Thread(target=_worker, daemon=True, name="map3d")
    _thread.start()
    print(f"[map3d] world-frame accumulator started "
          f"(voxel={VOXEL_M} m, {INTEGRATE_HZ} Hz)")
    return True


def stop():
    global _thread
    _stop_event.set()
    if _thread is not None:
        _thread.join(timeout=2.0)
        _thread = None
