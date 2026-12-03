import math
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from foundationpose_tracking import (  # noqa: E402
    HealthConfig, HealthObservation, TrackingState, TrackingStateMachine,
    pose_delta, pose_geometry_valid, projected_health,
)


def observation(now, **overrides):
    values = dict(
        timestamp=now, pose_finite=True, depth_in_range=True,
        visible_fraction=0.9, projected_area_px=1000, depth_coverage=0.8,
    )
    values.update(overrides)
    return HealthObservation(**values)


def test_yolo_miss_does_not_degrade_healthy_pose():
    machine = TrackingStateMachine(HealthConfig(), now=0.0)
    assert machine.observe(observation(1.0, yolo_agrees=None)) == TrackingState.TRACKING
    assert machine.pose_valid


def test_watchdog_disagreement_accumulates_per_watchdog_not_tracking_frame():
    machine = TrackingStateMachine(HealthConfig(fail_count=2), now=0.0)
    assert machine.observe(observation(1.0, yolo_agrees=False)) == TrackingState.DEGRADED
    assert machine.observe(observation(1.1, yolo_agrees=None)) == TrackingState.DEGRADED
    assert machine.health_fail_count == 1
    assert machine.observe(observation(2.0, yolo_agrees=False)) == TrackingState.LOST


def test_persistent_health_failure_degrades_then_loses():
    machine = TrackingStateMachine(HealthConfig(fail_count=3), now=0.0)
    bad = dict(depth_coverage=0.0, reason="depth coverage low")
    assert machine.observe(observation(1.0, **bad)) == TrackingState.DEGRADED
    assert not machine.pose_valid
    assert machine.observe(observation(2.0, **bad)) == TrackingState.DEGRADED
    assert machine.observe(observation(3.0, **bad)) == TrackingState.LOST


def test_degraded_requires_recovery_window():
    machine = TrackingStateMachine(HealthConfig(recover_count=2), now=0.0)
    machine.observe(observation(1.0, depth_coverage=0.0))
    assert machine.observe(observation(2.0)) == TrackingState.DEGRADED
    assert machine.observe(observation(3.0)) == TrackingState.TRACKING


def test_out_of_view_has_confirmation_and_invalidates():
    config = HealthConfig(out_of_view_confirm_count=2, min_visible_fraction=0.1)
    machine = TrackingStateMachine(config, now=0.0)
    low = dict(visible_fraction=0.01, reason="leaving image")
    assert machine.observe(observation(1.0, **low)) == TrackingState.DEGRADED
    assert machine.observe(observation(2.0, **low)) == TrackingState.OUT_OF_VIEW
    assert not machine.pose_valid


def test_invalid_pose_is_immediate_loss():
    machine = TrackingStateMachine(HealthConfig(fail_count=10), now=0.0)
    result = machine.observe(observation(1.0, pose_finite=False))
    assert result == TrackingState.LOST


def test_fresh_registration_required_after_loss():
    machine = TrackingStateMachine(HealthConfig(), now=0.0)
    machine.observe(observation(1.0, pose_finite=False))
    machine.begin_reacquisition("detector candidate", 2.0)
    machine.begin_registration(3.0)
    assert not machine.pose_valid
    machine.registration_succeeded(4.0)
    assert machine.state == TrackingState.TRACKING
    assert machine.pose_valid


def test_geometry_helpers():
    pose = np.eye(4)
    pose[2, 3] = 0.8
    assert pose_geometry_valid(pose, 0.15, 2.0) == (True, True)
    changed = pose.copy()
    changed[0, 3] = 0.1
    angle = math.radians(90)
    changed[:3, :3] = [[math.cos(angle), -math.sin(angle), 0],
                       [math.sin(angle), math.cos(angle), 0], [0, 0, 1]]
    translation, rotation = pose_delta(pose, changed, 0.5)
    assert math.isclose(translation, 0.2)
    assert math.isclose(rotation, 180.0)

    mask = np.zeros((4, 4), bool)
    mask[1:3, 1:3] = True
    depth = np.zeros((4, 4), float)
    depth[1, 1:3] = 1.0
    visible, area, coverage = projected_health(mask, depth)
    assert (visible, area, coverage) == (1.0, 4, 0.5)
