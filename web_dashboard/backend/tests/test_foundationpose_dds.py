"""foundationpose_dds.get_pose() — matrix->position/quaternion decomposition
and the freshness/validity gating that decides `running`. No live DDS
needed: directly sets the module's cached _status/_pose (same monkeypatch
style as test_goal_heading.py) instead of a real subscriber callback.
"""

import json
import math
import time

import numpy as np
import pytest

from drivers import foundationpose_dds as fp


IDENTITY_MATRIX = [
    [1.0, 0.0, 0.0, 0.12],
    [0.0, 1.0, 0.0, -0.08],
    [0.0, 0.0, 1.0, 0.94],
    [0.0, 0.0, 0.0, 1.0],
]


def _set_cache(monkeypatch, *, status, status_age_s, pose, pose_age_s):
    now = time.monotonic()
    monkeypatch.setattr(fp, "_status", status)
    monkeypatch.setattr(fp, "_status_ts", now - status_age_s)
    monkeypatch.setattr(fp, "_pose", pose)
    monkeypatch.setattr(fp, "_pose_ts", now - pose_age_s)


def test_no_data_yet_is_not_running(monkeypatch):
    _set_cache(monkeypatch, status=None, status_age_s=0.0, pose=None, pose_age_s=0.0)
    assert fp.get_pose() == {"running": False}


def test_identity_matrix_decomposes_to_zero_rotation(monkeypatch):
    _set_cache(
        monkeypatch,
        status={"pose_valid": True}, status_age_s=0.1,
        pose={"valid": True, "matrix": IDENTITY_MATRIX}, pose_age_s=0.1,
    )
    result = fp.get_pose()
    assert result["running"] is True
    assert result["position_m"] == pytest.approx([0.12, -0.08, 0.94])
    # No rotation -> identity quaternion (0,0,0,1).
    assert result["quaternion_xyzw"] == pytest.approx([0.0, 0.0, 0.0, 1.0])
    assert isinstance(result["pose_seq"], int)


def test_stale_status_blocks_running(monkeypatch):
    _set_cache(
        monkeypatch,
        status={"pose_valid": True}, status_age_s=fp.STALE_S + 1.0,
        pose={"valid": True, "matrix": IDENTITY_MATRIX}, pose_age_s=0.1,
    )
    assert fp.get_pose() == {"running": False}


def test_stale_pose_blocks_running(monkeypatch):
    _set_cache(
        monkeypatch,
        status={"pose_valid": True}, status_age_s=0.1,
        pose={"valid": True, "matrix": IDENTITY_MATRIX}, pose_age_s=fp.STALE_S + 1.0,
    )
    assert fp.get_pose() == {"running": False}


def test_status_pose_invalid_blocks_running(monkeypatch):
    _set_cache(
        monkeypatch,
        status={"pose_valid": False}, status_age_s=0.1,
        pose={"valid": True, "matrix": IDENTITY_MATRIX}, pose_age_s=0.1,
    )
    assert fp.get_pose() == {"running": False}


def test_pose_message_invalid_blocks_running(monkeypatch):
    # status says pose_valid=True but the pose message ITSELF says
    # valid=False — doc requires BOTH, this is the case that catches it.
    _set_cache(
        monkeypatch,
        status={"pose_valid": True}, status_age_s=0.1,
        pose={"valid": False, "matrix": IDENTITY_MATRIX}, pose_age_s=0.1,
    )
    assert fp.get_pose() == {"running": False}


def test_rotation_quaternion_round_trips_for_known_rotation():
    # 90 deg rotation about Z: quaternion (0,0,sin45,cos45).
    c, s = 0.0, 1.0  # 90 degrees
    r = np.array([
        [0.0, -1.0, 0.0],
        [1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0],
    ])
    qx, qy, qz, qw = fp._rotation_to_quaternion_xyzw(r)
    expected = math.sin(math.pi / 4)
    assert (qx, qy) == pytest.approx((0.0, 0.0), abs=1e-9)
    assert abs(qz) == pytest.approx(expected, abs=1e-9)
    assert abs(qw) == pytest.approx(expected, abs=1e-9)


def test_malformed_matrix_does_not_crash(monkeypatch):
    _set_cache(
        monkeypatch,
        status={"pose_valid": True}, status_age_s=0.1,
        pose={"valid": True, "matrix": [[1, 2, 3]]}, pose_age_s=0.1,
    )
    assert fp.get_pose() == {"running": False}


def _set_overlay(monkeypatch, *, data, age_s):
    now = time.monotonic()
    monkeypatch.setattr(fp, "_overlay_bytes", data)
    monkeypatch.setattr(fp, "_overlay_ts", now - age_s)


def test_overlay_none_when_never_received(monkeypatch):
    _set_overlay(monkeypatch, data=None, age_s=0.0)
    assert fp.get_overlay_jpeg() is None


def test_overlay_returned_when_fresh(monkeypatch):
    _set_overlay(monkeypatch, data=b"\xff\xd8fake-jpeg", age_s=0.1)
    assert fp.get_overlay_jpeg() == b"\xff\xd8fake-jpeg"


def test_overlay_none_when_stale(monkeypatch):
    _set_overlay(monkeypatch, data=b"\xff\xd8fake-jpeg", age_s=fp.OVERLAY_STALE_S + 1.0)
    assert fp.get_overlay_jpeg() is None


def test_overlay_available_independent_of_pose_validity(monkeypatch):
    # Ý chính của tính năng: xem được camera đang thấy gì NGAY CẢ khi tracking
    # đang mất dấu (status.pose_valid=False) — overlay không được gắn theo
    # điều kiện đó, khác hẳn get_pose().
    _set_cache(
        monkeypatch,
        status={"pose_valid": False}, status_age_s=0.1,
        pose={"valid": False, "matrix": IDENTITY_MATRIX}, pose_age_s=0.1,
    )
    _set_overlay(monkeypatch, data=b"\xff\xd8fake-jpeg", age_s=0.1)
    assert fp.get_pose() == {"running": False}
    assert fp.get_overlay_jpeg() == b"\xff\xd8fake-jpeg"


# --- send_command() — nút Reset (CameraPanel.jsx) ---------------------------
# touch() bị monkeypatch thành no-op ở các test dùng publisher giả — KHÔNG
# spawn thread DDS thật, chỉ kiểm tra logic build message + gating sẵn sàng.

class _FakeStringMsg:
    def __init__(self, data):
        self.data = data


class _FakePublisher:
    def __init__(self):
        self.written = []

    def Write(self, msg):
        self.written.append(msg)


def test_send_command_rejects_unknown_command():
    # Kiểm tra TRƯỚC touch()/publisher — không cần monkeypatch gì, không spawn thread.
    assert fp.send_command("fly-to-moon") == {
        "ok": False, "error": "lệnh không hợp lệ: 'fly-to-moon'",
    }


def test_send_command_publishes_when_ready(monkeypatch):
    monkeypatch.setattr(fp, "touch", lambda: None)
    fake_pub = _FakePublisher()
    monkeypatch.setattr(fp, "_control_pub", fake_pub)
    monkeypatch.setattr(fp, "_String_cls", _FakeStringMsg)

    result = fp.send_command("reset")

    assert result["ok"] is True
    assert result["command"] == "reset"
    assert result["command_id"].startswith("dashboard-")
    assert len(fake_pub.written) == 1
    payload = json.loads(fake_pub.written[0].data)
    assert payload == {"command": "reset", "command_id": result["command_id"]}


def test_send_command_gives_up_when_publisher_never_ready(monkeypatch):
    monkeypatch.setattr(fp, "touch", lambda: None)
    monkeypatch.setattr(fp, "_control_pub", None)
    monkeypatch.setattr(fp, "_String_cls", None)

    result = fp.send_command("reset", timeout_s=0.2)

    assert result["ok"] is False
    assert "chưa sẵn sàng" in result["error"]
