import time

from drivers import joint_control


class FakeArmController:
    def __init__(self):
        self.calls = []

    def go_pose(self, targets, duration_s, warn, should_abort):
        self.calls.append({
            "targets": dict(targets),
            "duration_s": duration_s,
            "warn": warn,
            "should_abort": should_abort,
        })
        return True


def prepare_driver(monkeypatch):
    fake = FakeArmController()
    ids = list(range(15, 29))
    monkeypatch.setattr(joint_control, "_ArmJointController", object)
    monkeypatch.setattr(joint_control, "_ctrl", fake)
    monkeypatch.setattr(joint_control, "_engaged", True)
    monkeypatch.setattr(joint_control, "_busy", False)
    monkeypatch.setattr(joint_control, "_last_op", None)
    monkeypatch.setattr(joint_control, "_last_result", None)
    monkeypatch.setattr(joint_control, "_pose_abort", None)
    monkeypatch.setattr(joint_control, "_ramp_abort", {})
    monkeypatch.setattr(joint_control, "ARM_JOINT_IDS", ids)
    monkeypatch.setattr(joint_control, "JOINT_LIMITS", {i: (-1.0, 1.0) for i in ids})
    monkeypatch.setattr(joint_control, "_fsm_gate", lambda: (True, 500, ""))
    return fake


def wait_motion_done():
    deadline = time.time() + 1.0
    while joint_control._busy and time.time() < deadline:
        time.sleep(0.01)
    assert joint_control._busy is False


def test_goto_targets_runs_one_synchronized_pose(monkeypatch):
    fake = prepare_driver(monkeypatch)

    result = joint_control.goto_targets({15: 0.25, 16: -0.4, 18: 0.7}, duration_s=1.2)
    assert result["ok"] is True
    wait_motion_done()

    assert len(fake.calls) == 1
    assert fake.calls[0]["targets"] == {15: 0.25, 16: -0.4, 18: 0.7}
    assert fake.calls[0]["duration_s"] == 1.2
    assert callable(fake.calls[0]["should_abort"])
    assert joint_control._last_result["ok"] is True


def test_goto_targets_clamps_limits_and_duration(monkeypatch):
    fake = prepare_driver(monkeypatch)

    result = joint_control.goto_targets({15: 99, 16: -99}, duration_s=0.1)
    assert result["ok"] is True
    wait_motion_done()

    assert fake.calls[0]["targets"] == {15: 1.0, 16: -1.0}
    assert fake.calls[0]["duration_s"] == joint_control.MIN_POSE_DURATION_S


def test_goto_targets_rejects_non_arm_joint(monkeypatch):
    prepare_driver(monkeypatch)
    result = joint_control.goto_targets({3: 0.2})
    assert result["ok"] is False
    assert "không hợp lệ" in result["error"]


class FakePoseStore:
    _shared = {}

    def put_pose(self, name, qmap, *, note=""):
        FakePoseStore._shared[name] = dict(qmap)

    def get_pose_qmap(self, name):
        return FakePoseStore._shared.get(name)

    def list_poses(self):
        return list(FakePoseStore._shared.keys())

    def delete_pose(self, name):
        return FakePoseStore._shared.pop(name, None) is not None


def prepare_pose_store(monkeypatch):
    FakePoseStore._shared = {}
    monkeypatch.setattr(joint_control, "_import_pose_store", lambda: FakePoseStore)


def test_save_pose_with_targets_persists_without_engage(monkeypatch):
    prepare_driver(monkeypatch)
    prepare_pose_store(monkeypatch)
    monkeypatch.setattr(joint_control, "_engaged", False)

    result = joint_control.save_pose("slot-test", {15: 0.3, 16: -0.2})
    assert result["ok"] is True
    assert result["name"] == "slot-test"

    stored = FakePoseStore._shared["slot-test"]
    assert stored[15] == 0.3
    assert stored[16] == -0.2
    assert stored[18] == 0.0  # khớp không có trong targets mặc định 0.0


def test_save_pose_with_targets_clamps_to_limits(monkeypatch):
    prepare_driver(monkeypatch)
    prepare_pose_store(monkeypatch)

    result = joint_control.save_pose("slot-clamp", {15: 99, 16: -99})
    assert result["ok"] is True
    stored = FakePoseStore._shared["slot-clamp"]
    assert stored[15] == 1.0
    assert stored[16] == -1.0


def test_save_pose_with_targets_rejects_non_arm_joint(monkeypatch):
    prepare_driver(monkeypatch)
    prepare_pose_store(monkeypatch)

    result = joint_control.save_pose("slot-bad", {3: 0.2})
    assert result["ok"] is False
    assert "không hợp lệ" in result["error"]


def test_save_pose_requires_name(monkeypatch):
    prepare_driver(monkeypatch)
    prepare_pose_store(monkeypatch)

    result = joint_control.save_pose("  ", {15: 0.1})
    assert result["ok"] is False


def test_save_pose_without_targets_requires_engage_and_uses_measured(monkeypatch):
    prepare_driver(monkeypatch)
    prepare_pose_store(monkeypatch)
    monkeypatch.setattr(joint_control, "_engaged", False)

    blocked = joint_control.save_pose("live-pose")
    assert blocked["ok"] is False
    assert "engage" in blocked["error"]

    monkeypatch.setattr(joint_control, "_engaged", True)
    fake_ctrl = joint_control._ctrl
    fake_ctrl.get_measured_q = lambda: {15: 0.42, 16: -0.1}
    result = joint_control.save_pose("live-pose")
    assert result["ok"] is True
    stored = FakePoseStore._shared["live-pose"]
    assert stored[15] == 0.42
    assert stored[16] == -0.1
    assert stored[18] == 0.0
