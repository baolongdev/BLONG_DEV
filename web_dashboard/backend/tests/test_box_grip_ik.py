import math

import numpy as np

from drivers import box_grip_ik


def test_object_axis_correction_matches_frontend_minus_90_degrees():
    expected = np.array([
        [0.0, 1.0, 0.0],
        [-1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0],
    ])
    assert np.allclose(box_grip_ik._R_Z_CORRECTION, expected, atol=1e-12)
    assert math.isclose(box_grip_ik._R_Z_CORRECTION[0, 1], 1.0, abs_tol=1e-12)


def test_upright_cuboid_resolver_flips_down_axis_and_preserves_tag_face_normal():
    raw_rotation = box_grip_ik.rotation_from_rpy([math.pi, 0.0, 0.0])
    resolved_rpy = box_grip_ik._upright_cuboid_rpy([math.pi, 0.0, 0.0])
    resolved_rotation = box_grip_ik.rotation_from_rpy(resolved_rpy)

    assert raw_rotation[2, 2] < -0.99
    assert resolved_rotation[2, 2] > 0.99
    assert np.allclose(resolved_rotation[:, 1], raw_rotation[:, 1], atol=1e-12)


def _solution(*, success, position_error=0.001, orientation_error=0.01):
    return {
        "success": success,
        "positionErrorM": position_error,
        "orientationErrorRad": orientation_error,
        "controlledJointIds": [15],
        "controlledJointIndices": [0],
        "q": [0.1],
    }


def test_solve_rejects_residual_failure_before_emitting_motor_targets(monkeypatch):
    monkeypatch.setattr(
        box_grip_ik,
        "_resolve_box_pose",
        lambda: ([0.3, 0.0, 1.0], [0.0, 0.0, 0.0], None),
    )
    monkeypatch.setattr(box_grip_ik, "_play_alert", lambda _key: None)
    monkeypatch.setattr(box_grip_ik, "read_box_size_m", lambda: [0.24, 0.36, 0.15])
    monkeypatch.setattr(
        box_grip_ik,
        "solve_box_grip_ik",
        lambda *_args: {
            "solutions": {
                "left": _solution(success=False, position_error=0.08),
                "right": _solution(success=True),
            }
        },
    )

    result = box_grip_ik.solve()

    assert result["ok"] is False
    assert "left" in result["error"]
    assert "palm position error 0.080 m" in result["error"]
    assert "targets" not in result


def test_solve_emits_targets_only_when_both_palms_pass(monkeypatch):
    monkeypatch.setattr(
        box_grip_ik,
        "_resolve_box_pose",
        lambda: ([0.3, 0.0, 1.0], [0.0, 0.0, 0.0], None),
    )
    monkeypatch.setattr(box_grip_ik, "_play_alert", lambda _key: None)
    monkeypatch.setattr(box_grip_ik, "read_box_size_m", lambda: [0.24, 0.36, 0.15])
    left = _solution(success=True)
    right = {**_solution(success=True), "controlledJointIds": [22], "q": [-0.2]}
    monkeypatch.setattr(
        box_grip_ik,
        "solve_box_grip_ik",
        lambda *_args: {"solutions": {"left": left, "right": right}},
    )

    result = box_grip_ik.solve()

    assert result == {"ok": True, "targets": {15: 0.1, 22: -0.2}}
