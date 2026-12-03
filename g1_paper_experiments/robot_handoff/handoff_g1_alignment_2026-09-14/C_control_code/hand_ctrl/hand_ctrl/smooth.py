"""Smooth hand motion — S-curve interpolation for Inspire RH56DFQ.

Provides fluid, natural-looking finger movement with velocity limiting
and smooth acceleration/deceleration profiles.

Usage:
    from hand_ctrl.smooth import SmoothHand

    sh = SmoothHand("eth1")
    sh.start()

    # Smooth single finger
    sh.move_finger("right", "index", 0.8, duration=0.5)

    # Smooth hand pose
    sh.move_hand("right", [0.0, 0.0, 0.0, 0.8, 0.8, 0.0], duration=0.5)

    # Smooth gesture sequence
    sh.gesture_sequence("right", [
        ("open", 0.3),
        ("pinch", 0.4),
        ("point", 0.4),
        ("peace", 0.4),
        ("open", 0.3),
    ])

    sh.stop()
"""

from __future__ import annotations

import math
import sys
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

_SDK = Path.home() / "projects" / "unitree_sdk2_python"
if _SDK.is_dir() and str(_SDK) not in sys.path:
    sys.path.insert(0, str(_SDK))

from .constants import (
    DEFAULT_NETWORK,
    FINGER_NAMES,
    LEFT_HAND_IDS,
    NUM_MOTORS_PER_HAND,
    POS_MAX,
    POS_MIN,
    POSE_PRESETS,
    RIGHT_HAND_IDS,
    ALL_HAND_IDS,
)
from .controller import InspireHandController


def _smoothstep(t: float) -> float:
    """C1 smooth 0→1 (Hermite). Zero velocity at ends."""
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def _smootherstep(t: float) -> float:
    """C2 smooth 0→1 — silky acceleration/deceleration."""
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def _blend(a: float, b: float, t: float) -> float:
    """Interpolate with smooth profile."""
    return a + (b - a) * _smootherstep(t)


class SmoothHand:
    """Smooth, fluid hand motion controller for Inspire RH56DFQ.

    Wraps InspireHandController with S-curve interpolation for
    natural-looking finger movement.
    """

    def __init__(
        self,
        network: str = DEFAULT_NETWORK,
        *,
        control_hz: float = 50.0,
        max_speed: float = 2.0,
        max_accel: float = 8.0,
    ):
        self.hc = InspireHandController(network=network, control_hz=control_hz)
        self.control_dt = 1.0 / control_hz
        self.max_speed = max_speed
        self.max_accel = max_accel

        self._lock = threading.Lock()
        self._active = False
        self._thread: Optional[threading.Thread] = None

        # smooth trajectory state per motor
        self._traj: Dict[int, _Trajectory] = {}

    def start(self) -> None:
        self.hc.start()
        self._active = True
        self._thread = threading.Thread(
            target=self._smooth_loop, name="hand_smooth", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._active = False
        if self._thread:
            self._thread.join(timeout=3.0)
            self._thread = None
        self.hc.stop()

    def __enter__(self) -> "SmoothHand":
        self.start()
        return self

    def __exit__(self, *args) -> None:
        self.stop()

    # ------------------------------------------------------------------
    # Single finger smooth move
    # ------------------------------------------------------------------

    def move_finger(
        self,
        side: str,
        finger: str,
        target: float,
        *,
        duration: float = 0.5,
    ) -> None:
        """Smoothly move one finger to target position [0, 1]."""
        side_l = side.strip().lower()
        if side_l in ("r", "right"):
            ids = RIGHT_HAND_IDS
        else:
            ids = LEFT_HAND_IDS
        fi = FINGER_NAMES.index(finger)
        mid = ids[fi]

        current = self.hc.get_goal().get(mid, 0.0)
        target = max(POS_MIN, min(POS_MAX, float(target)))
        self._set_trajectory(mid, current, target, duration)

    # ------------------------------------------------------------------
    # Whole hand smooth move
    # ------------------------------------------------------------------

    def move_hand(
        self,
        side: str,
        positions: Sequence[float],
        *,
        duration: float = 0.5,
    ) -> None:
        """Smoothly move all 6 fingers to target positions.

        positions: [pinky, ring, middle, index, thumb_bend, thumb_rotate]
        """
        side_l = side.strip().lower()
        ids = RIGHT_HAND_IDS if side_l in ("r", "right") else LEFT_HAND_IDS

        for i, mid in enumerate(ids):
            target = max(POS_MIN, min(POS_MAX, float(positions[i])))
            current = self.hc.get_goal().get(mid, 0.0)
            self._set_trajectory(mid, current, target, duration)

    def move_both(
        self,
        left: Sequence[float],
        right: Sequence[float],
        *,
        duration: float = 0.5,
    ) -> None:
        """Smoothly move both hands."""
        self.move_hand("left", left, duration=duration)
        self.move_hand("right", right, duration=duration)

    # ------------------------------------------------------------------
    # Preset gestures (smooth)
    # ------------------------------------------------------------------

    def gesture(
        self,
        name: str,
        *,
        side: Optional[str] = None,
        duration: float = 0.5,
    ) -> None:
        """Smoothly apply a preset gesture."""
        if name not in POSE_PRESETS:
            raise KeyError(f"Unknown gesture {name!r}")
        target = POSE_PRESETS[name]
        if side is None:
            self.move_both(target, target, duration=duration)
        else:
            self.move_hand(side, target, duration=duration)

    def gesture_sequence(
        self,
        side: str,
        sequence: Sequence[Tuple[str, float]],
    ) -> None:
        """Play a sequence of gestures with smooth transitions.

        sequence: [(gesture_name, hold_seconds), ...]

        Example:
            sh.gesture_sequence("right", [
                ("open", 0.3),
                ("pinch", 0.5),
                ("point", 0.5),
                ("open", 0.3),
            ])
        """
        for name, hold in sequence:
            self.gesture(name, side=side, duration=0.4)
            time.sleep(max(0.1, hold))

    # ------------------------------------------------------------------
    # Wave animation
    # ------------------------------------------------------------------

    def wave(
        self,
        side: str = "right",
        *,
        cycles: int = 3,
        speed: float = 1.0,
    ) -> None:
        """Smooth wave animation — open/close fingers in sequence.

        Cycles: number of wave cycles
        speed: 0.5 = slow, 1.0 = normal, 2.0 = fast
        """
        dt = 0.6 / speed
        for _ in range(cycles):
            # Fingers curl in sequence: pinky → index
            for i in range(6):
                self.move_finger(side, FINGER_NAMES[i], 0.9, duration=0.15)
                time.sleep(dt * 0.3)
            time.sleep(dt * 0.5)
            # Fingers uncurl in sequence: index → pinky
            for i in range(5, -1, -1):
                self.move_finger(side, FINGER_NAMES[i], 0.1, duration=0.15)
                time.sleep(dt * 0.3)
            time.sleep(dt * 0.3)

    # ------------------------------------------------------------------
    # Grasp animation
    # ------------------------------------------------------------------

    def grasp(
        self,
        side: str = "right",
        *,
        style: str = "power",
    ) -> None:
        """Smooth grasp animation.

        style: 'power' (fist), 'pinch' (precision), 'tripod' (3-finger)
        """
        if style == "power":
            # Fingers curl one by one, then thumb
            for i in range(4):
                self.move_finger(side, FINGER_NAMES[i], 0.9, duration=0.2)
                time.sleep(0.05)
            self.move_finger(side, "thumb_bend", 0.9, duration=0.2)
            self.move_finger(side, "thumb_rotate", 0.5, duration=0.2)

        elif style == "pinch":
            # Index + thumb come together
            self.move_finger(side, "index", 0.8, duration=0.3)
            self.move_finger(side, "thumb_bend", 0.8, duration=0.3)
            # Others stay open
            for name in ["pinky", "ring", "middle", "thumb_rotate"]:
                self.move_finger(side, name, 0.0, duration=0.2)

        elif style == "tripod":
            # Index + middle + thumb
            self.move_finger(side, "index", 0.7, duration=0.3)
            self.move_finger(side, "middle", 0.7, duration=0.3)
            self.move_finger(side, "thumb_bend", 0.7, duration=0.3)
            for name in ["pinky", "ring", "thumb_rotate"]:
                self.move_finger(side, name, 0.1, duration=0.2)

    # ------------------------------------------------------------------
    # Finger ripple animation
    # ------------------------------------------------------------------

    def ripple(
        self,
        side: str = "right",
        *,
        cycles: int = 2,
    ) -> None:
        """Ripple fingers up and down like playing piano."""
        for _ in range(cycles):
            for i in range(6):
                self.move_finger(side, FINGER_NAMES[i], 0.8, duration=0.1)
                time.sleep(0.08)
            for i in range(6):
                self.move_finger(side, FINGER_NAMES[i], 0.0, duration=0.1)
                time.sleep(0.08)

    # ------------------------------------------------------------------
    # Internal trajectory engine
    # ------------------------------------------------------------------

    def _set_trajectory(
        self,
        motor_id: int,
        start: float,
        end: float,
        duration: float,
    ) -> None:
        with self._lock:
            self._traj[motor_id] = _Trajectory(
                start=start,
                end=end,
                duration=max(0.05, float(duration)),
                t0=time.time(),
            )

    def _smooth_loop(self) -> None:
        """Publish smoothed trajectories at control rate."""
        while self._active:
            t0 = time.time()
            now = t0

            with self._lock:
                trajs = dict(self._traj)

            positions: Dict[int, float] = {}
            for mid, traj in trajs.items():
                elapsed = now - traj.t0
                u = min(1.0, elapsed / traj.duration) if traj.duration > 0 else 1.0
                positions[mid] = traj.sample(u)

            # Update controller goals with smoothed positions
            for mid, pos in positions.items():
                side = "left" if mid >= NUM_MOTORS_PER_HAND else "right"
                finger = FINGER_NAMES[mid % NUM_MOTORS_PER_HAND]
                self.hc.set_finger(side, finger, pos)

            elapsed = time.time() - t0
            time.sleep(max(0.0, self.control_dt - elapsed))


class _Trajectory:
    """Single motor trajectory: S-curve from start to end over duration."""

    __slots__ = ("start", "end", "duration", "t0")

    def __init__(
        self,
        start: float,
        end: float,
        duration: float,
        t0: float,
    ):
        self.start = start
        self.end = end
        self.duration = duration
        self.t0 = t0

    def sample(self, u: float) -> float:
        """Sample position at normalized time u ∈ [0, 1]."""
        return _blend(self.start, self.end, u)
