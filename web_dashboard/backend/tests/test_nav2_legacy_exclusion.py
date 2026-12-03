"""Nav2 blocks legacy velocity commands but not sidebar FSM changes."""
import pytest

from drivers import locomotion, nav2_mode


@pytest.fixture(autouse=True)
def _restore_nav2_flag():
    saved = nav2_mode._active
    try:
        yield
    finally:
        nav2_mode._active = saved


class _StubWC:
    def fsm_cached(self):
        return (None, 0.0)


class _FullStubWC(_StubWC):
    """Walk-controller stub for the successful FSM path."""
    def __init__(self):
        self.fsm_requests = []

    def set_velocity_raw(self, vx, vy, omega):
        pass

    def fsm_request_result(self):
        return None

    def request_fsm(self, fsm_id):
        self.fsm_requests.append(fsm_id)


def test_set_velocity_blocked_when_nav2_active(monkeypatch):
    nav2_mode._active = True
    monkeypatch.setattr(locomotion, "_wc", _StubWC())
    out = locomotion.set_velocity(0.1, 0, 0)
    assert out["ok"] is False
    assert "nav2" in out["error"].lower()


def test_request_fsm_not_blocked_by_nav2_mode(monkeypatch):
    """The dedicated FSM surface remains available while Nav2 is active."""
    nav2_mode._active = True
    stub = _FullStubWC()
    monkeypatch.setattr(locomotion, "_wc", stub)
    stop_calls = []
    monkeypatch.setattr(
        locomotion, "stop_follow",
        lambda owner=None: stop_calls.append(owner))
    out = locomotion.request_fsm(1)
    assert out["ok"] is True
    assert out["requested"] == 1
    assert stub.fsm_requests == [1]
    assert stop_calls == [None]


def test_request_fsm_still_rejects_invalid_id_but_not_because_of_nav2(monkeypatch):
    nav2_mode._active = True
    monkeypatch.setattr(locomotion, "_wc", object())
    out = locomotion.request_fsm(99999)
    assert out["ok"] is False
    assert "nav2" not in out["error"].lower()


def test_bump_blocked_when_nav2_active(monkeypatch):
    nav2_mode._active = True
    monkeypatch.setattr(locomotion, "_wc", _StubWC())
    out = locomotion.bump(0.1)
    assert out["ok"] is False
    assert "nav2" in out["error"].lower()


def test_legacy_allowed_when_nav2_inactive(monkeypatch):
    nav2_mode._active = False
    monkeypatch.setattr(locomotion, "_wc", _StubWC())
    monkeypatch.setattr(locomotion, "_fsm_last", None)
    assert nav2_mode.require_inactive_for_legacy() is None
    ok, _msg = locomotion._check_can_move()
    assert ok is True
