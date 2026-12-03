"""box_alignment.py's pure math — cross-validated against the ORIGINAL C++
test vectors in ~/unitreeg1_ws/src/g1_box_alignment/test/test_alignment_core.cpp
(2026-08-26 port — see drivers/box_alignment.py's module docstring for why).
Same test names/values as the C++ suite where the underlying math is
identical, so a port regression shows up as a mismatch against the
already-proven-correct original, not just against itself.

2026-08-29 (same day, after a live run diverged instead of converging — see
box_alignment.py's module docstring): orchestration tests below mock
drivers.managed_motion.run_nav_goal again — box_alignment.py sends one
NavigateToPose goal per correction (frame base_footprint), not vx/vy/omega
directly.
"""

import math
import threading

import numpy as np
import pytest

from drivers import box_alignment as ba
from drivers import managed_motion as mm


@pytest.fixture(autouse=True)
def _stub_nav_goal(monkeypatch):
    """Unit tests never send a live Nav2 goal by default."""
    monkeypatch.setattr(ba, "_POST_GOAL_REMEASURE_DELAY_S", 0.0)
    monkeypatch.setattr(mm, "run_nav_goal", lambda *_a, **_k: {"ok": True})
    monkeypatch.setattr(
        ba.nav2_dds,
        "get_robot_pose",
        lambda: {"frame_id": "map", "x": 0.0, "y": 0.0,
                 "yaw": 0.0, "stale": False},
    )


def _pose(x, y, yaw=0.0):
    """Same helper as the C++ test file's pose(x, y, yaw) — a 4x4 transform
    with translation (x, y, 0.5) and rotation Rz(yaw)."""
    t = np.eye(4)
    t[:3, :3] = ba._rpy_matrix(0.0, 0.0, yaw)
    t[:3, 3] = [x, y, 0.5]
    return t


def _config(**overrides):
    cfg = ba.GeometryConfig(target_center_distance=0.35, minimum_center_distance=0.35)
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


def _zero_geometry(**overrides):
    geometry = {
        "face": "-X", "object_distance": 0.0, "distance_error": 0.0,
        "target_translation": np.array([0.0, 0.0]), "lateral_error": 0.0,
        "yaw_error": 0.0,
    }
    geometry.update(overrides)
    return geometry


def test_pose_horizontal_bbox_clipping_guard():
    assert ba._pose_horizontal_bbox_clipped({"yolo_bbox_norm": [0.0, 0.2, 0.4, 0.8]})
    assert ba._pose_horizontal_bbox_clipped({"yolo_bbox_norm": [0.2, 0.2, 1.0, 0.8]})
    assert not ba._pose_horizontal_bbox_clipped(
        {"yolo_bbox_norm": [0.2, 0.2, 0.8, 0.8]})
    # Older/mocked pose producers without YOLO metadata remain compatible.
    assert not ba._pose_horizontal_bbox_clipped({})


# --- Transforms ---

def test_optical_axes_match_dashboard_convention():
    rotation = ba._OPTICAL_TO_ROBOT
    assert np.linalg.norm(rotation @ np.array([1, 0, 0]) - np.array([0, -1, 0])) < 1e-12
    assert np.linalg.norm(rotation @ np.array([0, 1, 0]) - np.array([0, 0, -1])) < 1e-12
    assert np.linalg.norm(rotation @ np.array([0, 0, 1]) - np.array([1, 0, 0])) < 1e-12
    assert abs(np.linalg.det(rotation) - 1.0) < 1e-12


def test_applies_camera_translation_and_object_correction():
    cfg = ba.GeometryConfig(base_t_camera=(0.1, 0.2, 0.3), camera_pitch=0.0)
    transform = ba.corrected_base_object([0.0, 0.0, 1.0], [0.0, 0.0, 0.0, 1.0], cfg)
    assert np.linalg.norm(transform[:3, 3] - np.array([1.1, 0.2, 0.3])) < 1e-12
    corrected_x = transform[:3, :3] @ np.array([1.0, 0.0, 0.0])
    assert np.linalg.norm(corrected_x - np.array([0.0, 0.0, -1.0])) < 1e-12


# --- Face selection ---

def test_identity_box_ahead_selects_minus_x_and_target_at_point_35():
    geometry = ba.compute_geometry(_pose(1.0, 0.0), _config())
    assert geometry["face"] == "-X"
    assert geometry["object_distance"] == pytest.approx(1.0, abs=1e-12)
    assert geometry["distance_error"] == pytest.approx(0.65, abs=1e-12)
    assert geometry["target_translation"][0] == pytest.approx(0.65, abs=1e-12)
    assert geometry["target_translation"][1] == pytest.approx(
        -ba._TARGET_CENTER_RIGHT_OFFSET_M, abs=1e-12)
    assert geometry["lateral_error"] == pytest.approx(
        ba._TARGET_CENTER_RIGHT_OFFSET_M, abs=1e-12)
    assert geometry["yaw_error"] == pytest.approx(0.0, abs=1e-12)


def test_center_point_shift_right_reduces_left_and_increases_right_goal():
    right = ba.compute_geometry(_pose(1.0, -0.07), _config())
    left = ba.compute_geometry(_pose(1.0, 0.07), _config())

    assert right["target_translation"][1] == pytest.approx(-0.07, abs=1e-12)
    assert right["lateral_error"] == pytest.approx(0.07, abs=1e-12)
    assert left["target_translation"][1] == pytest.approx(0.07, abs=1e-12)
    assert left["lateral_error"] == pytest.approx(-0.07, abs=1e-12)


def test_handles_pi_over_two_pi_and_arbitrary_yaw():
    assert ba.compute_geometry(_pose(1, 0, math.pi / 2), _config())["face"] == "+Y"
    assert ba.compute_geometry(_pose(1, 0, math.pi), _config())["face"] == "+X"
    arbitrary = ba.compute_geometry(_pose(1, 0, math.radians(35.0)), _config())
    assert arbitrary["face"] == "-X"
    assert arbitrary["yaw_error"] == pytest.approx(math.radians(35.0), abs=1e-12)


def test_rejects_corner_ambiguity():
    with pytest.raises(ValueError):
        ba.compute_geometry(_pose(1, 1), _config())


def test_lock_prevents_reselection_and_rejects_invalid_lock():
    initial = ba.compute_geometry(_pose(1, 0), _config())
    moved = ba.compute_geometry(_pose(1, 0.4), _config(), locked_face=initial["face"])
    assert moved["face"] == "-X"
    with pytest.raises(ValueError):
        ba.compute_geometry(_pose(1, 0), _config(), locked_face="+Z")


def test_rejects_excessively_tilted_side():
    tilted = _pose(1, 0)
    tilted[:3, :3] = ba._rpy_matrix(0.0, math.pi / 2, 0.0)
    with pytest.raises(ValueError):
        ba.compute_geometry(tilted, _config(), locked_face="-X")


# --- Distance ---

def test_enforces_hard_minimum():
    cfg = _config(target_center_distance=0.349)
    with pytest.raises(ValueError):
        ba.compute_geometry(_pose(1, 0), cfg)


# --- Angles ---

def test_wrap_is_continuous_across_quaternion_equivalent_headings():
    assert ba.wrap_angle(2 * math.pi + 0.2) == pytest.approx(0.2, abs=1e-12)
    assert ba.wrap_angle(-2 * math.pi - 0.2) == pytest.approx(-0.2, abs=1e-12)


# --- Statistics ---

def test_median_handles_odd_even_and_unsorted():
    import statistics
    assert statistics.median([3.0, 1.0, 2.0]) == 2.0
    assert statistics.median([4.0, 1.0, 3.0, 2.0]) == 2.5


# --- planar_delta (no direct C++ equivalent test file section reused
# verbatim above, but same values as this session's earlier odometry test in
# test_alignment_core.cpp's Odometry test) ---

def test_planar_delta():
    delta = ba.planar_delta((1.0, 2.0, math.pi / 2), (0.8, 2.3, math.pi / 2 - 0.1))
    assert delta["x_body"] == pytest.approx(0.3, abs=1e-12)
    assert delta["y_body"] == pytest.approx(0.2, abs=1e-12)
    assert delta["translation"] == pytest.approx(math.hypot(0.2, 0.3), abs=1e-12)
    assert delta["yaw"] == pytest.approx(-0.1, abs=1e-12)


def test_run_alignment_rejects_invalid_params():
    result = ba.run_alignment(0.0)
    assert result["ok"] is False
    assert result["error_code"] == "invalid_distance"


# --- Orchestration loop (state machine timing/control flow) — geometry
# pipeline (corrected_base_object/compute_geometry) mocked out since it's
# already independently validated above; this exercises tick/pulse/observe
# sequencing and stop_event/timeout handling instead. ---

class _FakePose:
    """Minimal stand-in for foundationpose_dds.get_pose()'s shape — content
    doesn't matter since compute_geometry is monkeypatched in these tests."""
    seq = 0

    @staticmethod
    def running():
        _FakePose.seq += 1
        return {"running": True, "position_m": [0.3, 0.0, 0.5],
                "quaternion_xyzw": [0.0, 0.0, 0.0, 1.0],
                "pose_seq": _FakePose.seq}

    @staticmethod
    def not_running():
        return {"running": False}


def test_run_alignment_already_aligned_settles_and_succeeds(monkeypatch):
    monkeypatch.setattr(ba, "corrected_base_object", lambda *a, **k: np.eye(4))
    aligned_geometry = _zero_geometry(distance_error=0.0, lateral_error=0.0, yaw_error=0.0,
                                      target_translation=np.array([0.0, 0.0]))
    monkeypatch.setattr(ba, "compute_geometry", lambda *a, **k: dict(aligned_geometry))
    monkeypatch.setattr(ba.foundationpose_dds, "get_pose", _FakePose.running)
    events = []
    result = ba.run_alignment(0.35, event_callback=events.append)
    assert result["ok"] is True
    assert result["final_state"] == "ALIGNED"
    assert any(e.get("state") == "ALIGNED" for e in events)


def test_run_alignment_settle_recovers_from_a_jumped_sample(monkeypatch):
    """Regression for the SETTLE fast-path (settle_sample()): once already
    within tolerance, a single anomalous FoundationPose sample (translation
    jump beyond _MAX_TRANSLATION_JUMP_M — a bad detection frame) must not be
    trusted on its own. It must fall back to a full measure() quorum rebuild
    instead of either (a) trusting the jump and computing a goal from
    garbage, or (b) aborting the whole alignment — the run must still reach
    ALIGNED."""
    calls = {"n": 0}
    jumped_once = {"done": False}

    def fake_corrected(position_m, quat, config):
        calls["n"] += 1
        t = np.eye(4)
        # Well after the first quorum (3 samples) should have entered
        # SETTLE, inject exactly one nonsense jump.
        if calls["n"] == 6 and not jumped_once["done"]:
            jumped_once["done"] = True
            t[:3, 3] = [10.0, 10.0, 0.5]
        return t

    monkeypatch.setattr(ba, "corrected_base_object", fake_corrected)
    monkeypatch.setattr(ba, "compute_geometry", lambda *a, **k: dict(_zero_geometry()))
    monkeypatch.setattr(ba.foundationpose_dds, "get_pose", _FakePose.running)
    result = ba.run_alignment(0.35)
    assert result["ok"] is True
    assert result["final_state"] == "ALIGNED"
    assert jumped_once["done"], "test never actually exercised the jump path"
    # Recovering from the jump means measuring past it, not stopping dead.
    assert calls["n"] > 6


def test_run_alignment_stop_event_returns_promptly(monkeypatch):
    monkeypatch.setattr(ba.foundationpose_dds, "get_pose", _FakePose.not_running)
    stop_event = threading.Event()
    stop_event.set()
    result = ba.run_alignment(0.35, stop_event=stop_event)
    assert result == {"ok": False, "error_code": "stopped", "error": "đã dừng kịch bản"}


def test_run_alignment_pose_never_running_stops(monkeypatch):
    """Pose never running + stop_event → stopped promptly."""
    monkeypatch.setattr(ba.foundationpose_dds, "get_pose", _FakePose.not_running)
    stop_event = threading.Event()
    stop_event.set()
    result = ba.run_alignment(0.35, stop_event=stop_event)
    assert result["ok"] is False
    assert result["error_code"] == "stopped"


def test_run_alignment_pose_loss_times_out_instead_of_hanging(monkeypatch):
    """A dead FoundationPose source must terminate the task, not wait forever."""
    monkeypatch.setattr(ba.foundationpose_dds, "get_pose", _FakePose.not_running)
    monkeypatch.setattr(ba, "_POSE_ACQUIRE_TIMEOUT_S", 0.01)

    result = ba.run_alignment(0.35)

    assert result["ok"] is False
    assert result["error_code"] == "pose_lost"
    assert result["final_state"] == "FAULT"




def test_run_alignment_sends_one_axis_nav_goal_then_remeasures(monkeypatch):
    """Regression for the 2026-08-29 revert back to Nav2 goals: a lateral
    correction must apply the left mechanical compensation to the map goal,
    then remeasure
    and converge."""
    calls = []

    def fake_compute_geometry(transform, config, locked_face=None):
        if calls:
            return dict(_zero_geometry(lateral_error=0.0, distance_error=0.0, yaw_error=0.0,
                                       target_translation=np.array([0.0, 0.0])))
        return dict(_zero_geometry(lateral_error=0.08, distance_error=0.02, yaw_error=0.0,
                                   target_translation=np.array([0.30, 0.12])))

    monkeypatch.setattr(ba, "corrected_base_object", lambda *a, **k: np.eye(4))
    monkeypatch.setattr(ba, "compute_geometry", fake_compute_geometry)
    monkeypatch.setattr(ba.foundationpose_dds, "get_pose", _FakePose.running)

    def fake_run_nav_goal(x, y, yaw, timeout, **kwargs):
        calls.append((x, y, yaw, kwargs.get("frame"), kwargs.get("require_ready")))
        return {"ok": True}

    monkeypatch.setattr(mm, "run_nav_goal", fake_run_nav_goal)

    events = []
    result = ba.run_alignment(0.35, event_callback=events.append)
    assert result["ok"] is True
    assert result["final_state"] == "ALIGNED"
    assert len(calls) == 1
    x, y, yaw, frame, require_ready = calls[0]
    assert (x, yaw) == pytest.approx((0.0, 0.0))
    assert y == pytest.approx(0.30)
    assert frame == "base_footprint"
    assert require_ready is True
    assert any(e.get("state", "").startswith("GOAL_") for e in events)
    goal_event = next(e for e in events if e.get("state", "").startswith("GOAL_"))
    assert goal_event["goal_x"] == pytest.approx(0.0)
    assert goal_event["goal_y"] == pytest.approx(0.30)
    assert goal_event["goal_yaw_deg"] == pytest.approx(0.0)


def test_far_box_corrects_lateral_before_forward_or_yaw(monkeypatch):
    calls = []

    monkeypatch.setattr(ba, "corrected_base_object", lambda *a, **k: np.eye(4))
    monkeypatch.setattr(ba.foundationpose_dds, "get_pose", _FakePose.running)

    def geometry(*_args, **_kwargs):
        if calls:
            return dict(_zero_geometry())
        return dict(_zero_geometry(
            distance_error=0.35,
            lateral_error=0.12,
            yaw_error=0.20,
            target_translation=np.array([0.35, 0.12]),
        ))

    def fake_run_nav_goal(x, y, yaw, timeout, **kwargs):
        calls.append((x, y, yaw))
        return {"ok": True}

    monkeypatch.setattr(ba, "compute_geometry", geometry)
    monkeypatch.setattr(mm, "run_nav_goal", fake_run_nav_goal)

    result = ba.run_alignment(0.35)

    assert result["ok"] is True
    assert len(calls) == 1
    assert calls[0] == pytest.approx((0.0, 0.30, 0.0))


def test_far_box_with_extreme_lateral_error_strafes_before_forward(monkeypatch):
    calls = []
    monkeypatch.setattr(ba, "corrected_base_object", lambda *a, **k: np.eye(4))
    monkeypatch.setattr(ba.foundationpose_dds, "get_pose", _FakePose.running)

    def geometry(*_args, **_kwargs):
        if calls:
            return dict(_zero_geometry())
        return dict(_zero_geometry(
            distance_error=0.35,
            lateral_error=-0.34,
            yaw_error=-0.20,
            target_translation=np.array([0.35, 0.25]),
        ))

    def fake_run_nav_goal(x, y, yaw, timeout, **kwargs):
        calls.append((x, y, yaw))
        return {"ok": True}

    monkeypatch.setattr(ba, "compute_geometry", geometry)
    monkeypatch.setattr(mm, "run_nav_goal", fake_run_nav_goal)

    result = ba.run_alignment(0.35)

    assert result["ok"] is True
    assert len(calls) == 1
    assert calls[0] == pytest.approx((0.0, ba._LEFT_LATERAL_STEP_M, 0.0))


def test_remaining_ten_centimetres_still_corrects_lateral_before_approach(monkeypatch):
    calls = []

    monkeypatch.setattr(ba, "corrected_base_object", lambda *a, **k: np.eye(4))
    monkeypatch.setattr(ba.foundationpose_dds, "get_pose", _FakePose.running)

    def geometry(*_args, **_kwargs):
        if calls:
            return dict(_zero_geometry())
        return dict(_zero_geometry(
            distance_error=0.095,
            lateral_error=0.18,
            yaw_error=0.13,
            target_translation=np.array([0.095, -0.18]),
        ))

    def fake_run_nav_goal(x, y, yaw, timeout, **kwargs):
        calls.append((x, y, yaw))
        return {"ok": True}

    monkeypatch.setattr(ba, "compute_geometry", geometry)
    monkeypatch.setattr(mm, "run_nav_goal", fake_run_nav_goal)

    result = ba.run_alignment(0.30)

    assert result["ok"] is True
    assert len(calls) == 1
    assert calls[0] == pytest.approx((0.0, -ba._RIGHT_LATERAL_STEP_M, 0.0))


def test_near_box_corrects_lateral_before_yaw_alignment(monkeypatch):
    monkeypatch.setattr(ba, "corrected_base_object", lambda *a, **k: np.eye(4))
    monkeypatch.setattr(ba.foundationpose_dds, "get_pose", _FakePose.running)
    calls = []

    def fake_geometry(*_args, **_kwargs):
        if not calls:
            return dict(_zero_geometry(
                distance_error=0.04, lateral_error=0.12, yaw_error=0.18,
                target_translation=np.array([0.20, 0.12]),
            ))
        if len(calls) == 1:
            return dict(_zero_geometry(
                distance_error=0.04, lateral_error=0.0, yaw_error=0.18,
                target_translation=np.array([0.20, 0.0]),
            ))
        return dict(_zero_geometry())

    def fake_run_nav_goal(x, y, yaw, timeout, **kwargs):
        calls.append((x, y, yaw))
        return {"ok": True}

    monkeypatch.setattr(ba, "compute_geometry", fake_geometry)
    monkeypatch.setattr(mm, "run_nav_goal", fake_run_nav_goal)

    result = ba.run_alignment(0.35)

    assert result["ok"] is True
    # First correction centers laterally; only then may it rotate.
    assert len(calls) == 2
    assert calls[0] == pytest.approx((0.0, 0.30, 0.0))
    assert calls[1] == pytest.approx((0.0, 0.0, 0.18))


def test_close_skewed_box_corrects_yaw_instead_of_tiny_forward_steps(monkeypatch):
    monkeypatch.setattr(ba, "corrected_base_object", lambda *a, **k: np.eye(4))
    monkeypatch.setattr(ba.foundationpose_dds, "get_pose", _FakePose.running)
    calls = []

    def geometry(*_args, **_kwargs):
        if calls:
            return dict(_zero_geometry())
        # lateral_error/ty đủ NHỎ (trong dung sai mặc định) để không kích
        # hoạt nhánh ngang — thứ tự bắt buộc hiện tại là ngang → góc →
        # khoảng cách (xem box_alignment.py), nên bài test này (yaw thắng
        # bước tiến nhỏ vô nghĩa) cần cô lập khỏi trục ngang mới đúng ý.
        return dict(_zero_geometry(
            distance_error=0.08,
            lateral_error=0.02,
            yaw_error=math.radians(10.0),
            target_translation=np.array([0.006, 0.02]),
        ))

    def fake_run_nav_goal(x, y, yaw, timeout, **kwargs):
        calls.append((x, y, yaw))
        return {"ok": True}

    monkeypatch.setattr(ba, "compute_geometry", geometry)
    monkeypatch.setattr(mm, "run_nav_goal", fake_run_nav_goal)

    result = ba.run_alignment(0.35)

    assert result["ok"] is True
    assert len(calls) == 1
    assert calls[0] == pytest.approx((0.0, 0.0, math.radians(10.0)))


def test_run_alignment_requires_distinct_foundationpose_messages(monkeypatch):
    stop_event = threading.Event()
    calls = {"count": 0}

    def same_cached_pose():
        calls["count"] += 1
        if calls["count"] >= 8:
            stop_event.set()
        return {
            "running": True,
            "position_m": [0.3, 0.0, 0.5],
            "quaternion_xyzw": [0.0, 0.0, 0.0, 1.0],
            "pose_seq": 7,
        }

    monkeypatch.setattr(ba.foundationpose_dds, "get_pose", same_cached_pose)
    geometry_calls = {"count": 0}

    def preview_geometry(*args, **kwargs):
        geometry_calls["count"] += 1
        return dict(_zero_geometry(lateral_error=0.08,
                                   target_translation=np.array([0.0, 0.20])))

    monkeypatch.setattr(ba, "compute_geometry", preview_geometry)
    result = ba.run_alignment(0.35, stop_event=stop_event)
    assert result["error_code"] == "stopped"
    # Một cached pose được phép phục vụ UI preview đúng một lần, nhưng không
    # được tính lặp lại thành quorum điều khiển hay gửi correction.
    assert geometry_calls["count"] == 1


def test_first_pose_updates_left_right_feedback_before_control_quorum(monkeypatch):
    monkeypatch.setattr(ba, "corrected_base_object", lambda *a, **k: np.eye(4))
    stop_event = threading.Event()
    pose_calls = {"count": 0}

    def two_poses_then_stop():
        pose_calls["count"] += 1
        if pose_calls["count"] == 2:
            stop_event.set()
        return _FakePose.running()

    monkeypatch.setattr(ba.foundationpose_dds, "get_pose", two_poses_then_stop)
    monkeypatch.setattr(ba, "compute_geometry", lambda *a, **k: dict(_zero_geometry(
        face="-X", lateral_error=-0.09,
        target_translation=np.array([0.0, 0.30]),
    )))
    events = []

    result = ba.run_alignment(0.35, stop_event=stop_event,
                              event_callback=events.append)

    assert result["error_code"] == "stopped"
    assert events
    assert events[0]["state"] == "ACQUIRE"
    assert events[0]["lateral_error_m"] == pytest.approx(-0.09)


def test_transient_ambiguous_geometry_keeps_acquiring_instead_of_failing(monkeypatch):
    monkeypatch.setattr(ba, "corrected_base_object", lambda *a, **k: np.eye(4))
    monkeypatch.setattr(ba.foundationpose_dds, "get_pose", _FakePose.running)
    calls = {"count": 0}

    def initially_ambiguous(*args, **kwargs):
        calls["count"] += 1
        if calls["count"] <= ba._REQUIRED_VALID_SAMPLES:
            raise ValueError("box face selection is ambiguous")
        return dict(_zero_geometry())

    monkeypatch.setattr(ba, "compute_geometry", initially_ambiguous)
    events = []

    result = ba.run_alignment(0.35, event_callback=events.append)

    assert result["ok"] is True
    assert any(e.get("state") == "ACQUIRE_GEOMETRY" for e in events)


def test_lateral_reversal_waits_for_stable_confirmations(monkeypatch):
    monkeypatch.setattr(ba, "corrected_base_object", lambda *a, **k: np.eye(4))
    monkeypatch.setattr(ba.foundationpose_dds, "get_pose", _FakePose.running)
    calls = []

    def fake_geometry(*args, **kwargs):
        if not calls:
            return dict(_zero_geometry(
                lateral_error=-0.08,
                target_translation=np.array([0.0, 0.04]),
            ))
        if len(calls) == 1:
            return dict(_zero_geometry(
                lateral_error=0.12,
                target_translation=np.array([0.0, -0.12]),
            ))
        return dict(_zero_geometry())

    def fake_run_nav_goal(x, y, yaw, timeout, **kwargs):
        calls.append(y)
        return {"ok": True}

    monkeypatch.setattr(ba, "compute_geometry", fake_geometry)
    monkeypatch.setattr(mm, "run_nav_goal", fake_run_nav_goal)
    events = []

    result = ba.run_alignment(0.35, event_callback=events.append)

    assert result["ok"] is True
    assert len(calls) == 2
    assert calls[0] == pytest.approx(0.08)
    assert calls[1] == pytest.approx(-ba._RIGHT_LATERAL_STEP_M)
    assert any(e.get("state") == "VERIFY_LATERAL_REVERSAL" for e in events)


def test_confirmed_right_correction_after_left_uses_short_right_step(monkeypatch):
    monkeypatch.setattr(ba, "corrected_base_object", lambda *a, **k: np.eye(4))
    monkeypatch.setattr(ba.foundationpose_dds, "get_pose", _FakePose.running)
    calls = []

    def fake_geometry(*args, **kwargs):
        if not calls:
            return dict(_zero_geometry(
                lateral_error=-0.09,
                target_translation=np.array([0.0, 0.09]),
            ))
        if len(calls) == 1:
            return dict(_zero_geometry(
                lateral_error=0.07,
                target_translation=np.array([0.0, -0.07]),
            ))
        return dict(_zero_geometry())

    def fake_run_nav_goal(x, y, yaw, timeout, **kwargs):
        calls.append(y)
        return {"ok": True}

    monkeypatch.setattr(ba, "compute_geometry", fake_geometry)
    monkeypatch.setattr(mm, "run_nav_goal", fake_run_nav_goal)

    result = ba.run_alignment(0.35)

    assert result["ok"] is True
    assert len(calls) == 2
    assert calls[0] == pytest.approx(0.18)
    assert calls[1] == pytest.approx(-ba._RIGHT_LATERAL_STEP_M)


def test_lateral_nav_goals_are_asymmetric():
    assert ba._LEFT_LATERAL_GAIN == pytest.approx(2.5)
    assert ba._LEFT_LATERAL_STEP_M == pytest.approx(0.50)
    assert ba._RIGHT_LATERAL_STEP_M == pytest.approx(0.02)
    assert ba._nav_lateral_goal(0.01) == pytest.approx(0.025)
    assert ba._nav_lateral_goal(0.30) == pytest.approx(ba._LEFT_LATERAL_STEP_M)
    assert ba._nav_lateral_goal(-0.01) == pytest.approx(-0.01)
    assert ba._nav_lateral_goal(-0.20) == pytest.approx(-ba._RIGHT_LATERAL_STEP_M)
    assert ba._forward_left_bias(0.10) == pytest.approx(0.05)
    assert ba._forward_left_bias(0.04) == pytest.approx(0.02)
    assert ba._forward_left_bias(-0.10) == pytest.approx(0.0)


def test_clipped_object_forces_lateral_recovery_instead_of_fault(monkeypatch):
    calls = []
    monkeypatch.setattr(ba, "corrected_base_object", lambda *a, **k: np.eye(4))

    class ClippedPose:
        seq = 0

        @classmethod
        def running(cls):
            cls.seq += 1
            return {
                "running": True,
                "position_m": [0.3, 0.0, 0.5],
                "quaternion_xyzw": [0.0, 0.0, 0.0, 1.0],
                "pose_seq": cls.seq,
                "yolo_bbox_norm": [0.0, 0.2, 0.4, 0.8],
            }

    def geometry(*_args, **_kwargs):
        if calls:
            return dict(_zero_geometry())
        return dict(_zero_geometry(
            distance_error=0.10,
            lateral_error=-0.18,
            yaw_error=0.10,
            target_translation=np.array([0.10, 0.18]),
        ))

    def fake_run_nav_goal(x, y, yaw, timeout, **kwargs):
        calls.append((x, y, yaw))
        return {"ok": True}

    monkeypatch.setattr(ba.foundationpose_dds, "get_pose", ClippedPose.running)
    monkeypatch.setattr(ba, "compute_geometry", geometry)
    monkeypatch.setattr(mm, "run_nav_goal", fake_run_nav_goal)

    result = ba.run_alignment(0.35)

    assert result["ok"] is True
    assert len(calls) == 1
    assert calls[0] == pytest.approx((0.0, 0.45, 0.0))


def test_run_alignment_retries_then_propagates_nav_goal_failure(monkeypatch):
    monkeypatch.setattr(ba, "corrected_base_object", lambda *a, **k: np.eye(4))
    monkeypatch.setattr(ba, "compute_geometry", lambda *a, **k: dict(_zero_geometry(
        lateral_error=0.08, distance_error=0.0, yaw_error=0.0,
        target_translation=np.array([0.0, 0.12]))))
    monkeypatch.setattr(ba.foundationpose_dds, "get_pose", _FakePose.running)
    monkeypatch.setattr(
        mm, "run_nav_goal",
        lambda *_a, **_k: {"ok": False, "error": "Nav2 goal rejected"},
    )
    result = ba.run_alignment(0.35)
    assert result["ok"] is False
    assert result["error_code"] == "alignment_failed"
    assert result["error"] == "Nav2 goal rejected"


def test_run_alignment_fails_after_repeated_nonprogress(monkeypatch):
    """Regression for a live run (2026-08-29): corrections kept reporting
    ok=True from Nav2 while the measured error grew instead of shrinking
    (0.28m -> 0.62m), only stopping via an unrelated safety timeout much
    later. The non-progress counter is independent of the actuation
    mechanism and must catch a stalled/worsening alignment well before
    that, regardless of whether individual goals report success."""
    monkeypatch.setattr(ba, "corrected_base_object", lambda *a, **k: np.eye(4))
    monkeypatch.setattr(ba.foundationpose_dds, "get_pose", _FakePose.running)
    calls = []

    def fake_geometry(*_args, **_kwargs):
        # Error never actually shrinks despite "successful" corrections.
        return dict(_zero_geometry(
            distance_error=0.30, target_translation=np.array([0.10, 0.0]),
        ))

    def fake_run_nav_goal(x, y, yaw, timeout, **kwargs):
        calls.append((x, y, yaw))
        return {"ok": True}

    monkeypatch.setattr(ba, "compute_geometry", fake_geometry)
    monkeypatch.setattr(mm, "run_nav_goal", fake_run_nav_goal)

    result = ba.run_alignment(0.35)

    assert result["ok"] is False
    assert result["error_code"] == "alignment_failed"
    assert "tiến triển" in result["error"]
    assert len(calls) == ba._MAX_NONPROGRESS_ATTEMPTS
