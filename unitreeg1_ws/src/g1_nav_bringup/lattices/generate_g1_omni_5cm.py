#!/usr/bin/env python3
"""Generate cell-sized holonomic primitives for short G1 approach goals."""
import json
import math
from pathlib import Path


def generate():
    # Match Humble's non-uniform 16 heading bins, while permitting all eight
    # neighboring Cartesian cells without changing the robot's heading.
    headings = [math.atan2(y, x) % (2 * math.pi) for x, y in (
        (2, 0), (2, 1), (1, 1), (1, 2), (0, 2), (-1, 2), (-1, 1), (-2, 1),
        (-2, 0), (-2, -1), (-1, -1), (-1, -2), (0, -2), (1, -2), (1, -1), (2, -1))]
    primitives = []
    def add(start, end, length, poses, left=True):
        primitives.append({
            "trajectory_id": len(primitives), "start_angle_index": start,
            "end_angle_index": end, "left_turn": left, "trajectory_radius": 0.0,
            "trajectory_length": length, "arc_length": 0.0,
            "straight_length": length, "poses": poses,
        })
    for index, heading in enumerate(headings):
        for dx, dy in ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0),
                       (-1, -1), (0, -1), (1, -1)):
            # Midpoint samples limit the spacing to <= 3.54 cm diagonally.
            x, y = dx * .05, dy * .05
            add(index, index, math.hypot(x, y),
                [[x / 2, y / 2, heading], [x, y, heading]])
        for direction in (-1, 1):
            end = (index + direction) % len(headings)
            delta = (headings[end] - heading + math.pi) % (2 * math.pi) - math.pi
            samples = math.ceil(abs(delta) / .08)
            poses = [[0.0, 0.0, (heading + delta * step / samples) % (2 * math.pi)]
                     for step in range(samples + 1)]
            add(index, end, 0.0, poses, direction > 0)
    return {"version": 1.0, "date_generated": "2026-11-08", "lattice_metadata": {
        "motion_model": "omni", "turning_radius": .4, "grid_resolution": .05,
        "stopping_threshold": 5, "num_of_headings": len(headings),
        "heading_angles": headings, "number_of_trajectories": len(primitives),
    }, "primitives": primitives}


if __name__ == "__main__":
    Path(__file__).with_name("g1_omni_5cm.json").write_text(
        json.dumps(generate(), indent=2) + "\n")
