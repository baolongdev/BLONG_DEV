#!/usr/bin/env python3
"""Smooth hand demo — showcases fluid finger movements.

Ctrl+C to stop at any time.
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hand_ctrl.smooth import SmoothHand


def demo_fingers(sh: SmoothHand, side: str = "right") -> None:
    """Individual finger control demo."""
    print(f"=== Finger control ({side}) ===")

    # Open all
    sh.gesture("open", side=side, duration=0.4)
    time.sleep(0.5)

    # Close one by one
    for i, name in enumerate(["pinky", "ring", "middle", "index"]):
        print(f"  curl {name}")
        sh.move_finger(side, name, 0.9, duration=0.25)
        time.sleep(0.15)

    print("  thumb bend")
    sh.move_finger(side, "thumb_bend", 0.9, duration=0.25)
    time.sleep(0.3)

    # Open one by one (reverse)
    for name in ["index", "middle", "ring", "pinky"]:
        print(f"  open {name}")
        sh.move_finger(side, name, 0.0, duration=0.25)
        time.sleep(0.15)

    sh.move_finger(side, "thumb_bend", 0.0, duration=0.25)
    time.sleep(0.3)


def demo_gestures(sh: SmoothHand, side: str = "right") -> None:
    """Preset gesture sequence demo."""
    print(f"=== Gesture sequence ({side}) ===")
    sequence = [
        ("open", 0.4),
        ("pinch", 0.6),
        ("point", 0.6),
        ("peace", 0.6),
        ("rock", 0.6),
        ("grip", 0.5),
        ("thumbsup", 0.6),
        ("close", 0.5),
        ("half", 0.4),
        ("open", 0.4),
    ]
    for name, hold in sequence:
        print(f"  → {name}")
        sh.gesture(name, side=side, duration=0.4)
        time.sleep(hold)


def demo_wave(sh: SmoothHand, side: str = "right") -> None:
    """Wave animation."""
    print(f"=== Wave ({side}) ===")
    sh.wave(side=side, cycles=2, speed=1.0)


def demo_grasp(sh: SmoothHand, side: str = "right") -> None:
    """Grasp style demo."""
    print(f"=== Grasp styles ({side}) ===")
    for style in ["power", "pinch", "tripod"]:
        print(f"  grasp: {style}")
        sh.grasp(side=side, style=style)
        time.sleep(1.0)
        sh.gesture("open", side=side, duration=0.3)
        time.sleep(0.5)


def demo_ripple(sh: SmoothHand, side: str = "right") -> None:
    """Finger ripple animation."""
    print(f"=== Ripple ({side}) ===")
    sh.ripple(side=side, cycles=2)


def demo_both_hands(sh: SmoothHand) -> None:
    """Both hands synchronized demo."""
    print("=== Both hands ===")
    sh.gesture("open", duration=0.4)
    time.sleep(0.5)

    # Mirror close
    print("  close together")
    sh.gesture("close", duration=0.6)
    time.sleep(0.8)

    # Mirror pinch
    print("  pinch together")
    sh.gesture("pinch", duration=0.5)
    time.sleep(0.8)

    # Open
    print("  open together")
    sh.gesture("open", duration=0.4)
    time.sleep(0.5)

    # Asymmetric: left close, right point
    print("  left=fist, right=point")
    sh.gesture("close", side="left", duration=0.4)
    sh.gesture("point", side="right", duration=0.4)
    time.sleep(1.0)

    # Reset
    sh.gesture("open", duration=0.4)
    time.sleep(0.5)


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Smooth hand demo")
    parser.add_argument("-n", "--network", default="eth1")
    parser.add_argument("--side", default="right", help="left/right/both")
    args = parser.parse_args()

    with SmoothHand(network=args.network) as sh:
        try:
            if args.side == "both":
                demo_both_hands(sh)
            else:
                demo_fingers(sh, args.side)
                demo_gestures(sh, args.side)
                demo_wave(sh, args.side)
                demo_grasp(sh, args.side)
                demo_ripple(sh, args.side)
            print("\nDone!")
        except KeyboardInterrupt:
            print("\nStopped.")


if __name__ == "__main__":
    main()
