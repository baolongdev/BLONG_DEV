#!/usr/bin/env python3
"""Smooth open/close cycle — continuous fluid finger movement.

Ctrl+C to stop.

Options:
  --speed  0.5=slow 1.0=normal 2.0=fast
  --side   right/left
  --ripple wave fingers one by one
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hand_ctrl.constants import FINGER_NAMES
from hand_ctrl.smooth import SmoothHand

FINGERS_4 = ["pinky", "ring", "middle", "index"]


def cycle_all(sh: SmoothHand, side: str, speed: float) -> None:
    """All 4 fingers open/close together."""
    dt = 0.6 / speed
    hold = 0.3 / speed
    print(f"Cycle all fingers ({side}) — Ctrl+C to stop")
    while True:
        for f in FINGERS_4:
            sh.move_finger(side, f, 0.0, duration=dt)
        time.sleep(dt + hold)
        for f in FINGERS_4:
            sh.move_finger(side, f, 1.0, duration=dt)
        time.sleep(dt + hold)


def cycle_ripple(sh: SmoothHand, side: str, speed: float) -> None:
    """Fingers open/close one by one like a wave."""
    dt = 0.3 / speed
    hold = 0.15 / speed
    print(f"Ripple {side} — Ctrl+C to stop")
    while True:
        # Curl: pinky → index
        for f in FINGERS_4:
            sh.move_finger(side, f, 1.0, duration=dt)
            time.sleep(hold)
        time.sleep(dt)
        # Uncurl: index → pinky
        for f in reversed(FINGERS_4):
            sh.move_finger(side, f, 0.0, duration=dt)
            time.sleep(hold)
        time.sleep(dt)


def cycle_wave(sh: SmoothHand, side: str, speed: float) -> None:
    """Fingers curl in then out, one at a time, overlapping."""
    dt = 0.25 / speed
    print(f"Wave {side} — Ctrl+C to stop")
    while True:
        for f in FINGERS_4:
            sh.move_finger(side, f, 1.0, duration=dt)
            time.sleep(dt * 0.4)
        time.sleep(dt * 0.8)
        for f in FINGERS_4:
            sh.move_finger(side, f, 0.0, duration=dt)
            time.sleep(dt * 0.4)
        time.sleep(dt * 0.6)


def main():
    p = argparse.ArgumentParser(description="Smooth open/close cycle")
    p.add_argument("--side", default="right", help="right/left")
    p.add_argument("--speed", type=float, default=1.0, help="0.5=slow 1.0=normal 2.0=fast")
    p.add_argument("--mode", choices=["all", "ripple", "wave"], default="all")
    args = p.parse_args()

    with SmoothHand(network="eth1") as sh:
        try:
            if args.mode == "ripple":
                cycle_ripple(sh, args.side, args.speed)
            elif args.mode == "wave":
                cycle_wave(sh, args.side, args.speed)
            else:
                cycle_all(sh, args.side, args.speed)
        except KeyboardInterrupt:
            print("\nStopped.")


if __name__ == "__main__":
    main()
