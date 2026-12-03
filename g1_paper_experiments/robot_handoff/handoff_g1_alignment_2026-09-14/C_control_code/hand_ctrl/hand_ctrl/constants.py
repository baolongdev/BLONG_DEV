"""Inspire RH56DFQ hand constants — motor IDs, finger names, position limits.

Hardware: Inspire RH56DFQ 5-Finger Dexterous Hand (x2, left + right)
Protocol: DDS via DFX_inspire_service (rt/inspire/cmd, rt/inspire/state)
Message:  unitree_go::msg::dds_::MotorCmds_ (12 motors total)

Motor layout per hand (from inspire_g1.cpp / hand_example.cpp):
  ID 0-5  Right hand: pinky, ring, middle, index, thumb_bend, thumb_rotate
  ID 6-11 Left hand:  pinky, ring, middle, index, thumb_bend, thumb_rotate

Position range: [0.0, 1.0]
  0.0 = fully open
  1.0 = fully closed (fist)
"""

from typing import Dict, List, Tuple

# ---------------------------------------------------------------------------
# DDS topics (DFX_inspire_service)
# ---------------------------------------------------------------------------
TOPIC_HAND_CMD = "rt/inspire/cmd"
TOPIC_HAND_STATE = "rt/inspire/state"

# ---------------------------------------------------------------------------
# Motor count
# ---------------------------------------------------------------------------
NUM_MOTORS_PER_HAND = 6
NUM_MOTORS_TOTAL = 12  # 6 right + 6 left

# ---------------------------------------------------------------------------
# Finger names (same order for both hands)
# ---------------------------------------------------------------------------
FINGER_NAMES = ["pinky", "ring", "middle", "index", "thumb_bend", "thumb_rotate"]

# ---------------------------------------------------------------------------
# Motor IDs — right hand 0-5, left hand 6-11
# ---------------------------------------------------------------------------
RIGHT_HAND_IDS: List[int] = list(range(0, 6))   # 0..5
LEFT_HAND_IDS: List[int] = list(range(6, 12))    # 6..11
ALL_HAND_IDS: List[int] = RIGHT_HAND_IDS + LEFT_HAND_IDS

# Per-finger motor ID lookup: {name: [right_id, left_id]}
HAND_FINGER_IDS: Dict[str, Tuple[int, int]] = {
    name: (right_id, left_id)
    for name, right_id, left_id in zip(FINGER_NAMES, RIGHT_HAND_IDS, LEFT_HAND_IDS)
}

# Short aliases for CLI
FINGER_ALIASES: Dict[str, str] = {
    "pk": "pinky",
    "rn": "ring",
    "md": "middle",
    "ix": "index",
    "tb": "thumb_bend",
    "tr": "thumb_rotate",
    "th": "thumb_bend",     # shorthand
    "tu": "thumb_rotate",   # shorthand
}

# Full label per motor ID (for display)
HAND_NAMES: List[str] = (
    [f"R_{fn}" for fn in FINGER_NAMES]
    + [f"L_{fn}" for fn in FINGER_NAMES]
)

# Lookup: motor_id -> display name
ID_TO_NAME: Dict[int, str] = {mid: name for mid, name in zip(ALL_HAND_IDS, HAND_NAMES)}

# ---------------------------------------------------------------------------
# Position limits — Inspire RH56DFQ
# 0.0 = open, 1.0 = closed (mechanical stops)
# ---------------------------------------------------------------------------
POS_MIN = 0.0
POS_MAX = 1.0

# Per-finger soft limits (tighter than hardware for safety)
# thumb_rotate has wider mechanical range on some units
FINGER_LIMITS: Dict[str, Tuple[float, float]] = {
    "pinky": (0.0, 1.0),
    "ring": (0.0, 1.0),
    "middle": (0.0, 1.0),
    "index": (0.0, 1.0),
    "thumb_bend": (0.0, 1.0),
    "thumb_rotate": (0.0, 1.0),
}

# ---------------------------------------------------------------------------
# Preset hand poses (position values per finger)
# All values are [pinky, ring, middle, index, thumb_bend, thumb_rotate]
# ---------------------------------------------------------------------------
POSE_OPEN: List[float] = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
POSE_CLOSE: List[float] = [1.0, 1.0, 1.0, 1.0, 1.0, 1.0]
POSE_HALF: List[float] = [0.5, 0.5, 0.5, 0.5, 0.5, 0.5]

# Common gesture presets (both hands)
POSE_PRESETS: Dict[str, List[float]] = {
    "open": POSE_OPEN,
    "close": POSE_CLOSE,
    "half": POSE_HALF,
    # Pinch: tips together (index + thumb close, others open)
    "pinch": [0.0, 0.0, 0.0, 0.8, 0.8, 0.0],
    # Point: index extended, others closed
    "point": [1.0, 1.0, 1.0, 0.0, 0.5, 0.0],
    # Peace: index + middle extended
    "peace": [1.0, 1.0, 0.0, 0.0, 0.5, 0.0],
    # Rock: index + pinky extended
    "rock": [0.0, 1.0, 1.0, 0.0, 0.5, 0.0],
    # Grip: all fingers slightly closed (power grasp start)
    "grip": [0.6, 0.6, 0.6, 0.6, 0.7, 0.3],
    # Thumbs up: only thumb extended
    "thumbsup": [1.0, 1.0, 1.0, 1.0, 0.0, 0.5],
}

# ---------------------------------------------------------------------------
# Control defaults
# ---------------------------------------------------------------------------
DEFAULT_CONTROL_HZ = 50.0   # Inspire hand update rate (lower than arm 250Hz)
DEFAULT_NETWORK = "eth0"
DEFAULT_RAMP_S = 0.5         # ramp duration for smooth open/close
DEFAULT_HOLD_S = 0.5         # hold after preset gesture


def resolve_finger(name: str) -> str:
    """Map short alias / raw name to canonical finger name."""
    raw = name.strip().lower()
    n = raw.replace("-", "").replace("_", "").replace(" ", "")
    # exact canonical name (with underscores)
    if raw in FINGER_NAMES:
        return raw
    # aliases (compact keys)
    if n in FINGER_ALIASES:
        return FINGER_ALIASES[n]
    # compact match against canonical names (thumbbend → thumb_bend)
    compact_map = {fn.replace("_", "").replace("-", ""): fn for fn in FINGER_NAMES}
    if n in compact_map:
        return compact_map[n]
    raise KeyError(
        f"Unknown finger {name!r}. Use: {', '.join(FINGER_NAMES)} "
        f"or aliases: {', '.join(FINGER_ALIASES.keys())}"
    )


def finger_index(name: str) -> int:
    """Canonical finger name → index 0..5 within one hand."""
    return FINGER_NAMES.index(resolve_finger(name))


def motor_id(side: str, finger: str) -> int:
    """side='left'|'right' + finger name → motor ID 0..11."""
    fi = finger_index(finger)
    side_l = side.strip().lower()
    if side_l in ("r", "right"):
        return RIGHT_HAND_IDS[fi]
    if side_l in ("l", "left"):
        return LEFT_HAND_IDS[fi]
    raise ValueError(f"side must be 'left' or 'right', got {side!r}")
