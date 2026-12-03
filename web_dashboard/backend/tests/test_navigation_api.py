"""Route, cache and ROS-adapter tests for the Nav2 API."""

import base64
import json
import math
import re
import threading
import time

import pytest
from fastapi.testclient import TestClient

import server
from api import navigation_api
from drivers import nav2_admin, nav2_mode

client = TestClient(server.app)

HEALTH_ALL_FRESH = {
    "plan": {"available": False, "stale": False, "age_s": None},
    "pose": {"available": True, "stale": False, "age_s": 0.4},
    "global_costmap": {"available": True, "stale": False, "age_s": 0.2},
    "local_costmap": {"available": True, "stale": False, "age_s": 0.3},
}


def _ok_admin_call(calls):
    def fake(key, yaml_req, timeout_s=5.0):
        calls.append((key, yaml_req))
        return {"ok": True, "stdout": "", "stderr": "",
                "timed_out": False, "returncode": 0}
    return fake


@pytest.fixture(autouse=True)
def _isolate_navigation_module(monkeypatch):
    """Save/restore nav2_mode._active, stop any poll thread started by a test,
    and prevent tests from invoking the real lifecycle subprocess."""
    monkeypatch.setattr(
        "drivers.nav2_admin.run_lifecycle_command",
        lambda *a, **k: {"ok": True, "stdout": "", "stderr": "",
                         "timed_out": False, "returncode": 0})
    # Never spawn the real nav2_localization probe thread (subprocess + ros2)
    # from tests. Default health reads "stale/unavailable" (neither green nor
    # a false stuck banner) unless a specific test overrides get_health.
    _BENIGN_LOC = {"available": False, "stale": True, "age_s": None,
                   "adapter": {}, "velocity_guard": {},
                   "map_to_odom_ok": None, "adapter_stuck": None,
                   "source_error": None}
    monkeypatch.setattr("drivers.nav2_localization.get_health",
                        lambda: dict(_BENIGN_LOC))
    monkeypatch.setattr("drivers.nav2_localization.probe_now",
                        lambda: dict(_BENIGN_LOC))
    monkeypatch.setattr(
        "drivers.nav2_localization.restart_service",
        lambda *a, **k: {"ok": True, "returncode": 0, "stdout": "", "stderr": ""})
    saved_active = nav2_mode._active
    yield
    navigation_api._stop_poll_for_tests()
    nav2_mode._active = saved_active


# Route contract


def test_state_is_read_only_and_never_triggers_admin_calls(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_service_call",
                        lambda *a, **k: calls.append(a) or {"ok": True, "stdout": "", "stderr": "", "timed_out": False, "returncode": 0})
    monkeypatch.setattr("drivers.nav2_dds.get_navigation_health", lambda: {})
    monkeypatch.setattr("drivers.nav2_localization.get_health",
                        lambda: {"available": False, "stale": True})
    r = client.get("/api/navigation/state")
    assert r.status_code == 200
    assert calls == []  # GET must never mutate (Global Constraints)


def test_diagnose_runs_only_on_explicit_post_and_returns_report(monkeypatch):
    monkeypatch.setattr(
        "drivers.nav2_admin.run_nav_doctor",
        lambda: {"ok": True, "ready": False,
                 "report": {"ready": False, "blockers": ["map unavailable"]},
                 "stdout": "doctor output", "returncode": 2},
    )
    response = client.post("/api/navigation/diagnose")
    assert response.status_code == 200
    assert response.json()["report"]["blockers"] == ["map unavailable"]


def test_restart_localization_rejects_when_nav2_mode_inactive(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_localization.restart_service",
                        lambda *a, **k: calls.append(True) or {})
    nav2_mode._active = False
    r = client.post("/api/navigation/restart_localization")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert "nav2" in body["error"].lower()
    assert calls == []  # must not restart while Nav2 is inactive


def test_restart_localization_dispatches_restart_and_returns_health(monkeypatch):
    called = []
    monkeypatch.setattr(
        "drivers.nav2_localization.restart_service",
        lambda *a, **k: called.append(True) or {"ok": True, "returncode": 0,
                                                "stdout": "", "stderr": ""})
    monkeypatch.setattr(
        "drivers.nav2_localization.probe_now",
        lambda: {"available": True, "stale": False, "age_s": 0.2,
                 "adapter": {"ready": True, "reason": "healthy", "age_s": 0.0},
                 "velocity_guard": {"ready": True, "reason": "healthy",
                                    "age_s": 0.0},
                 "map_to_odom_ok": True, "adapter_stuck": False,
                 "source_error": None})
    nav2_mode._active = True
    r = client.post("/api/navigation/restart_localization")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert called == [True]
    assert body["localization"]["adapter_stuck"] is False


def test_restart_localization_surfaces_permission_error(monkeypatch):
    monkeypatch.setattr(
        "drivers.nav2_localization.restart_service",
        lambda *a, **k: {"ok": False, "returncode": 1,
                         "error": "sudo: a password is required",
                         "permission_required": True})
    monkeypatch.setattr("drivers.nav2_localization.probe_now",
                        lambda: {"available": True, "stale": False,
                                 "adapter_stuck": True})
    nav2_mode._active = True
    r = client.post("/api/navigation/restart_localization")
    body = r.json()
    assert body["ok"] is False
    assert body["permission_required"] is True
    assert body["localization"]["adapter_stuck"] is True


def test_goal_rejects_when_nav2_mode_inactive(monkeypatch):
    dispatched = []
    monkeypatch.setattr("api.navigation_api._start_managed_goal",
                        lambda *a: dispatched.append(a))
    nav2_mode._active = False
    r = client.post("/api/navigation/goal", json={"x": 1.0, "y": 2.0, "yaw": 0.0, "frame_id": "map"})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert "nav2" in body["error"].lower()
    assert dispatched == []  # rejection must happen before any dispatch attempt
    time.sleep(0.05)  # nothing may have been queued either
    assert dispatched == []


def test_maps_save_rejects_path_traversal(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", _ok_admin_call(calls))
    nav2_mode._active = True
    r = client.post("/api/navigation/maps/save", json={"filename": "../../etc/passwd"})
    assert r.status_code == 200
    assert r.json()["ok"] is False
    assert calls == []  # rejected before any admin call
    nav2_mode._active = False


# FSM ownership boundaries


def test_arm_never_calls_nav2_admin_regardless_of_outcome(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", _ok_admin_call(calls))
    nav2_mode._active = False
    r = client.post("/api/navigation/arm")
    assert r.status_code == 200
    body = r.json()
    assert calls == []  # Arming changes dashboard ownership only.
    assert body["ok"] is True
    assert body["mode_activated"] is True
    assert body["nav2_mode_active"] is True
    assert nav2_mode.is_active() is True


def test_prepare_locomotion_rejects_without_fresh_fsm_500(monkeypatch):
    """Preparation must not perform an implicit FSM transition."""
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", _ok_admin_call(calls))

    body = client.post("/api/navigation/prepare_locomotion").json()
    assert body["ok"] is False
    assert "500" in body["error"]
    assert calls == []


def test_prepare_locomotion_rejects_when_fsm_is_not_500(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", _ok_admin_call(calls))
    with navigation_api._control_lock:
        navigation_api._control_cache = {"ready": False, "armed": True, "fsm_id": 4,
                                         "bridge_state": "idle"}
        navigation_api._control_ts = time.monotonic()
    body = client.post("/api/navigation/prepare_locomotion").json()
    assert body["ok"] is False
    assert "FSM is 4" in body["error"]
    assert calls == []


def test_prepare_locomotion_calls_admin_when_fsm_is_500(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", _ok_admin_call(calls))
    with navigation_api._control_lock:
        navigation_api._control_cache = {"ready": False, "armed": True, "fsm_id": 500,
                                         "bridge_state": "stop_latched"}
        navigation_api._control_ts = time.monotonic()
    body = client.post("/api/navigation/prepare_locomotion").json()
    assert body["ok"] is True
    assert calls == [("prepare_locomotion", "{}")]


# Stop-latch clearing requires FSM 500.


def test_clear_stop_latch_rejects_when_fsm_is_not_500(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", _ok_admin_call(calls))
    with navigation_api._control_lock:
        navigation_api._control_cache = {"ready": False, "armed": True, "fsm_id": 1,
                                          "bridge_state": "stop_latched"}
        navigation_api._control_ts = time.monotonic()
    r = client.post("/api/navigation/clear_stop_latch")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert "500" in body["error"]
    assert calls == []


def test_clear_stop_latch_rejects_when_control_state_cache_is_empty(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", _ok_admin_call(calls))
    r = client.post("/api/navigation/clear_stop_latch")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert calls == []


def test_clear_stop_latch_calls_prepare_locomotion_when_fsm_is_500(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", _ok_admin_call(calls))
    with navigation_api._control_lock:
        navigation_api._control_cache = {"ready": False, "armed": True, "fsm_id": 500,
                                          "bridge_state": "stop_latched"}
        navigation_api._control_ts = time.monotonic()
    r = client.post("/api/navigation/clear_stop_latch")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert calls == [("prepare_locomotion", "{}")]


def test_clear_stop_latch_surfaces_admin_failure(monkeypatch):
    def fake(key, yaml_req, timeout_s=5.0):
        return {"ok": False, "stdout": "", "stderr": "timeout after 8.0s",
                "timed_out": True, "returncode": None}
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", fake)
    with navigation_api._control_lock:
        navigation_api._control_cache = {"ready": False, "armed": True, "fsm_id": 500,
                                          "bridge_state": "stop_latched"}
        navigation_api._control_ts = time.monotonic()
    r = client.post("/api/navigation/clear_stop_latch")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert body["timed_out"] is True


# ─── Brief test 1: pinned /state shape ───


def test_state_has_all_six_pinned_keys_and_types(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", _ok_admin_call(calls))
    monkeypatch.setattr("drivers.nav2_dds.get_navigation_health",
                        lambda: HEALTH_ALL_FRESH)
    monkeypatch.setattr("drivers.nav2_localization.get_health",
                        lambda: {
                            "available": True, "stale": False, "age_s": 0.5,
                            "adapter": {"ready": True, "reason": "healthy",
                                        "age_s": 0.0},
                            "velocity_guard": {"ready": True, "reason": "healthy",
                                               "age_s": 0.0},
                            "map_to_odom_ok": True, "adapter_stuck": False,
                            "source_error": None,
                        })
    nav2_mode._active = True
    r = client.get("/api/navigation/state")
    assert r.status_code == 200
    body = r.json()
    assert set(body.keys()) == {
        "nav2_mode_active", "lifecycle_active", "localization_fresh",
        "safety_healthy", "control_state", "streams", "goal", "motion",
        "costmaps_available", "navigation_data_fresh", "stop_latch_notice",
        "localization",
    }
    assert isinstance(body["nav2_mode_active"], bool)
    assert body["nav2_mode_active"] is True
    assert isinstance(body["lifecycle_active"], bool)
    assert body["lifecycle_active"] is True  # global+local costmap available
    assert isinstance(body["localization_fresh"], bool)
    assert body["localization_fresh"] is True  # pose available
    assert isinstance(body["safety_healthy"], bool)
    assert body["safety_healthy"] is True  # no stream reports stale
    assert body["motion"]["active"] is False
    assert body["control_state"] is None  # no poll has landed yet
    assert body["streams"] == HEALTH_ALL_FRESH  # embedded verbatim
    assert body["stop_latch_notice"] is None  # no stop_latched robot rejection pending
    assert body["localization"]["adapter_stuck"] is False
    assert calls == []


# ─── Brief tests 2/3: goal validation + dispatch seam ───


def test_goal_rejects_wrong_frame_id(monkeypatch):
    dispatched = []
    monkeypatch.setattr("api.navigation_api._start_managed_goal",
                        lambda *a: dispatched.append(a))
    nav2_mode._active = True
    r = client.post("/api/navigation/goal",
                    json={"x": 1.0, "y": 2.0, "yaw": 0.0, "frame_id": "odom"})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert "frame" in body["error"].lower()
    assert dispatched == []
    time.sleep(0.05)  # nothing may have been queued either
    assert dispatched == []


def test_goal_queues_dispatch_when_active(monkeypatch):
    got = []

    def fake_dispatch(x, y, yaw):
        got.append((x, y, yaw))
        return {"ok": True, "queued": True}

    monkeypatch.setattr("api.navigation_api._start_managed_goal", fake_dispatch)
    nav2_mode._active = True
    # Populate control-state cache with ready=True
    with navigation_api._control_lock:
        navigation_api._control_cache = {"ready": True, "armed": False, "fsm_id": 500,
                                         "owner": "ai", "fault": "", "bridge_state": "ready"}
        navigation_api._control_ts = time.monotonic()
    r = client.post("/api/navigation/goal",
                    json={"x": 1.0, "y": 2.0, "yaw": 0.5, "frame_id": "map"})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["queued"] is True
    deadline = time.time() + 2.0
    while not got and time.time() < deadline:
        time.sleep(0.01)
    assert got == [(1.0, 2.0, 0.5)]


def test_goal_malformed_body_fails_pydantic_validation(monkeypatch):
    monkeypatch.setattr("api.navigation_api._start_managed_goal", lambda *a: None)
    nav2_mode._active = True
    r = client.post("/api/navigation/goal", json={"x": 1.0})  # y/yaw/frame_id missing
    assert 400 <= r.status_code < 500


# Control-state readiness


def test_goal_rejects_when_control_state_cache_is_empty(monkeypatch):
    dispatched = []
    monkeypatch.setattr("api.navigation_api._start_managed_goal",
                        lambda *a: dispatched.append(a))
    nav2_mode._active = True
    r = client.post("/api/navigation/goal",
                    json={"x": 1.0, "y": 2.0, "yaw": 0.0, "frame_id": "map"})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert "ready" in body["error"].lower()
    assert dispatched == []
    time.sleep(0.05)  # nothing may have been queued either
    assert dispatched == []


def test_goal_rejects_when_control_state_ready_is_false(monkeypatch):
    dispatched = []
    monkeypatch.setattr("api.navigation_api._start_managed_goal",
                        lambda *a: dispatched.append(a))
    nav2_mode._active = True
    with navigation_api._control_lock:
        navigation_api._control_cache = {"ready": False, "armed": False, "fsm_id": 400}
        navigation_api._control_ts = time.monotonic()
    r = client.post("/api/navigation/goal",
                    json={"x": 1.0, "y": 2.0, "yaw": 0.0, "frame_id": "map"})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert "ready" in body["error"].lower()
    assert dispatched == []
    time.sleep(0.05)  # nothing may have been queued either
    assert dispatched == []


def test_goal_dispatches_when_control_state_ready_is_true(monkeypatch):
    got = []

    def fake_dispatch(x, y, yaw):
        got.append((x, y, yaw))
        return {"ok": True, "queued": True}

    monkeypatch.setattr("api.navigation_api._start_managed_goal", fake_dispatch)
    nav2_mode._active = True
    with navigation_api._control_lock:
        navigation_api._control_cache = {"ready": True, "armed": False, "fsm_id": 500,
                                         "owner": "ai", "fault": "", "bridge_state": "ready"}
        navigation_api._control_ts = time.monotonic()
    r = client.post("/api/navigation/goal",
                    json={"x": 1.0, "y": 2.0, "yaw": 0.5, "frame_id": "map"})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["queued"] is True
    deadline = time.time() + 2.0
    while not got and time.time() < deadline:
        time.sleep(0.01)
    assert got == [(1.0, 2.0, 0.5)]


def test_goal_rejects_when_bridge_state_is_stop_latched(monkeypatch):
    """The new bridge_state gate this session's flow audit found missing —
    previously only the frontend's canRun() blocked a stop_latched goal
    send; the backend accepted it outright if a client bypassed the UI."""
    dispatched = []
    monkeypatch.setattr("api.navigation_api._start_managed_goal",
                        lambda *a: dispatched.append(a))
    nav2_mode._active = True
    with navigation_api._control_lock:
        navigation_api._control_cache = {"ready": True, "armed": False, "fsm_id": 500,
                                         "owner": "ai", "fault": "",
                                         "bridge_state": "stop_latched"}
        navigation_api._control_ts = time.monotonic()
    r = client.post("/api/navigation/goal",
                    json={"x": 1.0, "y": 2.0, "yaw": 0.0, "frame_id": "map"})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert "bridge_state" in body["error"]
    assert dispatched == []
    time.sleep(0.05)
    assert dispatched == []


# Goal payload construction


_YAML_ORIENT_RE = re.compile(
    r"orientation: \{x: (?P<qx>[^,]+), y: (?P<qy>[^,]+), "
    r"z: (?P<qz>[^,]+), w: (?P<qw>[^}]+)\}")


def test_build_goal_yaml_pi_half_yaw_yields_unit_quaternion():
    out = navigation_api._build_goal_yaml(-1.5, 2.25, math.pi / 2)
    m = _YAML_ORIENT_RE.search(out)
    assert m is not None, out
    qz, qw = float(m.group("qz")), float(m.group("qw"))
    assert qz == pytest.approx(math.sin(math.pi / 4))
    assert qw == pytest.approx(math.cos(math.pi / 4))
    # planar goal — quaternion x/y pinned flat
    assert m.group("qx") == "0.0" and m.group("qy") == "0.0"


def test_build_goal_yaml_zero_yaw_yields_identity_quaternion():
    out = navigation_api._build_goal_yaml(1.0, 2.0, 0.0)
    m = _YAML_ORIENT_RE.search(out)
    assert m is not None, out
    qz, qw = float(m.group("qz")), float(m.group("qw"))
    assert abs(qz) == 0.0  # +0.0 or -0.0 both acceptable
    assert qw == pytest.approx(1.0)


def test_build_goal_yaml_position_frame_and_charset_are_exact():
    out = navigation_api._build_goal_yaml(1.0, 2.0, math.pi / 2)
    assert "position: {x: 1.0, y: 2.0, z: 0.0}" in out
    assert "frame_id: map" in out
    # ONLY constants + numeric literals derived from inputs may reach the
    # ros2 CLI argv — no free-form request-derived strings, ever.
    # (comma = structural field separator emitted by _build_goal_yaml itself)
    assert re.fullmatch(r"[0-9a-zA-Z_,.:{}\s-]*", out), out


def test_delete_goal_cancels_managed_action(monkeypatch):
    monkeypatch.setattr("drivers.managed_motion.cancel_nav_goal",
                        lambda: {"ok": True, "cancel_requested": True, "confirmed": True})
    with navigation_api._goal_lock:
        navigation_api._goal_state = {"id": 1, "state": "navigating", "active": True}
        navigation_api._goal_cancel_event = threading.Event()
    r = client.delete("/api/navigation/goal")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["cancel_requested"] is True


def test_cancel_reaches_alignment_goal_not_registered_in_map_state(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "drivers.managed_motion.cancel_nav_goal",
        lambda: calls.append(True) or {
            "ok": True, "cancel_requested": True, "confirmed": True,
        },
    )
    with navigation_api._goal_lock:
        navigation_api._goal_state = {"state": "idle", "active": False}
        navigation_api._goal_cancel_event = None

    result = navigation_api._cancel_managed_goal()
    assert calls == [True]
    assert result["cancel_requested"] is True


# ─── Brief test 4: disarm order ───


def test_disarm_calls_stop_motion_then_deactivates_mode(monkeypatch):
    events = []

    def fake_call(key, yaml_req, timeout_s=5.0):
        events.append(("run_service_call", key))
        return {"ok": True, "stdout": "", "stderr": "",
                "timed_out": False, "returncode": 0}

    def fake_set_active(active):
        events.append(("set_active", active))
        return {"ok": True, "active": active}

    monkeypatch.setattr("drivers.nav2_admin.run_service_call", fake_call)
    monkeypatch.setattr("drivers.nav2_mode.set_active", fake_set_active)
    nav2_mode._active = True
    r = client.post("/api/navigation/disarm")
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert events == [("run_service_call", "stop_motion"), ("set_active", False)]


# ─── Brief test 5: /map base64 transport ───


def test_map_base64s_data_and_preserves_metadata(monkeypatch):
    raw = bytes([0, 100, 255, 50])
    payload = {
        "frame_id": "map", "resolution": 0.05, "size_x": 2, "size_y": 2,
        "origin": {"x": 1.0, "y": 2.0, "yaw": 0.25},
        "data": raw, "stale": False,
    }
    monkeypatch.setattr("drivers.nav2_dds.get_global_costmap", lambda: payload)
    r = client.get("/api/navigation/map")
    assert r.status_code == 200
    body = r.json()
    assert body["data"] == base64.b64encode(raw).decode("ascii")
    assert body["frame_id"] == "map"
    assert body["resolution"] == 0.05
    assert body["size_x"] == 2 and body["size_y"] == 2
    assert body["origin"] == {"x": 1.0, "y": 2.0, "yaw": 0.25}
    assert body["stale"] is False
    assert body["map_source"] == "nav2_costmap"


def test_map_returns_ok_false_when_costmap_absent(monkeypatch):
    monkeypatch.setattr("drivers.nav2_dds.get_global_costmap", lambda: None)
    r = client.get("/api/navigation/map")
    assert r.status_code == 200
    assert r.json()["ok"] is False


def test_map_since_unchanged_returns_204_without_payload(monkeypatch):
    payload = {"frame_id": "map", "resolution": 0.05, "size_x": 1, "size_y": 1,
               "data": bytes([0]), "version": 7, "stale": False}
    monkeypatch.setattr("drivers.nav2_dds.get_global_costmap", lambda: payload)
    first = client.get("/api/navigation/map")
    assert first.status_code == 200
    version = first.json()["version"]
    second = client.get("/api/navigation/map", params={"since": version})
    assert second.status_code == 204
    assert second.content == b""
    assert second.headers["x-map-version"] == version


def test_map_since_changed_returns_new_payload(monkeypatch):
    payload = {"frame_id": "map", "resolution": 0.05, "size_x": 1, "size_y": 1,
               "data": bytes([0]), "version": 8, "stale": False}
    monkeypatch.setattr("drivers.nav2_dds.get_global_costmap", lambda: payload)
    response = client.get("/api/navigation/map", params={"since": "old-epoch:7"})
    assert response.status_code == 200
    assert response.json()["version"].endswith(":8")


# ─── Brief test 6: stop forwards allow-listed key with empty yaml ───


def test_stop_forwards_stop_motion_key_with_empty_body(monkeypatch):
    calls = []
    monkeypatch.setattr("api.navigation_api._cancel_managed_goal",
                        lambda: calls.append(("cancel_goal", "")) or {"ok": True})
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", _ok_admin_call(calls))
    r = client.post("/api/navigation/stop")
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert calls == [("cancel_goal", ""), ("stop_motion", "{}")]


def test_managed_goal_state_tracks_feedback_and_terminal_result(monkeypatch):
    audio_events = []
    monkeypatch.setattr(navigation_api.audio_events, "emit", audio_events.append)

    def fake_run(x, y, yaw, timeout, stop_event=None, event_callback=None,
                 require_ready=False):
        assert require_ready is True
        event_callback({"event": "accepted"})
        event_callback({"event": "feedback", "distance_remaining": 1.25,
                        "recoveries": 2})
        event_callback({"event": "result", "success": True, "status": 4})
        return {"ok": True}

    monkeypatch.setattr("drivers.managed_motion.run_nav_goal", fake_run)
    result = navigation_api._start_managed_goal(1.0, 2.0, 0.5)
    assert result["ok"] is True
    deadline = time.time() + 1.0
    while navigation_api._goal_snapshot()["active"] and time.time() < deadline:
        time.sleep(0.01)
    state = navigation_api._goal_snapshot()
    assert state["state"] == "succeeded"
    assert state["distance_remaining"] == 1.25
    assert state["recoveries"] == 2
    assert audio_events == [
        "planningRoute",
        "navigationStarted",
        "destinationReached",
    ]


def test_goal_snapshot_decays_stale_terminal_state_to_idle(monkeypatch):
    """Regression test for this session's flow audit: a terminal goal.state
    (aborted here) used to stay displayed indefinitely with no elapsed-time
    cue — an event from minutes ago read identically to a live one (a real
    incident this session: a ~14-minute-old collision-abort was mistaken for
    a current block). The backend now decays it back to idle server-side
    after GOAL_STALE_TERMINAL_S, benefiting every client."""
    with navigation_api._goal_lock:
        navigation_api._goal_state = {
            "id": 1, "state": "aborted", "active": False,
            "_terminal_at": time.monotonic() - (navigation_api.GOAL_STALE_TERMINAL_S + 1.0),
        }
    fresh = navigation_api._goal_snapshot()
    assert fresh == {"state": "idle", "active": False}


def test_goal_snapshot_keeps_recent_terminal_state(monkeypatch):
    with navigation_api._goal_lock:
        navigation_api._goal_state = {
            "id": 1, "state": "aborted", "active": False,
            "_terminal_at": time.monotonic(),
        }
    snap = navigation_api._goal_snapshot()
    assert snap["state"] == "aborted"


def test_managed_goal_worker_exception_cannot_leave_goal_queued(monkeypatch):
    monkeypatch.setattr(
        "drivers.managed_motion.run_nav_goal",
        lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("ros2")),
    )
    result = navigation_api._start_managed_goal(1.0, 2.0, 0.0)
    assert result["ok"] is True
    deadline = time.time() + 1.0
    state = navigation_api._goal_snapshot()
    while state["active"] and time.time() < deadline:
        time.sleep(0.01)
        state = navigation_api._goal_snapshot()
    assert state["state"] == "failed"
    assert state["active"] is False
    assert "ros2" in state["message"]


# Nav2 lifecycle manager routes


def test_lifecycle_calls_run_lifecycle_command_with_the_requested_command(monkeypatch):
    calls = []

    def fake_lifecycle(command_key, timeout_s=8.0):
        calls.append(command_key)
        return {"ok": True, "stdout": "response:\nManageLifecycleNodes_Response(success=True)\n",
                "stderr": "", "timed_out": False, "returncode": 0}

    monkeypatch.setattr("drivers.nav2_admin.run_lifecycle_command", fake_lifecycle)
    r = client.post("/api/navigation/lifecycle", json={"command": "startup"})
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert calls == ["startup"]


def test_lifecycle_rejects_unknown_command_before_calling_admin(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_lifecycle_command",
                        lambda *a, **k: calls.append(1))
    r = client.post("/api/navigation/lifecycle", json={"command": "self_destruct"})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert "not a known lifecycle command" in body["error"]
    assert calls == []


def test_lifecycle_surfaces_manager_rejection(monkeypatch):
    def fake_lifecycle(command_key, timeout_s=8.0):
        return {"ok": True, "stdout": "response:\nManageLifecycleNodes_Response(success=False)\n",
                "stderr": "", "timed_out": False, "returncode": 0}

    monkeypatch.setattr("drivers.nav2_admin.run_lifecycle_command", fake_lifecycle)
    r = client.post("/api/navigation/lifecycle", json={"command": "startup"})
    assert r.status_code == 200
    assert r.json()["ok"] is False


# Mapping route forwarding


def test_start_mapping_forwards_start_mapping_key_with_empty_body(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", _ok_admin_call(calls))
    r = client.post("/api/navigation/start_mapping")
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert calls == [("start_mapping", "{}")]


def test_stop_mapping_forwards_close_slam_key_with_empty_body(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", _ok_admin_call(calls))
    r = client.post("/api/navigation/stop_mapping")
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert calls == [("close_slam", "{}")]


# ─── maps/load filename rule + passthrough ───


def test_maps_load_rejects_dotdot_and_empty(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", _ok_admin_call(calls))
    for bad in ("/home/unitree/maps/lab.map", "..", "", "a/../b"):
        r = client.post("/api/navigation/maps/load", json={"filename": bad})
        assert r.status_code == 200, bad
        assert r.json()["ok"] is False, bad
    assert calls == []


# ─── Control-state parser + cache serving (no threads involved) ───


def test_control_state_parser_parses_ros2_repr_line():
    stdout = (
        "response:\n"
        "g1_nav_interfaces.srv.GetControlState_Response(ready=True, armed=False,"
        " fsm_id=500, owner='ai', bridge_state='idle', command_age_s=0.5,"
        " last_rpc_code=0, fault='')\n"
    )
    parsed = navigation_api._parse_control_state(stdout)
    assert parsed == {
        "ready": True, "armed": False, "fsm_id": 500, "owner": "ai",
        "bridge_state": "idle", "command_age_s": 0.5,
        "last_rpc_code": 0, "fault": "",
    }


def test_control_state_parser_returns_none_on_garbage():
    assert navigation_api._parse_control_state("") is None
    assert navigation_api._parse_control_state("ready=True only") is None


def test_cached_control_state_served_then_aged_out(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", _ok_admin_call(calls))
    monkeypatch.setattr("drivers.nav2_dds.get_navigation_health",
                        lambda: HEALTH_ALL_FRESH)
    fresh = {
        "ready": True, "armed": False, "fsm_id": 500, "owner": "ai",
        "bridge_state": "idle", "command_age_s": 0.5,
        "last_rpc_code": 0, "fault": "",
    }
    with navigation_api._control_lock:
        navigation_api._control_cache = dict(fresh)
        navigation_api._control_ts = time.monotonic()
    r = client.get("/api/navigation/state")
    body = r.json()
    assert body["control_state"]["fsm_id"] == 500
    assert calls == []
    with navigation_api._control_lock:
        # Relative to the constant, not a hardcoded 11.0 — CONTROL_MAX_AGE_S
        # was resized (fix round 3, finding C2) and a literal would silently
        # stop testing the age-out path.
        navigation_api._control_ts = (
            time.monotonic() - navigation_api.CONTROL_MAX_AGE_S - 1.0)
    r2 = client.get("/api/navigation/state")
    assert r2.json()["control_state"] is None


# Control-state polling
def test_control_poll_timeout_clears_measured_cli_floor_and_interval_bounds_it():
    MEASURED_SERVICE_LIST_S = 2.3  # live measurement this constant must clear
    assert navigation_api.CONTROL_CALL_TIMEOUT_S >= 8.0
    assert navigation_api.CONTROL_CALL_TIMEOUT_S > MEASURED_SERVICE_LIST_S * 2
    # Lock contention is bounded by the INTERVAL, not by a short timeout:
    # even if every poll times out, the lock is held < half of each cycle.
    assert navigation_api.CONTROL_POLL_S <= 5.0
    assert navigation_api.CONTROL_MAX_AGE_S <= 15.0
    assert navigation_api.CONTROL_MAX_AGE_S >= 2.5 * navigation_api.CONTROL_POLL_S


_GOOD_CONTROL_STDOUT = (
    "response:\n"
    "g1_nav_interfaces.srv.GetControlState_Response(ready=True, armed=False,"
    " fsm_id=500, owner='ai', bridge_state='idle', command_age_s=0.5,"
    " last_rpc_code=0, fault='')\n"
)


# Lifecycle auto-start fixtures
_FSM_500_STDOUT = _GOOD_CONTROL_STDOUT  # fsm_id=500 baked in, see fixture above
_FSM_1_STDOUT = _GOOD_CONTROL_STDOUT.replace("fsm_id=500", "fsm_id=1")


def test_poll_does_not_auto_start_lifecycle_when_fsm_reaches_500(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_lifecycle_command",
                        lambda cmd, timeout_s=8.0: calls.append(cmd) or
                        {"ok": True, "stdout": "", "stderr": "", "timed_out": False, "returncode": 0})
    monkeypatch.setattr(
        "drivers.nav2_admin.run_service_call",
        lambda *a, **k: {"ok": True, "stdout": _FSM_500_STDOUT,
                         "stderr": "", "timed_out": False, "returncode": 0})
    navigation_api._poll_once()
    # Lifecycle activation is an explicit operator action. Background polling
    # must not mutate Nav2 or rebase map/pose when the robot reaches FSM 500.
    assert calls == []


def test_poll_does_not_auto_start_lifecycle_below_fsm_500(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_lifecycle_command",
                        lambda cmd, timeout_s=8.0: calls.append(cmd) or
                        {"ok": True, "stdout": "", "stderr": "", "timed_out": False, "returncode": 0})
    monkeypatch.setattr(
        "drivers.nav2_admin.run_service_call",
        lambda *a, **k: {"ok": True, "stdout": _FSM_1_STDOUT,
                         "stderr": "", "timed_out": False, "returncode": 0})
    navigation_api._poll_once()
    assert calls == []


def test_poll_keeps_lifecycle_startup_manual_across_fsm_transitions(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_lifecycle_command",
                        lambda cmd, timeout_s=8.0: calls.append(cmd) or
                        {"ok": True, "stdout": "", "stderr": "", "timed_out": False, "returncode": 0})
    monkeypatch.setattr(
        "drivers.nav2_admin.run_service_call",
        lambda *a, **k: {"ok": True, "stdout": _FSM_500_STDOUT,
                         "stderr": "", "timed_out": False, "returncode": 0})
    navigation_api._poll_once()
    navigation_api._poll_once()
    navigation_api._poll_once()
    assert calls == []

    # Leaving 500 and coming back must retrigger it.
    monkeypatch.setattr(
        "drivers.nav2_admin.run_service_call",
        lambda *a, **k: {"ok": True, "stdout": _FSM_1_STDOUT,
                         "stderr": "", "timed_out": False, "returncode": 0})
    navigation_api._poll_once()
    monkeypatch.setattr(
        "drivers.nav2_admin.run_service_call",
        lambda *a, **k: {"ok": True, "stdout": _FSM_500_STDOUT,
                         "stderr": "", "timed_out": False, "returncode": 0})
    navigation_api._poll_once()
    assert calls == []


def test_poll_does_not_retry_lifecycle_startup_without_explicit_command(monkeypatch):
    calls = []

    def lifecycle(command, timeout_s=8.0):
        calls.append(command)
        return {"ok": len(calls) > 1, "stdout": "", "stderr": "timeout",
                "timed_out": len(calls) == 1, "returncode": None}

    monkeypatch.setattr("drivers.nav2_admin.run_lifecycle_command", lifecycle)
    monkeypatch.setattr(
        "drivers.nav2_admin.run_service_call",
        lambda *a, **k: {"ok": True, "stdout": _FSM_500_STDOUT,
                         "stderr": "", "timed_out": False, "returncode": 0})
    navigation_api._poll_once()
    navigation_api._poll_once()
    navigation_api._poll_once()
    assert calls == []


def test_poll_never_starts_mapping_when_pose_is_unavailable(monkeypatch):
    """A pose dropout must not silently start a new origin-based SLAM session."""
    calls = []

    def service_call(key, yaml_req="{}", timeout_s=5.0):
        calls.append(key)
        stdout = _FSM_1_STDOUT if key == "get_control_state" else ""
        return {"ok": True, "stdout": stdout, "stderr": "",
                "timed_out": False, "returncode": 0}

    monkeypatch.setattr("drivers.nav2_admin.run_service_call", service_call)
    monkeypatch.setattr("drivers.nav2_dds.get_navigation_health", lambda: {})
    navigation_api._poll_once()
    navigation_api._poll_once()
    navigation_api._poll_once()
    assert "start_mapping" not in calls


def test_poll_does_not_auto_start_mapping_once_pose_is_fresh(monkeypatch):
    calls = []

    def service_call(key, yaml_req="{}", timeout_s=5.0):
        calls.append(key)
        stdout = _FSM_1_STDOUT if key == "get_control_state" else ""
        return {"ok": True, "stdout": stdout, "stderr": "",
                "timed_out": False, "returncode": 0}

    monkeypatch.setattr("drivers.nav2_admin.run_service_call", service_call)
    monkeypatch.setattr(
        "drivers.nav2_dds.get_navigation_health",
        lambda: {"pose": {"available": True, "stale": False, "age_s": 0.1}})
    navigation_api._poll_once()
    assert "start_mapping" not in calls


def test_poll_never_auto_restarts_localization_when_adapter_is_stuck(monkeypatch):
    restarts = []
    monkeypatch.setattr(
        "drivers.nav2_admin.run_service_call",
        lambda *a, **k: {"ok": True, "stdout": _FSM_500_STDOUT,
                         "stderr": "", "timed_out": False, "returncode": 0})
    monkeypatch.setattr(
        "drivers.nav2_dds.get_navigation_health",
        lambda: {
            "global_costmap": {"age_s": 0.1},
            "local_costmap": {"age_s": 0.1},
            "pose": {"available": False, "stale": True, "age_s": 20.0},
        })
    monkeypatch.setattr(
        "drivers.nav2_localization.get_health",
        lambda: {"map_to_odom_ok": False, "adapter_stuck": True})
    monkeypatch.setattr(
        "drivers.nav2_localization.restart_service",
        lambda: restarts.append(True) or {"ok": True})

    for _ in range(20):
        navigation_api._poll_once()

    assert restarts == []


_FSM_500_STOP_LATCHED_STDOUT = _GOOD_CONTROL_STDOUT.replace(
    "bridge_state='idle'", "bridge_state='stop_latched'")


def test_poll_auto_clears_stop_latch_once_at_fsm_500(monkeypatch):
    service_calls = []

    def fake_service_call(key, yaml_req="{}", timeout_s=5.0):
        service_calls.append(key)
        stdout = (_FSM_500_STOP_LATCHED_STDOUT if key == "get_control_state" else "")
        return {"ok": True, "stdout": stdout, "stderr": "",
                "timed_out": False, "returncode": 0}

    monkeypatch.setattr("drivers.nav2_admin.run_service_call", fake_service_call)
    navigation_api._poll_once()
    navigation_api._poll_once()
    navigation_api._poll_once()
    # get_control_state fires every poll; prepare_locomotion only once while
    # bridge_state stays stop_latched (not hammered every tick).
    assert service_calls.count("prepare_locomotion") == 1

    # Latch clears (bridge_state back to idle) → next stop_latched episode
    # must auto-clear again, not stay silenced forever.
    monkeypatch.setattr(
        "drivers.nav2_admin.run_service_call",
        lambda *a, **k: {"ok": True, "stdout": _FSM_500_STDOUT,
                         "stderr": "", "timed_out": False, "returncode": 0})
    navigation_api._poll_once()
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", fake_service_call)
    service_calls.clear()
    navigation_api._poll_once()
    assert service_calls.count("prepare_locomotion") == 1


def test_poll_retries_stop_latch_clear_after_a_failed_first_attempt(monkeypatch):
    clear_calls = {"count": 0}

    def service_call(key, yaml_req="{}", timeout_s=5.0):
        if key == "get_control_state":
            return {"ok": True, "stdout": _FSM_500_STOP_LATCHED_STDOUT,
                    "stderr": "", "timed_out": False, "returncode": 0}
        if key == "start_mapping":
            return {"ok": True, "stdout": "", "stderr": "",
                    "timed_out": False, "returncode": 0}
        assert key == "prepare_locomotion"
        clear_calls["count"] += 1
        return {"ok": clear_calls["count"] > 1, "stdout": "",
                "stderr": "timeout", "timed_out": clear_calls["count"] == 1,
                "returncode": None}

    monkeypatch.setattr("drivers.nav2_admin.run_service_call", service_call)
    navigation_api._poll_once()
    navigation_api._poll_once()
    navigation_api._poll_once()
    assert clear_calls["count"] == 2


def test_poll_surfaces_robot_rejection_message_and_keeps_retrying(monkeypatch):
    """Regression: PrepareLocomotion can report success=False when the robot
    is not actually in Locomotion yet (soft/lying/damping) even though the
    `ros2 service call` subprocess itself exits 0 — this must NOT be treated
    as a completed clear, and the robot's own rejection reason must be
    surfaced via GET /api/navigation/state's stop_latch_notice for the
    dashboard to toast, instead of being silently discarded forever."""
    rejection_stdout = (
        "response:\ng1_nav_interfaces.srv.PrepareLocomotion_Response("
        "success=False, error_code=0, resulting_fsm=1, transitions=[], "
        "message='check only, no command sent — robot NOT ready for "
        "locomotion: currently FSM 1 (soft/lying/damping), needs 2 FSM "
        "transition(s) via the FSM sidebar to stand up first')"
    )

    def fake_service_call(key, yaml_req="{}", timeout_s=5.0):
        if key == "get_control_state":
            return {"ok": True, "stdout": _FSM_500_STOP_LATCHED_STDOUT,
                     "stderr": "", "timed_out": False, "returncode": 0}
        if key == "start_mapping":
            return {"ok": True, "stdout": "", "stderr": "",
                    "timed_out": False, "returncode": 0}
        assert key == "prepare_locomotion"
        return {"ok": True, "stdout": rejection_stdout, "stderr": "",
                "timed_out": False, "returncode": 0}

    monkeypatch.setattr("drivers.nav2_admin.run_service_call", fake_service_call)
    navigation_api._poll_once()
    body = client.get("/api/navigation/state").json()
    assert body["stop_latch_notice"] == (
        "check only, no command sent — robot NOT ready for locomotion: "
        "currently FSM 1 (soft/lying/damping), needs 2 FSM transition(s) "
        "via the FSM sidebar to stand up first"
    )

    # Robot-side rejection must not latch _stop_latch_auto_cleared — every
    # poll tick keeps retrying, same as the CLI-timeout retry case above.
    navigation_api._poll_once()
    navigation_api._poll_once()
    assert not navigation_api._stop_latch_auto_cleared

    # Latch clears (bridge_state back to idle) → notice must be cleared too,
    # not linger and re-toast the same stale message forever.
    monkeypatch.setattr(
        "drivers.nav2_admin.run_service_call",
        lambda *a, **k: {"ok": True, "stdout": _FSM_500_STDOUT,
                         "stderr": "", "timed_out": False, "returncode": 0})
    navigation_api._poll_once()
    assert client.get("/api/navigation/state").json()["stop_latch_notice"] is None


def test_poll_auto_arms_when_not_operator_disarmed(monkeypatch):
    """Baseline: confirms the existing auto-arm behavior (poll re-arms Nav2
    once bridge_state clears stop_latched at FSM 500) still works — the
    guard added below must not disable this for the normal case."""
    monkeypatch.setattr(
        "drivers.nav2_admin.run_service_call",
        lambda *a, **k: {"ok": True, "stdout": _FSM_500_STDOUT,
                         "stderr": "", "timed_out": False, "returncode": 0})
    monkeypatch.setattr("drivers.locomotion.stop_follow", lambda: None)
    nav2_mode._active = False
    navigation_api._operator_disarmed = False
    navigation_api._poll_once()
    assert nav2_mode.is_active() is True


def test_poll_does_not_auto_arm_after_operator_disarm(monkeypatch):
    """Regression test for this session's flow audit: _poll_once()'s
    auto-arm branch used to fire unconditionally on every tick once
    bridge_state left stop_latched at FSM 500 — silently reverting an
    explicit /api/navigation/disarm within one poll interval (~3s), making
    Disarm a no-op during normal operation."""
    monkeypatch.setattr(
        "drivers.nav2_admin.run_service_call",
        lambda *a, **k: {"ok": True, "stdout": _FSM_500_STDOUT,
                         "stderr": "", "timed_out": False, "returncode": 0})
    monkeypatch.setattr("drivers.locomotion.stop_follow", lambda: None)
    nav2_mode._active = False
    navigation_api._operator_disarmed = True
    navigation_api._poll_once()
    navigation_api._poll_once()
    assert nav2_mode.is_active() is False

    # Explicit re-Arm clears the guard so auto-arm (and manual arm) work again.
    r = client.post("/api/navigation/arm")
    assert r.status_code == 200
    assert navigation_api._operator_disarmed is False
    assert nav2_mode.is_active() is True


def test_disarm_endpoint_sets_operator_disarmed_latch(monkeypatch):
    monkeypatch.setattr("drivers.nav2_admin.run_service_call",
                        lambda *a, **k: {"ok": True, "stdout": "", "stderr": "",
                                         "timed_out": False, "returncode": 0})
    nav2_mode._active = True
    r = client.post("/api/navigation/disarm")
    assert r.status_code == 200
    assert navigation_api._operator_disarmed is True


def test_poll_does_not_auto_clear_stop_latch_below_fsm_500(monkeypatch):
    service_calls = []

    def fake_service_call(key, yaml_req="{}", timeout_s=5.0):
        service_calls.append(key)
        stdout = _FSM_1_STDOUT.replace("bridge_state='idle'", "bridge_state='stop_latched'")
        return {"ok": True, "stdout": stdout, "stderr": "",
                "timed_out": False, "returncode": 0}

    monkeypatch.setattr("drivers.nav2_admin.run_service_call", fake_service_call)
    navigation_api._poll_once()
    assert "prepare_locomotion" not in service_calls


# C3: _control_ts must mean "last SUCCESSFUL parse". Stamping it on every
# ATTEMPT made the cache immortal — a permanently failing poll (robot down)
# kept it fresh forever and /goal kept dispatching against stale ready=True.
def test_failed_polls_never_refresh_ts_so_cache_ages_out_after_last_success(monkeypatch):
    monkeypatch.setattr(
        "drivers.nav2_admin.run_service_call",
        lambda *a, **k: {"ok": True, "stdout": _GOOD_CONTROL_STDOUT,
                         "stderr": "", "timed_out": False, "returncode": 0})
    navigation_api._poll_once()
    served = navigation_api._serve_control_state()
    assert served is not None and served["fsm_id"] == 500
    success_ts = navigation_api._control_ts
    assert success_ts > 0.0

    # Robot goes down: every poll from here on fails.
    monkeypatch.setattr(
        "drivers.nav2_admin.run_service_call",
        lambda *a, **k: {"ok": False, "stdout": "", "stderr": "timeout after 8.0s",
                         "timed_out": True, "returncode": None})
    for _ in range(5):
        navigation_api._poll_once()
    assert navigation_api._control_ts == success_ts   # the actual bug
    # Still inside the max age → last known good is legitimately served.
    assert navigation_api._serve_control_state() is not None

    # Age the LAST SUCCESS past the limit; further failures must not rescue it.
    with navigation_api._control_lock:
        navigation_api._control_ts = (
            time.monotonic() - navigation_api.CONTROL_MAX_AGE_S - 1.0)
    navigation_api._poll_once()
    assert navigation_api._serve_control_state() is None


# C3 companion: a parse failure on an ok:true response is equally "no success".
def test_unparseable_poll_response_does_not_refresh_ts(monkeypatch):
    monkeypatch.setattr(
        "drivers.nav2_admin.run_service_call",
        lambda *a, **k: {"ok": True, "stdout": _GOOD_CONTROL_STDOUT,
                         "stderr": "", "timed_out": False, "returncode": 0})
    navigation_api._poll_once()
    success_ts = navigation_api._control_ts
    monkeypatch.setattr(
        "drivers.nav2_admin.run_service_call",
        lambda *a, **k: {"ok": True, "stdout": "garbage, no fields here",
                         "stderr": "", "timed_out": False, "returncode": 0})
    navigation_api._poll_once()
    assert navigation_api._control_ts == success_ts


# C4: /plan legitimately stops publishing after a completed/cancelled goal.
# Folding it into safety_healthy latched canRun() false forever, so a second
# goal was impossible without restarting the backend.
def test_safety_healthy_ignores_stale_plan_after_a_completed_goal(monkeypatch):
    health = {
        "plan": {"available": False, "stale": True, "age_s": 42.0},
        "pose": {"available": True, "stale": False, "age_s": 0.4},
        "global_costmap": {"available": True, "stale": False, "age_s": 0.2},
        "local_costmap": {"available": True, "stale": False, "age_s": 0.3},
    }
    monkeypatch.setattr("drivers.nav2_dds.get_navigation_health", lambda: health)
    body = client.get("/api/navigation/state").json()
    assert body["safety_healthy"] is True
    # plan's own flag must still be reported for the UI to render.
    assert body["streams"]["plan"]["stale"] is True


@pytest.mark.parametrize("stream", ["global_costmap", "local_costmap", "pose"])
def test_safety_healthy_goes_false_when_a_continuous_stream_goes_stale(monkeypatch, stream):
    health = {k: dict(v) for k, v in HEALTH_ALL_FRESH.items()}
    health[stream] = {"available": False, "stale": True, "age_s": 9.0}
    monkeypatch.setattr("drivers.nav2_dds.get_navigation_health", lambda: health)
    body = client.get("/api/navigation/state").json()
    assert body["safety_healthy"] is False


# C5: Nav2 taking ownership must TEAR DOWN any legacy follower, not merely
# gate it — otherwise /disarm lets the still-running thread resume walking its
# old path with no user gesture.
def test_arm_force_stops_the_legacy_follower_before_activating(monkeypatch):
    events = []

    def fake_stop_follow(*args, **kwargs):
        events.append(("stop_follow", args, kwargs))
        return {"ok": True, "following": False}

    def fake_set_active(active):
        events.append(("set_active", active))
        return {"ok": True, "active": active}

    monkeypatch.setattr("drivers.locomotion.stop_follow", fake_stop_follow)
    monkeypatch.setattr("drivers.nav2_mode.set_active", fake_set_active)
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", _ok_admin_call([]))

    r = client.post("/api/navigation/arm")
    assert r.status_code == 200
    assert events[0][0] == "stop_follow", events
    # NO owner argument: stop_follow(owner=None) means "force-stop regardless
    # of who holds it" (manual OR script) — the semantics ownership transfer
    # needs. Passing an owner would no-op against the other holder.
    assert events[0][1] == () and events[0][2] == {}
    assert ("set_active", True) in events


def test_arm_tears_down_an_actually_running_legacy_follow_thread(monkeypatch):
    """Integration-style companion to the spy test: a real follower thread is
    spinning on locomotion._follow_run when /arm lands; it must be gone
    afterwards, not merely velocity-gated."""
    from drivers import locomotion

    monkeypatch.setattr("drivers.nav2_admin.run_service_call", _ok_admin_call([]))
    ticks = []

    def fake_follow_loop():
        while locomotion._follow_run:
            ticks.append(1)
            time.sleep(0.005)

    t = threading.Thread(target=fake_follow_loop, daemon=True, name="fake_follow")
    locomotion._follow_run = True
    locomotion._follow_owner = "script"
    locomotion._follow_thread = t
    t.start()
    try:
        deadline = time.time() + 1.0
        while not ticks and time.time() < deadline:
            time.sleep(0.005)
        assert ticks, "fake follower never started"

        r = client.post("/api/navigation/arm")
        assert r.status_code == 200
        assert locomotion._follow_run is False
        assert locomotion._follow_owner is None
        t.join(timeout=2.0)
        assert not t.is_alive()
    finally:
        locomotion._follow_run = False
        locomotion._follow_owner = None
        locomotion._follow_thread = None


# I1: `ros2 service call` exits 0 even when the robot replies success=False.
def test_admin_response_reports_failure_when_service_replies_success_false():
    stdout = (
        "response:\n"
        "g1_nav_interfaces.srv.PrepareLocomotion_Response(success=False,"
        " error_code=7, message='FSM 200 refuses locomotion')\n"
    )
    out = navigation_api._admin_response(
        {"ok": True, "stdout": stdout, "stderr": "", "timed_out": False,
         "returncode": 0})
    assert out["ok"] is False
    assert out["error"] == "FSM 200 refuses locomotion"


def test_admin_response_stays_ok_when_service_replies_success_true():
    stdout = (
        "response:\n"
        "g1_nav_interfaces.srv.SaveMap_Response(success=True, error_code=0,"
        " resolved_path='/home/unitree/maps/lab.yaml', message='saved')\n"
    )
    out = navigation_api._admin_response(
        {"ok": True, "stdout": stdout, "stderr": "", "timed_out": False,
         "returncode": 0})
    assert out["ok"] is True


def test_admin_response_falls_back_to_exit_code_when_no_success_field():
    # Unchanged behaviour for responses we cannot parse — never stricter.
    out = navigation_api._admin_response(
        {"ok": True, "stdout": "response: whatever, unparseable", "stderr": "",
         "timed_out": False, "returncode": 0})
    assert out["ok"] is True
    assert nav2_admin.parse_service_success("no fields") == (None, None)


def test_admin_response_ignores_success_text_in_the_request_echo():
    # A filename is the only free-form value this module ever sends; the CLI
    # echoes the request before the response, so the parser must not read the
    # echo or a crafted name could fake a rejection (or, worse, a success).
    stdout = (
        "requester: making request: g1_nav_interfaces.srv.SaveMap_Request("
        "filename='success=False message=pwned.yaml')\n\n"
        "response:\n"
        "g1_nav_interfaces.srv.SaveMap_Response(success=True, error_code=0,"
        " resolved_path='/maps/x.yaml', message='saved')\n"
    )
    out = navigation_api._admin_response(
        {"ok": True, "stdout": stdout, "stderr": "", "timed_out": False,
         "returncode": 0})
    assert out["ok"] is True


def test_arm_ignores_nav2_admin_entirely_even_if_something_stubs_it_to_fail(monkeypatch):
    """Regression guard for the pin: even if a future edit accidentally wires
    nav2_admin back into /arm, this proves /arm's result does not depend on
    it — nav2_admin is never consulted, so a failing stub can't leak into the
    response."""
    monkeypatch.setattr(
        "drivers.nav2_admin.run_service_call",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("nav2_admin must not be called by /arm")))
    monkeypatch.setattr("drivers.locomotion.stop_follow",
                        lambda *a, **k: {"ok": True, "following": False})
    body = client.post("/api/navigation/arm").json()
    assert body["ok"] is True


# C1: SaveMap.srv / LoadMap.srv both declare `string filename` — the old
# "map_filename" key made every save/load fail on the robot side.
def test_maps_save_sends_filename_field_not_map_filename(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", _ok_admin_call(calls))
    r = client.post("/api/navigation/maps/save", json={"filename": "lab.yaml"})
    assert r.status_code == 200 and r.json()["ok"] is True
    assert len(calls) == 1
    key, yaml_req = calls[0]
    assert key == "save_map"
    payload = json.loads(yaml_req)
    assert payload == {"filename": "lab.yaml"}
    assert "map_filename" not in yaml_req


def test_maps_load_sends_filename_and_well_formed_identity_initial_pose(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", _ok_admin_call(calls))
    r = client.post("/api/navigation/maps/load", json={"filename": "lab.yaml"})
    assert r.status_code == 200 and r.json()["ok"] is True
    key, yaml_req = calls[0]
    assert key == "load_map"
    assert "map_filename" not in yaml_req
    payload = json.loads(yaml_req)
    assert payload["filename"] == "lab.yaml"
    pose = payload["initial_pose"]
    assert pose["position"] == {"x": 0.0, "y": 0.0, "z": 0.0}
    # Identity quaternion — the map's own origin, documented v1 default.
    assert pose["orientation"]["x"] == 0.0 and pose["orientation"]["y"] == 0.0
    assert pose["orientation"]["z"] == pytest.approx(0.0)
    assert pose["orientation"]["w"] == pytest.approx(1.0)


def test_maps_load_honours_an_explicit_initial_pose(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", _ok_admin_call(calls))
    r = client.post("/api/navigation/maps/load",
                    json={"filename": "lab.yaml", "x": 1.5, "y": -2.0,
                          "yaw": math.pi / 2})
    assert r.status_code == 200 and r.json()["ok"] is True
    pose = json.loads(calls[0][1])["initial_pose"]
    assert pose["position"] == {"x": 1.5, "y": -2.0, "z": 0.0}
    assert pose["orientation"]["z"] == pytest.approx(math.sin(math.pi / 4))
    assert pose["orientation"]["w"] == pytest.approx(math.cos(math.pi / 4))


# I5: Python's json decoder accepts NaN/Infinity literals; a non-finite goal
# would otherwise be repr()'d straight into the ros2 action send_goal YAML.
@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity"])
@pytest.mark.parametrize("field", ["x", "y", "yaw"])
def test_goal_rejects_non_finite_coordinates(monkeypatch, field, literal):
    dispatched = []
    monkeypatch.setattr("api.navigation_api._start_managed_goal",
                        lambda *a: dispatched.append(a))
    nav2_mode._active = True
    with navigation_api._control_lock:
        navigation_api._control_cache = {"ready": True, "fsm_id": 500,
                                         "owner": "ai", "fault": ""}
        navigation_api._control_ts = time.monotonic()
    body = {"x": "1.0", "y": "2.0", "yaw": "0.0", "frame_id": '"map"'}
    body[field] = literal
    raw = ('{"x": %s, "y": %s, "yaw": %s, "frame_id": %s}'
           % (body["x"], body["y"], body["yaw"], body["frame_id"]))
    r = client.post("/api/navigation/goal", content=raw,
                    headers={"Content-Type": "application/json"})
    # Malformed body → FastAPI's default 4xx (module HTTP-semantics rule R1).
    assert 400 <= r.status_code < 500, r.text
    time.sleep(0.05)
    assert dispatched == []


def test_goal_still_accepts_ordinary_finite_coordinates(monkeypatch):
    got = []
    monkeypatch.setattr("api.navigation_api._start_managed_goal",
                        lambda *a: got.append(a) or {"ok": True, "queued": True})
    nav2_mode._active = True
    with navigation_api._control_lock:
        navigation_api._control_cache = {"ready": True, "fsm_id": 500,
                                         "owner": "ai", "fault": "", "bridge_state": "ready"}
        navigation_api._control_ts = time.monotonic()
    r = client.post("/api/navigation/goal",
                    json={"x": -3.5, "y": 0.0, "yaw": 3.14, "frame_id": "map"})
    assert r.status_code == 200 and r.json()["ok"] is True
    deadline = time.time() + 2.0
    while not got and time.time() < deadline:
        time.sleep(0.01)
    assert got == [(-3.5, 0.0, 3.14)]
