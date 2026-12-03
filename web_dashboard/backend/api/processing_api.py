"""
processing_api.py — API routes cho point cloud processing.

Endpoints:
    GET  /api/sensors/livox/occupancy      — Occupancy grid binary
    GET  /api/sensors/livox/occupancy/status — Occupancy status JSON
    GET  /api/sensors/livox/obstacles       — Obstacle detection JSON
    GET  /api/sensors/livox/segmentation    — Semantic segmentation binary
    GET  /api/sensors/livox/segmentation/labels — Label info JSON
    GET  /api/sensors/livox/processing/status — Pipeline status JSON
    POST /api/sensors/livox/processing      — Bật/tắt voxel-downsample +
                                               density filter (mặc định TẮT,
                                               xem drivers/livox_ros2.py's
                                               PROCESSING_ENABLED) — dùng cho
                                               khối "Xử lý LiDAR" trong Kịch bản.
"""

from typing import Optional

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from drivers import (
    livox_ros2,
    obstacle_detection,
    occupancy_grid,
    semantic_segmentation,
)
import state_store

router = APIRouter()


# ---------------------------------------------------------------------------
# Occupancy Grid
# ---------------------------------------------------------------------------
@router.get("/api/sensors/livox/occupancy")
def api_occupancy(resolution: float = Query(None, gt=0)):
    """Occupancy grid dạng binary.

    Binary format:
        [int32 dim_x, dim_y, dim_z]
        [uint8 …] — 0=unknown, 1=free, 2=occupied
    """
    data = occupancy_grid.get_occupancy_binary(resolution=resolution)
    if data is None:
        return Response(content=b"", status_code=204)
    return Response(content=data, media_type="application/octet-stream")


@router.get("/api/sensors/livox/occupancy/status")
def api_occupancy_status():
    return JSONResponse(content=occupancy_grid.get_status())


# ---------------------------------------------------------------------------
# Obstacle Detection
# ---------------------------------------------------------------------------
@router.get("/api/sensors/livox/obstacles")
def api_obstacles(
    min_height: float = Query(None, ge=0, le=2.0),
    max_distance: float = Query(None, gt=0, le=20.0),
    min_distance: float = Query(None, ge=0, le=2.0),
):
    """Phát hiện vật cản dạng JSON."""
    if min_height is not None:
        obstacle_detection.MIN_HEIGHT = min_height
    if max_distance is not None:
        obstacle_detection.MAX_DISTANCE = max_distance
    if min_distance is not None:
        obstacle_detection.MIN_DISTANCE = min_distance
    # Persist changes to state.json
    if min_height is not None or max_distance is not None or min_distance is not None:
        state_store.update_state({"processing": {
            "obstacle_min_height": obstacle_detection.MIN_HEIGHT,
            "obstacle_max_distance": obstacle_detection.MAX_DISTANCE,
            "obstacle_min_distance": obstacle_detection.MIN_DISTANCE,
        }})

    result = obstacle_detection.detect_obstacles()
    if result is None:
        return JSONResponse(content={"obstacles": [], "count": 0})
    return JSONResponse(content=result)


@router.post("/api/sensors/livox/obstacles/config")
def api_obstacles_config_reset():
    """Reset obstacle detection config to defaults."""
    import os
    obstacle_detection.MIN_HEIGHT = float(os.environ.get("OBSTACLE_MIN_HEIGHT", "0.05"))
    obstacle_detection.MAX_DISTANCE = float(os.environ.get("OBSTACLE_MAX_DISTANCE", "8.0"))
    obstacle_detection.MIN_DISTANCE = float(os.environ.get("OBSTACLE_MIN_DISTANCE", "0.20"))
    state_store.update_state({"processing": {
        "obstacle_min_height": obstacle_detection.MIN_HEIGHT,
        "obstacle_max_distance": obstacle_detection.MAX_DISTANCE,
        "obstacle_min_distance": obstacle_detection.MIN_DISTANCE,
    }})
    return JSONResponse(content={
        "ok": True,
        "min_height": obstacle_detection.MIN_HEIGHT,
        "max_distance": obstacle_detection.MAX_DISTANCE,
        "min_distance": obstacle_detection.MIN_DISTANCE,
    })


# ---------------------------------------------------------------------------
# LiDAR point cloud processing (voxel-downsample + density filter) on/off
# ---------------------------------------------------------------------------
class LivoxProcessingRequest(BaseModel):
    enabled: bool


@router.post("/api/sensors/livox/processing")
def api_livox_processing(req: LivoxProcessingRequest):
    livox_ros2.set_processing_enabled(req.enabled)
    return JSONResponse(content={
        "ok": True,
        "processing_enabled": livox_ros2.get_processing_enabled(),
    })


# ---------------------------------------------------------------------------
# Semantic Segmentation
# ---------------------------------------------------------------------------
@router.get("/api/sensors/livox/segmentation")
def api_segmentation():
    """Semantic segmentation dạng binary.

    Binary format:
        [uint32 n]
        [float32 x, y, z, uint32 label] × n

    Labels: 0=ground, 1=wall, 2=obstacle, 3=ceiling, 4=unknown
    """
    data = semantic_segmentation.get_segmentation_binary()
    if data is None:
        return Response(content=b"", status_code=204)
    return Response(content=data, media_type="application/octet-stream")


@router.get("/api/sensors/livox/segmentation/labels")
def api_segmentation_labels():
    return JSONResponse(content=semantic_segmentation.get_labels_info())


# ---------------------------------------------------------------------------
# Pipeline Status
# ---------------------------------------------------------------------------
@router.get("/api/sensors/livox/processing/status")
def api_processing_status():
    """Tong hop trang thai toan bo processing pipeline."""
    return JSONResponse(content={
        "pipeline_active": True,
        "components": {
            "occupancy_grid": occupancy_grid.get_status(),
            "obstacle_detection": obstacle_detection.get_status(),
            "segmentation": semantic_segmentation.get_status(),
        },
        "livox": livox_ros2.get_status(),
    })
