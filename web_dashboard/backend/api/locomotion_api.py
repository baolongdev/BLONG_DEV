"""Walking, FSM and path-following endpoints.

Mutating routes require the per-tab operator token, except emergency stop,
which must always remain available. Policy rejections return HTTP 200 with
``ok=False`` because they are valid command outcomes rather than HTTP errors.
"""

from typing import Optional

from fastapi import APIRouter, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from drivers import locomotion, operator_lock, motion_calibration

router = APIRouter(tags=["locomotion"])


class VelocityRequest(BaseModel):
    vx: float = 0.0
    vy: float = 0.0
    omega: float = 0.0


class BumpRequest(BaseModel):
    dvx: float = 0.0
    dvy: float = 0.0
    domega: float = 0.0


class FsmRequest(BaseModel):
    fsm_id: int


@router.get("/api/locomotion/status")
def api_status():
    """Trạng thái đầy đủ: armed, FSM, vận tốc, follower, policy. An toàn để poll."""
    return JSONResponse(content=locomotion.get_status())


@router.get("/api/locomotion/calibration")
def api_calibration():
    """Read-only velocity calibration currently applied by the backend."""
    return JSONResponse(content=motion_calibration.snapshot())


@router.post("/api/locomotion/arm")
def api_arm(x_operator_token: Optional[str] = Header(None, alias="X-Operator-Token")):
    gate = operator_lock.try_acquire(x_operator_token)
    if not gate["ok"]:
        return JSONResponse(content=gate)
    return JSONResponse(content=locomotion.arm())


@router.post("/api/locomotion/disarm")
def api_disarm(x_operator_token: Optional[str] = Header(None, alias="X-Operator-Token")):
    gate = operator_lock.try_acquire(x_operator_token)
    if not gate["ok"]:
        return JSONResponse(content=gate)
    return JSONResponse(content=locomotion.disarm())


@router.post("/api/locomotion/estop")
def api_estop():
    # Emergency stop must remain available regardless of operator ownership.
    return JSONResponse(content=locomotion.estop())


@router.post("/api/locomotion/velocity")
def api_velocity(req: VelocityRequest,
                  x_operator_token: Optional[str] = Header(None, alias="X-Operator-Token")):
    gate = operator_lock.try_acquire(x_operator_token)
    if not gate["ok"]:
        return JSONResponse(content=gate)
    return JSONResponse(content=locomotion.set_velocity(req.vx, req.vy, req.omega))


@router.post("/api/locomotion/bump")
def api_bump(req: BumpRequest,
             x_operator_token: Optional[str] = Header(None, alias="X-Operator-Token")):
    gate = operator_lock.try_acquire(x_operator_token)
    if not gate["ok"]:
        return JSONResponse(content=gate)
    return JSONResponse(content=locomotion.bump(req.dvx, req.dvy, req.domega))


@router.post("/api/locomotion/fsm")
def api_fsm(req: FsmRequest,
            x_operator_token: Optional[str] = Header(None, alias="X-Operator-Token")):
    """Đổi FSM (1=damp, 4=stand, 500=walk/ready). Non-blocking: heartbeat
    thread làm round-trip, đọc kết quả ở /status hoặc /fsm/result."""
    gate = operator_lock.try_acquire(x_operator_token)
    if not gate["ok"]:
        return JSONResponse(content=gate)
    return JSONResponse(content=locomotion.request_fsm(req.fsm_id))


@router.get("/api/locomotion/fsm/list")
def api_fsm_list():
    """FSM bấm được (id, nhãn, mô tả, cờ nguy hiểm) + FSM đang ở.

    UI lấy danh sách từ đây thay vì hard-code số: thêm/bớt nút chỉ sửa một chỗ
    trong drivers/locomotion.py, và không thể lệch với danh sách trắng mà
    request_fsm() đang dùng để chặn.
    """
    return JSONResponse(content=locomotion.list_fsm())


@router.get("/api/locomotion/fsm/result")
def api_fsm_result():
    return JSONResponse(content=locomotion.fsm_result())


@router.post("/api/locomotion/follow")
def api_follow(x_operator_token: Optional[str] = Header(None, alias="X-Operator-Token")):
    """Đi theo đường đã chọn trên bản đồ 2D (thủ công — xem drivers/
    script_runner.py cho follow của kịch bản, owner khác nhau nên không giẫm
    lên nhau, xem docstring locomotion.py's _follow_owner)."""
    gate = operator_lock.try_acquire(x_operator_token)
    if not gate["ok"]:
        return JSONResponse(content=gate)
    return JSONResponse(content=locomotion.start_follow(owner="manual"))


@router.delete("/api/locomotion/follow")
def api_follow_stop(x_operator_token: Optional[str] = Header(None, alias="X-Operator-Token")):
    """owner="manual" — nếu kịch bản đang giữ follow thì KHÔNG dừng (no-op,
    vẫn ok=True), người dùng phải tự dừng kịch bản ở panel Kịch bản."""
    gate = operator_lock.try_acquire(x_operator_token)
    if not gate["ok"]:
        return JSONResponse(content=gate)
    return JSONResponse(content=locomotion.stop_follow(owner="manual"))


@router.get("/api/locomotion/operator/status")
def api_operator_status(x_operator_token: Optional[str] = Header(None, alias="X-Operator-Token")):
    """Read-only — ai đang giữ quyền điều khiển, tab gọi có phải là owner
    không (is_owner), và đã rảnh (idle_s) bao lâu. Không mutating, không gate."""
    return JSONResponse(content=operator_lock.status(x_operator_token))


@router.post("/api/locomotion/operator/take_over")
def api_operator_take_over(x_operator_token: Optional[str] = Header(None, alias="X-Operator-Token")):
    """Ép chiếm quyền điều khiển từ tab khác — frontend chỉ gọi route này sau
    khi người vận hành xác nhận qua AlertDialog 'Take control', biết rõ đang
    giành quyền từ ai đó khác."""
    return JSONResponse(content=operator_lock.take_over(x_operator_token))
