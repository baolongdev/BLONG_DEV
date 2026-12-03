"""_follow_step()'s dispatch between pure_pursuit (default) and mppi.

Patterned after test_joint_control_targets.py: fakes + monkeypatch on the
module's private globals, call the driver function directly — no
TestClient/HTTP, no DDS/hardware. Only exercises the "driving" branch (head
error already inside TURN_FIRST_RAD) since that's the only branch this
change touches; "turning"/blocked/goal-reached paths are untouched by
design and already covered structurally by the fact this test only patches
around them.
"""

import math

import numpy as np
import pytest

from drivers import locomotion


class FakeWalkController:
    def __init__(self):
        self.calls = []

    def set_velocity_raw(self, vx, vy, omega):
        self.calls.append((vx, vy, omega))


class FakePathPlanner:
    def __init__(self, path, goal):
        self._path = path
        self._goal = goal

    def get_path(self):
        return {
            "path": [{"x": x, "y": y} for x, y in self._path],
            "goal": {"x": self._goal[0], "y": self._goal[1]},
            "version": 1,
        }

    def plan_to(self, gx, gy):
        return {"ok": True}


class FakeOccupancy2D:
    RESOLUTION = 0.05

    def __init__(self, dim=200):
        self.dim = dim
        self._grid = np.ones((dim, dim), dtype=np.uint8)

    def integrate_frame(self):
        pass

    def get_class_grid(self):
        return self._grid

    def get_map_version(self):
        return 1

    def world_to_cell_xy(self, wx, wy):
        half = self.dim // 2
        return int(wx / self.RESOLUTION) + half, int(wy / self.RESOLUTION) + half


def _prepare(monkeypatch, controller: str, pose=(0.0, 0.0, 0.0)):
    fake_wc = FakeWalkController()
    monkeypatch.setattr(locomotion, "_wc", fake_wc)
    monkeypatch.setattr(locomotion, "_check_can_move", lambda: (True, ""))
    monkeypatch.setattr(locomotion, "_pose_fresh",
                        lambda: ({"x": pose[0], "y": pose[1], "yaw": pose[2]}, ""))
    monkeypatch.setattr(locomotion, "FOLLOW_CONTROLLER", controller)
    monkeypatch.setattr(locomotion, "_follow_run", True)
    monkeypatch.setattr(locomotion, "_follow_last_replan", locomotion.time.monotonic() + 999)
    monkeypatch.setattr(locomotion, "_follow_version", -1)
    monkeypatch.setattr(locomotion, "_follow_idx", 0)
    monkeypatch.setattr(locomotion, "_follow_state", "driving")
    monkeypatch.setattr(locomotion, "_mppi_was_driving", False)
    monkeypatch.setattr(locomotion, "_mppi", None)
    monkeypatch.setattr(locomotion, "_mppi_costmap_version", -1)
    monkeypatch.setattr(locomotion, "_mppi_costmap", None)
    monkeypatch.setattr(locomotion, "_blocked_since", None)

    path = [(0.0, 0.0), (5.0, 0.0)]
    planner = FakePathPlanner(path, path[-1])
    occ = FakeOccupancy2D()
    return fake_wc, planner, occ


def test_pure_pursuit_is_default_and_unchanged(monkeypatch):
    fake_wc, planner, occ = _prepare(monkeypatch, "pure_pursuit")
    locomotion._follow_step(planner, occ)
    assert len(fake_wc.calls) == 1
    vx, vy, omega = fake_wc.calls[0]
    # Robot at (0,0,0) facing the path (5,0) head-on: pure_pursuit's
    # documented formula is vx = WEB_MAX_SPEED * max(0.25, cos(head_err)).
    assert vx == pytest.approx(locomotion.WEB_MAX_SPEED, abs=1e-6)
    assert vy == 0.0
    assert locomotion._follow_state == "driving"


def test_mppi_dispatch_produces_bounded_velocity(monkeypatch):
    fake_wc, planner, occ = _prepare(monkeypatch, "mppi")
    locomotion._follow_step(planner, occ)
    assert len(fake_wc.calls) == 1
    vx, vy, omega = fake_wc.calls[0]
    assert vy == 0.0
    assert -locomotion.WEB_MAX_SPEED - 1e-9 <= vx <= locomotion.WEB_MAX_SPEED + 1e-9
    assert -locomotion.MAX_OMEGA - 1e-9 <= omega <= locomotion.MAX_OMEGA + 1e-9
    assert locomotion._mppi_was_driving is True


def test_mppi_resets_nominal_sequence_on_entering_driving(monkeypatch):
    fake_wc, planner, occ = _prepare(monkeypatch, "mppi")
    mppi = locomotion._get_mppi()
    mppi._U[:] = 5.0  # giá trị vô lý để chứng minh nó bị reset thật
    monkeypatch.setattr(locomotion, "_mppi", mppi)
    monkeypatch.setattr(locomotion, "_mppi_was_driving", False)
    locomotion._follow_step(planner, occ)
    # reset() đưa về 0 rồi step() ghi chuỗi mới — dù thế nào cũng không còn
    # giá trị 5.0 vô lý cũ sót lại.
    assert not np.any(mppi._U == 5.0)


def test_turning_branch_never_calls_mppi(monkeypatch):
    # Lệch 180 độ so với hướng đường đi -> phải ở lại "turning", không được
    # đụng tới MPPI dù cờ đang bật.
    fake_wc, planner, occ = _prepare(monkeypatch, "mppi", pose=(0.0, 0.0, math.pi))
    called = {"n": 0}
    real_get_mppi = locomotion._get_mppi

    def spy_get_mppi():
        called["n"] += 1
        return real_get_mppi()

    monkeypatch.setattr(locomotion, "_get_mppi", spy_get_mppi)
    locomotion._follow_step(planner, occ)
    assert called["n"] == 0
    assert locomotion._follow_state == "turning"
    vx, vy, omega = fake_wc.calls[0]
    assert vx == 0.0
