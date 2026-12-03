"""Inspire RH56DFQ hand controller — DDS pub/sub via rt/inspire/{cmd,state}.

Architecture::

    CLI / API
        │  set finger positions [0..1]
        ▼
    InspireHandController  ──pub rt/inspire/cmd──►  DFX_inspire_service
        │  MotorCmds_: 12x MotorCmd_ (q = position)
        │
        └──sub rt/inspire/state──►  MotorStates_ (measured q)

Requires DFX_inspire_service running on the robot (Jetson).
Topic: rt/inspire/cmd (pub), rt/inspire/state (sub)
Message: unitree_go::msg::dds_::MotorCmds_ / MotorStates_
"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple, Union

_SDK = Path.home() / "projects" / "unitree_sdk2_python"
if _SDK.is_dir() and str(_SDK) not in sys.path:
    sys.path.insert(0, str(_SDK))

from unitree_sdk2py.core.channel import (  # noqa: E402
    ChannelFactoryInitialize,
    ChannelPublisher,
    ChannelSubscriber,
)
from unitree_sdk2py.idl.unitree_go.msg.dds_ import (  # noqa: E402
    MotorCmd_,
    MotorCmds_,
    MotorState_,
    MotorStates_,
)

from .constants import (  # noqa: E402
    ALL_HAND_IDS,
    DEFAULT_CONTROL_HZ,
    DEFAULT_NETWORK,
    DEFAULT_RAMP_S,
    FINGER_NAMES,
    HAND_FINGER_IDS,
    ID_TO_NAME,
    LEFT_HAND_IDS,
    NUM_MOTORS_PER_HAND,
    NUM_MOTORS_TOTAL,
    POS_MAX,
    POS_MIN,
    POSE_PRESETS,
    RIGHT_HAND_IDS,
    TOPIC_HAND_CMD,
    TOPIC_HAND_STATE,
    resolve_finger,
    finger_index,
)


def _make_motor_cmd(mid: int, q: float = 0.0) -> MotorCmd_:
    """Create a single MotorCmd_ for the Inspire hand.

    Only q (position) is meaningful for Inspire; other fields are zero.
    unitree_go MotorCmd_ requires all 7 positional args.
    """
    return MotorCmd_(
        mode=mid & 0x0F,   # motor ID in lower 4 bits
        q=float(q),
        dq=0.0,
        tau=0.0,
        kp=0.0,
        kd=0.0,
        reserve=[0, 0, 0],
    )


def _make_hand_cmd(positions: List[float]) -> MotorCmds_:
    """Build a MotorCmds_ message for one hand (6 motors).

    positions: [pinky, ring, middle, index, thumb_bend, thumb_rotate]
    """
    msg = MotorCmds_()
    msg.cmds = [_make_motor_cmd(i, q) for i, q in enumerate(positions)]
    return msg


def _make_full_cmd(
    right: List[float],
    left: List[float],
) -> MotorCmds_:
    """Build a MotorCmds_ message for both hands (12 motors).

    right: 6 values for right hand (IDs 0-5)
    left:  6 values for left hand  (IDs 6-11)
    """
    msg = MotorCmds_()
    cmds = []
    for i, q in enumerate(right):
        cmds.append(_make_motor_cmd(i, q))
    for i, q in enumerate(left):
        cmds.append(_make_motor_cmd(NUM_MOTORS_PER_HAND + i, q))
    msg.cmds = cmds
    return msg


class InspireHandController:
    """Control Inspire RH56DFQ hands via DDS (rt/inspire/{cmd,state}).

    Call ``start()`` after construction. Always ``stop()`` or use as context manager.
    """

    def __init__(
        self,
        network: str = DEFAULT_NETWORK,
        *,
        init_factory: bool = True,
        control_hz: float = DEFAULT_CONTROL_HZ,
    ):
        if_name = self._resolve_network(network)
        if init_factory:
            self._init_channel_factory(if_name)

        self.control_dt = 1.0 / float(control_hz)
        self._pub = ChannelPublisher(TOPIC_HAND_CMD, MotorCmds_)
        self._pub.Init()
        self._sub = ChannelSubscriber(TOPIC_HAND_STATE, MotorStates_)
        self._sub.Init(self._on_state, 10)

        self._lock = threading.Lock()
        self._state: Optional[MotorStates_] = None

        # command targets: motor_id -> position [0, 1]
        self._q_goal: Dict[int, float] = {i: 0.0 for i in ALL_HAND_IDS}
        self._q_cmd: Dict[int, float] = {i: 0.0 for i in ALL_HAND_IDS}

        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._started = False

    @staticmethod
    def _init_channel_factory(if_name: Optional[str]) -> None:
        """Init the DDS channel factory.

        unitree_sdk2py's built-in CycloneDDS templates (channel_config.py)
        hardcode a <SharedMemory> block. The CycloneDDS build on this Jetson
        has no Iceoryx/shared-memory support, so that element is rejected as
        "unknown" and domain creation always fails. Strip it before init.
        """
        import re

        from unitree_sdk2py.core import channel as _uni_channel

        shared_memory_re = re.compile(r"<SharedMemory>.*?</SharedMemory>", re.DOTALL)
        for name in ("ChannelConfigAutoDetermine", "ChannelConfigHasInterface"):
            cfg = getattr(_uni_channel, name, None)
            if cfg and "<SharedMemory>" in cfg:
                setattr(_uni_channel, name, shared_memory_re.sub("", cfg))

        if if_name is None:
            ChannelFactoryInitialize(0)
        else:
            ChannelFactoryInitialize(0, if_name)

    @staticmethod
    def _resolve_network(network: str) -> Optional[str]:
        """Minimal network resolution — same logic as arm_ctrl."""
        n = network.strip()
        if n in ("", "auto", "none", "-"):
            return None
        base = Path("/sys/class/net")
        if not base.is_dir():
            return n
        available = sorted(p.name for p in base.iterdir() if p.name != "lo")
        if n not in available and not Path(f"/sys/class/net/{n}").exists():
            raise RuntimeError(
                f"Interface {n!r} not found. Available: {', '.join(available)}\n"
                f"  Robot LAN is usually eth1 (192.168.123.x)."
            )
        return n

    def _on_state(self, msg: MotorStates_) -> None:
        with self._lock:
            self._state = msg

    def wait_state(self, timeout: float = 3.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self._lock:
                if self._state is not None:
                    return True
            time.sleep(0.02)
        return False

    # ------------------------------------------------------------------
    # State queries
    # ------------------------------------------------------------------

    def get_state(self) -> Optional[Dict[int, float]]:
        """Read current measured positions for all 12 motors."""
        with self._lock:
            st = self._state
        if st is None or not st.states:
            return None
        out: Dict[int, float] = {}
        for i, ms in enumerate(st.states):
            if i < NUM_MOTORS_TOTAL:
                out[i] = float(ms.q)
        return out

    def get_finger_state(self, side: str, finger: str) -> Optional[float]:
        """Read one finger's current position."""
        st = self.get_state()
        if st is None:
            return None
        from .constants import motor_id as _mid

        mid = _mid(side, finger)
        return st.get(mid)

    def get_goal(self) -> Dict[int, float]:
        with self._lock:
            return dict(self._q_goal)

    def get_cmd(self) -> Dict[int, float]:
        with self._lock:
            return dict(self._q_cmd)

    # ------------------------------------------------------------------
    # Start / stop
    # ------------------------------------------------------------------

    def start(self, timeout: float = 3.0) -> None:
        """Start publishing hand commands. Waits for state feedback."""
        if self._started:
            return
        if not self.wait_state(timeout):
            raise TimeoutError(
                f"No {TOPIC_HAND_STATE} within {timeout}s — "
                "check DFX_inspire_service is running on the robot"
            )
        # snapshot current state as initial command
        st = self.get_state()
        if st is not None:
            with self._lock:
                for i in ALL_HAND_IDS:
                    v = st.get(i, 0.0)
                    self._q_goal[i] = v
                    self._q_cmd[i] = v
        self._running = True
        self._thread = threading.Thread(
            target=self._publish_loop, name="hand_pub", daemon=True
        )
        self._thread.start()
        self._started = True
        print("  Inspire hand DDS stream started")

    def stop(self) -> None:
        """Stop publishing."""
        if not self._started:
            return
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None
        self._started = False
        print("  Inspire hand DDS stream stopped")

    def __enter__(self) -> "InspireHandController":
        self.start()
        return self

    def __exit__(self, *args) -> None:
        self.stop()

    # ------------------------------------------------------------------
    # Command API
    # ------------------------------------------------------------------

    def set_finger(
        self,
        side: str,
        finger: str,
        position: float,
        *,
        clip: bool = True,
    ) -> float:
        """Set one finger position [0, 1].

        side: 'left' or 'right'
        finger: 'pinky'|'ring'|'middle'|'index'|'thumb_bend'|'thumb_rotate'
        position: 0.0 (open) .. 1.0 (closed)
        """
        from .constants import motor_id as _mid

        mid = _mid(side, finger)
        q = float(position)
        if clip:
            q = max(POS_MIN, min(POS_MAX, q))
        with self._lock:
            self._q_goal[mid] = q
        return q

    def set_hand(self, side: str, positions: Sequence[float]) -> None:
        """Set all 6 fingers on one hand.

        positions: [pinky, ring, middle, index, thumb_bend, thumb_rotate]
        """
        side_l = side.strip().lower()
        if side_l in ("r", "right"):
            ids = RIGHT_HAND_IDS
        elif side_l in ("l", "left"):
            ids = LEFT_HAND_IDS
        else:
            raise ValueError(f"side must be 'left' or 'right', got {side!r}")
        if len(positions) != NUM_MOTORS_PER_HAND:
            raise ValueError(
                f"need {NUM_MOTORS_PER_HAND} values for {side}, got {len(positions)}"
            )
        for mid, q in zip(ids, positions):
            self.set_finger(side, FINGER_NAMES[mid % NUM_MOTORS_PER_HAND], float(q))

    def set_both(
        self,
        left: Sequence[float],
        right: Sequence[float],
    ) -> None:
        """Set both hands simultaneously.

        left:  6 values [pinky..thumb_rotate] for left hand
        right: 6 values [pinky..thumb_rotate] for right hand
        """
        self.set_hand("left", left)
        self.set_hand("right", right)

    def open_hand(self, side: Optional[str] = None) -> None:
        """Open hand(s) — all fingers to 0.0."""
        if side is None:
            self.set_both(POSE_PRESETS["open"], POSE_PRESETS["open"])
        else:
            self.set_hand(side, POSE_PRESETS["open"])

    def close_hand(self, side: Optional[str] = None) -> None:
        """Close hand(s) — all fingers to 1.0 (fist)."""
        if side is None:
            self.set_both(POSE_PRESETS["close"], POSE_PRESETS["close"])
        else:
            self.set_hand(side, POSE_PRESETS["close"])

    def go_preset(
        self,
        name: str,
        *,
        side: Optional[str] = None,
        duration_s: float = DEFAULT_RAMP_S,
    ) -> None:
        """Apply a named preset pose (ramped).

        name: 'open'|'close'|'half'|'pinch'|'point'|'peace'|'rock'|'grip'|'thumbsup'
        side: None = both hands, 'left' or 'right'
        """
        if name not in POSE_PRESETS:
            raise KeyError(
                f"Unknown preset {name!r}. Use: {', '.join(POSE_PRESETS.keys())}"
            )
        target = POSE_PRESETS[name]
        if side is None:
            right_t = {i: target[i] for i in range(NUM_MOTORS_PER_HAND)}
            left_t = {
                NUM_MOTORS_PER_HAND + i: target[i]
                for i in range(NUM_MOTORS_PER_HAND)
            }
            targets = {**right_t, **left_t}
        else:
            side_l = side.strip().lower()
            ids = LEFT_HAND_IDS if side_l in ("l", "left") else RIGHT_HAND_IDS
            targets = {ids[i]: target[i] for i in range(NUM_MOTORS_PER_HAND)}
        self._ramp_to(targets, duration_s)

    def _ramp_to(self, targets: Dict[int, float], duration_s: float) -> None:
        """Linear ramp from current cmd to target positions (blocking)."""
        duration_s = max(0.05, float(duration_s))
        with self._lock:
            start = dict(self._q_cmd)
        t0 = time.time()
        while True:
            u = min(1.0, (time.time() - t0) / duration_s)
            with self._lock:
                for mid, goal in targets.items():
                    s = start.get(mid, self._q_cmd[mid])
                    self._q_goal[mid] = max(POS_MIN, min(POS_MAX, s + u * (goal - s)))
            if u >= 1.0:
                break
            time.sleep(self.control_dt)

    # ------------------------------------------------------------------
    # Publish loop
    # ------------------------------------------------------------------

    def _publish_loop(self) -> None:
        while self._running:
            t0 = time.time()
            with self._lock:
                right_q = [self._q_cmd[i] for i in RIGHT_HAND_IDS]
                left_q = [self._q_cmd[i] for i in LEFT_HAND_IDS]

                # simple velocity clip: move toward goal at max ~2 rad/s equivalent
                max_step = 0.05  # max position change per cycle
                for mid in ALL_HAND_IDS:
                    g = self._q_goal[mid]
                    c = self._q_cmd[mid]
                    d = g - c
                    if abs(d) > max_step:
                        d = max_step if d > 0 else -max_step
                    self._q_cmd[mid] = max(POS_MIN, min(POS_MAX, c + d))

            msg = _make_full_cmd(right_q, left_q)
            try:
                self._pub.Write(msg)
            except Exception:
                pass

            elapsed = time.time() - t0
            time.sleep(max(0.0, self.control_dt - elapsed))

    # ------------------------------------------------------------------
    # Display helpers
    # ------------------------------------------------------------------

    def print_state(self) -> bool:
        """Print current measured + commanded positions for both hands."""
        measured = self.get_state()
        goals = self.get_goal()
        if measured is None:
            print("  No rt/inspire/state — check DFX_inspire_service")
            return False

        def _side(label: str, ids: List[int]) -> None:
            print(f"  {label}")
            print(f"    {'finger':16} {'id':>3}  {'meas':>6}  {'goal':>6}")
            for mid in ids:
                name = ID_TO_NAME[mid]
                mq = measured.get(mid, float("nan"))
                gq = goals.get(mid, float("nan"))
                print(f"    {name:16} {mid:3d}  {mq:6.3f}  {gq:6.3f}")

        _side("RIGHT hand", RIGHT_HAND_IDS)
        _side("LEFT hand", LEFT_HAND_IDS)
        return True

    def list_presets(self) -> List[str]:
        return sorted(POSE_PRESETS.keys())
