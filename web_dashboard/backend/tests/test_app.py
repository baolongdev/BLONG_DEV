"""Tests: FastAPI is API-only — no HTML serving, no pages router, correct content-types."""

import json

from fastapi.testclient import TestClient

import server


client = TestClient(server.app)


# ─── Root endpoint ───

def test_root_returns_json():
    """GET / must return JSON service metadata, NOT HTML."""
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    body = resp.json()
    assert body["service"] == "unitree-g1-dashboard-api"
    assert body["ok"] is True
    assert body["api"] == "/api"
    assert body["health"] == "/api/health"
    assert body["stream"] == "/api/stream"


# ─── API endpoints return JSON ───

def test_api_health_returns_json():
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    body = resp.json()
    assert body["status"] == "ok"


def test_api_state_returns_json():
    resp = client.get("/api/state")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    body = resp.json()
    assert "revision" in body
    assert "sharedState" in body


def test_api_perception_returns_json():
    resp = client.get("/api/sensors/perception")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    data = resp.json()
    assert "robot" in data


def test_api_livox_mid360_returns_json():
    resp = client.get("/api/sensors/livox-mid360")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    data = resp.json()
    assert data.get("name") == "LIVOX-MID360"


def test_api_d435i_returns_json():
    resp = client.get("/api/sensors/d435i")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    data = resp.json()
    assert data.get("name") == "Intel RealSense D435i"


def test_api_cameras_returns_json():
    resp = client.get("/api/sensors/cameras")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")


# ─── SSE endpoint (infinite generator — test route exists, not body) ───

def _collect_all_paths():
    """Collect all registered route paths, including nested router routes."""
    paths = set()
    for route in server.app.routes:
        path = getattr(route, "path", None)
        if path:
            paths.add(path)
        # FastAPI include_router creates _IncludedRouter with nested routes
        ctx = getattr(route, "include_context", None)
        if ctx and hasattr(ctx, "included_router"):
            for r in ctx.included_router.routes:
                p = getattr(r, "path", None)
                if p:
                    paths.add(p)
    return paths


def test_api_stream_route_exists():
    """GET /api/stream route must be registered."""
    paths = _collect_all_paths()
    assert "/api/stream" in paths, f"/api/stream not in routes: {paths}"


def test_stream_deprecated_route_exists():
    """GET /stream (deprecated) route must still exist."""
    paths = _collect_all_paths()
    assert "/stream" in paths, f"/stream not in routes: {paths}"


# ─── No HTML serving ───

def test_root_not_html():
    """GET / must NOT return HTML."""
    resp = client.get("/")
    content_type = resp.headers["content-type"]
    assert "text/html" not in content_type
    assert "application/json" in content_type


def test_pose_not_served():
    """GET /pose must NOT return HTML from FastAPI (Nginx serves frontend)."""
    resp = client.get("/pose")
    assert resp.status_code == 404


def test_next_static_not_served():
    """GET /_next/static/test.js must NOT be served by FastAPI."""
    resp = client.get("/_next/static/test.js")
    assert resp.status_code == 404


def test_models_not_served():
    """GET /models/test.stl must NOT be served by FastAPI."""
    resp = client.get("/models/test.stl")
    assert resp.status_code == 404


def test_unknown_page_returns_json_404():
    """GET /random-page must return JSON 404, NOT HTML."""
    resp = client.get("/random-page")
    assert resp.status_code == 404
    content_type = resp.headers.get("content-type", "")
    assert "text/html" not in content_type
    body = resp.json()
    assert "detail" in body


def test_api_not_found_returns_json_404():
    """GET /api/not-found must return JSON 404."""
    resp = client.get("/api/not-found")
    assert resp.status_code == 404
    content_type = resp.headers.get("content-type", "")
    assert "application/json" in content_type


# ─── No pages router ───

def test_no_pages_router():
    """Backend must NOT register the pages router (no catch-all static routes)."""
    paths = _collect_all_paths()
    # No catch-all pattern like /{filename:path}
    for p in paths:
        if p.startswith("/{") and "filename" in p:
            raise AssertionError(f"Catch-all route registered: {p}")


def test_no_file_response_import():
    """pages.py must not be imported anywhere in server module."""
    import sys
    assert "api.pages" not in sys.modules, "pages module should not be imported"


# ─── API documentation ───

def test_openapi_docs_accessible():
    """Swagger /docs is API documentation, not dashboard HTML."""
    resp = client.get("/docs")
    assert resp.status_code == 200
    content_type = resp.headers.get("content-type", "")
    assert "text/html" in content_type


# ─── Content-Type for JSON endpoints ───

def test_json_content_type_on_api_endpoints():
    """All /api/* GET endpoints must return application/json."""
    json_paths = [
        "/api/health",
        "/api/state",
        "/api/sensors/perception",
        "/api/sensors/livox-mid360",
        "/api/sensors/d435i",
        "/api/sensors/cameras",
        "/api/sensors/merged-fov",
    ]
    for path in json_paths:
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} returned {resp.status_code}"
        ct = resp.headers.get("content-type", "")
        assert "application/json" in ct, f"{path} content-type: {ct}"
