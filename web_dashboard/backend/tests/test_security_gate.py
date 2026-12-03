import pytest
from fastapi.testclient import TestClient

import server


client = TestClient(server.app)


@pytest.fixture(autouse=True)
def _required_auth(monkeypatch, tmp_path):
    monkeypatch.setenv("G1_AUTH_MODE", "required")
    monkeypatch.setenv("G1_ROBOT_TOKEN", "test-robot-token")
    monkeypatch.setenv("G1_OPERATOR_USERNAME", "operator")
    monkeypatch.setenv("G1_OPERATOR_PASSWORD", "test-password")
    monkeypatch.setenv("G1_ALLOW_PLAINTEXT_OPERATOR_PASSWORD", "1")
    monkeypatch.setenv("G1_COOKIE_SECURE", "0")
    monkeypatch.setenv("G1_SESSION_DB", str(tmp_path / "sessions.sqlite3"))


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


def test_valid_credentials_reach_the_control_handler(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.tts.synthesize_preview", lambda text, locale=None: b"pcm")
    monkeypatch.setattr("drivers.audio.play_pcm", lambda pcm, name="tts": calls.append((pcm, name)) or {"ok": True})
    response = client.post(
        "/api/speech/preview",
        json={"text": "hello", "locale": "en"},
        headers={
            "X-Robot-Token": "test-robot-token",
            "X-Operator-Token": "tab-a",
        },
    )
    assert response.status_code == 200
    # Other tests may leave the background audio event worker with a queued
    # notification. Verify the security-gated preview reached its handler
    # without assuming that unrelated background audio is idle.
    assert (b"pcm", "tts-preview") in calls


def test_valid_robot_token_allows_operator_takeover(monkeypatch):
    from drivers import operator_lock

    operator_lock.reset_for_tests()
    operator_lock.take_over("tab-a")
    response = client.post(
        "/api/locomotion/operator/take_over",
        headers={
            "X-Robot-Token": "test-robot-token",
            "X-Operator-Token": "tab-b",
        },
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_emergency_stop_remains_available_without_auth(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.locomotion.estop", lambda: calls.append(True) or {"ok": True})
    response = client.post("/api/locomotion/estop")
    assert response.status_code == 200
    assert calls == [True]


def test_session_csrf_and_logout(monkeypatch):
    from drivers import operator_lock

    operator_lock.reset_for_tests()
    login = client.post("/api/auth/login", json={"username": "operator", "password": "test-password"})
    assert login.status_code == 200
    csrf = login.cookies.get("g1_csrf")
    assert csrf
    cookies = {"g1_session": login.cookies.get("g1_session"), "g1_csrf": csrf}

    denied = client.post("/api/speech/preview", json={"text": "hello"}, cookies=cookies,
                         headers={"X-Operator-Token": "session-tab"})
    assert denied.status_code == 403

    monkeypatch.setattr("drivers.tts.synthesize_preview", lambda text, locale=None: b"pcm")
    monkeypatch.setattr("drivers.audio.play_pcm", lambda pcm, name="tts": {"ok": True})
    allowed = client.post(
        "/api/speech/preview", json={"text": "hello"}, cookies=cookies,
        headers={"X-CSRF-Token": csrf, "X-Operator-Token": "session-tab"},
    )
    assert allowed.status_code == 200

    logout = client.post("/api/auth/logout", cookies=cookies,
                        headers={"X-CSRF-Token": csrf})
    assert logout.status_code == 200
    reused = client.post(
        "/api/speech/preview", json={"text": "hello"}, cookies=cookies,
        headers={"X-CSRF-Token": csrf, "X-Operator-Token": "session-tab"},
    )
    assert reused.status_code == 401


def test_occupancy_sse_is_opt_in():
    from api.sensors_api import _occupancy_requested
    from starlette.requests import Request

    def request(query=b""):
        return Request({"type": "http", "method": "GET", "path": "/api/stream",
                        "query_string": query, "headers": []})

    assert _occupancy_requested(request()) is False
    assert _occupancy_requested(request(b"occupancy=1")) is True


def test_vacuum_control_uses_existing_auth_and_operator_gate(monkeypatch):
    from drivers.extended_vacuum_hand import client as vacuum_client
    from drivers import operator_lock

    operator_lock.reset_for_tests()
    calls = []
    monkeypatch.setattr(vacuum_client, "set_system", lambda enabled: calls.append(enabled) or {
        "ok": True, "connected": True, "system": "ON" if enabled else "OFF"})
    path = "/api/extended-vacuum-hand/system"
    body = {"enabled": True}
    assert client.post(path, json=body).status_code == 401
    assert client.post(path, json=body, headers={"X-Robot-Token": "test-robot-token"}).status_code == 401
    assert calls == []
    response = client.post(path, json=body, headers={
        "X-Robot-Token": "test-robot-token", "X-Operator-Token": "vacuum-test"})
    assert response.status_code == 200
    assert response.json()["system"] == "ON"
    assert calls == [True]
    operator_lock.reset_for_tests()
