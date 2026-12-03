"""Single-tab ownership for robot control endpoints.

Tokens identify browser tabs rather than users and are not authentication.
Idle ownership expires so a closed or disconnected tab cannot block control.
"""

import threading
import time
from typing import Optional

IDLE_TIMEOUT_S = 30.0

_lock = threading.Lock()
_owner_token: Optional[str] = None
_owner_last_seen: float = 0.0


def _expired_locked() -> bool:
    """Gọi trong khi đã giữ _lock."""
    return _owner_token is not None and (time.monotonic() - _owner_last_seen) > IDLE_TIMEOUT_S


def try_acquire(token: Optional[str]) -> dict:
    """Acquire or refresh ownership before a mutating robot command."""
    global _owner_token, _owner_last_seen
    if not token:
        return {"ok": False, "locked": False,
                "error": "missing operator token (client bug — every mutating "
                         "request must send X-Operator-Token)"}
    with _lock:
        if _owner_token is None or _owner_token == token or _expired_locked():
            _owner_token = token
            _owner_last_seen = time.monotonic()
            return {"ok": True}
        return {"ok": False, "locked": True,
                "error": "another tab is currently in control",
                "owner_idle_s": round(time.monotonic() - _owner_last_seen, 1)}


def take_over(token: Optional[str]) -> dict:
    """Replace the current owner after explicit frontend confirmation."""
    global _owner_token, _owner_last_seen
    if not token:
        return {"ok": False, "error": "missing operator token"}
    with _lock:
        _owner_token = token
        _owner_last_seen = time.monotonic()
    return {"ok": True}


def release(token: Optional[str]) -> dict:
    """Release ownership; mismatched tokens are a successful no-op."""
    global _owner_token
    with _lock:
        if token and _owner_token == token:
            _owner_token = None
    return {"ok": True}


def status(token: Optional[str] = None) -> dict:
    """Return ownership status from the caller's perspective."""
    with _lock:
        if _owner_token is None or _expired_locked():
            return {"has_owner": False, "is_owner": True}
        return {
            "has_owner": True,
            "is_owner": token is not None and token == _owner_token,
            "idle_s": round(time.monotonic() - _owner_last_seen, 1),
        }


def reset_for_tests():
    """Clear ownership state between tests."""
    global _owner_token, _owner_last_seen
    with _lock:
        _owner_token = None
        _owner_last_seen = 0.0
