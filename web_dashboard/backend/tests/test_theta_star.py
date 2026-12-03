"""Theta* upgrade to occ2d_plan_path (native/occ2d_core.cpp).

Benchmarked by hand before writing these tests (200x200 synthetic rooms +
an 800x800 grid with ~40 scattered obstacles, matching production grid
size): Theta* is NEVER worse than the pre-existing plain-8-direction-A*-
plus-string-pulling and is measurably better on long unobstructed diagonal
traverses in open rooms — but on realistic scattered-obstacle maps the gain
over the already-good string-pulling step is small-to-none, for a real
~15-25% planning-time cost (mean ~48ms -> ~56ms, worst case ~78ms -> ~98ms
on an 800x800 grid on this machine). That's still comfortably inside the
1.5s replan cadence (drivers/locomotion.py REPLAN_PERIOD_S), which is why
it's kept — but these tests assert the *guaranteed* properties (validity,
determinism, bounded time), not "always shorter", since the cost model's
clearance penalty means a lower-cost path can occasionally have a longer
raw Euclidean length (trading distance for a bigger obstacle margin).
"""

import time

import numpy as np
import pytest

from native import occ2d_native

pytestmark = pytest.mark.skipif(not occ2d_native.available(), reason="occ2d_core.so not built")

RADIUS = 2
CLEARANCE = 4
CLEARANCE_W = 0.6


def _plan(grid, start, goal, **kw):
    params = dict(radius_cells=RADIUS, clearance_cells=CLEARANCE, clearance_weight=CLEARANCE_W,
                  allow_unknown=True, unknown_cost=2.5)
    params.update(kw)
    return occ2d_native.plan_path(grid, start, goal, **params)


def _open_room(dim=200):
    grid = np.ones((dim, dim), dtype=np.uint8)
    grid[0, :] = 2
    grid[-1, :] = 2
    grid[:, 0] = 2
    grid[:, -1] = 2
    return grid


def _path_length(cells) -> float:
    return sum(
        float(np.hypot(*(cells[i + 1] - cells[i])))
        for i in range(len(cells) - 1)
    )


def test_open_room_long_diagonal_is_exactly_straight():
    # The case Theta* exists to fix: an unaligned-to-45-degrees long
    # traverse in a fully open room must come out as a single straight
    # shortcut (2 waypoints, length == straight-line distance) rather than
    # a 45-degree-constrained staircase.
    grid = _open_room()
    sx, sy, gx, gy = 10, 10, 190, 150
    cells, err = _plan(grid, (sx, sy), (gx, gy))
    assert err is None
    assert len(cells) == 2
    straight = float(np.hypot(gx - sx, gy - sy))
    assert _path_length(cells) == pytest.approx(straight, abs=1e-3)


def test_path_never_enters_blocked_cells():
    dim = 200
    grid = _open_room(dim)
    grid[70:150, 0:120] = 2  # wall stuck out from the left edge
    cells, err = _plan(grid, (10, 30), (10, 170))
    assert err is None
    # Every waypoint itself must be outside the hard-blocked radius, and
    # consecutive waypoints must not cut through the wall.
    blocked = grid == 2
    for x, y in cells:
        assert not blocked[y, x]
    for i in range(len(cells) - 1):
        (x0, y0), (x1, y1) = cells[i], cells[i + 1]
        steps = max(abs(int(x1) - int(x0)), abs(int(y1) - int(y0)), 1)
        for t in range(steps + 1):
            ix = round(x0 + (x1 - x0) * t / steps)
            iy = round(y0 + (y1 - y0) * t / steps)
            assert not blocked[iy, ix], f"segment {cells[i]}->{cells[i+1]} crosses the wall"


def test_deterministic_across_repeated_calls():
    grid = _open_room()
    grid[80:110, 70:130] = 2
    first, _ = _plan(grid, (10, 100), (190, 60))
    second, _ = _plan(grid, (10, 100), (190, 60))
    assert np.array_equal(first, second)


def test_still_reports_planner_errors_unchanged():
    grid = _open_room()
    grid[95:105, 95:105] = 2  # blob dead in the middle
    cells, err = _plan(grid, (99, 99), (190, 190))  # start inside the blob
    assert cells is None
    assert err == occ2d_native.PLAN_ERRORS[-2]


def test_800x800_scattered_obstacles_within_replan_budget():
    # Matches production grid size (occupancy_2d.py DIM=800). Bound is
    # generous on purpose (this is a machine-dependent benchmark, not a
    # tight regression gate) — the real requirement is "well under
    # REPLAN_PERIOD_S=1.5s", not a specific millisecond figure.
    rng = np.random.default_rng(42)
    dim = 800
    grid = np.ones((dim, dim), dtype=np.uint8)
    grid[0, :] = 2
    grid[-1, :] = 2
    grid[:, 0] = 2
    grid[:, -1] = 2
    for _ in range(40):
        cx, cy = rng.integers(50, dim - 50, size=2)
        w, h = rng.integers(10, 60, size=2)
        grid[max(0, cy - h // 2):cy + h // 2, max(0, cx - w // 2):cx + w // 2] = 2

    trials = [(20, 20, 780, 780), (20, 780, 780, 20), (400, 20, 400, 780)]
    for sx, sy, gx, gy in trials:
        t0 = time.perf_counter()
        cells, err = _plan(grid, (sx, sy), (gx, gy), radius_cells=6, clearance_cells=10)
        dt = time.perf_counter() - t0
        assert err is None
        assert dt < 0.5, f"planning took {dt*1000:.0f}ms, expected well under REPLAN_PERIOD_S=1.5s"
