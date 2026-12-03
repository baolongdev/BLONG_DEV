#!/usr/bin/env python3
"""
drivers/inspire_hand.py — Điều khiển tay Inspire RH56DFQ (5 ngón, 6 motor/ngón,
2 tay) độc lập trong dashboard qua DDS (rt/inspire/cmd, rt/inspire/state).

Module này chứa toàn bộ mapping motor, preset, ramp và DDS publisher/subscriber
cần thiết cho dashboard. Không import package hoặc module từ checkout bên ngoài;
chỉ dùng DDS factory chung của backend.

Phần cứng KHÁC HẲN drivers/joint_control.py (rt/arm_sdk, khớp vai/khuỷu/cổ
tay) — đây là 12 motor NGÓN TAY (Inspire hand), topic DDS riêng, cần tiến
trình DFX_inspire_service (build/inspire_g1, bridge serial /dev/ttyUSB1 (phải)
+ /dev/ttyUSB2 (trái) ↔ DDS) chạy sẵn trên robot, tương tự cách
realsense_rgbd_service là sole owner của D435i.

CÙNG NGUYÊN TẮC lazy-init rút ra từ joint_control.py (xem docstring module đó:
dựng ArmJointController thôi — CHƯA start() — đã đủ mở subscriber rt/lowstate
~1000Hz làm chết FSM RPC của locomotion khi cộng dồn vào một tiến trình đã bận
sẵn camera/LiDAR/SSE): ở đây KHÔNG mở subscriber DDS thật cho tới lúc engage().
Chưa đo được rt/inspire/state bắn ở tần số nào trên robot này, nên giữ kỷ luật
này làm mặc định an toàn — rẻ để áp dụng, tránh lặp lại đúng lớp bug đó.

KHÔNG CÓ CỔNG FSM: Inspire hand không đụng rt/arm_sdk hay locomotion FSM — vật
lý khác hẳn (ngón tay, không phải vai/khuỷu tay), không có rủi ro "giằng co"
đã ghi ở joint_control.py.
"""

import os
import threading
import time
from typing import Dict, Optional

from . import dds

TOPIC_HAND_CMD = "rt/inspire/cmd"
TOPIC_HAND_STATE = "rt/inspire/state"

NUM_MOTORS_PER_HAND = 6
NUM_MOTORS_TOTAL = 12
FINGER_NAMES = ["pinky", "ring", "middle", "index", "thumb_bend", "thumb_rotate"]
RIGHT_HAND_IDS = list(range(0, 6))
LEFT_HAND_IDS = list(range(6, 12))
ALL_HAND_IDS = RIGHT_HAND_IDS + LEFT_HAND_IDS

POS_MIN, POS_MAX = 0.0, 1.0

# Preset pose ngón tay — [pinky, ring, middle, index, thumb_bend, thumb_rotate].
# Preset values follow the RH56DFQ q range: 0=open, 1=closed.
POSE_PRESETS: Dict[str, list] = {
    "open": [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
    # Explicit full-open preset; this also commands both thumb motors.
    "open_full": [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
    "close": [1.0, 1.0, 1.0, 1.0, 1.0, 1.0],
    "half": [0.5, 0.5, 0.5, 0.5, 0.5, 0.5],
    "pinch": [0.0, 0.0, 0.0, 0.8, 0.8, 0.0],
    "point": [1.0, 1.0, 1.0, 0.0, 0.5, 0.0],
    "peace": [1.0, 1.0, 0.0, 0.0, 0.5, 0.0],
    "rock": [0.0, 1.0, 1.0, 0.0, 0.5, 0.0],
    "grip": [0.6, 0.6, 0.6, 0.6, 0.7, 0.3],
    "thumbsup": [1.0, 1.0, 1.0, 1.0, 0.0, 0.5],
}

DEFAULT_CONTROL_HZ = 50.0
_MAX_STEP_PER_TICK = 0.05  # velocity clip mỗi tick publish loop — giống hand_ctrl gốc

# The RH56DFQ bridge used on this G1 reports the actuator-side position with
# the opposite direction from the dashboard pose convention. Keep the API
# convention stable (0=open, 1=closed), and convert only at the DDS boundary.
# This is the direction that produced physical motion with the installed
# DFX_inspire_service; without it the command/target changed but the hand did
# not move.
INVERTED_MOTOR_IDS: set = set(ALL_HAND_IDS)


def _to_hw(motor_id: int, q: float) -> float:
    return (1.0 - q) if motor_id in INVERTED_MOTOR_IDS else q


def _from_hw(motor_id: int, q: float) -> float:
    return (1.0 - q) if motor_id in INVERTED_MOTOR_IDS else q

# Ramp mượt cho set_finger()/set_hand()/go_preset() — cùng công thức
# smootherstep S-curve joint_control.py dùng cho set_target().
_RAMP_DURATION_S = float(os.environ.get("HAND_RAMP_S", "0.35"))
_RAMP_TICK_S = 0.01

_lock = threading.RLock()          # bảo vệ state module (_ctrl, _busy, ...)
_op_lock = threading.Lock()        # serialize engage()/release()
_ctrl: Optional["_HandDDS"] = None  # CHỈ tồn tại trong lúc engaged
_iface: Optional[str] = None
_ready = False
_err: Optional[str] = None

_busy = False
_engaged = False
_last_op: Optional[str] = None
_last_result: Optional[dict] = None

# {motor_id: Event} — huỷ ramp CŨ của ĐÚNG motor đó khi có target mới, không
# đụng ramp của finger khác (giống _ramp_abort ở joint_control.py).
_ramp_abort: Dict[int, threading.Event] = {}


def _resolve_side_ids(side: str):
    side_l = side.strip().lower()
    if side_l in ("r", "right", "phải"):
        return RIGHT_HAND_IDS
    if side_l in ("l", "left", "trái"):
        return LEFT_HAND_IDS
    return None


def _finger_to_id(side: str, finger: str) -> int:
    ids = _resolve_side_ids(side)
    if ids is None:
        raise ValueError(f"side phải là 'left'/'right', nhận {side!r}")
    if finger not in FINGER_NAMES:
        raise ValueError(f"ngón không hợp lệ: {finger!r} — dùng: {', '.join(FINGER_NAMES)}")
    return ids[FINGER_NAMES.index(finger)]


class _HandDDS:
    """Wrapper DDS pub/sub cho rt/inspire/{cmd,state} — chỉ dựng lúc engage(),
    Close() hẳn lúc release() (xem docstring module)."""

    def __init__(self):
        from unitree_sdk2py.core.channel import ChannelPublisher, ChannelSubscriber
        from unitree_sdk2py.idl.unitree_go.msg.dds_ import MotorCmd_, MotorCmds_, MotorStates_

        self._MotorCmd_ = MotorCmd_
        self._MotorCmds_ = MotorCmds_
        with dds.entity_lock:
            self._pub = ChannelPublisher(TOPIC_HAND_CMD, MotorCmds_)
            self._pub.Init()
            self._sub = ChannelSubscriber(TOPIC_HAND_STATE, MotorStates_)
            self._sub.Init(self._on_state, 10)

        self._state_lock = threading.Lock()
        self._state = None
        self._q_goal: Dict[int, float] = {i: 0.0 for i in ALL_HAND_IDS}
        self._q_cmd: Dict[int, float] = {i: 0.0 for i in ALL_HAND_IDS}
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def _on_state(self, msg) -> None:
        with self._state_lock:
            self._state = msg

    def wait_state(self, timeout: float = 3.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self._state_lock:
                if self._state is not None:
                    return True
            time.sleep(0.02)
        return False

    def get_measured(self) -> Dict[int, float]:
        return {
            i: _from_hw(i, q)
            for i, q in self.get_measured_raw().items()
        }

    def get_measured_raw(self) -> Dict[int, float]:
        """Return the exact q values received from rt/inspire/state."""
        with self._state_lock:
            st = self._state
        if st is None or not st.states:
            return {}
        return {
            i: float(ms.q)
            for i, ms in enumerate(st.states) if i < NUM_MOTORS_TOTAL
        }

    def get_cmd(self) -> Dict[int, float]:
        with self._state_lock:
            return dict(self._q_cmd)

    def get_goal(self) -> Dict[int, float]:
        with self._state_lock:
            return dict(self._q_goal)

    def seed_from_measured(self) -> None:
        """Lúc mới engage: đặt goal/cmd = vị trí đo được — khỏi giật tay khi
        publish loop bắt đầu chạy (tay đứng nguyên chỗ cho tới khi có lệnh mới)."""
        measured = self.get_measured()
        with self._state_lock:
            for i in ALL_HAND_IDS:
                v = measured.get(i, 0.0)
                self._q_goal[i] = v
                self._q_cmd[i] = v

    def set_goal(self, motor_id: int, q: float) -> None:
        with self._state_lock:
            self._q_goal[motor_id] = max(POS_MIN, min(POS_MAX, float(q)))

    def start_publishing(self) -> None:
        self._running = True
        self._thread = threading.Thread(
            target=self._publish_loop, daemon=True, name="inspire_hand_pub"
        )
        self._thread.start()

    def stop_publishing(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _publish_loop(self) -> None:
        control_dt = 1.0 / DEFAULT_CONTROL_HZ
        while self._running:
            t0 = time.time()
            with self._state_lock:
                for mid in ALL_HAND_IDS:
                    g, c = self._q_goal[mid], self._q_cmd[mid]
                    d = g - c
                    if abs(d) > _MAX_STEP_PER_TICK:
                        d = _MAX_STEP_PER_TICK if d > 0 else -_MAX_STEP_PER_TICK
                    self._q_cmd[mid] = max(POS_MIN, min(POS_MAX, c + d))
                right_q = [self._q_cmd[i] for i in RIGHT_HAND_IDS]
                left_q = [self._q_cmd[i] for i in LEFT_HAND_IDS]

            cmds = [
                self._MotorCmd_(mode=i & 0x0F, q=float(_to_hw(i, q)), dq=0.0, tau=0.0,
                                kp=0.0, kd=0.0, reserve=[0, 0, 0])
                for i, q in enumerate(right_q)
            ] + [
                self._MotorCmd_(mode=(NUM_MOTORS_PER_HAND + i) & 0x0F,
                                q=float(_to_hw(NUM_MOTORS_PER_HAND + i, q)),
                                dq=0.0, tau=0.0, kp=0.0, kd=0.0, reserve=[0, 0, 0])
                for i, q in enumerate(left_q)
            ]
            msg = self._MotorCmds_()
            msg.cmds = cmds
            try:
                self._pub.Write(msg)
            except Exception:
                pass

            elapsed = time.time() - t0
            time.sleep(max(0.0, control_dt - elapsed))

    def close(self) -> None:
        try:
            self._sub.Close()
        except Exception as e:
            print(f"[hand] lỗi đóng subscriber: {e}")
        try:
            self._pub.Close()
        except Exception as e:
            print(f"[hand] lỗi đóng publisher: {e}")


def start(iface: Optional[str] = None) -> bool:
    """CHỈ init DDS factory chung — KHÔNG dựng _HandDDS thật (xem docstring
    module). Instance thật chỉ sinh ra lúc engage()."""
    global _iface, _ready, _err
    with _lock:
        if _ready:
            return True
        ok, err = dds.ensure_factory(iface)
        if not ok:
            _err = f"DDS chưa sẵn sàng: {err}"
            print(f"[hand] {_err}")
            return False
        _iface = iface
        _ready = True
        _err = None
        print(f"[hand] sẵn sàng trên {iface} (Inspire RH56DFQ, 2x6 motor) — "
              f"CHƯA mở DDS, chờ engage()")
        return True


def _close_ctrl_locked(ctrl: "_HandDDS") -> None:
    ctrl.stop_publishing()
    ctrl.close()


def stop() -> None:
    """Dừng hẳn (gọi lúc tắt backend) — đồng bộ, giống joint_control.stop()."""
    global _ctrl, _busy, _engaged
    with _op_lock:
        ctrl = _ctrl
        if ctrl is not None:
            _close_ctrl_locked(ctrl)
        with _lock:
            _engaged = False
            _busy = False
            _ctrl = None


def is_engaged() -> bool:
    return _engaged


def status() -> dict:
    if not _ready:
        return {"ok": False, "ready": False, "error": _err or "chưa khởi tạo hand control"}
    with _lock:
        busy, engaged = _busy, _engaged
        last_op, last_result, ctrl = _last_op, _last_result, _ctrl
    measured = ctrl.get_measured() if ctrl is not None else {}
    measured_raw = ctrl.get_measured_raw() if ctrl is not None else {}
    goal = ctrl.get_goal() if (ctrl is not None and engaged) else {}
    command = ctrl.get_cmd() if (ctrl is not None and engaged) else {}

    def _side(ids):
        return {
            FINGER_NAMES[i]: {
                "id": mid,
                "measured": measured.get(mid),
                "raw_q": measured_raw.get(mid),
                "target": goal.get(mid),
                "command": command.get(mid),
            }
            for i, mid in enumerate(ids)
        }

    return {
        "ok": True, "ready": True,
        "busy": busy, "engaged": engaged,
        "last_op": last_op, "last_result": last_result,
        "fingers": {"right": _side(RIGHT_HAND_IDS), "left": _side(LEFT_HAND_IDS)},
        "presets": sorted(POSE_PRESETS.keys()),
    }


def _run_engage() -> None:
    """Dựng _HandDDS THẬT ở đây (không phải ở start()) — xem docstring module."""
    global _busy, _engaged, _last_result, _ctrl
    with _op_lock:
        ctrl = None
        try:
            ctrl = _HandDDS()
            if not ctrl.wait_state(timeout=3.0):
                raise TimeoutError(
                    f"Không nhận được {TOPIC_HAND_STATE} — kiểm tra DFX_inspire_service "
                    "(build/inspire_g1) đã chạy trên robot chưa."
                )
            ctrl.seed_from_measured()
            ctrl.start_publishing()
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


def engage() -> dict:
    """Bật publish loop tay (NON-BLOCKING) — dựng _HandDDS thật ngay trong lúc
    này (xem _run_engage). Không có cổng FSM (khác joint_control.py) — tay
    ngón không đụng arm_sdk/locomotion."""
    global _busy, _last_op, _last_result
    with _lock:
        if not _ready:
            return {"ok": False, "error": _err or "chưa khởi tạo hand control"}
        if _engaged:
            return {"ok": False, "error": "đã engage rồi"}
        if _busy:
            return {"ok": False, "error": f"đang chạy '{_last_op}' — chờ xong"}
        _busy = True
        _last_op = "engage"
        _last_result = None
    threading.Thread(target=_run_engage, daemon=True).start()
    return {"ok": True, "started": "engage"}


def _run_release() -> None:
    global _busy, _engaged, _last_result, _ctrl
    with _op_lock:
        ctrl = _ctrl
        if ctrl is None:
            with _lock:
                _engaged = False
                _last_result = {"ok": True, "op": "release", "note": "chưa từng engage"}
                _busy = False
            return
        _close_ctrl_locked(ctrl)
        with _lock:
            _ctrl = None
            _engaged = False
            _last_result = {"ok": True, "op": "release"}
            _busy = False


def release() -> dict:
    """Thả tay (dừng publish loop + đóng DDS) — LUÔN nhận request bất kể busy,
    giống joint_control.release() (triết lý e-stop)."""
    global _busy, _last_op
    with _lock:
        if not _ready:
            return {"ok": False, "error": _err or "chưa khởi tạo hand control"}
        if not _engaged and not _busy:
            return {"ok": False, "error": "chưa engage"}
        for ev in _ramp_abort.values():
            ev.set()
        _ramp_abort.clear()
        _busy = True
        _last_op = "release"
    threading.Thread(target=_run_release, daemon=True).start()
    return {"ok": True, "started": "release"}


def _smootherstep(u: float) -> float:
    """C2 smooth 0→1 — cùng công thức joint_control.py dùng cho set_target()."""
    u = 0.0 if u < 0.0 else (1.0 if u > 1.0 else u)
    return u * u * u * (u * (u * 6.0 - 15.0) + 10.0)


def _run_ramp(
    ctrl: "_HandDDS",
    targets: Dict[int, float],
    duration_s: float,
    abort_events: Dict[int, threading.Event],
) -> None:
    """Nội suy mượt (smootherstep) đồng thời các motor_id trong targets, từ cmd
    hiện tại tới giá trị đích, trong MỘT thread — các finger trong CÙNG một
    lệnh (set_hand/preset) không giẫm chân nhau vì một thread sở hữu hết,
    khác set_finger() lẻ (mỗi motor một Event/thread riêng)."""
    current = ctrl.get_cmd()
    start_q = {mid: current.get(mid, target) for mid, target in targets.items()}
    duration_s = max(0.05, float(duration_s))
    t0 = time.time()
    while True:
        if any(ev.is_set() for ev in abort_events.values()):
            return
        u = min(1.0, (time.time() - t0) / duration_s)
        eased = _smootherstep(u)
        for mid, target in targets.items():
            s = start_q[mid]
            ctrl.set_goal(mid, s + eased * (target - s))
        if u >= 1.0:
            return
        time.sleep(_RAMP_TICK_S)


def _spawn_ramp(ids, targets: Dict[int, float], duration_s: float) -> None:
    """Huỷ ramp CŨ của các motor liên quan rồi spawn một ramp mới sở hữu hết."""
    ctrl = _ctrl
    abort_events: Dict[int, threading.Event] = {}
    for mid in ids:
        old = _ramp_abort.get(mid)
        if old is not None:
            old.set()
        ev = threading.Event()
        _ramp_abort[mid] = ev
        abort_events[mid] = ev
    threading.Thread(
        target=_run_ramp, args=(ctrl, targets, duration_s, abort_events), daemon=True
    ).start()


def set_finger(side: str, finger: str, position: float) -> dict:
    """Đặt vị trí MỘT ngón (ramp mượt ~0.35s, non-blocking) — huỷ ramp CŨ của
    ĐÚNG ngón này nếu có, không đụng ngón khác."""
    with _lock:
        if not _engaged or _ctrl is None:
            return {"ok": False, "error": "chưa engage"}
    try:
        mid = _finger_to_id(side, finger)
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    q = max(POS_MIN, min(POS_MAX, float(position)))
    _spawn_ramp([mid], {mid: q}, _RAMP_DURATION_S)
    return {"ok": True, "side": side, "finger": finger, "id": mid, "q": q}


def set_hand(side: str, positions) -> dict:
    """Đặt cả 6 ngón một tay cùng lúc (một ramp, một thread) — huỷ ramp lẻ
    từng ngón của TAY ĐÓ trước."""
    with _lock:
        if not _engaged or _ctrl is None:
            return {"ok": False, "error": "chưa engage"}
    if len(positions) != NUM_MOTORS_PER_HAND:
        return {"ok": False, "error": f"cần đúng {NUM_MOTORS_PER_HAND} giá trị"}
    ids = _resolve_side_ids(side)
    if ids is None:
        return {"ok": False, "error": f"side phải là 'left'/'right', nhận {side!r}"}
    targets = {mid: max(POS_MIN, min(POS_MAX, float(q))) for mid, q in zip(ids, positions)}
    _spawn_ramp(ids, targets, _RAMP_DURATION_S)
    return {"ok": True, "side": side, "targets": targets}


# Số ngón preset được phép động tới — pinky/ring/middle/index (4 ngón đầu của
# FINGER_NAMES), KHÔNG gồm thumb_bend/thumb_rotate. Theo yêu cầu vận hành:
# preset chỉ khép/mở 4 ngón, ngón cái giữ nguyên vị trí hiện tại (điều khiển
# ngón cái vẫn làm được qua set_finger()/set_hand() riêng, không qua preset).
PRESET_FINGER_COUNT = 4


def go_preset(name: str, side: Optional[str] = None, duration_s: float = 0.5) -> dict:
    """Áp preset (open/close/half/pinch/point/peace/rock/grip/thumbsup) lên 4
    ngón pinky/ring/middle/index — KHÔNG đụng ngón cái (thumb_bend/thumb_rotate
    giữ nguyên vị trí hiện tại). Huỷ hết ramp lẻ đang chạy của các ngón liên
    quan trước, rồi ramp đồng thời."""
    with _lock:
        if not _engaged or _ctrl is None:
            return {"ok": False, "error": "chưa engage"}
    if name not in POSE_PRESETS:
        return {"ok": False, "error": (
            f"preset không tồn tại: {name!r} — dùng: {', '.join(sorted(POSE_PRESETS.keys()))}"
        )}
    values = POSE_PRESETS[name]
    if side is None:
        hand_id_lists = [RIGHT_HAND_IDS, LEFT_HAND_IDS]
    else:
        ids = _resolve_side_ids(side)
        if ids is None:
            return {"ok": False, "error": f"side phải là 'left'/'right', nhận {side!r}"}
        hand_id_lists = [ids]
    # Legacy presets leave the thumb alone. The explicit full-open preset
    # commands all six motors on each selected hand.
    finger_count = NUM_MOTORS_PER_HAND if name == "open_full" else PRESET_FINGER_COUNT
    targets = {
        mid: values[i]
        for hand_ids in hand_id_lists
        for i, mid in enumerate(hand_ids[:finger_count])
    }
    _spawn_ramp(list(targets.keys()), targets, duration_s)
    return {"ok": True, "preset": name, "side": side, "targets": targets}
