"""
hand_api.py — Endpoint điều khiển tay Inspire RH56DFQ (rt/inspire/cmd,
rt/inspire/state), độc lập với joint_control_api (rt/arm_sdk, khớp vai/khuỷu/
cổ tay). Xem drivers/inspire_hand.py.

    GET    /api/hand/status   — trạng thái + vị trí đo được/target từng ngón
    POST   /api/hand/engage   — bật publish loop tay (non-blocking)
    POST   /api/hand/release  — thả tay (dừng publish loop), luôn chạy được
    POST   /api/hand/finger   — đặt vị trí MỘT ngón [0, 1]
    POST   /api/hand/hand     — đặt cả 6 ngón MỘT tay
    POST   /api/hand/preset   — áp preset pose (open/close/pinch/...)
"""

from typing import List, Optional

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from drivers import inspire_hand

router = APIRouter(tags=["hand"])


class FingerRequest(BaseModel):
    side: str
    finger: str
    position: float


class HandRequest(BaseModel):
    side: str
    positions: List[float]


class PresetRequest(BaseModel):
    name: str
    side: Optional[str] = None
    duration_s: float = 0.5


@router.get("/api/hand/status")
def api_hand_status():
    return JSONResponse(content=inspire_hand.status())


@router.post("/api/hand/engage")
def api_hand_engage():
    return JSONResponse(content=inspire_hand.engage())


@router.post("/api/hand/release")
def api_hand_release():
    return JSONResponse(content=inspire_hand.release())


@router.post("/api/hand/finger")
def api_hand_finger(req: FingerRequest):
    return JSONResponse(content=inspire_hand.set_finger(req.side, req.finger, req.position))


@router.post("/api/hand/hand")
def api_hand_hand(req: HandRequest):
    return JSONResponse(content=inspire_hand.set_hand(req.side, req.positions))


@router.post("/api/hand/preset")
def api_hand_preset(req: PresetRequest):
    return JSONResponse(content=inspire_hand.go_preset(req.name, req.side, req.duration_s))
