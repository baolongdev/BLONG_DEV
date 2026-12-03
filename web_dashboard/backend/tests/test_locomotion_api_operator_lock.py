"""Operator-lock coverage for mutating locomotion routes."""

import pytest
from fastapi.testclient import TestClient

import server
from drivers import locomotion, operator_lock

client = TestClient(server.app)


@pytest.fixture(autouse=True)
def _reset():
    operator_lock.reset_for_tests()
    yield
    operator_lock.reset_for_tests()


def _ok(calls, **extra):
    def fake(*a, **k):
        calls.append((a, k))
        return {"ok": True, **extra}
    return fake


def test_fsm_from_second_tab_is_rejected_and_never_reaches_locomotion(monkeypatch):
    calls = []
    monkeypatch.setattr(locomotion, "request_fsm", _ok(calls))

    r1 = client.post("/api/locomotion/fsm", json={"fsm_id": 1},
                      headers={"X-Operator-Token": "tab-a"})
    assert r1.status_code == 200
    assert r1.json()["ok"] is True
    assert len(calls) == 1

    r2 = client.post("/api/locomotion/fsm", json={"fsm_id": 4},
                      headers={"X-Operator-Token": "tab-b"})
    assert r2.status_code == 200
    body = r2.json()
    assert body["ok"] is False
    assert body["locked"] is True
    assert len(calls) == 1


def test_fsm_missing_token_is_rejected_before_locomotion(monkeypatch):
    calls = []
    monkeypatch.setattr(locomotion, "request_fsm", _ok(calls))
    r = client.post("/api/locomotion/fsm", json={"fsm_id": 1})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert body["locked"] is False
    assert calls == []


def test_same_tab_can_keep_sending_fsm_commands(monkeypatch):
    calls = []
    monkeypatch.setattr(locomotion, "request_fsm", _ok(calls))
    for fsm_id in (1, 4, 500):
        r = client.post("/api/locomotion/fsm", json={"fsm_id": fsm_id},
                         headers={"X-Operator-Token": "tab-a"})
        assert r.json()["ok"] is True
    assert len(calls) == 3


def test_velocity_from_second_tab_is_rejected(monkeypatch):
    calls = []
    monkeypatch.setattr(locomotion, "set_velocity", _ok(calls))
    client.post("/api/locomotion/velocity", json={"vx": 0.1},
                headers={"X-Operator-Token": "tab-a"})
    r = client.post("/api/locomotion/velocity", json={"vx": -0.1},
                     headers={"X-Operator-Token": "tab-b"})
    assert r.json()["ok"] is False
    assert r.json()["locked"] is True
    assert len(calls) == 1


def test_bump_from_second_tab_is_rejected(monkeypatch):
    calls = []
    monkeypatch.setattr(locomotion, "bump", _ok(calls))
    client.post("/api/locomotion/bump", json={"dvx": 0.1},
                headers={"X-Operator-Token": "tab-a"})
    r = client.post("/api/locomotion/bump", json={"dvx": 0.1},
                     headers={"X-Operator-Token": "tab-b"})
    assert r.json()["ok"] is False
    assert len(calls) == 1


def test_arm_and_disarm_from_second_tab_are_rejected(monkeypatch):
    arm_calls, disarm_calls = [], []
    monkeypatch.setattr(locomotion, "arm", _ok(arm_calls))
    monkeypatch.setattr(locomotion, "disarm", _ok(disarm_calls))
    client.post("/api/locomotion/arm", headers={"X-Operator-Token": "tab-a"})
    r = client.post("/api/locomotion/arm", headers={"X-Operator-Token": "tab-b"})
    assert r.json()["ok"] is False
    assert arm_calls == [((), {})]

    client.post("/api/locomotion/disarm", headers={"X-Operator-Token": "tab-a"})
    r2 = client.post("/api/locomotion/disarm", headers={"X-Operator-Token": "tab-b"})
    assert r2.json()["ok"] is False
    assert disarm_calls == [((), {})]


def test_follow_post_and_delete_from_second_tab_are_rejected(monkeypatch):
    start_calls, stop_calls = [], []
    monkeypatch.setattr(locomotion, "start_follow", _ok(start_calls))
    monkeypatch.setattr(locomotion, "stop_follow", _ok(stop_calls))
    client.post("/api/locomotion/follow", headers={"X-Operator-Token": "tab-a"})
    r = client.post("/api/locomotion/follow", headers={"X-Operator-Token": "tab-b"})
    assert r.json()["ok"] is False
    assert len(start_calls) == 1

    r2 = client.delete("/api/locomotion/follow", headers={"X-Operator-Token": "tab-b"})
    assert r2.json()["ok"] is False
    assert stop_calls == []


def test_estop_is_never_gated_by_operator_lock(monkeypatch):
    """/estop is the emergency escape hatch — must work for ANY tab regardless
    of who currently "owns" control, unlike every other mutating route here."""
    calls = []
    monkeypatch.setattr(locomotion, "estop", _ok(calls))
    client.post("/api/locomotion/fsm", json={"fsm_id": 1},
                headers={"X-Operator-Token": "tab-a"})  # tab-a takes control
    r = client.post("/api/locomotion/estop", headers={"X-Operator-Token": "tab-b"})
    assert r.json()["ok"] is True
    assert len(calls) == 1
    r2 = client.post("/api/locomotion/estop")  # even with no token at all
    assert r2.json()["ok"] is True
    assert len(calls) == 2


def test_operator_status_reflects_current_owner(monkeypatch):
    monkeypatch.setattr(locomotion, "request_fsm", _ok([]))
    r0 = client.get("/api/locomotion/operator/status")
    assert r0.json()["has_owner"] is False

    client.post("/api/locomotion/fsm", json={"fsm_id": 1},
                headers={"X-Operator-Token": "tab-a"})

    r1 = client.get("/api/locomotion/operator/status", headers={"X-Operator-Token": "tab-a"})
    body1 = r1.json()
    assert body1["has_owner"] is True
    assert body1["is_owner"] is True

    r2 = client.get("/api/locomotion/operator/status", headers={"X-Operator-Token": "tab-b"})
    body2 = r2.json()
    assert body2["has_owner"] is True
    assert body2["is_owner"] is False


def test_take_over_lets_the_new_tab_send_commands_afterward(monkeypatch):
    calls = []
    monkeypatch.setattr(locomotion, "request_fsm", _ok(calls))
    client.post("/api/locomotion/fsm", json={"fsm_id": 1},
                headers={"X-Operator-Token": "tab-a"})

    take_over = client.post("/api/locomotion/operator/take_over",
                             headers={"X-Operator-Token": "tab-b"})
    assert take_over.json()["ok"] is True

    # tab-a is now locked out, tab-b can send.
    r_a = client.post("/api/locomotion/fsm", json={"fsm_id": 4},
                       headers={"X-Operator-Token": "tab-a"})
    assert r_a.json()["ok"] is False

    r_b = client.post("/api/locomotion/fsm", json={"fsm_id": 4},
                       headers={"X-Operator-Token": "tab-b"})
    assert r_b.json()["ok"] is True
    assert len(calls) == 2  # tab-a's first command + tab-b's post-take-over command
