"""G1 arm: high-level actions (RPC) + realtime joints (rt/arm_sdk) + walk (LocoClient)."""

import arm_ctrl.dds_fix  # noqa: F401  — fix CycloneDDS aarch64 segfault + iceoryx assertion

from .constants import (
    ACTION_MAP,
    ARM_JOINT_IDS,
    ARM_JOINT_NAMES,
    DEFAULT_NETWORK,
    JOINT_NAMES_LEFT,
    JOINT_NAMES_RIGHT,
)

__all__ = [
    "ArmActionController",
    "ArmJointController",
    "WalkController",
    "ACTION_MAP",
    "ARM_JOINT_IDS",
    "ARM_JOINT_NAMES",
    "DEFAULT_NETWORK",
    "JOINT_NAMES_LEFT",
    "JOINT_NAMES_RIGHT",
]


def __getattr__(name: str):
    if name == "ArmActionController":
        from .controller import ArmActionController as _C

        return _C
    if name == "ArmJointController":
        from .joint_controller import ArmJointController as _J

        return _J
    if name == "WalkController":
        from .walk_controller import WalkController as _W

        return _W
    raise AttributeError(f"module {__name__!r} has no attribute {name}")
