import math
from drivers.nav2_map_coords import cell_to_world, world_to_cell

def test_round_trip_no_rotation():
    wx, wy = cell_to_world(10, 20, resolution=0.05, origin_x=-5.0, origin_y=-3.0, theta=0.0)
    cx, cy = world_to_cell(wx, wy, resolution=0.05, origin_x=-5.0, origin_y=-3.0, theta=0.0)
    assert (cx, cy) == (10, 20)

def test_round_trip_with_rotation():
    theta = math.pi / 4
    wx, wy = cell_to_world(7, 3, resolution=0.1, origin_x=1.0, origin_y=2.0, theta=theta)
    cx, cy = world_to_cell(wx, wy, resolution=0.1, origin_x=1.0, origin_y=2.0, theta=theta)
    assert (cx, cy) == (7, 3)

def test_cell_zero_zero_is_half_cell_from_origin_no_rotation():
    wx, wy = cell_to_world(0, 0, resolution=0.1, origin_x=0.0, origin_y=0.0, theta=0.0)
    assert math.isclose(wx, 0.05) and math.isclose(wy, 0.05)
