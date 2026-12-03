"""G1 walk/locomotion controller via LocoClient (rt/api/sport RPC).

Port nội bộ 1:1 từ arm_ctrl/walk_controller.py (xem g1sdk/__init__.py) — toàn
bộ logic/comment giữ nguyên. Khác bản gốc CHỈ ở việc import: không tự chèn
đường dẫn SDK source vào sys.path nữa (caller — drivers/locomotion.py — đã
gọi dds.ensure_sdk_path()/ensure_factory() trước khi import module này, nên
unitree_sdk2py đã được nạp đúng bản site-packages từ trước).

Does NOT conflict with rt/arm_sdk — both can run simultaneously.

Threading contract
------------------
Every LocoClient call is a blocking DDS round-trip to the robot. Two groups:

NON-BLOCKING — safe from a redraw loop, no RPC at all:

    bump() / set_velocity_raw()   mutate velocity under lock, wake heartbeat
    velocity()                    consistent (vx, vy, omega) snapshot
    fsm_cached()                  last FSM id seen by the heartbeat
    adjust_speed_step()           clamp + set the per-press increment
    request_fsm()                 queue an FSM transition for the heartbeat
    fsm_request_result()          outcome of the last request_fsm()

BLOCKING — a real round-trip, bounded by _RPC_TIMEOUT_S:

    stop() / move() / set_fsm() / damp() / stand() / start_walk()
    zero_torque() / fsm_id() / fsm_label() / status()

The blocking group is for the REPL, where blocking the prompt is what the
operator expects anyway. A curses UI must not use it: at _RPC_TIMEOUT_S one
FSM keypress froze the redraw loop for up to a second, and every key struck in
that window queued in the tty and drained afterwards as a burst of robot
commands. request_fsm() exists so the TUI never has to. stop() stays blocking
by design — an emergency stop has to reach the robot now — but it is a single
bounded round-trip and deliberately does not wait on the heartbeat thread.

None of them raise: every call goes through _rpc(), which converts a dead link
into a None return plus an rpc_errors bump the TUI can display.
"""

from __future__ import annotations

import math
import json
import select
import subprocess
import sys
import threading
import time
from typing import Optional, Tuple

from .constants import (
    DEFAULT_NETWORK,
    DEFAULT_WALK_DECAY_GRACE_S,
    DEFAULT_WALK_DECAY_TAU_S,
    DEFAULT_WALK_MAX_ANGULAR_ACCEL,
    DEFAULT_WALK_MAX_ANGULAR_DECEL,
    DEFAULT_WALK_MAX_LINEAR_ACCEL,
    DEFAULT_WALK_MAX_LINEAR_DECEL,
    DEFAULT_WALK_MAX_SPEED,
    DEFAULT_WALK_SPEED_STEP,
    FSM_LABELS,
    FSM_STAND,
    WALK_SPEED_STEP_MAX,
    WALK_SPEED_STEP_MIN,
    WALK_VEL_EPS,
)
from .netutil import resolve_network

# How often to re-send velocity.
#
# UNVERIFIED ASSUMPTION, flagged rather than fixed: this rate was chosen for a
# "robot firmware timeout ~500ms", but every send passes continous_move=True,
# and upstream unitree_sdk2py turns that into duration=864000s — i.e. the robot
# latches the commanded velocity and there is no watchdog to feed. If that is
# right, the re-send is belt-and-braces rather than load-bearing, and the ONE
# thing that actually matters is that the explicit Move(0,0,0) below is
# delivered. Confirm against the SDK on the robot's control PC before relying on
# either reading; the SDK is not installed here so this could not be checked.
# The SDK's continuous SetVelocity duration is 864000s, so the robot already
# latches the command.  Reissuing the same RPC at 20 Hz overloads the sport
# response queue (and causes 3104 RPC timeouts in a busy backend).  Five Hz is
# enough to refresh the command and still gives the deadman/decay loop a short
# reaction time without flooding DDS.
_VEL_HEARTBEAT_HZ = 5  # 5 Hz = every 200ms
# A continuous command is latched by the robot for 10 days. Avoid sending the
# same velocity on every heartbeat: each send is a DDS RPC and repeated calls
# can fill the sport response queue. Refresh occasionally in case transport
# drops the original command.
# ``duration=864000`` is the SDK's continuous command mode. Re-sending an
# unchanged SetVelocity can reset the sport gait phase and produces the exact
# fast-step/slow-step pulse seen on hardware. Keep the constant as an explicit
# disabled refresh: the backend sends again only when the target changes (or
# when decay changes it while stopping).
_VELOCITY_REFRESH_S = math.inf
# How often the heartbeat refreshes the cached FSM id (one extra RPC)
_FSM_REFRESH_S = 1.0
# Below this an axis counts as stopped. Lives in constants.py because it is
# coupled to WALK_SPEED_STEP_MIN and the two must not drift into equality again.
_VEL_EPS = WALK_VEL_EPS
# Cap the decay timestep so one slow RPC can't collapse the command in a single
# tick. With exponential decay this bounds the worst-case shrink factor at
# exp(-0.25/tau) = 0.43 rather than letting a stalled RPC multiply by ~0.
_MAX_DECAY_DT = 0.25
# Never spin: minimum sleep per tick even if the RPCs already overran dt
_MIN_TICK_S = 0.002
# Per-RPC timeout. Every LocoClient call blocks its caller for up to this long.
# On the heartbeat thread that stalls the velocity re-send; on the UI thread it
# freezes the TUI mid-keypress — including the x/stop key, which is the worst
# possible key to make someone wait on. Keep it well under human patience: a
# dropped heartbeat tick is re-sent 50ms later anyway, and a failed FSM key is
# visible on screen and can be pressed again.
_RPC_TIMEOUT_S = 1.0
# How long stop_heartbeat() waits for the thread to leave its last RPC
_JOIN_TIMEOUT_S = 2.0


def _decay_toward_zero(value: float, factor: float) -> float:
    """Shrink toward rest by `factor` (0..1), snapping to 0 below _VEL_EPS.

    Multiplicative, not subtractive. A subtractive step large enough to stop the
    robot promptly was larger than one key press, so it erased any single press
    in one tick — see the DEFAULT_WALK_DECAY_TAU_S comment in constants.py.
    """
    out = value * factor
    return 0.0 if abs(out) < _VEL_EPS else out


def _clamp(value: float, limit: float) -> float:
    return max(-limit, min(limit, float(value)))


def _ramp_toward(current: float, target: float, elapsed: float, accel: float, decel: float) -> float:
    """Nội suy `current` tiến về `target` tối đa `rate*elapsed` mỗi lần gọi —
    làm mượt tốc độ THỰC SỰ gửi ra robot (khác decay-về-0 khi mất lệnh, đây là
    ramp khi CHỦ ĐỘNG đổi vận tốc). Dùng decel (thường nhanh hơn accel — dừng
    gấp an toàn hơn tăng tốc gấp) khi |target| < |current| (đang giảm tốc hoặc
    đổi hướng), ngược lại dùng accel."""
    diff = target - current
    if diff == 0.0:
        return current
    # A direction reversal is also a deceleration phase.  Comparing only
    # magnitudes misclassified +vx -> -vx as acceleration, making W->S (and
    # A->D/Q->E) feel frozen while the old velocity was slowly cancelled.
    reversing = current != 0.0 and target != 0.0 and (current * target) < 0.0
    rate = decel if abs(target) < abs(current) or reversing else accel
    max_step = rate * elapsed
    if abs(diff) <= max_step:
        return target
    return current + math.copysign(max_step, diff)


class _SportRpcProcess:
    """Synchronous adapter to the isolated sport SDK worker."""

    def __init__(self, iface: Optional[str]):
        script = str(__import__("pathlib").Path(__file__).with_name("sport_rpc_worker.py"))
        self._proc = subprocess.Popen(
            [sys.executable, "-u", script, iface or ""],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
        self._io_lock = threading.Lock()

    def _call(self, method: str, *args):
        with self._io_lock:
            if self._proc.poll() is not None or self._proc.stdin is None or self._proc.stdout is None:
                return 3104
            self._proc.stdin.write(json.dumps({"method": method, "args": list(args)}) + "\n")
            self._proc.stdin.flush()
            ready, _, _ = select.select([self._proc.stdout], [], [], 3.5)
            if not ready:
                return 3104
            response = json.loads(self._proc.stdout.readline())
            if not response.get("ok"):
                return 3104
            return response.get("result")

    def SetVelocity(self, vx, vy, omega, duration=1.0):
        return self._call("SetVelocity", vx, vy, omega, duration)

    def GetFsmId(self):
        return self._call("GetFsmId")

    def SetFsmId(self, fsm_id):
        return self._call("SetFsmId", fsm_id)

    def Damp(self):
        return self._call("Damp")

    def Start(self):
        return self._call("Start")

    def ZeroTorque(self):
        return self._call("ZeroTorque")

    def StopMove(self):
        return self._call("StopMove")

    def close(self):
        if self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                self._proc.kill()


class WalkController:
    """G1 locomotion via LocoClient RPC.

    Controls FSM transitions (damp → stand → walk/ready) and
    velocity commands (vx, vy, omega). Safe to use alongside
    ArmJointController — they use different DDS topics.

    Velocity heartbeat runs on a background thread so the TUI
    loop is not blocked by RPC calls.
    """

    def __init__(
        self,
        network: str = DEFAULT_NETWORK,
        init_factory: bool = True,
        decay_tau_s: float = DEFAULT_WALK_DECAY_TAU_S,
        decay_grace_s: float = DEFAULT_WALK_DECAY_GRACE_S,
        max_speed: float = DEFAULT_WALK_MAX_SPEED,
        max_omega: Optional[float] = None,
        max_linear_accel: float = DEFAULT_WALK_MAX_LINEAR_ACCEL,
        max_linear_decel: float = DEFAULT_WALK_MAX_LINEAR_DECEL,
        max_angular_accel: float = DEFAULT_WALK_MAX_ANGULAR_ACCEL,
        max_angular_decel: float = DEFAULT_WALK_MAX_ANGULAR_DECEL,
    ):
        if_name = resolve_network(network)
        if init_factory:
            if if_name is None:
                from unitree_sdk2py.core.channel import ChannelFactoryInitialize
                ChannelFactoryInitialize(0)
            else:
                from unitree_sdk2py.core.channel import ChannelFactoryInitialize
                ChannelFactoryInitialize(0, if_name)

        # Sport RPC is isolated from the FastAPI process.  The dashboard has
        # many DDS readers/RPC clients; sharing their participant intermittently
        # loses sport responses (SDK code 3104) and makes WASD stutter.
        self.loco = _SportRpcProcess(if_name)
        # ClientStub response handling is not safe to use concurrently from
        # the heartbeat, HTTP handlers and emergency-stop path.  In
        # particular, an RPC from stop()/FSM can otherwise race SetVelocity,
        # consume the wrong response and make the next movement command return
        # 3104 even though the robot/network are healthy.
        self._rpc_lock = threading.Lock()

        # Current velocity state — only touch under _vel_lock (decay thread
        # writes these concurrently). Use bump()/velocity(), not direct access.
        self.vx: float = 0.0
        self.vy: float = 0.0
        self.omega: float = 0.0
        self.speed_step: float = DEFAULT_WALK_SPEED_STEP
        self.max_speed: float = float(max_speed)
        # Giới hạn omega riêng — mặc định bằng max_speed (hành vi cũ) khi
        # caller không truyền, vì omega vốn dùng chung ngưỡng với vx/vy trước
        # đây. Truyền riêng để turn rate không bị trần bởi tốc độ đi thẳng.
        self.max_omega: float = float(max_omega) if max_omega is not None else float(max_speed)
        self.decay_tau_s: float = max(1e-3, float(decay_tau_s))
        self.decay_grace_s: float = decay_grace_s
        self._continuous: bool = True

        # Gia tốc/giảm tốc khi ramp vận tốc THỰC SỰ gửi ra robot (khác
        # self.vx/vy/omega ở trên — đó là ĐÍCH, xem _sent_vx/vy/omega +
        # _ramp_toward() và _vel_heartbeat_loop()).
        self.max_linear_accel: float = float(max_linear_accel)
        self.max_linear_decel: float = float(max_linear_decel)
        self.max_angular_accel: float = float(max_angular_accel)
        self.max_angular_decel: float = float(max_angular_decel)
        self._sent_vx: float = 0.0
        self._sent_vy: float = 0.0
        self._sent_omega: float = 0.0
        self._last_rpc_velocity: Optional[Tuple[float, float, float]] = None
        self._last_rpc_velocity_ts: float = 0.0

        # Background velocity heartbeat thread
        self._vel_lock = threading.Lock()
        self._running = False
        self._vel_thread: Optional[threading.Thread] = None
        self._last_input_ts: float = time.monotonic()
        # Set by bump()/set_velocity_raw() so a keypress is sent within ~1ms
        # instead of waiting out the heartbeat period.
        self._wake = threading.Event()

        # FSM cache — refreshed on the heartbeat thread, read by the TUI
        self._fsm_lock = threading.Lock()
        self._fsm_cached: Optional[int] = None
        self._fsm_ts: float = 0.0

        # Single-slot FSM request, drained by the heartbeat thread. A curses UI
        # cannot afford set_fsm()'s round-trip inline: at _RPC_TIMEOUT_S one 'f'
        # or '5' press froze the redraw loop for up to a second while the tty
        # queued the operator's next keys into a burst. One slot, not a queue —
        # if two presses land before the heartbeat drains it, the operator's
        # latest intent is the one that should reach the robot.
        self._fsm_req_lock = threading.Lock()
        self._fsm_req: Optional[int] = None
        self._fsm_req_msg: Optional[str] = None

        # Consecutive RPC failures; surfaced by the TUI so a dead link is
        # visible instead of looking like a laggy UI. Only ever touched by
        # _rpc(), i.e. only when a round-trip was actually attempted — an idle
        # robot sends nothing, and "nothing" must not read as "link healthy".
        self.rpc_errors: int = 0
        # SDK Move() drops the SetVelocity return code. Keep the real firmware
        # result so a command that was transported successfully but rejected
        # by the robot is not reported as a healthy movement stream.
        self.last_move_code: Optional[int] = None
        self.last_move_ts: float = 0.0
        self.move_rejects: int = 0

    def _send_velocity(self, vx: float, vy: float, omega: float):
        """Send one velocity command and preserve the SDK result.

        The installed unitree_sdk2py ``LocoClient.Move`` calls SetVelocity but
        does not return its status code. Calling SetVelocity here keeps the
        same continuous duration while exposing the firmware acknowledgement.
        """
        duration = 864000.0 if self._continuous else 1.0
        code = self._rpc(self.loco.SetVelocity, vx, vy, omega, duration)
        self.last_move_ts = time.monotonic()
        self.last_move_code = int(code) if isinstance(code, int) else None
        if self.last_move_code not in (None, 0):
            self.move_rejects += 1
            print(
                f"[loco] SetVelocity rejected code={self.last_move_code} "
                f"target=({vx:.3f},{vy:.3f},{omega:.3f})"
            )
        return code

    def _rpc(self, fn, *args, **kwargs):
        """Run one blocking LocoClient call. Never raises into the caller.

        Returns whatever the SDK returned, or None if the call blew up. The
        LocoClient timeout (_RPC_TIMEOUT_S) bounds how long this can hold up
        its caller, so it is safe — if not free — to call from the UI thread.
        """
        with self._rpc_lock:
            try:
                out = fn(*args, **kwargs)
            except Exception:
                self.rpc_errors += 1
                return None
        self.rpc_errors = 0
        return out

    def start_heartbeat(self) -> None:
        """Start background thread that re-sends velocity at 20 Hz."""
        if self._running:
            return
        self._running = True
        self._wake.clear()
        self._vel_thread = threading.Thread(
            target=self._vel_heartbeat_loop, name="walk_vel_hb", daemon=True
        )
        self._vel_thread.start()

    def stop_heartbeat(self) -> bool:
        """Stop the velocity heartbeat thread. Returns True if it really exited.

        A False return means the thread is still inside a blocking RPC and may
        yet send one more Move() — so the handle is deliberately NOT cleared,
        and stop() re-sends StopMove after waiting it out. Dropping the handle
        here (the old behaviour) let that late Move land *after* StopMove and
        the robot kept walking away from an operator who had already quit.
        """
        self._running = False
        self._wake.set()  # break out of the wait immediately
        t = self._vel_thread
        if t is None:
            return True
        t.join(timeout=_JOIN_TIMEOUT_S)
        if t.is_alive():
            return False
        self._vel_thread = None
        return True

    def _vel_heartbeat_loop(self) -> None:
        """Background thread: decay velocity toward 0, re-send, refresh FSM."""
        dt = 1.0 / _VEL_HEARTBEAT_HZ
        t_prev = time.monotonic()
        t_fsm = 0.0
        was_moving = False

        while self._running:
            t_start = time.monotonic()
            # Real elapsed, not nominal dt: the RPCs below make the actual
            # period longer than dt, so decaying over a nominal dt would drift
            # slower than the documented time constant.
            elapsed = min(t_start - t_prev, _MAX_DECAY_DT)
            t_prev = t_start

            # Drain a pending FSM request before the velocity send: a stand or
            # damp request is the operator asking the robot to change what it is
            # doing, and must not wait behind a Move() round-trip.
            with self._fsm_req_lock:
                req = self._fsm_req
                self._fsm_req = None
            if req is not None:
                code = self._rpc(self.loco.SetFsmId, req)
                label = FSM_LABELS.get(req, "?")
                if code is None:
                    note = f"FSM {req} ({label}) — NO REPLY"
                elif code != 0:
                    note = f"FSM {req} ({label}) — rejected (code={code})"
                else:
                    note = f"FSM → {req} ({label})"
                with self._fsm_req_lock:
                    self._fsm_req_msg = note
                # Re-read the FSM on this tick so the display catches up with
                # the transition instead of showing the old id for up to a
                # second — which is exactly how long an operator stares at
                # "stand" wondering why WASD does nothing.
                t_fsm = 0.0

            with self._vel_lock:
                if t_start - self._last_input_ts >= self.decay_grace_s:
                    factor = math.exp(-elapsed / self.decay_tau_s)
                    self.vx = _decay_toward_zero(self.vx, factor)
                    self.vy = _decay_toward_zero(self.vy, factor)
                    self.omega = _decay_toward_zero(self.omega, factor)
                vx, vy, omega = self.vx, self.vy, self.omega

            # Ramp vận tốc THỰC GỬI (_sent_*) tiến về đích (vx/vy/omega, đã
            # decay-về-0 nếu mất lệnh ở trên) — trước đây gửi thẳng vx/vy/omega,
            # đổi tốc độ tức thời không giới hạn gia tốc nào. self._vel_lock
            # không cần giữ ở đây: _sent_* chỉ heartbeat thread này đụng vào.
            self._sent_vx = _ramp_toward(
                self._sent_vx, vx, elapsed, self.max_linear_accel, self.max_linear_decel
            )
            self._sent_vy = _ramp_toward(
                self._sent_vy, vy, elapsed, self.max_linear_accel, self.max_linear_decel
            )
            self._sent_omega = _ramp_toward(
                self._sent_omega, omega, elapsed, self.max_angular_accel, self.max_angular_decel
            )
            vx, vy, omega = self._sent_vx, self._sent_vy, self._sent_omega

            moving = abs(vx) > _VEL_EPS or abs(vy) > _VEL_EPS or abs(omega) > _VEL_EPS
            command = (vx, vy, omega)
            changed = (
                self._last_rpc_velocity is None
                or any(abs(a - b) > _VEL_EPS for a, b in zip(command, self._last_rpc_velocity))
            )
            refresh_due = (
                self._last_rpc_velocity_ts <= 0.0
                or t_start - self._last_rpc_velocity_ts >= _VELOCITY_REFRESH_S
            )
            if moving and (changed or refresh_due):
                self._send_velocity(vx, vy, omega)
                self._last_rpc_velocity = command
                self._last_rpc_velocity_ts = time.monotonic()
                # Set even if the send failed: we still owe the robot an
                # explicit zero once the decay lands.
                was_moving = True
            elif was_moving:
                # Just decayed to rest. Say so explicitly — going silent
                # would leave the robot coasting on the last non-zero
                # command until the firmware watchdog fires.
                self._send_velocity(0.0, 0.0, 0.0)
                self._last_rpc_velocity = (0.0, 0.0, 0.0)
                self._last_rpc_velocity_ts = time.monotonic()
                was_moving = False
            # else: idle and already stopped — no RPC, so rpc_errors is left
            # alone. It used to be zeroed here every tick, which wiped the
            # error count of a dead link before the TUI could ever show it.

            # GetFsmId is another blocking sport RPC sharing the same isolated
            # client as SetVelocity. Never put it in the active motion path:
            # a delayed reply can otherwise pause the velocity loop and show
            # up on hardware as a brief foot stop. Refresh the cache while
            # stationary (and immediately after a move ends) instead.
            if t_start - t_fsm >= _FSM_REFRESH_S and not moving:
                t_fsm = t_start
                res = self._rpc(self.loco.GetFsmId)
                if res is not None:
                    code, fsm = res
                    with self._fsm_lock:
                        self._fsm_cached = fsm if code == 0 else None
                        self._fsm_ts = time.monotonic()

            # Hold a true dt period, but wake early when a key arrives.
            # Floor it: every Move()/GetFsmId() above is a blocking round-trip,
            # so if the link ever gets slower than dt this would otherwise stop
            # sleeping entirely and send as fast as the robot can answer.
            remaining = dt - (time.monotonic() - t_start)
            self._wake.wait(max(remaining, _MIN_TICK_S))
            self._wake.clear()

    # ----- FSM -----

    def fsm_id(self) -> Optional[int]:
        """Blocking RPC. Do NOT call from a redraw loop — use fsm_cached()."""
        res = self._rpc(self.loco.GetFsmId)
        if res is None:
            return None
        code, fsm = res
        fsm = fsm if code == 0 else None
        with self._fsm_lock:
            self._fsm_cached = fsm
            self._fsm_ts = time.monotonic()
        return fsm

    def fsm_cached(self) -> Tuple[Optional[int], float]:
        """(fsm_id, age_seconds) from the heartbeat's refresh. No RPC."""
        with self._fsm_lock:
            fsm, ts = self._fsm_cached, self._fsm_ts
        age = (time.monotonic() - ts) if ts else float("inf")
        return fsm, age

    def request_fsm(self, fsm_id: int) -> None:
        """Queue an FSM transition for the heartbeat thread. Never blocks.

        For UI threads. The transition is issued on the next heartbeat tick
        (≤50ms away, and the wake makes it ~immediate), and the outcome shows up
        in fsm_request_result(). Requires the heartbeat to be running — nothing
        else drains the slot — so a caller that has not called start_heartbeat()
        must use the blocking set_fsm() instead.
        """
        with self._fsm_req_lock:
            self._fsm_req = int(fsm_id)
            self._fsm_req_msg = (
                f"FSM {int(fsm_id)} ({FSM_LABELS.get(int(fsm_id), '?')}) — sending…"
            )
        self._wake.set()

    def fsm_request_result(self) -> Optional[str]:
        """Status of the most recent request_fsm(), or None if never used."""
        with self._fsm_req_lock:
            return self._fsm_req_msg

    @staticmethod
    def fsm_text(fsm: Optional[int]) -> str:
        if fsm is None:
            return "?"
        return FSM_LABELS.get(fsm, f"unknown({fsm})")

    def fsm_label(self) -> str:
        """Blocking — REPL only."""
        return self.fsm_text(self.fsm_id())

    # ----- FSM transitions -----
    # All blocking, all bounded by _RPC_TIMEOUT_S, none of them raise:
    # a dead link must not take the TUI down with it mid-keypress.

    def damp(self) -> Optional[int]:
        return self._rpc(self.loco.Damp)

    def stand(self) -> Optional[int]:
        return self._rpc(self.loco.SetFsmId, FSM_STAND)

    def start_walk(self) -> Optional[int]:
        """Enter FSM 500 (walk/ready)."""
        return self._rpc(self.loco.Start)

    def set_fsm(self, fsm_id: int) -> Optional[int]:
        return self._rpc(self.loco.SetFsmId, int(fsm_id))

    def zero_torque(self) -> Optional[int]:
        return self._rpc(self.loco.ZeroTorque)

    # ----- Velocity -----

    def velocity(self) -> Tuple[float, float, float]:
        """Consistent snapshot. Never read .vx/.vy/.omega directly."""
        with self._vel_lock:
            return (self.vx, self.vy, self.omega)

    def bump(
        self,
        dvx: float = 0.0,
        dvy: float = 0.0,
        domega: float = 0.0,
    ) -> Tuple[float, float, float]:
        """Add to velocity under lock; return the new (vx, vy, omega).

        Read-modify-write must happen inside the lock — the decay thread is
        writing the same fields, so `wc.vx = wc.vx + step` from outside loses
        increments at random. Callers should display the RETURNED values;
        re-reading .vx afterwards can already show a decayed number.
        """
        lim = self.max_speed
        with self._vel_lock:
            self.vx = _clamp(self.vx + dvx, lim)
            self.vy = _clamp(self.vy + dvy, lim)
            self.omega = _clamp(self.omega + domega, self.max_omega)
            self._last_input_ts = time.monotonic()
            out = (self.vx, self.vy, self.omega)
        self._wake.set()
        return out

    def set_velocity_raw(
        self,
        vx: float,
        vy: float,
        omega: float,
    ) -> Tuple[float, float, float]:
        """Set absolute velocity without a blocking send (heartbeat sends it)."""
        lim = self.max_speed
        with self._vel_lock:
            self.vx = _clamp(vx, lim)
            self.vy = _clamp(vy, lim)
            self.omega = _clamp(omega, self.max_omega)
            self._last_input_ts = time.monotonic()
            out = (self.vx, self.vy, self.omega)
        self._wake.set()
        return out

    def adjust_speed_step(self, delta: float) -> float:
        """Change the per-press increment, clamped. Returns the new value.

        Here rather than in each UI so the TUI and the walk REPL cannot drift
        apart on the bounds (they previously hardcoded 0.01/0.2 separately,
        next to an unused DEFAULT_WALK_MIN_SPEED that said 0.05).
        """
        self.speed_step = max(
            WALK_SPEED_STEP_MIN,
            min(WALK_SPEED_STEP_MAX, self.speed_step + float(delta)),
        )
        return self.speed_step

    def move(self, vx: float, vy: float, omega: float) -> Optional[int]:
        """Set velocity and send it immediately (blocking RPC)."""
        vx, vy, omega = self.set_velocity_raw(vx, vy, omega)
        return self._send_velocity(vx, vy, omega)

    def move_status(self) -> dict:
        """Return firmware acknowledgement diagnostics without an RPC."""
        return {
            "last_move_code": self.last_move_code,
            "last_move_age_s": (
                round(max(0.0, time.monotonic() - self.last_move_ts), 3)
                if self.last_move_ts
                else None
            ),
            "move_rejects": self.move_rejects,
            "continuous_duration_s": 864000.0 if self._continuous else 1.0,
        }

    def stop(self) -> Optional[int]:
        """Zero the velocity and tell the robot to stop. Never raises.

        On the QUIT path (stop_heartbeat() already ran, so _running is False)
        this waits the heartbeat thread out and re-sends StopMove: that thread
        can be parked inside a Move() whose round-trip finishes *after* this
        StopMove, which would leave the robot walking away from an operator who
        has already quit. One extra RPC closes that window.

        While the heartbeat is still RUNNING — the TUI 'x' key — it does not
        wait, and must not. _running is True so the thread is never going to
        exit, meaning join() burned its full 1.5s timeout on every single press:
        the emergency-stop key froze the UI for 1.5-3.5s while the tty queued
        the operator's next keystrokes into a burst. That is the worst possible
        key to make someone wait on, and the wait bought nothing — a live
        heartbeat re-sends the velocity we just zeroed within one tick, so at
        most one stale Move lands and is overridden ~50ms later.
        """
        with self._vel_lock:
            self.vx = 0.0
            self.vy = 0.0
            self.omega = 0.0
            self._last_input_ts = time.monotonic()
        self._wake.set()
        code = self._rpc(self.loco.StopMove)

        if not self._running:
            t = self._vel_thread
            if t is not None and t.is_alive():
                t.join(timeout=_RPC_TIMEOUT_S + 0.5)
                if not t.is_alive():
                    self._vel_thread = None
                code = self._rpc(self.loco.StopMove)
        return code

    def close(self) -> None:
        """Stop the isolated sport worker after the robot has been stopped."""
        close = getattr(self.loco, "close", None)
        if close:
            close()

    # ----- Status -----

    def status(self) -> dict:
        """Blocking (one FSM RPC) — REPL only."""
        fsm = self.fsm_id()
        vx, vy, omega = self.velocity()
        return {
            "fsm_id": fsm,
            "fsm_label": self.fsm_text(fsm),
            "vx": vx,
            "vy": vy,
            "omega": omega,
        }

    def print_status(self) -> None:
        s = self.status()
        print(f"  FSM:  {s['fsm_id']} ({s['fsm_label']})")
        print(f"  vel:  vx={s['vx']:+.2f}  vy={s['vy']:+.2f}  ω={s['omega']:+.2f} rad/s")

    def print_help(self) -> None:
        print(
            "Walk commands:\n"
            "  w/s     forward/back  (vx)\n"
            "  a/d     strafe left/right  (vy)\n"
            # NOTE: the REPL keeps z/e for rotate and 'q' for quit, while the
            # TUI uses q/e for rotate and ESC for quit. They cannot match: this
            # is a line-based prompt, ESC is not a submittable line, so 'q' has
            # to stay quit here and rotate-left cannot also be 'q'.
            "  z/e     rotate left/right  (omega)   [TUI uses q/e]\n"
            "  x       emergency stop\n"
            "  f       show current FSM id\n"
            "  1/3/4/5 FSM: 1=damp 3=sit 4=stand 5=walk(500)\n"
            f"  +/-     speed step ±0.01 "
            f"({WALK_SPEED_STEP_MIN:.2f}–{WALK_SPEED_STEP_MAX:.2f})\n"
            "  v       show status"
        )
