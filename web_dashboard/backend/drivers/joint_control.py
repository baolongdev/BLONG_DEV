#!/usr/bin/env python3
"""
drivers/joint_control.py — Điều khiển TỪNG KHỚP tay thời gian thực cho G1,
bọc arm_ctrl.joint_controller.ArmJointController (publish rt/arm_sdk, LowCmd
250Hz).

KHÁC HẲN drivers/arm.py: arm.py chạy cử chỉ DỰNG SẴN qua G1ArmActionClient
(một RPC, robot tự chạy animation). Ở đây gửi TARGET GÓC từng khớp
(vai/khuỷu/cổ tay trái+phải, id 15-28) liên tục — ArmJointController tự làm
mượt tốc độ đổi góc ở publish loop nền, HTTP handler chỉ cập nhật "muốn đi
đâu" (goal), không tự chờ robot đi tới.

EO (waist, id 12-14): LUÔN Ở CHẾ ĐỘ GIỮ (hold tại góc đo được lúc engage) —
KHÔNG nhận target/quay. Đã có lúc mở API đặt target thật cho eo (đã xác minh
robot này có eo 3 bậc tự do THẬT qua g1_29dof.urdf + ví dụ chính hãng
g1_arm7_sdk_dds_example.py), nhưng người dùng sau đó chọn bỏ hướng "quay eo"
đó — thay bằng chỉnh được kp/kd giữ (độ cứng/giảm chấn) lúc đang engage qua
set_waist_gains() (xem drivers/g1sdk/joint_controller.py). An toàn hơn quay
target vì không di chuyển khớp, chỉ đổi cách nó chống lại lực đẩy.

LƯU Ý XUNG ĐỘT: rt/arm_sdk là một control surface RIÊNG, không đụng RPC của
arm.py hay LocoClient của locomotion.py (khác kênh DDS hẳn) — nhưng CHÍNH
joint_controller.py tự cảnh báo không được chạy song song với publisher
rt/lowcmd/rt/arm_sdk KHÁC. Chưa kiểm chứng việc bấm cử chỉ (arm.py) trong lúc
đang engage() ở đây có làm robot "giằng co" hay không (hai đường lệnh khác
nhau cùng nhắm vào các khớp vật lý giống nhau) — coi là rủi ro chưa đo, không
tự chặn chéo giữa hai driver ở version này.

ĐO ĐƯỢC TRỰC TIẾP (rất quan trọng, quyết định cách module này khởi tạo): CHỈ
DỰNG ArmJointController thôi (constructor, CHƯA gọi .start()/engage) — tự
mở một ChannelSubscriber("rt/lowstate") RIÊNG, và lowstate trên robot này bắn
~1000Hz (đo bằng script độc lập: 12638 msg/12s). Bật driver này lúc khởi
động backend (module start(), như các driver khác) làm FSM RPC của
locomotion CHẾT HẲN — 30/30 lần đọc liên tục trong 30s đều fsm=None, so với
baseline không có driver này chỉ thỉnh thoảng trễ vài giây rồi tự phục hồi.
Cùng cơ chế tải CPU/GIL đã ghi ở locomotion._fsm_seen() (subscriber rt/lowstate
độc lập chạy MỘT MÌNH ở tiến trình riêng thì KHÔNG sao — 12638 msg/12s không
làm gì lạ — chỉ khi cộng dồn vào một tiến trình backend đã bận sẵn (camera,
LiDAR, occupancy, SSE, heartbeat FSM...) mới đủ tải để đẩy reply FSM ra khỏi
hàng đợi liên tục thay vì thỉnh thoảng).

VÌ VẬY: start() ở đây KHÔNG dựng ArmJointController — chỉ import lớp/hằng số
(rẻ, không mở DDS gì). ArmJointController CHỈ được dựng thật lúc engage()
(người dùng chủ động bấm), và bị .Close() cả publisher lẫn subscriber + huỷ
hẳn lúc release() xong — subscriber ~1000Hz chỉ tồn tại đúng trong lúc đang
engage, không phải suốt vòng đời backend. Hệ quả: status() không có vị trí
khớp đo được khi chưa engage (không trả giá DDS để đổi lấy con số hiển thị
lúc không ai dùng tính năng này) — VÀ trong lúc ĐANG engage, walk/e-stop vẫn
đang chịu rủi ro FSM-RPC-kém-tin-cậy y hệt như lúc dựng bên trên (chưa có
cách khắc phục triệt để, chỉ mới thu hẹp CỬA SỔ rủi ro xuống đúng lúc dùng
tính năng thay vì suốt phiên chạy backend).

=== POLICY (giống drivers/arm.py) ===

P1. CỔNG FSM — đọc cache CHUNG qua locomotion.cached_fsm(), áp
    VALID_ARM_ACTION_FSM lấy từ arm_ctrl.constants (cùng luật "chỉ FSM sai đã
    biết mới chặn" — xem arm.py/_fsm_gate()).

P2. engage()/release() KHÔNG BLOCKING ở HTTP handler — cả hai đều mất vài
    giây thật (ramp weight 0↔1 để không giật khớp), chạy trong thread riêng,
    đọc kết quả qua status().

P3. set_target() nhanh (trả response ngay), nhưng KHÔNG đặt goal tức thì —
    chạy một ramp mượt (S-curve smootherstep) trong thread riêng từ vị trí
    ĐANG publish (get_cmd_q()) tới góc đích trong ~0.35s, mỗi bước gọi
    set_joint() (đã tự kẹp theo giới hạn khớp Unitree G1 EDU). set_joint()
    thẳng (không ramp) sẽ nhảy tức thời rồi mới bị velocity-clamp của publish
    loop kéo dần tới — CHUYỂN ĐỘNG ĐỀU chứ không phải mượt (không có
    accel/decel). Gõ số mới trong lúc ramp cũ chưa xong: huỷ ramp cũ (đúng
    khớp đó thôi, các khớp khác không bị đụng — KHÔNG dùng
    ArmJointController.go_pose()/_ramp_to() vì nó ghi đè goal CỦA CẢ 14 khớp
    mỗi tick, hai lệnh go_pose() cho hai khớp khác nhau chạy chồng sẽ giẫm
    lên nhau).

P4. release() LUÔN bấm được kể cả đang busy (đang engage dở) — an toàn
    trước, giống estop()/arm.release(). Nếu đang engage() dở thì release()
    tự đợi engage() xong (cùng một _op_lock) rồi ramp xuống ngay sau đó,
    không cắt ngang nửa chừng (cắt khi weight>0 sẽ giật khớp thật).

P5. TƯ THẾ LƯU (save_pose/list_poses/delete_pose/goto_pose) — DÙNG CHUNG
    arm_ctrl.pose_store.PoseStore (~/.config/arm_ctrl/poses.json) thay vì tự
    quản một file riêng: người dùng đã lưu sẵn slot1-slot4/slot9 qua TUI của
    arm_ctrl — tự tạo file riêng ở đây sẽ khiến web dashboard không thấy
    được các tư thế đã có, và người dùng phải lưu lại hai lần ở hai chỗ.
    save_pose() lưu MEASURED_Q (get_measured_q(), không phải target_q) —
    khớp đúng ngữ nghĩa "save" của scripts/control.py (arm_ctrl): lưu vị trí
    THẬT SỰ đang ở đó, không phải góc vừa yêu cầu (có thể chưa đi tới hẳn).
    goto_pose() dùng THẲNG ArmJointController.go_pose() (khác set_target() ở
    P3: ở đây CHỦ Ý di chuyển nhiều khớp cùng lúc nên go_pose() là đúng công
    cụ, không phải tránh nó) — huỷ hết ramp lẻ từng khớp (P3) trước khi chạy
    để khỏi giẫm chân nhau.

    KHÁC CLI arm_ctrl một điểm CÓ CHỦ Ý: CLI cho save() mà KHÔNG cần
    jc.start()/engage (chỉ wait_lowstate() thụ động) — ở đây save_pose() vẫn
    đòi hỏi đang Engage, vì tạo dù chỉ một ArmJointController tạm để đọc
    lowstate một lần cũng đã mở lại đúng subscriber ~1000Hz gây hỏng FSM RPC
    (xem "ĐO ĐƯỢC TRỰC TIẾP" ở trên) — backend này đã có nhiều DDS subscriber
    khác chạy sẵn (camera, LiDAR...) nên rủi ro đó thật hơn hẳn so với lúc
    chạy CLI độc lập.
"""

import math
import os
import threading
import time
from typing import Dict, Optional

from . import dds
from . import locomotion

FSM_STALE_S = float(os.environ.get("WALK_FSM_STALE_S", "3.0"))

_lock = threading.RLock()          # bảo vệ state module (_ctrl, _busy, ...)
_op_lock = threading.Lock()        # serialize engage()/release() — không cho
                                    # hai ramp weight chạy chồng lên nhau
_ctrl = None                        # ArmJointController | None — CHỈ tồn tại
                                     # trong lúc engaged (xem docstring module)
_engage_queued = False              # engage thread đã được xếp hàng nhưng chưa lấy _op_lock
_iface: Optional[str] = None
_ArmJointController = None          # lớp đã import — sẵn sàng dựng lúc engage()
_err: Optional[str] = None

_busy = False                       # đang engage()/release() (ramp weight)
_engaged = False
_last_op: Optional[str] = None
_last_result: Optional[dict] = None
_payload_navigation = {"state": "unchanged", "profile": None, "error": None}


def payload_navigation_state() -> dict:
    """Small, hardware-free snapshot used to gate navigation during a grasp."""
    with _lock:
        return dict(_payload_navigation)


def acknowledge_payload_profile(profile: str) -> None:
    """Explicit footprint selection can recover a failed payload preparation.

    Never infer unloading from another arm pose or from arm SDK release.
    """
    with _lock:
        if _payload_navigation["state"] == "pending":
            return  # The grasp worker owns this transition until it finishes.
        _payload_navigation.update(state="ready", profile=profile, error=None)


def confirm_box_unloaded() -> dict:
    """Operator explicitly confirms unloading; update navigation only."""
    global _busy, _last_op, _last_result, _pose_abort
    with _lock:
        if _busy or _payload_navigation["state"] == "pending":
            return {"ok": False, "error": "Đang thực hiện thao tác khác — chờ xong trước khi đổi chế độ"}
        abort = threading.Event()
        _busy, _last_op, _last_result, _pose_abort = True, "payload_unloaded", None, abort
        _payload_navigation.update(state="pending", error=None)
    try:
        from drivers import managed_motion
        stopped = managed_motion.cancel_nav_goal()
        if not stopped.get("ok"):
            raise RuntimeError(stopped.get("error") or "Chưa dừng được goal hiện tại")
        navigation = managed_motion.set_footprint_profile(
            "robot", stop_event=abort, refresh_costmaps=True)
        if not navigation.get("ok"):
            raise RuntimeError(navigation.get("error") or "Chưa cập nhật được vùng robot không thùng")
        if abort.is_set():
            raise RuntimeError("Đổi chế độ không thùng đã bị hủy")
        result = {"ok": True, "op": "payload_unloaded", "profile": "robot"}
    except Exception as error:
        result = {"ok": False, "op": "payload_unloaded", "error": str(error)}
    with _lock:
        _payload_navigation.update(
            state="ready" if result["ok"] else "failed",
            profile="robot" if result["ok"] else _payload_navigation.get("profile"),
            error=None if result["ok"] else result["error"])
        if _last_op == "payload_unloaded":
            _last_result, _busy, _pose_abort = result, False, None
    return result

VALID_ARM_ACTION_FSM = {500, 501, 801}  # gán lại từ arm_ctrl khi start()
ARM_JOINT_IDS: list = []
WAIST_JOINT_IDS: list = []
JOINT_LABELS: dict = {}
JOINT_LIMITS: dict = {}   # {id: (lo, hi)} rad — CÙNG bảng ArmJointController
                          # dùng để kẹp thật (set_joint()/clip_joint()), cho
                          # frontend vẽ slider đúng khoảng thay vì đoán mò.

# Ramp mượt cho set_target() — xem P3. Mỗi khớp một Event riêng để huỷ ramp
# CŨ của ĐÚNG khớp đó khi có target mới, không đụng ramp của khớp khác.
_RAMP_DURATION_S = float(os.environ.get("JOINT_RAMP_S", "0.35"))
_RAMP_TICK_S = 0.01
_ramp_abort: dict = {}    # {id: threading.Event}
_pose_abort: Optional[threading.Event] = None


def _import_joint_ctrl():
    """Nạp ArmJointController (g1sdk, port nội bộ — không còn phụ thuộc
    arm_ctrl ngoài, xem drivers/g1sdk/) + hằng số."""
    dds.ensure_sdk_path()
    from .g1sdk.joint_controller import ArmJointController
    from .g1sdk import constants as ac_constants
    return ArmJointController, ac_constants


def _import_pose_store():
    """Nạp PoseStore (g1sdk, port nội bộ) — vẫn đọc/ghi CHUNG file
    ~/.config/arm_ctrl/poses.json (giữ nguyên đường dẫn cũ có chủ đích, xem
    g1sdk/pose_store.py's DEFAULT_STORE_PATH) để không mất tư thế người dùng
    đã lưu qua CLI/TUI arm_ctrl trước đây. Tạo PoseStore() MỚI mỗi lần gọi
    (rẻ — chỉ đọc file) thay vì giữ instance dùng chung, để luôn thấy đúng
    nội dung file mới nhất kể cả khi TUI/CLI arm_ctrl vừa sửa file từ tiến
    trình khác."""
    from .g1sdk.pose_store import PoseStore
    return PoseStore


def start(iface: Optional[str] = None) -> bool:
    """CHỈ import lớp/hằng số + init DDS factory chung — KHÔNG dựng
    ArmJointController (xem "ĐO ĐƯỢC TRỰC TIẾP" ở docstring module: dựng nó
    thôi, chưa engage, đã đủ mở subscriber rt/lowstate ~1000Hz làm chết FSM
    RPC của locomotion). Instance thật chỉ sinh ra lúc engage()."""
    global _iface, _ArmJointController, _err
    global VALID_ARM_ACTION_FSM, ARM_JOINT_IDS, WAIST_JOINT_IDS, JOINT_LABELS, JOINT_LIMITS
    with _lock:
        if _ArmJointController is not None:
            return True
        ok, err = dds.ensure_factory(iface)
        if not ok:
            _err = f"DDS chưa sẵn sàng: {err}"
            print(f"[joints] {_err}")
            return False
        try:
            ArmJointController, ac = _import_joint_ctrl()
            VALID_ARM_ACTION_FSM = set(ac.VALID_ARM_ACTION_FSM)
            ARM_JOINT_IDS = list(ac.ARM_JOINT_IDS)
            WAIST_JOINT_IDS = list(ac.WAIST_JOINT_IDS)
            JOINT_LABELS = dict(zip(ac.ARM_JOINT_IDS, ac.ARM_JOINT_NAMES))
            JOINT_LABELS.update(zip(ac.WAIST_JOINT_IDS, ac.WAIST_JOINT_NAMES))
            # JOINT_LIMITS_RAD (bảng "hiệu lực" ArmJointController thật sự
            # dùng để kẹp) chỉ phủ tay (15-28) — eo lấy từ bảng đầy đủ
            # G1_JOINT_LIMITS_RAD, dùng để hiển thị vị trí giữ cho frontend
            # (eo không nhận target nên bảng này KHÔNG dùng để kẹp gì cho eo).
            JOINT_LIMITS = {
                i: tuple(ac.JOINT_LIMITS_RAD.get(i) or ac.G1_JOINT_LIMITS_RAD[i])
                for i in ac.ARM_JOINT_IDS + ac.WAIST_JOINT_IDS
            }
            _iface = iface
            _ArmJointController = ArmJointController
            _err = None
            print(f"[joints] sẵn sàng trên {iface} ({len(ARM_JOINT_IDS)} khớp tay, eo giữ nguyên) "
                  f"— CHƯA mở DDS, chờ engage()")
            return True
        except Exception as e:
            _err = f"{type(e).__name__}: {e}"
            print(f"[joints] init failed: {_err}")
            return False


def _close_ctrl_locked(ctrl) -> None:
    """Đóng hẳn publisher/subscriber DDS của một instance — KHÔNG có API công
    khai cho việc này ở ArmJointController (stop() chỉ dừng publish thread,
    không Close() channel), nên gọi thẳng _pub/_sub (thuộc tính "riêng" theo
    quy ước, không phải thật sự private trong Python) — xem "ĐO ĐƯỢC TRỰC
    TIẾP" ở docstring module: không Close() thì subscriber ~1000Hz vẫn sống
    tới hết vòng đời backend dù đã release()."""
    try:
        ctrl._sub.Close()
    except Exception as e:
        print(f"[joints] lỗi đóng subscriber: {e}")
    try:
        ctrl._pub.Close()
    except Exception as e:
        print(f"[joints] lỗi đóng publisher: {e}")


def stop():
    """Dừng hẳn (gọi lúc tắt backend) — release() AN TOÀN, ĐỒNG BỘ nếu đang
    engage (không cắt ngang lúc weight>0 — giật khớp thật), Close() DDS rồi
    bỏ instance.

    Khác release() (API cho người dùng, chạy thread riêng để trả response
    ngay): đây là đường tắt máy nên gọi thẳng và CHỜ XONG luôn — không phát
    sinh race giữa thread release() nền còn cầm _ctrl và dòng này xoá _ctrl
    dưới nó. _op_lock đảm bảo đợi hết một engage()/release() đang chạy dở
    (nếu có) mới bắt đầu.
    """
    global _ctrl, _busy, _engaged, _pose_abort
    with _op_lock:
        if _pose_abort is not None:
            _pose_abort.set()
        ctrl = _ctrl
        if ctrl is not None:
            if _engaged:
                try:
                    ctrl.stop(release=True, release_s=2.0)
                except Exception as e:
                    # Cùng kiểu retry-một-lần với _run_release()/arm_ctrl
                    # tui_arrows.py — tắt backend không được bỏ mặc khớp cứng.
                    print(f"[joints] lỗi release lúc tắt: {e} — thử lại release_s=1.0")
                    try:
                        ctrl.stop(release=True, release_s=1.0)
                    except Exception as e2:
                        print(f"[joints] thử lại vẫn lỗi: {e2}")
            _close_ctrl_locked(ctrl)
        with _lock:
            _engaged = False
            _busy = False
            _ctrl = None
            _pose_abort = None


def is_engaged() -> bool:
    """Cho driver KHÁC (arm.py) hỏi — đang engage() (weight arm_sdk > 0, giữ
    cứng khớp tay) thì cử chỉ dựng sẵn (G1ArmActionClient) và điều khiển khớp
    thô (arm_sdk) cùng nhắm vào các khớp vật lý giống nhau, chạy song song dễ
    "giằng co". Đọc cờ đơn giản, không lock nặng — _engaged chỉ đổi ở
    engage()/release(), đọc lệch một nhịp không hại gì (rồi request sau sẽ
    thấy đúng)."""
    return _engaged


def _fsm_gate():
    """P1 — dùng chung locomotion.arm_action_fsm_gate() với arm.py (trước đây
    hai file chép tay logic này y hệt nhau, có thể lệch nhau nếu chỉ sửa một
    bên)."""
    return locomotion.arm_action_fsm_gate(
        VALID_ARM_ACTION_FSM, FSM_STALE_S, "không nhận điều khiển khớp",
    )


def status() -> dict:
    if _ArmJointController is None:
        return {"ok": False, "ready": False, "error": _err or "chưa khởi tạo joint control"}
    ok, fsm, msg = _fsm_gate()
    with _lock:
        busy, engaged, last_op, last_result, ctrl = _busy, _engaged, _last_op, _last_result, _ctrl
        payload_navigation = dict(_payload_navigation)
    # measured/target/waist CHỈ có khi đang engaged — ArmJointController (và
    # subscriber rt/lowstate ~1000Hz của nó) chỉ tồn tại trong lúc đó (xem
    # docstring module). Không trả giá DDS để đổi lấy số hiển thị lúc rảnh.
    measured = (ctrl.get_measured_q() or {}) if ctrl is not None else {}
    target = ctrl.get_target_q() if (ctrl is not None and engaged) else {}
    waist_hold = ctrl.get_waist_hold() if (ctrl is not None and engaged) else {}
    waist_measured = (ctrl.get_measured_waist() or {}) if ctrl is not None else {}
    waist_kp, waist_kd = ctrl.get_waist_gains() if (ctrl is not None and engaged) else (None, None)
    return {
        "ok": True, "ready": True,
        "fsm": fsm, "fsm_ok": ok,   # ok THẲNG, không "and not msg" — xem arm.py cùng lỗi đã sửa
        "warning": msg or None,
        "busy": busy, "engaged": engaged,
        "last_op": last_op, "last_result": last_result,
        "payload_navigation": payload_navigation,
        "joints": {
            str(i): {
                "label": JOINT_LABELS.get(i, str(i)),
                "measured": measured.get(i),
                "target": target.get(i),
                "limits": JOINT_LIMITS.get(i),
            }
            for i in ARM_JOINT_IDS
        },
        "waist": {
            str(i): {
                "label": JOINT_LABELS.get(i, str(i)),
                "measured": waist_measured.get(i),
                "hold": waist_hold.get(i),
                "limits": JOINT_LIMITS.get(i),
            }
            for i in WAIST_JOINT_IDS
        },
        "waist_gains": {"kp": waist_kp, "kd": waist_kd} if engaged else None,
    }


def _run_engage():
    """Dựng ArmJointController THẬT ở đây (không phải ở start()) rồi mới
    .start() nó — xem docstring module cho lý do dời việc này ra khỏi
    start(). Nếu constructor lỗi thì KHÔNG có instance nào tồn tại (đỡ phải
    dọn) — khác lỗi ở .start() (instance đã sống, phải Close() lại)."""
    global _busy, _engaged, _last_result, _ctrl, _engage_queued
    with _op_lock:
        with _lock:
            _engage_queued = False
        ctrl = None
        try:
            with dds.entity_lock:
                # init_factory=False: dds.ensure_factory() ở start() đã init
                # ChannelFactoryInitialize cho CẢ TIẾN TRÌNH rồi (xem
                # dds.ensure_factory() docstring: gọi lần 2 raise).
                #
                # Eo (waist) luôn ở chế độ giữ (hold) — không có lock_waist
                # nữa, xem docstring module + g1sdk/joint_controller.py.
                ctrl = _ArmJointController(network=_iface, init_factory=False)
            ctrl.start(timeout=3.0)
            with _lock:
                _ctrl = ctrl
                _engaged = True
            result = {"ok": True, "op": "engage"}
        except Exception as e:
            if ctrl is not None:
                _close_ctrl_locked(ctrl)
            result = {"ok": False, "op": "engage", "error": str(e)}
        with _lock:
            _last_result = result
            _busy = False


def _arm_gesture_busy() -> bool:
    """Import trễ — xem arm._joint_control_engaged() cho lý do (vòng lặp
    import nếu để ở đầu file)."""
    from . import arm
    return arm.status().get("busy", False)


def engage() -> dict:
    """P1/P2. Bật arm_sdk (ramp weight 0→1, ~3s) — khoá tay ở đúng tư thế hiện
    tại rồi mới cho set_target() di chuyển tiếp. NON-BLOCKING. Dựng
    ArmJointController THẬT ngay trong lúc này (xem _run_engage) — trước đó
    (module mới start()) chưa có DDS gì mở cho joint control cả."""
    # locomotion.arm_joint_ownership_lock bọc ngoài _lock: đóng khe TOCTOU với
    # arm.request_execute() (xem docstring lock đó) — kiểm tra
    # _arm_gesture_busy() rồi đặt _busy=True phải atomic với kiểm tra tương
    # ứng ở bên arm.py.
    global _busy, _last_op, _last_result, _engage_queued
    with locomotion.arm_joint_ownership_lock, _lock:
        if _ArmJointController is None:
            return {"ok": False, "error": _err or "chưa khởi tạo joint control"}
        if _engaged:
            return {"ok": False, "error": "đã engage rồi"}
        if _busy:
            return {"ok": False, "error": f"đang chạy '{_last_op}' — chờ xong"}
        if _arm_gesture_busy():
            return {"ok": False, "error": (
                "Đang chạy cử chỉ tay (panel Tay) — chờ xong hoặc bấm Thả tay "
                "trước khi Engage."
            )}
        can, _fsm, msg = _fsm_gate()
        if not can:
            return {"ok": False, "error": msg}
        _busy = True
        _last_op = "engage"
        _last_result = None
        _engage_queued = True
    threading.Thread(target=_run_engage, daemon=True).start()
    return {"ok": True, "started": "engage", "warning": msg or None}


def _run_release():
    """Sau khi .stop() ramp weight xong: Close() hẳn publisher/subscriber rồi
    bỏ _ctrl — subscriber rt/lowstate ~1000Hz chỉ được sống trong lúc engaged
    (xem "ĐO ĐƯỢC TRỰC TIẾP" ở docstring module), không phải tới hết đời
    backend. Việc huỷ ramp set_target() lẻ từng khớp làm ở release() (đồng
    bộ, ngay khi bấm nút) — không lặp lại ở đây, xem comment ở đó."""
    global _busy, _engaged, _last_result, _ctrl, _pose_abort
    # engage() marks the worker before spawning it. If Release wins the
    # scheduler race, wait outside _op_lock so the engage worker can acquire
    # the lock, finish constructing the controller, and be released safely.
    while True:
        with _lock:
            queued = _engage_queued
        if not queued:
            break
        time.sleep(0.02)
    with _op_lock:
        ctrl = _ctrl
        if ctrl is None:
            # engage() vừa lỗi NGAY TRONG LÚC dựng ArmJointController (chưa
            # kịp gán _ctrl) mà release() vẫn được gọi trong khe hở đó —
            # không có gì để dừng/đóng, chỉ cần dọn cờ busy.
            with _lock:
                _engaged = False
                _last_result = {"ok": True, "op": "release", "note": "chưa từng engage"}
                _busy = False
            return
        try:
            ctrl.stop(release=True, release_s=3.0)
            result = {"ok": True, "op": "release"}
        except Exception as e:
            # Giống hệt arm_ctrl/tui_arrows.py lúc thoát (finally:): stop() tự
            # nó lỗi (vd DDS write giữa chừng ramp) thì thử lại NGAY một lần,
            # release_s ngắn hơn (2.0s) — không được bỏ mặc khớp cứng ở
            # weight gần 1 chỉ vì một lần lỗi thoáng qua.
            print(f"[joints] WARN release: {e} — thử lại release_s=2.0")
            try:
                ctrl.stop(release=True, release_s=2.0)
                result = {"ok": True, "op": "release", "note": "thử lại lần 2 mới thành công"}
            except Exception as e2:
                result = {"ok": False, "op": "release", "error": f"{e} (thử lại vẫn lỗi: {e2})"}
        _close_ctrl_locked(ctrl)
        with _lock:
            _ctrl = None
            _engaged = False
            _last_result = result
            _busy = False
            _pose_abort = None


def release() -> dict:
    """P4. Thả tay về thả lỏng — đóng băng vị trí, giữ NGUYÊN TOÀN QUYỀN
    (weight=1, kp/kd bình thường) thêm DEFAULT_RELEASE_SETTLE_S giây (mặc
    định 5s) cho khớp đứng yên hẳn (đặc biệt nếu vừa set_target() một khớp
    rồi bấm Release ngay, đo được lúc đóng băng có thể chưa ổn định), rồi mới
    ramp weight 1→0 (~3s) — xem ArmJointController.stop() ở g1sdk. KHÔNG qua
    cổng busy/FSM, luôn nhận request. Nếu đang engage() dở thì tự đợi
    (_op_lock) xong rồi mới release — không cắt ngang lúc weight>0 (giật khớp)."""
    global _busy, _last_op, _pose_abort
    with _lock:
        if _ArmJointController is None:
            return {"ok": False, "error": _err or "chưa khởi tạo joint control"}
        if not _engaged and not _busy:
            return {"ok": False, "error": "chưa engage"}
        # Huỷ NGAY (đồng bộ, không chờ _op_lock) mọi ramp set_target() lẻ
        # từng khớp còn đang chạy dở — nếu vừa gõ số xong bấm Release liền,
        # ramp cũ (chưa hết ~0.35s) vẫn tự gọi set_joint() ghi đè _q_goal,
        # giẫm lên _freeze_at_measured() của ctrl.stop() (nghĩ là giữ yên
        # nhưng ramp cũ vẫn kéo khớp đi tiếp theo target CŨ) — đúng kiểu
        # "release rồi khớp vẫn di chuyển, không thả lỏng" đã quan sát được.
        # set_target() đã tự chặn ramp MỚI ngay khi _busy=True bên dưới, chỉ
        # còn ramp ĐÃ SPAWN trước đó cần huỷ tay ở đây.
        for ev in _ramp_abort.values():
            ev.set()
        _ramp_abort.clear()
        if _pose_abort is not None:
            _pose_abort.set()
        _busy = True
        _last_op = "release"
    threading.Thread(target=_run_release, daemon=True).start()
    return {"ok": True, "started": "release"}


def _smootherstep(u: float) -> float:
    """C2 smooth 0→1 — cùng công thức arm_ctrl dùng cho go_pose() (êm hai đầu,
    không giật lúc bắt đầu/kết thúc ramp)."""
    u = 0.0 if u < 0.0 else (1.0 if u > 1.0 else u)
    return u * u * u * (u * (u * 6.0 - 15.0) + 10.0)


def _run_joint_ramp(ctrl, joint_id: int, target_q: float, abort_event: threading.Event):
    """Chạy trong thread riêng — nội suy mượt CHỈ joint_id này (tay, 15-28) từ
    vị trí đang publish tới target_q. abort_event báo có target MỚI cho ĐÚNG
    khớp này tới trước khi ramp xong — dừng ngay, nhường (ramp mới tự bắt đầu
    lại từ vị trí publish hiện tại, không cộng dồn/giật)."""
    try:
        cmd = ctrl.get_cmd_q() or {}
        start_q = cmd.get(joint_id, target_q)
        delta = target_q - start_q
        if abs(delta) < 1e-4:
            ctrl.set_joint(joint_id, target_q, warn=False)
            return
        t0 = time.monotonic()
        while True:
            if abort_event.is_set():
                return
            u = (time.monotonic() - t0) / _RAMP_DURATION_S
            if u >= 1.0:
                ctrl.set_joint(joint_id, target_q, warn=False)
                return
            ctrl.set_joint(joint_id, start_q + _smootherstep(u) * delta, warn=False)
            time.sleep(_RAMP_TICK_S)
    except Exception as e:
        print(f"[joints] lỗi ramp khớp {joint_id}: {e}")


def set_target(joint_id: int, q: float, relative: bool = False) -> dict:
    """P1/P3. Đặt góc muốn tới cho MỘT khớp tay (15-28) — trả q đã kẹp NGAY,
    nhưng khớp tự đi tới đó mượt qua _run_joint_ramp() ở thread riêng (xem
    P3), không nhảy tức thời. Eo (12-14) KHÔNG nhận target — dùng
    set_waist_gains() để chỉnh độ cứng/giảm chấn giữ, xem docstring module."""
    if _ArmJointController is None:
        return {"ok": False, "error": _err or "chưa khởi tạo joint control"}
    if not _engaged or _ctrl is None:
        return {"ok": False, "error": "chưa engage — bấm Engage trước"}
    if _busy:
        return {"ok": False, "error": f"đang chạy '{_last_op}' — chờ xong"}
    if joint_id not in ARM_JOINT_IDS:
        hint = " (eo không nhận target — dùng /api/joints/waist_gains)" if joint_id in WAIST_JOINT_IDS else ""
        return {"ok": False, "error": f"khớp {joint_id} không hợp lệ (cần 15-28){hint}"}
    can, _fsm, msg = _fsm_gate()
    if not can:
        return {"ok": False, "error": msg}
    ctrl = _ctrl
    lo, hi = JOINT_LIMITS.get(joint_id, (-3.14159265, 3.14159265))
    if relative:
        base = (ctrl.get_target_q() or {}).get(joint_id, 0.0)
        q_abs = base + float(q)
    else:
        q_abs = float(q)
    q_clip = max(lo, min(hi, q_abs))
    with _lock:
        old = _ramp_abort.get(joint_id)
        if old is not None:
            old.set()  # huỷ ramp CŨ của đúng khớp này — target mới hơn thắng
        ev = threading.Event()
        _ramp_abort[joint_id] = ev
    threading.Thread(
        target=_run_joint_ramp, args=(ctrl, joint_id, q_clip, ev), daemon=True,
    ).start()
    return {"ok": True, "joint_id": joint_id, "q": q_clip, "warning": msg or None}


def set_waist_gains(kp: float, kd: float) -> dict:
    """Đổi kp/kd giữ eo (12-14) khi đang engage — KHÔNG di chuyển eo, chỉ đổi
    độ cứng/giảm chấn của việc giữ nguyên vị trí (xem
    ArmJointController.set_waist_gains()). Không cần cổng FSM (P1) vì không
    phải actuation di chuyển khớp."""
    if _ArmJointController is None:
        return {"ok": False, "error": _err or "chưa khởi tạo joint control"}
    if not _engaged or _ctrl is None:
        return {"ok": False, "error": "chưa engage — bấm Engage trước"}
    kp_clip, kd_clip = _ctrl.set_waist_gains(kp, kd)
    return {"ok": True, "kp": kp_clip, "kd": kd_clip}


# --------------------------------------------------------------- tư thế lưu

def list_poses() -> dict:
    """Không cần engage — chỉ đọc file poses.json của arm_ctrl."""
    try:
        store = _import_pose_store()()
    except Exception as e:
        return {"ok": False, "error": str(e), "poses": {}}
    poses = {}
    for name in store.list_poses():
        qmap = store.get_pose_qmap(name) or {}
        poses[name] = {str(i): q for i, q in qmap.items()}
    return {"ok": True, "poses": poses}


def save_pose(name: str, targets: Optional[Dict[int, float]] = None) -> dict:
    """Lưu một tư thế vào tên `name` trong poses.json CHUNG với arm_ctrl, ghi
    đè nếu đã tồn tại — danh sách này dùng chung cho cả panel Khớp tay
    (JointControl.jsx, đọc measured) và trang Arm IK (nghiệm IK tính trước).

    - `targets` = None (mặc định, panel Khớp tay dùng): lưu MEASURED_Q
      (get_measured_q() — vị trí ĐANG THẬT SỰ ở đó, không phải target_q vừa
      yêu cầu). Cần đang engage (xem P5 vì sao khác CLI arm_ctrl ở điểm này).
    - `targets` được cung cấp (trang Arm IK dùng): lưu THẲNG các góc này —
      KHÔNG cần engage, vì nghiệm IK có thể tính trước khi tay thật tới đó.
      Khớp không có trong `targets` được lưu là 0.0.
    """
    name = (name or "").strip()
    if not name:
        return {"ok": False, "error": "chưa đặt tên tư thế"}
    if _ArmJointController is None:
        return {"ok": False, "error": _err or "chưa khởi tạo joint control"}

    if targets is not None:
        if not isinstance(targets, dict) or not targets:
            return {"ok": False, "error": "targets phải có ít nhất một khớp"}
        qmap: Dict[int, float] = {}
        for raw_id, raw_q in targets.items():
            try:
                joint_id = int(raw_id)
                q = float(raw_q)
            except (TypeError, ValueError):
                return {"ok": False, "error": f"target không hợp lệ: {raw_id!r}={raw_q!r}"}
            if joint_id not in ARM_JOINT_IDS:
                return {"ok": False, "error": f"khớp {joint_id} không hợp lệ (cần 15-28)"}
            if not math.isfinite(q):
                return {"ok": False, "error": f"góc khớp {joint_id} phải là số hữu hạn"}
            lo, hi = JOINT_LIMITS.get(joint_id, (-math.pi, math.pi))
            qmap[joint_id] = max(lo, min(hi, q))
        for joint_id in ARM_JOINT_IDS:
            qmap.setdefault(joint_id, 0.0)
        note = "arm-ik"
    else:
        if not _engaged or _ctrl is None:
            return {"ok": False, "error": "chưa engage — chưa có tư thế nào để lưu"}
        measured = _ctrl.get_measured_q() or {}
        qmap = {i: measured.get(i, 0.0) for i in ARM_JOINT_IDS}
        note = "web dashboard"

    try:
        _import_pose_store()().put_pose(name, qmap, note=note)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "name": name, "pose": {str(i): q for i, q in qmap.items()}}


def delete_pose(name: str) -> dict:
    try:
        ok = _import_pose_store()().delete_pose(name)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    if not ok:
        return {"ok": False, "error": f"không có tư thế '{name}'"}
    return {"ok": True, "name": name}


GOTO_POSE_DURATION_S = float(os.environ.get("JOINT_GOTO_S", "1.5"))
MIN_POSE_DURATION_S = 0.5
MAX_POSE_DURATION_S = 8.0


def _run_goto_pose(
    ctrl,
    targets: dict,
    name: str,
    *,
    duration_s: float = GOTO_POSE_DURATION_S,
    op: str = "goto_pose",
    abort_event: Optional[threading.Event] = None,
):
    """Chạy trong thread riêng — dùng THẲNG ArmJointController.go_pose()
    (khác _run_joint_ramp lẻ từng khớp): ở đây CHỦ Ý di chuyển NHIỀU khớp
    cùng lúc, go_pose()/_ramp_to() vốn sinh ra cho đúng việc này (nội suy
    S-curve đồng bộ cả bộ, không phải giẫm chân lên set_target() của khớp
    khác — xem P3 và cảnh báo ở đó về việc KHÔNG dùng go_pose() cho ramp lẻ
    từng khớp; ở đây ngược lại, go_pose() là lựa chọn ĐÚNG)."""
    global _busy, _last_result, _pose_abort
    try:
        if op == "goto_pose" and name == "box_grasp_pose":
            from drivers import managed_motion
            stopped = managed_motion.cancel_nav_goal()
            if not stopped.get("ok"):
                raise RuntimeError("Chưa dừng được goal trước khi ôm thùng: "
                                   + str(stopped.get("error") or "cancel failed"))
        completed = ctrl.go_pose(
            targets,
            duration_s=duration_s,
            warn=False,
            should_abort=abort_event.is_set if abort_event is not None else None,
        )
        result = {
            "ok": bool(completed),
            "op": op,
            "name": name,
            "aborted": not completed,
        }
        if op == "goto_pose" and name == "box_grasp_pose":
            if not completed or (abort_event is not None and abort_event.is_set()):
                result.update(ok=False, error="Tư thế ôm thùng chưa hoàn tất; chưa sẵn sàng di chuyển")
            else:
                from drivers import managed_motion
                navigation = managed_motion.set_footprint_profile(
                    "carrying", stop_event=abort_event, refresh_costmaps=True)
                result["navigation"] = navigation
                if not navigation.get("ok"):
                    result.update(
                        ok=False, pose_completed=True,
                        error="Đã tới tư thế ôm thùng nhưng chưa cập nhật được vùng thùng trên bản đồ: "
                              + str(navigation.get("error") or "unknown error"))
                if abort_event is not None and abort_event.is_set():
                    result.update(ok=False, aborted=True,
                                  error="Chuẩn bị di chuyển khi ôm thùng đã bị hủy")
    except Exception as e:
        result = {"ok": False, "op": op, "name": name, "error": str(e)}
    with _lock:
        if op == "goto_pose" and name == "box_grasp_pose":
            _payload_navigation.update(
                state="ready" if result.get("ok") else "failed",
                profile="carrying" if result.get("ok") else _payload_navigation.get("profile"),
                error=None if result.get("ok") else result.get("error", "Tư thế ôm thùng bị hủy"))
        # Release có thể đã giành quyền điều khiển và đổi _last_op trong lúc
        # ramp đang tự huỷ. Khi đó không được hạ cờ busy hoặc ghi đè kết quả
        # release bằng kết quả của chuyển động cũ.
        if _last_op == op:
            _last_result = result
            _busy = False
            _pose_abort = None


def goto_pose(name: str) -> dict:
    """P1/P2/P3. Di chuyển cả 14 khớp tay TỚI tư thế đã lưu `name`, kẹp theo
    JOINT_LIMITS như set_target() (go_pose() của arm_ctrl tự kẹp mỗi khớp
    theo đúng bảng giới hạn Unitree G1 EDU — cùng bảng JOINT_LIMITS ở đây).
    NON-BLOCKING — đọc kết quả qua status().last_result."""
    global _busy, _last_op, _last_result, _pose_abort
    try:
        qmap = _import_pose_store()().get_pose_qmap(name)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    if qmap is None:
        return {"ok": False, "error": f"không có tư thế '{name}'"}
    with _lock:
        if _ArmJointController is None:
            return {"ok": False, "error": _err or "chưa khởi tạo joint control"}
        if not _engaged or _ctrl is None:
            return {"ok": False, "error": "chưa engage — bấm Engage trước"}
        if _busy:
            return {"ok": False, "error": f"đang chạy '{_last_op}' — chờ xong"}
        can, _fsm, msg = _fsm_gate()
        if not can:
            return {"ok": False, "error": msg}
        ctrl = _ctrl
        # Huỷ hết ramp set_target() lẻ từng khớp đang chạy dở TRƯỚC — go_pose()
        # ghi đè goal CẢ 14 khớp mỗi tick (xem P3), chạy chồng với ramp lẻ sẽ
        # giẫm lên nhau.
        for ev in _ramp_abort.values():
            ev.set()
        _ramp_abort.clear()
        # get_pose_qmap() đã validate + trả {int: float} sẵn (xem
        # arm_ctrl/pose_store.py), không cần convert/lọc lại.
        targets = dict(qmap)
        abort_event = threading.Event()
        _pose_abort = abort_event
        _busy = True
        _last_op = "goto_pose"
        _last_result = None
        if name == "box_grasp_pose":
            _payload_navigation.update(state="pending", error=None)
    threading.Thread(
        target=_run_goto_pose,
        args=(ctrl, targets, name),
        kwargs={"abort_event": abort_event},
        daemon=True,
    ).start()
    return {"ok": True, "started": "goto_pose", "name": name, "warning": msg or None}


def goto_targets(
    targets: Dict[int, float],
    duration_s: float = GOTO_POSE_DURATION_S,
) -> dict:
    """Di chuyển đồng bộ một nhóm khớp tay tới pose IK tuỳ ý.

    Khác ``set_target()`` (một ramp/thread cho từng khớp), hàm này dùng đúng
    một ``ArmJointController.go_pose()`` để các khớp bắt đầu và kết thúc cùng
    nhịp S-curve. Khớp không có trong ``targets`` giữ nguyên goal hiện tại.
    """
    global _busy, _last_op, _last_result, _pose_abort

    if not isinstance(targets, dict) or not targets:
        return {"ok": False, "error": "targets phải có ít nhất một khớp"}
    if _ArmJointController is None:
        return {"ok": False, "error": _err or "chưa khởi tạo joint control"}

    clean: Dict[int, float] = {}
    for raw_id, raw_q in targets.items():
        try:
            joint_id = int(raw_id)
            q = float(raw_q)
        except (TypeError, ValueError):
            return {"ok": False, "error": f"target không hợp lệ: {raw_id!r}={raw_q!r}"}
        if joint_id not in ARM_JOINT_IDS:
            return {"ok": False, "error": f"khớp {joint_id} không hợp lệ (cần 15-28)"}
        if not math.isfinite(q):
            return {"ok": False, "error": f"góc khớp {joint_id} phải là số hữu hạn"}
        lo, hi = JOINT_LIMITS.get(joint_id, (-math.pi, math.pi))
        clean[joint_id] = max(lo, min(hi, q))

    try:
        requested_duration = float(duration_s)
    except (TypeError, ValueError):
        return {"ok": False, "error": "duration_s phải là số"}
    if not math.isfinite(requested_duration):
        return {"ok": False, "error": "duration_s phải là số hữu hạn"}
    duration = max(MIN_POSE_DURATION_S, min(MAX_POSE_DURATION_S, requested_duration))

    with _lock:
        if not _engaged or _ctrl is None:
            return {"ok": False, "error": "chưa engage — bấm Start/Engage trước"}
        if _busy:
            return {"ok": False, "error": f"đang chạy '{_last_op}' — chờ xong"}
        can, _fsm, msg = _fsm_gate()
        if not can:
            return {"ok": False, "error": msg}

        ctrl = _ctrl
        for ev in _ramp_abort.values():
            ev.set()
        _ramp_abort.clear()

        abort_event = threading.Event()
        _pose_abort = abort_event
        _busy = True
        _last_op = "goto_targets"
        _last_result = None

    threading.Thread(
        target=_run_goto_pose,
        args=(ctrl, clean, "IK target"),
        kwargs={
            "duration_s": duration,
            "op": "goto_targets",
            "abort_event": abort_event,
        },
        daemon=True,
    ).start()
    return {
        "ok": True,
        "started": "goto_targets",
        "targets": {str(i): q for i, q in clean.items()},
        "duration_s": duration,
        "warning": msg or None,
    }
