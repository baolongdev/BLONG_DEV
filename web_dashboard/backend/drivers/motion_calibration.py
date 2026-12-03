"""Open-loop velocity calibration for mechanical/SDK asymmetry.

Values are deliberately explicit and environment-configurable.  A positive
and negative gain is supported because a robot can respond differently when
walking left versus right.  Bias is applied only to a non-zero command, so it
cannot make an idle robot move.
"""

from __future__ import annotations

import os


def _number(name: str, default: float) -> float:
    try:
        value = float(os.environ.get(name, default))
        return value if value == value and abs(value) != float("inf") else default
    except (TypeError, ValueError):
        return default


_EPS = 1e-6

CONFIG = {
    "vx": {
        "gain_pos": _number("WALK_VX_GAIN_POS", 1.0),
        "gain_neg": _number("WALK_VX_GAIN_NEG", 1.0),
        "bias": _number("WALK_VX_BIAS", 0.0),
    },
    "vy": {
        # On this G1 installation the SDK's lateral sign is opposite to the
        # physical left/right direction observed from odometry and the UI.
        # Keep it configurable, but use the measured hardware correction by
        # default for manual teleoperation.
        "gain_pos": _number("WALK_VY_GAIN_POS", -1.0),
        "gain_neg": _number("WALK_VY_GAIN_NEG", -1.0),
        "bias": _number("WALK_VY_BIAS", 0.0),
    },
    "omega": {
        "gain_pos": _number("WALK_OMEGA_GAIN_POS", 1.0),
        "gain_neg": _number("WALK_OMEGA_GAIN_NEG", 1.0),
        "bias": _number("WALK_OMEGA_BIAS", 0.0),
    },
}


def _apply(value: float, axis: dict) -> float:
    value = float(value)
    if abs(value) <= _EPS:
        return 0.0
    gain = axis["gain_pos"] if value > 0 else axis["gain_neg"]
    return value * gain + (axis["bias"] if value > 0 else -axis["bias"])


def apply(vx: float, vy: float, omega: float) -> tuple[float, float, float]:
    return (
        _apply(vx, CONFIG["vx"]),
        _apply(vy, CONFIG["vy"]),
        _apply(omega, CONFIG["omega"]),
    )


def snapshot() -> dict:
    return {axis: dict(values) for axis, values in CONFIG.items()}
