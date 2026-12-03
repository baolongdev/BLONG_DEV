"""TUI: arm control (arrows) + walk control (WASD).

Mode switch is BACKSLASH, not Tab. Tab is spent on the side cycle in ARM mode,
which is used constantly; making it a 4-way cycle that can drop an operator
into WALK by one keypress too many is not a trade worth making on a robot that
walks. `\\` toggles, and Tab still gets you back out of WALK.

ARM MODE:
  ← →     select joint (within L / R / BOTH)
  ↑ ↓     +step / −step   (also w / q)
  Tab     side: LEFT | RIGHT | BOTH
  \\       switch to WALK
  [ ]     step smaller / larger
  u       undo (previous dual-arm pose)
  0       restore start pose (when entered TUI)
  h       hold goal ← measured
  s then 1-9   save current pose → slot N
  g then 1-9   go to (load) slot N
  x then 1-9   delete slot N
  A            append current pose to sequence 'main'
  C            clear sequence 'main'
  p            play sequence 'main'
  l            list slots / sequence

WALK MODE (keys accept either case):
  w/s     forward / back  (vx)
  a/d     strafe left / right  (vy)
  q/e     rotate left / right  (omega)
  x       stop all movement
  f       advance FSM from where the robot IS: damp → stand → walk (no wrap)
  1/3/4   FSM direct: 1=damp 3=sit 4=stand
  5       FSM: 500 (walk/ready)
  +/-     speed step ±0.01
  v       show walk status
  Tab \\   switch back to ARM

The velocity keys only reach the robot in FSM 500/501/801. In any other state
LocoClient.Move() is acknowledged and ignored, so they are refused here with a
message instead of reporting a speed the robot is not going to walk at. The
header carries a READY TO WALK / NOT READY banner for the same reason. FSM keys
are queued for the heartbeat thread rather than sent inline — a round-trip on
the curses thread froze the UI for up to a second per press.

GLOBAL:
  ESC     quit + release. With an s/g/x slot prompt open, the first ESC
          cancels the prompt (that is what the prompt advertises) and a
          second one quits. Quitting is safe: StopMove goes out, then
          arm_sdk ramps down over 3s.

'q' is a movement key, NOT quit — ARM −step, WALK rotate left. It was quit
until the keys were remapped, so the ramp abort polls moved to ESC-only:
sharing the abort with a key that also drives the arm is a trap.
"""

from __future__ import annotations

import curses
import math
import time
from typing import Dict, List, Optional

from .constants import (
    ARM_JOINT_IDS,
    ARM_JOINT_NAMES,
    DEFAULT_FINE_MAX_SPEED,
    DEFAULT_KD_WAIST,
    DEFAULT_KP_WAIST,
    DEFAULT_PLAY_HOLD_S,
    DEFAULT_PLAY_RAMP_S,
    DEFAULT_MAX_DELTA_RAD,
    DEFAULT_NETWORK,
    DEFAULT_STEP_RAD,
    DEFAULT_WALK_MAX_SPEED,
    G1_JOINT_SERIAL_NAMES,
    LEFT_JOINT_IDS,
    RIGHT_JOINT_IDS,
    WAIST_JOINT_IDS,
    WAIST_JOINT_NAMES,
    FSM_DIRECT_KEYS,
    FSM_LABELS,
    FSM_WALK_CYCLE,
    FSM_WALK_READY,
    VALID_WALK_FSM,
)
from .joint_controller import ArmJointController, joint_limit
from .pose_store import PoseStore

_SIDES = ("LEFT", "RIGHT", "BOTH")

# FSM cycle order for 'f' key
_FSM_CYCLE = FSM_WALK_CYCLE

# One string, used by the header, the startup line and every "back to ARM"
# message — they disagreed before, and the one that was wrong (Tab=WALK) was
# the one printed biggest.
ARM_HINT = "ARM: arrows move joints · Tab=side · \\=walk · ESC=quit"

# Idle redraw period per mode (ms). getch() returns as soon as a key is ready
# regardless of this, so it only sets how often the screen refreshes with NO
# input — i.e. how smoothly a continuously-changing value renders.
#
# WALK needs the faster rate: velocity decays continuously in the background, so
# at 10 Hz the readout stepped down in visible jumps rather than sliding. Its
# redraw is cheap now (no RPC, no jc locks). ARM stays at 10 Hz — nothing moves
# between keypresses, and every ARM redraw costs three jc-lock acquisitions
# against the 250 Hz publish thread.
_TIMEOUT_MS_ARM = 100   # 10 Hz
_TIMEOUT_MS_WALK = 33   # ~30 Hz

# Age past which the cached FSM id is not trustworthy enough to gate keys on.
_FSM_STALE_S = 3.0

# ncurses waits this long after a bare ESC to see if a escape sequence follows.
# The default is a full second, which reads as a frozen TUI every time an
# operator presses ESC to cancel a slot prompt. read_key() does its own decoding
# with a 30ms window, so ncurses needs no more than that.
_ESCDELAY_MS = 25


def _bar(q: float, lo: float, hi: float, width: int = 28) -> str:
    if hi <= lo:
        return "-" * width
    t = max(0.0, min(1.0, (q - lo) / (hi - lo)))
    pos = int(round(t * (width - 1)))
    chars = ["-"] * width
    chars[pos] = "|"
    return "".join(chars)


def _vel_bar(v: float, max_v: float = DEFAULT_WALK_MAX_SPEED, width: int = 20) -> str:
    """Velocity bar: center=0, left=negative, right=positive."""
    if max_v <= 0:
        return "-" * width
    mid = width // 2
    t = max(-1.0, min(1.0, v / max_v))
    # span mid-1 either side, so full scale lands inside the bar — the old
    # (width-1)/2 put pos at 20 for t=1.0 and the marker vanished at top speed
    pos = int(round(mid + t * (mid - 1)))
    chars = ["-"] * width
    chars[mid] = "|"
    if 0 <= pos < width:
        chars[pos] = "+"
    return "".join(chars)


def _qmap_copy(q: Dict[int, float]) -> Dict[int, float]:
    return {int(k): float(v) for k, v in q.items()}


def _fsm_request(wc, target: int) -> str:
    """Queue an FSM transition and return the line to show while it flies.

    Non-blocking on purpose. set_fsm() is a round-trip bounded by the RPC
    timeout, and running it inline on the curses thread froze the redraw loop
    for up to a second per FSM keypress — during which the tty banked every
    other key the operator hit and replayed them as a burst afterwards. The
    outcome (sent / rejected / no reply) lands in wc.fsm_request_result() and is
    drawn by _draw_walk.
    """
    wc.request_fsm(target)
    return f"FSM {target} ({FSM_LABELS.get(target, '?')}) requested…"


def run_arrow_tui(
    network: str = DEFAULT_NETWORK,
    *,
    step_rad: float = DEFAULT_STEP_RAD,
    max_delta: float = DEFAULT_MAX_DELTA_RAD,
    max_speed: float = DEFAULT_FINE_MAX_SPEED,
    start_index: int = 3,
    hz: float = 250.0,
    kp: float = 80.0,
    kd: float = 3.0,
    kp_waist: float = DEFAULT_KP_WAIST,
    kd_waist: float = DEFAULT_KD_WAIST,
    lock_waist: bool = True,
    store_path=None,
    play_hold_s: float = DEFAULT_PLAY_HOLD_S,
    play_ramp_s: float = DEFAULT_PLAY_RAMP_S,
    enable_walk: bool = False,
) -> int:
    jc = ArmJointController(
        network=network,
        max_joint_speed=max_speed,
        control_hz=hz,
        kp=kp,
        kd=kd,
        kp_waist=kp_waist,
        kd_waist=kd_waist,
        lock_waist=lock_waist,
    )
    wc = None
    if enable_walk:
        from .walk_controller import WalkController
        wc = WalkController(network=network, init_factory=False)
        wc.start_heartbeat()

    store = PoseStore(store_path)
    jc.start()
    try:
        return curses.wrapper(
            lambda stdscr: _loop(
                stdscr,
                jc,
                wc,
                store,
                step_rad=step_rad,
                max_delta=max_delta,
                idx=max(0, min(6, start_index % 7)),
                side_i=0 if start_index < 7 else 1,
                play_hold_s=play_hold_s,
                play_ramp_s=play_ramp_s,
            )
        )
    finally:
        # Stop walk first (kill heartbeat, then send stop velocity).
        # Two separate try blocks on purpose: these used to share one, so a
        # throw out of stop_heartbeat() skipped wc.stop() entirely and left the
        # robot coasting on its last velocity until the firmware watchdog.
        # Stopping the robot is not allowed to depend on a clean thread join.
        if wc is not None:
            try:
                wc.stop_heartbeat()
            except Exception as e:
                print(f"  WARN walk heartbeat: {e}")
            try:
                wc.stop()
            except Exception as e:
                print(f"  WARN walk stop: {e}")
        # Then safe-release arm stream
        try:
            jc.stop(release=True, release_s=3.0)
        except Exception as e:
            print(f"  WARN stop: {e}")
            try:
                jc.stop(release=True, release_s=2.0)
            except Exception:
                pass


def _loop(
    stdscr,
    jc: ArmJointController,
    wc,  # Optional[WalkController]
    store: PoseStore,
    *,
    step_rad: float,
    max_delta: float,
    idx: int,
    side_i: int,
    play_hold_s: float,
    play_ramp_s: float,
) -> int:
    curses.curs_set(0)
    stdscr.nodelay(False)
    stdscr.keypad(True)
    try:
        curses.set_escdelay(_ESCDELAY_MS)
    except (AttributeError, curses.error):
        pass  # Python < 3.9, or a curses build without it

    step = float(step_rad)
    max_d = float(max_delta)
    msg = f"ready  ({ARM_HINT})"
    last_delta = 0.0
    pending: Optional[str] = None  # "save" | "goto" | "delete"
    mode = "ARM"  # current TUI mode

    def ui_timeout() -> int:
        """Idle redraw period for the current mode."""
        return _TIMEOUT_MS_WALK if mode == "WALK" else _TIMEOUT_MS_ARM

    stdscr.timeout(ui_timeout())

    def read_key():
        """getch() plus our own ESC / CSI decoding.

        keypad(True) already decodes arrows on a local terminal; this covers
        sessions where the raw escape sequence arrives instead. Two rules:

        A real ESC must come back as 27. It is the documented cancel key for the
        slot prompts, and the old code returned -1 for "ESC followed by anything
        we don't recognise" — swallowing both the ESC and the key after it.

        No byte of a sequence we do not understand may leak out as an ordinary
        keypress. ctrl-arrow is ESC [ 1 ; 5 A: the tail used to be read back as
        separate keys, so its '5' reached the WALK FSM handler and commanded the
        robot into FSM 500 (walk/ready) because the operator pressed ctrl-left.
        """
        key = stdscr.getch()
        if key != 27:
            return key

        def restore():
            stdscr.nodelay(False)
            stdscr.timeout(ui_timeout())
            stdscr.keypad(True)

        stdscr.nodelay(True)
        stdscr.timeout(30)
        n1 = stdscr.getch()

        if n1 == -1:  # bare ESC
            restore()
            return 27
        if n1 != ord("["):  # ESC + an ordinary key: hand the key back
            try:
                curses.ungetch(n1)
            except curses.error:
                pass
            restore()
            return 27

        n2 = stdscr.getch()
        arrow = {
            ord("A"): curses.KEY_UP,
            ord("B"): curses.KEY_DOWN,
            ord("C"): curses.KEY_RIGHT,
            ord("D"): curses.KEY_LEFT,
        }.get(n2, -1)
        if arrow == -1 and n2 != -1 and not (0x40 <= n2 <= 0x7E):
            # n2 is a CSI parameter byte, so more of the sequence is still
            # queued. Drain it to its final byte (0x40-0x7E) instead of letting
            # the remainder surface as keystrokes. Bounded so a truncated
            # sequence cannot spin here.
            for _ in range(16):
                c = stdscr.getch()
                if c == -1 or 0x40 <= c <= 0x7E:
                    break
        restore()
        return arrow

    # undo stack + start pose
    start_pose = _qmap_copy(jc.get_target_q())
    undo_stack: List[Dict[int, float]] = []
    max_undo = 40

    def push_undo() -> None:
        undo_stack.append(_qmap_copy(jc.get_target_q()))
        if len(undo_stack) > max_undo:
            del undo_stack[0]

    def apply_pose(
        qmap: Dict[int, float],
        *,
        ramp: float = 0.0,
        record_undo: bool = True,
        should_abort=None,
    ) -> bool:
        if record_undo:
            push_undo()
        if ramp > 0:
            return jc.go_pose(
                qmap, duration_s=ramp, warn=False, should_abort=should_abort
            )
        for mid, q in qmap.items():
            jc.set_joint(mid, q, relative=False, warn=False, max_delta=None)
        return True

    def apply_pose_ui(
        qmap: Dict[int, float],
        *,
        ramp: float,
        record_undo: bool = True,
    ) -> bool:
        """apply_pose() with a q/ESC abort poll. Returns False if aborted.

        go_pose() blocks the curses thread for the whole ramp. The '0' and
        'g'+digit keys used to call it with no should_abort at all, so the TUI
        was frozen for play_ramp_s (1.5s by default) with no way to stop the arm
        — and every key struck in that window sat in the tty and drained
        afterwards, which is the same "nothing happens, then everything at once"
        the walk path suffered from. flushinp() drops that backlog rather than
        replaying a burst of stale keys into the arm.
        """
        aborted = False

        def abort_pressed() -> bool:
            # ESC only. 'q' is a movement key now, and aborting a ramp on the
            # same key the operator uses to step the arm down is a trap.
            nonlocal aborted
            if not aborted and stdscr.getch() == 27:
                aborted = True
            return aborted

        stdscr.nodelay(True)
        try:
            apply_pose(
                qmap, ramp=ramp, record_undo=record_undo,
                should_abort=abort_pressed,
            )
        finally:
            stdscr.nodelay(False)
            stdscr.timeout(ui_timeout())
            curses.flushinp()
        return not aborted

    def current_mid() -> int:
        side = _SIDES[side_i]
        if side == "LEFT":
            return LEFT_JOINT_IDS[idx]
        if side == "RIGHT":
            return RIGHT_JOINT_IDS[idx]
        return LEFT_JOINT_IDS[idx]

    def nudge_selected(delta: float) -> float:
        # No poking at jc._releasing / jc._weight_goal here: jc.nudge() already
        # clears release-hold and re-arms the weight, under its own lock.
        push_undo()
        side = _SIDES[side_i]
        if side == "BOTH":
            lm = LEFT_JOINT_IDS[idx]
            rm = RIGHT_JOINT_IDS[idx]
            b0 = jc.get_target_q()[lm]
            a_l = jc.nudge(lm, delta, max_delta=max_d, warn=False)
            a_r = jc.nudge(rm, delta, max_delta=max_d, warn=False)
            jc.boost_cmd_toward_goal([lm, rm])
            return a_l - b0
        mid = current_mid()
        b0 = jc.get_target_q()[mid]
        after = jc.nudge(mid, delta, max_delta=max_d, warn=False)
        jc.boost_cmd_toward_goal([mid])
        return after - b0

    def play_names(names: List[str]) -> str:
        if not names:
            return "seq empty"

        aborted = False

        def abort_pressed() -> bool:
            """Poll for ESC. Passed into the ramp so it is interruptible.

            Without this the abort key was only read during the hold phase —
            every go_pose() ramp swallowed keys for its full duration, so on a
            long sequence the abort key simply did not stop the arm.

            ESC only: 'q' steps the arm down now, and an abort sharing a key
            with a movement command is a trap.
            """
            nonlocal aborted
            if not aborted and stdscr.getch() == 27:
                aborted = True
            return aborted

        ok = 0
        stdscr.nodelay(True)  # so the abort poll never blocks the ramp
        try:
            for i, name in enumerate(names):
                qmap = store.get_pose_qmap(name)
                if not qmap:
                    continue
                apply_pose(qmap, ramp=play_ramp_s, record_undo=(i == 0),
                           should_abort=abort_pressed)
                if aborted:
                    return f"play aborted at {name}"
                t_end = time.monotonic() + play_hold_s
                while time.monotonic() < t_end:
                    _draw(stdscr, jc, wc, store, mode=mode, side_i=side_i, idx=idx,
                          step=step, max_d=max_d, mid=current_mid(),
                          last_delta=last_delta,
                          msg=f"play {name} ({i + 1}/{len(names)})  ESC=abort",
                          pending=None, undo_n=len(undo_stack))
                    time.sleep(0.05)
                    if abort_pressed():
                        return f"play aborted at {name}"
                ok += 1
        finally:
            stdscr.nodelay(False)
            stdscr.timeout(ui_timeout())
            # Drop whatever piled up during the ramps instead of replaying it.
            curses.flushinp()
        return f"played {ok} poses"

    while True:
        mid = current_mid()
        _draw(stdscr, jc, wc, store, mode=mode, side_i=side_i, idx=idx,
              step=step, max_d=max_d, mid=mid, last_delta=last_delta,
              msg=msg, pending=pending, undo_n=len(undo_stack))

        try:
            key = read_key()
        except KeyboardInterrupt:
            break

        if key == -1:
            continue

        # --- Tab: leave WALK, or cycle side inside ARM ---
        if key == 9:
            if mode == "WALK":
                mode = "ARM"
                msg = ARM_HINT
                stdscr.timeout(ui_timeout())
            else:
                side_i = (side_i + 1) % 3
                msg = f"side {_SIDES[side_i]}"
            last_delta = 0.0
            continue
        if key == ord("\\"):  # backslash: toggle mode
            if mode == "ARM":
                # Refuse to enter WALK without a controller. The key block
                # below is guarded by `mode == "WALK"`, so a wc-less WALK mode
                # fell straight through to the ARM handlers: the screen said
                # "walk not available" while w/a/s/d quietly drove the arm.
                if wc is None:
                    msg = "walk disabled — restart with --walk"
                    continue
                mode = "WALK"
                msg = "→ WALK mode  (wasd move, f=FSM, Tab/\\=back)"
            else:
                mode = "ARM"
                msg = ARM_HINT
            stdscr.timeout(ui_timeout())
            last_delta = 0.0
            continue

        # --- ESC: cancel a pending prompt, else quit (global) ---
        #
        # ESC is the quit key; 'q' is a movement key (ARM −step, WALK rotate
        # left). A pending s/g/x slot prompt still swallows ESC as "cancel"
        # first, because that is what the prompt tells the operator ESC does and
        # quitting the whole TUI is a surprising way to honour it. Press ESC
        # again with no prompt open to quit.
        #
        # Quitting is a safe operation: the caller's finally sends StopMove and
        # then ramps arm_sdk down over 3s, so a stray ESC on a noisy SSH link
        # costs a restart, not a dropped arm.
        if key == 27:
            if pending is not None:
                pending = None
                msg = "cancel"
                continue
            break

        # ========================================
        #  WALK MODE
        # ========================================
        if mode == "WALK":
            # wc is never None here — entering WALK requires it (see the '\'
            # handler). Keys are matched case-insensitively: the docs have
            # always written them uppercase, and a capslocked X that does not
            # stop the robot is not an acceptable way to learn that.
            ch = chr(key).lower() if 0 <= key < 256 else ""

            # Velocity keys are gated on the FSM. Outside FSM 500/501/801 the
            # robot acknowledges Move() with code 0 and does not take a step, so
            # the TUI happily printed "walk → vx=+0.05" while the robot stood
            # perfectly still. That is the single most confusing failure in this
            # app, and it is easy to land in: 'f' from a standing robot targets
            # stand(4), so an operator who pressed it once and then hit WASD got
            # nothing at all, with every readout claiming success.
            #
            # Only a *known* wrong FSM blocks the key. An unknown or stale cache
            # lets it through with a warning — a TUI that refuses to drive
            # because one GetFsmId failed is worse than one that warns.
            vel_key = ch in ("w", "s", "a", "d", "q", "e") or key in (
                curses.KEY_UP, curses.KEY_DOWN, curses.KEY_LEFT, curses.KEY_RIGHT
            )
            warn = ""
            if vel_key:
                fsm_now, fsm_age = wc.fsm_cached()
                if fsm_now is not None and fsm_age <= _FSM_STALE_S:
                    if fsm_now not in VALID_WALK_FSM:
                        msg = (
                            f"FSM {fsm_now} ({wc.fsm_text(fsm_now)}) ignores "
                            f"velocity — press 5 for walk/ready"
                        )
                        continue
                else:
                    warn = "  [FSM unknown]"

            # bump() does the read-modify-write under the controller's lock and
            # returns what was actually set — printing wc.vx here instead would
            # race the decay thread and could show an already-decayed number.
            if ch == "w" or key == curses.KEY_UP:
                vx, _, _ = wc.bump(dvx=wc.speed_step)
                msg = f"walk → vx={vx:+.2f}"
            elif ch == "s" or key == curses.KEY_DOWN:
                vx, _, _ = wc.bump(dvx=-wc.speed_step)
                msg = f"walk ← vx={vx:+.2f}"
            elif ch == "a" or key == curses.KEY_LEFT:
                _, vy, _ = wc.bump(dvy=wc.speed_step)
                msg = f"strafe ← vy={vy:+.2f}"
            elif ch == "d" or key == curses.KEY_RIGHT:
                _, vy, _ = wc.bump(dvy=-wc.speed_step)
                msg = f"strafe → vy={vy:+.2f}"
            elif ch == "q":
                _, _, om = wc.bump(domega=wc.speed_step)
                msg = f"rotate ← ω={om:+.2f}"
            elif ch == "e":
                _, _, om = wc.bump(domega=-wc.speed_step)
                msg = f"rotate → ω={om:+.2f}"
            elif ch == "x":
                wc.stop()
                # One bounded StopMove still runs on this thread, so drop any
                # keys that landed during it rather than acting on them: the
                # operator who mashes x expects the robot to stop, not to
                # replay whatever else they hit while it was stopping.
                curses.flushinp()
                msg = "STOP"
            elif ch in ("+", "="):
                msg = f"speed_step={wc.adjust_speed_step(+0.01):.2f}"
            elif ch in ("-", "_"):
                msg = f"speed_step={wc.adjust_speed_step(-0.01):.2f}"
            elif ch == "f":
                # Advance from where the robot ACTUALLY is, not from a blind
                # counter. fsm_idx started at 0 (=damp), so the very first 'f'
                # press always targeted stand(4) even on an already-standing
                # robot: the operator saw "FSM → 4", pressed WASD, and nothing
                # moved, because velocity is only accepted in 500. Two presses
                # were needed to walk and nothing on screen said so.
                #
                # It also does NOT wrap. Now that the step is derived from the
                # real FSM, a wrap would mean "press f while the robot is
                # walking → damp", i.e. one deterministic keypress away from
                # dropping a standing robot's motors. 'f' means "get me closer
                # to walking" and saturates at walk/ready; damping is '1', which
                # is what an operator reaching for it will press anyway.
                fsm_now, _ = wc.fsm_cached()
                if fsm_now in _FSM_CYCLE:
                    nxt = min(_FSM_CYCLE.index(fsm_now) + 1, len(_FSM_CYCLE) - 1)
                    target = _FSM_CYCLE[nxt]
                else:
                    # Unknown FSM: go where the operator in WALK mode wants.
                    target = FSM_WALK_READY
                msg = _fsm_request(wc, target)
            elif ch in FSM_DIRECT_KEYS:
                msg = _fsm_request(wc, FSM_DIRECT_KEYS[ch])
            elif ch == "v":
                fsm, _ = wc.fsm_cached()
                vx, vy, om = wc.velocity()
                msg = (
                    f"FSM={fsm}({wc.fsm_text(fsm)}) "
                    f"vx={vx:+.2f} vy={vy:+.2f} ω={om:+.2f}"
                )
            if vel_key and warn:
                msg += warn
            continue

        # ========================================
        #  ARM MODE
        # ========================================

        # --- pending digit mode: s/g/x + 1..9 ---
        if pending is not None:
            # ESC never reaches here — the global handler above cancels pending
            # itself, because it has to run before the WALK dispatch. This is
            # the 'c' half of the advertised "ESC/c cancel".
            if key in (ord("c"), ord("C")):
                pending = None
                msg = "cancel"
                continue
            if ord("1") <= key <= ord("9"):
                n = key - ord("0")
                if pending == "save":
                    store.put_slot(n, jc.get_target_q(), note="tui")
                    msg = f"saved slot{n}"
                elif pending == "goto":
                    qmap = store.get_slot_qmap(n)
                    if qmap is None:
                        msg = f"slot{n} empty"
                    else:
                        ok = apply_pose_ui(qmap, ramp=play_ramp_s)
                        msg = f"goto slot{n}" if ok else f"goto slot{n} aborted"
                elif pending == "delete":
                    if store.delete_slot(n):
                        msg = f"deleted slot{n}"
                    else:
                        msg = f"slot{n} empty"
                pending = None
                last_delta = 0.0
                continue
            if key in (curses.KEY_UP, curses.KEY_DOWN, curses.KEY_LEFT, curses.KEY_RIGHT):
                # An arrow cancels the pending slot prompt and does nothing
                # else. It used to fall through and also move the joint, which
                # overwrote "cancel pending" with a step message — so the arm
                # moved on a keypress the operator meant as an escape.
                pending = None
                msg = "cancel pending"
                continue
            msg = f"{pending}: press 1-9 (ESC/c cancel)"
            continue

        if key in (curses.KEY_LEFT, ord("a")):
            idx = (idx - 1) % 7
            msg = f"select {_tag_for(side_i, idx)}"
            last_delta = 0.0
        elif key in (curses.KEY_RIGHT, ord("d")):
            idx = (idx + 1) % 7
            msg = f"select {_tag_for(side_i, idx)}"
            last_delta = 0.0
        elif key in (curses.KEY_UP, ord("w"), ord("+"), ord("=")):
            last_delta = nudge_selected(step)
            msg = f"+step Δ={last_delta:+.4f}  goal ok"
            if abs(last_delta) < 1e-6:
                msg = "Δ=0 (limit or max_delta?)"
        elif key in (curses.KEY_DOWN, ord("q"), ord("Q"), ord("-"), ord("_")):
            last_delta = nudge_selected(-step)
            msg = f"−step Δ={last_delta:+.4f}  goal ok"
            if abs(last_delta) < 1e-6:
                msg = "Δ=0 (limit or max_delta?)"
        elif key == ord("["):
            step = max(0.005, step * 0.5)
            msg = f"step={math.degrees(step):.2f}°"
        elif key == ord("]"):
            step = min(max_d, step * 2.0)
            msg = f"step={math.degrees(step):.2f}°"
        elif key in (ord("h"), ord("H")):
            push_undo()
            jc.hold_current()
            msg = "hold"
            last_delta = 0.0
        elif key in (ord("u"), ord("U")):
            if not undo_stack:
                msg = "undo empty"
            else:
                prev = undo_stack.pop()
                for m, qv in prev.items():
                    jc.set_joint(m, qv, relative=False, warn=False, max_delta=None)
                jc.boost_cmd_toward_goal(list(prev.keys()))
                msg = f"undo ({len(undo_stack)} left)"
                last_delta = 0.0
        elif key == ord("0"):
            ok = apply_pose_ui(start_pose, ramp=play_ramp_s)
            msg = "restore start pose" if ok else "restore aborted"
            last_delta = 0.0
        elif key == ord("s"):
            pending = "save"
            msg = "SAVE slot: press 1-9  (ESC cancel)"
        elif key == ord("g"):
            pending = "goto"
            msg = "GOTO slot: press 1-9  (ESC cancel)"
        elif key == ord("x"):
            pending = "delete"
            msg = "DELETE slot: press 1-9  (ESC cancel)"
        elif key == ord("A"):
            name = f"seq_{time.strftime('%H%M%S')}"
            base = name
            k = 1
            while name in store.list_poses():
                name = f"{base}_{k}"
                k += 1
            store.put_pose(name, jc.get_target_q(), note="seq append")
            store.append_sequence(name, "main")
            msg = f"seq+ {name} (len={len(store.get_sequence('main'))})"
        elif key == ord("C"):
            store.clear_sequence("main")
            msg = "seq main cleared"
        elif key == ord("p"):
            steps = store.get_sequence("main")
            if not steps:
                steps = [store.slot_name(i) for i in store.slot_filled()]
            msg = play_names(steps)
        elif key == ord("l"):
            filled = store.slot_filled()
            seq = store.get_sequence("main")
            msg = f"slots{filled} seq={seq[-4:] if len(seq) > 4 else seq}"
        elif key == ord("r"):
            step = float(DEFAULT_STEP_RAD)
            msg = "step reset"

    return 0


def _tag_for(side_i: int, idx: int) -> str:
    side = _SIDES[side_i]
    if side == "LEFT":
        return f"L{idx}"
    if side == "RIGHT":
        return f"R{idx}"
    return f"L{idx}+R{idx}"


def _draw(
    stdscr,
    jc: ArmJointController,
    wc,  # Optional[WalkController]
    store: PoseStore,
    *,
    mode: str,
    side_i: int,
    idx: int,
    step: float,
    max_d: float,
    mid: int,
    last_delta: float,
    msg: str,
    pending: Optional[str],
    undo_n: int,
) -> None:
    # NOTE: no state is gathered here on purpose. _draw_arm / _draw_walk each
    # read only what they need — gathering it up front cost three jc lock
    # acquisitions per frame (contending with the 250 Hz publish thread) even
    # in WALK mode, where none of it is drawn.
    stdscr.erase()
    h, w = stdscr.getmaxyx()

    def put(y: int, x: int, s: str, attr: int = 0) -> None:
        if 0 <= y < h:
            try:
                stdscr.addstr(y, x, s[: max(0, w - x - 1)], attr)
            except curses.error:
                pass

    # ---- Header ----
    # Says what the mode-switch key actually is. The old header advertised
    # Tab=WALK, which in ARM mode only cycles the side — the single most
    # visible string in the app pointed at the wrong key.
    if mode == "ARM":
        hdr = " G1 ARM TUI  ·  MODE: ARM  ·  \\=WALK  ·  Tab=side  ·  ESC=quit "
    else:
        hdr = " G1 WALK TUI  ·  MODE: WALK  ·  Tab or \\=ARM  ·  ESC=quit "
    put(0, 0, hdr, curses.A_REVERSE)

    # ---- Mode-specific body ----
    if mode == "ARM":
        _draw_arm(put, jc, store, side_i, idx, step, max_d, mid,
                  last_delta, msg, pending, undo_n)
    else:
        _draw_walk(put, wc, msg)

    stdscr.refresh()


def _draw_arm(put, jc, store, side_i, idx, step, max_d, mid,
              last_delta, msg, pending, undo_n):
    side = _SIDES[side_i]
    tag = _tag_for(side_i, idx)
    name = G1_JOINT_SERIAL_NAMES.get(mid, ARM_JOINT_NAMES[ARM_JOINT_IDS.index(mid)])
    lo, hi = joint_limit(mid)

    measured = jc.get_measured_q() or {}
    goals = jc.get_target_q()
    cmds = jc.get_cmd_q()
    qm = measured.get(mid, float("nan"))
    qg = goals.get(mid, float("nan"))
    qc = cmds.get(mid, float("nan"))

    put(1, 2, f"side   [{side}]   Tab=cycle side   undo={undo_n}     store={store.path.name}")
    put(2, 2, f"joint  {tag}   id={mid}   {name}", curses.A_BOLD)
    put(3, 2, f"limit  [{lo:.4f},{hi:.4f}] rad  ({math.degrees(lo):.0f}°..{math.degrees(hi):.0f}°)")

    # hold=commanded, (m…)=measured. The gap between them is the diagnostic for
    # "the torso feels slack": if hold and m track each other the command is
    # being honoured and any remaining compliance is a gains question
    # (--kp-waist / --kd-waist); if they diverge, the waist command is not
    # reaching the joint at all and gains will not help.
    #
    # The tag used to be the hardcoded string "[LOCKED]", which would have kept
    # claiming a lock even with the lock switched off.
    wh = jc.get_waist_hold()
    wm = jc.get_measured_waist() or {}
    if jc.lock_waist:
        err = max(
            (abs(wh.get(m, 0.0) - wm[m]) for m in WAIST_JOINT_IDS if m in wm),
            default=0.0,
        )
        tag = f"[LOCK kp={jc.kp_waist:g} kd={jc.kd_waist:g} err={err:.3f}]"
    else:
        tag = "[NOT LOCKED --no-waist-lock]"
    put(
        4, 2,
        "waist  " + "  ".join(
            f"{WAIST_JOINT_NAMES[j][6:]}="
            f"{wh.get(WAIST_JOINT_IDS[j], 0):.2f}"
            f"(m{wm.get(WAIST_JOINT_IDS[j], float('nan')):.2f})"
            for j in range(3)
        ) + "  " + tag,
        curses.A_DIM,
    )

    put(6, 2, f"meas   {qm:8.4f} rad  ({math.degrees(qm):7.2f}°)")
    put(7, 2, f"cmd    {qc:8.4f} rad  ({math.degrees(qc):7.2f}°)")
    put(8, 2, f"goal   {qg:8.4f} rad  ({math.degrees(qg):7.2f}°)", curses.A_BOLD)
    put(9, 2, f"bar    [{_bar(qg if math.isfinite(qg) else 0.0, lo, hi)}]")

    if side == "BOTH":
        rm = RIGHT_JOINT_IDS[idx]
        put(10, 2,
            f"mirror R id={rm}  goal={goals.get(rm, float('nan')):7.4f}  "
            f"(↑↓ moves L+R together)")

    put(12, 2,
        f"step {step:.4f}rad ({math.degrees(step):.2f}°)  "
        f"maxΔ {max_d:.4f}  lastΔ {last_delta:+.4f}")
    put(13, 2, f"msg  {msg}" + (f"  [{pending}…]" if pending else ""), curses.A_BOLD)

    parts = []
    for i in range(7):
        t = _tag_for(side_i, i)
        parts.append(f"[{t}]" if i == idx else f" {t} ")
    put(15, 2, "".join(parts))

    filled = set(store.slot_filled())
    slot_line = "slots "
    for i in range(1, 10):
        mark = f"*{i}*" if i in filled else f" {i} "
        slot_line += mark
    put(16, 2, slot_line)
    seq = store.get_sequence("main")
    put(17, 2, f"seq main ({len(seq)}): {','.join(seq[-5:]) if seq else '(empty — p uses slots 1-9)'}")

    put(19, 2, "←→ joint  ↑↓/w,q angle  [ ] step  u undo  0 start  h hold", curses.A_DIM)
    put(20, 2, "s+1-9 save  g+1-9 goto  x+1-9 del  A/C seq  p play  Tab=side  \\=walk", curses.A_DIM)


def _draw_walk(put, wc, msg):
    """Draw walk mode screen."""
    if wc is None:
        # Unreachable now that '\' refuses to enter WALK without a controller;
        # kept as a visible failure rather than an IndexError if that changes.
        put(2, 2, "Walk not available (start with --walk)", curses.A_BOLD)
        put(20, 2, "Tab=arm mode  ESC=quit", curses.A_DIM)
        return

    # FSM state — cached; wc.fsm_id() is a blocking RPC and must never be
    # called from the draw path (it stalled every redraw behind a round-trip).
    fsm_id, fsm_age = wc.fsm_cached()
    fsm_label = wc.fsm_text(fsm_id)
    known = fsm_id is not None and fsm_age <= _FSM_STALE_S
    stale = "" if known else "  (stale)"

    # Readiness banner. Without it the only clue that WASD would be ignored was
    # a two-digit FSM id, and an operator reading "4 (stand)" has no reason to
    # connect that to "the velocity keys do nothing".
    if not known:
        ready, ready_attr = "FSM UNKNOWN — velocity keys not gated", curses.A_BOLD
    elif fsm_id in VALID_WALK_FSM:
        ready, ready_attr = "READY TO WALK", curses.A_BOLD
    else:
        ready = "NOT READY — press 5 (walk/ready); WASD does nothing here"
        ready_attr = curses.A_BOLD | curses.A_REVERSE

    put(1, 2, f"FSM    {fsm_id}  ({fsm_label}){stale}", curses.A_BOLD)
    put(2, 7, ready, ready_attr)
    cycle_str = " → ".join(f"{f}({FSM_LABELS.get(f, '?')})" for f in _FSM_CYCLE)
    put(3, 2, f"cycle  {cycle_str}")

    # Velocity display — one consistent snapshot, not three torn reads
    vx, vy, omega = wc.velocity()
    vmax = wc.max_speed
    put(5, 2, f"vx     {vx:+.2f} m/s  [{_vel_bar(vx, vmax)}]  W/S", curses.A_BOLD)
    put(6, 2, f"vy     {vy:+.2f} m/s  [{_vel_bar(vy, vmax)}]  A/D", curses.A_BOLD)
    put(7, 2, f"omega  {omega:+.2f} r/s  [{_vel_bar(omega, vmax)}]  Q/E", curses.A_BOLD)

    # Speed step
    put(9, 2, f"step   {wc.speed_step:.2f}  (+/- to adjust)")

    # Movement direction indicator
    put(11, 2, "        [W fwd]       ")
    put(12, 2, "[A left] [X stop] [D right]")
    put(13, 2, "        [S back]      ")

    put(15, 2, f"msg  {msg}", curses.A_BOLD)
    # Outcome of the last 'f'/1/3/4/5 press. The request is async now, so this
    # is where "rejected" or "NO REPLY" shows up instead of in msg.
    fsm_req = wc.fsm_request_result()
    if fsm_req:
        put(16, 2, f"fsm  {fsm_req}", curses.A_DIM)
    if wc.rpc_errors:
        put(17, 2, f"!! {wc.rpc_errors} RPC lỗi liên tiếp — robot không phản hồi",
            curses.A_BOLD | curses.A_REVERSE)

    # Help
    put(18, 2, "wasd move  q/e rotate  x stop  f FSM step", curses.A_DIM)
    put(19, 2, "1=damp 3=sit 4=stand 5=walk  +/- speed  v status", curses.A_DIM)
    put(20, 2, "Tab or \\ = arm mode   ESC=quit", curses.A_DIM)
