"""Realtime G1 arm (+ waist) joint control via rt/arm_sdk (LowCmd stream).

Port nội bộ 1:1 từ arm_ctrl/joint_controller.py (xem g1sdk/__init__.py), CỘNG
THÊM set_waist_gains() — KHÁC DUY NHẤT so với bản gốc. Eo (waist, 12-14) LUÔN
ở chế độ GIỮ (hold tại góc đo được lúc start()) — đã có lúc thử mở target
thật cho eo (đã xác minh robot này có eo 3 bậc tự do thật qua g1_29dof.urdf +
ví dụ chính hãng g1_arm7_sdk_dds_example.py), nhưng người dùng sau đó chọn bỏ
hướng "quay eo" đó, thay bằng chỉnh được kp/kd giữ (độ cứng/giảm chấn) khi
đang engage — an toàn hơn (không di chuyển khớp, chỉ đổi cách nó chống lại
lực đẩy) và đủ để giải quyết vấn đề "eo cảm giác lỏng" nêu ở comment kp_waist/
kd_waist dưới __init__.

Architecture (different from high-level ExecuteAction RPC)::

    CLI / API
        │  set target q[14]
        ▼
    ArmJointController  ──pub rt/arm_sdk──►  robot (weight motor 29 = 1)
        │  LowCmd: motor_cmd[15..28].{q,dq=0,tau=0,kp,kd}
        │
        └──sub rt/lowstate──►  measured q / dq

Does NOT use G1ArmActionClient. Stop teleop/debug that holds rt/lowcmd
or another arm_sdk publisher before using this.
"""

from __future__ import annotations

import threading
import time
from typing import Callable, Dict, List, Optional, Sequence, Tuple, Union

from unitree_sdk2py.core.channel import (
    ChannelFactoryInitialize,
    ChannelPublisher,
    ChannelSubscriber,
)
from unitree_sdk2py.idl.default import unitree_hg_msg_dds__LowCmd_
from unitree_sdk2py.idl.unitree_hg.msg.dds_ import LowCmd_, LowState_
from unitree_sdk2py.utils.crc import CRC

from .constants import (
    ARM_JOINT_IDS,
    ARM_JOINT_NAMES,
    ARM_SDK_WEIGHT_JOINT,
    DEFAULT_CONTROL_HZ,
    DEFAULT_KD,
    DEFAULT_KD_WAIST,
    DEFAULT_KD_WRIST,
    DEFAULT_KP,
    DEFAULT_KP_WAIST,
    DEFAULT_KP_WRIST,
    DEFAULT_MAX_DELTA_RAD,
    DEFAULT_MAX_JOINT_SPEED,
    DEFAULT_NETWORK,
    DEFAULT_RAMP_S,
    DEFAULT_RELEASE_SETTLE_S,
    WAIST_GAIN_KD_MAX,
    WAIST_GAIN_KP_MAX,
    G1_EDU_ARM_JOINT_LIMITS_RAD,
    G1_JOINT_LIMITS_RAD,
    G1_JOINT_SERIAL_NAMES,
    JOINT_ALIASES,
    JOINT_LIMITS_RAD,
    JOINT_NAMES_LEFT,
    JOINT_NAMES_RIGHT,
    LEFT_JOINT_IDS,
    RIGHT_JOINT_IDS,
    TOPIC_ARM_SDK,
    TOPIC_LOWSTATE,
    WAIST_JOINT_IDS,
    WAIST_JOINT_NAMES,
    WRIST_JOINT_IDS,
)
from .netutil import resolve_network

# Highest motor index this module reads out of LowState.motor_state
_MAX_READ_JOINT_ID = max(ARM_JOINT_IDS + WAIST_JOINT_IDS)


def smootherstep01(u: float) -> float:
    """C2 smooth 0→1 — even silkier for long go_pose ramps."""
    u = 0.0 if u < 0.0 else (1.0 if u > 1.0 else u)
    return u * u * u * (u * (u * 6.0 - 15.0) + 10.0)


def resolve_joint(name_or_id: Union[str, int]) -> int:
    """Map CLI name / short alias / motor id → motor index 15..28."""
    if isinstance(name_or_id, int):
        mid = int(name_or_id)
    else:
        raw = name_or_id.strip()
        key = raw.lower().replace("-", "").replace("_", "").replace(" ", "")
        compact = {k.replace("_", "").replace("-", ""): v for k, v in JOINT_ALIASES.items()}
        if key in compact:
            mid = compact[key]
        else:
            try:
                mid = int(raw)
            except ValueError as e:
                raise KeyError(
                    f"Unknown joint {name_or_id!r}. "
                    f"Use L0..L6, R0..R6, le, re, LeftElbow, or motor id 15-28."
                ) from e
    if mid not in ARM_JOINT_IDS:
        raise KeyError(f"Joint id {mid} not an arm joint (need 15-28)")
    return mid


def joint_label(motor_id: int) -> str:
    try:
        idx = ARM_JOINT_IDS.index(motor_id)
        return ARM_JOINT_NAMES[idx]
    except ValueError:
        return f"motor_{motor_id}"


def joint_limit(motor_id: int) -> Tuple[float, float]:
    """Return (lo, hi) rad — Unitree official (arm uses margin table; waist full table)."""
    if motor_id in JOINT_LIMITS_RAD:
        return JOINT_LIMITS_RAD[motor_id]
    if motor_id in G1_EDU_ARM_JOINT_LIMITS_RAD:
        return G1_EDU_ARM_JOINT_LIMITS_RAD[motor_id]
    if motor_id in G1_JOINT_LIMITS_RAD:
        return G1_JOINT_LIMITS_RAD[motor_id]
    return (-3.14159265, 3.14159265)


def clip_joint(motor_id: int, q: float) -> float:
    """Clamp q to Unitree G1 EDU official joint range (rad)."""
    lo, hi = joint_limit(motor_id)
    return float(max(lo, min(hi, q)))


def clip_joint_with_info(motor_id: int, q: float) -> Tuple[float, bool, Tuple[float, float]]:
    """Return (q_clipped, was_clipped, (lo, hi))."""
    lo, hi = joint_limit(motor_id)
    qc = float(max(lo, min(hi, q)))
    return qc, qc != float(q), (lo, hi)


def format_limits_table(full_body: bool = False) -> str:
    """Human-readable official Unitree joint limit table.

    full_body=False → arm only (15–28, used by this CLI)
    full_body=True  → full serial 0–28 as in Unitree docs
    """
    import math

    if full_body:
        ids = list(range(0, 29))
        title = "Unitree G1 — Joint serial number and joint limit (full body):"
        name_fn = lambda mid: G1_JOINT_SERIAL_NAMES.get(mid, joint_label(mid))
        lim_src = G1_JOINT_LIMITS_RAD
    else:
        ids = list(ARM_JOINT_IDS)
        title = "Unitree G1 — Arm joints (15–28) limit(rad) — manufacturer:"
        name_fn = lambda mid: G1_JOINT_SERIAL_NAMES.get(mid, joint_label(mid))
        lim_src = G1_EDU_ARM_JOINT_LIMITS_RAD

    lines = [
        title,
        f"  {'Index':>5}  {'Joint Name':22}  {'limit(rad)':>28}  {'lo_deg':>8}  {'hi_deg':>8}",
    ]
    for mid in ids:
        lo, hi = lim_src[mid]
        lim_str = f"{lo}~{hi}"
        lines.append(
            f"  {mid:5d}  {name_fn(mid):22}  {lim_str:>28}  "
            f"{math.degrees(lo):8.1f}  {math.degrees(hi):8.1f}"
        )
    if not full_body:
        lines.append("  Note: R_SHOULDER_ROLL (-2.2515~1.5882) is mirrored vs L_SHOULDER_ROLL.")
    return "\n".join(lines)


class ArmJointController:
    """Stream position targets for 14 arm joints over rt/arm_sdk. The 3 waist
    joints (12-14) are held at the pose measured when ``start()`` ran — never
    given a target — but their hold kp/kd can be changed live via
    ``set_waist_gains()``.

    Call ``start()`` after construction (waits for lowstate, enables weight,
    holds current pose). Always ``stop()`` or use as context manager.
    """

    def __init__(
        self,
        network: str = DEFAULT_NETWORK,
        *,
        init_factory: bool = True,
        control_hz: float = DEFAULT_CONTROL_HZ,
        kp: float = DEFAULT_KP,
        kd: float = DEFAULT_KD,
        kp_waist: float = DEFAULT_KP_WAIST,
        kd_waist: float = DEFAULT_KD_WAIST,
        max_joint_speed: float = DEFAULT_MAX_JOINT_SPEED,
    ):
        if_name = resolve_network(network)
        if init_factory:
            if if_name is None:
                ChannelFactoryInitialize(0)
            else:
                ChannelFactoryInitialize(0, if_name)

        self.control_dt = 1.0 / float(control_hz)
        # Gains aligned with xr_teleoperate G1_29_ArmController
        self.kp = float(kp)  # shoulder / elbow  (kp_low)
        self.kd = float(kd)
        self.kp_wrist = float(DEFAULT_KP_WRIST)
        self.kd_wrist = float(DEFAULT_KD_WRIST)
        # Waist gains are separate from the arm gains and tunable, because the
        # waist is a different mechanical problem: it carries the whole upper
        # body, so the arm's kp=80 can be enough to track a light limb and still
        # feel slack when you push on the torso. --kp-waist / --kd-waist exist so
        # this can be found on hardware instead of guessed here.
        self.kp_waist = float(kp_waist)
        self.kd_waist = float(kd_waist)
        # teleop arm_velocity_limit (rad/s) — clip like robot_arm.clip_arm_q_target.
        # This is the only shaping on the command stream; see _publish_loop.
        self.max_joint_speed = float(max_joint_speed)

        # --- state FIRST, DDS second ---
        # _sub.Init() arms the lowstate callback on a DDS thread, and rt/lowstate
        # is already streaming. Everything _on_lowstate touches has to exist
        # before that line: with the subscriber set up first, a frame arriving
        # in the gap hit `with self._lock` before _lock was assigned and blew up
        # inside the SDK's callback thread.
        self._lock = threading.Lock()
        self._low_state: Optional[LowState_] = None
        # command path: goal (user) → velocity-shaped cmd → publish
        self._q_goal: Dict[int, float] = {i: 0.0 for i in ARM_JOINT_IDS}
        self._q_cmd: Dict[int, float] = {i: 0.0 for i in ARM_JOINT_IDS}
        # waist freeze targets (captured at start; held every tick, always —
        # eo never receives a target, only ever republishes this)
        self._waist_hold: Dict[int, float] = {i: 0.0 for i in WAIST_JOINT_IDS}
        self._weight = 0.0
        self._weight_goal = 0.0
        # |dweight|/s — engage/release speed (Unitree mixes arm_sdk by this weight)
        self._weight_slew_up = 0.35  # ~3 s 0→1
        self._weight_slew_down = 0.40  # ~2.5 s 1→0 (stop() may raise this)
        self._releasing = False  # safe-exit: freeze pose, no tracking chase
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._started = False

        self._crc = CRC()
        self._msg: LowCmd_ = unitree_hg_msg_dds__LowCmd_()
        self._pub = ChannelPublisher(TOPIC_ARM_SDK, LowCmd_)
        self._pub.Init()
        self._sub = ChannelSubscriber(TOPIC_LOWSTATE, LowState_)
        self._sub.Init(self._on_lowstate, 10)

    def _on_lowstate(self, msg: LowState_) -> None:
        with self._lock:
            self._low_state = msg

    def wait_lowstate(self, timeout: float = 3.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self._lock:
                if self._low_state is not None:
                    return True
            time.sleep(0.02)
        return False

    def _usable_lowstate(self) -> Optional[LowState_]:
        """Latest LowState, or None if it cannot cover joints 12–28.

        A short motor_state (different robot model, truncated frame) used to
        surface as a bare IndexError from inside a curses redraw or from
        start(). Treat it as "no feedback" instead — every caller already
        handles None.
        """
        with self._lock:
            st = self._low_state
        if st is None or not st.motor_state:
            return None
        if len(st.motor_state) <= _MAX_READ_JOINT_ID:
            return None
        return st

    def get_measured_q(self) -> Optional[Dict[int, float]]:
        """Arm joints only (15–28)."""
        st = self._usable_lowstate()
        if st is None:
            return None
        return {i: float(st.motor_state[i].q) for i in ARM_JOINT_IDS}

    def get_measured_waist(self) -> Optional[Dict[int, float]]:
        st = self._usable_lowstate()
        if st is None:
            return None
        return {i: float(st.motor_state[i].q) for i in WAIST_JOINT_IDS}

    def get_waist_hold(self) -> Dict[int, float]:
        with self._lock:
            return dict(self._waist_hold)

    def get_waist_gains(self) -> Tuple[float, float]:
        with self._lock:
            return (self.kp_waist, self.kd_waist)

    def set_waist_gains(self, kp: float, kd: float) -> Tuple[float, float]:
        """Đổi kp/kd giữ eo khi đang engage — có hiệu lực ngay tick tiếp theo
        (_publish_loop đọc self.kp_waist/self.kd_waist mỗi tick dưới cùng
        lock). KHÔNG đổi vị trí giữ (_waist_hold) — chỉ đổi độ cứng/giảm chấn,
        eo không di chuyển vì lệnh này."""
        kp_clip = max(0.0, min(WAIST_GAIN_KP_MAX, float(kp)))
        kd_clip = max(0.0, min(WAIST_GAIN_KD_MAX, float(kd)))
        with self._lock:
            self.kp_waist = kp_clip
            self.kd_waist = kd_clip
        return (kp_clip, kd_clip)

    def get_target_q(self) -> Dict[int, float]:
        with self._lock:
            return dict(self._q_goal)

    def get_cmd_q(self) -> Dict[int, float]:
        with self._lock:
            return dict(self._q_cmd)

    def start(self, timeout: float = 3.0) -> None:
        """Enable arm_sdk, freeze waist at current pose, hold arms."""
        if self._started:
            return
        if not self.wait_lowstate(timeout):
            raise TimeoutError(
                f"No {TOPIC_LOWSTATE} within {timeout}s — check eth1 / robot power"
            )
        measured = self.get_measured_q()
        waist = self.get_measured_waist()
        if measured is None or waist is None:
            # Not an assert: -O would strip it and this would surface as a
            # TypeError several lines down, with the arm already engaging.
            raise RuntimeError(
                f"{TOPIC_LOWSTATE} arrived but does not cover joints 12-28 "
                "— wrong robot model or truncated frame; refusing to engage"
            )
        with self._lock:
            for i in ARM_JOINT_IDS:
                self._q_goal[i] = measured[i]
                self._q_cmd[i] = measured[i]
            # Freeze waist (eo) — same pattern as Unitree g1_arm7_sdk_dds_example
            for i in WAIST_JOINT_IDS:
                lo, hi = joint_limit(i)
                q0 = float(max(lo, min(hi, waist[i])))
                self._waist_hold[i] = q0
            self._releasing = False
            self._weight_goal = 1.0
            self._weight = 0.0  # ramp enable gently
            self._weight_slew_up = 0.35
            self._weight_slew_down = 0.40
        self._running = True
        self._thread = threading.Thread(
            target=self._publish_loop, name="arm_joint_pub", daemon=True
        )
        self._thread.start()
        self._started = True
        # Wait until arm_sdk mostly engaged (avoid user moving while weight still low)
        t0 = time.monotonic()
        while time.monotonic() - t0 < 4.0:
            with self._lock:
                w = self._weight
            if w >= 0.95:
                break
            time.sleep(0.05)
        wh = self.get_waist_hold()
        print(
            f"  Waist LOCKED (hold, kp={self.kp_waist:g} kd={self.kd_waist:g}): "
            + ", ".join(
                f"{WAIST_JOINT_NAMES[j]}={wh[WAIST_JOINT_IDS[j]]:.3f}"
                for j in range(3)
            )
        )
        with self._lock:
            w = self._weight
        print(f"  arm_sdk engaged (weight={w:.2f})")

    def _freeze_at_measured(self) -> None:
        """Snap goals/cmd to measured — no chase on release."""
        measured = self.get_measured_q()
        with self._lock:
            if measured is not None:
                for i in ARM_JOINT_IDS:
                    self._q_goal[i] = measured[i]
                    self._q_cmd[i] = measured[i]
            else:
                for i in ARM_JOINT_IDS:
                    self._q_goal[i] = self._q_cmd[i]
        # Eo (waist) không cần gì ở đây — nó luôn giữ nguyên _waist_hold, chưa
        # từng "đuổi theo" gì để phải dừng lại lúc release.

    def stop(
        self,
        release: bool = True,
        release_s: float = 3.0,
        settle_s: float = DEFAULT_RELEASE_SETTLE_S,
    ) -> None:
        """Safe stop: hold pose → settle → ramp arm_sdk weight to 0 → then kill publish.

        CRITICAL: never stop the DDS stream while weight > 0 — that yanks joints.
        """
        if not self._started:
            return

        if release and self._running:
            print("  Safe release: freeze pose, ramp arm_sdk weight → 0 (do not move)...")
            # Phase 1: freeze at *measured* so handoff has zero position error
            self._freeze_at_measured()

            # Phase 1.5: hold at FULL authority (weight still 1.0, normal
            # kp/kd — _releasing not set yet) at the just-frozen position for
            # settle_s giây trước khi bắt đầu nhả quyền. Nếu người dùng vừa
            # set_target() một khớp (ramp riêng ~0.35s, xem set_target() ở
            # joint_control.py) rồi bấm Release ngay, "measured" chụp lúc đóng
            # băng ở trên có thể chưa thật sự đứng yên (khớp còn đang tới đích
            # hoặc còn rung dư) — giữ nguyên toàn quyền tại vị trí đã đóng
            # băng thêm settle_s giây để chắc chắn tay đã tĩnh hẳn, rồi mới
            # bắt đầu Phase 2 (ramp weight→0). _publish_loop vẫn chạy nền bình
            # thường trong lúc chờ này — không cần làm gì thêm ở đây ngoài chờ.
            if settle_s > 0:
                t_settle = time.monotonic()
                while time.monotonic() - t_settle < settle_s:
                    time.sleep(0.02)

            with self._lock:
                self._releasing = True
                # Complete weight ramp within release_s (slightly faster than engage)
                self._weight_slew_down = max(0.25, 1.0 / max(1.5, float(release_s)))
                self._weight_goal = 0.0

            # Phase 2: keep publishing until weight ~ 0. Deliberately does NOT
            # re-sample measured position during this wait (no periodic
            # re-freeze) — matches Unitree's own reference release stage
            # (g1_arm7_sdk_dds_example: the "release"/"stop control" loop
            # only ramps the weight joint's q down, never re-touches the arm
            # joints' q). An earlier version here re-froze to measured every
            # 0.2s "in case of drift", but goals[] jumping mid-ramp bypassed
            # the velocity clip in _publish_loop's releasing branch and
            # produced a real torque jerk on hardware — holding the single
            # Phase 1 freeze constant (like the vendor example) removes that
            # jump at the source instead of just smoothing it out.
            #
            # monotonic, not time.time(): an NTP step mid-release would cut
            # this wait short and kill the stream while weight is still up.
            t0 = time.monotonic()
            timeout = max(2.0, float(release_s) + 1.5)
            while time.monotonic() - t0 < timeout:
                with self._lock:
                    w = self._weight
                if w <= 0.02:
                    break
                time.sleep(0.02)

            # Phase 3: force weight 0 and hold a few more frames
            with self._lock:
                self._weight = 0.0
                self._weight_goal = 0.0
            self._freeze_at_measured()
            time.sleep(0.4)  # still publishing weight=0 + hold q
            print("  arm_sdk released (weight=0). Stopping stream.")
        elif not release:
            # Keep stream? rare — still freeze
            self._freeze_at_measured()
            time.sleep(0.1)

        # Phase 4: stop publish thread only after weight is 0
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None
        self._started = False
        with self._lock:
            self._releasing = False

    def __enter__(self) -> "ArmJointController":
        self.start()
        return self

    def __exit__(self, *args) -> None:
        self.stop(release=True)

    def set_joint(
        self,
        name_or_id: Union[str, int],
        q: float,
        *,
        relative: bool = False,
        warn: bool = True,
        max_delta: Optional[float] = None,
    ) -> float:
        """Set one joint goal (rad). Clamped to Unitree limits (+ optional max step).

        max_delta: if set, |new - current_goal| cannot exceed this (small-angle mode).
        """
        mid = resolve_joint(name_or_id)
        with self._lock:
            base = self._q_goal[mid]
            if relative:
                q_abs = base + float(q)
                delta_req = float(q)
            else:
                q_abs = float(q)
                delta_req = q_abs - base

            # Cap single-command delta (fine control)
            if max_delta is not None and max_delta > 0 and abs(delta_req) > max_delta:
                q_abs = base + (max_delta if delta_req > 0 else -max_delta)
                if warn:
                    print(
                        f"  WARN step: |Δq|={abs(delta_req):.4f} > max_delta={max_delta:.4f} rad "
                        f"→ limited to {q_abs - base:+.4f} rad "
                        f"({joint_label(mid)})"
                    )

            q_clip, clipped, (lo, hi) = clip_joint_with_info(mid, q_abs)
            self._q_goal[mid] = q_clip
        if warn and clipped:
            print(
                f"  WARN limit: {joint_label(mid)} ({mid}) "
                f"requested {q_abs:.4f} → clamped {q_clip:.4f}  "
                f"[Unitree G1 EDU {lo:.4f} .. {hi:.4f} rad]"
            )
        return q_clip

    def nudge(
        self,
        name_or_id: Union[str, int],
        delta_rad: float,
        *,
        max_delta: float = DEFAULT_MAX_DELTA_RAD,
        warn: bool = True,
    ) -> float:
        """Small relative step only. Always applies max_delta cap + joint limits."""
        # Never stuck in release-hold mode while user commands motion
        with self._lock:
            if self._releasing:
                self._releasing = False
            if self._weight_goal < 0.99:
                self._weight_goal = 1.0
        d = float(delta_rad)
        if abs(d) > max_delta:
            if warn:
                print(
                    f"  WARN nudge: |{d:.4f}| > max_delta={max_delta:.4f} → "
                    f"{max_delta if d > 0 else -max_delta:+.4f} rad"
                )
            d = max_delta if d > 0 else -max_delta
        return self.set_joint(
            name_or_id, d, relative=True, warn=warn, max_delta=max_delta
        )

    def boost_cmd_toward_goal(
        self,
        motor_ids: Optional[Sequence[int]] = None,
        *,
        fraction: float = 0.45,
    ) -> None:
        """Pull q_cmd partway to q_goal so small nudges start moving immediately."""
        ids = list(motor_ids) if motor_ids is not None else list(ARM_JOINT_IDS)
        frac = max(0.0, min(1.0, float(fraction)))
        with self._lock:
            self._releasing = False
            for mid in ids:
                if mid not in ARM_JOINT_IDS:
                    continue
                g = self._q_goal[mid]
                c = self._q_cmd[mid]
                self._q_cmd[mid] = clip_joint(mid, c + frac * (g - c))

    def set_side(
        self,
        side: str,
        qs: Sequence[float],
        *,
        warn: bool = True,
    ) -> None:
        """Set 7 joint goals for left or right (rad), Unitree limits enforced."""
        side = side.lower().strip()
        if side in ("l", "left"):
            ids = LEFT_JOINT_IDS
        elif side in ("r", "right"):
            ids = RIGHT_JOINT_IDS
        else:
            raise ValueError("side must be left|right")
        if len(qs) != 7:
            raise ValueError(f"need 7 values for {side}, got {len(qs)}")
        for mid, q in zip(ids, qs):
            self.set_joint(mid, float(q), relative=False, warn=warn)

    def set_all(self, qs: Sequence[float], *, warn: bool = True) -> None:
        """Set all 14 arm joints: L0..L6 then R0..R6 (Unitree limits)."""
        if len(qs) != 14:
            raise ValueError(f"need 14 values, got {len(qs)}")
        for mid, q in zip(ARM_JOINT_IDS, qs):
            self.set_joint(mid, float(q), relative=False, warn=warn)

    def hold_current(self) -> None:
        """Copy measured pose → goal (freeze)."""
        measured = self.get_measured_q()
        if measured is None:
            return
        with self._lock:
            for i in ARM_JOINT_IDS:
                self._q_goal[i] = measured[i]

    def go_home(
        self,
        duration_s: float = DEFAULT_RAMP_S,
        *,
        should_abort: Optional[Callable[[], bool]] = None,
    ) -> bool:
        """Ramp all arm joints toward 0 over duration_s (blocking).

        Returns True if the ramp completed — same contract as go_pose().
        """
        zeros = {i: 0.0 for i in ARM_JOINT_IDS}
        return self._ramp_to(zeros, duration_s, should_abort=should_abort)

    def go_pose(
        self,
        goals: Dict[Union[int, str], float],
        duration_s: float = DEFAULT_RAMP_S,
        *,
        warn: bool = True,
        should_abort: Optional[Callable[[], bool]] = None,
    ) -> bool:
        """Ramp selected joints to absolute goals (blocking), Unitree limits.

        should_abort: polled each tick; when it returns True the ramp stops
        where it is and the goal is pinned to the current commanded pose.
        Returns True if the ramp completed. Callers driving a UI must pass
        this — without it a sequence play cannot be interrupted at all.
        """
        clipped: Dict[int, float] = {}
        for k, v in goals.items():
            mid = resolve_joint(k) if not isinstance(k, int) else int(k)
            if mid not in ARM_JOINT_IDS:
                raise KeyError(f"Joint id {mid} not an arm joint")
            q_clip, was_clipped, (lo, hi) = clip_joint_with_info(mid, float(v))
            if warn and was_clipped:
                print(
                    f"  WARN limit: {joint_label(mid)} ({mid}) "
                    f"requested {float(v):.4f} → clamped {q_clip:.4f}  "
                    f"[Unitree G1 EDU {lo:.4f} .. {hi:.4f} rad]"
                )
            clipped[mid] = q_clip
        with self._lock:
            target = dict(self._q_goal)
        target.update(clipped)
        return self._ramp_to(target, duration_s, should_abort=should_abort)

    def _ramp_to(
        self,
        target: Dict[int, float],
        duration_s: float,
        *,
        should_abort: Optional[Callable[[], bool]] = None,
    ) -> bool:
        """S-curve (smootherstep) goal interpolation — soft accel at ends."""
        duration_s = max(0.15, float(duration_s))
        with self._lock:
            # start from *commanded* pose so we don't jump if goal already ahead
            start = dict(self._q_cmd)
        end = {i: clip_joint(i, target.get(i, start[i])) for i in ARM_JOINT_IDS}
        t0 = time.monotonic()
        dt_ui = min(0.01, self.control_dt)
        while True:
            if should_abort is not None and should_abort():
                # Stop here, don't snap: pin the goal to whatever has actually
                # been commanded so the arm holds its current pose.
                with self._lock:
                    for i in ARM_JOINT_IDS:
                        self._q_goal[i] = self._q_cmd[i]
                return False
            u = (time.monotonic() - t0) / duration_s
            if u >= 1.0:
                with self._lock:
                    for i in ARM_JOINT_IDS:
                        self._q_goal[i] = end[i]
                # brief settle so the velocity-clipped cmd can catch the goal
                time.sleep(min(0.35, 0.15 + 0.1 * duration_s))
                return True
            s = smootherstep01(u)
            with self._lock:
                for i in ARM_JOINT_IDS:
                    a = start[i]
                    b = end[i]
                    self._q_goal[i] = clip_joint(i, (1.0 - s) * a + s * b)
            time.sleep(dt_ui)

    def _publish_loop(self) -> None:
        while self._running:
            # monotonic throughout: this paces a 250 Hz stream to a robot, and
            # a wall-clock step (NTP settling on the Jetson) would show up as a
            # burst of frames or a stalled one.
            t0 = time.monotonic()
            with self._lock:
                st = self._low_state
                goals = dict(self._q_goal)
                waist_hold = dict(self._waist_hold)
                weight_goal = self._weight_goal
                releasing = self._releasing
                vmax = self.max_joint_speed
                dt = self.control_dt
                slew_up = self._weight_slew_up
                slew_down = self._weight_slew_down

                # ramp weight smoothly (asymmetric up/down rates)
                dw = weight_goal - self._weight
                rate = slew_down if dw < 0 else slew_up
                step_w = rate * dt
                if abs(dw) <= step_w:
                    self._weight = weight_goal
                else:
                    self._weight += step_w if dw > 0 else -step_w
                # clamp
                if self._weight < 0.0:
                    self._weight = 0.0
                elif self._weight > 1.0:
                    self._weight = 1.0
                weight = self._weight

                # Same idea as xr_teleoperate robot_arm.clip_arm_q_target:
                # scale whole dual-arm delta so max |Δq| ≤ vmax * dt. This is
                # the only shaping between goal and wire — there used to be a
                # second accel-limited path here behind a flag nothing ever
                # cleared, i.e. ~50 lines of unreachable control law. Removed;
                # the flag went with it.
                #
                # ALWAYS applied, including while releasing: goals[] is frozen
                # at measured and only moves when _freeze_at_measured()
                # re-snaps it every 0.2s (see stop()) to track natural drift
                # (arm sagging as weight fades) — a direct unclamped assign
                # here (the previous "hold still, no clip" special case) would
                # let that periodic re-snap show up as an instant Δq jump at
                # a still-substantial kp*0.7, i.e. exactly the strong jerk on
                # Release reported on hardware. Clipping the SAME way as
                # normal tracking turns that jump into a smooth multi-tick
                # chase instead, with zero behavior change when goals[] is
                # actually constant (delta=0 → no motion either way).
                max_step = max(1e-9, vmax * dt)
                max_abs = 0.0
                deltas = {}
                for i in ARM_JOINT_IDS:
                    g = clip_joint(i, goals[i])
                    d = g - self._q_cmd[i]
                    deltas[i] = d
                    ad = abs(d)
                    if ad > max_abs:
                        max_abs = ad
                scale = max_abs / max_step if max_abs > max_step else 1.0
                for i in ARM_JOINT_IDS:
                    self._q_cmd[i] = clip_joint(
                        i, self._q_cmd[i] + deltas[i] / scale
                    )

                cmds = {i: self._q_cmd[i] for i in ARM_JOINT_IDS}
                if releasing:
                    kp_arm, kd_arm = self.kp * 0.7, max(self.kd, 2.5)
                    kp_wri, kd_wri = self.kp_wrist * 0.7, max(self.kd_wrist, 1.5)
                    kp_w, kd_w = self.kp_waist * 0.7, max(self.kd_waist, 2.5)
                else:
                    kp_arm, kd_arm = self.kp, self.kd
                    kp_wri, kd_wri = self.kp_wrist, self.kd_wrist
                    kp_w, kd_w = self.kp_waist, self.kd_waist

            if st is not None:
                self._msg.mode_machine = st.mode_machine

            # Enable arm_sdk (motor 29 weight) — MUST stay continuous until 0
            self._msg.motor_cmd[ARM_SDK_WEIGHT_JOINT].q = weight

            # --- WAIST: LUÔN giữ (hold) — không nhận target, chỉ kp/kd đổi
            # được sống (xem set_waist_gains()) ---
            for mid in WAIST_JOINT_IDS:
                lo, hi = joint_limit(mid)
                q_w = float(max(lo, min(hi, waist_hold[mid])))
                mc = self._msg.motor_cmd[mid]
                mc.mode = 1
                mc.q = q_w
                mc.dq = 0.0
                mc.tau = 0.0
                mc.kp = kp_w
                mc.kd = kd_w

            # --- ARMS (kp split like teleop: wrist lower) ---
            for mid in ARM_JOINT_IDS:
                mc = self._msg.motor_cmd[mid]
                mc.mode = 1
                mc.q = cmds[mid]
                mc.dq = 0.0  # teleop also sets dq=0 on LowCmd
                mc.tau = 0.0
                if mid in WRIST_JOINT_IDS:
                    mc.kp = kp_wri
                    mc.kd = kd_wri
                else:
                    mc.kp = kp_arm
                    mc.kd = kd_arm

            self._msg.crc = self._crc.Crc(self._msg)
            try:
                self._pub.Write(self._msg)
            except Exception:
                pass

            elapsed = time.monotonic() - t0
            time.sleep(max(0.0, self.control_dt - elapsed))

    # ----- printing helpers -----

    def print_q(self, which: str = "both") -> bool:
        measured = self.get_measured_q()
        if measured is None:
            print("  No rt/lowstate")
            return False
        goals = self.get_target_q()
        cmds = self.get_cmd_q()

        def _row(ids: List[int], names: List[str], title: str) -> None:
            print(f"  {title}")
            print(
                f"    {'joint':22} {'id':>3}  {'meas':>8}  {'cmd':>8}  "
                f"{'goal':>8}  {'lo':>8}  {'hi':>8}"
            )
            for mid, name in zip(ids, names):
                lo, hi = joint_limit(mid)
                flag = ""
                if goals[mid] <= lo + 1e-4 or goals[mid] >= hi - 1e-4:
                    flag = " *"
                print(
                    f"    {name:22} {mid:3d}  {measured[mid]:8.3f}  "
                    f"{cmds[mid]:8.3f}  {goals[mid]:8.3f}  "
                    f"{lo:8.3f}  {hi:8.3f}{flag}"
                )

        if which in ("both", "left", "l"):
            _row(LEFT_JOINT_IDS, JOINT_NAMES_LEFT, "LEFT")
        if which in ("both", "right", "r"):
            _row(RIGHT_JOINT_IDS, JOINT_NAMES_RIGHT, "RIGHT")
        with self._lock:
            w = self._weight
            wh = dict(self._waist_hold)
        print(f"  arm_sdk weight (motor {ARM_SDK_WEIGHT_JOINT}): {w:.2f}")
        # Print the gains next to the targets: "waist LOCK" on its own reads
        # as "the waist is rigid", but how rigid is entirely kp/kd, and those
        # were invisible and unchangeable until --kp-waist/--kd-waist existed.
        wm = self.get_measured_waist() or {}
        print(
            f"  waist LOCK (kp={self.kp_waist:g} kd={self.kd_waist:g}): "
            + "  ".join(
                f"{WAIST_JOINT_NAMES[j]}[{WAIST_JOINT_IDS[j]}]="
                f"{wh[WAIST_JOINT_IDS[j]]:.3f}"
                f"(m{wm.get(WAIST_JOINT_IDS[j], float('nan')):.3f})"
                for j in range(3)
            )
        )
        print("  * = goal at Unitree G1 EDU limit edge")
        return True
