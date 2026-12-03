import threading
import time
from types import SimpleNamespace

import pytest

from drivers import joint_control as jc, managed_motion as mm, script_runner


@pytest.fixture
def grasp_driver(monkeypatch):
    events = []
    def move(*args, **kwargs):
        events.append("pose")
        return True
    monkeypatch.setattr(jc, "_ArmJointController", object)
    monkeypatch.setattr(jc, "_ctrl", SimpleNamespace(go_pose=move))
    monkeypatch.setattr(jc, "_engaged", True)
    monkeypatch.setattr(jc, "_busy", False)
    monkeypatch.setattr(jc, "_last_op", None)
    monkeypatch.setattr(jc, "_last_result", None)
    monkeypatch.setattr(jc, "_pose_abort", None)
    monkeypatch.setattr(jc, "_ramp_abort", {})
    monkeypatch.setattr(jc, "_payload_navigation", {"state": "unchanged", "profile": None, "error": None})
    monkeypatch.setattr(jc, "_fsm_gate", lambda: (True, 500, ""))
    monkeypatch.setattr(jc, "_import_pose_store", lambda: lambda: SimpleNamespace(
        get_pose_qmap=lambda name: {15: .2}))
    def cancel():
        events.append("cancel")
        return {"ok": True}
    monkeypatch.setattr(mm, "cancel_nav_goal", cancel)
    return events


def finished():
    deadline = time.monotonic() + 2
    while jc._busy and time.monotonic() < deadline:
        time.sleep(.005)
    assert not jc._busy
    return jc._last_result


def test_box_pose_updates_payload_after_arm_completion(grasp_driver, monkeypatch):
    def footprint(profile, **kwargs):
        assert grasp_driver == ["cancel", "pose"]
        assert profile == "carrying" and kwargs["refresh_costmaps"] is True
        assert jc.payload_navigation_state()["state"] == "pending"
        grasp_driver.append("carrying")
        return {"ok": True}
    monkeypatch.setattr(mm, "set_footprint_profile", footprint)
    assert jc.goto_pose("box_grasp_pose")["ok"]
    assert finished()["ok"]
    assert grasp_driver == ["cancel", "pose", "carrying"]
    assert jc.payload_navigation_state() == {"state": "ready", "profile": "carrying", "error": None}


def test_goal_is_blocked_until_payload_map_is_ready(grasp_driver, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    def footprint(*args, **kwargs):
        entered.set()
        release.wait(2)
        return {"ok": True}
    monkeypatch.setattr(mm, "set_footprint_profile", footprint)
    monkeypatch.setattr(mm.subprocess, "Popen", lambda *a, **k: pytest.fail("navigation must not start"))
    assert jc.goto_pose("box_grasp_pose")["ok"]
    assert entered.wait(1)
    try:
        assert mm.run_nav_goal(0, 0, 0, 5)["error_code"] == "payload_navigation_not_ready"
        # Also cover a goal which passed the first gate before the grasp began.
        assert mm._run([], None, 5, kind="nav_goal")["error_code"] == "payload_navigation_not_ready"
    finally:
        release.set()
        finished()


def test_costmap_failure_is_visible_and_blocks_goals(grasp_driver, monkeypatch):
    monkeypatch.setattr(mm, "set_footprint_profile", lambda *a, **k: {"ok": False, "error": "map unavailable"})
    assert jc.goto_pose("box_grasp_pose")["ok"]
    result = finished()
    assert not result["ok"] and result["pose_completed"]
    assert "map unavailable" in result["error"]
    assert jc.payload_navigation_state()["state"] == "failed"
    assert not mm.run_nav_goal(0, 0, 0, 5)["ok"]
    jc.acknowledge_payload_profile("robot")  # explicit operator recovery
    assert jc.payload_navigation_state()["state"] == "ready"


def test_aborted_pose_does_not_apply_payload_profile(grasp_driver, monkeypatch):
    monkeypatch.setattr(jc._ctrl, "go_pose", lambda *a, **k: False)
    monkeypatch.setattr(mm, "set_footprint_profile", lambda *a, **k: pytest.fail("aborted grasp"))
    assert jc.goto_pose("box_grasp_pose")["ok"]
    assert not finished()["ok"]
    assert jc.payload_navigation_state()["state"] == "failed"


def test_failed_navigation_cancel_does_not_move_arms(grasp_driver, monkeypatch):
    monkeypatch.setattr(mm, "cancel_nav_goal", lambda: {"ok": False, "error": "still moving"})
    assert jc.goto_pose("box_grasp_pose")["ok"]
    assert not finished()["ok"]
    assert not grasp_driver


def test_another_pose_keeps_carrying_profile(grasp_driver, monkeypatch):
    jc._payload_navigation.update(state="ready", profile="carrying")
    monkeypatch.setattr(mm, "set_footprint_profile", lambda *a, **k: pytest.fail("do not infer unloading"))
    assert jc.goto_pose("safe_ready_pose")["ok"]
    assert finished()["ok"]
    assert jc.payload_navigation_state()["profile"] == "carrying"


def test_script_pose_uses_same_automatic_payload_transition(grasp_driver, monkeypatch):
    monkeypatch.setattr(mm, "set_footprint_profile", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(jc, "status", lambda: {"busy": jc._busy, "last_result": jc._last_result})
    monkeypatch.setattr(script_runner, "_stopped", lambda: False)
    result = script_runner._run_arm_joints({"action": "goto_pose", "poseName": "box_grasp_pose", "settleS": 0})
    assert result["ok"]
    assert jc.payload_navigation_state()["profile"] == "carrying"


def test_refresh_flag_is_passed_to_bounded_helper(grasp_driver, monkeypatch):
    calls = []
    monkeypatch.setattr(mm, "_run", lambda argv, *a, **k: calls.append(argv) or {"ok": True})
    assert mm.set_footprint_profile("carrying", refresh_costmaps=True)["ok"]
    assert calls[0][-1] == "--refresh-costmaps"


def test_confirm_unloaded_restores_robot_without_arm_movement(grasp_driver, monkeypatch):
    jc._payload_navigation.update(state="ready", profile="carrying")
    def footprint(profile, **kwargs):
        assert profile == "robot" and kwargs["refresh_costmaps"]
        assert jc._busy and jc.payload_navigation_state()["state"] == "pending"
        grasp_driver.append("robot")
        return {"ok": True}
    monkeypatch.setattr(mm, "set_footprint_profile", footprint)
    result = jc.confirm_box_unloaded()
    assert result["ok"]
    assert grasp_driver == ["cancel", "robot"]
    assert not jc._busy and jc._engaged  # no SDK release or arm pose command
    assert jc.payload_navigation_state() == {"state": "ready", "profile": "robot", "error": None}


def test_confirm_unloaded_failure_keeps_payload_and_blocks_goals(grasp_driver, monkeypatch):
    jc._payload_navigation.update(state="ready", profile="carrying")
    monkeypatch.setattr(mm, "set_footprint_profile", lambda *a, **k: {"ok": False, "error": "map unavailable"})
    assert not jc.confirm_box_unloaded()["ok"]
    assert jc.payload_navigation_state()["profile"] == "carrying"
    assert jc.payload_navigation_state()["state"] == "failed"
    assert not jc._busy
    assert not mm.run_nav_goal(0, 0, 0, 1)["ok"]


def test_confirm_unloaded_rejects_active_arm_transition(grasp_driver, monkeypatch):
    jc._busy = True
    monkeypatch.setattr(mm, "set_footprint_profile", lambda *a, **k: pytest.fail("busy"))
    assert not jc.confirm_box_unloaded()["ok"]
    assert not grasp_driver


def test_unloaded_api_exposes_explicit_operator_action(monkeypatch):
    import json
    from api import joint_control_api
    monkeypatch.setattr(jc, "confirm_box_unloaded", lambda: {"ok": True, "profile": "robot"})
    result = joint_control_api.api_joints_payload_unloaded()
    assert json.loads(result.body) == {"ok": True, "profile": "robot"}
