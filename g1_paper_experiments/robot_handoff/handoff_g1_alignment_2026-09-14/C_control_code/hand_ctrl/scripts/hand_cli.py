#!/usr/bin/env python3
"""CLI to control Inspire RH56DFQ hands on Unitree G1 EDU.

WARNING: Clear space around the robot. Hands will move.

Usage:
  python3 scripts/hand_cli.py state                    # read current positions
  python3 scripts/hand_cli.py open                     # open both hands
  python3 scripts/hand_cli.py close                    # close both hands (fist)
  python3 scripts/hand_cli.py preset pinch             # apply preset gesture
  python3 scripts/hand_cli.py set right index 0.8      # set one finger
  python3 scripts/hand_cli.py set right 0.5 0.5 0.5 0.5 0.7 0.3  # set all 6
  python3 scripts/hand_cli.py list                     # list presets + fingers
  python3 scripts/hand_cli.py demo                     # demo: open/close cycle
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hand_ctrl.constants import (  # noqa: E402
    DEFAULT_NETWORK,
    DEFAULT_RAMP_S,
    FINGER_NAMES,
    HAND_NAMES,
    ID_TO_NAME,
    LEFT_HAND_IDS,
    NUM_MOTORS_PER_HAND,
    POSE_PRESETS,
    RIGHT_HAND_IDS,
    resolve_finger,
)
from hand_ctrl.controller import InspireHandController  # noqa: E402


def cmd_state(args: argparse.Namespace) -> int:
    """Read current hand positions."""
    hc = InspireHandController(network=args.network)
    if not hc.wait_state(2.0):
        print("No rt/inspire/state — check DFX_inspire_service", file=sys.stderr)
        return 1
    hc.print_state()
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    """List fingers, presets, and motor IDs."""
    print("Inspire RH56DFQ — Finger layout:")
    print("  Motor IDs 0-5:  Right hand")
    for i, name in enumerate(FINGER_NAMES):
        print(f"    {i}: R_{name}")
    print("  Motor IDs 6-11: Left hand")
    for i, name in enumerate(FINGER_NAMES):
        print(f"    {6 + i}: L_{name}")
    print()
    print("Position range: 0.0 (open) .. 1.0 (closed)")
    print()
    print("Presets:")
    for name, vals in sorted(POSE_PRESETS.items()):
        vstr = "  ".join(f"{v:.1f}" for v in vals)
        print(f"  {name:12}  [{vstr}]  (pinky ring mid index tb tr)")
    return 0


def cmd_open(args: argparse.Namespace) -> int:
    """Open hand(s)."""
    hc = InspireHandController(network=args.network)
    try:
        hc.start()
        hc.open_hand(args.side)
        time.sleep(max(0.3, args.hold))
        hc.print_state()
    finally:
        hc.stop()
    return 0


def cmd_close(args: argparse.Namespace) -> int:
    """Close hand(s) to fist."""
    hc = InspireHandController(network=args.network)
    try:
        hc.start()
        hc.close_hand(args.side)
        time.sleep(max(0.3, args.hold))
        hc.print_state()
    finally:
        hc.stop()
    return 0


def cmd_preset(args: argparse.Namespace) -> int:
    """Apply a named preset gesture."""
    hc = InspireHandController(network=args.network)
    try:
        hc.start()
        hc.go_preset(args.name, side=args.side, duration_s=float(args.ramp))
        time.sleep(max(0.3, args.hold))
        hc.print_state()
    finally:
        hc.stop()
    return 0


def cmd_set(args: argparse.Namespace) -> int:
    """Set finger positions.

    Two forms:
      set <side> <finger> <position>     — one finger
      set <side> <v1> <v2> ... <v6>     — all 6 fingers
    """
    hc = InspireHandController(network=args.network)
    try:
        hc.start()
        if len(args.values) == 1 and args.finger:
            # single finger: set right index 0.8
            finger = resolve_finger(args.finger)
            pos = float(args.values[0])
            hc.set_finger(args.side, finger, pos)
            print(f"  {args.side} {finger} = {pos:.3f}")
        elif not args.finger and len(args.values) == NUM_MOTORS_PER_HAND:
            # all 6 fingers: set right 0.5 0.5 0.5 0.5 0.7 0.3
            hc.set_hand(args.side, [float(v) for v in args.values])
            print(f"  {args.side} = {args.values}")
        else:
            print(
                f"Usage: set <side> <finger> <pos>   OR   "
                f"set <side> {','.join(['v'] * NUM_MOTORS_PER_HAND)}",
                file=sys.stderr,
            )
            return 2
        time.sleep(max(0.3, args.hold))
        hc.print_state()
    finally:
        hc.stop()
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    """Demo: cycle through preset gestures."""
    hc = InspireHandController(network=args.network)
    try:
        hc.start()
        presets = args.presets if args.presets else ["open", "close", "half"]
        print(f"Demo: cycling {presets} (Ctrl+C to stop)")
        while True:
            for name in presets:
                print(f"  → {name}")
                hc.go_preset(name, duration_s=float(args.ramp))
                time.sleep(float(args.hold))
    except KeyboardInterrupt:
        print("\nDemo stopped.")
    finally:
        hc.stop()
    return 0


def cmd_tui(args: argparse.Namespace) -> int:
    """Fullscreen TUI for hand control."""
    from hand_ctrl.tui import run_hand_tui
    return run_hand_tui(
        network=args.network,
        step=float(args.step),
        hz=float(args.hz),
    )


def cmd_interactive(args: argparse.Namespace) -> int:
    """Interactive REPL for hand control."""
    hc = InspireHandController(network=args.network)
    try:
        hc.start()
        print(
            "Inspire hand REPL — type 'help' for commands\n"
            "  open / close / half / pinch / point / peace / rock / grip / thumbsup"
        )
        hc.print_state()

        while True:
            try:
                line = input("hand> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not line:
                continue
            parts = line.split()
            cmd = parts[0].lower()

            if cmd in ("q", "quit", "exit"):
                break
            if cmd in ("h", "help", "?"):
                print(
                    "  open [side]           close [side]          half [side]\n"
                    "  pinch / point / peace / rock / grip / thumbsup\n"
                    "  set <side> <finger> <0..1>\n"
                    "  set <side> <v1> <v2> <v3> <v4> <v5> <v6>\n"
                    "  state / show          list                   demo"
                )
                continue
            if cmd in ("state", "show", "q"):
                hc.print_state()
                continue
            if cmd == "list":
                cmd_list(args)
                continue
            if cmd == "demo":
                cmd_demo(args)
                continue

            # Preset gestures: open/close/half/pinch/point/peace/rock/grip/thumbsup
            if cmd in POSE_PRESETS:
                side = parts[1] if len(parts) > 1 else None
                if side and side not in ("left", "right", "l", "r"):
                    side = None
                hc.go_preset(cmd, side=side)
                print(f"  → {cmd}" + (f" ({side})" if side else ""))
                continue

            # set <side> <finger> <pos>
            if cmd == "set" and len(parts) >= 4:
                side = parts[1]
                finger = resolve_finger(parts[2])
                pos = float(parts[3])
                hc.set_finger(side, finger, pos)
                print(f"  {side} {finger} = {pos:.3f}")
                continue

            # set <side> <v1> .. <v6>
            if cmd == "set" and len(parts) == NUM_MOTORS_PER_HAND + 2:
                side = parts[1]
                vals = [float(v) for v in parts[2:]]
                hc.set_hand(side, vals)
                print(f"  {side} = {vals}")
                continue

            print(f"  unknown: {line!r}  (type help)")

        print("Releasing hand stream...")
    finally:
        hc.stop()
    print("Done.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Inspire RH56DFQ hand control for Unitree G1 EDU"
    )
    parser.add_argument(
        "-n", "--network",
        default=DEFAULT_NETWORK,
        help=f"DDS interface (default: {DEFAULT_NETWORK})",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("state", help="Read current hand positions")
    p.set_defaults(func=cmd_state)

    p = sub.add_parser("list", help="List fingers, presets, motor IDs")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("open", help="Open hand(s)")
    p.add_argument("side", nargs="?", default=None, help="left/right/both")
    p.add_argument("--hold", type=float, default=0.5)
    p.set_defaults(func=cmd_open)

    p = sub.add_parser("close", help="Close hand(s) to fist")
    p.add_argument("side", nargs="?", default=None, help="left/right/both")
    p.add_argument("--hold", type=float, default=0.5)
    p.set_defaults(func=cmd_close)

    p = sub.add_parser("preset", help="Apply preset gesture")
    p.add_argument("name", choices=list(POSE_PRESETS.keys()))
    p.add_argument("side", nargs="?", default=None, help="left/right/both")
    p.add_argument("--ramp", type=float, default=DEFAULT_RAMP_S)
    p.add_argument("--hold", type=float, default=0.5)
    p.set_defaults(func=cmd_preset)

    p = sub.add_parser("set", help="Set finger position(s)")
    p.add_argument("side", help="left or right")
    p.add_argument("finger", nargs="?", default=None, help="finger name (for single)")
    p.add_argument("values", nargs="*", type=float, help="position value(s)")
    p.add_argument("--hold", type=float, default=0.5)
    p.set_defaults(func=cmd_set)

    p = sub.add_parser("demo", help="Demo: cycle through presets")
    p.add_argument("presets", nargs="*", help="preset names to cycle (default: open close half)")
    p.add_argument("--ramp", type=float, default=DEFAULT_RAMP_S)
    p.add_argument("--hold", type=float, default=1.0)
    p.set_defaults(func=cmd_demo)

    p = sub.add_parser("tui", help="Fullscreen TUI: arrows + presets + undo")
    p.add_argument("--step", type=float, default=0.05, help="Step size per arrow")
    p.add_argument("--hz", type=float, default=50.0, help="Publish Hz")
    p.set_defaults(func=cmd_tui)

    p = sub.add_parser("repl", help="Interactive REPL for hand control")
    p.set_defaults(func=cmd_interactive)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
