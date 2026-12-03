#!/usr/bin/env python3
"""Control 4 fingers only (pinky, ring, middle, index) — no thumb.

Smooth S-curve motion for natural-looking finger movement.

Keys:
  1-4   select finger: 1=pinky 2=ring 3=middle 4=index
  ↑ ↓   open / close selected finger
  [ ]   step smaller / larger
  a     open all 4 (smooth)
  s     close all 4 (smooth fist)
  h     half open (smooth)
  0     open all
  f     close all
  q     quit
"""

import curses
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hand_ctrl.constants import FINGER_NAMES, RIGHT_HAND_IDS, LEFT_HAND_IDS
from hand_ctrl.smooth import SmoothHand

# Only these 4 fingers (no thumb)
FINGERS = ["pinky", "ring", "middle", "index"]
FINGER_LABELS = ["pk", "rn", "md", "ix"]
FINGER_IDS_R = [RIGHT_HAND_IDS[FINGER_NAMES.index(f)] for f in FINGERS]
FINGER_IDS_L = [LEFT_HAND_IDS[FINGER_NAMES.index(f)] for f in FINGERS]

STEP_DEFAULT = 0.05
MOVE_DURATION = 0.25   # seconds per finger move
PRESET_DURATION = 0.4  # seconds for preset gestures


def _bar(q: float, width: int = 30) -> str:
    t = max(0.0, min(1.0, q))
    pos = int(round(t * (width - 1)))
    chars = ["-"] * width
    chars[pos] = "|"
    return "".join(chars)


def main():
    with SmoothHand(network="eth1") as sh:
        curses.wrapper(lambda stdscr: _loop(stdscr, sh))


def _loop(stdscr, sh: SmoothHand):
    curses.curs_set(0)
    stdscr.nodelay(False)
    stdscr.keypad(True)
    stdscr.timeout(100)

    side = "right"
    idx = 0
    step = STEP_DEFAULT
    msg = ""

    while True:
        ids = FINGER_IDS_R if side == "right" else FINGER_IDS_L
        goals = sh.hc.get_goal()
        measured = sh.hc.get_state() or {}

        stdscr.erase()
        h, w = stdscr.getmaxyx()

        def put(y, x, s, attr=0):
            if 0 <= y < h:
                try:
                    stdscr.addstr(y, x, s[:max(0, w - x - 1)], attr)
                except curses.error:
                    pass

        put(0, 0, f" 4 FINGERS  [{side.upper()}]  smooth  ·  q=quit ", curses.A_REVERSE)

        for i in range(4):
            mid = ids[i]
            mq = measured.get(mid, 0.0)
            gq = goals.get(mid, 0.0)
            marker = " ▸" if i == idx else "  "
            put(
                2 + i, 2,
                f" {FINGER_LABELS[i]} {FINGERS[i]:10}  "
                f"meas={mq:.3f}  {_bar(mq)}  goal={gq:.3f}{marker}",
                curses.A_BOLD if i == idx else 0,
            )

        put(7, 2, f"step={step:.3f}  {msg}", curses.A_BOLD)
        put(9, 2, "1-4 select  ↑↓ adjust  [ ] step  a=open  s=close  h=half", curses.A_DIM)
        put(10, 2, "Tab=side  0=open all  f=fist all  q=quit", curses.A_DIM)

        stdscr.refresh()

        try:
            key = stdscr.getch()
        except KeyboardInterrupt:
            break
        if key == -1:
            continue

        if key in (ord("q"), ord("Q")):
            break

        if key == 9:  # Tab
            side = "left" if side == "right" else "right"
            msg = f"side {side}"

        elif key in (ord("1"), ord("2"), ord("3"), ord("4")):
            idx = key - ord("1")
            msg = f"select {FINGERS[idx]}"

        elif key in (curses.KEY_UP, ord("w"), ord("+"), ord("=")):
            g = goals.get(ids[idx], 0.0)
            new_g = min(1.0, g + step)
            sh.move_finger(side, FINGERS[idx], new_g, duration=MOVE_DURATION)
            msg = f"{FINGERS[idx]} → {new_g:.3f}"

        elif key in (curses.KEY_DOWN, ord("z"), ord("-")):
            g = goals.get(ids[idx], 0.0)
            new_g = max(0.0, g - step)
            sh.move_finger(side, FINGERS[idx], new_g, duration=MOVE_DURATION)
            msg = f"{FINGERS[idx]} → {new_g:.3f}"

        elif key == ord("["):
            step = max(0.01, step * 0.5)
            msg = f"step {step:.3f}"
        elif key == ord("]"):
            step = min(1.0, step * 2.0)
            msg = f"step {step:.3f}"

        elif key == ord("a"):
            for i in range(4):
                sh.move_finger(side, FINGERS[i], 0.0, duration=PRESET_DURATION)
            msg = "open all"
        elif key == ord("s"):
            for i in range(4):
                sh.move_finger(side, FINGERS[i], 1.0, duration=PRESET_DURATION)
            msg = "close all"
        elif key == ord("h"):
            for i in range(4):
                sh.move_finger(side, FINGERS[i], 0.5, duration=PRESET_DURATION)
            msg = "half"

        elif key == ord("0"):
            sh.gesture("open", duration=PRESET_DURATION)
            msg = "open both"
        elif key == ord("f"):
            sh.gesture("close", duration=PRESET_DURATION)
            msg = "fist both"


if __name__ == "__main__":
    main()
