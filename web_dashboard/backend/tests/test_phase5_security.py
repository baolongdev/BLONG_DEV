import os

from fastapi.testclient import TestClient

import security
import server


def test_production_security_fails_closed(monkeypatch):
    monkeypatch.setenv("G1_ENV", "production")
    monkeypatch.setenv("G1_AUTH_MODE", "disabled")
    try:
        security.validate_startup_security()
    except RuntimeError as exc:
        assert "disabled" in str(exc)
    else:
        raise AssertionError("production must reject disabled authentication")


def test_websocket_ticket_is_single_use(monkeypatch, tmp_path):
    from drivers import operator_lock
    operator_lock.reset_for_tests()
    monkeypatch.setenv("G1_ENV", "development")
    monkeypatch.setenv("G1_AUTH_MODE", "required")
    monkeypatch.setenv("G1_OPERATOR_USERNAME", "operator")
    monkeypatch.setenv("G1_ALLOW_PLAINTEXT_OPERATOR_PASSWORD", "1")
    monkeypatch.setenv("G1_OPERATOR_PASSWORD", "test-password")
    monkeypatch.setenv("G1_COOKIE_SECURE", "0")
    monkeypatch.setenv("G1_SESSION_DB", str(tmp_path / "sessions.sqlite3"))
    client = TestClient(server.app)
    login = client.post("/api/auth/login", json={"username": "operator", "password": "test-password"})
    assert login.status_code == 200
    csrf = login.cookies.get("g1_csrf")
    cookies = {"g1_session": login.cookies.get("g1_session"), "g1_csrf": csrf}
    ticket_response = client.post("/api/auth/ws-ticket", cookies=cookies,
                                  headers={"X-CSRF-Token": csrf, "X-Operator-Token": "test-tab"})
    assert ticket_response.status_code == 200
    ticket = ticket_response.json()["ticket"]
    session_id = login.cookies.get("g1_session")
    assert security._consume_ws_ticket(ticket, session_id) is True
    assert security._consume_ws_ticket(ticket, session_id) is False
    operator_lock.reset_for_tests()
