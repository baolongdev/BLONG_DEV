"""
arm_api.py — Endpoint cử chỉ tay (ArmActionController), độc lập với locomotion.

    GET  /api/arm/status     — trạng thái + FSM (đọc cache của locomotion,
                                KHÔNG tạo RPC GetFsmId thứ hai, xem drivers/arm.py)
    GET  /api/arm/actions    — danh sách cử chỉ bấm được
    POST /api/arm/execute    — chạy 1 cử chỉ (non-blocking, đọc /status để
                                biết đã xong/kết quả)
    POST /api/arm/release    — thả tay về nghỉ, luôn chạy được (giống estop)
"""

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from drivers import arm

router = APIRouter(tags=["arm"])


class ExecuteRequest(BaseModel):
    name: str


@router.get("/api/arm/status")
def api_arm_status():
    return JSONResponse(content=arm.status())


@router.get("/api/arm/actions")
def api_arm_actions():
    return JSONResponse(content=arm.list_actions())


@router.post("/api/arm/execute")
def api_arm_execute(req: ExecuteRequest):
    return JSONResponse(content=arm.request_execute(req.name))


@router.post("/api/arm/release")
def api_arm_release():
    return JSONResponse(content=arm.release())
