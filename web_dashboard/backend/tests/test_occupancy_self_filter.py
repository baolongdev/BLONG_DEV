"""SELF_FILTER_RADIUS_M — vật đang cầm trên tay (thùng gắp bằng box_grip_ik)
đứng rất gần cảm biến LiDAR, trong đúng lát Z_MIN..Z_MAX quét được, nên trước
đây bị vẽ thành ô "occupied" ngay sát robot — path_planner đọc đúng ô robot
đang đứng thấy bị chặn, báo nhầm "robot đang quá sát vật cản". Test này gọi
integrate_frame() thật (không mock nó) với điểm giả lập gần/xa cảm biến.
"""

import numpy as np

from drivers import livox_ros2, occupancy_2d, robot_frame


def _fake_pose():
    return {"valid": True, "odom_ok": True, "x": 0.0, "y": 0.0, "yaw": 0.0}


def test_near_point_excluded_far_point_kept(monkeypatch):
    occupancy_2d.reset()
    z = (occupancy_2d.Z_MIN + occupancy_2d.Z_MAX) / 2.0  # giữa lát quét

    near_xy = (0.2, 0.0)  # < SELF_FILTER_RADIUS_M mặc định 0.5 — vật cầm trên tay
    far_xy = (0.0, 1.5)   # ngoài bán kính — vật cản thật

    fake_frame = np.zeros((1, 3), dtype=np.float64)  # nội dung không quan trọng — to_world() bị mock
    monkeypatch.setattr(livox_ros2, "get_frames_since", lambda last_seq: ([(fake_frame, 0.0)], 1))

    world_points = np.array([
        [near_xy[0], near_xy[1], z],
        [far_xy[0], far_xy[1], z],
    ], dtype=np.float64)
    sensor_origin = np.array([0.0, 0.0, z], dtype=np.float64)
    monkeypatch.setattr(robot_frame, "to_world", lambda pts, **kw: (world_points, sensor_origin, _fake_pose()))

    changed = occupancy_2d.integrate_frame()
    assert changed is True

    grid = occupancy_2d.get_class_grid()
    near_ix, near_iy = occupancy_2d.world_to_cell_xy(*near_xy)
    far_ix, far_iy = occupancy_2d.world_to_cell_xy(*far_xy)

    # Điểm gần (giả lập thùng đang cầm) KHÔNG được vẽ thành occupied.
    assert grid[near_iy, near_ix] != 2
    # Điểm xa (vật cản thật) VẪN được vẽ thành occupied — self-filter không
    # ăn luôn cả vật cản thật ở ngoài bán kính.
    assert grid[far_iy, far_ix] == 2

    occupancy_2d.reset()


def test_imu_only_fallback_pose_is_rejected_not_integrated(monkeypatch):
    """IMU-only poses lack x/y and must not enter the accumulated map."""
    occupancy_2d.reset()
    z = (occupancy_2d.Z_MIN + occupancy_2d.Z_MAX) / 2.0

    fake_frame = np.zeros((1, 3), dtype=np.float64)
    monkeypatch.setattr(livox_ros2, "get_frames_since", lambda last_seq: ([(fake_frame, 0.0)], 1))

    world_points = np.array([[3.0, 0.0, z]], dtype=np.float64)  # would land at a "real" wall
    sensor_origin = np.array([0.0, 0.0, z], dtype=np.float64)
    fallback_pose = {"valid": True, "odom_ok": False, "x": 0.0, "y": 0.0, "yaw": 1.2}
    monkeypatch.setattr(robot_frame, "to_world", lambda pts, **kw: (world_points, sensor_origin, fallback_pose))

    changed = occupancy_2d.integrate_frame()
    assert changed is False

    grid = occupancy_2d.get_class_grid()
    assert int(np.count_nonzero(grid == 2)) == 0  # nothing was written to the map

    occupancy_2d.reset()


def test_set_z_range_updates_self_filter_radius():
    original = occupancy_2d.SELF_FILTER_RADIUS_M
    try:
        result = occupancy_2d.set_z_range(self_filter_radius_m=0.3)
        assert result["ok"] is True
        assert result["self_filter_radius_m"] == 0.3
        assert occupancy_2d.SELF_FILTER_RADIUS_M == 0.3
        assert occupancy_2d.get_status()["self_filter_radius_m"] == 0.3

        bad = occupancy_2d.set_z_range(self_filter_radius_m=5.0)
        assert bad["ok"] is False
    finally:
        occupancy_2d.set_z_range(self_filter_radius_m=original)
