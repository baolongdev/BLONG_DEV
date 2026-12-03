"""nav2_map_coords.py — origin-aware costmap <-> world coordinate round trip.

Spec: DASHBOARD_NAV2_SYSTEMD_INTEGRATION.md §6. ROS indexing is
index = y_cell*width + x_cell; ROW-MAJOR from (0,0) — do not silently
redefine this to match a canvas's top-left origin. Any row flip for canvas
rendering happens exactly once, in the renderer, never here.
"""
import math


def cell_to_world(x_cell: int, y_cell: int, resolution: float,
                   origin_x: float, origin_y: float, theta: float) -> tuple:
    lx = (x_cell + 0.5) * resolution
    ly = (y_cell + 0.5) * resolution
    c, s = math.cos(theta), math.sin(theta)
    world_x = origin_x + c * lx - s * ly
    world_y = origin_y + s * lx + c * ly
    return world_x, world_y


def world_to_cell(world_x: float, world_y: float, resolution: float,
                   origin_x: float, origin_y: float, theta: float) -> tuple:
    dx, dy = world_x - origin_x, world_y - origin_y
    c, s = math.cos(-theta), math.sin(-theta)
    lx = c * dx - s * dy
    ly = s * dx + c * dy
    x_cell = int(math.floor(lx / resolution))
    y_cell = int(math.floor(ly / resolution))
    return x_cell, y_cell
