#!/usr/bin/env python3
"""
drivers/arm.py — Cử chỉ tay (G1ArmActionClient) cho G1 từ web dashboard.

ĐỘC LẬP với drivers/locomotion.py (walk): G1ArmActionClient (cử chỉ tay) và
LocoClient.Move() (vận tốc đi) dùng đường DDS khác nhau, arm_ctrl xác nhận
chạy song song được, không xung đột (docs/ARCHITECTURE.md của arm_ctrl:
"Walk + Realtime chạy song song trên DDS khác nhau — robot vừa đi vừa giữ
pose tay").

KHÔNG dùng arm_ctrl.controller.ArmActionController (khi driver này còn phụ
thuộc arm_ctrl — nay đã port hằng số cần thiết vào drivers/g1sdk/, xem dưới)
dù nó có sẵn mọi thứ này — ĐÃ THỬ và đo được nó làm HỎNG luôn việc đọc FSM
của locomotion.py: constructor của nó tự tạo thêm một LocoClient() +
MotionSwitcherClient() (chỉ dùng cho status()/fsm_id() mà driver này không
gọi tới), và chỉ riêng việc Init() cái LocoClient thứ hai đó — dù không hề
gọi RPC nào qua nó — cũng đủ làm GetFsmId của LocoClient CHÍNH (trong
locomotion.py) rơi từ ~63% thành công xuống 0% (đo tại chỗ: tắt driver này
thì FSM đọc được ổn định ~1 lần/giây như cũ, bật lên thì 15/15 lần liên tiếp
đều None). Nên ở đây tự dựng thẳng G1ArmActionClient — thứ DUY NHẤT thật sự
cần cho cử chỉ tay — bỏ qua hoàn toàn LocoClient/MotionSwitcherClient/
rt-lowstate-subscriber mà ArmActionController kéo theo.

=== POLICY ===

P1. CỔNG FSM — đọc CACHE của locomotion.py qua cached_fsm(), không tự mở
    client hỏi FSM (xem lý do ở trên). Luật "chỉ FSM sai đã biết mới chặn"
    lấy nguyên từ locomotion._fsm_gate(), áp lên VALID_ARM_ACTION_FSM (khác
    hằng số VALID_WALK_FSM dù giá trị hiện trùng — hai câu hỏi khác nhau,
    xem arm_ctrl/constants.py).

P2. KHÔNG BLOCKING ở HTTP handler. Một cử chỉ cần thả tay sau khi chạy phải
    time.sleep(hold) rồi mới ExecuteAction("release arm") — chạy trong thread
    riêng, API trả ngay "đang chạy", đọc kết quả qua status()/last_result
    (giống request_fsm()/fsm_result() ở locomotion.py).

P3. MỘT CỬ CHỈ MỘT LÚC. Cử chỉ mới trong khi cử chỉ cũ đang chạy (kể cả đang
    sleep chờ auto-release) bị từ chối — hai ExecuteAction() chồng lên nhau
    làm robot giật, không phải lỗi đáng lo nhưng không nên cho xảy ra.

P4. release() KHÔNG qua cổng busy/FSM — giống estop() ở locomotion.py, đây là
    hành động "về trạng thái an toàn", phải luôn bấm được.
"""

import os
import threading
import time
from typing import Optional, Tuple

from . import dds
from . import locomotion

# --- P1 (phần 2): cache cũ hơn ngưỡng này thì coi là CHƯA RÕ — cùng ngưỡng
# với locomotion.py vì đọc CHUNG một cache.
FSM_STALE_S = float(os.environ.get("WALK_FSM_STALE_S", "3.0"))
DEFAULT_HOLD_S = 2.0  # giữ cử chỉ bao lâu trước khi tự thả tay

# code=3104 là RPC lỡ nhịp (reply của ta bị đẩy khỏi queue dưới tải) — CÙNG mã
# lỗi và cùng nguyên nhân với _FSM_RETRY_CODE ở locomotion.py (xem giải thích
# chi tiết ở đó), không phải "cử chỉ bị từ chối". ExecuteAction() không tự gửi
# lại như SetFsmId của locomotion.py nên cử chỉ tay hay bị lỗi 3104 dù FSM
# đúng — retry ngay tại chỗ (đồng bộ, RPC này không mất giây nào để "hoàn
# thành vật lý" như đổi FSM nên không cần thread riêng như _fsm_retry_watch).
_RPC_RETRY_CODE = 3104
_RPC_RETRY_MAX = 2  # tổng số lần thử: 1 gốc + tối đa 1 lần gửi lại
_RPC_RETRY_DELAY_S = 0.3

_lock = threading.RLock()
_client = None                   # G1ArmActionClient | None
_err: Optional[str] = None

_busy = False                    # đang execute() (kể cả đang sleep chờ release)
_last_action: Optional[str] = None
_last_result: Optional[dict] = None

VALID_ARM_ACTION_FSM = {500, 501, 801}  # gán lại từ arm_ctrl khi start()
ACTION_MAP: dict = {}                    # {name: id} — gán khi start()
ACTIONS_NEED_RELEASE: set = set()        # {name, ...} — gán khi start()
_ACTIONS: list = []                      # [{"name":.., "id":..}, ...] cho API


def _import_arm_client():
    """Nạp G1ArmActionClient (unitree_sdk2py) + hằng số cử chỉ (g1sdk.constants,
    port nội bộ — không còn phụ thuộc arm_ctrl ngoài, xem drivers/g1sdk/).
    Không còn cần né sys.path (B1 cũ): g1sdk không tự chèn đường dẫn SDK nào."""
    dds.ensure_sdk_path()
    from unitree_sdk2py.g1.arm.g1_arm_action_client import G1ArmActionClient
    from .g1sdk import constants as ac_constants
    return G1ArmActionClient, ac_constants


def start(iface: Optional[str] = None) -> bool:
    """Tạo G1ArmActionClient. Trả False và ghi _err nếu lỗi.

    Không có khái niệm arm/disarm riêng như locomotion (P1 ở đó) — mọi cử chỉ
    đều qua cổng FSM (P1 ở đây), và robot chỉ thật sự cử động khi FSM đang ở
    Walk-family, không phải một cờ web tự đặt.
    """
    global _client, _err, VALID_ARM_ACTION_FSM, ACTION_MAP, ACTIONS_NEED_RELEASE, _ACTIONS
    with _lock:
        if _client is not None:
            return True
        ok, err = dds.ensure_factory(iface)
        if not ok:
            _err = f"DDS chưa sẵn sàng: {err}"
            print(f"[arm] {_err}")
            return False
        try:
            G1ArmActionClient, ac = _import_arm_client()
            VALID_ARM_ACTION_FSM = set(ac.VALID_ARM_ACTION_FSM)
            ACTION_MAP = dict(ac.ACTION_MAP)
            ACTIONS_NEED_RELEASE = set(ac.ACTIONS_NEED_RELEASE)
            with dds.entity_lock:
                client = G1ArmActionClient()
                client.SetTimeout(10.0)
                client.Init()
            _ACTIONS = [
                {"name": n, "id": i}
                for n, i in sorted(ACTION_MAP.items(), key=lambda x: x[1])
            ]
            _client = client
            _err = None
            print(f"[arm] ready on {iface} ({len(_ACTIONS)} cử chỉ)")
            return True
        except Exception as e:
            _err = f"{type(e).__name__}: {e}"
            print(f"[arm] init failed: {_err}")
            return False


def stop():
    global _client
    with _lock:
        _client = None


def list_actions() -> dict:
    if _client is None:
        return {"ok": False, "error": _err or "chưa khởi tạo arm", "actions": []}
    return {"ok": True, "actions": _ACTIONS}


def _fsm_gate() -> Tuple[bool, Optional[int], str]:
    """P1. (cho_phep, fsm, canh_bao) — dùng chung locomotion.arm_action_fsm_gate()
    với joint_control.py (trước đây hai file chép tay logic này y hệt nhau,
    có thể lệch nhau nếu chỉ sửa một bên)."""
    return locomotion.arm_action_fsm_gate(
        VALID_ARM_ACTION_FSM, FSM_STALE_S, "không nhận cử chỉ tay",
    )


def _joint_control_engaged() -> bool:
    """Import trễ (KHÔNG ở đầu file) — joint_control.py cũng cần hỏi ngược
    lại arm.py (đang chạy cử chỉ không), import thẳng ở đầu hai file sẽ vòng
    lặp lẫn nhau (circular import)."""
    from . import joint_control
    return joint_control.is_engaged()


def status() -> dict:
    if _client is None:
        return {"ok": False, "ready": False, "error": _err or "chưa khởi tạo arm"}
    ok, fsm, msg = _fsm_gate()
    with _lock:
        busy, last_action, last_result = _busy, _last_action, _last_result
    jc_engaged = _joint_control_engaged()
    return {
        "ok": True, "ready": True,
        # fsm_ok = ok THẲNG (không "and not msg"): _fsm_gate() đã trả ok=True
        # cho cả FSM hợp lệ LẪN FSM chưa rõ/cache cũ (msg="[FSM chưa rõ]",
        # chỉ là cảnh báo — xem docstring _fsm_gate() ở locomotion.py). Gộp
        # "and not msg" vào đây từng làm fsm_ok=False bất cứ khi nào cache
        # FSM quá 3s (WALK_FSM_STALE_S) dù FSM thật vẫn đang hợp lệ, nên
        # ArmControl.jsx tưởng bị chặn thật và khoá hết nút cử chỉ.
        "fsm": fsm, "fsm_ok": ok,
        "warning": msg or None,
        "busy": busy, "last_action": last_action, "last_result": last_result,
        # Đang Engage bên "Khớp tay" (joint_control.py, arm_sdk giữ cứng
        # khớp) — cử chỉ dựng sẵn cùng nhắm khớp vật lý giống nhau, chạy
        # song song dễ giằng co (xem docstring joint_control.py). Chặn ở
        # request_execute(); field này để UI khoá nút + giải thích lý do.
        "joint_control_engaged": jc_engaged,
    }


def _execute_action_id(action_id: int) -> int:
    code = _client.ExecuteAction(action_id)
    for attempt in range(1, _RPC_RETRY_MAX):
        if code != _RPC_RETRY_CODE:
            break
        time.sleep(_RPC_RETRY_DELAY_S)
        print(f"[arm] action {action_id}: code={_RPC_RETRY_CODE} (RPC lỡ nhịp) — gửi lại lần {attempt + 1}")
        code = _client.ExecuteAction(action_id)
    return code if code is not None else -1


def _run_execute(name: str):
    """Chạy trong thread riêng — copy logic execute() của
    arm_ctrl.controller.ArmActionController (auto-release sau `hold` giây cho
    cử chỉ cần thả tay), KHÔNG gọi qua class đó (xem docstring module)."""
    global _busy, _last_result
    try:
        aid = ACTION_MAP[name]
        code = _execute_action_id(aid)
        if code == 0 and name in ACTIONS_NEED_RELEASE and name != "release arm":
            time.sleep(DEFAULT_HOLD_S)
            code = _execute_action_id(ACTION_MAP["release arm"])
        result = {"ok": code == 0, "action": name, "code": code}
    except Exception as e:
        result = {"ok": False, "action": name, "error": str(e)}
    with _lock:
        _last_result = result
        _busy = False


def request_execute(name: str) -> dict:
    """P2/P3. Chạy 1 cử chỉ. NON-BLOCKING — đọc kết quả qua status().last_result.

    locomotion.arm_joint_ownership_lock bọc ngoài _lock: đóng khe TOCTOU với
    joint_control.engage() (xem docstring lock đó) — kiểm tra
    _joint_control_engaged() rồi đặt _busy=True phải atomic với kiểm tra
    tương ứng ở bên joint_control.py."""
    global _busy, _last_action, _last_result
    with locomotion.arm_joint_ownership_lock, _lock:
        if _client is None:
            return {"ok": False, "error": _err or "chưa khởi tạo arm"}
        if name not in ACTION_MAP:
            return {"ok": False,
                    "error": f"cử chỉ '{name}' không có — dùng /api/arm/actions"}
        if _busy:
            return {"ok": False, "error": f"đang chạy '{_last_action}' — chờ xong"}
        if _joint_control_engaged():
            return {"ok": False, "error": (
                "Đang ở chế độ chỉnh khớp (panel Khớp tay đang Engage) — "
                "Release bên đó trước khi dùng cử chỉ."
            )}
        can, _fsm, msg = _fsm_gate()
        if not can:
            return {"ok": False, "error": msg}
        _busy = True
        _last_action = name
        _last_result = None
    threading.Thread(target=_run_execute, args=(name,), daemon=True).start()
    return {"ok": True, "started": name, "warning": msg or None}


def release() -> dict:
    """P4. Thả tay về nghỉ — không qua cổng busy/FSM, luôn chạy được."""
    if _client is None:
        return {"ok": False, "error": _err or "chưa khởi tạo arm"}
    try:
        code = _execute_action_id(ACTION_MAP["release arm"])
        return {"ok": code == 0, "code": code}
    except Exception as e:
        return {"ok": False, "error": str(e)}
