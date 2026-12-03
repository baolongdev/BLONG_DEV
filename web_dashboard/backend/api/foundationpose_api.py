"""
foundationpose_api.py — Đọc pose + ảnh overlay FoundationPose, qua DDS
(drivers/foundationpose_dds.py — service riêng biệt, xem
unitreeg1_ws/docs/FOUNDATIONPOSE_DDS_SERVICE.md). CHỦ YẾU CHỈ ĐỌC — không có
stop/load/unload/restart-worker ở đây (những lệnh đó vẫn dùng
foundationposectl.py trên unitreeg1_ws, xem docstring driver). Ngoại lệ:
POST .../start và POST .../reset — 2 nút trên CameraPanel.jsx, publish lệnh
tương ứng qua rt/foundationpose/control (xem send_command() trong driver).

(2026-08-19) Ban đầu chỉ mount "reset" (đăng ký lại pose ĐANG track) — nhưng
service khởi động ở session_state="warm_idle" (model warm, CHƯA track gì),
và reset_pose() bên service RAISE lỗi nếu session không ở "starting"/
"resetting" (xem foundationpose_service.py's reset_pose()) — nghĩa là không
có nút Start thì KHÔNG CÁCH NÀO tự chuyển từ warm_idle sang tracking được từ
dashboard, phải SSH chạy `foundationposectl.py start` mỗi lần. Thêm
POST .../start để tự làm việc đó, không cần SSH nữa.

(2026-08-19) Router này mount ở camera_process.py (TIẾN TRÌNH RIÊNG, không
phải main backend) — main backend's sensors_api.py proxy 5 route dưới đây
sang đó, giống hệt cách camera RGB/Depth đã tách trước (tránh MJPEG
overlay serialize + DDS callback cộng dồn vào process chính đang bận
FSM/joint control). foundationpose_dds subscriber không sống suốt đời
process (khác d435i_depth) — get_pose()/get_overlay_jpeg()/send_command()
bên dưới tự touch()-lười start()/reset đồng hồ idle, xem IDLE_STOP_S trong
driver.

    GET  /api/perception/foundationpose/pose  — {running, position_m, quaternion_xyzw,
                                                 yolo_confidence, detector, tracking_state,
                                                 yolo_bbox_norm, yolo_contour_norm}
    GET  /api/perception/foundationpose/frame — JPEG overlay mới nhất (còn mới)
    GET  /api/perception/foundationpose/mjpeg — cùng ảnh trên, dạng multipart
                                                 MJPEG để dùng thẳng <img>
    POST /api/perception/foundationpose/start — publish lệnh "start" (bắt đầu
                                                 track, cold sẽ tự load model)
    POST /api/perception/foundationpose/stop  — publish lệnh "stop" (dừng
                                                 track, hạ CPU — 2026-08-26,
                                                 dùng cho khối kịch bản)
    POST /api/perception/foundationpose/reset — publish lệnh "reset" (đăng ký
                                                 lại pose đang bám)
"""

from fastapi import APIRouter
from fastapi.responses import JSONResponse, Response, StreamingResponse

from drivers import foundationpose_dds

router = APIRouter(tags=["perception"])


@router.get("/api/perception/foundationpose/pose")
def api_foundationpose_pose():
    return JSONResponse(content=foundationpose_dds.get_pose())


@router.get("/api/perception/foundationpose/frame")
def api_foundationpose_frame():
    jpg = foundationpose_dds.get_overlay_jpeg()
    if jpg is None:
        return JSONResponse(content={"ok": False, "error": "chưa có overlay mới"}, status_code=404)
    return Response(content=jpg, media_type="image/jpeg")


@router.get("/api/perception/foundationpose/mjpeg")
def api_foundationpose_mjpeg():
    return StreamingResponse(
        foundationpose_dds.overlay_mjpeg_frames(),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


@router.post("/api/perception/foundationpose/start")
def api_foundationpose_start():
    result = foundationpose_dds.send_command("start")
    return JSONResponse(content=result, status_code=202 if result.get("ok") else 503)


@router.post("/api/perception/foundationpose/stop")
def api_foundationpose_stop():
    # 2026-08-26: "stop" đã có sẵn trong VALID_COMMANDS (drivers/foundationpose_dds.py)
    # nhưng trước đây chưa mount route nào gọi tới — chỉ foundationposectl.py
    # trên unitreeg1_ws dùng được. Thêm route này cho khối "Bật/tắt FoundationPose"
    # trong Kịch bản (yêu cầu: mặc định tắt, chỉ bật khi khối kịch bản cần).
    result = foundationpose_dds.send_command("stop")
    return JSONResponse(content=result, status_code=202 if result.get("ok") else 503)


@router.post("/api/perception/foundationpose/reset")
def api_foundationpose_reset():
    result = foundationpose_dds.send_command("reset")
    return JSONResponse(content=result, status_code=202 if result.get("ok") else 503)
