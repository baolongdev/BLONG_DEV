"""Server-side authentication and authorization for the dashboard."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
import time
from typing import Optional

from fastapi import Request, WebSocket
from fastapi.responses import JSONResponse

from drivers import operator_lock

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_EMERGENCY_PATHS = frozenset({"/api/locomotion/estop"})
_OPERATOR_TAKEOVER_PATHS = frozenset({"/api/locomotion/operator/take_over"})
_SENSITIVE_GET_PREFIXES = (
    "/api/stream", "/stream", "/api/sensors/d435i/color/mjpeg",
    "/api/sensors/d435i/depth/mjpeg", "/api/perception/foundationpose/mjpeg",
    "/api/xiaozhi",
)
_LOGIN_PATH = "/api/auth/login"
_LOGOUT_PATH = "/api/auth/logout"
_SESSION_COOKIE = "g1_session"
_CSRF_COOKIE = "g1_csrf"
_SESSION_TTL = 8 * 60 * 60


def _auth_disabled() -> bool:
    # Explicitly disabled is useful for isolated development deployments.
    # The default remains fail-closed (required) in every environment.
    return os.environ.get("G1_AUTH_MODE", "required").strip().lower() == "disabled"


def _credential_error(status: int, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"ok": False, "error": message, "error_code": "auth_required"})


def _db_path() -> str:
    return os.environ.get("G1_SESSION_DB", "/tmp/g1-dashboard-sessions.sqlite3")


def _with_db():
    db = sqlite3.connect(_db_path(), timeout=5)
    db.execute("CREATE TABLE IF NOT EXISTS sessions (session_id TEXT PRIMARY KEY, csrf_hash TEXT NOT NULL, expires REAL NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS login_attempts (client TEXT PRIMARY KEY, window_start REAL NOT NULL, failures INTEGER NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS ws_tickets (ticket_hash TEXT PRIMARY KEY, session_id TEXT NOT NULL, expires REAL NOT NULL)")
    db.commit()
    return db


def _allowed_origins() -> set[str]:
    raw = os.environ.get("G1_ALLOWED_ORIGINS", os.environ.get("G1_CORS_ORIGINS", ""))
    return {item.strip().rstrip("/") for item in raw.split(",") if item.strip() and item.strip() != "*"}


def origin_allowed(origin: Optional[str]) -> bool:
    if (
        os.environ.get("G1_CORS_ALLOW_ALL", "0").strip().lower()
        in {"1", "true", "yes"}
        and os.environ.get("G1_ENV", "production").strip().lower()
        in {"development", "test"}
    ):
        return True
    return not origin or origin.rstrip("/") in _allowed_origins()


def _check_origin(request_or_socket) -> Optional[JSONResponse]:
    origin = request_or_socket.headers.get("origin")
    return None if origin_allowed(origin) else _credential_error(403, "origin is not allowed")


def _check_robot_token(supplied: Optional[str]) -> Optional[JSONResponse]:
    expected = os.environ.get("G1_ROBOT_TOKEN", "")
    if not expected:
        return _credential_error(503, "robot authentication is not configured")
    if not supplied:
        return _credential_error(401, "authentication required")
    if not hmac.compare_digest(supplied, expected):
        return _credential_error(403, "invalid robot token")
    return None


def _session_record(session_id: Optional[str]):
    if not session_id:
        return None
    with _with_db() as db:
        row = db.execute("SELECT csrf_hash, expires FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        if not row:
            return None
        if row[1] <= time.time():
            db.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
            db.commit()
            return None
        return {"csrf_hash": row[0], "expires": row[1]}


def _session_is_valid(request_or_socket) -> bool:
    return _session_record(request_or_socket.cookies.get(_SESSION_COOKIE)) is not None


def _csrf_is_valid(request_or_socket) -> bool:
    supplied = request_or_socket.headers.get("X-CSRF-Token")
    cookie = request_or_socket.cookies.get(_CSRF_COOKIE)
    record = _session_record(request_or_socket.cookies.get(_SESSION_COOKIE))
    if not supplied or not cookie or not record:
        return False
    expected_hash = hashlib.sha256(cookie.encode()).hexdigest()
    return hmac.compare_digest(supplied, cookie) and hmac.compare_digest(expected_hash, record["csrf_hash"])


def _verify_password(password: str) -> bool:
    password_hash = os.environ.get("G1_OPERATOR_PASSWORD_HASH", "")
    if password_hash:
        try:
            from argon2 import PasswordHasher
            return PasswordHasher().verify(password_hash, password)
        except Exception:
            return False
    if os.environ.get("G1_ALLOW_PLAINTEXT_OPERATOR_PASSWORD") == "1":
        expected = os.environ.get("G1_OPERATOR_PASSWORD", "")
        return bool(expected) and hmac.compare_digest(password, expected)
    return False


def _login_allowed(client: str) -> bool:
    now = time.time()
    with _with_db() as db:
        row = db.execute("SELECT window_start, failures FROM login_attempts WHERE client = ?", (client,)).fetchone()
        if not row or now - row[0] >= 60:
            return True
        return row[1] < 5


def _record_login_failure(client: str) -> None:
    now = time.time()
    with _with_db() as db:
        row = db.execute("SELECT window_start, failures FROM login_attempts WHERE client = ?", (client,)).fetchone()
        if not row or now - row[0] >= 60:
            db.execute("INSERT OR REPLACE INTO login_attempts(client, window_start, failures) VALUES (?, ?, 1)", (client, now))
        else:
            db.execute("UPDATE login_attempts SET failures = failures + 1 WHERE client = ?", (client,))
        db.commit()


def login(username: str, password: str, response, request: Optional[Request] = None) -> bool:
    expected_user = os.environ.get("G1_OPERATOR_USERNAME", "")
    client = request.client.host if request and request.client else "unknown"
    if not _login_allowed(client):
        return False
    if not expected_user or not _verify_password(password) or not hmac.compare_digest(username, expected_user):
        _record_login_failure(client)
        return False
    session_id = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    with _with_db() as db:
        db.execute("INSERT INTO sessions(session_id, csrf_hash, expires) VALUES (?, ?, ?)", (session_id, hashlib.sha256(csrf.encode()).hexdigest(), time.time() + _SESSION_TTL))
        db.commit()
    secure = os.environ.get("G1_COOKIE_SECURE", "1").strip().lower() not in {"0", "false", "no"}
    response.set_cookie(_SESSION_COOKIE, session_id, httponly=True, secure=secure, samesite="lax", path="/", max_age=_SESSION_TTL)
    response.set_cookie(_CSRF_COOKIE, csrf, httponly=False, secure=secure, samesite="lax", path="/", max_age=_SESSION_TTL)
    return True


def logout(request: Request, response) -> None:
    session_id = request.cookies.get(_SESSION_COOKIE)
    if session_id:
        with _with_db() as db:
            db.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
            db.commit()
    response.delete_cookie(_SESSION_COOKIE, path="/")
    response.delete_cookie(_CSRF_COOKIE, path="/")


def session_status(request: Request) -> bool:
    return _auth_disabled() or _session_is_valid(request)


def validate_startup_security() -> None:
    """Fail closed for production instead of silently running anonymous."""
    if os.environ.get("G1_ENV", "production").strip().lower() not in {"production", "prod"}:
        return
    if _auth_disabled():
        raise RuntimeError("G1_AUTH_MODE=disabled is only allowed in development/test")
    missing = []
    if not os.environ.get("G1_OPERATOR_USERNAME"):
        missing.append("G1_OPERATOR_USERNAME")
    if not os.environ.get("G1_OPERATOR_PASSWORD_HASH", "").startswith("$argon2"):
        missing.append("G1_OPERATOR_PASSWORD_HASH (Argon2id)")
    if not os.environ.get("G1_XIAOZHI_SECRET_KEY"):
        missing.append("G1_XIAOZHI_SECRET_KEY")
    if os.environ.get("G1_COOKIE_SECURE", "1").strip().lower() in {"0", "false", "no"}:
        missing.append("G1_COOKIE_SECURE=1")
    if os.environ.get("G1_CORS_ALLOW_ALL", "0").strip().lower() in {"1", "true", "yes"}:
        missing.append("G1_CORS_ALLOW_ALL=0")
    if missing:
        raise RuntimeError("production security configuration is incomplete: " + ", ".join(missing))


def issue_ws_ticket(request: Request) -> str:
    """Create a short-lived, single-use ticket for a browser WebSocket."""
    # In isolated development mode there is intentionally no login session.
    # The WebSocket authorizer also bypasses ticket validation in this mode,
    # so do not try to read a production session cookie that does not exist.
    if _auth_disabled():
        return secrets.token_urlsafe(32)
    if not _session_is_valid(request):
        raise PermissionError("authentication required")
    ticket = secrets.token_urlsafe(32)
    with _with_db() as db:
        db.execute("INSERT INTO ws_tickets(ticket_hash, session_id, expires) VALUES (?, ?, ?)",
                   (hashlib.sha256(ticket.encode()).hexdigest(), request.cookies[_SESSION_COOKIE], time.time() + 60))
        db.commit()
    return ticket


def _consume_ws_ticket(ticket: Optional[str], session_id: Optional[str]) -> bool:
    if not ticket or not session_id:
        return False
    digest = hashlib.sha256(ticket.encode()).hexdigest()
    with _with_db() as db:
        row = db.execute("SELECT session_id, expires FROM ws_tickets WHERE ticket_hash = ?", (digest,)).fetchone()
        if not row or row[0] != session_id or row[1] <= time.time():
            return False
        db.execute("DELETE FROM ws_tickets WHERE ticket_hash = ?", (digest,))
        db.commit()
    return True


def authorize_http(request: Request) -> Optional[JSONResponse]:
    path, method = request.url.path, request.method.upper()
    protected = path.startswith("/api/") and (method not in _SAFE_METHODS or path.startswith(_SENSITIVE_GET_PREFIXES))
    if not protected or path == _LOGIN_PATH or path in _EMERGENCY_PATHS or _auth_disabled():
        return None
    origin_error = _check_origin(request)
    if origin_error is not None:
        return origin_error
    if _session_is_valid(request):
        if method not in _SAFE_METHODS and not _csrf_is_valid(request):
            return _credential_error(403, "missing or invalid CSRF token")
    else:
        error = _check_robot_token(request.headers.get("X-Robot-Token"))
        if error is not None:
            return error
    if method in _SAFE_METHODS:
        return None
    if path == _LOGOUT_PATH:
        return None
    operator_token = request.headers.get("X-Operator-Token")
    if not operator_token:
        return _credential_error(401, "missing operator token")
    if path in _OPERATOR_TAKEOVER_PATHS:
        return None
    gate = operator_lock.try_acquire(operator_token)
    return None if gate.get("ok") else JSONResponse(status_code=403, content={"ok": False, **gate})


def authorize_websocket(websocket: WebSocket) -> Optional[JSONResponse]:
    if _auth_disabled():
        return None
    origin_error = _check_origin(websocket)
    if origin_error is not None:
        return origin_error
    if not _session_is_valid(websocket):
        return _credential_error(401, "authentication required")
    ticket = websocket.query_params.get("ticket")
    if not _consume_ws_ticket(ticket, websocket.cookies.get(_SESSION_COOKIE)):
        return _credential_error(403, "missing, expired or reused WebSocket ticket")
    operator_token = websocket.query_params.get("operator_token")
    if not operator_token:
        return _credential_error(401, "missing operator token")
    gate = operator_lock.try_acquire(operator_token)
    return None if gate.get("ok") else JSONResponse(status_code=403, content={"ok": False, **gate})
