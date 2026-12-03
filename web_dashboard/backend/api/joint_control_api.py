"""
joint_control_api.py — Endpoint điều khiển từng khớp tay thời gian thực
(ArmJointController, rt/arm_sdk), độc lập với locomotion và arm_api (cử chỉ
dựng sẵn). EO (waist, 12-14) luôn ở chế độ giữ (hold) — không nhận target qua
/api/joints/target, chỉ chỉnh được kp/kd giữ qua /api/joints/waist_gains, xem
drivers/joint_control.py.

    GET    /api/joints/status      — trạng thái + vị trí đo được/target từng khớp tay + kp/kd eo
    POST   /api/joints/engage      — bật arm_sdk (ramp weight 0→1, ~3s, non-blocking)
    POST   /api/joints/release     — thả về thả lỏng (ramp weight 1→0), luôn chạy được
    POST   /api/joints/target      — đặt góc muốn tới cho MỘT khớp tay (15-28)
    POST   /api/joints/pose-target — ramp đồng bộ một nhóm khớp tới pose IK tuỳ ý
    POST   /api/joints/waist_gains — đổi kp/kd giữ eo (12-14) khi đang engage — không di chuyển eo
    GET    /api/joints/poses            — danh sách tư thế đã lưu (dùng chung
                                           panel Khớp tay + trang Arm IK)
    POST   /api/joints/poses            — lưu tư thế: không kèm `targets` thì
                                           lưu vị trí đo được (cần đang engage,
                                           panel Khớp tay dùng); có `targets`
                                           thì lưu thẳng các góc đó, không cần
                                           engage (trang Arm IK dùng)
    DELETE /api/joints/poses/{name}     — xoá một tư thế đã lưu
    POST   /api/joints/poses/goto       — di chuyển cả 14 khớp tay tới tư thế đã lưu
"""

from typing import Dict, Optional

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from drivers import joint_control

router = APIRouter(tags=["joints"])


class TargetRequest(BaseModel):
    joint_id: int
    q: float
    relative: bool = False


class WaistGainsRequest(BaseModel):
    kp: float
    kd: float


class PoseSaveRequest(BaseModel):
    name: str
    targets: Optional[Dict[int, float]] = None


class PoseGotoRequest(BaseModel):
    name: str


class PoseTargetRequest(BaseModel):
    targets: Dict[int, float]
    duration_s: float = 1.5


@router.get("/api/joints/status")
def api_joints_status():
    return JSONResponse(content=joint_control.status())


@router.post("/api/joints/engage")
def api_joints_engage():
    return JSONResponse(content=joint_control.engage())


@router.post("/api/joints/release")
def api_joints_release():
    return JSONResponse(content=joint_control.release())


@router.post("/api/joints/payload/unloaded")
def api_joints_payload_unloaded():
    return JSONResponse(content=joint_control.confirm_box_unloaded())


@router.post("/api/joints/target")
def api_joints_target(req: TargetRequest):
    return JSONResponse(content=joint_control.set_target(req.joint_id, req.q, req.relative))


@router.post("/api/joints/waist_gains")
def api_joints_waist_gains(req: WaistGainsRequest):
    return JSONResponse(content=joint_control.set_waist_gains(req.kp, req.kd))


@router.get("/api/joints/poses")
def api_joints_poses_list():
    return JSONResponse(content=joint_control.list_poses())


@router.post("/api/joints/poses")
def api_joints_poses_save(req: PoseSaveRequest):
    return JSONResponse(content=joint_control.save_pose(req.name, req.targets))


@router.delete("/api/joints/poses/{name}")
def api_joints_poses_delete(name: str):
    return JSONResponse(content=joint_control.delete_pose(name))


@router.post("/api/joints/poses/goto")
def api_joints_poses_goto(req: PoseGotoRequest):
    return JSONResponse(content=joint_control.goto_pose(req.name))


@router.post("/api/joints/pose-target")
def api_joints_pose_target(req: PoseTargetRequest):
    """Di chuyển đồng bộ một nhóm khớp tay tới pose IK tuỳ ý."""
    return JSONResponse(content=joint_control.goto_targets(req.targets, req.duration_s))
