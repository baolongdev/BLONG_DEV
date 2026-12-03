import math

import numpy as np
import pytest

from drivers.mppi_follow import MPPIFollower, _point_segment_progress, _wrap_to_pi


def _seeded(**kw):
    return MPPIFollower(rng=np.random.default_rng(1234), **kw)


def test_wrap_to_pi():
    assert _wrap_to_pi(np.array([0.0])) == pytest.approx(0.0)
    assert _wrap_to_pi(np.array([math.pi + 0.1])) == pytest.approx(-math.pi + 0.1)
    assert _wrap_to_pi(np.array([-math.pi - 0.1])) == pytest.approx(math.pi - 0.1)


def test_point_segment_progress_on_straight_line():
    seg_a = np.array([[0.0, 0.0]])
    seg_b = np.array([[10.0, 0.0]])
    cum = np.array([0.0])
    dist, tangent, progress = _point_segment_progress(
        np.array([5.0]), np.array([1.0]), seg_a, seg_b, cum)
    assert dist[0] == pytest.approx(1.0)
    assert tangent[0] == pytest.approx(0.0)
    assert progress[0] == pytest.approx(5.0)


def test_straight_clear_path_converges_forward_with_low_lateral_error():
    mppi = _seeded(k=300, horizon=15, dt=0.1, v_max=0.3, omega_max=0.5)
    path = [(0.0, 0.0), (5.0, 0.0)]
    x, y, yaw = 0.0, 0.0, 0.0
    for _ in range(40):
        vx, omega, _info = mppi.step((x, y, yaw), path)
        x += vx * math.cos(yaw) * mppi.dt
        y += vx * math.sin(yaw) * mppi.dt
        yaw = (yaw + omega * mppi.dt + math.pi) % (2 * math.pi) - math.pi
    assert x > 1.0, f"expected forward progress along +x, got x={x}"
    assert abs(y) < 0.3, f"expected small lateral drift on a straight path, got y={y}"


def test_no_obstacle_cost_fn_does_not_crash():
    mppi = _seeded(k=50, horizon=10)
    vx, omega, info = mppi.step((0.0, 0.0, 0.0), [(0.0, 0.0), (3.0, 0.0)], obstacle_cost_fn=None)
    assert isinstance(vx, float) and isinstance(omega, float)
    assert "cost_min" in info


def test_obstacle_ahead_stops_short_instead_of_advancing():
    # Vật cản nằm ĐÚNG trên đường thẳng phía trước (không có lối vòng nào
    # khác trên con đường thẳng này) — hành vi đúng là CHẬM/DỪNG trước vật
    # cản, không phải lao qua. So sánh closed-loop (nhiều tick, giống cách
    # _follow_step thật sự gọi) một đường có vật cản chắn ngay phía trước
    # với cùng đường KHÔNG có vật cản: bên có vật cản phải tiến được ít hơn
    # hẳn. Dùng closed-loop thay vì một lần step() vì tầm với của MỘT lần
    # rollout (v_max * horizon * dt ~ vài chục cm) quá ngắn để chạm một vật
    # cản đặt xa — cần vài chục tick để nomimal control "học" tiến lên rồi
    # mới có gì để so sánh.
    path = [(0.0, 0.0), (5.0, 0.0)]

    def obstacle_cost_fn(xs, ys):
        d = np.hypot(xs - 0.6, ys - 0.0)
        return np.where(d < 0.2, 800.0, 0.0)

    def run(obstacle):
        mppi = _seeded(k=400, horizon=20, dt=0.1, w_obstacle=3.0)
        x, y, yaw = 0.0, 0.0, 0.0
        for _ in range(35):
            vx, omega, _info = mppi.step((x, y, yaw), path, obstacle_cost_fn=obstacle)
            x += vx * math.cos(yaw) * mppi.dt
            y += vx * math.sin(yaw) * mppi.dt
            yaw = (yaw + omega * mppi.dt + math.pi) % (2 * math.pi) - math.pi
        return x

    x_blocked = run(obstacle_cost_fn)
    x_clear = run(None)
    assert x_blocked < x_clear - 0.3, (
        f"expected the obstacle to hold the robot back well short of the "
        f"obstacle-free run (blocked x={x_blocked:.3f}, clear x={x_clear:.3f})"
    )
    # Và không được lao QUA vật cản (tâm robot phải dừng trước rìa 0.6-0.2).
    assert x_blocked < 0.5


def test_warm_start_shift_preserves_sequence_length():
    mppi = _seeded(k=40, horizon=12)
    path = [(0.0, 0.0), (4.0, 0.0)]
    before = mppi._U.copy()
    assert before.shape == (12, 2)
    mppi.step((0.0, 0.0, 0.0), path)
    assert mppi._U.shape == (12, 2)
    mppi.reset()
    assert np.all(mppi._U == 0.0)


def test_v_and_omega_stay_within_limits():
    mppi = _seeded(k=200, horizon=15, v_max=0.3, omega_max=0.5, sigma_v=2.0, sigma_omega=3.0)
    path = [(0.0, 0.0), (5.0, 5.0)]
    for _ in range(10):
        vx, omega, _ = mppi.step((0.0, 0.0, 0.7), path)
        assert -0.3 - 1e-9 <= vx <= 0.3 + 1e-9
        assert -0.5 - 1e-9 <= omega <= 0.5 + 1e-9


def test_requires_at_least_two_path_points():
    mppi = _seeded(k=10, horizon=5)
    with pytest.raises(ValueError):
        mppi.step((0.0, 0.0, 0.0), [(0.0, 0.0)])
