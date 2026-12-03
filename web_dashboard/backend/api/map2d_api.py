"""
map2d_api.py — Endpoint cho bản đồ mặt bằng 2D.

URL giữ nguyên tiền tố /slam/* vì frontend (Map2D.jsx + useTrackedObstacles.js)
đã gọi sẵn những đường dẫn này từ trước; đổi tên đẹp hơn mà phải sửa cả frontend
thì không đáng.

    GET  /api/sensors/livox/occupancy2d          — grid binary
    GET  /api/sensors/livox/occupancy2d/status   — thống kê bản đồ
    POST /api/sensors/livox/occupancy2d/reset    — xoá bản đồ
    POST /api/sensors/livox/occupancy2d/z-range  — chỉnh lát độ cao lấy điểm + bán kính loại điểm quanh cảm biến
    GET/POST /api/sensors/livox/occupancy2d/tuning — ngưỡng đánh tường + inflation
    GET  /api/sensors/livox/occupancy2d/histogram — phân bố log-odds
    GET  /api/sensors/livox/slam/pose            — pose robot (binary 28 byte)
    GET  /api/sensors/livox/tracked-obstacles    — rỗng (đã bỏ theo dõi vật)
    GET  /api/sensors/livox/odom                 — pose robot (JSON, để debug)
    POST /api/sensors/livox/plan                 — chọn điểm, tính đường đi
    GET  /api/sensors/livox/plan                 — đường đang có hiệu lực
    DELETE /api/sensors/livox/plan               — xoá đường
    GET  /api/sensors/livox/plan/status          — cấu hình + engine đang dùng
    POST /api/sensors/livox/plan/preview         — tính đường XEM TRƯỚC, không đổi đường active
"""

import struct
from typing import Optional

from fastapi import APIRouter
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from drivers import audio_events, occupancy_2d, odometry, path_planner

router = APIRouter(tags=["map2d"])


@router.get("/api/sensors/livox/occupancy2d")
def api_occupancy2d(wire: int = 0):
    """Bản đồ 2D dạng binary: [int32 w][int32 h][float32 res][uint8 …].

    Header X-Map-Version cho client bỏ qua parse khi bản đồ chưa đổi.

    wire=1 trả bản ĐÃ CẮT + giảm mẫu — đúng thứ SSE đang đẩy, nhỏ hơn nhiều
    (lưới đầy đủ 800×800 là 640 KB). Client dùng cho lần tải đầu lúc mount, để
    map hiện ngay mà không phải chờ SSE đẩy lần kế tiếp.
    """
    data = occupancy_2d.get_grid_wire() if wire else occupancy_2d.get_grid_binary()
    if data is None:
        return Response(content=b"", status_code=204)
    return Response(
        content=data,
        media_type="application/octet-stream",
        headers={"X-Map-Version": str(occupancy_2d.get_status()["version"])},
    )


@router.get("/api/sensors/livox/costmap")
def api_costmap():
    """Costmap phân lớp (layered costmap) — obstacle + inflation gộp thành một lưới.

    Cùng header với occupancy2d ([int32 w][int32 h][float32 res]) nhưng giá trị ô
    theo quy ước ROS costmap_2d:
        254 lethal · 253 inscribed · 1-252 vùng phình · 0 free · 255 unknown
    """
    data = occupancy_2d.get_costmap_wire()
    if data is None:
        return Response(content=b"", status_code=204)
    return Response(
        content=data,
        media_type="application/octet-stream",
        headers={"X-Map-Version": str(occupancy_2d.get_status()["version"])},
    )


@router.get("/api/sensors/livox/occupancy2d/status")
def api_occupancy2d_status():
    return JSONResponse(content={
        "map": occupancy_2d.get_status(),
        "odom": odometry.get_status(),
    })


class TuningRequest(BaseModel):
    """Ngưỡng đánh tường + tham số inflation. Trường nào None thì giữ nguyên."""
    l_occ: Optional[float] = None
    l_miss: Optional[float] = None
    l_hit: Optional[float] = None
    inflation_radius_m: Optional[float] = None
    inflation_weight: Optional[float] = None
    reset_map: bool = False


@router.get("/api/sensors/livox/occupancy2d/tuning")
def api_get_tuning():
    """Tham số đang áp dụng + số lần trúng cần để thành tường."""
    return JSONResponse(content=occupancy_2d.get_tuning())


@router.post("/api/sensors/livox/occupancy2d/tuning")
def api_set_tuning(req: TuningRequest):
    """Chỉnh ngưỡng lúc đang chạy — không phải sửa env rồi restart.

    Trả 200 kèm ok=False khi giá trị vô lý (ví dụ ngưỡng cao đến mức không ô nào
    thành tường được) — đó là kết quả bình thường của một lần dò tham số.
    """
    return JSONResponse(content=occupancy_2d.set_tuning(
        req.l_occ, req.l_miss, req.l_hit,
        req.inflation_radius_m, req.inflation_weight, req.reset_map))


@router.get("/api/sensors/livox/occupancy2d/histogram")
def api_occupancy2d_histogram():
    """Phân bố log-odds — tách "chưa quét" khỏi "thấy rồi mà chưa đủ ngưỡng"."""
    return JSONResponse(content=occupancy_2d.get_histogram())


@router.post("/api/sensors/livox/occupancy2d/reset")
def api_occupancy2d_reset():
    """Xoá bản đồ VÀ chốt vị trí hiện tại làm gốc toạ độ mới.

    Người dùng bấm "Xoá bản đồ" là muốn dựng lại từ đầu ở chỗ robot đang đứng:
    nếu chỉ xoá grid thì pose odom vẫn giữ nguyên số tích luỹ từ lúc bật nguồn
    (ví dụ X = -0.779) và bản đồ mới vẫn treo lệch một góc toạ độ — chính là
    câu hỏi "xoá rồi sao không về 0,0". Chốt gốc ở đây làm pose hiển thị về
    (0,0) và bản đồ dựng lại từ vị trí robot.
    """
    occupancy_2d.reset()
    origin_ok = odometry.reset_origin()
    path_planner.clear()
    return JSONResponse(content={"ok": True, "origin_reset": origin_ok})


class ZRangeRequest(BaseModel):
    """Lát độ cao lấy điểm, mét so với MẶT SÀN + bán kính loại điểm quanh
    cảm biến (self_filter_radius_m — xem docstring occupancy_2d.py's
    SELF_FILTER_RADIUS_M, tránh vật đang cầm trên tay bị báo nhầm vật cản)."""
    z_min: Optional[float] = None
    z_max: Optional[float] = None
    self_filter_radius_m: Optional[float] = None
    # Nới ngưỡng thì nên xoá bản đồ: log-odds cũ không tự quên, phần ngoài lát
    # cũ sẽ trống một lúc lâu và trông như ngưỡng mới không có tác dụng.
    reset_map: bool = False


@router.post("/api/sensors/livox/occupancy2d/z-range")
def api_set_z_range(req: ZRangeRequest):
    """Chỉnh khoảng độ cao point cloud đưa vào bản đồ + bán kính loại điểm
    quanh cảm biến.

    Trả 200 kèm ok=False khi giá trị không hợp lệ — đó là kết quả bình thường
    của một lần chỉnh, không phải lỗi HTTP.
    """
    return JSONResponse(content=occupancy_2d.set_z_range(
        req.z_min, req.z_max, req.self_filter_radius_m, req.reset_map))


@router.get("/api/sensors/livox/slam/pose")
def api_slam_pose():
    """Pose robot dạng binary — 28 byte: x, y, z, qw, qx, qy, qz (float32 LE).

    Khớp parser trong useTrackedObstacles.fetchSlamPose().
    """
    p = odometry.get_pose()
    if not p["valid"]:
        return Response(content=b"", status_code=204)
    data = struct.pack(
        "<7f",
        p["x"], p["y"], p["z"],
        p["qw"], p["qx"], p["qy"], p["qz"],
    )
    return Response(content=data, media_type="application/octet-stream")


@router.get("/api/sensors/livox/odom")
def api_odom():
    """Pose robot dạng JSON — tiện xem bằng mắt / debug."""
    return JSONResponse(content={
        "pose": odometry.get_pose(),
        "status": odometry.get_status(),
    })


class PlanRequest(BaseModel):
    """Điểm đích trong WORLD frame (mét) — cùng hệ toạ độ Map2D.jsx đang vẽ.

    start_x/start_y để trống thì lấy vị trí robot hiện tại. Chỉ định tay chủ yếu
    để thử đường mà không cần bê robot đi.

    yaw: hướng (rad) robot phải quay về SAU KHI tới đích — Map2D.jsx gửi khi
    người dùng bấm-rồi-rê chuột để chọn hướng; bỏ trống (None) = như cũ,
    không có bước quay cuối (xem path_planner._compute_path() docstring).
    """
    x: float
    y: float
    start_x: Optional[float] = None
    start_y: Optional[float] = None
    yaw: Optional[float] = None


@router.post("/api/sensors/livox/plan")
def api_plan(req: PlanRequest):
    """Chọn một điểm, tính đường đi tới đó.

    Trả 200 kèm ok=False khi bấm vào chỗ không tới được (đích trong tường, chưa có
    bản đồ, chưa có pose) — đó là kết quả bình thường của một cú bấm chuột, không
    phải lỗi HTTP, và frontend cần đọc "error" để hiện thông báo.
    """
    # Đây là điểm "cold start" thật — người dùng vừa bấm chọn điểm mới (khác
    # với plan_to() được _follow_step() gọi lặp lại nền trong lúc đang đi, xem
    # ghi chú ở path_planner.plan_to()). Kêu TRƯỚC khi tính, không phải sau.
    audio_events.emit("planningRoute")
    return JSONResponse(content=path_planner.plan_to(
        req.x, req.y, req.start_x, req.start_y, goal_yaw=req.yaw))


@router.post("/api/sensors/livox/plan/preview")
def api_plan_preview(req: PlanRequest):
    """Tính đường CHỈ ĐỂ XEM TRƯỚC — không đổi đường robot đang đi/sắp đi.

    Dùng cho tuyến nhiều điểm (WaypointPanel/useWaypointRoute.js): vẽ hình
    dạng thật (né vật cản) của TỪNG CHẶNG nối tiếp mà không giẫm lên đường
    active thật (plan_to() chỉ giữ ĐÚNG MỘT đường tại một thời điểm — gọi lặp
    lại cho việc xem trước sẽ ghi đè cả đường đang thật sự dùng để lái).
    """
    return JSONResponse(content=path_planner.preview_path(
        req.x, req.y, req.start_x, req.start_y))


@router.get("/api/sensors/livox/plan")
def api_plan_get():
    """Đường đang có hiệu lực. path=[] nếu chưa chọn điểm nào."""
    return JSONResponse(content=path_planner.get_path())


@router.delete("/api/sensors/livox/plan")
def api_plan_clear():
    path_planner.clear()
    return JSONResponse(content={"ok": True})


@router.get("/api/sensors/livox/plan/status")
def api_plan_status():
    """Cấu hình planner + engine đang chạy (c++ hay python dự phòng)."""
    return JSONResponse(content=path_planner.get_status())


@router.get("/api/sensors/livox/tracked-obstacles")
def api_tracked_obstacles():
    """Rỗng — phần theo dõi vật di chuyển đã bỏ, chỉ dựng bản đồ.

    Giữ route (thay vì xoá) vì useTrackedObstacles.js poll đường dẫn này 4 lần/s:
    xoá đi thì console đầy 404 và mỗi vòng poll ném một exception vô ích.
    """
    return JSONResponse(content={
        "obstacles": [], "count": 0, "moving_count": 0, "static_count": 0,
        "disabled": True,
    })


