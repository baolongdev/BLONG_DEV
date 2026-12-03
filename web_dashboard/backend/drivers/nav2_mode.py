"""nav2_mode.py — the one flag deciding whether Nav2 or the legacy
WalkController path may command the robot. Spec: DASHBOARD_NAV2_SYSTEMD_
INTEGRATION.md §10 item 2 ("one feature flag ... never both").

In-process only, not persisted: a backend restart always comes back
inactive/legacy, matching the spec's "restart causes no robot state change"
acceptance criterion (§14).
"""
import threading
from typing import Optional

_lock = threading.Lock()
_active = False
_legacy_override_count = 0
_restore_active_after_override = False


def is_active() -> bool:
    with _lock:
        return _active


def set_active(active: bool) -> dict:
    global _active
    with _lock:
        # A direct-velocity alignment owns locomotion for this bounded window.
        # The navigation poller may attempt to auto-arm every ~3 s; accepting
        # that here would re-enable two command paths in the middle of a move.
        if active and _legacy_override_count > 0:
            return {"ok": True, "active": False, "suppressed": True}
        _active = bool(active)
        return {"ok": True, "active": _active}


def begin_legacy_override() -> bool:
    """Temporarily suppress Nav2 ownership; return its previous active state."""
    global _active, _legacy_override_count, _restore_active_after_override
    with _lock:
        previous = _active
        if _legacy_override_count == 0:
            _restore_active_after_override = previous
        else:
            _restore_active_after_override = _restore_active_after_override or previous
        _legacy_override_count += 1
        _active = False
        return previous


def end_legacy_override() -> bool:
    """Release one override and restore Nav2 after the outermost owner exits."""
    global _active, _legacy_override_count, _restore_active_after_override
    with _lock:
        if _legacy_override_count > 0:
            _legacy_override_count -= 1
        if _legacy_override_count == 0:
            _active = _restore_active_after_override
            _restore_active_after_override = False
        return _active


def require_inactive_for_legacy() -> Optional[str]:
    """None if legacy control is allowed; else a user-facing block reason."""
    if is_active():
        return "Nav2 mode đang bật — tắt Nav2 trước khi dùng điều khiển thủ công/kịch bản cũ."
    return None
