from drivers import nav2_mode

def test_starts_inactive():
    nav2_mode._active = False  # reset module state between tests
    assert nav2_mode.is_active() is False
    assert nav2_mode.require_inactive_for_legacy() is None

def test_set_active_blocks_legacy():
    nav2_mode._active = False
    out = nav2_mode.set_active(True)
    assert out == {"ok": True, "active": True}
    assert nav2_mode.is_active() is True
    reason = nav2_mode.require_inactive_for_legacy()
    assert reason is not None and "nav2" in reason.lower()
    nav2_mode.set_active(False)
    assert nav2_mode.require_inactive_for_legacy() is None


def test_legacy_override_suppresses_auto_rearm_then_restores():
    nav2_mode._active = True
    nav2_mode._legacy_override_count = 0
    nav2_mode._restore_active_after_override = False

    assert nav2_mode.begin_legacy_override() is True
    assert nav2_mode.is_active() is False
    assert nav2_mode.set_active(True)["suppressed"] is True
    assert nav2_mode.is_active() is False
    assert nav2_mode.end_legacy_override() is True
    assert nav2_mode.is_active() is True
    nav2_mode.set_active(False)
