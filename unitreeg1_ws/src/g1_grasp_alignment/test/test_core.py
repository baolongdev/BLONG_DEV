import math

import numpy as np
import pytest

from g1_grasp_alignment.core import (
    GraspRegion, Primitive, box_planar_pose, choose_primitive, median_pose,
)


def primitives():
    return {
        "forward": Primitive("forward", vx=0.12, duration=0.3),
        "backward": Primitive("backward", vx=-0.12, duration=0.25),
        "left": Primitive("left", vy=0.12, duration=0.25),
        "right": Primitive("right", vy=-0.12, duration=0.25),
        "yaw_left": Primitive("yaw_left", wz=0.3, duration=0.2),
        "yaw_right": Primitive("yaw_right", wz=-0.3, duration=0.2),
    }


REGION = GraspRegion(0.42, 0.50, 0.05, math.radians(5))


def test_grasp_region_is_inclusive_and_reports_signed_margin():
    assert REGION.contains((0.42, -0.05, -math.radians(5)))
    assert REGION.contains((0.46, 0.0, 0.0))
    assert not REGION.contains((0.51, 0.0, 0.0))
    assert REGION.margins((0.46, 0.0, 0.0))[0] == pytest.approx(0.04)
    assert REGION.margins((0.51, 0.0, 0.0))[0] < 0.0


@pytest.mark.parametrize("pose,expected", [
    ((0.46, 0.0, math.radians(8)), "yaw_left"),
    ((0.46, 0.0, math.radians(-8)), "yaw_right"),
    ((0.46, 0.08, 0.0), "left"),
    ((0.46, -0.08, 0.0), "right"),
    ((0.60, 0.0, 0.0), "forward"),
])
def test_primitive_priority_and_direction(pose, expected):
    assert choose_primitive(pose, REGION, primitives(), False).name == expected


def test_too_close_never_backs_without_explicit_permission():
    assert choose_primitive((0.39, 0.0, 0.0), REGION, primitives(), False) is None
    assert choose_primitive((0.39, 0.0, 0.0), REGION, primitives(), True).name == "backward"


def test_box_planar_pose_selects_nearest_face_for_rotated_box():
    transform = np.eye(4)
    angle = math.pi / 2
    transform[:3, :3] = [[math.cos(angle), -math.sin(angle), 0.0],
                         [math.sin(angle), math.cos(angle), 0.0], [0.0, 0.0, 1.0]]
    transform[:3, 3] = [0.46, 0.02, 0.5]
    x, y, yaw = box_planar_pose(transform)
    assert (x, y) == pytest.approx((0.46, 0.02))
    assert abs(yaw) < 1e-9


def test_median_pose_rejects_outlier_and_wraps_yaw():
    pose = median_pose([(0.45, 0.01, math.pi - 0.02),
                        (5.0, 0.02, -math.pi + 0.02),
                        (0.46, 0.00, math.pi)])
    assert pose[0] == pytest.approx(0.46)
    assert pose[1] == pytest.approx(0.01)
    assert abs(abs(pose[2]) - math.pi) < 0.03
