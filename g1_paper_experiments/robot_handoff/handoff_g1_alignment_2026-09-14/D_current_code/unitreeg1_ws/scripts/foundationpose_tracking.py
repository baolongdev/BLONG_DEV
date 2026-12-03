"""CUDA-free tracking health and state transitions for FoundationPose."""

from dataclasses import dataclass
from enum import Enum
import math
import time
from typing import Optional

import numpy as np


class TrackingState(str, Enum):
    TRACKING = "tracking"
    DEGRADED = "degraded"
    LOST = "lost"
    OUT_OF_VIEW = "out_of_view"
    REACQUIRING = "reacquiring"
    REGISTERING = "registering"


@dataclass(frozen=True)
class HealthConfig:
    fail_count: int = 3
    recover_count: int = 2
    out_of_view_confirm_count: int = 2
    min_visible_fraction: float = 0.10
    min_depth_coverage: float = 0.20
    max_translation_speed_mps: float = 1.5
    max_rotation_speed_degps: float = 360.0
    degraded_pose_valid: bool = False


@dataclass(frozen=True)
class HealthObservation:
    timestamp: float
    pose_finite: bool
    depth_in_range: bool
    visible_fraction: float
    projected_area_px: int
    depth_coverage: float
    translation_speed_mps: Optional[float] = None
    rotation_speed_degps: Optional[float] = None
    yolo_agrees: Optional[bool] = None
    reason: str = ""

    def severe_failure(self) -> bool:
        return not self.pose_finite or not self.depth_in_range

    def out_of_view(self, config: HealthConfig) -> bool:
        return self.visible_fraction < config.min_visible_fraction

    def healthy(self, config: HealthConfig) -> bool:
        if self.severe_failure() or self.out_of_view(config):
            return False
        if self.projected_area_px <= 0 or self.depth_coverage < config.min_depth_coverage:
            return False
        if (self.translation_speed_mps is not None and
                self.translation_speed_mps > config.max_translation_speed_mps):
            return False
        if (self.rotation_speed_degps is not None and
                self.rotation_speed_degps > config.max_rotation_speed_degps):
            return False
        return self.yolo_agrees is not False


class TrackingStateMachine:
    """Small deterministic state machine; inference is handled by its caller."""

    def __init__(self, config: HealthConfig, now: Optional[float] = None) -> None:
        self.config = config
        self.state = TrackingState.TRACKING
        self.state_since = time.time() if now is None else now
        self.state_reason = "registration accepted"
        self.health_fail_count = 0
        self.health_recover_count = 0
        self.out_of_view_count = 0
        self.yolo_disagreement_count = 0

    @property
    def pose_valid(self) -> bool:
        return self.state == TrackingState.TRACKING or (
            self.state == TrackingState.DEGRADED and self.config.degraded_pose_valid
        )

    def transition(self, state: TrackingState, reason: str, now: float) -> None:
        if state != self.state:
            self.state = state
            self.state_since = now
        self.state_reason = reason
        if state in (TrackingState.LOST, TrackingState.OUT_OF_VIEW):
            self.health_recover_count = 0

    def observe(self, observation: HealthObservation) -> TrackingState:
        now = observation.timestamp
        if observation.severe_failure():
            reason = observation.reason or "invalid pose geometry"
            self.health_fail_count += 1
            self.transition(TrackingState.LOST, reason, now)
            return self.state

        if observation.out_of_view(self.config):
            self.out_of_view_count += 1
            self.health_fail_count += 1
            if self.out_of_view_count >= self.config.out_of_view_confirm_count:
                self.transition(TrackingState.OUT_OF_VIEW,
                                observation.reason or "projected object left image", now)
            else:
                self.transition(TrackingState.DEGRADED,
                                observation.reason or "projected visibility is low", now)
            return self.state

        self.out_of_view_count = 0
        if observation.yolo_agrees is True:
            self.yolo_disagreement_count = 0
        elif observation.yolo_agrees is False:
            self.yolo_disagreement_count += 1

        geometry_healthy = observation.healthy(self.config) or (
            observation.yolo_agrees is False and
            HealthObservation(
                timestamp=observation.timestamp,
                pose_finite=observation.pose_finite,
                depth_in_range=observation.depth_in_range,
                visible_fraction=observation.visible_fraction,
                projected_area_px=observation.projected_area_px,
                depth_coverage=observation.depth_coverage,
                translation_speed_mps=observation.translation_speed_mps,
                rotation_speed_degps=observation.rotation_speed_degps,
                yolo_agrees=None,
            ).healthy(self.config)
        )
        if geometry_healthy and self.yolo_disagreement_count == 0:
            self.health_fail_count = 0
            self.health_recover_count += 1
            if (self.state == TrackingState.DEGRADED and
                    self.health_recover_count >= self.config.recover_count):
                self.transition(TrackingState.TRACKING, "health recovered", now)
            return self.state

        if (geometry_healthy and observation.yolo_agrees is None and
                self.yolo_disagreement_count > 0):
            # Hold DEGRADED between watchdog observations without turning one
            # disagreement into several frame-rate-dependent failures.
            self.health_recover_count = 0
            return self.state

        self.health_recover_count = 0
        if observation.yolo_agrees is not None or not geometry_healthy:
            self.health_fail_count += 1
        reason = observation.reason or "tracking health check failed"
        if self.health_fail_count >= self.config.fail_count:
            self.transition(TrackingState.LOST, reason, now)
        else:
            self.transition(TrackingState.DEGRADED, reason, now)
        return self.state

    def begin_reacquisition(self, reason: str, now: float) -> None:
        self.transition(TrackingState.REACQUIRING, reason, now)

    def begin_registration(self, now: float) -> None:
        self.transition(TrackingState.REGISTERING, "candidate confirmed", now)

    def registration_succeeded(self, now: float) -> None:
        self.health_fail_count = 0
        self.health_recover_count = 0
        self.out_of_view_count = 0
        self.yolo_disagreement_count = 0
        self.transition(TrackingState.TRACKING, "registration accepted", now)

    def registration_failed(self, reason: str, now: float) -> None:
        self.transition(TrackingState.LOST, reason, now)


def pose_delta(previous: np.ndarray, current: np.ndarray, dt: float):
    """Return translation m/s and shortest rotation deg/s between two poses."""
    if dt <= 0 or previous.shape != (4, 4) or current.shape != (4, 4):
        return None, None
    translation = float(np.linalg.norm(current[:3, 3] - previous[:3, 3]) / dt)
    relative = previous[:3, :3].T @ current[:3, :3]
    cosine = float(np.clip((np.trace(relative) - 1.0) * 0.5, -1.0, 1.0))
    rotation = math.degrees(math.acos(cosine)) / dt
    return translation, rotation


def pose_geometry_valid(pose: np.ndarray, min_depth: float, max_depth: float):
    pose = np.asarray(pose)
    finite = pose.shape == (4, 4) and bool(np.isfinite(pose).all())
    if not finite:
        return False, False
    final_row_ok = bool(np.allclose(pose[3], [0.0, 0.0, 0.0, 1.0], atol=1e-3))
    depth_ok = bool(min_depth <= pose[2, 3] <= max_depth)
    return finite and final_row_ok, depth_ok


def projected_health(projected_mask: np.ndarray, depth: np.ndarray):
    """Return visible fraction, visible area, and valid-depth coverage."""
    mask = np.asarray(projected_mask, dtype=bool)
    area = int(np.count_nonzero(mask))
    if area == 0:
        return 0.0, 0, 0.0
    # The projected mask is already clipped to the image. Its bounding rectangle
    # gives a conservative denominator for how much of the projection is visible.
    rows, columns = np.nonzero(mask)
    bounds_area = max(1, (int(rows.max()) - int(rows.min()) + 1) *
                      (int(columns.max()) - int(columns.min()) + 1))
    visible_fraction = min(1.0, area / bounds_area)
    valid_depth = np.isfinite(depth) & (depth > 0)
    coverage = float(np.count_nonzero(mask & valid_depth) / area)
    return visible_fraction, area, coverage
