"""
path_planner.py — Chọn một điểm trên bản đồ 2D, tính đường đi tới đó.

Chạy A* trên chính lưới occupancy mà occupancy_2d.py đang dựng, ở ĐỘ PHÂN GIẢI
ĐẦY ĐỦ (0.05 m/ô) — không dùng bản đã gộp ô gửi qua SSE, vì bản đó có thể làm
biến mất khe cửa hẹp và đường đi phải tính trên hình học thật.

Nhân tính toán là C++ (native/occ2d_core.cpp) gọi qua ctypes: A* trên lưới
800×800 mất ~20 ms, đủ nhanh để bấm chuột là có đường ngay. Nếu .so không dựng
được (máy khác, thiếu g++) thì tự rơi về bản Python heapq ở dưới — chậm hơn
nhiều nhưng vẫn ra đúng đường, không làm sập route.

Ba tham số quyết định hình dạng đường, đều tính theo BÁN KÍNH ROBOT thật:

    ROBOT_RADIUS_M   — G1 rộng ~0.45 m, lấy nửa + đệm. Vật cản phình ra đúng
                       chừng này nên tâm robot đi trên đường là thân không quệt.
    CLEARANCE_M      — khoảng cách "thoải mái" muốn giữ với tường. Không phải
                       ràng buộc cứng: đi gần hơn vẫn được nhưng bị tính giá đắt,
                       nên đường tự bám giữa lối đi khi còn chỗ.
    UNKNOWN_COST     — giá đi qua ô chưa quét. >1 để tránh, nhưng KHÔNG chặn hẳn:
                       bản đồ mới bật gần như toàn unknown, chặn thì không bao giờ
                       ra được đường.

Kết quả trả về là waypoint trong WORLD frame (mét) — cùng hệ toạ độ Map2D.jsx
đang vẽ, nên frontend chỉ cần nối các điểm lại.
"""

from __future__ import annotations

import heapq
import math
import os
import threading
import time
from typing import List, Optional, Tuple

import numpy as np

from drivers import occupancy_2d, odometry
from native import occ2d_native

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

# G1 rộng khoảng 0.45 m ở vai. Lấy 0.30 = nửa chiều rộng (0.225) + đệm ~7 cm cho
# sai số odometry và dáng đi lắc lư.
ROBOT_RADIUS_M: float = float(os.environ.get("PLAN_ROBOT_RADIUS", "0.30"))

# Muốn cách tường thêm chừng này cho dễ chịu. Mềm, không phải ràng buộc cứng.
CLEARANCE_M: float = float(os.environ.get("PLAN_CLEARANCE", "0.25"))

# Giá phụ cho mỗi ô thiếu so với clearance. 0.6 là mức mà đường chịu đi sát tường
# khi đường vòng dài hơn đáng kể, nhưng vẫn tự ra giữa hành lang khi rộng rãi.
CLEARANCE_WEIGHT: float = float(os.environ.get("PLAN_CLEARANCE_W", "0.6"))

# Cho đi qua vùng chưa quét, nhưng đắt gấp 2.5 lần.
ALLOW_UNKNOWN: bool = os.environ.get("PLAN_ALLOW_UNKNOWN", "1") not in ("0", "false")
UNKNOWN_COST: float = float(os.environ.get("PLAN_UNKNOWN_COST", "2.5"))

# Bấm vào tường thì kéo đích ra ô hợp lệ gần nhất, tối đa chừng này (mét).
SNAP_MAX_M: float = float(os.environ.get("PLAN_SNAP_MAX", "1.5"))

_lock = threading.Lock()

# Đường đang có hiệu lực — giữ lại để frontend poll và để module điều khiển sau
# này đọc. Chỉ một đường tại một thời điểm: chọn điểm mới là thay đường cũ.
_path: Optional[List[Tuple[float, float]]] = None
_goal: Optional[Tuple[float, float]] = None
_goal_yaw: Optional[float] = None
_start: Optional[Tuple[float, float]] = None
_plan_ms: float = 0.0
_plan_version: int = 0
_map_version_used: int = 0
_engine: str = ""
_snapped: bool = False


def _m_to_cells(m: float) -> int:
    return int(math.ceil(m / occupancy_2d.RESOLUTION))


# ---------------------------------------------------------------------------
# Bản dự phòng bằng Python — chỉ dùng khi .so không nạp được
# ---------------------------------------------------------------------------


def _obstacle_distance_np(grid: np.ndarray, radius: int) -> np.ndarray:
    """Ô nào cách vật cản <= radius (theo Chebyshev). True = bị chặn.

    Không cần khoảng cách chính xác như bản C++ — bản dự phòng bỏ luôn phần
    clearance mềm (xem _plan_python) nên chỉ cần biết ô có bị phình vào hay không.
    Phình bằng cách trượt cửa sổ (2r+1)² qua max-filter thủ công: r vòng dilate
    3×3 cho ra đúng hình vuông cạnh 2r+1.
    """
    blocked = grid == 2
    for _ in range(radius):
        b = blocked
        out = b.copy()
        out[1:, :] |= b[:-1, :]
        out[:-1, :] |= b[1:, :]
        out[:, 1:] |= b[:, :-1]
        out[:, :-1] |= b[:, 1:]
        out[1:, 1:] |= b[:-1, :-1]
        out[1:, :-1] |= b[:-1, 1:]
        out[:-1, 1:] |= b[1:, :-1]
        out[:-1, :-1] |= b[1:, 1:]
        blocked = out
    return blocked


def _plan_python(grid: np.ndarray, start, goal, radius: int,
                 allow_unknown: bool, unknown_cost: float):
    """A* thuần Python. Chậm (~vài giây trên 800×800) nhưng đúng.

    Rút gọn thành hai nhánh so với bản C++, có chủ ý: bỏ clearance mềm và bỏ
    string pulling theo giá. Đường ra sẽ bám lưới hình bậc thang và có thể sát
    tường hơn — nhưng đây là đường thoát hiểm khi không có trình biên dịch, không
    phải đường chạy hằng ngày. Vẫn tôn trọng bán kính robot, tức vẫn an toàn.
    """
    dim = grid.shape[0]
    blocked = _obstacle_distance_np(grid, radius)
    if not allow_unknown:
        blocked |= grid != 1

    sx, sy = start
    gx, gy = goal
    if blocked[sy, sx]:
        return None, "robot đang quá sát vật cản"
    if blocked[gy, gx]:
        return None, "đích bị chặn"

    SQ2 = math.sqrt(2.0)
    flat_blocked = blocked.reshape(-1)
    flat_grid = grid.reshape(-1)
    g = {sy * dim + sx: 0.0}
    came: dict = {}
    open_heap = [(0.0, sy * dim + sx)]
    goal_i = gy * dim + gx
    closed = set()

    while open_heap:
        _, ci = heapq.heappop(open_heap)
        if ci in closed:
            continue
        closed.add(ci)
        if ci == goal_i:
            break
        cx, cy = ci % dim, ci // dim
        gc = g[ci]
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if not dx and not dy:
                    continue
                nx, ny = cx + dx, cy + dy
                if not (0 <= nx < dim and 0 <= ny < dim):
                    continue
                ni = ny * dim + nx
                if ni in closed or flat_blocked[ni]:
                    continue
                if dx and dy:
                    # Cùng luật cấm lách chéo qua góc như bản C++.
                    if flat_blocked[cy * dim + nx] or flat_blocked[ny * dim + cx]:
                        continue
                step = SQ2 if (dx and dy) else 1.0
                if flat_grid[ni] != 1:
                    step *= unknown_cost
                ng = gc + step
                if ng < g.get(ni, float("inf")):
                    g[ni] = ng
                    came[ni] = ci
                    h = max(abs(nx - gx), abs(ny - gy)) \
                        + (SQ2 - 1.0) * min(abs(nx - gx), abs(ny - gy))
                    heapq.heappush(open_heap, (ng + h, ni))

    if goal_i not in came and goal_i != sy * dim + sx:
        return None, "không tìm được đường tới đó"

    raw = [goal_i]
    while raw[-1] in came:
        raw.append(came[raw[-1]])
    raw.reverse()

    # Bỏ điểm giữa trên đoạn cùng hướng — không phải string pulling, chỉ gộp
    # đoạn thẳng để đường không có hàng trăm waypoint vô nghĩa.
    pts = [(int(i % dim), int(i // dim)) for i in raw]
    out = [pts[0]]
    for k in range(1, len(pts) - 1):
        px, py = out[-1]
        cx, cy = pts[k]
        nx2, ny2 = pts[k + 1]
        if (cx - px, cy - py) != (nx2 - cx, ny2 - cy):
            out.append((cx, cy))
    if len(pts) > 1:
        out.append(pts[-1])
    return np.array(out, dtype=np.int32), None


# ---------------------------------------------------------------------------
# API chính
# ---------------------------------------------------------------------------


def _compute_path(goal_x: float, goal_y: float,
                  start_x: Optional[float] = None,
                  start_y: Optional[float] = None,
                  goal_yaw: Optional[float] = None):
    """Phần TÍNH THUẦN, dùng chung cho plan_to() (ĐẶT làm đường active — MỘT
    đường duy nhất, xem _path/_goal ở trên) và preview_path() (chỉ xem trước
    hình dạng, KHÔNG đụng gì tới đường robot đang đi/sắp đi).

    Trả (result_dict, pts_hoặc_None). result_dict luôn có khoá "ok" — sai thì
    "error" là câu tiếng Việt cho người dùng (bấm sai chỗ, chưa có bản đồ...),
    không phải bug nên không raise. pts (list toạ độ thô, world mét) chỉ khác
    None khi ok=True — plan_to() cần nó để set global mà không tính lại.

    goal_yaw: hướng (rad) robot phải quay về SAU KHI tới đích — không ảnh
    hưởng gì tới việc tính đường (A*/Theta* chỉ biết vị trí), chỉ đi kèm
    trong result để plan_to() lưu lại và locomotion.py's _follow_step() đọc
    ra làm bước quay-tại-chỗ cuối cùng. None = không yêu cầu hướng cụ thể,
    giữ đúng hành vi cũ (dừng ngay khi tới nơi).
    """
    t0 = time.perf_counter()

    grid = occupancy_2d.get_class_grid()
    if grid is None:
        return {"ok": False, "error": "chưa có bản đồ — cho robot quét một chút đã"}, None

    # Điểm bắt đầu: mặc định là chỗ robot đang đứng.
    if start_x is None or start_y is None:
        pose = odometry.get_pose()
        if not pose.get("valid"):
            return {"ok": False, "error": "chưa có vị trí robot (odometry)"}, None
        start_x, start_y = float(pose["x"]), float(pose["y"])

    dim = grid.shape[0]
    sx, sy = occupancy_2d.world_to_cell_xy(start_x, start_y)
    gx, gy = occupancy_2d.world_to_cell_xy(goal_x, goal_y)
    if not (0 <= sx < dim and 0 <= sy < dim):
        return {"ok": False, "error": "điểm bắt đầu nằm ngoài vùng bản đồ"}, None
    if not (0 <= gx < dim and 0 <= gy < dim):
        return {"ok": False, "error": "điểm chọn nằm ngoài bản đồ"}, None

    radius = _m_to_cells(ROBOT_RADIUS_M)
    clearance = _m_to_cells(CLEARANCE_M)
    snapped = False

    # Bấm chuột không thể chính xác từng ô 5 cm, nên đích rơi vào tường hoặc vào
    # vùng phình an toàn là chuyện thường. Kéo ra ô hợp lệ gần nhất thay vì báo lỗi.
    if occ2d_native.available():
        near = occ2d_native.nearest_free(grid, gx, gy, radius, ALLOW_UNKNOWN,
                                         _m_to_cells(SNAP_MAX_M))
        if near is None:
            return {"ok": False,
                    "error": "quanh điểm đó không có chỗ nào robot đi được"}, None
        if near != (gx, gy):
            gx, gy = near
            snapped = True

    if occ2d_native.available():
        cells, err = occ2d_native.plan_path(
            grid, (sx, sy), (gx, gy), radius, clearance, CLEARANCE_WEIGHT,
            ALLOW_UNKNOWN, UNKNOWN_COST)
        engine = "c++"
    else:
        cells, err = _plan_python(grid, (sx, sy), (gx, gy), radius,
                                  ALLOW_UNKNOWN, UNKNOWN_COST)
        engine = "python"

    if cells is None:
        return {"ok": False, "error": err or "không tìm được đường"}, None

    pts = [occupancy_2d.cell_to_world_xy(int(x), int(y)) for x, y in cells]
    length = sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
    dt = (time.perf_counter() - t0) * 1000.0

    result = {
        "ok": True,
        "path": [{"x": round(x, 3), "y": round(y, 3)} for x, y in pts],
        "waypoints": len(pts),
        "length_m": round(length, 2),
        "goal": {"x": round(pts[-1][0], 3), "y": round(pts[-1][1], 3)},
        "goal_requested": {"x": round(goal_x, 3), "y": round(goal_y, 3)},
        "goal_snapped": snapped,
        "goal_yaw": round(goal_yaw, 4) if goal_yaw is not None else None,
        "start": {"x": round(start_x, 3), "y": round(start_y, 3)},
        "plan_ms": round(dt, 1),
        "engine": engine,
    }
    return result, pts


# Qua dispatcher dùng chung; không import locomotion để tránh vòng phụ thuộc.
def _play_alert(key: str) -> None:
    try:
        from . import audio_events
        audio_events.emit(key)
    except Exception as e:
        print(f"[path_planner] _play_alert({key!r}) lỗi: {e}")


def plan_to(goal_x: float, goal_y: float,
            start_x: Optional[float] = None,
            start_y: Optional[float] = None,
            goal_yaw: Optional[float] = None) -> dict:
    """Tính đường từ robot (hoặc start chỉ định) tới (goal_x, goal_y) world mét,
    và ĐẶT LÀM đường active — followState/_follow_step() đọc đúng đường này.

    goal_yaw: xem docstring _compute_path() — lưu lại để _follow_step() quay
    robot về đúng hướng này SAU KHI đã tới vị trí đích. None = như cũ,
    không có bước quay cuối.
    """
    global _path, _goal, _goal_yaw, _start, _plan_ms, _plan_version
    global _map_version_used, _engine, _snapped

    # KHÔNG kêu "planningRoute" ở đây — plan_to() còn được _follow_step() gọi
    # LẶP LẠI mỗi REPLAN_PERIOD_S (~1.5s) làm mới đường trong lúc robot ĐANG
    # DI CHUYỂN bình thường (xem locomotion.py's _follow_step()), kêu ở đây
    # sẽ spam câu này suốt hành trình. Chỉ kêu ở ĐÚNG các điểm vào "cold start"
    # thật sự (người dùng vừa bấm điểm mới) — xem api/map2d_api.py's api_plan()
    # và drivers/script_runner.py's _run_goto().
    result, pts = _compute_path(goal_x, goal_y, start_x, start_y, goal_yaw)
    if not result["ok"]:
        # Robot ĐANG ĐỨNG quá sát vật cản ngay lúc bấm chọn điểm — an toàn
        # đáng chú ý ngay lập tức (không phải "đích bấm sai chỗ" như các lỗi
        # khác ở trên), nên cảnh báo bằng âm thanh luôn, không chỉ hiện chữ.
        # CHỈ ở plan_to() (đường THẬT được dùng), không ở preview_path() —
        # preview có thể gọi liên tục lúc rê chuột, kêu theo sẽ rất phiền.
        if result.get("error") == "robot đang quá sát vật cản":
            _play_alert("tooCloseToObstacle")
        return result

    with _lock:
        _path = pts
        _goal = (goal_x, goal_y)
        _goal_yaw = goal_yaw
        _start = (result["start"]["x"], result["start"]["y"])
        _plan_ms = result["plan_ms"]
        _plan_version += 1
        _map_version_used = occupancy_2d.get_map_version()
        _engine = result["engine"]
        _snapped = result["goal_snapped"]
        result["version"] = _plan_version

    return result


def preview_path(goal_x: float, goal_y: float,
                 start_x: Optional[float] = None,
                 start_y: Optional[float] = None) -> dict:
    """Tính đường CHỈ ĐỂ XEM TRƯỚC — KHÔNG đụng _path/_goal toàn cục.

    Dùng để vẽ hình dạng thật (né vật cản) của TỪNG CHẶNG trong một tuyến
    nhiều điểm (frontend gọi lặp lại cho mỗi cặp điểm liên tiếp) mà không làm
    rối đường robot đang đi/sắp đi thật — chỉ MỘT đường active tại một thời
    điểm (xem module docstring), gọi plan_to() lặp lại cho việc xem trước sẽ
    ghi đè lẫn nhau và ghi đè luôn cả đường đang thật sự dùng để lái.
    """
    result, _pts = _compute_path(goal_x, goal_y, start_x, start_y)
    return result


def clear():
    """Xoá đường hiện tại."""
    global _path, _goal, _goal_yaw, _start, _plan_version
    with _lock:
        _path = None
        _goal = None
        _goal_yaw = None
        _start = None
        _plan_version += 1


def get_path() -> dict:
    """Đường đang có hiệu lực. path=[] nếu chưa chọn điểm nào."""
    with _lock:
        pts = _path or []
        return {
            "path": [{"x": round(x, 3), "y": round(y, 3)} for x, y in pts],
            "waypoints": len(pts),
            "length_m": round(
                sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)), 2
            ) if len(pts) > 1 else 0.0,
            "goal": ({"x": round(_goal[0], 3), "y": round(_goal[1], 3)}
                     if _goal else None),
            "goal_yaw": _goal_yaw,
            "start": ({"x": round(_start[0], 3), "y": round(_start[1], 3)}
                      if _start else None),
            "version": _plan_version,
            "map_version": _map_version_used,
            "plan_ms": round(_plan_ms, 1),
            "engine": _engine,
            "goal_snapped": _snapped,
        }


def get_status() -> dict:
    return {
        "engine": "c++" if occ2d_native.available() else "python",
        "native": occ2d_native.status(),
        "robot_radius_m": ROBOT_RADIUS_M,
        "clearance_m": CLEARANCE_M,
        "clearance_weight": CLEARANCE_WEIGHT,
        "allow_unknown": ALLOW_UNKNOWN,
        "unknown_cost": UNKNOWN_COST,
        "radius_cells": _m_to_cells(ROBOT_RADIUS_M),
        "clearance_cells": _m_to_cells(CLEARANCE_M),
        "has_path": _path is not None,
        "version": _plan_version,
    }
