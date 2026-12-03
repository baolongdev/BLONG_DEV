"""High-level G1 arm action controller + status helpers."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import List, Optional, Tuple

_SDK = Path.home() / "projects" / "unitree_sdk2_python"
if _SDK.is_dir() and str(_SDK) not in sys.path:
    sys.path.insert(0, str(_SDK))

from unitree_sdk2py.core.channel import (  # noqa: E402
    ChannelFactoryInitialize,
    ChannelSubscriber,
)
from unitree_sdk2py.g1.arm.g1_arm_action_client import G1ArmActionClient  # noqa: E402
from unitree_sdk2py.g1.loco.g1_loco_client import LocoClient  # noqa: E402
from unitree_sdk2py.idl.unitree_hg.msg.dds_ import LowState_  # noqa: E402

try:
    from unitree_sdk2py.comm.motion_switcher.motion_switcher_client import (  # noqa: E402
        MotionSwitcherClient,
    )
except ImportError:
    MotionSwitcherClient = None  # type: ignore[assignment,misc]

from .constants import (  # noqa: E402
    ACTION_MAP,
    ACTIONS_NEED_RELEASE,
    ARM_ACTION_ERRORS,
    DEFAULT_NETWORK,
    JOINT_NAMES_LEFT,
    JOINT_NAMES_RIGHT,
    LEFT_JOINT_IDS,
    RIGHT_JOINT_IDS,
    VALID_ARM_ACTION_FSM,
)


def list_interfaces() -> List[str]:
    base = Path("/sys/class/net")
    if not base.is_dir():
        return []
    return sorted(p.name for p in base.iterdir() if p.name != "lo")


def resolve_network(network: Optional[str]) -> Optional[str]:
    if network is None:
        return None
    n = network.strip()
    if n in ("", "auto", "none", "-"):
        return None
    available = list_interfaces()
    # Prefer interfaces that are UP with carrier for clearer errors
    oper = {}
    for name in available:
        p = Path(f"/sys/class/net/{name}/operstate")
        oper[name] = p.read_text().strip() if p.exists() else "?"
    if n not in available and not Path(f"/sys/class/net/{n}").exists():
        hint = ", ".join(f"{i}({oper.get(i, '?')})" for i in available) or "(none)"
        raise RuntimeError(
            f"Interface {n!r} not found. Available: {hint}\n"
            f"  Robot LAN is usually eth1 (192.168.123.x). Try: -n eth1"
        )
    state = oper.get(n, "?")
    if state in ("down", "lowerlayerdown", "notpresent"):
        up = [i for i, s in oper.items() if s == "up"]
        raise RuntimeError(
            f"Interface {n!r} is {state} (no link). "
            f"UP interfaces: {', '.join(up) or '(none)'}\n"
            f"  Try: -n eth1   (robot LAN) or -n auto"
        )
    return n


def fmt_code(code: Optional[int]) -> str:
    if code is None:
        return "FAIL(timeout/None)"
    if code == 0:
        return "OK"
    hint = ARM_ACTION_ERRORS.get(code, "")
    return f"FAIL(code={code})" + (f" — {hint}" if hint else "")


class ArmActionController:
    """G1 high-level arm actions (shake hand, wave, hug, ...).

    Requires robot network + arm-action service. FSM should be 500/501/801.
    """

    def __init__(self, network: str = DEFAULT_NETWORK, init_factory: bool = True):
        if_name = resolve_network(network)
        if init_factory:
            if if_name is None:
                ChannelFactoryInitialize(0)
            else:
                ChannelFactoryInitialize(0, if_name)

        self.arm = G1ArmActionClient()
        self.arm.SetTimeout(10.0)
        self.arm.Init()

        self.loco = LocoClient()
        self.loco.SetTimeout(5.0)
        self.loco.Init()

        self.msc = MotionSwitcherClient() if MotionSwitcherClient is not None else None
        if self.msc is not None:
            self.msc.SetTimeout(2.0)
            self.msc.Init()

        self._low_state: Optional[LowState_] = None
        self._sub = ChannelSubscriber("rt/lowstate", LowState_)
        self._sub.Init(self._on_lowstate, 10)

    def _on_lowstate(self, msg: LowState_) -> None:
        self._low_state = msg

    def motion_mode(self) -> str:
        if self.msc is None:
            return "<MotionSwitcherClient unavailable>"
        code, result = self.msc.CheckMode()
        if code != 0:
            return f"<CheckMode failed code={code}>"
        return (result or {}).get("name") or "(empty)"

    def fsm_id(self) -> Optional[int]:
        code, fsm = self.loco.GetFsmId()
        return fsm if code == 0 else None

    def status(self) -> dict:
        fsm = self.fsm_id()
        return {
            "motion_mode": self.motion_mode(),
            "fsm_id": fsm,
            "fsm_ok_for_arm_action": fsm in VALID_ARM_ACTION_FSM if fsm is not None else False,
            "lowstate": self._low_state is not None,
        }

    def print_status(self) -> None:
        s = self.status()
        print(f"  motion mode: {s['motion_mode']}")
        print(f"  FSM id:      {s['fsm_id']}  (need 500/501/801 for arm actions)")
        print(f"  arm-action OK FSM: {s['fsm_ok_for_arm_action']}")
        print(f"  lowstate:    {'yes' if s['lowstate'] else 'no (wait / wrong iface)'}")

    def print_arm_q(self, timeout: float = 1.0) -> bool:
        deadline = time.time() + timeout
        while self._low_state is None and time.time() < deadline:
            time.sleep(0.05)
        st = self._low_state
        if st is None or not st.motor_state:
            print("  No rt/lowstate — check network / robot on")
            return False
        lq = [round(st.motor_state[i].q, 3) for i in LEFT_JOINT_IDS if i < len(st.motor_state)]
        rq = [round(st.motor_state[i].q, 3) for i in RIGHT_JOINT_IDS if i < len(st.motor_state)]
        print(f"  LEFT  {dict(zip(JOINT_NAMES_LEFT, lq))}")
        print(f"  RIGHT {dict(zip(JOINT_NAMES_RIGHT, rq))}")
        return True

    def list_actions(self) -> List[Tuple[str, int]]:
        return sorted(ACTION_MAP.items(), key=lambda x: x[1])

    def execute(self, name: str, auto_release: bool = True, hold: float = 2.0) -> int:
        key = name.strip().lower().replace("_", " ")
        # allow shake_hand / shake-hand
        key = key.replace("-", " ")
        if key not in ACTION_MAP:
            # try fuzzy: match without spaces
            compact = {k.replace(" ", ""): k for k in ACTION_MAP}
            if key.replace(" ", "") in compact:
                key = compact[key.replace(" ", "")]
            else:
                raise KeyError(
                    f"Unknown action {name!r}. Use: list | {', '.join(ACTION_MAP)}"
                )
        aid = ACTION_MAP[key]
        code = self.arm.ExecuteAction(aid)
        print(f"  [{fmt_code(code)}] ExecuteAction({key!r}, id={aid})")
        if code != 0:
            return code if code is not None else -1
        if auto_release and key in ACTIONS_NEED_RELEASE and key != "release arm":
            time.sleep(hold)
            rcode = self.arm.ExecuteAction(ACTION_MAP["release arm"])
            print(f"  [{fmt_code(rcode)}] release arm")
            return rcode if rcode is not None else 0
        return 0

    def release(self) -> int:
        code = self.arm.ExecuteAction(ACTION_MAP["release arm"])
        print(f"  [{fmt_code(code)}] release arm")
        return code if code is not None else -1
