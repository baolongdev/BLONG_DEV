"""Synthetic geometry checks for the calibration fitter; no robot I/O."""

import csv
import importlib.util
import json
import math
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

import numpy as np


SCRIPT = Path(__file__).with_name("camera_body_calibration.py")
SPEC = importlib.util.spec_from_file_location("camera_body_calibration", SCRIPT)
cal = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cal)


def yaw_quaternion(angle):
    return [0.0, 0.0, math.sin(angle / 2), math.cos(angle / 2)]


def matrix_quaternion(rotation):
    # The synthetic camera pose has full 3D rotation.
    matrix = np.asarray(rotation)
    trace = np.trace(matrix)
    if trace > 0:
        scale = math.sqrt(trace + 1.0) * 2
        quaternion = [(matrix[2, 1] - matrix[1, 2]) / scale,
                      (matrix[0, 2] - matrix[2, 0]) / scale,
                      (matrix[1, 0] - matrix[0, 1]) / scale,
                      scale / 4]
    else:
        index = int(np.argmax(np.diag(matrix)))
        j, k = (index + 1) % 3, (index + 2) % 3
        scale = math.sqrt(1.0 + matrix[index, index] - matrix[j, j] - matrix[k, k]) * 2
        quaternion = [0.0, 0.0, 0.0, (matrix[k, j] - matrix[j, k]) / scale]
        quaternion[index] = scale / 4
        quaternion[j] = (matrix[j, index] + matrix[index, j]) / scale
        quaternion[k] = (matrix[k, index] + matrix[index, k]) / scale
    return quaternion


def multiply_quaternions(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [aw*bx + ax*bw + ay*bz - az*by,
            aw*by - ax*bz + ay*bw + az*bx,
            aw*bz + ax*by - ay*bx + az*bw,
            aw*bw - ax*bx - ay*by - az*bz]


class CameraBodyCalibrationTests(unittest.TestCase):
    def test_holdout_recovers_known_transform(self):
        roll_q = [math.sin(0.1 / 2), 0.0, 0.0, math.cos(0.1 / 2)]
        pitch_q = [0.0, math.sin(-0.2 / 2), 0.0, math.cos(-0.2 / 2)]
        full_q = multiply_quaternions(yaw_quaternion(0.3), multiply_quaternions(pitch_q, roll_q))
        true_base_camera = cal.pose_matrix([0.06, -0.02, 1.25], full_q)
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            path = directory / "pairs.csv"
            with path.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=cal.FIELDS)
                writer.writeheader()
                for index, (xyz, yaw) in enumerate([
                    ([0.7, 0.1, 0.4], 0.0),
                    ([0.9, -0.1, 0.4], -0.2),
                    ([0.8, 0.2, 0.4], 0.25),
                ], start=1):
                    base_box = cal.pose_matrix(xyz, yaw_quaternion(yaw))
                    camera_box = cal.invert(true_base_camera) @ base_box
                    writer.writerow({
                        "sample_id": f"S{index}", "setup_id": f"CAL0{index}",
                        "head_posture_id": "FIXED_01", "base_box_yaw_method": "surveyed_angle",
                        "source_time_ns": index,
                        "host_receive_time_ns": index, "camera_frame": "camera_color_optical_frame",
                        "survey_uncertainty_mm": 2.0,
                        "odom_source_time_ns": index, "odom_skew_ms": 0.0,
                        "odom_z_m": 0.75, "odom_qx": 0.0, "odom_qy": 0.0,
                        "odom_qz": 0.0, "odom_qw": 1.0,
                        "base_box_x_m": xyz[0], "base_box_y_m": xyz[1], "base_box_z_m": xyz[2],
                        "base_box_qx": 0, "base_box_qy": 0,
                        "base_box_qz": yaw_quaternion(yaw)[2],
                        "base_box_qw": yaw_quaternion(yaw)[3],
                        "camera_box_x_m": camera_box[0, 3],
                        "camera_box_y_m": camera_box[1, 3],
                        "camera_box_z_m": camera_box[2, 3],
                        "camera_box_qx": matrix_quaternion(camera_box[:3, :3])[0],
                        "camera_box_qy": matrix_quaternion(camera_box[:3, :3])[1],
                        "camera_box_qz": matrix_quaternion(camera_box[:3, :3])[2],
                        "camera_box_qw": matrix_quaternion(camera_box[:3, :3])[3],
                    })
            output = directory / "fit"
            cal.fit(Namespace(input=[path], holdout_setup="CAL03", output_dir=output))
            result = json.loads((output / "candidate_extrinsic.json").read_text())
            estimated = np.asarray(result["base_T_camera_color_optical_frame"])
            self.assertLess(np.linalg.norm(estimated[:3, 3] - true_base_camera[:3, 3]), 1e-9)
            self.assertLess(cal.rotation_error_deg(
                estimated[:3, :3], true_base_camera[:3, :3]), 1e-5)
            self.assertEqual(result["status"], "candidate_unvalidated")
            self.assertLess(result["holdout_translation_error_mm"]["max"], 1e-6)
            point_output = directory / "fit_points"
            cal.fit_points(Namespace(input=[path], holdout_setup="CAL03",
                                     output_dir=point_output))
            point_result = json.loads((point_output / "candidate_extrinsic.json").read_text())
            point_estimate = np.asarray(point_result["base_T_camera_color_optical_frame"])
            self.assertLess(np.linalg.norm(
                point_estimate[:3, 3] - true_base_camera[:3, 3]), 1e-9)
            self.assertLess(point_result["holdout_translation_error_mm"]["max"], 1e-6)

    def test_bad_quaternion_is_rejected(self):
        with self.assertRaises(ValueError):
            cal.pose_matrix([0, 0, 0], [0, 0, 0, 0])

    def test_training_setups_have_equal_weight_despite_frame_count(self):
        first = np.eye(4)
        second = np.eye(4)
        second[0, 3] = 1.0
        rows = [{"setup_id": "CAL01", "base_T_camera": first}]
        rows += [{"setup_id": "CAL02", "base_T_camera": second} for _ in range(100)]
        estimate, setup_transforms = cal.fit_setup_weighted(rows)
        self.assertEqual(len(setup_transforms), 2)
        self.assertAlmostEqual(estimate[0, 3], 0.5)


if __name__ == "__main__":
    unittest.main()
