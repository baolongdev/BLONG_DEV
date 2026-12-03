"""TUI for Inspire RH56DFQ hand control.

Keys:
  ← →     select finger (pinky → thumb_rotate)
  ↑ ↓     +step / −step position
  Tab     side: LEFT | RIGHT | BOTH
  [ ]     step smaller / larger
  u       undo

  1-9     quick preset (open/close/half/pinch/point/peace/rock/grip/thumbsup)
  s       save current pose
  l       load saved pose
  0       open hand(s)
  f       close hand(s) (fist)

  q / ESC quit + release
"""

from __future__ import annotations

import curses
import math
import time
from typing import Dict, List, Optional

from .constants import (
    DEFAULT_NETWORK,
    DEFAULT_RAMP_S,
    FINGER_NAMES,
    ID_TO_NAME,
    LEFT_HAND_IDS,
    NUM_MOTORS_PER_HAND,
    POSE_PRESETS,
    RIGHT_HAND_IDS,
)
from .controller import InspireHandController

_FINGER_LABELS = ["pk", "rn", "md", "ix", "tb", "tr"]
_SIDES = ("LEFT", "RIGHT", "BOTH")
_PRESET_KEYS = list(POSE_PRESETS.keys())[:9]
_PRESET_BINDINGS = {str(i + 1): name for i, name in enumerate(_PRESET_KEYS)}


def _bar(q: float, lo: float = 0.0, hi: float = 1.0, width: int = 30) -> str:
    if hi <= lo:
        return "-" * width
    t = max(0.0, min(1.0, (q - lo) / (hi - lo)))
    pos = int(round(t * (width - 1)))
    chars = ["-"] * width
    chars[pos] = "|"
    return "".join(chars)


def run_hand_tui(
    network: str = DEFAULT_NETWORK,
    step: float = 0.05,
    hz: float = 50.0,
) -> int:
    hc = InspireHandController(network=network, control_hz=hz)
    hc.start()
    try:
        return curses.wrapper(
            lambda stdscr: _loop(stdscr, hc, step=step)
        )
    finally:
        try:
            hc.stop()
        except Exception:
            pass


def _loop(stdscr, hc: InspireHandController, *, step: float) -> int:
    curses.curs_set(0)
    stdscr.nodelay(False)
    stdscr.keypad(True)
    stdscr.timeout(100)

    side_i = 1  # start RIGHT
    idx = 0     # finger index 0-5
    step_size = float(step)
    msg = "ready  (←→ finger  ↑↓ position  Tab side)"
    last_delta = 0.0
    undo_stack: List[Dict[int, float]] = []
    max_undo = 40

    def push_undo():
        undo_stack.append(dict(hc.get_goal()))
        if len(undo_stack) > max_undo:
            del undo_stack[0]

    def current_ids() -> List[int]:
        side = _SIDES[side_i]
        if side == "RIGHT":
            return [RIGHT_HAND_IDS[idx]]
        if side == "LEFT":
            return [LEFT_HAND_IDS[idx]]
        return [LEFT_HAND_IDS[idx], RIGHT_HAND_IDS[idx]]

    def nudge_selected(delta: float) -> float:
        ids = current_ids()
        push_undo()
        before = hc.get_goal().get(ids[0], 0.0)
        for mid in ids:
            g = hc.get_goal().get(mid, 0.0)
            hc.set_finger(
                "left" if mid >= NUM_MOTORS_PER_HAND else "right",
                FINGER_NAMES[mid % NUM_MOTORS_PER_HAND],
                g + delta,
            )
        after = hc.get_goal().get(ids[0], 0.0)
        return after - before

    while True:
        _draw(stdscr, hc, side_i, idx, step_size, last_delta, msg, len(undo_stack))

        try:
            key = stdscr.getch()
        except KeyboardInterrupt:
            break
        if key == -1:
            continue

        # Quit
        if key in (ord("q"), ord("Q")):
            break
        if key == 27:
            msg = "press q to quit"
            continue

        # Tab: cycle side
        if key == 9:
            side_i = (side_i + 1) % 3
            msg = f"side {_SIDES[side_i]}"

        # Arrow left / right: select finger
        elif key in (curses.KEY_LEFT, ord("a")):
            idx = (idx - 1) % 6
            msg = f"finger {FINGER_NAMES[idx]}"
            last_delta = 0.0

        elif key in (curses.KEY_RIGHT, ord("d")):
            idx = (idx + 1) % 6
            msg = f"finger {FINGER_NAMES[idx]}"
            last_delta = 0.0

        # Arrow up / down: nudge position
        elif key in (curses.KEY_UP, ord("w"), ord("+"), ord("=")):
            last_delta = nudge_selected(step_size)
            msg = f"+step {last_delta:+.4f}"

        elif key in (curses.KEY_DOWN, ord("z"), ord("-")):
            last_delta = nudge_selected(-step_size)
            msg = f"−step {last_delta:+.4f}"

        # Step size
        elif key == ord("["):
            step_size = max(0.01, step_size * 0.5)
            msg = f"step {step_size:.3f}"
        elif key == ord("]"):
            step_size = min(1.0, step_size * 2.0)
            msg = f"step {step_size:.3f}"

        # Undo
        elif key in (ord("u"), ord("U")):
            if not undo_stack:
                msg = "undo empty"
            else:
                prev = undo_stack.pop()
                for mid, qv in prev.items():
                    side = "left" if mid >= NUM_MOTORS_PER_HAND else "right"
                    hc.set_finger(side, FINGER_NAMES[mid % NUM_MOTORS_PER_HAND], qv)
                msg = f"undo ({len(undo_stack)} left)"
                last_delta = 0.0

        # Open / Close
        elif key == ord("0"):
            push_undo()
            hc.open_hand()
            msg = "open both"
        elif key == ord("f"):
            push_undo()
            hc.close_hand()
            msg = "fist both"

        # Preset keys 1-9
        elif chr(key) in _PRESET_BINDINGS:
            push_undo()
            name = _PRESET_BINDINGS[chr(key)]
            hc.go_preset(name, duration_s=0.3)
            msg = f"preset {name}"

        # Save / Load
        elif key == ord("s"):
            push_undo()
            hc.go_preset("half", duration_s=0.2)
            msg = "saved (half)"

    return 0


def _draw(
    stdscr,
    hc: InspireHandController,
    side_i: int,
    idx: int,
    step_size: float,
    last_delta: float,
    msg: str,
    undo_n: int,
) -> None:
    side = _SIDES[side_i]
    measured = hc.get_state() or {}
    goals = hc.get_goal()

    stdscr.erase()
    h, w = stdscr.getmaxyx()

    def put(y: int, x: int, s: str, attr: int = 0) -> None:
        if 0 <= y < h:
            try:
                stdscr.addstr(y, x, s[: max(0, w - x - 1)], attr)
            except curses.error:
                pass

    put(0, 0, " INSPIRE HAND TUI  ·  arrows  ·  q=quit ", curses.A_REVERSE)

    # Show both hands overview
    put(2, 2, "RIGHT hand:", curses.A_BOLD)
    for i in range(6):
        mid = RIGHT_HAND_IDS[i]
        mq = measured.get(mid, 0.0)
        gq = goals.get(mid, 0.0)
        tag = _FINGER_LABELS[i]
        marker = " <" if side == "RIGHT" and i == idx else "  "
        put(
            3 + i, 2,
            f"  {tag} {FINGER_NAMES[i]:14} {mq:5.2f}  {_bar(mq)}  goal={gq:.2f}{marker}",
        )

    put(10, 2, "LEFT hand:", curses.A_BOLD)
    for i in range(6):
        mid = LEFT_HAND_IDS[i]
        mq = measured.get(mid, 0.0)
        gq = goals.get(mid, 0.0)
        tag = _FINGER_LABELS[i]
        marker = " <" if side == "LEFT" and i == idx else "  "
        put(
            11 + i, 2,
            f"  {tag} {FINGER_NAMES[i]:14} {mq:5.2f}  {_bar(mq)}  goal={gq:.2f}{marker}",
        )

    put(18, 2, f"side=[{side}]  step={step_size:.3f}  undo={undo_n}  lastΔ={last_delta:+.4f}", curses.A_BOLD)
    put(19, 2, f"msg  {msg}", curses.A_BOLD)

    put(21, 2, "←→ finger  ↑↓ adjust  Tab side  [ ] step  u undo", curses.A_DIM)
    put(22, 2, "0 open  f fist  1-9 preset  q quit", curses.A_DIM)

    # Preset legend
    preset_line = "  ".join(f"{i+1}={n}" for i, n in enumerate(_PRESET_KEYS))
    put(23, 2, preset_line, curses.A_DIM)

    stdscr.refresh()
