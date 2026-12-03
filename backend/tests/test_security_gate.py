import pytest
from fastapi.testclient import TestClient

import server


client = TestClient(server.app)


@pytest.fixture(autouse=True)
def _required_auth(monkeypatch):
    monkeypatch.setenv("G1_AUTH_MODE", "required")
    monkeypatch.setenv("G1_ROBOT_TOKEN", "test-robot-token")


def test_mutating_api_requires_robot_token():
    response = client.post("/api/speech/preview", json={"text": "hello", "locale": "en"})
    assert response.status_code == 401
    assert response.json()["error_code"] == "auth_required"


def test_mutating_api_rejects_invalid_robot_token():
    response = client.post(
        "/api/speech/preview",
        json={"text": "hello", "locale": "en"},
        headers={"X-Robot-Token": "wrong", "X-Operator-Token": "tab-a"},
    )
    assert response.status_code == 403


def test_mutating_api_requires_operator_token_after_robot_auth():
    response = client.post(
        "/api/speech/preview",
        json={"text": "hello", "locale": "en"},
        headers={"X-Robot-Token": "test-robot-token"},
    )
    assert response.status_code == 401


def test_emergency_stop_remains_available_without_auth(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.locomotion.estop", lambda: calls.append(True) or {"ok": True})
    response = client.post("/api/locomotion/estop")
    assert response.status_code == 200
    assert calls == [True]
