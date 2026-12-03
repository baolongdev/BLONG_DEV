"""
camera_api.py — Endpoint camera D435i/RGB-D, mount trong camera_process.py
(TIẾN TRÌNH RIÊNG, không phải main backend — xem docstring camera_process.py).

(2026-08-14) d435i_depth giờ chỉ SUBSCRIBE DDS từ realsense_rgbd_service
(unitreeg1_ws) — xem docs/REALSENSE_RGBD_SERVICE_AND_DASHBOARD.md và
drivers/d435i_depth/__init__.py. Logic route ở đây KHÔNG đổi gì so với bản cũ
trong sensors_api.py, CHỈ bỏ 2 lệnh state_store.apply_patch() (active/power)
— main backend's sensors_api.py (bản proxy) mới là nơi ghi state.json, process
này không đụng state dùng chung, xem docstring sensors_api.py.
"""

from typing import Optional

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from drivers import d435i_depth

router = APIRouter(tags=["camera"])


def _latest_jpeg_response(snapshot):
    headers = {
        "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
        "Pragma": "no-cache",
    }
    if snapshot is None:
        return Response(content=b"", status_code=204, headers=headers)
    jpg, ts, frame_id = snapshot
    headers["X-Frame-Id"] = str(frame_id)
    headers["X-Frame-Timestamp"] = f"{ts:.9f}"
    return Response(content=jpg, media_type="image/jpeg", headers=headers)


@router.get("/api/sensors/d435i/depth")
def api_d435i_depth(meta: Optional[int] = Query(None)):
    return JSONResponse(content=d435i_depth.get_depth_frame(meta=bool(meta)))


@router.get("/api/sensors/d435i/depth/frame.jpg")
def api_d435i_depth_frame_jpeg():
    return _latest_jpeg_response(d435i_depth.get_depth_jpeg())


@router.get("/api/sensors/d435i/depth/points")
def api_d435i_depth_points(stride: int = Query(8)):
    return JSONResponse(content=d435i_depth.get_depth_points(stride=stride))


@router.get("/api/sensors/d435i/depth/points.bin")
def api_d435i_depth_points_bin(stride: int = Query(4)):
    data = d435i_depth.get_depth_points_binary(stride=stride)
    if data is None:
        return Response(content=b"", status_code=204)
    return Response(content=data, media_type="application/octet-stream")


@router.get("/api/sensors/d435i/depth/mjpeg")
def api_d435i_depth_mjpeg():
    return StreamingResponse(
        d435i_depth.depth_mjpeg_frames(),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


@router.get("/api/sensors/cameras")
def api_cameras():
    return JSONResponse(content=d435i_depth.list_cameras())


@router.post("/api/sensors/cameras/active")
async def api_cameras_active(request: Request):
    body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    camera_id = body.get("camera_id") or request.query_params.get("camera")
    if not camera_id:
        return JSONResponse(
            content={"ok": False, "error": "camera_id required"},
            status_code=400,
        )
    ok = d435i_depth.set_active_camera(str(camera_id))
    return JSONResponse(
        content={
            "ok": ok,
            "active_camera_id": d435i_depth.get_active_camera_id(),
        },
        status_code=200 if ok else 404,
    )


@router.get("/api/sensors/d435i/color")
def api_d435i_color(
    camera: Optional[str] = Query(None),
    meta: Optional[int] = Query(None),
):
    return JSONResponse(content=d435i_depth.get_color_frame(camera_id=camera, meta=bool(meta)))


@router.get("/api/sensors/d435i/color/frame.jpg")
def api_d435i_color_frame_jpeg(camera: Optional[str] = Query(None)):
    # camera chỉ giữ để tương thích query hiện tại; backend có một D435i cố định.
    del camera
    return _latest_jpeg_response(d435i_depth.get_color_jpeg())


@router.post("/api/sensors/cameras/power")
async def api_cameras_power(request: Request):
    body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    on = body.get("on")
    if on is None:
        on = request.query_params.get("on", "").lower() in ("1", "true", "on", "yes")
    d435i_depth.set_camera_power(bool(on))
    return JSONResponse(
        content={"ok": True, "powered": d435i_depth.get_camera_power()},
    )


@router.get("/api/sensors/d435i/color/mjpeg")
def api_d435i_color_mjpeg(camera: Optional[str] = Query(None)):
    return StreamingResponse(
        d435i_depth.color_mjpeg_frames(camera),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )
