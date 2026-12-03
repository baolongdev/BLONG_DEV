"""
livox_ros2.py — Subscribe to LIVOX-MID360 point cloud via unitree_sdk2py DDS.

Uses the SAME CycloneDDS domain that sensors.py already initialized for
LowState_. No rclpy / separate CycloneDDS — avoids domain conflict.

Binary format (frontend parser):
    [uint32 num_points]
    [float32 x, float32 y, float32 z, float32 intensity] × num_points

Toạ độ điểm đã ở frame **mid360_link** (URDF), KHÔNG phải livox_frame thô —
driver lật 180° quanh X vì cảm biến gắn úp ngược (xem FLIP_UPSIDE_DOWN).

The header is uint32 (not uint16) for two reasons:
  1. Keeps the float payload 4-byte aligned, so the browser can wrap it
     zero-copy: `new Float32Array(buf, 4, n * 4)`. A 2-byte header makes
     that constructor throw RangeError (offset must be a multiple of 4).
  2. MID360 emits up to 200k points/s — a uint16 count overflows.
"""

import os
import struct
import threading
import time
from collections import deque
from typing import Optional, Tuple

import numpy as np

TOPIC_LIDAR = "rt/utlidar/cloud_livox_mid360"

# --- Tích luỹ frame -----------------------------------------------------------
# MID360 quét KHÔNG lặp lại (non-repetitive): mỗi frame 100 ms chỉ là một mớ
# đường quét thưa, KHÔNG phải ảnh chụp đầy đủ khung cảnh. Muốn cloud "đầy đủ"
# thì phải cộng dồn nhiều frame liên tiếp.
#
# Đo thực tế (ô 3 cm, 10 Hz):
#    1 frame  ->  9,563 ô
#   10 frame  -> 39,920 ô  = 4.17x độ phủ
# Cộng dồn thô 10 frame là 123,680 điểm (1.98 MB) — phần lớn TRÙNG nhau, nên
# voxel-downsample về ô 3 cm giữ nguyên độ phủ mà chỉ còn ~40k điểm (624 KB).
#
# ĐÁNH ĐỔI: cộng dồn trong frame cảm biến, nên robot đi/quay thân trong cửa sổ
# này sẽ làm cloud bị nhoè. 0.5 s (5 frame) là mức thấp — latency ~500 ms,
# vẫn đủ phủ cho dashboard. Tăng LIVOX_ACCUM_FRAMES=10 nếu cần cloud dày hơn.
ACCUM_FRAMES = max(1, int(os.environ.get("LIVOX_ACCUM_FRAMES", "5")))
VOXEL_M = max(0.0, float(os.environ.get("LIVOX_VOXEL_M", "0.03")))
# DDS subscriber queue depth — MID360 ~10 Hz, tăng depth tránh drop khi callback chậm.
QUEUE_DEPTH = max(1, int(os.environ.get("LIVOX_QUEUE_DEPTH", "50")))

# Trần số điểm gửi về client mỗi lần — decimate đều nếu vượt.
#
# Đo trên máy này: 60k điểm = 434 KB/lần. LivoxPointCloud3D poll 5 Hz (200 ms)
# nên đó là 2.1 MB/s chỉ riêng point cloud, cộng thêm 3.1 MB/s SSE occupancy —
# tổng ~5.1 MB/s qua HTTP + parse trong trình duyệt. Đó là nguồn lag, không
# phải LiDAR chậm (LiDAR phát đúng 10 Hz, đo được 150 frame/15 s).
#
# 25k điểm vẫn dày hơn mắt phân biệt được trên màn hình vài trăm pixel, mà cắt
# payload xuống ~40%. Tăng lại bằng LIVOX_MAX_POINTS nếu cần cloud dày.
MAX_POINTS = int(os.environ.get("LIVOX_MAX_POINTS", "25000"))

# --- Lọc nhiễu ----------------------------------------------------------------
# MID360 sinh 3 loại rác mà voxel-downsample KHÔNG dọn được, vì downsample chỉ
# gộp điểm trùng chỗ chứ không phán xét điểm nào đáng giữ:
#
#   1. Điểm quá gần  — tia đập vào chính thân robot / bụi ngay trước ống kính.
#   2. Điểm quá xa   — ngoài tầm tin cậy, chỉ còn là đốm lác đác.
#   3. Điểm rời rạc  — "flying pixel" ở mép vật thể: tia trúng đúng biên, khoảng
#      cách trả về là trung bình giữa vật gần và nền xa, đẻ ra điểm lơ lửng giữa
#      không trung. Đây là thứ làm cloud trông lấm tấm nhiễu nhất.
#
# (1)(2) xử bằng lọc cự ly. (3) xử bằng radius-outlier: điểm thật luôn có hàng
# xóm (bề mặt liên tục), flying pixel thì đứng một mình.
RANGE_MIN = max(0.0, float(os.environ.get("LIVOX_RANGE_MIN", "0.35")))
RANGE_MAX = max(0.0, float(os.environ.get("LIVOX_RANGE_MAX", "40.0")))

# Radius-outlier xấp xỉ bằng lưới voxel: đếm điểm trong ô cạnh ROR_CELL, ô nào
# có ít hơn ROR_MIN_PTS điểm thì bỏ cả ô. Rẻ hơn KD-tree rất nhiều (2 lượt numpy
# thay vì O(n log n) truy vấn) và với mật độ MID360 thì hiệu quả tương đương.
# Đặt ROR_MIN_PTS=0 hoặc 1 để tắt.
#
# Chạy SAU voxel-downsample, không phải trước: sau downsample mỗi điểm là đúng
# một ô 3 cm, nên số đếm đo mật độ KHÔNG GIAN thật. Nếu đếm trên cloud thô thì
# một bề mặt bị quét trúng 5 lần (ACCUM_FRAMES=5) tự nhiên có số đếm gấp 5, và
# ngưỡng sẽ trôi theo ACCUM_FRAMES — chỉnh một chỗ hỏng chỗ kia.
#
# Đo trên cloud thật (23.9k điểm) tỉ lệ bị loại theo cấu hình:
#     ô 0.10 m  min 2 -> 6.1%   min 3 -> 13.6%
#     ô 0.15 m  min 2 -> 2.0%   min 3 ->  4.9%
#     ô 0.30 m  min 2 -> 0.0%   min 3 ->  0.1%
# Ô 0.30 m gần như vô dụng (flying pixel nằm chung ô với bề mặt nên vẫn sống).
# Chọn 0.15/3: đủ mạnh để thấy rõ mà không ăn vào cấu trúc mảnh — chân ghế hay
# dây điện xuyên qua ô 15 cm vẫn chiếm ~5 voxel dọc thân nên thừa ngưỡng.
ROR_CELL = max(0.0, float(os.environ.get("LIVOX_ROR_CELL", "0.15")))
# Hạ 3 -> 2: cứu vật mỏng/ở xa mà vẫn chặn được nhiễu.
#
# Đo trên cloud thật: ngưỡng 3 bỏ 2026 điểm mỗi lần đóng gói. Phần lớn là
# flying pixel thật, nhưng vật mỏng ở xa (cạnh bàn, chân ghế cách 8 m) cũng chỉ
# còn 2 điểm trong ô 0.15 m nên bị xoá oan — rồi bản đồ không bao giờ thấy nó.
#
# Bảng đo cũ trong file này: ô 0.15 m, min 2 -> loại 2.0%; min 3 -> loại 4.9%.
# Tức hạ xuống 2 vẫn còn lọc, chỉ bớt hà khắc đi một nửa.
#
# 2026-08-25: TẮT MẶC ĐỊNH (0) — CPU toàn máy đang bão hoà (load average
# 6-8 trên 8 core suốt buổi, xem project memory) và đây là một lượt grid-count
# numpy riêng, chạy mỗi frame. Yêu cầu "chỉ lấy dữ liệu rồi show lên thôi, bớt
# xử lý" — giữ voxel-downsample (cần để không nổ payload) nhưng bỏ bước lọc
# nhiễu tốn thêm này. Đặt LIVOX_ROR_MIN_PTS=2 (hoặc export lại) nếu cần lọc
# flying-pixel như trước.
ROR_MIN_PTS = max(0, int(os.environ.get("LIVOX_ROR_MIN_PTS", "0")))

# Làm mượt: lấy TRỌNG TÂM các điểm trong ô voxel thay vì nhặt bừa 1 điểm đại
# diện. Cùng số điểm đầu ra nhưng vị trí bớt giật theo nhiễu đo của từng tia —
# đây chính là bước "smooth". Đặt 0 để quay lại kiểu nhặt đại diện (rẻ hơn chút).
#
# 2026-08-25: TẮT MẶC ĐỊNH — cùng lý do ROR_MIN_PTS ở trên, đỡ một phép tính
# trung bình mỗi ô voxel mỗi frame. Voxel-downsample vẫn chạy, chỉ đổi cách
# chọn điểm đại diện trong ô (nhặt sẵn có, không tính lại).
VOXEL_CENTROID = os.environ.get("LIVOX_VOXEL_CENTROID", "0") not in ("0", "false", "False")

# 2026-08-26: cổng BẬT/TẮT toàn bộ bước "xử lý" (voxel-downsample + density
# filter, xem _build_payload) — TẮT MẶC ĐỊNH ("chỉ lấy dữ liệu rồi show lên
# thôi", theo yêu cầu người dùng phiên này). Khi tắt, _build_payload chỉ còn
# range-filter (rẻ, luôn cần để loại điểm tự-phát-hiện thân robot) + decimate
# đều nếu vượt MAX_POINTS — bỏ hẳn np.unique() theo ô voxel (chi phí chính
# mỗi frame). Đặt True qua set_processing_enabled() lúc thật sự cần bản đồ
# mượt hơn (vd trong một block kịch bản) — KHÔNG cần khởi động lại backend.
PROCESSING_ENABLED = os.environ.get("LIVOX_PROCESSING_ENABLED", "0") not in ("0", "false", "False")
_processing_lock = threading.Lock()


def set_processing_enabled(enabled: bool) -> None:
    global PROCESSING_ENABLED
    with _processing_lock:
        PROCESSING_ENABLED = bool(enabled)


def get_processing_enabled() -> bool:
    with _processing_lock:
        return PROCESSING_ENABLED

# MID360 trên G1 gắn ÚP NGƯỢC, nhưng g1_29dof.urdf khai báo mid360_joint với
# rpy="0 0.0401 0" — KHÔNG hề mã hoá cú lật này. Nên phải tự xoay 180° quanh X
# để đổi livox_frame → mid360_link: (x, y, z) → (x, -y, -z).
#
# Đo thực nghiệm (đối chiếu với D435i depth, cả hai gắn trên torso_link):
#   depth camera chốt mặt sàn ở torso z = -0.838 m
#   không lật  → 0    điểm nằm trên mặt sàn đó, median z = +0.77 (cloud bay lên trời)
#   lật 180° X → 2204 điểm nằm đúng mặt sàn, median z = +0.04
#   overlap ô vật cản 10cm với depth: không lật 45.3% → lật 53.7% (cao nhất)
# Các biến thể thêm yaw ±90°/180° cho overlap tệ hơn nhiều (7–40%) ⇒ yaw = 0.
FLIP_UPSIDE_DOWN = True

_lock = threading.Lock()
# Ring buffer các frame đã lọc + lật, mỗi phần tử là mảng (N, 4) float32.
_frames: deque = deque(maxlen=ACCUM_FRAMES)
# Mốc thời gian song song với _frames (cùng maxlen nên chỉ số luôn khớp).
_frame_ts: deque = deque(maxlen=ACCUM_FRAMES)
# Mốc thời gian frame mới nhất về tới (monotonic wall-clock).
#
# Dùng để biết CLOUD bao nhiêu tuổi khi ghép với pose: giữa lúc LiDAR quét và
# lúc module xử lý xong có độ trễ đo được ~267 ms. Đem cloud CŨ ghép với pose
# MỚI thì mọi điểm bị quay dư đúng phần robot đã xoay trong khoảng đó:
#   xoay 0.3 rad/s, vật cách 3 m  -> lệch 0.24 m -> "tốc độ" giả 0.90 m/s
#   xoay 0.5 rad/s, vật cách 6 m  -> lệch 0.80 m -> "tốc độ" giả 3.00 m/s
# Ngưỡng moving chỉ 0.25 m/s nên CẢ PHÒNG bị báo là đang di chuyển mỗi lần
# robot quay. get_latest_world() kèm mốc này để caller bỏ frame quá cũ.
#
# CHỈ lưu số, KHÔNG giữ tham chiếu tới mảng frame ở biến module — làm vậy khiến
# callback DDS ngừng chạy sau ~16 frame (LiDAR vẫn phát 10 Hz nhưng backend
# không nhận nữa). Frame lấy từ _frames[-1].
_latest_scan_ts: float = 0.0

_latest_ts: float = 0.0
_frame_seq: int = 0
_connected: bool = False
_point_count: int = 0
_subscriber = None
_thread: Optional[threading.Thread] = None
_stop_event = threading.Event()

# Cache payload đã đóng gói — chỉ dựng lại khi có frame mới VÀ có client hỏi.
# Voxel-downsample 120k điểm không rẻ, đừng chạy 10 Hz khi không ai xem.
_cache_seq: int = -1
_cache_bytes: Optional[bytes] = None

# Thống kê lượt lọc gần nhất — sidebar đọc để biết bộ lọc đang cắt những gì.
_filter_stats: dict = {}


def _on_pointcloud(msg):
    """Handle incoming PointCloud2_ from unitree_sdk2py DDS."""
    global _latest_ts, _connected, _point_count
    try:
        num_points = msg.height * msg.width
        if num_points == 0:
            return

        point_step = msg.point_step

        # msg.data được cyclonedds giải mã thành list[int] Python thô (đo thực
        # tế: type(msg.data) is list, ~20k điểm × 22 byte = ~440k phần tử).
        # bytes(list) dùng fast-path C của CPython — đã đo: NHANH HƠN hẳn
        # np.asarray(list, dtype=uint8) (~2ms so với ~15ms trên 440k phần tử,
        # vì np.asarray đi qua đường object-by-object chung của NumPy chứ
        # không có fast-path cho list số nguyên nhỏ). Giữ nguyên bytes() ở đây.
        raw_data = bytes(msg.data)
        if len(raw_data) < num_points * point_step:
            return

        # Find field offsets
        x_off = y_off = z_off = i_off = None
        for f in msg.fields:
            name = f.name
            if name == "x":
                x_off = f.offset
            elif name == "y":
                y_off = f.offset
            elif name == "z":
                z_off = f.offset
            elif name == "intensity":
                i_off = f.offset

        if x_off is None or y_off is None or z_off is None:
            return

        # Một view duy nhất trên buffer thô bằng structured dtype (mỗi field
        # là một view có stride = point_step, KHÔNG copy) thay cho 3-4 lượt
        # slice + tobytes() + frombuffer() riêng như trước — mỗi lượt cũ là
        # một bản copy toàn cột (~20k điểm × 4 byte) trước khi đọc. Đo được
        # ~1.93x nhanh hơn trên payload thật (19968 điểm, point_step=22).
        has_intensity = i_off is not None
        point_dtype = np.dtype({
            "names": ["x", "y", "z", "i"],
            "formats": [np.float32, np.float32, np.float32, np.float32],
            "offsets": [x_off, y_off, z_off, i_off if has_intensity else x_off],
            "itemsize": point_step,
        })
        structured = np.frombuffer(raw_data, dtype=point_dtype, count=num_points)
        xs = structured["x"]
        ys = structured["y"]
        zs = structured["z"]
        intens = structured["i"] if has_intensity else np.zeros_like(xs)

        # Loại điểm vô hiệu. Padding của Livox là (0,0,0) — chiếm ~44% mỗi frame.
        # Điều kiện cũ `xs != 0` cắt luôn điểm hợp lệ nằm đúng mặt phẳng YZ của
        # cảm biến (x==0, tức ngay bên trái/phải): đo được 233/501k điểm bị oan.
        nonzero = (xs != 0) | (ys != 0) | (zs != 0)
        valid = np.isfinite(xs) & np.isfinite(ys) & np.isfinite(zs) & nonzero
        xs, ys, zs, intens = xs[valid], ys[valid], zs[valid], intens[valid]
        n = len(xs)
        if n == 0:
            return

        # livox_frame → mid360_link: xoay 180° quanh X (xem FLIP_UPSIDE_DOWN).
        # Làm ở đây để dữ liệu trên dây đã ở đúng frame URDF — client chỉ cần
        # nhân thêm world pose của mid360_link như mọi sensor khác.
        if FLIP_UPSIDE_DOWN:
            ys = -ys
            zs = -zs

        frame = np.empty((n, 4), dtype=np.float32)
        frame[:, 0] = xs
        frame[:, 1] = ys
        frame[:, 2] = zs
        frame[:, 3] = intens

        # Đóng dấu thời gian quét. CHỈ time.time() — tuyệt đối không gọi sang
        # module khác (robot_frame/odometry/sensors) từ trong callback DDS này:
        # mỗi module đó có lock riêng, và một lần chặn ở đây sẽ làm nghẽn luồng
        # đọc DDS của cyclonedds. Thử làm vậy một lần rồi: subscriber ngừng nhận
        # hẳn (connected=false) trong khi LiDAR vẫn phát đủ 10 Hz.
        #
        # Việc ghép pose để về world frame do get_latest_world() làm, ở luồng
        # gọi — vẫn đúng thời điểm vì scan_ts đi kèm frame.
        scan_ts = time.time()

        global _frame_seq, _latest_scan_ts
        with _lock:
            _frames.append(frame)
            # Mốc thời gian RIÊNG của từng frame, song song với _frames.
            # Cần cho việc gộp nhiều frame: mỗi frame phải quay bằng pose ĐÚNG
            # LÚC NÓ ĐƯỢC QUÉT, nếu không robot di chuyển sẽ làm nhoè. Chỉ lưu
            # số — TUYỆT ĐỐI không gọi odometry/robot_frame trong callback DDS
            # này (đã thử: subscriber ngừng nhận hẳn).
            _frame_ts.append(scan_ts)
            # CHỈ lưu mốc thời gian, KHÔNG giữ thêm tham chiếu tới frame.
            # Giữ frame ở biến module (ngoài deque maxlen=5) khiến mảng numpy
            # không được giải phóng theo nhịp, và callback DDS ngừng chạy sau
            # ~16 frame — LiDAR vẫn phát 10 Hz nhưng backend không nhận nữa.
            # Người đọc lấy frame từ _frames[-1], vốn đã là frame này.
            _latest_scan_ts = scan_ts
            _latest_ts = scan_ts
            _frame_seq += 1
            _connected = True
            _point_count = n
    except BaseException as e:
        # BaseException, không phải Exception: MemoryError/KeyboardInterrupt/
        # SystemExit cũng phải lộ ra. Callback chết im lặng = LiDAR "mất tín
        # hiệu" mà log sạch trơn, rất khó lần.
        import traceback
        print(f"[livox] callback error: {type(e).__name__}: {e}")
        traceback.print_exc()


def _voxel_keys(pts: np.ndarray, voxel: float) -> np.ndarray:
    """Chỉ số ô voxel phẳng (int64) cho từng điểm.

    Ép về 1 chiều thay vì dùng np.unique(axis=0) — nhanh hơn cả bậc độ lớn.
    Tầm 40 m / 3 cm ≈ 2.7k ô mỗi trục ⇒ 2.7k³ ≈ 2e10, vẫn thừa chỗ trong int64.
    """
    keys = np.floor(pts[:, :3] / voxel).astype(np.int64)
    keys -= keys.min(axis=0)
    dims = keys.max(axis=0) + 1
    return (keys[:, 0] * dims[1] + keys[:, 1]) * dims[2] + keys[:, 2]


def _range_filter(pts: np.ndarray) -> np.ndarray:
    """Bỏ điểm quá gần (đập vào thân robot) và quá xa (ngoài tầm tin cậy)."""
    if len(pts) == 0 or (RANGE_MIN <= 0 and RANGE_MAX <= 0):
        return pts
    # So sánh bình phương — bỏ hẳn np.sqrt trên toàn mảng.
    d2 = np.einsum("ij,ij->i", pts[:, :3], pts[:, :3])
    keep = np.ones(len(pts), dtype=bool)
    if RANGE_MIN > 0:
        keep &= d2 >= RANGE_MIN * RANGE_MIN
    if RANGE_MAX > 0:
        keep &= d2 <= RANGE_MAX * RANGE_MAX
    return pts[keep]


def _density_filter(pts: np.ndarray) -> np.ndarray:
    """Radius-outlier xấp xỉ: bỏ điểm nằm trong ô voxel quá thưa hàng xóm.

    Điểm trên bề mặt thật luôn đi theo cụm; flying pixel ở mép vật thể thì đứng
    lẻ. Đếm theo ô là xấp xỉ một phía (điểm sát biên ô có thể bị thiệt), nhưng
    với ROR_MIN_PTS nhỏ thì sai số đó không đáng kể so với giá phải trả cho
    KD-tree đúng nghĩa ở mỗi khung hình.
    """
    if ROR_CELL <= 0 or ROR_MIN_PTS <= 1 or len(pts) == 0:
        return pts
    lin = _voxel_keys(pts, ROR_CELL)
    _, inv, counts = np.unique(lin, return_inverse=True, return_counts=True)
    return pts[counts[inv] >= ROR_MIN_PTS]


def _voxel_downsample(pts: np.ndarray, voxel: float) -> np.ndarray:
    """Hạ mật độ về 1 điểm mỗi ô lập phương `voxel` mét.

    Cộng dồn 10 frame cho ~124k điểm nhưng phần lớn trùng chỗ; hạ về ô 3 cm
    giữ nguyên độ phủ mà chỉ còn ~40k điểm.

    VOXEL_CENTROID: lấy trung bình các điểm trong ô thay vì nhặt bừa một điểm.
    Trung bình hoá triệt tiêu bớt nhiễu đo ngẫu nhiên của từng tia nên bề mặt
    phẳng trông liền hơn hẳn — cùng số điểm đầu ra, chỉ tốn thêm 4 lượt bincount.
    """
    if voxel <= 0 or len(pts) == 0:
        return pts
    lin = _voxel_keys(pts, voxel)

    if not VOXEL_CENTROID:
        _, idx = np.unique(lin, return_index=True)
        return pts[idx]

    _, inv = np.unique(lin, return_inverse=True)
    m = int(inv.max()) + 1
    counts = np.bincount(inv, minlength=m)
    out = np.empty((m, 4), dtype=np.float32)
    for c in range(4):
        out[:, c] = np.bincount(inv, weights=pts[:, c], minlength=m) / counts
    return out


def _build_payload(frames=None) -> Optional[bytes]:
    """Gộp frame → lọc nhiễu → downsample + smooth → đóng gói.

    frames: danh sách mảng đã CHỤP sẵn ngoài lock. Phải truyền vào chứ không
    đọc thẳng _frames: hàm này mất ~28 ms, giữ _lock suốt thời gian đó sẽ chặn
    callback DDS của LiDAR (xem chú thích trong get_pointcloud_binary).
    """
    global _filter_stats
    if frames is None:
        frames = list(_frames)
    if not frames:
        return None
    pts = frames[0] if len(frames) == 1 else np.vstack(frames)
    n_in = len(pts)

    # Thứ tự có chủ đích:
    #   1. Lọc cự ly trước — rẻ nhất, cắt nhiều nhất, giảm tải cho các bước sau.
    #   2. Downsample + smooth — đưa cloud về lưới đều 1 điểm/ô 3 cm.
    #   3. Lọc mật độ sau cùng — cần lưới đều ở bước 2 thì số đếm mới là mật độ
    #      không gian thật (xem ghi chú ở ROR_CELL).
    # PROCESSING_ENABLED=False (mặc định, xem khai báo ở trên) bỏ HẲN bước 2+3
    # — chỉ còn range-filter, rẻ và luôn cần để loại điểm tự-phát-hiện thân
    # robot. "kept"/"merged_voxel"/"dropped_isolated" phản ánh đúng thực tế
    # (không xử lý gì) thay vì báo số giả.
    pts = _range_filter(pts)
    n_range = len(pts)
    if get_processing_enabled():
        pts = _voxel_downsample(pts, VOXEL_M)
        n_voxel = len(pts)
        pts = _density_filter(pts)
        n_ror = len(pts)
    else:
        n_voxel = n_range
        n_ror = n_range

    # Decimate đều nếu vẫn quá dày (giữ phân bố không gian).
    n = n_ror
    if n > MAX_POINTS:
        pts = pts[:: -(-n // MAX_POINTS)]
        n = len(pts)

    _filter_stats = {
        "input": n_in,
        "kept": n,
        "dropped_range": n_in - n_range,
        "merged_voxel": n_range - n_voxel,
        "dropped_isolated": n_voxel - n_ror,
        "decimated": n_ror - n,
    }

    # Pack: [uint32 n][float32 x,y,z,i] × n
    return struct.pack("<I", n) + np.ascontiguousarray(pts, dtype=np.float32).tobytes()


def _reader_thread(iface: Optional[str]):
    """Subscribe to LiDAR topic using unitree_sdk2py ChannelSubscriber."""
    global _subscriber, _connected

    from drivers import dds

    # DDS factory phải init TRƯỚC khi tạo subscriber. sensors.py init sẵn khi
    # chạy fallback DDS, nhưng khi nó dùng binary C++ thì không — nên tự init.
    if iface:
        for _ in range(30):
            if _stop_event.is_set():
                return
            ok, err = dds.ensure_factory(iface)
            if ok:
                break
            _stop_event.wait(1.0)
        else:
            print(f"[livox] DDS factory chưa sẵn sàng trên {iface}: {err}")
            return
    else:
        # Không biết iface — chờ thread khác (sensors.py) init hộ.
        for _ in range(30):
            if _stop_event.is_set():
                return
            if dds._factory_iface is not None:
                break
            _stop_event.wait(1.0)
        else:
            print("[livox] DDS factory chưa được init — bỏ qua LiDAR")
            return

    # unitree_sdk2py là bản source (không pip install) → cần patch sys.path.
    dds.ensure_sdk_path()
    try:
        from unitree_sdk2py.core.channel import ChannelSubscriber
        from unitree_sdk2py.idl.sensor_msgs.msg.dds_ import PointCloud2_
    except ImportError as e:
        print(f"[livox] unitree_sdk2py not available: {e}")
        return

    try:
        with dds.entity_lock:
            _subscriber = ChannelSubscriber(TOPIC_LIDAR, PointCloud2_)
            _subscriber.Init(_on_pointcloud, QUEUE_DEPTH)
        print(f"[livox] subscribed to {TOPIC_LIDAR} via unitree_sdk2py DDS")
    except Exception as e:
        print(f"[livox] subscribe error: {e}")
        return

    # Keep thread alive, report disconnect
    last_rx = time.time()
    while not _stop_event.wait(1.0):
        with _lock:
            ts = _latest_ts
            connected = _connected
        if ts > last_rx:
            last_rx = ts
        elif time.time() - last_rx > 5.0 and connected:
            with _lock:
                _connected = False


def start(iface: Optional[str] = None) -> bool:
    """Start the LiDAR subscriber in a background thread."""
    global _thread
    if _thread is not None and _thread.is_alive():
        return True
    _stop_event.clear()
    _thread = threading.Thread(
        target=_reader_thread, args=(iface,), daemon=True, name="livox-dds",
    )
    _thread.start()
    print("[livox] subscriber started for " + TOPIC_LIDAR)
    return True


def stop():
    """Stop the subscriber and its background thread."""
    global _subscriber, _connected, _thread
    _stop_event.set()
    sub, _subscriber = _subscriber, None
    if sub is not None:
        try:
            sub.Close()
        except Exception:
            pass
    if _thread is not None:
        _thread.join(timeout=2.0)
        _thread = None
    global _cache_seq, _cache_bytes
    with _lock:
        _connected = False
        _frames.clear()
        _cache_seq, _cache_bytes = -1, None


def get_pointcloud_binary() -> Tuple[int, Optional[bytes]]:
    """Cloud tích luỹ dạng binary: [uint32 n][float32 x,y,z,i] × n.

    Dựng lazy + cache theo _frame_seq: nhiều request giữa 2 frame DDS dùng lại
    cùng payload, và không voxel-downsample chút nào khi không ai hỏi.

    Trả về (seq, data) — seq LUÔN khớp với frame đã dựng ra data, để caller
    không phải tự gọi get_frame_seq() riêng (dễ lệch nếu có frame mới chen vào
    giữa hai lệnh gọi, khiến X-Cloud-Seq trả về không khớp payload thật).
    """
    global _cache_seq, _cache_bytes

    # Chỉ giữ _lock để CHỤP frame, KHÔNG giữ suốt lúc lọc/downsample.
    #
    # Trước đây _build_payload() chạy trong _lock: đo được 28 ms mỗi lần, và
    # /pointcloud bị poll 5 Hz nên lock bị chiếm ~140 ms mỗi giây, chưa kể
    # integrate_frame() của SSE (147 ms) cũng đọc _frames. Callback DDS của
    # LiDAR (10 Hz) phải xếp hàng sau tất cả — nó trễ dần, queue depth=50 đầy,
    # rồi cyclonedds ngừng gọi callback hẳn. Triệu chứng: backend nhận đúng
    # ~16-25 frame rồi connected=false vĩnh viễn, trong khi LiDAR vẫn phát đủ
    # 10 Hz (đo độc lập: 150 frame/15 s).
    with _lock:
        if _cache_seq == _frame_seq and _cache_bytes is not None:
            return _cache_seq, _cache_bytes
        seq = _frame_seq
        snapshot = list(_frames)          # chỉ copy con trỏ, ~micro giây

    if not snapshot:
        return seq, None
    data = _build_payload(snapshot)       # phần nặng — NGOÀI lock

    with _lock:
        _cache_seq = seq
        _cache_bytes = data
    return seq, data


def get_frame_seq() -> int:
    """Số thứ tự frame hiện tại — client so để biết cloud đã đổi chưa."""
    with _lock:
        return _frame_seq


def get_pointcloud_points() -> Optional[np.ndarray]:
    """Trả point cloud tích luỹ dạng numpy array (N, 4) float32: [x, y, z, intensity].

    Dùng cho processing modules (occupancy, obstacles, segmentation, SLAM).
    Không cache — mỗi caller xử lý riêng.
    """
    with _lock:
        if not _frames:
            return None
        if len(_frames) == 1:
            return _frames[0].copy()
        return np.vstack(_frames)


def get_latest_frame() -> Optional[np.ndarray]:
    """Chỉ frame quét MỚI NHẤT (N, 4), không cộng dồn.

    Dành cho việc theo dõi vật DI CHUYỂN. get_pointcloud_points() gộp
    ACCUM_FRAMES frame trong FRAME CẢM BIẾN, nên một người đang đi bị trải
    thành vệt dài qua 5 vị trí (~0.5 s) — tâm cụm rơi vào giữa vệt chứ không
    phải chỗ người đó đang đứng, và vận tốc suy ra từ tâm đó bị trễ và bị kéo
    thấp xuống. Với bản đồ tĩnh thì cộng dồn là tốt (dày, phủ rộng); với vật
    động thì nó phá đúng thứ ta cần đo.
    """
    with _lock:
        if not _frames:
            return None
        return _frames[-1].copy()


def get_latest_world() -> Optional[tuple]:
    """Frame quét mới nhất + mốc thời gian: (frame (N,4) float32, scan_ts).

    KHÔNG tự gọi robot_frame ở đây. Hàm này chạy trong luồng SSE và luồng
    tracker; robot_frame.get_transform() lại lấy lock của sensors — mà
    sensors._on_lowstate giữ lock đó ở ~1000 Hz. Tranh chấp lock từ hai luồng
    đó làm callback DDS của LiDAR ngừng hẳn sau ~16-22 frame (backend báo
    connected=false trong khi LiDAR vẫn phát đủ 10 Hz).

    Caller tự gọi robot_frame.to_world() và dùng scan_ts để bỏ frame quá cũ.
    """
    with _lock:
        if not _frames:
            return None
        return _frames[-1].copy(), _latest_scan_ts


def get_frames_since(last_seq: int, max_frames: int = 8):
    """Các frame CHƯA XỬ LÝ kể từ last_seq, kèm seq mới nhất.

    Trả (danh_sách_frame, seq_mới) hoặc None nếu chưa có gì mới.

    Vì sao cần: MID360 quét KHÔNG lặp lại — mỗi frame chỉ là vài đường quét
    thưa, và mỗi lần lại khác chỗ. Đo trên robot này: một frame chỉ phủ 42% số
    ô mà 15 frame liên tiếp nhìn thấy. Bản đồ chỉ ăn frame mới nhất nên bỏ sót
    hơn nửa những gì LiDAR thật sự quét được.

    Trả [(frame, scan_ts), ...] — TỪNG frame kèm mốc thời gian riêng, không gộp
    sẵn: caller phải quay MỖI frame bằng pose đúng lúc nó được quét. Gộp trước
    rồi quay một lần là quay lại đúng lỗi "cộng dồn trong frame cảm biến" làm
    nhoè khi robot di chuyển.
    """
    with _lock:
        if _frame_seq <= last_seq or not _frames:
            return None
        # Số frame thật sự mới, chặn theo cả độ sâu ring buffer lẫn max_frames.
        n_new = min(_frame_seq - last_seq, len(_frames), max_frames)
        fr = [f.copy() for f in list(_frames)[-n_new:]]
        ts = list(_frame_ts)[-n_new:]
        return list(zip(fr, ts)), _frame_seq


def get_status() -> dict:
    """Return connection status."""
    # Mất frame mà cáp đã đổi interface thì nói rõ lý do — nếu không, triệu
    # chứng "LiDAR chết" trông y hệt lỗi phần cứng và rất mất công truy.
    drift_msg = None
    try:
        from . import dds as _dds
        drifted, msg = _dds.iface_drifted()
        if drifted:
            drift_msg = msg
    except Exception:
        pass
    with _lock:
        return {
            "connected": _connected and (time.time() - _latest_ts) < 2.0,
            "iface_drift": drift_msg,
            "point_count": _point_count,
            "accum_frames": len(_frames),
            "accum_max": ACCUM_FRAMES,
            "voxel_m": VOXEL_M,
            "queue_depth": QUEUE_DEPTH,
            "ts": _latest_ts,
            "filter": {
                **_filter_stats,
                "processing_enabled": get_processing_enabled(),
                "range_min": RANGE_MIN,
                "range_max": RANGE_MAX,
                "ror_cell": ROR_CELL,
                "ror_min_pts": ROR_MIN_PTS,
                "centroid": VOXEL_CENTROID,
            },
        }
