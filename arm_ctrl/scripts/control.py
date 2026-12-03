#!/usr/bin/env python3
"""CLI to test G1 arm: high-level actions + realtime joint control + walk.

WARNING: Clear space around the robot. Arm will move.

High-level (RPC ExecuteAction):
  python3 scripts/control.py check
  python3 scripts/control.py list
  python3 scripts/control.py run shake_hand
  python3 scripts/control.py release

Realtime joints (DDS rt/arm_sdk stream — not ExecuteAction):
  python3 scripts/control.py tui -y              # ★ minimal arrow-key TUI
  python3 scripts/control.py tui -y --walk       # ★ TUI + walk mode (\\ switches mode)
  python3 scripts/control.py fine -y             # text REPL (+/-)
  python3 scripts/control.py nudge le + -y       # one small step
  python3 scripts/control.py q

Walk (locomotion via LocoClient):
  python3 scripts/control.py tui -y --walk       # TUI: ARM ↔ WALK (\\ ; Tab = back to ARM)
  python3 scripts/control.py walk                # standalone walk REPL
"""

from __future__ import annotations

import argparse
import math
import shlex
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from arm_ctrl.constants import (  # noqa: E402
    ACTION_MAP,
    ARM_JOINT_IDS,
    ARM_JOINT_NAMES,
    DEFAULT_FINE_MAX_SPEED,
    DEFAULT_KD_WAIST,
    DEFAULT_KP_WAIST,
    DEFAULT_MAX_DELTA_RAD,
    DEFAULT_NETWORK,
    DEFAULT_PLAY_HOLD_S,
    DEFAULT_PLAY_RAMP_S,
    DEFAULT_STEP_RAD,
    FSM_DIRECT_KEYS,
    FSM_LABELS,
    JOINT_NAMES_LEFT,
    JOINT_NAMES_RIGHT,
    LEFT_JOINT_IDS,
    RIGHT_JOINT_IDS,
)
from arm_ctrl.controller import ArmActionController, list_interfaces  # noqa: E402
from arm_ctrl.joint_controller import (  # noqa: E402
    ArmJointController,
    clip_joint_with_info,
    joint_label,
    resolve_joint,
)


# ---------------------------------------------------------------------------
# High-level action commands
# ---------------------------------------------------------------------------


def cmd_check(args: argparse.Namespace) -> int:
    print("=== G1 arm check ===")
    print(f"  network: {args.network}")
    print(f"  ifaces:  {', '.join(list_interfaces())}")
    print()
    print("WARNING: Robot must be on same LAN; arm actions need FSM 500/501/801.")
    print("         Joint control uses rt/arm_sdk — stop teleop/debug first.")
    c = ArmActionController(network=args.network)
    time.sleep(0.4)
    c.print_status()
    print()
    c.print_arm_q()
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    print("Built-in arm actions (RPC):")
    for name, aid in sorted(ACTION_MAP.items(), key=lambda x: x[1]):
        print(f"  {aid:3d}  {name}")
    print()
    print("Realtime joint aliases (DDS arm_sdk):")
    print("  LEFT : L0..L6  " + ", ".join(JOINT_NAMES_LEFT))
    print("  RIGHT: R0..R6  " + ", ".join(JOINT_NAMES_RIGHT))
    print("  short: le, re, lsp, rsr, ...  |  motor id 15-28")
    print()
    from arm_ctrl.joint_controller import format_limits_table

    print(format_limits_table(full_body=False))
    print()
    print(format_limits_table(full_body=True))
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    print(f"=== Run action: {args.action!r} ===")
    if not args.yes:
        print("WARNING: Arm will move. Ensure clear space.")
        try:
            input("Press Enter to continue (Ctrl+C cancel)...")
        except KeyboardInterrupt:
            print("\nCancelled.")
            return 130
    c = ArmActionController(network=args.network)
    time.sleep(0.3)
    c.print_status()
    try:
        code = c.execute(
            args.action,
            auto_release=not args.no_release,
            hold=args.hold,
        )
    except KeyError as e:
        print(e, file=sys.stderr)
        return 2
    return 0 if code == 0 else 1


def cmd_release(args: argparse.Namespace) -> int:
    c = ArmActionController(network=args.network)
    return 0 if c.release() == 0 else 1


def cmd_q(args: argparse.Namespace) -> int:
    """Read measured q only (lowstate)."""
    # Prefer joint controller path if user might be mid-session; still OK standalone
    try:
        jc = ArmJointController(network=args.network)
        if not jc.wait_lowstate(2.0):
            print("No rt/lowstate", file=sys.stderr)
            return 1
        # not starting stream — just print measured
        m = jc.get_measured_q()
        if not m:
            return 1
        print("LEFT:")
        for mid, name in zip(LEFT_JOINT_IDS, JOINT_NAMES_LEFT):
            print(f"  {name:22} ({mid})  {m[mid]:.4f} rad")
        print("RIGHT:")
        for mid, name in zip(RIGHT_JOINT_IDS, JOINT_NAMES_RIGHT):
            print(f"  {name:22} ({mid})  {m[mid]:.4f} rad")
        return 0
    except Exception as e:
        print(f"fallback ArmActionController: {e}")
        c = ArmActionController(network=args.network)
        time.sleep(0.5)
        return 0 if c.print_arm_q(timeout=2.0) else 1


# ---------------------------------------------------------------------------
# Realtime joint commands
# ---------------------------------------------------------------------------


def _confirm_move(args: argparse.Namespace) -> bool:
    if getattr(args, "yes", False):
        return True
    print("WARNING: Arm will move under rt/arm_sdk. Clear space. Stop teleop first.")
    try:
        input("Press Enter to continue (Ctrl+C cancel)...")
        return True
    except KeyboardInterrupt:
        print("\nCancelled.")
        return False


def cmd_set(args: argparse.Namespace) -> int:
    """Set one joint: set <joint> <q_rad> (default: small-delta safe)."""
    if not _confirm_move(args):
        return 130
    try:
        mid = resolve_joint(args.joint)
    except KeyError as e:
        print(e, file=sys.stderr)
        return 2

    speed = args.max_speed if args.max_speed is not None else DEFAULT_FINE_MAX_SPEED
    max_delta = None if args.force else float(args.max_delta)
    jc = ArmJointController(network=args.network, max_joint_speed=speed)
    try:
        jc.start()
        before = jc.get_target_q()[mid]
        print(
            f"Set {joint_label(mid)} ({mid}): now={before:.4f} → want {args.q} rad "
            f"(max_delta={max_delta})"
        )

        # Resolve the final target first, then decide how to get there.
        # --ramp used to require --force as well, so the documented default
        # (--ramp 1.5) did nothing at all unless you also opted out of the
        # step cap — the one combination where a ramp matters least.
        target = before + float(args.q) if args.relative else float(args.q)
        if max_delta is not None:
            d = target - before
            if abs(d) > max_delta:
                target = before + (max_delta if d > 0 else -max_delta)
                print(
                    f"  WARN step: |Δq|={abs(d):.4f} > max_delta={max_delta:.4f} rad "
                    f"→ limited to {target - before:+.4f} rad (use --force to override)"
                )
        target, was_clipped, (lo, hi) = clip_joint_with_info(mid, target)
        if was_clipped:
            print(f"  WARN limit: clamped to {target:.4f} [{lo:.4f} .. {hi:.4f} rad]")

        if args.ramp > 0:
            jc.go_pose({mid: target}, duration_s=args.ramp, warn=False)
        else:
            jc.set_joint(mid, target, relative=False, max_delta=None, warn=False)
        time.sleep(max(0.5, args.hold))
        jc.print_q()
    finally:
        jc.stop(release=not args.keep)
    return 0


def cmd_set_side(args: argparse.Namespace) -> int:
    parts = [float(x.strip()) for x in args.q.split(",")]
    if len(parts) != 7:
        print("Need 7 comma-separated rad values for --q", file=sys.stderr)
        return 2
    if not _confirm_move(args):
        return 130
    speed = args.max_speed if args.max_speed is not None else DEFAULT_FINE_MAX_SPEED
    jc = ArmJointController(network=args.network, max_joint_speed=speed)
    try:
        jc.start()
        print(f"Set {args.side}: {parts}")
        if args.ramp > 0:
            ids = LEFT_JOINT_IDS if args.side.startswith("l") else RIGHT_JOINT_IDS
            jc.go_pose(dict(zip(ids, parts)), duration_s=args.ramp)
        else:
            jc.set_side(args.side, parts)
        time.sleep(max(0.5, args.hold))
        jc.print_q(args.side if args.side in ("left", "right") else "both")
    finally:
        jc.stop(release=not args.keep)
    return 0


def cmd_home(args: argparse.Namespace) -> int:
    if not _confirm_move(args):
        return 130
    speed = args.max_speed if args.max_speed is not None else 0.4
    jc = ArmJointController(network=args.network, max_joint_speed=speed)
    try:
        jc.start()
        print(f"Go home (zeros) over {args.ramp}s ...")
        jc.go_home(duration_s=args.ramp)
        time.sleep(args.hold)
        jc.print_q()
    finally:
        jc.stop(release=not args.keep)
    return 0


def cmd_hold(args: argparse.Namespace) -> int:
    """Enable arm_sdk and hold current pose for N seconds."""
    if not _confirm_move(args):
        return 130
    jc = ArmJointController(network=args.network)
    try:
        jc.start()
        print(f"Holding current pose for {args.hold}s (Ctrl+C to release)...")
        jc.print_q()
        t_end = time.time() + args.hold
        while time.time() < t_end:
            time.sleep(0.2)
    except KeyboardInterrupt:
        print("\nInterrupted.")
    finally:
        jc.stop(release=True)
    return 0


def _parse_step_token(tok: str, step_rad: float) -> float:
    """Parse + / - / +2 / -1.5 / 0.05 / 3deg → delta rad (multiples of step if ±N)."""
    t = tok.strip().lower()
    if t in ("+", "++", "p", "up"):
        return step_rad
    if t in ("-", "--", "m", "down"):
        return -step_rad
    # +2 / -3  → N * step
    if len(t) >= 2 and t[0] in "+-" and t[1:].replace(".", "", 1).isdigit():
        n = float(t)
        return n * step_rad
    # 3deg / 3d
    if t.endswith("deg") or t.endswith("d"):
        num = t.replace("deg", "").replace("d", "")
        return math.radians(float(num))
    return float(t)


def cmd_tui(args: argparse.Namespace) -> int:
    """Minimal fullscreen TUI: arrows + dual-arm + undo + pose slots + seq play.
    Use --walk to enable walk mode (\\ switches ARM ↔ WALK, Tab = back to ARM)."""
    if not _confirm_move(args):
        return 130
    from arm_ctrl.tui_arrows import run_arrow_tui

    start_index = 3  # L3 elbow
    if getattr(args, "joint", None):
        try:
            mid = resolve_joint(args.joint)
            start_index = ARM_JOINT_IDS.index(mid)
        except (KeyError, ValueError) as e:
            print(f"Bad --joint: {e}", file=sys.stderr)
            return 2

    enable_walk = getattr(args, "walk", False)
    speed = args.max_speed if args.max_speed is not None else DEFAULT_FINE_MAX_SPEED
    print(
        "TUI: ←→ joint  ↑↓ (or w/q) angle  Tab L/R/BOTH  u undo  0 start\n"
        "     s+1-9 save  g+1-9 goto  x+1-9 del  A append  p play  ESC quit"
    )
    if enable_walk:
        # '\' switches modes, not Tab: Tab only gets you back OUT of WALK, and
        # this banner said otherwise while the TUI's own header said '\'.
        print("     ** WALK mode enabled **  \\ to switch ARM <-> WALK (Tab = back to ARM)")
        print("     WALK: WASD move  Q/E rotate  X stop  f FSM step (stops at walk)")
    time.sleep(0.2)
    return run_arrow_tui(
        network=args.network,
        step_rad=float(args.step),
        max_delta=float(args.max_delta),
        max_speed=speed,
        start_index=start_index,
        hz=float(args.hz) if args.hz else 250.0,
        kp=float(args.kp),
        kd=float(args.kd),
        kp_waist=float(args.kp_waist),
        kd_waist=float(args.kd_waist),
        lock_waist=not args.no_waist_lock,
        play_hold_s=float(getattr(args, "play_hold", DEFAULT_PLAY_HOLD_S)),
        play_ramp_s=float(getattr(args, "play_ramp", DEFAULT_PLAY_RAMP_S)),
        enable_walk=enable_walk,
    )


def cmd_pose(args: argparse.Namespace) -> int:
    """CLI: list / save / delete / go poses (full dual-arm)."""
    from arm_ctrl.pose_store import PoseStore, pose_to_rows

    store = PoseStore()
    sub = args.pose_cmd

    if sub == "list":
        print(store.format_summary())
        return 0

    if sub == "show":
        qmap = store.get_pose_qmap(args.name)
        if not qmap:
            print(f"pose {args.name!r} not found", file=sys.stderr)
            return 1
        print(f"pose {args.name}:\n{pose_to_rows(qmap)}")
        return 0

    if sub == "delete":
        ok = store.delete_pose(args.name)
        print("deleted" if ok else "not found")
        return 0 if ok else 1

    if sub == "save":
        # Read-only: subscribe to lowstate, snapshot, done. No jc.start(), so
        # no arm_sdk engage/release cycle and no confirm prompt — saving where
        # the arm already is should not stiffen it for four seconds first.
        # (Same approach as `control.py q`.)
        jc = ArmJointController(network=args.network)
        if not jc.wait_lowstate(3.0):
            print("No rt/lowstate — check network / robot power", file=sys.stderr)
            return 1
        qmap = jc.get_measured_q()
        if not qmap:
            print("lowstate does not cover arm joints 15-28", file=sys.stderr)
            return 1
        store.put_pose(args.name, qmap, note=args.note or "cli")
        print(f"saved pose {args.name!r} → {store.path}")
        print(pose_to_rows(qmap))
        return 0

    if sub == "go":
        qmap = store.get_pose_qmap(args.name)
        if not qmap:
            print(f"pose {args.name!r} not found", file=sys.stderr)
            return 1
        if not _confirm_move(args):
            return 130
        speed = args.max_speed if args.max_speed is not None else DEFAULT_FINE_MAX_SPEED
        jc = ArmJointController(network=args.network, max_joint_speed=speed)
        try:
            jc.start()
            print(f"goto {args.name} ramp={args.ramp}s")
            jc.go_pose(qmap, duration_s=float(args.ramp), warn=True)
            time.sleep(max(0.3, args.hold))
            jc.print_q()
        finally:
            jc.stop(release=not args.keep)
        return 0

    print("unknown pose subcommand", file=sys.stderr)
    return 2


def cmd_seq(args: argparse.Namespace) -> int:
    """CLI: sequence list / set / clear / play."""
    from arm_ctrl.pose_store import PoseStore

    store = PoseStore()
    sub = args.seq_cmd
    name = getattr(args, "name", "main") or "main"

    if sub == "list":
        print(store.format_summary())
        return 0

    if sub == "clear":
        store.clear_sequence(name)
        print(f"cleared sequence {name!r}")
        return 0

    if sub == "set":
        poses = args.poses
        missing = [p for p in poses if store.get_pose(p) is None]
        if missing:
            print(f"missing poses: {missing}", file=sys.stderr)
            return 1
        store.set_sequence(name, poses)
        print(f"sequence {name!r} = {store.get_sequence(name)}")
        return 0

    if sub == "append":
        try:
            store.append_sequence(args.pose, name)
        except KeyError as e:
            print(e, file=sys.stderr)
            return 1
        print(f"sequence {name!r} = {store.get_sequence(name)}")
        return 0

    if sub == "play":
        steps = store.get_sequence(name)
        if not steps:
            steps = [store.slot_name(i) for i in store.slot_filled()]
        if not steps:
            print("sequence empty and no slots filled", file=sys.stderr)
            return 1
        if not _confirm_move(args):
            return 130
        speed = args.max_speed if args.max_speed is not None else DEFAULT_FINE_MAX_SPEED
        jc = ArmJointController(network=args.network, max_joint_speed=speed)
        try:
            jc.start()
            print(f"play {name}: {steps}")
            for i, pn in enumerate(steps):
                qmap = store.get_pose_qmap(pn)
                if not qmap:
                    print(f"  skip missing {pn}")
                    continue
                print(f"  [{i + 1}/{len(steps)}] {pn}")
                jc.go_pose(qmap, duration_s=float(args.ramp), warn=True)
                time.sleep(float(args.hold))
            jc.print_q()
        finally:
            jc.stop(release=not args.keep)
        return 0

    print("unknown seq subcommand", file=sys.stderr)
    return 2


def cmd_nudge(args: argparse.Namespace) -> int:
    """One-shot small angle change: nudge <joint> +| - | <rad> | --deg N."""
    if not _confirm_move(args):
        return 130

    step = float(args.step)
    max_delta = float(args.max_delta)
    if args.deg is not None:
        delta = math.radians(abs(float(args.deg)))
        if args.sign == "-":
            delta = -delta
    else:
        delta = _parse_step_token(args.delta, step)

    speed = args.max_speed if args.max_speed is not None else DEFAULT_FINE_MAX_SPEED
    jc = ArmJointController(
        network=args.network,
        max_joint_speed=speed,
        control_hz=args.hz,
        kp=args.kp,
        kd=args.kd,
        kp_waist=args.kp_waist,
        kd_waist=args.kd_waist,
        lock_waist=not args.no_waist_lock,
    )
    try:
        jc.start()
        mid = resolve_joint(args.joint)
        before = jc.get_target_q()[mid]
        q = jc.nudge(args.joint, delta, max_delta=max_delta)
        print(
            f"  {joint_label(mid)} ({mid}): {before:.4f} → {q:.4f} rad  "
            f"(Δ={q - before:+.4f} rad = {math.degrees(q - before):+.2f}°)"
        )
        time.sleep(max(0.3, args.hold))
        jc.print_q("left" if mid < 22 else "right")
    finally:
        jc.stop(release=not args.keep)
    return 0


def cmd_joints(args: argparse.Namespace) -> int:
    """Interactive realtime joint REPL — default: small step nudge only."""
    if not _confirm_move(args):
        return 130

    step = float(getattr(args, "step", DEFAULT_STEP_RAD))
    max_delta = float(getattr(args, "max_delta", DEFAULT_MAX_DELTA_RAD))
    speed = (
        args.max_speed
        if getattr(args, "max_speed", None) is not None
        else DEFAULT_FINE_MAX_SPEED
    )

    print(
        f"""
=== Arm FINE joint REPL (rt/arm_sdk) — chỉ đổi góc NHỎ ===
  step={step:.4f} rad ({math.degrees(step):.2f}°)   max_delta={max_delta:.4f} rad
  max_speed={speed:.2f} rad/s

  Cách dùng nhanh:
    sel le              chọn khớp (left elbow)
    +                   tăng 1 step
    -                   giảm 1 step
    +2 / -3             ±N steps
    ++ / --             cùng + / -
    nudge le +          nudge khớp khác 1 step
    nudge le 3deg       +3 độ (vẫn cap max_delta)
    step 0.03           đổi cỡ step (rad)
    stepd 1             đổi cỡ step (độ)
    maxd 0.1            max |Δ| mỗi lệnh (rad)

  Khác:
    show / q            in góc
    hold                goal ← measured
    joints              danh sách + limit Unitree
    set <j> <rad>       absolute (vẫn cap max_delta từ goal hiện tại)
    set! <j> <rad>      absolute KHÔNG cap step (vẫn clamp limit hãng)
    home [sec]
    help | quit
"""
    )
    jc = ArmJointController(
        network=args.network,
        max_joint_speed=speed,
        control_hz=args.hz,
        kp=args.kp,
        kd=args.kd,
        kp_waist=args.kp_waist,
        kd_waist=args.kd_waist,
        lock_waist=not args.no_waist_lock,
    )
    selected: str | None = getattr(args, "joint", None) or "le"
    try:
        jc.start()
        print(f"arm_sdk ON — hold pose. Selected joint: {selected}")
        try:
            print(f"  → {joint_label(resolve_joint(selected))}")
        except KeyError:
            selected = "le"
            print(f"  invalid --joint, fallback le")
        jc.print_q()

        def _do_nudge(jname: str, delta: float) -> None:
            mid = resolve_joint(jname)
            before = jc.get_target_q()[mid]
            q = jc.nudge(jname, delta, max_delta=max_delta)
            print(
                f"  {joint_label(mid)}: {before:.4f} → {q:.4f}  "
                f"Δ={q - before:+.4f} rad ({math.degrees(q - before):+.2f}°)"
            )

        while True:
            prompt = f"arm[{selected}|{math.degrees(step):.1f}°]> "
            try:
                line = input(prompt).strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not line:
                continue
            try:
                parts = shlex.split(line)
            except ValueError as e:
                print(f"  parse error: {e}")
                continue
            cmd = parts[0].lower()

            if cmd in ("quit", "exit", "q!"):
                break
            if cmd in ("help", "h", "?"):
                print(
                    "  sel + - ++ -- nudge step stepd maxd show hold joints set set! home quit"
                )
                continue
            if cmd in ("q", "show", "status"):
                jc.print_q()
                continue
            if cmd in ("sel", "select", "j") and len(parts) >= 2:
                try:
                    resolve_joint(parts[1])
                    selected = parts[1]
                    print(f"  selected {joint_label(resolve_joint(selected))} ({selected})")
                except KeyError as e:
                    print(f"  {e}")
                continue
            if cmd == "step" and len(parts) >= 2:
                step = abs(float(parts[1]))
                print(f"  step = {step:.4f} rad ({math.degrees(step):.2f}°)")
                continue
            if cmd in ("stepd", "step_deg") and len(parts) >= 2:
                step = abs(math.radians(float(parts[1])))
                print(f"  step = {step:.4f} rad ({math.degrees(step):.2f}°)")
                continue
            if cmd in ("maxd", "max_delta") and len(parts) >= 2:
                max_delta = abs(float(parts[1]))
                print(f"  max_delta = {max_delta:.4f} rad ({math.degrees(max_delta):.2f}°)")
                continue
            # bare + / - / +2 / -3 / ++ / --
            if cmd in ("+", "++", "-", "--") or (
                len(cmd) >= 2
                and cmd[0] in "+-"
                and cmd[1:].replace(".", "", 1).isdigit()
            ):
                if selected is None:
                    print("  select a joint first: sel le")
                    continue
                try:
                    d = _parse_step_token(cmd, step)
                except ValueError:
                    print(f"  bad step token {cmd!r}")
                    continue
                _do_nudge(selected, d)
                continue
            if cmd == "nudge" and len(parts) >= 3:
                jname = parts[1]
                try:
                    d = _parse_step_token(parts[2], step)
                except ValueError as e:
                    print(f"  {e}")
                    continue
                _do_nudge(jname, d)
                continue
            if cmd == "joints":
                from arm_ctrl.joint_controller import format_limits_table, joint_limit

                for i, (mid, name) in enumerate(
                    zip(LEFT_JOINT_IDS + RIGHT_JOINT_IDS, ARM_JOINT_NAMES)
                ):
                    tag = f"L{i}" if i < 7 else f"R{i - 7}"
                    lo, hi = joint_limit(mid)
                    print(f"  {tag:3}  id={mid:2d}  {name:22}  [{lo:.4f}, {hi:.4f}] rad")
                print()
                print(format_limits_table())
                continue
            if cmd == "hold":
                jc.hold_current()
                print("  goal ← measured")
                jc.print_q()
                continue
            if cmd == "home":
                dur = float(parts[1]) if len(parts) > 1 else 2.0
                print(f"  home over {dur}s ...")
                jc.go_home(duration_s=dur)
                jc.print_q()
                continue
            if cmd == "set" and len(parts) >= 3:
                j, val = parts[1], float(parts[2])
                q = jc.set_joint(j, val, relative=False, max_delta=max_delta)
                print(f"  {joint_label(resolve_joint(j))} goal = {q:.4f} (max_delta cap on)")
                continue
            if cmd == "set!" and len(parts) >= 3:
                j, val = parts[1], float(parts[2])
                q = jc.set_joint(j, val, relative=False, max_delta=None)
                print(f"  {joint_label(resolve_joint(j))} goal = {q:.4f} (absolute, limit only)")
                continue
            if cmd == "inc" and len(parts) >= 3:
                j, val = parts[1], float(parts[2])
                _do_nudge(j, val)
                continue
            if cmd == "go" and len(parts) >= 4:
                print("  go disabled in fine mode — use + / - / nudge (or set! for absolute)")
                continue
            if cmd in ("left", "right"):
                print("  bulk left/right disabled in fine mode — nudge từng khớp")
                continue
            print(f"  unknown: {line!r}  (type help)")
    finally:
        print("Releasing arm_sdk ...")
        jc.stop(release=True)
        print("Done.")
    return 0


def main() -> int:
    common = argparse.ArgumentParser(add_help=False)
    # default=SUPPRESS, not DEFAULT_NETWORK. `common` is attached to both the
    # root parser and every subparser, and a subparser copies its whole
    # namespace over the root's — so a plain default made
    #     control.py -n eth0 tui
    # silently fall back to eth1, connecting to a different interface than the
    # one that was asked for, with no error. With SUPPRESS an unused -n writes
    # nothing, so whichever position the user typed it in survives; the
    # fallback is applied once, after parsing.
    common.add_argument(
        "-n",
        "--network",
        default=argparse.SUPPRESS,
        help=f"DDS interface (default: {DEFAULT_NETWORK}) — accepted before or after the subcommand",
    )

    joint_common = argparse.ArgumentParser(add_help=False)
    joint_common.add_argument("-y", "--yes", action="store_true", help="Skip confirm")
    joint_common.add_argument(
        "--hold", type=float, default=1.0, help="Seconds to hold after move"
    )
    joint_common.add_argument(
        "--ramp", type=float, default=1.5, help="Ramp duration seconds (0=step+speed limit)"
    )
    joint_common.add_argument(
        "--max-speed",
        type=float,
        default=None,
        help=f"Max joint speed rad/s (default fine={DEFAULT_FINE_MAX_SPEED})",
    )
    joint_common.add_argument(
        "--step",
        type=float,
        default=DEFAULT_STEP_RAD,
        help=f"Fine step size rad (default {DEFAULT_STEP_RAD} ≈ {math.degrees(DEFAULT_STEP_RAD):.1f}°)",
    )
    joint_common.add_argument(
        "--max-delta",
        type=float,
        default=DEFAULT_MAX_DELTA_RAD,
        help=f"Max |Δq| per command rad (default {DEFAULT_MAX_DELTA_RAD})",
    )
    joint_common.add_argument(
        "--keep",
        action="store_true",
        help="Do not ramp-release arm_sdk on exit (dangerous)",
    )
    joint_common.add_argument("--kp", type=float, default=80.0, help="Arm PD kp (teleop kp_low=80)")
    joint_common.add_argument("--kd", type=float, default=3.0, help="Arm PD kd (teleop kd_low=3)")
    # Waist gains are NOT --kp/--kd. Those only reach joints 15-28; the waist
    # (12-14) held its own hardcoded 80/3 with no way to change it, which is a
    # problem when the torso feels slack: the waist carries the whole upper body,
    # so a gain that tracks an arm fine can still sag. Raise kp AND kd together —
    # kp alone buys oscillation.
    joint_common.add_argument(
        "--kp-waist", type=float, default=DEFAULT_KP_WAIST,
        help=f"Waist(12-14) hold kp (default {DEFAULT_KP_WAIST:g}; raise if the torso feels slack)",
    )
    joint_common.add_argument(
        "--kd-waist", type=float, default=DEFAULT_KD_WAIST,
        help=f"Waist(12-14) hold kd (default {DEFAULT_KD_WAIST:g}; raise with kp to damp oscillation)",
    )
    joint_common.add_argument(
        "--no-waist-lock", action="store_true",
        help="Do not command waist 12-14 at all (leave it to the robot's own controller)",
    )
    joint_common.add_argument("--hz", type=float, default=250.0, help="Publish Hz (teleop=250)")
    joint_common.add_argument(
        "--play-hold",
        type=float,
        default=DEFAULT_PLAY_HOLD_S,
        help=f"Hold each pose when playing (default {DEFAULT_PLAY_HOLD_S}s)",
    )
    joint_common.add_argument(
        "--play-ramp",
        type=float,
        default=DEFAULT_PLAY_RAMP_S,
        help=f"S-curve ramp between poses (default {DEFAULT_PLAY_RAMP_S}s)",
    )

    parser = argparse.ArgumentParser(
        description="G1 arm: high-level actions + realtime joint CLI",
        parents=[common],
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("check", parents=[common], help="Status + FSM + joint q")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("list", parents=[common], help="List actions + joint names")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("run", parents=[common], help="Run a built-in action (RPC)")
    p.add_argument("action", help="e.g. shake_hand, high_wave, hug, release arm")
    p.add_argument("-y", "--yes", action="store_true", help="Skip confirm prompt")
    p.add_argument(
        "--no-release",
        action="store_true",
        help="Do not auto release after pose actions",
    )
    p.add_argument("--hold", type=float, default=2.0, help="Seconds before auto-release")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("release", parents=[common], help="Release arm action (id 99)")
    p.set_defaults(func=cmd_release)

    p = sub.add_parser("q", parents=[common], help="Print measured arm joint q")
    p.set_defaults(func=cmd_q)

    # Realtime: minimal arrow TUI
    p = sub.add_parser(
        "tui",
        parents=[common, joint_common],
        help="★ TUI: arrows + both arms + undo + save/play poses + walk mode",
    )
    p.add_argument("--joint", default="le", help="Start joint (default le)")
    p.add_argument(
        "--walk", "-w", action="store_true",
        help="Enable walk mode (\\\\ switches ARM <-> WALK, Tab = back to ARM, WASD to move)",
    )
    p.set_defaults(func=cmd_tui)

    # Pose library
    p = sub.add_parser("pose", parents=[common, joint_common], help="Save/list/delete/go dual-arm poses")
    pose_sub = p.add_subparsers(dest="pose_cmd", required=True)
    sp = pose_sub.add_parser("list", parents=[common], help="List poses + sequences")
    sp.set_defaults(func=cmd_pose, pose_cmd="list")
    sp = pose_sub.add_parser("show", parents=[common], help="Show one pose angles")
    sp.add_argument("name")
    sp.set_defaults(func=cmd_pose, pose_cmd="show")
    sp = pose_sub.add_parser("save", parents=[common, joint_common], help="Save current dual-arm pose")
    sp.add_argument("name")
    sp.add_argument("--note", default="")
    sp.set_defaults(func=cmd_pose, pose_cmd="save")
    sp = pose_sub.add_parser("delete", parents=[common], help="Delete a pose")
    sp.add_argument("name")
    sp.set_defaults(func=cmd_pose, pose_cmd="delete")
    sp = pose_sub.add_parser("go", parents=[common, joint_common], help="Go to a saved pose")
    sp.add_argument("name")
    sp.set_defaults(func=cmd_pose, pose_cmd="go")

    # Sequences
    p = sub.add_parser("seq", parents=[common, joint_common], help="Pose sequences play/set")
    seq_sub = p.add_subparsers(dest="seq_cmd", required=True)
    sp = seq_sub.add_parser("list", parents=[common], help="List sequences")
    sp.set_defaults(func=cmd_seq, seq_cmd="list")
    sp = seq_sub.add_parser("set", parents=[common], help="Set sequence to pose names")
    sp.add_argument("poses", nargs="+", help="Pose names in order")
    sp.add_argument("--name", default="main", help="Sequence name (default main)")
    sp.set_defaults(func=cmd_seq, seq_cmd="set")
    sp = seq_sub.add_parser("append", parents=[common], help="Append pose to sequence")
    sp.add_argument("pose")
    sp.add_argument("--name", default="main")
    sp.set_defaults(func=cmd_seq, seq_cmd="append")
    sp = seq_sub.add_parser("clear", parents=[common], help="Clear sequence")
    sp.add_argument("--name", default="main")
    sp.set_defaults(func=cmd_seq, seq_cmd="clear")
    sp = seq_sub.add_parser("play", parents=[common, joint_common], help="Play sequence on robot")
    sp.add_argument("name", nargs="?", default="main")
    sp.set_defaults(func=cmd_seq, seq_cmd="play")

    # Realtime fine text REPL
    p = sub.add_parser(
        "fine",
        parents=[common, joint_common],
        help="Interactive FINE joint control (small steps only)",
    )
    p.add_argument(
        "--joint",
        default="le",
        help="Initially selected joint (default: le)",
    )
    p.set_defaults(func=cmd_joints, fine=True)

    p = sub.add_parser(
        "joints",
        parents=[common, joint_common],
        help="Same as 'fine' — interactive small-step joint control",
    )
    p.add_argument("--joint", default="le", help="Initially selected joint")
    p.set_defaults(func=cmd_joints, fine=True)

    p = sub.add_parser(
        "nudge",
        parents=[common, joint_common],
        help="One small step: nudge <joint> +| - | rad | use --deg",
    )
    p.add_argument("joint", help="le, L3, 18, ...")
    p.add_argument(
        "delta",
        nargs="?",
        default="+",
        help="+ | - | +2 | -1 | 0.05 | 3deg  (default +)",
    )
    p.add_argument(
        "--deg",
        type=float,
        default=None,
        help="Delta in degrees (overrides delta token if set)",
    )
    p.add_argument(
        "--sign",
        choices=["+", "-"],
        default="+",
        help="Sign when using --deg (default +)",
    )
    p.set_defaults(func=cmd_nudge)

    p = sub.add_parser(
        "set",
        parents=[common, joint_common],
        help="Set one joint: set <joint> <rad> (respects --max-delta)",
    )
    p.add_argument("joint", help="L3, le, LeftElbow, 18, ...")
    p.add_argument("q", type=float, help="Target rad")
    p.add_argument(
        "--relative", "-r", action="store_true", help="Add to current goal"
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="Allow large absolute jump (no max_delta; still Unitree limits)",
    )
    p.set_defaults(func=cmd_set)

    p = sub.add_parser(
        "set-side",
        parents=[common, joint_common],
        help="Set 7 joints on one side",
    )
    p.add_argument("side", choices=["left", "right", "l", "r"])
    p.add_argument("--q", required=True, help="7 comma-separated rad values")
    p.set_defaults(func=cmd_set_side)

    p = sub.add_parser(
        "home",
        parents=[common, joint_common],
        help="Ramp all arm joints to 0",
    )
    p.set_defaults(func=cmd_home)

    p = sub.add_parser(
        "hold-pose",
        parents=[common, joint_common],
        help="Enable arm_sdk and hold current pose",
    )
    p.set_defaults(func=cmd_hold)

    # Walk: standalone locomotion REPL
    def cmd_walk(args: argparse.Namespace) -> int:
        """Standalone walk control — no arm stream, pure locomotion."""
        from arm_ctrl.walk_controller import WalkController

        wc = WalkController(network=args.network)
        wc.start_heartbeat()
        print("=== Walk Controller (G1) ===")
        wc.print_status()
        print()
        # One help text, owned by the controller, so the REPL and the TUI
        # cannot describe different keys (the REPL used to claim 'f' cycled
        # the FSM — here it only reports it — and lumped 5 into "1-4").
        wc.print_help()
        print("  q       quit")
        try:
            while True:
                try:
                    line = input("walk> ").strip()
                except (EOFError, KeyboardInterrupt):
                    print()
                    break
                if not line:
                    continue
                cmd = line.lower()
                if cmd in ("q", "quit", "exit"):
                    break
                # bump() = read-modify-write under lock + wake the heartbeat,
                # which sends within ~1ms. No blocking Move() on this thread.
                if cmd == "w":
                    vx, _, _ = wc.bump(dvx=wc.speed_step)
                    print(f"  vx={vx:+.2f}")
                elif cmd == "s":
                    vx, _, _ = wc.bump(dvx=-wc.speed_step)
                    print(f"  vx={vx:+.2f}")
                elif cmd == "a":
                    _, vy, _ = wc.bump(dvy=wc.speed_step)
                    print(f"  vy={vy:+.2f}")
                elif cmd == "d":
                    _, vy, _ = wc.bump(dvy=-wc.speed_step)
                    print(f"  vy={vy:+.2f}")
                elif cmd == "z":
                    _, _, om = wc.bump(domega=wc.speed_step)
                    print(f"  omega={om:+.2f}")
                elif cmd == "e":
                    _, _, om = wc.bump(domega=-wc.speed_step)
                    print(f"  omega={om:+.2f}")
                elif cmd == "x":
                    wc.stop()
                    print("  STOP")
                elif cmd == "f":
                    fsm = wc.fsm_id()  # was 3 separate RPCs for one line
                    print(f"  FSM: {fsm} ({wc.fsm_text(fsm)})")
                elif cmd in ("v", "status"):
                    wc.print_status()
                elif cmd == "+":
                    print(f"  speed_step={wc.adjust_speed_step(+0.01):.2f}")
                elif cmd in ("-", "_"):
                    print(f"  speed_step={wc.adjust_speed_step(-0.01):.2f}")
                elif cmd in FSM_DIRECT_KEYS:
                    # Exact match, not startswith("1"/"3"/"4"): a typo like
                    # "12" or "400" used to be parsed as an FSM id and sent
                    # straight to the robot.
                    target = FSM_DIRECT_KEYS[cmd]
                    code = wc.set_fsm(target)
                    label = FSM_LABELS.get(target, "?")
                    if code is None:
                        print(f"  FSM {target} ({label}) — no reply from robot")
                    else:
                        print(f"  FSM → {target} ({label})")
                elif cmd == "damp":
                    wc.damp()
                    print("  FSM → 1 (damp)")
                elif cmd == "stand":
                    wc.stand()
                    print("  FSM → 4 (stand)")
                elif cmd == "walk":
                    wc.start_walk()
                    print("  FSM → 500 (walk/ready)")
                else:
                    print(f"  unknown: {cmd}")
        finally:
            # Separate blocks: stopping the robot must not be skipped just
            # because the heartbeat thread refused to join cleanly.
            try:
                wc.stop_heartbeat()
            except Exception as e:
                print(f"  WARN heartbeat: {e}")
            try:
                wc.stop()
            except Exception as e:
                print(f"  WARN stop: {e}")
            print("  Stopped.")
        return 0

    p = sub.add_parser(
        "walk",
        parents=[common],
        help="Standalone walk controller (REPL, no arm stream)",
    )
    p.set_defaults(func=cmd_walk)

    args = parser.parse_args()
    # -n is SUPPRESS-defaulted so its position on the command line does not
    # matter (see `common` above); apply the real default here.
    if getattr(args, "network", None) is None:
        args.network = DEFAULT_NETWORK
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
