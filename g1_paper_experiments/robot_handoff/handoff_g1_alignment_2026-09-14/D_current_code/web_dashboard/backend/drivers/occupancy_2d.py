"""
occupancy_2d.py — Bản đồ mặt bằng 2D tích luỹ từ LiDAR + odometry.

Khác occupancy_grid.py (3D voxel, robot-centric, dựng lại mỗi frame): module này
giữ MỘT bản đồ world-frame bền, cộng dồn quan sát qua thời gian. Robot đi tới đâu
bản đồ mở rộng tới đó — đúng nghĩa "floor plan" mà Map2D.jsx cần vẽ.

Vì sao tích luỹ được: robot publish pose qua rt/dog_odom (xem drivers/odometry.py
— KHÔNG phải rt/odom, topic đó không tồn tại trên G1 này), nên mỗi
frame LiDAR biết mình được quét từ đâu. Không có odometry thì mọi frame đều rơi về
gốc toạ độ và bản đồ chỉ là ảnh chụp tức thời của một chỗ đứng.

Thuật toán — log-odds inverse sensor model, chuẩn của occupancy mapping:
    1. Chuyển cloud sang world frame (drivers/robot_frame.py).
    2. Lọc theo z: chỉ giữ lát ngang ở tầm thân robot. Điểm sàn phải bỏ, nếu không
       toàn bộ mặt sàn thành "tường"; điểm trần cũng bỏ.
    3. Mỗi điểm còn lại là một tia: ô cuối += HIT, các ô trên đường đi -= MISS.
    4. Ô nào log-odds > ngưỡng thì occupied, < -ngưỡng thì free, giữa là unknown.

Log-odds (chứ không phải cờ nhị phân) là điều làm bản đồ sạch: vật thoáng qua
(người đi ngang) chỉ ăn vài lần HIT rồi bị các frame sau ghi đè bằng MISS nên tự
mờ đi, còn tường bị quét trăm lần thì bám chắc. Đây là thứ mà occupancy_grid.py
không có — nó ghi đè trạng thái mỗi frame nên nhiễu một lần cũng thành vật cản.

Binary output (khớp parser trong useTrackedObstacles.js):
    [int32 width][int32 height][float32 resolution]
    [uint8 …] width*height, row-major, y tăng dần
        0 = unknown, 1 = free, 2 = occupied
Gốc ô (0,0) ở góc (-width/2, -height/2) tính theo ô — tức tâm mảng là gốc world.
Map2D.jsx giả định đúng quy ước này (nó lấy halfW = width/2).

Env vars:
    OCC2D_RESOLUTION   — cạnh ô, mét (default 0.05)
    OCC2D_SIZE_M       — cạnh bản đồ, mét (default 40 → 800×800 ô)
    OCC2D_Z_MIN/Z_MAX  — lát quét tính từ SÀN, mét (default 0.15 / 1.8)
    OCC2D_MAX_RANGE    — cự ly tối đa nhận điểm (default 15.0)
    OCC2D_SELF_FILTER_RADIUS — bán kính quanh cảm biến LOẠI điểm, mét (default 0.5)
    OCC2D_INTEGRATE_HZ — nhịp vòng gộp frame chạy nền, xem start() (default 8)
"""

import math
import os
import struct
import threading
import time
from typing import Optional, Tuple

import numpy as np

from drivers import livox_ros2, odometry, robot_frame

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
RESOLUTION: float = max(0.01, float(os.environ.get("OCC2D_RESOLUTION", "0.05")))
SIZE_M: float = max(4.0, float(os.environ.get("OCC2D_SIZE_M", "40.0")))
DIM: int = int(round(SIZE_M / RESOLUTION))

# Lát ngang tính từ mặt sàn. Ngưỡng dưới 0.15 m bỏ điểm sàn (và cả nhiễu lấm tấm
# ngay trên sàn) — để 0 thì cả mặt sàn thành tường đặc. Ngưỡng trên 1.8 m bỏ trần
# và đèn treo. Khoảng giữa là thứ robot thật sự đâm vào.
Z_MIN: float = float(os.environ.get("OCC2D_Z_MIN", "0.15"))
Z_MAX: float = float(os.environ.get("OCC2D_Z_MAX", "1.8"))

MAX_RANGE: float = max(1.0, float(os.environ.get("OCC2D_MAX_RANGE", "15.0")))

# (2026-08-21) Vật đang CẦM TRÊN TAY (thùng gắp bằng box_grip_ik) nằm trong
# đúng lát Z_MIN..Z_MAX và rất gần cảm biến — trước đây KHÔNG lọc gì theo cự
# ly GẦN (chỉ có MAX_RANGE ở trên là trần XA), nên điểm của thùng bị vẽ thành
# ô "occupied" ngay sát robot, path_planner._compute_path() đọc đúng ô robot
# đang đứng thấy bị chặn → báo nhầm "robot đang quá sát vật cản" dù chỉ là
# đang cầm đồ. 0.5 m rộng hơn hẳn obstacle_detection.py's MIN_DISTANCE (0.20m,
# lọc self-return thân/chân, dùng cho protective-stop THỜI GIAN THỰC, cố tình
# giữ hẹp) — an toàn hơn ở ĐÂY vì bản đồ này TÍCH LŨY nhiều frame theo thời
# gian: một vật cản thật ở gần vẫn được ghi nhận từ NHỮNG LẦN quét trước lúc
# robot còn đứng xa hơn, không "biến mất" chỉ vì một frame bị lọc.
SELF_FILTER_RADIUS_M: float = max(0.0, float(os.environ.get("OCC2D_SELF_FILTER_RADIUS", "0.5")))

# --- costmap phân lớp (inflation layer) ---
# Bán kính phình: ngoài khoảng này chi phí = 0.
#
# 0.6 m cho robot bán kính 0.3 m, tức vùng đệm 0.3 m ngoài thân. Hạ từ 1.0 m
# xuống vì ở 1.0 m vùng phình phủ quá rộng, che mất chi tiết bản đồ — đo trên
# bản đồ thật: 5647 ô phình ở 1.0 m so với 2046 ô ở 0.6 m.
#
# KHÔNG hạ thấp hơn 0.35: phải lớn hơn ROBOT_RADIUS_M (0.30) để vành 253
# inscribed không lấn hết vùng phình, và phải phủ CLEARANCE_M (0.25) mà
# path_planner dùng để giữ khoảng cách với tường — thấp hơn thì planner mất
# tín hiệu "gần tường" và đường đi men sát mép.
INFLATION_RADIUS_M: float = float(os.environ.get("OCC2D_INFLATION_RADIUS", "0.6"))
# Hệ số suy giảm mũ. Lớn = chi phí tụt nhanh khi rời vật cản.
INFLATION_WEIGHT: float = float(os.environ.get("OCC2D_INFLATION_WEIGHT", "4.0"))

# Log-odds. HIT mạnh hơn MISS để tường mảnh (chỉ trúng vài tia mỗi frame) không
# bị chính các tia đi qua ô bên cạnh xoá dần.
L_HIT: float = float(os.environ.get("OCC2D_L_HIT", "0.85"))
# Hạ 0.35 -> 0.25: tia đi XUYÊN trừ ít hơn nên vật mỏng sống sót.
#
# Đây là thứ thật sự xoá vật mỏng: một cạnh bàn dày 2 cm nằm trong ô 10 cm thì
# phần lớn tia đi lọt qua bên cạnh nó, mỗi tia trừ một lần, trong khi chỉ vài
# tia trúng vào cạnh. Với 0.35 thì 2 trúng + 2 xuyên = 1.00; với 0.25 thì thành
# 1.20 — đủ dư ngưỡng.
#
# KHÔNG hạ thấp hơn: MISS còn là cơ chế QUÊN. Quá nhỏ thì vật đã dọn đi vẫn
# hiện rất lâu, và người đi ngang để lại vệt kéo dài trên bản đồ.
L_MISS: float = float(os.environ.get("OCC2D_L_MISS", "0.25"))
# Trần/sàn cho log-odds: không kẹp thì ô bị quét 10 phút sẽ lên giá trị khổng lồ
# và không bao giờ quên được — vật đã dọn đi vẫn hiện mãi trên bản đồ.
L_CLAMP: float = float(os.environ.get("OCC2D_L_CLAMP", "6.0"))
# Ngưỡng thành "tường". Hạ 1.2 -> 0.8 để TRÚNG MỘT LẦN là đánh ngay (1×0.85 =
# 0.85 >= 0.8), thay vì phải trúng hai lần.
#
# Vì sao cần: LiDAR quét thưa nên vật mỏng / ở xiên chỉ trúng 1-2 tia mỗi frame,
# mà các tia sát bên lại XUYÊN qua chính ô đó và trừ 0.35 mỗi lần. Đo trên bản
# đồ thật ở ngưỡng 1.2: 251 ô đã trúng nhưng không được đánh, ô cao nhất đạt
# 1.15 — thiếu đúng 0.05.
#
#   trúng 1, xuyên 0 -> 0.85   ngưỡng 1.2: chưa | ngưỡng 0.8: ĐÁNH
#   trúng 2, xuyên 2 -> 1.00   ngưỡng 1.2: chưa | ngưỡng 0.8: ĐÁNH
#
# ĐÁNH ĐỔI: nhiễu một lần cũng thành tường. Chấp nhận được vì lớp lọc trước đó
# đã gánh phần lớn — driver bỏ điểm đơn độc (ô 0.15 m cần >= 3 điểm), nên một
# tia lạc đơn lẻ không tới được bản đồ.
L_OCC_THRESH: float = float(os.environ.get("OCC2D_L_OCC", "0.8"))
L_FREE_THRESH: float = float(os.environ.get("OCC2D_L_FREE", "-0.6"))

# Trần số tia raycast mỗi frame. Cloud tích luỹ ~30k điểm; cast hết bằng Python
# thì không kịp 10 Hz, mà cũng vô nghĩa vì nhiều tia trùng ô. Lấy mẫu đều.
# Trần cũ 12000 đặt hồi raycast còn chạy numpy (72 ms cho 12k tia). Cloud thật
# sau lọc là ~21k điểm, nên trần đó VỨT hơn 40% tia — đó chính là "bỏ sót vài
# điểm": vật cản mỏng chỉ trúng vài tia mỗi frame, bị lấy mẫu thưa là mất hẳn.
#
# Nhân C++ đo được: 12k→6.3 ms, 24k→11.0 ms, 40k→16.7 ms, 60k→22.8 ms.
#
# Chọn 24000: cloud 1 frame sau lọc là ~13-21k điểm nên trần này phủ TRỌN mà
# không phải lấy mẫu thưa — hết hẳn chuyện vật cản mỏng bị bỏ sót. Thử 48000
# thì nhịp tụt từ 12.5 xuống 6.7 Hz mà chẳng phủ thêm gì (số tia thực đã dưới
# trần), nên đó là trần thừa chứ không phải trần tốt hơn.
MAX_RAYS: int = int(os.environ.get("OCC2D_MAX_RAYS", "24000"))

# Cạnh tối đa của grid GỬI QUA SSE. Bản đồ đầy đủ 800×800 là 640 KB, base64 lên
# ~853 KB; đẩy 5 lần/giây thì chiếm 4 MB/s và làm nghẹn luôn stream cảm biến
# đang dùng chung kết nối. Nên bản gửi đi được cắt quanh vùng đã quét rồi giảm
# mẫu — 400×400 ≈ 213 KB base64, và lúc mới khởi động (đã quét ~10 m) chỉ vài
# chục KB. Bản đồ nội bộ vẫn giữ nguyên độ phân giải đầy đủ.
WIRE_MAX_DIM: int = int(os.environ.get("OCC2D_WIRE_MAX_DIM", "400"))

# Đệm thêm quanh vùng đã quét để tường ngoài cùng không dính sát biên canvas.
WIRE_MARGIN_CELLS: int = 8

# Nhịp gộp frame LiDAR vào bản đồ — CHẠY NỀN RIÊNG (xem start()), không còn phụ
# thuộc ai đang gọi get_grid_wire()/get_costmap_wire(). 8Hz khớp mức đã đo
# (integrate_frame() ~51-100ms/lần, xem comment integrate_frame()).
INTEGRATE_HZ: float = max(0.5, float(os.environ.get("OCC2D_INTEGRATE_HZ", "8")))

_lock = threading.Lock()

# log-odds float32 — mảng chính. 800×800 = 2.5 MB, thoải mái.
_logodds = np.zeros((DIM, DIM), dtype=np.float32)

_last_seq: int = -1
_last_update: float = 0.0
_update_count: int = 0
_map_version: int = 0
_integrate_ms: float = 0.0
_last_pose: Optional[Tuple[float, float, float]] = None

# Cache payload đóng gói — chỉ dựng lại khi bản đồ đổi.
_cache_version: int = -1
_cache_bytes: Optional[bytes] = None

# Cache riêng cho bản gửi SSE: cắt + giảm mẫu tốn kém hơn _pack() nên không thể
# dựng lại mỗi vòng SSE, mà cũng không dùng chung cache với /occupancy2d được
# (hai định dạng khác kích thước).
_wire_version: int = -1
_wire_bytes: Optional[bytes] = None

_integrate_run: bool = False
_integrate_thread: Optional[threading.Thread] = None


def _world_to_cell(wx: np.ndarray, wy: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """World mét → chỉ số ô. Gốc world nằm ở TÂM mảng (khớp Map2D.jsx)."""
    half = DIM // 2
    ix = np.floor(wx / RESOLUTION).astype(np.int32) + half
    iy = np.floor(wy / RESOLUTION).astype(np.int32) + half
    return ix, iy


def _raycast_free(ix0: int, iy0: int, ix1: np.ndarray, iy1: np.ndarray) -> np.ndarray:
    """Ô trống dọc các tia từ (ix0,iy0) tới từng (ix1,iy1), KHÔNG gồm ô cuối.

    Bresenham vector hoá: thay vì vòng lặp Python cho từng tia (12k tia × ~100 ô
    = 1.2M vòng, đủ để tụt xuống 2 Hz), ta tham số hoá mọi tia theo cùng một biến
    t ∈ [0,1] rồi lấy mẫu đồng thời bằng numpy. Mỗi tia được lấy mẫu theo số ô
    dài nhất của nó nên không bỏ sót ô nào ở giữa.

    Trả mảng phẳng chỉ số ô (đã kẹp trong biên).
    """
    if len(ix1) == 0:
        return np.empty(0, dtype=np.int64)

    dx = ix1 - ix0
    dy = iy1 - iy0
    steps = np.maximum(np.abs(dx), np.abs(dy))
    n_max = int(steps.max()) if len(steps) else 0
    if n_max <= 1:
        return np.empty(0, dtype=np.int64)

    # t chạy trên trục dài nhất của toàn bộ lô; tia ngắn hơn sẽ lặp lại ô cuối,
    # nhưng ta cắt bỏ phần vượt bằng mask nên không sai.
    t = np.arange(1, n_max, dtype=np.float32) / steps[:, None].astype(np.float32)
    valid = t < 1.0  # (n_rays, n_max-1) — bỏ phần chạy quá ô cuối

    xs = np.rint(ix0 + dx[:, None] * t).astype(np.int32)
    ys = np.rint(iy0 + dy[:, None] * t).astype(np.int32)

    inside = valid & (xs >= 0) & (xs < DIM) & (ys >= 0) & (ys < DIM)
    return (ys[inside].astype(np.int64) * DIM + xs[inside].astype(np.int64))


def integrate_frame() -> bool:
    """Gộp frame LiDAR mới nhất vào bản đồ. Trả True nếu bản đồ có đổi.

    Bỏ qua (trả False) khi: chưa có cloud, chưa có odometry, hoặc frame này đã
    gộp rồi. Không có odometry thì KHÔNG gộp — dồn mọi frame về gốc toạ độ sẽ
    tạo ra bản đồ rác chồng chéo, thà để trống còn hơn.
    """
    global _last_seq, _last_update, _update_count, _map_version
    global _integrate_ms, _last_pose

    # Không đọc _frame_seq ở đây nữa: get_frames_since() vừa kiểm tra "có gì
    # mới không" vừa trả seq mới trong CÙNG một lần giữ khoá của livox, nên
    # không có khe hở giữa lúc kiểm tra và lúc lấy dữ liệu.
    t0 = time.perf_counter()

    # --- sensor frame → world, dùng pose CHỤP ĐÚNG LÚC QUÉT ---
    #
    # Trước đây: get_pointcloud_points() (gộp 5 frame trong FRAME CẢM BIẾN) rồi
    # to_world() bằng pose HIỆN TẠI. Hai lỗi chồng nhau khi robot xoay:
    #   1. 5 frame quét ở 5 hướng khác nhau nhưng bị quay bằng CÙNG một pose,
    #      nên 4 frame cũ nằm sai hướng -> tường bị bôi thành hình quạt.
    #   2. Ngay cả frame mới nhất cũng lệch, vì pose đọc muộn hơn lúc quét
    #      ~267 ms. Xoay 0.3 rad/s -> vật ở 3 m lệch 0.24 m.
    # Đó chính là "map bị vẽ lại và đè lên" mỗi lần robot quay.
    #
    # Giờ mỗi frame mang pose riêng của nó, nên đưa về world là đúng chỗ.
    #
    # GỘP NHIỀU FRAME — nhưng gộp SAU khi đã về world, không phải trước:
    # MID360 quét không lặp lại, đo trên robot này một frame chỉ phủ 42% số ô
    # mà 15 frame liên tiếp nhìn thấy. Chỉ ăn frame mới nhất thì bỏ sót hơn nửa
    # những gì LiDAR thật sự quét được — đúng triệu chứng "bỏ sót nhiều".
    #
    # Mỗi frame quay bằng pose của CHÍNH NÓ rồi mới gộp. Gộp trước rồi quay một
    # lần là quay lại lỗi cũ: 5 frame quét ở 5 hướng khác nhau bị áp cùng một
    # pose, tường bôi thành hình quạt khi robot xoay.
    batch = livox_ros2.get_frames_since(_last_seq)
    if not batch:
        return False
    frames, seq = batch

    worlds = []
    sensor_origin = None
    pose_used = None
    for fr, _ts in frames:
        if fr is None or len(fr) == 0:
            continue
        w_, org_, pose_ = robot_frame.to_world(fr[:, :3])
        if w_ is None or len(w_) == 0:
            continue
        worlds.append(w_)
        # Gốc tia lấy theo frame MỚI NHẤT: các frame trong lô cách nhau ~0.1 s
        # nên gốc gần như trùng, và ray-cast từ một gốc là đủ đúng.
        sensor_origin, pose_used = org_, pose_

    if not worlds or pose_used is None:
        return False
    world = worlds[0] if len(worlds) == 1 else np.vstack(worlds)

    # Accumulated maps require a translated odometry pose. The IMU-only
    # fallback has no valid x/y and would permanently write rays at (0, 0).
    if not pose_used.get("odom_ok"):
        return False

    pose = (pose_used["x"], pose_used["y"], pose_used["yaw"])
    # Gốc tia là hình chiếu của cảm biến xuống mặt phẳng — dùng chính toạ độ
    # cảm biến (không phải tâm robot) để tia đi đúng hướng đã quét.
    ox, oy = float(sensor_origin[0]), float(sensor_origin[1])

    # --- lọc lát z (so với SÀN, không phải so với cảm biến) ---
    z = world[:, 2]
    keep = (z >= Z_MIN) & (z <= Z_MAX)

    # --- lọc cự ly trên mặt phẳng (xa: MAX_RANGE, gần: SELF_FILTER_RADIUS_M) ---
    dx = world[:, 0] - ox
    dy = world[:, 1] - oy
    dist_sq = dx * dx + dy * dy
    keep &= (dist_sq <= MAX_RANGE * MAX_RANGE) & (dist_sq >= SELF_FILTER_RADIUS_M * SELF_FILTER_RADIUS_M)

    hits = world[keep]
    if len(hits) == 0:
        return False

    ix, iy = _world_to_cell(hits[:, 0], hits[:, 1])
    in_bounds = (ix >= 0) & (ix < DIM) & (iy >= 0) & (iy < DIM)
    ix, iy = ix[in_bounds], iy[in_bounds]
    if len(ix) == 0:
        return False

    # Gộp tia trùng ô: nhiều điểm cùng rơi vào một ô 5 cm thì cast một lần là đủ.
    flat_hits = iy.astype(np.int64) * DIM + ix.astype(np.int64)
    flat_hits = np.unique(flat_hits)
    hy = (flat_hits // DIM).astype(np.int32)
    hx = (flat_hits % DIM).astype(np.int32)

    # Lấy mẫu đều nếu quá nhiều tia — giữ phân bố không gian.
    if len(hx) > MAX_RAYS:
        step = -(-len(hx) // MAX_RAYS)
        hx_ray, hy_ray = hx[::step], hy[::step]
    else:
        hx_ray, hy_ray = hx, hy

    ox_i, oy_i = _world_to_cell(np.array([ox]), np.array([oy]))
    ox_i = int(np.clip(ox_i[0], 0, DIM - 1))
    oy_i = int(np.clip(oy_i[0], 0, DIM - 1))

    # --- gộp vào lưới: nhân C++ nếu có, numpy nếu không -------------------
    #
    # Đường C++ (occ2d_integrate) đi Bresenham và ghi log-odds TRỰC TIẾP trong
    # lúc đi: không mảng trung gian, không np.add.at. Bản numpy phải dựng ma
    # trận (n_rays × n_max) ≈ 40 MB mỗi frame rồi mới scatter, và np.add.at là
    # đường chậm có chủ ý của numpy (không vector hoá được vì phải cộng dồn
    # đúng khi chỉ số lặp).
    #
    # Đo trước khi bật: integrate_ms = 162.8, tổng vòng 282 ms → 3.5 Hz.
    from native import occ2d_native

    used_native = False
    with _lock:
        if occ2d_native.available():
            used_native = occ2d_native.integrate(
                _logodds, ox_i, oy_i,
                hx_ray, hy_ray, flat_hits,
                L_HIT, L_MISS, L_CLAMP,
            )

        if not used_native:
            free_flat = _raycast_free(ox_i, oy_i, hx_ray, hy_ray)
            # Ô chứa chính cảm biến: raycast bắt đầu từ t=1 nên bỏ qua ô gốc,
            # để lại lỗ "unknown" ngay dưới chân robot. Robot đứng đó thì trống.
            origin_flat = np.array([oy_i * DIM + ox_i], dtype=np.int64)
            free_flat = (np.concatenate([free_flat, origin_flat])
                         if len(free_flat) else origin_flat)

            flat = _logodds.reshape(-1)
            # MISS trước, HIT sau: ô vừa là đích của tia này lại nằm giữa tia
            # khác thì kết quả cuối phải là occupied, không thì tường tự xoá.
            if len(free_flat):
                np.subtract.at(flat, free_flat, L_MISS)
            np.add.at(flat, flat_hits, L_HIT)
            np.clip(_logodds, -L_CLAMP, L_CLAMP, out=_logodds)

        _last_seq = seq
        _last_update = time.time()
        _update_count += 1
        _map_version += 1
        _last_pose = pose
        _integrate_ms = (time.perf_counter() - t0) * 1000.0

    return True


def _integrate_loop():
    period = 1.0 / INTEGRATE_HZ
    while _integrate_run:
        t0 = time.monotonic()
        try:
            integrate_frame()
        except Exception as e:
            print(f"[occ2d] integrate lỗi: {type(e).__name__}: {e}")
        time.sleep(max(0.005, period - (time.monotonic() - t0)))


def start():
    """Start fixed-rate background integration independent of map readers."""
    global _integrate_run, _integrate_thread
    if _integrate_thread is not None:
        return
    _integrate_run = True
    _integrate_thread = threading.Thread(
        target=_integrate_loop, name="occ2d_integrate", daemon=True,
    )
    _integrate_thread.start()


def stop():
    global _integrate_run, _integrate_thread
    _integrate_run = False
    if _integrate_thread is not None:
        _integrate_thread.join(timeout=2.0)
        _integrate_thread = None


def _pack() -> bytes:
    """log-odds → uint8 grid + header. Gọi trong _lock."""
    grid = np.zeros((DIM, DIM), dtype=np.uint8)
    grid[_logodds <= L_FREE_THRESH] = 1
    grid[_logodds >= L_OCC_THRESH] = 2
    header = struct.pack("<iif", DIM, DIM, RESOLUTION)
    return header + grid.tobytes()


def get_grid_binary(integrate: bool = False) -> Optional[bytes]:
    """Bản đồ 2D dạng binary. Cache theo _map_version.

    integrate=False mặc định: vòng nền start() đã tự gộp frame đều đặn, gọi ở
    đây thêm chỉ tổ tranh _lock với nó. Chỉ bật lại nếu có chỗ gọi hàm này mà
    vòng nền chưa start() (ví dụ test/script độc lập).
    """
    global _cache_version, _cache_bytes

    if integrate:
        integrate_frame()

    with _lock:
        if _map_version == 0:
            return None
        if _cache_version == _map_version and _cache_bytes is not None:
            return _cache_bytes
        data = _pack()
        _cache_version = _map_version
        _cache_bytes = data
        return data


def _known_half_extent() -> int:
    """Nửa cạnh (theo ô) của hình vuông tâm-gốc chứa hết vùng đã quét.

    Gọi trong _lock. Trả 0 nếu chưa quét được gì.

    Phải là hình VUÔNG ĐỐI XỨNG quanh tâm mảng, không phải bbox chặt: Map2D.jsx
    quy ước gốc world nằm ở tâm mảng (halfW = width/2), nên cắt lệch tâm sẽ làm
    cả bản đồ trôi khỏi vị trí thật.
    """
    known = _logodds != 0.0
    if not known.any():
        return 0
    rows = np.flatnonzero(known.any(axis=1))
    cols = np.flatnonzero(known.any(axis=0))
    half = DIM // 2
    return int(max(
        abs(int(rows[0]) - half), abs(int(rows[-1]) + 1 - half),
        abs(int(cols[0]) - half), abs(int(cols[-1]) + 1 - half),
    ))


def _pack_wire() -> Optional[bytes]:
    """Bản đồ đã cắt + giảm mẫu cho SSE. Gọi trong _lock.

    Hai bước, đều để giảm băng thông mà không phá quy ước gốc-ở-tâm:
      1. Cắt hình vuông đối xứng quanh tâm, vừa đủ chứa vùng đã quét (+ đệm).
         Lúc mới bật, robot chỉ thấy ~10 m nên payload chỉ vài chục KB thay vì
         640 KB của toàn bộ 40 m.
      2. Nếu vẫn quá WIRE_MAX_DIM thì gộp k×k ô thành một. Ô gộp là OCCUPIED nếu
         có bất kỳ ô con occupied — với bản đồ tránh vật cản, thà dày hơn thật
         một ô còn hơn để lọt một khe tường.
    """
    h = _known_half_extent()
    if h == 0:
        return None

    half = DIM // 2
    h = min(half, h + WIRE_MARGIN_CELLS)

    # Chọn hệ số gộp k rồi làm tròn h lên cho chia hết — nếu không, phần dư sẽ
    # bị cắt lệch một bên và bản đồ lệch nửa ô mỗi lần kích thước đổi.
    k = max(1, -(-2 * h // WIRE_MAX_DIM))
    out_dim = -(-2 * h // k)
    if out_dim % 2:
        out_dim += 1
    h = out_dim * k // 2
    if h > half:
        h = half
        out_dim = (2 * h) // k
        if out_dim % 2:
            out_dim -= 1
        h = out_dim * k // 2
    if out_dim <= 0 or h <= 0:
        return None

    sub = _logodds[half - h:half + h, half - h:half + h]

    if k == 1:
        occ = sub >= L_OCC_THRESH
        free = sub <= L_FREE_THRESH
    else:
        blocks = sub.reshape(out_dim, k, out_dim, k)
        occ = (blocks >= L_OCC_THRESH).any(axis=(1, 3))
        free = (blocks <= L_FREE_THRESH).any(axis=(1, 3))

    grid = np.zeros((out_dim, out_dim), dtype=np.uint8)
    grid[free] = 1
    grid[occ] = 2  # sau free: occupied luôn thắng

    header = struct.pack("<iif", out_dim, out_dim, RESOLUTION * k)
    return header + grid.tobytes()


def get_grid_wire(integrate: bool = False) -> Optional[bytes]:
    """Bản đồ 2D cho SSE — đã cắt/giảm mẫu, cache theo _map_version.

    Cùng định dạng với get_grid_binary() (Map2D.jsx đọc width/height/resolution
    từ header nên không cần biết bản đồ đã bị giảm mẫu hay chưa).

    integrate=False mặc định — xem get_grid_binary(). ĐÂY CHÍNH LÀ CHỖ TRƯỚC
    ĐÂY GÂY "cập nhật không đều": mỗi subscriber SSE tự gọi hàm này theo nhịp
    RIÊNG của nó và chỉ gộp frame khi _map_version (đọc TRƯỚC lúc gọi) đã khác
    lần gửi trước — mà thứ duy nhất từng làm _map_version đổi lại chính là gọi
    hàm này (hoặc get_costmap_wire() từ layer costmap, nhịp khác hẳn). Một
    subscriber solo thì tự bế tắc (không ai đổi version giùm nên không bao giờ
    gọi lại); nhiều subscriber/nguồn thì thành cuộc đua canh giờ lẫn nhau — vừa
    ngắt quãng vừa không đều. Giờ start() lo gộp frame đều đặn, hàm này chỉ ĐỌC.
    """
    global _wire_version, _wire_bytes

    if integrate:
        integrate_frame()

    with _lock:
        if _map_version == 0:
            return None
        if _wire_version == _map_version and _wire_bytes is not None:
            return _wire_bytes
        data = _pack_wire()
        if data is None:
            return None
        _wire_version = _map_version
        _wire_bytes = data
        return data


def get_costmap_wire(integrate: bool = False) -> Optional[bytes]:
    """Costmap phân lớp cho SSE/HTTP — cùng header với get_grid_wire().

    [int32 w][int32 h][float32 res][uint8 cost …]  với quy ước ROS costmap_2d:
        254 lethal · 253 inscribed · 1-252 vùng phình · 0 free · 255 unknown

    Dựng từ lưới ĐÃ CẮT/GIẢM MẪU (wire) chứ không phải lưới đầy đủ 800×800: đây
    là dữ liệu để VẼ, và bán kính phình được quy đổi theo độ phân giải của lưới
    wire nên hình dạng vùng phình vẫn đúng trên thực địa.
    """
    from native import occ2d_native
    if not occ2d_native.available():
        return None

    data = get_grid_wire(integrate=integrate)
    if data is None:
        return None

    w, h, res = struct.unpack("<iif", data[:12])
    grid = np.frombuffer(data[12:], dtype=np.uint8).reshape(h, w)

    # Bán kính tính bằng MÉT rồi mới đổi sang ô của lưới wire — lưới này bị
    # coarsen khi vùng quét rộng ra, dùng số ô cứng thì vùng phình co giãn sai.
    from drivers import path_planner as _pp
    r_insc = max(1, int(round(_pp.ROBOT_RADIUS_M / res)))
    r_infl = max(r_insc + 1, int(round(INFLATION_RADIUS_M / res)))

    cm = occ2d_native.costmap(grid, r_insc, r_infl, INFLATION_WEIGHT, True)
    if cm is None:
        return None
    return data[:12] + cm.tobytes()


def set_z_range(z_min: Optional[float] = None,
                z_max: Optional[float] = None,
                self_filter_radius_m: Optional[float] = None,
                reset_map: bool = False) -> dict:
    """Chỉnh lát độ cao lấy điểm (mét, so với MẶT SÀN) + bán kính loại điểm
    quanh cảm biến (self_filter_radius_m, xem docstring SELF_FILTER_RADIUS_M
    — vật đang cầm trên tay nằm trong bán kính này bị loại khỏi bản đồ, tránh
    báo nhầm "robot đang quá sát vật cản").

    Đo trên robot này: mặt sàn nằm đúng world z = 0 (origin z 1.247 = đúng
    LIDAR_HEIGHT_M), nên ngưỡng world z và ngưỡng so-sàn trùng nhau.

    reset_map=True xoá bản đồ đang có. Nên dùng khi NỚI ngưỡng (z rộng ra HOẶC
    self_filter_radius_m THU HẸP lại): log-odds đã tích luỹ không tự quên
    những gì lát cũ nhìn thấy, nên vùng mới nới ra sẽ trống rỗng một lúc lâu
    trong khi phần cũ vẫn hiện — nhìn như ngưỡng mới không ăn thua. Thu HẸP z
    hoặc NỚI RỘNG self_filter_radius_m (bớt điểm hơn) thì không cần xoá, vật
    cũ tự mờ dần.
    """
    global Z_MIN, Z_MAX, SELF_FILTER_RADIUS_M
    new_min = Z_MIN if z_min is None else float(z_min)
    new_max = Z_MAX if z_max is None else float(z_max)
    new_radius = SELF_FILTER_RADIUS_M if self_filter_radius_m is None else float(self_filter_radius_m)

    # Chặn khoảng rỗng/đảo ngược: để lọt thì keep-mask luôn rỗng và bản đồ
    # đứng im mà không báo lỗi gì — rất khó đoán nguyên nhân.
    if new_max - new_min < 0.05:
        return {"ok": False,
                "error": f"z_max phải lớn hơn z_min ít nhất 0.05 m "
                         f"(nhận {new_min:.2f}..{new_max:.2f})"}
    # Sàn ở z=0; lấy điểm dưới sàn là lấy nhiễu phản xạ, và trên 3 m thì đã là
    # trần/đèn, robot không đâm vào.
    if new_min < -0.5 or new_max > 3.0:
        return {"ok": False,
                "error": "giới hạn hợp lệ: -0.5 .. 3.0 m so với sàn"}
    # Trần 2m — rộng hơn nữa là tự che luôn cả vật cản thật gần robot, phản
    # tác dụng an toàn (xem docstring SELF_FILTER_RADIUS_M).
    if new_radius < 0 or new_radius > 2.0:
        return {"ok": False, "error": "self_filter_radius_m hợp lệ: 0 .. 2.0 m"}

    with _lock:
        Z_MIN, Z_MAX = new_min, new_max
        SELF_FILTER_RADIUS_M = new_radius
    if reset_map:
        reset()
    return {"ok": True, "z_min": Z_MIN, "z_max": Z_MAX,
            "self_filter_radius_m": SELF_FILTER_RADIUS_M, "map_reset": reset_map}


def set_tuning(l_occ: Optional[float] = None,
               l_miss: Optional[float] = None,
               l_hit: Optional[float] = None,
               inflation_radius_m: Optional[float] = None,
               inflation_weight: Optional[float] = None,
               reset_map: bool = False) -> dict:
    """Chỉnh ngưỡng đánh tường + tham số inflation lúc đang chạy.

    Trước đây chỉ đổi được qua biến môi trường rồi khởi động lại backend — mất
    luôn bản đồ đang quét, nên không ai dò tham số kiểu đó.

    reset_map=True khi SIẾT ngưỡng: log-odds đã tích luỹ không tự hạ xuống, nên
    tường cũ vẫn hiện dù ngưỡng mới đã cao hơn. Nới ngưỡng thì không cần xoá.
    """
    global L_OCC_THRESH, L_MISS, L_HIT, INFLATION_RADIUS_M, INFLATION_WEIGHT
    global _cache_version, _wire_version

    new_occ = L_OCC_THRESH if l_occ is None else float(l_occ)
    new_miss = L_MISS if l_miss is None else float(l_miss)
    new_hit = L_HIT if l_hit is None else float(l_hit)
    new_ir = INFLATION_RADIUS_M if inflation_radius_m is None else float(inflation_radius_m)
    new_iw = INFLATION_WEIGHT if inflation_weight is None else float(inflation_weight)

    # HIT phải > 0 và ngưỡng occupied phải trong tầm đạt được, nếu không sẽ
    # KHÔNG BAO GIỜ có ô nào thành tường mà chẳng có lỗi nào báo ra.
    if not (0.05 <= new_hit <= 3.0):
        return {"ok": False, "error": "l_hit phải trong 0.05 .. 3.0"}
    if not (0.0 <= new_miss <= 3.0):
        return {"ok": False, "error": "l_miss phải trong 0.0 .. 3.0"}
    if not (0.05 <= new_occ <= L_CLAMP):
        return {"ok": False, "error": f"l_occ phải trong 0.05 .. {L_CLAMP}"}
    if new_occ > new_hit * 8:
        return {"ok": False,
                "error": f"l_occ={new_occ} quá cao so với l_hit={new_hit}: cần "
                         f"{int(new_occ / new_hit + 0.999)} lần trúng liên tiếp "
                         f"mới thành tường"}
    # Sàn phải LỚN HƠN bán kính robot, không phải một số cứng: nhỏ hơn thì vành
    # 253 (inscribed) lấn hết vùng phình và costmap mất luôn dải chuyển tiếp —
    # planner không còn tín hiệu "đang gần tường" nên đường đi men sát mép.
    from drivers import path_planner as _pp
    ir_min = round(_pp.ROBOT_RADIUS_M + 0.05, 2)
    if not (ir_min <= new_ir <= 4.0):
        return {"ok": False,
                "error": f"inflation_radius phải trong {ir_min} .. 4.0 m "
                         f"(phải lớn hơn bán kính robot {_pp.ROBOT_RADIUS_M} m)"}
    if not (0.5 <= new_iw <= 20.0):
        return {"ok": False, "error": "inflation_weight phải trong 0.5 .. 20.0"}

    with _lock:
        L_OCC_THRESH, L_MISS, L_HIT = new_occ, new_miss, new_hit
        INFLATION_RADIUS_M, INFLATION_WEIGHT = new_ir, new_iw
        # Vô hiệu cache: ngưỡng đổi thì cách PHÂN LOẠI ô đổi theo, nhưng
        # _logodds không đổi nên _map_version cũng không tăng — cache cũ sẽ
        # được trả về và trông như chỉnh không có tác dụng.
        _cache_version = -1
        _wire_version = -1
    if reset_map:
        reset()
    return {"ok": True, **get_tuning(), "map_reset": reset_map}


def get_tuning() -> dict:
    """Tham số đang áp dụng + số lần trúng cần thiết (để UI khỏi tự tính)."""
    import math as _m
    return {
        "l_hit": L_HIT,
        "l_miss": L_MISS,
        "l_occ": L_OCC_THRESH,
        "l_free": L_FREE_THRESH,
        "l_clamp": L_CLAMP,
        "inflation_radius_m": INFLATION_RADIUS_M,
        "inflation_weight": INFLATION_WEIGHT,
        "hits_needed": int(_m.ceil(L_OCC_THRESH / L_HIT)) if L_HIT > 0 else 0,
        "misses_to_free": int(_m.ceil(abs(L_FREE_THRESH) / L_MISS)) if L_MISS > 0 else 0,
    }


def get_histogram() -> dict:
    """Phân bố log-odds — để biết ô nào "thấy rồi mà chưa được đánh".

    Lưới phân loại chỉ có 3 trạng thái nên KHÔNG phân biệt được "chưa quét bao
    giờ" với "đã trúng vài lần nhưng chưa đủ ngưỡng". Hai thứ đó cùng hiện là
    unknown, mà nguyên nhân và cách xử lý khác hẳn nhau.
    """
    with _lock:
        g = _logodds
        total = g.size
        never = int(np.count_nonzero(g == 0.0))
        occ = int(np.count_nonzero(g >= L_OCC_THRESH))
        free = int(np.count_nonzero(g <= L_FREE_THRESH))
        # Vùng xám: đã có quan sát nhưng chưa nghiêng về bên nào.
        gray = total - never - occ - free
        # Trong vùng xám, phần đang NGHIÊNG VỀ occupied (dương) là những ô sắp
        # thành tường — chỉ thiếu vài lần trúng nữa.
        pending = int(np.count_nonzero((g > 0.0) & (g < L_OCC_THRESH)))
        # Ô dương cao nhất chưa thành tường: cho biết còn thiếu bao nhiêu.
        sub = g[(g > 0.0) & (g < L_OCC_THRESH)]
        return {
            "total_cells": total,
            "never_seen": never,
            "occupied": occ,
            "free": free,
            "gray": gray,
            "pending_occupied": pending,
            "pending_max_logodds": round(float(sub.max()), 3) if sub.size else 0.0,
            "hits_needed_clean": int(np.ceil(L_OCC_THRESH / L_HIT)),
            "l_hit": L_HIT,
            "l_miss": L_MISS,
            "l_occ_thresh": L_OCC_THRESH,
            "l_free_thresh": L_FREE_THRESH,
        }


def get_map_version() -> int:
    """Phiên bản bản đồ hiện tại — không integrate, không đóng gói."""
    with _lock:
        return _map_version


# ---------------------------------------------------------------------------
# Truy cập cho phần tìm đường
# ---------------------------------------------------------------------------
#
# path_planner cần lưới ĐẦY ĐỦ ĐỘ PHÂN GIẢI (0.05 m), không phải bản _pack_wire()
# gửi qua SSE — bản đó bị gộp ô để tiết kiệm băng thông nên khe cửa hẹp có thể
# biến mất, mà đường đi thì phải tính trên hình học thật.


def get_class_grid() -> Optional[np.ndarray]:
    """Lưới phân loại uint8 (0 unknown / 1 free / 2 occupied), KHÔNG header.

    Trả bản sao nên gọi xong dùng thoải mái ngoài lock. None nếu chưa có bản đồ.
    """
    with _lock:
        if _map_version == 0:
            return None
        grid = np.zeros((DIM, DIM), dtype=np.uint8)
        grid[_logodds <= L_FREE_THRESH] = 1
        grid[_logodds >= L_OCC_THRESH] = 2
        return grid


def world_to_cell_xy(wx: float, wy: float) -> Tuple[int, int]:
    """Một điểm world (mét) → (ix, iy). Không kẹp biên, có thể ra ngoài lưới."""
    half = DIM // 2
    return int(math.floor(wx / RESOLUTION)) + half, int(math.floor(wy / RESOLUTION)) + half


def cell_to_world_xy(ix: int, iy: int) -> Tuple[float, float]:
    """(ix, iy) → TÂM ô trong world (mét).

    Lấy tâm ô (+0.5) chứ không phải góc: waypoint là chỗ robot phải đi qua, lệch
    nửa ô về một phía làm đường bám sát tường hơn tính toán.
    """
    half = DIM // 2
    return (ix - half + 0.5) * RESOLUTION, (iy - half + 0.5) * RESOLUTION


def reset():
    """Xoá sạch bản đồ. Dùng khi odometry nhảy (robot bị bê đi) hoặc user bấm reset."""
    global _last_seq, _update_count, _map_version, _cache_version, _cache_bytes
    global _wire_version, _wire_bytes, _last_pose
    with _lock:
        _logodds.fill(0.0)
        _last_seq = -1
        _update_count = 0
        _map_version += 1  # tăng để client biết phải tải lại
        _cache_version = -1
        _cache_bytes = None
        _wire_version = -1
        _wire_bytes = None
        _last_pose = None


def get_status() -> dict:
    with _lock:
        occ = int(np.count_nonzero(_logodds >= L_OCC_THRESH))
        free = int(np.count_nonzero(_logodds <= L_FREE_THRESH))
        pose = _last_pose
        return {
            "resolution": RESOLUTION,
            "width": DIM,
            "height": DIM,
            "size_m": round(DIM * RESOLUTION, 2),
            "z_min": Z_MIN,
            "z_max": Z_MAX,
            "max_range": MAX_RANGE,
            "self_filter_radius_m": SELF_FILTER_RADIUS_M,
            "occupied_cells": occ,
            "free_cells": free,
            "explored_m2": round((occ + free) * RESOLUTION * RESOLUTION, 2),
            "updates": _update_count,
            "version": _map_version,
            "last_update": _last_update,
            "integrate_ms": round(_integrate_ms, 1),
            "odom_ok": pose is not None,
            "pose": (
                {"x": round(pose[0], 3), "y": round(pose[1], 3),
                 "yaw_deg": round(math.degrees(pose[2]), 1)}
                if pose else None
            ),
        }
