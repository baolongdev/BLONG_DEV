"""
occ2d_native.py — nạp nhân C++ (occ2d_core.so) qua ctypes.

Dùng ctypes chứ không pybind11: máy này chưa cài pybind11, và một .so thuần
không thêm dependency nào vào requirements. ctypes có sẵn trong stdlib.

Nếu .so thiếu thì tự chạy `make` một lần. Build lỗi (không có g++, máy khác
kiến trúc, ...) thì KHÔNG raise — trả available() = False để occupancy_2d.py
rơi về đường numpy. Chậm hơn nhưng vẫn chạy, không sập server.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import threading

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_SO = os.path.join(_HERE, "occ2d_core.so")

# ABI phải khớp occ2d_abi_version() trong occ2d_core.cpp. Tăng khi đổi chữ ký
# hàm, để một .so cũ còn sót lại không bị gọi sai kiểu rồi crash âm thầm.
#   1 — occ2d_integrate
#   2 — thêm occ2d_plan_path, occ2d_nearest_free
#   3 — thêm occ2d_cluster
#   4 — thêm occ2d_costmap
_ABI = 4

# Mã lỗi âm từ occ2d_plan_path (khớp enum trong occ2d_core.cpp).
PLAN_ERRORS = {
    -1: "start/goal ngoài lưới",
    -2: "chỗ robot đang đứng bị chặn (quá sát vật cản)",
    -3: "điểm đích bị chặn",
    -4: "không tìm được đường nối",
    -5: "đường quá dài",
}

_lock = threading.Lock()
_lib = None
_state = "chưa nạp"
_tried = False


def _build() -> bool:
    """Chạy make. True nếu .so xuất hiện."""
    try:
        r = subprocess.run(
            ["make", "-s", "-C", _HERE],
            capture_output=True, text=True, timeout=180,
        )
        if r.returncode != 0:
            print(f"[occ2d_native] build lỗi rc={r.returncode}: "
                  f"{(r.stderr or r.stdout).strip()[:400]}", file=sys.stderr)
            return False
        return os.path.exists(_SO)
    except Exception as e:
        print(f"[occ2d_native] không chạy được make: {e}", file=sys.stderr)
        return False


def _load() -> None:
    """Nạp .so, build trước nếu thiếu. Chỉ thử một lần cho mỗi tiến trình."""
    global _lib, _state, _tried
    if _tried:
        return
    _tried = True

    if not os.path.exists(_SO):
        _state = "đang build"
        if not _build():
            _state = "build thất bại — dùng numpy"
            return

    try:
        lib = ctypes.CDLL(_SO)
        lib.occ2d_abi_version.restype = ctypes.c_int
        lib.occ2d_abi_version.argtypes = []
        got = int(lib.occ2d_abi_version())
        if got != _ABI:
            _state = f"ABI lệch (.so={got}, cần {_ABI}) — dùng numpy"
            print(f"[occ2d_native] {_state}; xoá {_SO} rồi build lại",
                  file=sys.stderr)
            return

        lib.occ2d_integrate.restype = None
        lib.occ2d_integrate.argtypes = [
            ctypes.POINTER(ctypes.c_float),   # grid
            ctypes.c_int,                     # dim
            ctypes.c_int, ctypes.c_int,       # ox, oy
            ctypes.POINTER(ctypes.c_int32),   # rx
            ctypes.POINTER(ctypes.c_int32),   # ry
            ctypes.c_int32,                   # n_rays
            ctypes.POINTER(ctypes.c_int64),   # hits
            ctypes.c_int32,                   # n_hits
            ctypes.c_float,                   # l_hit
            ctypes.c_float,                   # l_miss
            ctypes.c_float,                   # l_clamp
        ]
        lib.occ2d_plan_path.restype = ctypes.c_int
        lib.occ2d_plan_path.argtypes = [
            ctypes.POINTER(ctypes.c_uint8),   # grid (0 unknown/1 free/2 occ)
            ctypes.c_int,                     # dim
            ctypes.c_int, ctypes.c_int,       # sx, sy
            ctypes.c_int, ctypes.c_int,       # gx, gy
            ctypes.c_int,                     # radius_cells
            ctypes.c_int,                     # clearance_cells
            ctypes.c_float,                   # clearance_weight
            ctypes.c_int,                     # allow_unknown
            ctypes.c_float,                   # unknown_cost
            ctypes.POINTER(ctypes.c_int32),   # out_xy
            ctypes.c_int,                     # max_pts
        ]

        lib.occ2d_nearest_free.restype = ctypes.c_int
        lib.occ2d_nearest_free.argtypes = [
            ctypes.POINTER(ctypes.c_uint8),   # grid
            ctypes.c_int,                     # dim
            ctypes.c_int, ctypes.c_int,       # gx, gy
            ctypes.c_int,                     # radius
            ctypes.c_int,                     # allow_unknown
            ctypes.c_int,                     # max_radius
            ctypes.POINTER(ctypes.c_int32),   # out (2 phần tử)
        ]

        lib.occ2d_costmap.restype = None
        lib.occ2d_costmap.argtypes = [
            ctypes.POINTER(ctypes.c_uint8),   # grid
            ctypes.c_int,                     # dim
            ctypes.c_int,                     # r_insc
            ctypes.c_int,                     # r_infl
            ctypes.c_float,                   # weight
            ctypes.c_int,                     # mark_unknown
            ctypes.POINTER(ctypes.c_uint8),   # out
        ]

        lib.occ2d_cluster.restype = ctypes.c_int
        lib.occ2d_cluster.argtypes = [
            ctypes.POINTER(ctypes.c_float),   # pts [n][3]
            ctypes.c_int,                     # n
            ctypes.c_float,                   # eps
            ctypes.c_int,                     # min_pts
            ctypes.POINTER(ctypes.c_int32),   # labels [n]
        ]

        _lib = lib
        _state = "sẵn sàng"
        print(f"[occ2d_native] nạp {os.path.basename(_SO)} (ABI {got})")
    except Exception as e:
        _state = f"nạp thất bại: {e} — dùng numpy"
        print(f"[occ2d_native] {_state}", file=sys.stderr)


def available() -> bool:
    with _lock:
        _load()
        return _lib is not None


def status() -> str:
    with _lock:
        _load()
        return _state


def integrate(grid: np.ndarray, ox: int, oy: int,
              rx: np.ndarray, ry: np.ndarray, hits: np.ndarray,
              l_hit: float, l_miss: float, l_clamp: float) -> bool:
    """Gộp một frame vào `grid` NGAY TẠI CHỖ. False nếu nhân C++ không dùng được.

    grid phải là float32 C-contiguous vuông — ta ghi thẳng vào bộ đệm của nó nên
    không có bản sao nào, nhưng cũng vì thế mà kiểu phải khớp tuyệt đối.
    """
    if not available():
        return False

    if grid.dtype != np.float32 or not grid.flags["C_CONTIGUOUS"]:
        # Nếu ép kiểu ở đây thì sẽ ghi vào BẢN SAO và bản đồ thật không đổi —
        # thà bỏ về numpy còn hơn ghi vào hư không.
        print("[occ2d_native] grid không phải float32 C-contiguous — dùng numpy",
              file=sys.stderr)
        return False

    dim = grid.shape[0]
    rx = np.ascontiguousarray(rx, dtype=np.int32)
    ry = np.ascontiguousarray(ry, dtype=np.int32)
    hits = np.ascontiguousarray(hits, dtype=np.int64)

    _lib.occ2d_integrate(
        grid.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
        ctypes.c_int(dim),
        ctypes.c_int(int(ox)), ctypes.c_int(int(oy)),
        rx.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        ry.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        ctypes.c_int32(rx.size),
        hits.ctypes.data_as(ctypes.POINTER(ctypes.c_int64)),
        ctypes.c_int32(hits.size),
        ctypes.c_float(l_hit), ctypes.c_float(l_miss), ctypes.c_float(l_clamp),
    )
    return True


# --- tìm đường ---------------------------------------------------------------

# Khớp enum PLAN_ERR_* trong occ2d_core.cpp.
PLAN_ERRORS = {
    -1: "điểm nằm ngoài bản đồ",
    -2: "robot đang quá sát vật cản",
    -3: "đích bị chặn",
    -4: "không tìm được đường tới đó",
    -5: "đường quá dài",
}

# Đường dài nhất nhận được, tính theo waypoint SAU khi rút gọn. A* thô có thể dài
# hàng nghìn ô nhưng string pulling gộp mỗi đoạn thẳng thành một điểm, nên 4096 là
# rất thoải mái — chỉ thành mã lỗi TRUNC khi đường ngoằn ngoèo bất thường.
MAX_PATH_PTS = 4096


def costmap(grid: np.ndarray, r_insc: int, r_infl: int,
            weight: float = 4.0, mark_unknown: bool = True):
    """Costmap phân lớp 0-255 từ lưới occupancy. None nếu .so chưa nạp được.

    Quy ước giá trị theo ROS costmap_2d: 254 lethal, 253 inscribed, 1-252 vùng
    phình, 0 free, 255 unknown.
    """
    if not available():
        return None
    grid = np.ascontiguousarray(grid, dtype=np.uint8)
    out = np.empty_like(grid)
    _lib.occ2d_costmap(
        grid.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)),
        ctypes.c_int(grid.shape[0]),
        ctypes.c_int(int(r_insc)), ctypes.c_int(int(r_infl)),
        ctypes.c_float(float(weight)),
        ctypes.c_int(1 if mark_unknown else 0),
        out.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)),
    )
    return out


def cluster(pts: np.ndarray, eps: float, min_pts: int):
    """Gom cụm điểm theo khoảng cách. Trả mảng nhãn int32 (-1 = nhiễu), hoặc None.

    pts: [n][3] toạ độ (mét). Nhãn chạy 0..k-1 theo số cụm tìm được.

    None nghĩa là .so chưa nạp được — caller phải tự xử, KHÔNG có đường lui
    numpy ở đây: bản Python cũ mất ~60 s cho một frame nên không dùng làm dự
    phòng được, thà báo tắt còn hơn treo server.
    """
    if not available():
        return None
    pts = np.ascontiguousarray(pts, dtype=np.float32)
    if pts.ndim != 2 or pts.shape[1] != 3:
        raise ValueError(f"pts phải là [n][3], nhận {pts.shape}")
    n = pts.shape[0]
    if n == 0:
        return np.empty(0, dtype=np.int32)
    labels = np.empty(n, dtype=np.int32)
    k = _lib.occ2d_cluster(
        pts.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
        ctypes.c_int(n), ctypes.c_float(float(eps)), ctypes.c_int(int(min_pts)),
        labels.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
    )
    if int(k) < 0:
        return None
    return labels


def nearest_free(grid: np.ndarray, gx: int, gy: int, radius: int,
                 allow_unknown: bool, max_radius: int = 60):
    """Ô đi được gần (gx,gy) nhất. Trả (x, y) hoặc None.

    grid là uint8 đã đóng gói (0 unknown / 1 free / 2 occupied).
    """
    if not available():
        return None
    grid = np.ascontiguousarray(grid, dtype=np.uint8)
    out = np.zeros(2, dtype=np.int32)
    ok = _lib.occ2d_nearest_free(
        grid.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)),
        ctypes.c_int(grid.shape[0]),
        ctypes.c_int(int(gx)), ctypes.c_int(int(gy)),
        ctypes.c_int(int(radius)), ctypes.c_int(1 if allow_unknown else 0),
        ctypes.c_int(int(max_radius)),
        out.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
    )
    if not int(ok):
        return None
    return int(out[0]), int(out[1])


def plan_path(grid: np.ndarray, start, goal, radius_cells: int,
              clearance_cells: int, clearance_weight: float,
              allow_unknown: bool, unknown_cost: float):
    """A* + rút gọn. Trả (Nx2 int32 các ô, None) hoặc (None, "lý do").

    Chuỗi trả về hai nhánh chứ không raise vì mọi lỗi ở đây đều là lỗi người dùng
    bấm sai chỗ (đích trong tường, không có lối) — route cần thông báo, không cần
    stack trace.
    """
    if not available():
        return None, "nhân C++ không nạp được"

    grid = np.ascontiguousarray(grid, dtype=np.uint8)
    out = np.zeros(2 * MAX_PATH_PTS, dtype=np.int32)
    n = int(_lib.occ2d_plan_path(
        grid.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)),
        ctypes.c_int(grid.shape[0]),
        ctypes.c_int(int(start[0])), ctypes.c_int(int(start[1])),
        ctypes.c_int(int(goal[0])), ctypes.c_int(int(goal[1])),
        ctypes.c_int(int(radius_cells)), ctypes.c_int(int(clearance_cells)),
        ctypes.c_float(float(clearance_weight)),
        ctypes.c_int(1 if allow_unknown else 0), ctypes.c_float(float(unknown_cost)),
        out.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        ctypes.c_int(MAX_PATH_PTS),
    ))
    if n < 0:
        return None, PLAN_ERRORS.get(n, f"lỗi {n}")
    if n == 0:
        return None, "không tìm được đường tới đó"
    return out[:2 * n].reshape(n, 2).copy(), None
