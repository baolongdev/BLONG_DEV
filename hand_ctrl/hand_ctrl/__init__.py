"""Inspire RH56DFQ hand control for Unitree G1 EDU."""

from .constants import (
    FINGER_NAMES,
    HAND_FINGER_IDS,
    LEFT_HAND_IDS,
    RIGHT_HAND_IDS,
    ALL_HAND_IDS,
    HAND_NAMES,
)

__all__ = [
    "InspireHandController",
    "FINGER_NAMES",
    "HAND_FINGER_IDS",
    "LEFT_HAND_IDS",
    "RIGHT_HAND_IDS",
    "ALL_HAND_IDS",
    "HAND_NAMES",
]


def __getattr__(name: str):
    if name == "InspireHandController":
        from .controller import InspireHandController as _C

        return _C
    raise AttributeError(f"module {__name__!r} has no attribute {name}")
