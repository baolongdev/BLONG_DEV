"""Tests for perception sensor API specs."""
import json

from fastapi.testclient import TestClient

from drivers import perception_sensors
import server

client = TestClient(server.app)


def test_livox_mid360_spec():
    data = perception_sensors.get_livox_mid360()
    assert data["name"] == "LIVOX-MID360"
    assert data["fov"]["horizontal_fov_deg"] == 360.0
    assert data["fov"]["vertical_fov_deg"] == 59.0
    assert data["mount"]["child_link"] == "mid360_link"


def test_merged_fov():
    merged = perception_sensors.get_merged_fov()
    assert "LIVOX-MID360" in merged["sensors"]
    assert merged["horizontal_fov_deg"] == 360.0


def test_api_routes():
    for path in (
        "/api/sensors/livox-mid360",
        "/api/sensors/d435i",
        "/api/sensors/d435i/depth",
        "/api/sensors/d435i/color",
        "/api/sensors/cameras",
        "/api/sensors/merged-fov",
        "/api/sensors/perception",
    ):
        resp = client.get(path)
        assert resp.status_code == 200
        body = resp.json()
        assert body


def test_api_not_swallowed_by_static():
    """API routes must be accessible — verify via HTTP, not route introspection."""
    # With FastAPI routers, individual routes are nested in _IncludedRouter objects.
    # Test that API paths actually respond correctly (not caught by a catch-all).
    for path in (
        "/api/sensors/perception",
        "/api/sensors/d435i/depth",
        "/api/sensors/d435i/color",
        "/api/sensors/cameras",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} returned {resp.status_code}"
        assert "application/json" in resp.headers.get("content-type", "")


def test_d435i_depth_frame_payload():
    resp = client.get("/api/sensors/d435i/depth")
    assert resp.status_code == 200
    body = resp.json()
    assert body["stream"] == "depth"
    assert body["width"] == 848
    assert body["height"] == 480
    assert "image_jpeg_base64" in body
    assert len(body["image_jpeg_base64"]) > 100


def test_cameras_list_payload():
    resp = client.get("/api/sensors/cameras")
    assert resp.status_code == 200
    body = resp.json()
    assert "cameras" in body
    assert "active_camera_id" in body
    # Camera có thể trống nếu không có phần cứng trên máy test
    if len(body["cameras"]) >= 1:
        assert body["cameras"][0]["id"]


def test_d435i_color_frame_payload():
    resp = client.get("/api/sensors/d435i/color")
    assert resp.status_code == 200
    body = resp.json()
    assert body["stream"] == "color"
    assert "camera_id" in body
    # width/height/mode chỉ có khi camera thật đang chạy
    if "width" in body:
        assert body["width"] >= 640
        assert body["height"] >= 480
        assert body["mode"] in ("live", "teleimager", "opencv", "simulated")
    if "image_jpeg_base64" in body:
        assert len(body["image_jpeg_base64"]) > 100


def test_switch_camera_endpoint():
    list_resp = client.get("/api/sensors/cameras")
    cameras = list_resp.json()["cameras"]
    if not cameras:
        return  # không có camera phần cứng — bỏ qua
    target = cameras[-1]["id"]
    switch = client.post(
        "/api/sensors/cameras/active",
        json={"camera_id": target},
    )
    assert switch.status_code == 200
    body = switch.json()
    assert body["ok"] is True
    assert body["active_camera_id"] == target
