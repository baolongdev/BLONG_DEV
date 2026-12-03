import math
import time

import pytest

from drivers import script_runner


@pytest.fixture(autouse=True)
def _mock_nav2_inflation_boundary(monkeypatch):
    """Unit tests must not invoke the live ROS parameter CLI."""
    monkeypatch.setattr(
        script_runner.managed_motion,
        "set_nav2_inflation_radius",
        lambda *_args, **_kwargs: {"ok": True},
    )


def _node(node_id, block_type):
    return {"id": node_id, "data": {"blockType": block_type, "params": {}}}


def _wait_done():
    deadline = time.monotonic() + 1.0
    while script_runner.status()["running"] and time.monotonic() < deadline:
        time.sleep(0.01)
    return script_runner.status()


def test_validate_graph_accepts_compiled_stack():
    graph = {
        "nodes": [_node("start", "start"), _node("wait-1", "wait"), _node("stop-1", "stop")],
        "edges": [
            {"source": "start", "target": "wait-1"},
            {"source": "wait-1", "target": "stop-1"},
        ],
    }
    assert script_runner._validate_graph(graph) == {"ok": True}


def test_validate_graph_rejects_duplicate_and_unreachable_nodes():
    duplicate = {
        "nodes": [_node("start", "start"), _node("start", "wait")],
        "edges": [],
    }
    assert script_runner._validate_graph(duplicate)["error_code"] == "duplicate_node"

    unreachable = {
        "nodes": [_node("start", "start"), _node("wait-1", "wait"), _node("orphan", "stop")],
        "edges": [{"source": "start", "target": "wait-1"}],
    }
    assert script_runner._validate_graph(unreachable)["error_code"] == "unreachable_node"


def test_validate_graph_requires_arm_engage_to_be_released():
    engage = _node("engage", "armJoints")
    engage["data"]["params"] = {"action": "engage"}
    release = _node("release", "armJoints")
    release["data"]["params"] = {"action": "release"}
    base = {"nodes": [_node("start", "start"), engage],
            "edges": [{"source": "start", "target": "engage"}]}
    assert script_runner._validate_graph(base)["error_code"] == "arm_release_required"
    closed = {"nodes": [_node("start", "start"), engage, release],
              "edges": [{"source": "start", "target": "engage"},
                        {"source": "engage", "target": "release"}]}
    assert script_runner._validate_graph(closed) == {"ok": True}


def test_validate_graph_allows_motion_while_holding_box():
    engage = _node("engage", "armJoints")
    engage["data"]["params"] = {"action": "engage"}
    grasp = _node("grasp", "armJoints")
    grasp["data"]["params"] = {"action": "goto_pose", "poseName": "box_grasp_pose"}
    move = _node("move", "goto")
    release = _node("release", "armJoints")
    release["data"]["params"] = {"action": "release"}
    graph = {"nodes": [_node("start", "start"), engage, grasp, move, release],
             "edges": [{"source": "start", "target": "engage"},
                       {"source": "engage", "target": "grasp"},
                       {"source": "grasp", "target": "move"},
                       {"source": "move", "target": "release"}]}
    # Carrying intentionally keeps arm SDK engaged during navigation. The
    # grasp worker now prepares the payload footprint before this move.
    assert script_runner._validate_graph(graph) == {"ok": True}


def test_validate_graph_rejects_cycles_and_ambiguous_outputs():
    cycle = {
        "nodes": [_node("start", "start"), _node("a", "wait"), _node("b", "wait")],
        "edges": [
            {"source": "start", "target": "a"},
            {"source": "a", "target": "b"},
            {"source": "b", "target": "a"},
        ],
    }
    assert script_runner._validate_graph(cycle)["error_code"] == "graph_cycle"

    ambiguous = {
        "nodes": [_node("start", "start"), _node("a", "wait"), _node("b", "stop")],
        "edges": [
            {"source": "start", "target": "a"},
            {"source": "start", "target": "b"},
        ],
    }
    assert script_runner._validate_graph(ambiguous)["error_code"] == "invalid_edge"


def test_camera_block_never_reports_fake_power_success():
    result = script_runner._run_camera({"action": "on"})
    assert result["ok"] is False
    assert result["error_code"] == "camera_control_unsupported"


def test_livox_processing_block_toggles_the_driver_flag():
    from drivers import livox_ros2
    original = livox_ros2.get_processing_enabled()
    try:
        result_on = script_runner._run_livox_processing({"action": "on"})
        assert result_on == {"ok": True}
        assert livox_ros2.get_processing_enabled() is True

        result_off = script_runner._run_livox_processing({"action": "off"})
        assert result_off == {"ok": True}
        assert livox_ros2.get_processing_enabled() is False
    finally:
        livox_ros2.set_processing_enabled(original)


def test_livox_processing_block_rejects_unknown_action():
    result = script_runner._run_livox_processing({"action": "fast"})
    assert result["ok"] is False
    assert result["error_code"] == "invalid_livox_processing_action"


def test_footprint_block_accepts_only_named_profiles(monkeypatch):
    calls = []
    monkeypatch.setattr(
        script_runner.managed_motion,
        "set_footprint_profile",
        lambda profile, stop, inflation_radius=None, cost_scaling_factor=None, cost_weight=None, critical_cost=None: calls.append(
            (profile, stop, inflation_radius)) or {"ok": True},
    )
    assert script_runner._run_footprint_profile({"profile": "carrying"}) == {"ok": True}
    assert calls[-1][:2] == ("carrying", script_runner._stop_event)
    assert calls[-1][2] is None
    rejected = script_runner._run_footprint_profile({"profile": "anything"})
    assert rejected["error_code"] == "invalid_footprint_profile"


def test_footprint_block_passes_through_valid_inflation_radius(monkeypatch):
    calls = []
    monkeypatch.setattr(
        script_runner.managed_motion,
        "set_footprint_profile",
        lambda profile, stop, inflation_radius=None, cost_scaling_factor=None, cost_weight=None, critical_cost=None: calls.append(
            (profile, inflation_radius)) or {"ok": True},
    )
    result = script_runner._run_footprint_profile(
        {"profile": "robot", "inflationRadius": 0.15})
    assert result == {"ok": True}
    assert calls[-1] == ("robot", 0.15)


def test_footprint_block_treats_blank_inflation_radius_as_unset(monkeypatch):
    """The UI's NumberField sends Number.NaN for a blank field, not 0 or
    None — that must mean "keep the current inflation_radius", not "set it
    to NaN/0"."""
    calls = []
    monkeypatch.setattr(
        script_runner.managed_motion,
        "set_footprint_profile",
        lambda profile, stop, inflation_radius=None, cost_scaling_factor=None, cost_weight=None, critical_cost=None: calls.append(
            (profile, inflation_radius)) or {"ok": True},
    )
    result = script_runner._run_footprint_profile(
        {"profile": "robot", "inflationRadius": float("nan")})
    assert result == {"ok": True}
    assert calls[-1] == ("robot", None)


def test_footprint_block_passes_through_valid_cost_scaling_factor(monkeypatch):
    calls = []
    monkeypatch.setattr(
        script_runner.managed_motion,
        "set_footprint_profile",
        lambda profile, stop, inflation_radius=None, cost_scaling_factor=None, cost_weight=None, critical_cost=None: calls.append(
            (profile, inflation_radius, cost_scaling_factor)) or {"ok": True},
    )
    result = script_runner._run_footprint_profile(
        {"profile": "robot", "costScalingFactor": 8.0})
    assert result == {"ok": True}
    assert calls[-1] == ("robot", None, 8.0)


def test_footprint_block_treats_blank_cost_scaling_factor_as_unset(monkeypatch):
    calls = []
    monkeypatch.setattr(
        script_runner.managed_motion,
        "set_footprint_profile",
        lambda profile, stop, inflation_radius=None, cost_scaling_factor=None, cost_weight=None, critical_cost=None: calls.append(
            (profile, inflation_radius, cost_scaling_factor)) or {"ok": True},
    )
    result = script_runner._run_footprint_profile(
        {"profile": "robot", "costScalingFactor": float("nan")})
    assert result == {"ok": True}
    assert calls[-1] == ("robot", None, None)


def test_footprint_block_passes_through_cost_weight_and_critical_cost(monkeypatch):
    calls = []
    monkeypatch.setattr(
        script_runner.managed_motion,
        "set_footprint_profile",
        lambda profile, stop, inflation_radius=None, cost_scaling_factor=None, cost_weight=None, critical_cost=None: calls.append(
            (profile, cost_weight, critical_cost)) or {"ok": True},
    )
    result = script_runner._run_footprint_profile(
        {"profile": "robot", "costWeight": 10.0, "criticalCost": 500.0})
    assert result == {"ok": True}
    assert calls[-1] == ("robot", 10.0, 500.0)

    # Ô trống (NaN) cũng phải coi là "không đổi", giống inflationRadius/costScalingFactor.
    result_blank = script_runner._run_footprint_profile(
        {"profile": "robot", "costWeight": float("nan"), "criticalCost": float("nan")})
    assert result_blank == {"ok": True}
    assert calls[-1] == ("robot", None, None)


def test_alignment_does_not_touch_nav2_inflation_on_success(monkeypatch):
    monkeypatch.setattr(
        script_runner.managed_motion, "set_nav2_inflation_radius",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("box alignment must not touch Nav2")),
    )
    monkeypatch.setattr(
        script_runner.managed_motion, "run_alignment",
        lambda *_args, **_kwargs: {"ok": True, "final_state": "ALIGNED"},
    )
    result = script_runner._run_align_box({})
    assert result["ok"] is True


def test_alignment_announces_slow_phases_once(monkeypatch):
    spoken = []
    monkeypatch.setattr(script_runner.audio_events, "emit", spoken.append)
    monkeypatch.setattr(
        script_runner.managed_motion, "set_nav2_inflation_radius",
        lambda *_args, **_kwargs: {"ok": True},
    )

    def fake_alignment(_distance, _stop, event_callback=None, **_kwargs):
        for state in (
            "ACQUIRE", "GOAL_1", "GOAL_1", "VERIFY_LATERAL_REVERSAL",
            "SETTLE", "ALIGNED",
        ):
            event_callback({"event": "feedback", "state": state})
        return {"ok": True, "final_state": "ALIGNED"}

    monkeypatch.setattr(script_runner.managed_motion, "run_alignment", fake_alignment)
    assert script_runner._run_align_box({})["ok"] is True
    assert spoken == [
        "alignmentMeasuring",
        "alignmentAdjusting",
        "alignmentRecalculating",
        "alignmentVerifying",
    ]


def test_alignment_does_not_touch_nav2_inflation_after_failure(monkeypatch):
    monkeypatch.setattr(
        script_runner.managed_motion, "set_nav2_inflation_radius",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("box alignment must not touch Nav2")),
    )
    monkeypatch.setattr(
        script_runner.managed_motion, "run_alignment",
        lambda *_args, **_kwargs: {"ok": False, "error_code": "alignment_failed",
                                   "error": "could not converge"},
    )
    result = script_runner._run_align_box({})
    assert result["ok"] is False
    assert result["error"] == "could not converge"


def test_detection_block_waits_for_matching_service_ack(monkeypatch):
    monkeypatch.setattr(
        script_runner.foundationpose_dds,
        "send_command",
        lambda action: {"ok": True, "command_id": f"command-{action}"},
    )
    seen = []
    audio_events = []

    def wait(command_id, timeout_s, stop_event):
        seen.append((command_id, timeout_s, stop_event))
        return {"ok": True, "status": {"last_command_id": command_id}}

    monkeypatch.setattr(script_runner.foundationpose_dds, "wait_for_command_ack", wait)
    monkeypatch.setattr(script_runner.audio_events, "emit", audio_events.append)
    result = script_runner._run_detection({"action": "start"})
    assert result == {"ok": True}
    assert seen[0][0] == "command-start"
    assert audio_events == ["detectionStarted"]


def test_detection_stop_does_not_announce_a_new_detection(monkeypatch):
    monkeypatch.setattr(
        script_runner.foundationpose_dds,
        "send_command",
        lambda action: {"ok": True, "command_id": f"command-{action}"},
    )
    monkeypatch.setattr(
        script_runner.foundationpose_dds,
        "wait_for_command_ack",
        lambda *_args: {"ok": True},
    )
    audio_events = []
    monkeypatch.setattr(script_runner.audio_events, "emit", audio_events.append)

    assert script_runner._run_detection({"action": "stop"}) == {"ok": True}
    assert audio_events == []


def test_goto_restores_navigation_audio_lifecycle(monkeypatch):
    audio_events = []
    monkeypatch.setattr(script_runner.audio_events, "emit", audio_events.append)

    def run_nav_goal(x, y, yaw, timeout, stop_event, event_callback=None):
        event_callback({"event": "accepted"})
        event_callback({"event": "feedback", "distance_remaining": 0.5})
        event_callback({"event": "result", "success": True, "status": 4})
        return {"ok": True}

    monkeypatch.setattr(script_runner.managed_motion, "run_nav_goal", run_nav_goal)

    assert script_runner._run_goto({"x": 1, "y": 2, "yaw": 90}) == {"ok": True}
    assert audio_events == [
        "planningRoute",
        "navigationStarted",
        "destinationReached",
    ]


def test_goto_failure_never_announces_destination(monkeypatch):
    audio_events = []
    monkeypatch.setattr(script_runner.audio_events, "emit", audio_events.append)

    def run_nav_goal(x, y, yaw, timeout, stop_event, event_callback=None):
        event_callback({"event": "accepted"})
        return {"ok": False, "error_code": "motion_failed", "error": "aborted"}

    monkeypatch.setattr(script_runner.managed_motion, "run_nav_goal", run_nav_goal)

    result = script_runner._run_goto({"x": 1, "y": 2, "yaw": 0})
    assert result["ok"] is False
    assert audio_events == ["planningRoute", "navigationStarted"]


def test_gesture_propagates_async_driver_failure(monkeypatch):
    monkeypatch.setattr(script_runner.arm, "request_execute", lambda _name: {"ok": True})
    monkeypatch.setattr(
        script_runner.arm,
        "status",
        lambda: {"ok": True, "busy": False, "last_result": {"ok": False, "error": "motor fault"}},
    )
    monkeypatch.setattr(script_runner, "_sleep_cancellable", lambda _seconds: None)
    result = script_runner._run_gesture({"name": "wave"})
    assert result["ok"] is False
    assert result["error_code"] == "gesture_failed"
    assert result["error"] == "motor fault"


def test_repeat_executes_its_nested_body_exactly_n_times(monkeypatch):
    calls = []
    monkeypatch.setitem(script_runner._BLOCK_RUNNERS, "wait", lambda params: calls.append(params) or {"ok": True})
    monkeypatch.setattr(script_runner.audio_events, "emit", lambda _event: None)
    graph = {
        "nodes": [
            _node("start", "start"),
            {"id": "repeat", "data": {"blockType": "repeat", "params": {"times": 3}}},
            {"id": "body", "data": {"blockType": "wait", "params": {"seconds": 0}}},
            _node("stop", "stop"),
        ],
        "edges": [
            {"source": "start", "target": "repeat"},
            {"source": "repeat", "sourceHandle": "body", "target": "body"},
            {"source": "body", "target": "repeat"},
            {"source": "repeat", "sourceHandle": "done", "target": "stop"},
        ],
    }
    assert script_runner.start(graph) == {"ok": True}
    assert _wait_done()["error_code"] is None
    assert len(calls) == 3


def test_while_uses_variables_and_stops_when_condition_becomes_false(monkeypatch):
    monkeypatch.setattr(script_runner.audio_events, "emit", lambda _event: None)
    graph = {
        "nodes": [
            _node("start", "start"),
            {"id": "set", "data": {"blockType": "setVariable", "params": {"name": "counter", "value": 0}}},
            {"id": "while", "data": {"blockType": "while", "params": {
                "conditionType": "variable_compare",
                "conditionParams": {"name": "counter", "operator": "lt", "value": 3},
                "maxIterations": 10,
            }}},
            {"id": "change", "data": {"blockType": "changeVariable", "params": {"name": "counter", "delta": 1}}},
            _node("stop", "stop"),
        ],
        "edges": [
            {"source": "start", "target": "set"},
            {"source": "set", "target": "while"},
            {"source": "while", "sourceHandle": "body", "target": "change"},
            {"source": "change", "target": "while"},
            {"source": "while", "sourceHandle": "done", "target": "stop"},
        ],
    }
    assert script_runner.start(graph) == {"ok": True}
    status = _wait_done()
    assert status["running"] is False
    assert status["error_code"] is None


def test_while_fails_at_configured_safety_limit(monkeypatch):
    monkeypatch.setattr(script_runner.audio_events, "emit", lambda _event: None)
    graph = {
        "nodes": [
            _node("start", "start"),
            {"id": "while", "data": {"blockType": "while", "params": {
                "conditionType": "always_true", "conditionParams": {}, "maxIterations": 2,
            }}},
        ],
        "edges": [
            {"source": "start", "target": "while"},
            {"source": "while", "sourceHandle": "body", "target": "while"},
        ],
    }
    assert script_runner.start(graph) == {"ok": True}
    status = _wait_done()
    assert status["error_code"] == "loop_limit_exceeded"
    assert status["error_params"] == {"count": 2}


def test_align_box_feedback_updates_live_progress_with_left_right_side(monkeypatch):
    """_run_align_box wires managed_motion's event_callback so the dashboard
    can show which side the box is off-center on. Per _on_align_event's
    comment — ĐÃ KIỂM CHỨNG bằng quan sát thực tế sống trên robot (không phải
    suy đoán từ đọc code): lateral_error_m > 0 means the box is off toward
    the robot's RIGHT (the initial from-code guess of "left" was backwards
    and was corrected earlier this session)."""
    captured = {}

    def fake_run_alignment(distance, stop_event, event_callback=None, **kwargs):
        captured["distance"] = distance
        event_callback({
            "event": "feedback", "state": "APPROACH", "face": "front",
            "distance_error_m": 0.10, "lateral_error_m": 0.08, "yaw_error_deg": 0.6,
        })
        assert script_runner.status()["align_progress"]["side"] == "right"
        assert script_runner.status()["align_progress"]["yaw_error_deg"] == 0.6
        event_callback({
            "event": "feedback", "state": "APPROACH", "face": "front",
            "distance_error_m": 0.05, "lateral_error_m": -0.06, "yaw_error_deg": 0.0,
        })
        assert script_runner.status()["align_progress"]["side"] == "left"
        return {"ok": True}

    monkeypatch.setattr(script_runner.managed_motion, "run_alignment", fake_run_alignment)
    result = script_runner._run_align_box({"distance": 0.35, "maxDuration": 20})
    assert result == {"ok": True}
    assert captured["distance"] == 0.30
    # Final feedback ("left") stays visible after the step returns — only
    # the NEXT align attempt clears it, so the UI can still show the end state.
    assert script_runner.status()["align_progress"]["side"] == "left"


def test_align_box_progress_within_deadband_reports_center(monkeypatch):
    def fake_run_alignment(distance, stop_event, event_callback=None, **kwargs):
        event_callback({
            "event": "feedback", "state": "SETTLE", "face": "front",
            "distance_error_m": 0.01, "lateral_error_m": 0.005, "yaw_error_deg": 0.0,
        })
        return {"ok": True}

    monkeypatch.setattr(script_runner.managed_motion, "run_alignment", fake_run_alignment)
    script_runner._run_align_box({"distance": 0.35})
    assert script_runner.status()["align_progress"]["side"] == "center"


def test_align_box_no_geometry_yet_does_not_report_center(monkeypatch):
    """Regression: box_alignment.py's measure() emits state=ACQUIRE with every
    error field None whenever FoundationPose has never seen the box yet (or
    just lost it) — no geometry exists at all. side defaulted to "center" in
    this case, so the UI showed a green "Centered" label right next to
    "Measuring box position…" with literally no measurement behind it.
    Observed live. side must be None (not "center") when there is no
    geometry, so the UI can show a distinct "searching" state instead."""
    def fake_run_alignment(distance, stop_event, event_callback=None, **kwargs):
        event_callback({
            "event": "feedback", "state": "ACQUIRE", "face": None,
            "distance_error_m": None, "lateral_error_m": None, "yaw_error_deg": None,
        })
        assert script_runner.status()["align_progress"]["side"] is None
        return {"ok": True}

    monkeypatch.setattr(script_runner.managed_motion, "run_alignment", fake_run_alignment)
    script_runner._run_align_box({"distance": 0.35})


def test_align_box_progress_within_deadband_but_unconfirmed_state_does_not_report_center(monkeypatch):
    """Regression: box_alignment.measure() emits a feedback event per single
    FoundationPose sample (for UI responsiveness) LONG before the 5-sample
    quorum + settle window that actually decides the robot is aligned — a
    single noisy sample landing inside the lateral deadband must not flash
    "center" while the real decision (state SETTLE/ALIGNED/STOPPING_ALIGNED)
    hasn't confirmed it yet. Observed live: UI showed "Centered" while the
    box was still visibly off to one side."""
    def fake_run_alignment(distance, stop_event, event_callback=None, **kwargs):
        event_callback({
            "event": "feedback", "state": "ACQUIRE", "face": "front",
            "distance_error_m": 0.01, "lateral_error_m": 0.01, "yaw_error_deg": 0.0,
        })
        assert script_runner.status()["align_progress"]["side"] == "right"
        event_callback({
            "event": "feedback", "state": "GOAL_1", "face": "front",
            "distance_error_m": 0.01, "lateral_error_m": -0.01, "yaw_error_deg": 0.0,
        })
        assert script_runner.status()["align_progress"]["side"] == "left"
        # Same tiny lateral value, but now in a confirmed state — THIS is
        # when "center" should actually appear.
        event_callback({
            "event": "feedback", "state": "SETTLE", "face": "front",
            "distance_error_m": 0.01, "lateral_error_m": 0.01, "yaw_error_deg": 0.0,
        })
        assert script_runner.status()["align_progress"]["side"] == "center"
        return {"ok": True}

    monkeypatch.setattr(script_runner.managed_motion, "run_alignment", fake_run_alignment)
    script_runner._run_align_box({"distance": 0.35})


def test_align_box_progress_resets_on_next_attempt(monkeypatch):
    def fake_run_alignment(distance, stop_event, event_callback=None, **kwargs):
        event_callback({
            "event": "feedback", "state": "APPROACH", "face": "front",
            "distance_error_m": 0.1, "lateral_error_m": 0.08, "yaw_error_deg": 0.0,
        })
        return {"ok": True}

    monkeypatch.setattr(script_runner.managed_motion, "run_alignment", fake_run_alignment)
    script_runner._run_align_box({"distance": 0.35})
    assert script_runner.status()["align_progress"] is not None

    def fake_run_alignment_no_feedback(distance, stop_event, event_callback=None, **kwargs):
        return {"ok": False, "error": "no face points toward robot"}

    monkeypatch.setattr(script_runner.managed_motion, "run_alignment", fake_run_alignment_no_feedback)
    script_runner._run_align_box({"distance": 0.35})
    assert script_runner.status()["align_progress"] is None


def test_align_box_ignores_non_feedback_events(monkeypatch):
    def fake_run_alignment(distance, stop_event, event_callback=None, **kwargs):
        event_callback({"event": "accepted"})
        event_callback({"event": "result", "success": True})
        return {"ok": True}

    monkeypatch.setattr(script_runner.managed_motion, "run_alignment", fake_run_alignment)
    script_runner._run_align_box({"distance": 0.35})
    assert script_runner.status()["align_progress"] is None


def test_align_box_numeric_params_still_respected_and_clamped(monkeypatch):
    captured = {}

    def fake_run_alignment(distance, stop_event, event_callback=None, **kwargs):
        captured["distance"] = distance
        return {"ok": True}

    monkeypatch.setattr(script_runner.managed_motion, "run_alignment", fake_run_alignment)
    script_runner._run_align_box({"distance": 0.05})
    assert captured["distance"] == 0.30


def test_align_box_distance_floor_matches_safe_nav2_clearance(monkeypatch):
    captured = {}

    def fake_run_alignment(distance, stop_event, event_callback=None, **kwargs):
        captured["distance"] = distance
        return {"ok": True}

    monkeypatch.setattr(script_runner.managed_motion, "run_alignment", fake_run_alignment)
    script_runner._run_align_box({"distance": 0.2})
    assert captured["distance"] == 0.30


def test_align_box_migrates_old_distance_and_tolerance_defaults(monkeypatch):
    captured = {}

    def fake_run_alignment(distance, stop_event, event_callback=None, **kwargs):
        captured["distance"] = distance
        captured.update(kwargs)
        return {"ok": True}

    monkeypatch.setattr(script_runner.managed_motion, "run_alignment", fake_run_alignment)
    script_runner._run_align_box({"distance": 0.35, "distanceTolerance": 0.05})
    assert captured["distance"] == 0.30
    assert captured["distance_tolerance"] == 0.03


def test_align_box_accepts_yaw_tolerance_in_degrees_and_migrates_legacy_rad(monkeypatch):
    captured = []

    def fake_run_alignment(distance, stop_event, event_callback=None, **kwargs):
        captured.append(kwargs["yaw_tolerance"])
        return {"ok": True}

    monkeypatch.setattr(script_runner.managed_motion, "run_alignment", fake_run_alignment)

    script_runner._run_align_box({"yawToleranceDeg": 5.0})
    script_runner._run_align_box({"yawTolerance": 0.052})

    assert captured[0] == pytest.approx(math.radians(5.0))
    assert captured[1] == pytest.approx(0.052)


@pytest.mark.parametrize("fail", [False, True])
def test_vacuum_blocks_execute_in_sequence_and_stop_on_failure(monkeypatch, fail):
    from drivers.extended_vacuum_hand import client
    calls = []

    def command(enabled):
        calls.append(enabled)
        if fail and enabled:
            return {"ok": False, "error": "Tasmota unreachable"}
        return {"ok": True, "connected": True, "system": "ON" if enabled else "OFF"}

    monkeypatch.setattr(client, "set_system", command)
    monkeypatch.setattr(script_runner, "_BLOCK_RUNNERS", {
        **script_runner._BLOCK_RUNNERS,
        "gesture": lambda _p: calls.append("gesture") or {"ok": True},
    })
    graph = {
        "nodes": [_node("start", "start"), _node("on", "vacuumSystemOn"),
                  _node("hand", "gesture"), _node("off", "vacuumSystemOff"), _node("end", "stop")],
        "edges": [{"source": a, "target": b} for a, b in
                  [("start", "on"), ("on", "hand"), ("hand", "off"), ("off", "end")]],
    }
    assert script_runner.start(graph)["ok"]
    result = _wait_done()
    assert calls == ([True] if fail else [True, "gesture", False])
    if fail:
        assert result["error_code"] == "vacuum_command_failed"
        assert "Tasmota unreachable" in result["error"]
