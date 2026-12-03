"""goal_yaw round-trip (path_planner) + the new "aligning" terminal state
(_follow_step) added so Map2D's click-drag-to-set-heading feature has a
robot-side effect: turn in place to face goal_yaw after reaching position,
before reporting "reached". Patterned after
test_follow_controller_dispatch.py's fakes/monkeypatch style.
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
    """Robot already sitting exactly at the goal position — only heading
    is left to resolve, which is exactly the state _follow_step() sees the
    tick after GOAL_TOL_M is satisfied."""

    def __init__(self, goal_yaw):
        self._goal_yaw = goal_yaw

    def get_path(self):
        return {
            "path": [{"x": 0.0, "y": 0.0}, {"x": 2.0, "y": 0.0}],
            "goal": {"x": 2.0, "y": 0.0},
            "goal_yaw": self._goal_yaw,
            "version": 1,
        }

    def plan_to(self, gx, gy):
        return {"ok": True}


class FakeOccupancy2D:
    RESOLUTION = 0.05

    def integrate_frame(self):
        pass

    def get_class_grid(self):
        return np.ones((200, 200), dtype=np.uint8)

    def get_map_version(self):
        return 1

    def world_to_cell_xy(self, wx, wy):
        return int(wx / self.RESOLUTION) + 100, int(wy / self.RESOLUTION) + 100


def _prepare(monkeypatch, goal_yaw, pose_yaw):
    fake_wc = FakeWalkController()
    monkeypatch.setattr(locomotion, "_wc", fake_wc)
    monkeypatch.setattr(locomotion, "_check_can_move", lambda: (True, ""))
    # Robot is AT the goal position (2.0, 0.0) — only yaw may still differ.
    monkeypatch.setattr(locomotion, "_pose_fresh",
                        lambda: ({"x": 2.0, "y": 0.0, "yaw": pose_yaw}, ""))
    monkeypatch.setattr(locomotion, "_follow_run", True)
    monkeypatch.setattr(locomotion, "_follow_last_replan", locomotion.time.monotonic() + 999)
    monkeypatch.setattr(locomotion, "_follow_version", 1)
    monkeypatch.setattr(locomotion, "_follow_idx", 0)
    monkeypatch.setattr(locomotion, "_follow_state", "driving")
    monkeypatch.setattr(locomotion, "_blocked_since", None)
    planner = FakePathPlanner(goal_yaw)
    occ = FakeOccupancy2D()
    return fake_wc, planner, occ


def test_path_planner_round_trips_goal_yaw(monkeypatch):
    from drivers import path_planner

    class FakeOcc:
        RESOLUTION = 0.05

        def get_class_grid(self):
            return np.ones((200, 200), dtype=np.uint8)

        def world_to_cell_xy(self, wx, wy):
            return int(wx / self.RESOLUTION) + 100, int(wy / self.RESOLUTION) + 100

        def cell_to_world_xy(self, ix, iy):
            return (ix - 100) * self.RESOLUTION, (iy - 100) * self.RESOLUTION

        def get_map_version(self):
            return 1

    class FakeOdom:
        def get_pose(self):
            return {"valid": True, "x": 0.0, "y": 0.0}

    monkeypatch.setattr(path_planner, "occupancy_2d", FakeOcc())
    monkeypatch.setattr(path_planner, "odometry", FakeOdom())

    yaw = math.pi / 2
    result = path_planner.plan_to(1.0, 0.0, goal_yaw=yaw)
    assert result["ok"] is True
    assert result["goal_yaw"] == pytest.approx(yaw, abs=1e-4)

    info = path_planner.get_path()
    assert info["goal_yaw"] == pytest.approx(yaw, abs=1e-4)

    path_planner.clear()
    assert path_planner.get_path()["goal_yaw"] is None


def test_no_goal_yaw_reaches_immediately_like_before(monkeypatch):
    fake_wc, planner, occ = _prepare(monkeypatch, goal_yaw=None, pose_yaw=1.234)
    locomotion._follow_step(planner, occ)
    assert locomotion._follow_state == "reached"
    assert fake_wc.calls == [(0.0, 0.0, 0.0)]


def test_goal_yaw_mismatch_enters_aligning_and_turns_in_place(monkeypatch):
    fake_wc, planner, occ = _prepare(monkeypatch, goal_yaw=math.pi / 2, pose_yaw=0.0)
    locomotion._follow_step(planner, occ)
    assert locomotion._follow_state == "aligning"
    assert len(fake_wc.calls) == 1
    vx, vy, omega = fake_wc.calls[0]
    assert vx == 0.0 and vy == 0.0
    assert omega > 0.0  # phải quay CCW để từ 0 tới +90°
    assert abs(omega) <= locomotion.MAX_OMEGA + 1e-9


def test_goal_yaw_within_tolerance_reaches_immediately(monkeypatch):
    # Lệch nhỏ hơn GOAL_YAW_TOL_RAD — coi như đã đủ thẳng hướng, không cần quay thêm.
    tiny = locomotion.GOAL_YAW_TOL_RAD * 0.5
    fake_wc, planner, occ = _prepare(monkeypatch, goal_yaw=tiny, pose_yaw=0.0)
    locomotion._follow_step(planner, occ)
    assert locomotion._follow_state == "reached"
    assert fake_wc.calls == [(0.0, 0.0, 0.0)]


class RecordingPathPlanner:
    """Tracks every plan_to() call — used to catch the periodic-replan bug:
    _follow_step()'s "tính lại đường định kỳ" block used to call
    plan_to(x, y) with NO goal_yaw, which silently reset it to None (via
    plan_to()'s own default arg) well before the robot got anywhere near
    the goal — the reported symptom ("robot chỉ tới điểm đó thôi chứ không
    quay theo cái hướng") was exactly this: goal_yaw got wiped out by a
    replan cycle (every REPLAN_PERIOD_S=1.5s) long before arrival.
    """

    def __init__(self, path, goal_yaw):
        self._path = path
        self._goal_yaw = goal_yaw
        self.plan_to_calls = []

    def get_path(self):
        return {
            "path": [{"x": x, "y": y} for x, y in self._path],
            "goal": {"x": self._path[-1][0], "y": self._path[-1][1]},
            "goal_yaw": self._goal_yaw,
            "version": 1,
        }

    def plan_to(self, gx, gy, goal_yaw=None):
        self.plan_to_calls.append((gx, gy, goal_yaw))
        self._goal_yaw = goal_yaw  # mirror real path_planner.plan_to()'s default-overwrites
        return {"ok": True}


def test_periodic_replan_preserves_goal_yaw(monkeypatch):
    fake_wc = FakeWalkController()
    monkeypatch.setattr(locomotion, "_wc", fake_wc)
    monkeypatch.setattr(locomotion, "_check_can_move", lambda: (True, ""))
    # Robot còn xa đích (5.0, 0.0), đã thẳng hướng -> vào nhánh "driving",
    # CHƯA tới lúc "aligning". Chỉ đang test xem replan có giữ goal_yaw không.
    monkeypatch.setattr(locomotion, "_pose_fresh", lambda: ({"x": 0.0, "y": 0.0, "yaw": 0.0}, ""))
    monkeypatch.setattr(locomotion, "_follow_run", True)
    # Ép nhánh "tính lại đường định kỳ" chạy NGAY tick này.
    monkeypatch.setattr(locomotion, "_follow_last_replan", 0.0)
    monkeypatch.setattr(locomotion, "_follow_version", 1)
    monkeypatch.setattr(locomotion, "_follow_idx", 0)
    monkeypatch.setattr(locomotion, "_follow_state", "driving")
    monkeypatch.setattr(locomotion, "_blocked_since", None)

    planner = RecordingPathPlanner([(0.0, 0.0), (5.0, 0.0)], goal_yaw=math.pi / 2)
    occ = FakeOccupancy2D()
    locomotion._follow_step(planner, occ)

    assert planner.plan_to_calls, "expected the periodic replan to call plan_to()"
    _gx, _gy, replanned_yaw = planner.plan_to_calls[0]
    assert replanned_yaw == pytest.approx(math.pi / 2), (
        "replan wiped out goal_yaw — this is the exact bug reported: "
        "robot reaches the point but never turns to the requested heading"
    )
    assert planner.get_path()["goal_yaw"] == pytest.approx(math.pi / 2)


def test_aligning_converges_to_reached_over_repeated_ticks(monkeypatch):
    # Mô phỏng nhiều tick liên tiếp, tự cập nhật pose_yaw theo omega trả về,
    # giống cách _follow_loop() thật gọi _follow_step() ở 20 Hz.
    fake_wc = FakeWalkController()
    monkeypatch.setattr(locomotion, "_wc", fake_wc)
    monkeypatch.setattr(locomotion, "_check_can_move", lambda: (True, ""))
    monkeypatch.setattr(locomotion, "_follow_run", True)
    monkeypatch.setattr(locomotion, "_follow_last_replan", locomotion.time.monotonic() + 999)
    monkeypatch.setattr(locomotion, "_follow_version", 1)
    monkeypatch.setattr(locomotion, "_follow_idx", 0)
    monkeypatch.setattr(locomotion, "_follow_state", "driving")
    monkeypatch.setattr(locomotion, "_blocked_since", None)
    planner = FakePathPlanner(goal_yaw=math.pi)
    occ = FakeOccupancy2D()

    yaw = [0.0]
    dt = 1.0 / 20.0

    def pose_fresh():
        return {"x": 2.0, "y": 0.0, "yaw": yaw[0]}, ""

    monkeypatch.setattr(locomotion, "_pose_fresh", pose_fresh)

    for _ in range(200):
        locomotion._follow_step(planner, occ)
        if fake_wc.calls:
            _vx, _vy, omega = fake_wc.calls[-1]
            yaw[0] = locomotion._wrap_to_pi(yaw[0] + omega * dt)
        if locomotion._follow_state == "reached":
            break

    assert locomotion._follow_state == "reached"
    assert abs(locomotion._wrap_to_pi(math.pi - yaw[0])) <= locomotion.GOAL_YAW_TOL_RAD
