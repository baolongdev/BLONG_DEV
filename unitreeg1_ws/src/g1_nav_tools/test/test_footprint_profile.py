import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "footprint_profile.py"
SPEC = importlib.util.spec_from_file_location("footprint_profile", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_profiles_preserve_robot_rear_and_expand_only_payload_sides():
    robot = MODULE.PROFILES["robot"]
    carrying = MODULE.PROFILES["carrying"]
    assert robot == (
        (0.25, 0.275), (-0.25, 0.275),
        (-0.25, -0.275), (0.25, -0.275),
    )
    assert max(x for x, _ in carrying) == 0.45
    assert min(x for x, _ in carrying) == -0.25
    assert max(y for _, y in carrying) == 0.30
    assert min(y for _, y in carrying) == -0.30


def test_alignment_profile_preserves_rear_and_pre_approach_width():
    robot = MODULE.PROFILES["robot"]
    alignment = MODULE.PROFILES["alignment"]
    assert max(x for x, _ in alignment) == 0.10
    assert min(x for x, _ in alignment) == min(x for x, _ in robot) == -0.25
    assert max(y for _, y in alignment) == 0.25
    assert min(y for _, y in alignment) == -0.25


def test_polygon_message_has_planar_points():
    message = MODULE.polygon_message("carrying")
    assert [(point.x, point.y, point.z) for point in message.points] == [
        (0.45, 0.30, 0.0),
        (-0.25, 0.30, 0.0),
        (-0.25, -0.30, 0.0),
        (0.45, -0.30, 0.0),
    ]


def test_payload_refresh_waits_for_both_maps(monkeypatch):
    callbacks, destroyed, cleared = {}, [], []
    def client(_type, name):
        def request(_request):
            cleared.append(name)
            return SimpleNamespace(done=lambda: True, result=lambda: object())
        return SimpleNamespace(wait_for_service=lambda **k: True, call_async=request)
    def subscribe(_type, topic, callback, _depth):
        callbacks[topic] = callback
        return topic
    fake = SimpleNamespace(create_client=client, create_subscription=subscribe,
                           destroy_subscription=destroyed.append)
    monkeypatch.setattr(MODULE.rclpy, "spin_until_future_complete", lambda *a, **k: None)
    monkeypatch.setattr(MODULE.rclpy, "ok", lambda: True)
    spins = []
    def spin(*args, **kwargs):
        spins.append(True)
        for callback in callbacks.values():
            callback(object())
    monkeypatch.setattr(MODULE.rclpy, "spin_once", spin)
    ok, _ = MODULE.ProfilePublisher.refresh_costmaps(fake, .1)
    assert ok
    assert len(spins) == 2  # two updates on EACH stream, not a fixed sleep
    assert len(cleared) == 2 and len(destroyed) == 2


def test_payload_refresh_rejects_missing_global_updates(monkeypatch):
    callbacks = {}
    client = SimpleNamespace(wait_for_service=lambda **k: True,
        call_async=lambda r: SimpleNamespace(done=lambda: True, result=lambda: object()))
    def subscribe(_type, topic, callback, _depth):
        callbacks[topic] = callback
        return topic
    fake = SimpleNamespace(create_client=lambda *a: client, create_subscription=subscribe,
                           destroy_subscription=lambda *a: None)
    monkeypatch.setattr(MODULE.rclpy, "spin_until_future_complete", lambda *a, **k: None)
    monkeypatch.setattr(MODULE.rclpy, "ok", lambda: True)
    monkeypatch.setattr(MODULE.rclpy, "spin_once", lambda *a, **k:
        callbacks["/local_costmap/costmap_raw"](object()))
    ok, detail = MODULE.ProfilePublisher.refresh_costmaps(fake, .01)
    assert not ok and "fresh" in detail


def test_payload_profile_parameters_match_dynamic_polygon(monkeypatch):
    applied = []
    def client(_type, name):
        def request(req):
            applied.append((name, req.parameters[0]))
            return SimpleNamespace(done=lambda: True, result=lambda: SimpleNamespace(
                results=[SimpleNamespace(successful=True)]))
        return SimpleNamespace(wait_for_service=lambda **k: True, call_async=request)
    fake = SimpleNamespace(create_client=client)
    monkeypatch.setattr(MODULE.rclpy, "spin_until_future_complete", lambda *a, **k: None)
    assert MODULE.ProfilePublisher.sync_footprint_parameters(fake, "carrying", .1)[0]
    assert len(applied) == 2
    assert applied[0][0].startswith("/global_costmap/")
    for _, parameter in applied:
        assert parameter.name == "footprint"
        assert json.loads(parameter.value.string_value) == [list(p) for p in MODULE.PROFILES["carrying"]]


def test_motion_profile_rejection_blocks_remaining_updates(monkeypatch):
    created, destroyed = [], []
    def client(_type, name):
        created.append(name)
        return SimpleNamespace(wait_for_service=lambda **k: True,
            call_async=lambda req: SimpleNamespace(done=lambda: True,
                result=lambda: SimpleNamespace(result=SimpleNamespace(
                    successful=False, reason="rejected by node"))))
    fake = SimpleNamespace(create_client=client, destroy_client=destroyed.append)
    monkeypatch.setattr(MODULE.rclpy, "spin_until_future_complete", lambda *a, **k: None)
    ok, error = MODULE.ProfilePublisher.apply_motion_profile(fake, "carrying", .1)
    assert not ok and "rejected by node" in error
    assert created == ["/velocity_smoother/set_parameters_atomically"]
    assert len(destroyed) == 1


def test_motion_profile_switch_updates_whole_parameter_groups(monkeypatch):
    applied = []
    def client(_type, name):
        def request(req):
            applied.append((name, req.parameters))
            return SimpleNamespace(done=lambda: True, result=lambda: SimpleNamespace(
                result=SimpleNamespace(successful=True, reason="")))
        return SimpleNamespace(wait_for_service=lambda **k: True, call_async=request)
    fake = SimpleNamespace(create_client=client, destroy_client=lambda c: None)
    monkeypatch.setattr(MODULE.rclpy, "spin_until_future_complete", lambda *a, **k: None)
    for profile in ["carrying", "robot"]:
        assert MODULE.ProfilePublisher.apply_motion_profile(fake, profile, .1)[0]
    assert len(applied) == 4
    assert [p.name for p in applied[0][1]] == [
        "max_velocity", "min_velocity", "max_accel", "max_decel"]
    assert applied[0][1][0].value.double_array_value == applied[2][1][0].value.double_array_value
    assert len(applied[1][1]) == len(applied[3][1]) == 4


def test_motion_nodes_must_activate_before_parameter_update(monkeypatch):
    checked = []
    def client(_type, name):
        sequence = iter([MODULE.State.PRIMARY_STATE_INACTIVE, MODULE.State.PRIMARY_STATE_ACTIVE])
        def call(_req):
            state = next(sequence)
            checked.append((name, state))
            return SimpleNamespace(done=lambda: True, result=lambda: SimpleNamespace(
                current_state=SimpleNamespace(id=state)))
        return SimpleNamespace(wait_for_service=lambda **k: True, call_async=call)
    fake = SimpleNamespace(create_client=client, destroy_client=lambda c: None)
    monkeypatch.setattr(MODULE.rclpy, "spin_until_future_complete", lambda *a, **k: None)
    monkeypatch.setattr(MODULE.rclpy, "spin_once", lambda *a, **k: None)
    assert MODULE.ProfilePublisher.wait_for_motion_nodes(fake, 1.0)[0]
    assert checked == [
        ("/velocity_smoother/get_state", MODULE.State.PRIMARY_STATE_INACTIVE),
        ("/velocity_smoother/get_state", MODULE.State.PRIMARY_STATE_ACTIVE),
        ("/controller_server/get_state", MODULE.State.PRIMARY_STATE_INACTIVE),
        ("/controller_server/get_state", MODULE.State.PRIMARY_STATE_ACTIVE),
    ]
