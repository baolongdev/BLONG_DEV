"""Tests for nav2_dds.py's DDS DECODE layer — _yaw_from_quat/_decode_costmap/
_on_plan/_on_odom.

test_nav2_dds.py covers the staleness/health side by poking module globals
directly; nothing covered the functions that actually turn a DDS message into
the dict the API serves, which is where a wrong attribute name or a swapped
field silently ships bad geometry to the operator's map.

No DDS, no network, no unitree_sdk2py: every decode function here takes a
plain message-like object and returns a dict, so SimpleNamespace fakes shaped
after this module's own IDL declarations (see nav2_dds._build_idl_types() and
the attribute paths its callbacks walk: msg.header.frame_id,
msg.metadata.resolution/size_x/size_y, msg.metadata.origin.position.x/y,
msg.metadata.origin.orientation.{x,y,z,w}, msg.data, msg.poses[i].pose.
position.{x,y} + .orientation, msg.pose.pose.position/orientation) are the
whole fixture set.
"""

import math
import time
from types import SimpleNamespace as NS

import pytest

from drivers import nav2_dds


def _quat(x=0.0, y=0.0, z=0.0, w=1.0):
    return NS(x=x, y=y, z=z, w=w)


def _yaw_quat(yaw):
    """Planar quaternion for a given yaw — the inverse of _yaw_from_quat."""
    return _quat(z=math.sin(yaw / 2.0), w=math.cos(yaw / 2.0))


def _costmap_msg(frame_id="map", resolution=0.05, size_x=4, size_y=3,
                 ox=-1.25, oy=2.5, oyaw=0.0, data=None):
    return NS(
        header=NS(frame_id=frame_id),
        metadata=NS(
            resolution=resolution, size_x=size_x, size_y=size_y,
            origin=NS(position=NS(x=ox, y=oy, z=0.0),
                      orientation=_yaw_quat(oyaw)),
        ),
        data=list(range(size_x * size_y)) if data is None else data,
    )


def _pose_stamped(x, y, yaw):
    return NS(pose=NS(position=NS(x=x, y=y, z=0.0), orientation=_yaw_quat(yaw)))


@pytest.fixture(autouse=True)
def _reset_module_state():
    """Decode callbacks write module globals — restore them so these tests
    neither leak into test_nav2_dds.py's staleness tests nor each other."""
    saved = (nav2_dds._plan, nav2_dds._plan_ts, nav2_dds._pose,
             nav2_dds._pose_ts, dict(nav2_dds._costmap),
             dict(nav2_dds._costmap_ts))
    yield
    (nav2_dds._plan, nav2_dds._plan_ts, nav2_dds._pose,
     nav2_dds._pose_ts) = saved[0], saved[1], saved[2], saved[3]
    nav2_dds._costmap.update(saved[4])
    nav2_dds._costmap_ts.update(saved[5])


# ─── _yaw_from_quat ───


def test_yaw_from_quat_identity_is_zero():
    assert nav2_dds._yaw_from_quat(_quat()) == pytest.approx(0.0)


def test_yaw_from_quat_ninety_degrees():
    # 90° about z: (x,y,z,w) = (0, 0, sin45°, cos45°) ≈ (0,0,0.70710678,0.70710678)
    q = _quat(z=math.sqrt(0.5), w=math.sqrt(0.5))
    assert nav2_dds._yaw_from_quat(q) == pytest.approx(math.pi / 2)


def test_yaw_from_quat_negative_and_wrapping_cases():
    assert nav2_dds._yaw_from_quat(_yaw_quat(-math.pi / 3)) == pytest.approx(-math.pi / 3)
    assert nav2_dds._yaw_from_quat(_yaw_quat(2.5)) == pytest.approx(2.5)
    # ±π wraps to ±π, not 0 — atan2 branch check.
    assert abs(nav2_dds._yaw_from_quat(_yaw_quat(math.pi))) == pytest.approx(math.pi)


# ─── _decode_costmap ───


def test_decode_costmap_maps_every_field():
    msg = _costmap_msg(frame_id="map", resolution=0.05, size_x=4, size_y=3,
                       ox=-1.25, oy=2.5, oyaw=math.pi / 2,
                       data=[0, 1, 253, 254, 255, 100, 0, 0, 7, 8, 9, 10])
    out = nav2_dds._decode_costmap(msg)
    assert out["frame_id"] == "map"
    assert out["resolution"] == pytest.approx(0.05)
    assert out["size_x"] == 4 and out["size_y"] == 3
    assert out["origin"]["x"] == pytest.approx(-1.25)
    assert out["origin"]["y"] == pytest.approx(2.5)
    assert out["origin"]["yaw"] == pytest.approx(math.pi / 2)
    # data must be BYTES (the API base64s it), row-major, unchanged values.
    assert isinstance(out["data"], bytes)
    assert len(out["data"]) == 4 * 3
    assert list(out["data"]) == [0, 1, 253, 254, 255, 100, 0, 0, 7, 8, 9, 10]


def test_decode_costmap_coerces_numeric_types():
    # cyclonedds hands back float32/uint32-ish values; the dict must be plain
    # Python floats/ints so FastAPI's JSON encoder never sees a numpy scalar.
    msg = _costmap_msg(resolution=0.05, size_x=2, size_y=2, data=[0, 0, 0, 0])
    out = nav2_dds._decode_costmap(msg)
    assert type(out["resolution"]) is float
    assert type(out["size_x"]) is int and type(out["size_y"]) is int
    assert type(out["origin"]["x"]) is float


def test_on_global_costmap_stores_decoded_map_and_timestamp():
    nav2_dds._costmap["global"] = None
    nav2_dds._costmap_ts["global"] = 0.0
    before = time.monotonic()
    nav2_dds._on_global_costmap(_costmap_msg(size_x=2, size_y=2, data=[1, 2, 3, 4]))
    assert nav2_dds._costmap["global"]["size_x"] == 2
    assert list(nav2_dds._costmap["global"]["data"]) == [1, 2, 3, 4]
    assert nav2_dds._costmap_ts["global"] >= before
    # the local stream must be untouched by a global-costmap message
    assert nav2_dds._costmap_ts["local"] == 0.0 or nav2_dds._costmap["local"] is None


def test_on_local_costmap_writes_the_local_slot_only():
    nav2_dds._costmap["local"] = None
    nav2_dds._costmap_ts["local"] = 0.0
    nav2_dds._costmap["global"] = None
    nav2_dds._costmap_ts["global"] = 0.0
    nav2_dds._on_local_costmap(_costmap_msg(size_x=2, size_y=1, data=[9, 9]))
    assert nav2_dds._costmap["local"]["size_y"] == 1
    assert nav2_dds._costmap["global"] is None
    assert nav2_dds._costmap_ts["global"] == 0.0


# ─── _on_plan ───


def test_on_plan_stores_pose_list_shape_and_timestamp():
    nav2_dds._plan, nav2_dds._plan_ts = None, 0.0
    msg = NS(header=NS(frame_id="map"),
             poses=[_pose_stamped(0.0, 0.0, 0.0),
                    _pose_stamped(1.5, -2.0, math.pi / 2),
                    _pose_stamped(3.0, 0.25, -0.75)])
    before = time.monotonic()
    nav2_dds._on_plan(msg)
    assert nav2_dds._plan_ts >= before
    plan = nav2_dds._plan
    assert plan["frame_id"] == "map"
    assert isinstance(plan["poses"], list) and len(plan["poses"]) == 3
    assert set(plan["poses"][0]) == {"x", "y", "yaw"}
    assert plan["poses"][1]["x"] == pytest.approx(1.5)
    assert plan["poses"][1]["y"] == pytest.approx(-2.0)
    assert plan["poses"][1]["yaw"] == pytest.approx(math.pi / 2)
    assert plan["poses"][2]["yaw"] == pytest.approx(-0.75)


def test_on_plan_accepts_an_empty_path():
    nav2_dds._plan, nav2_dds._plan_ts = None, 0.0
    nav2_dds._on_plan(NS(header=NS(frame_id="map"), poses=[]))
    assert nav2_dds._plan == {"frame_id": "map", "poses": []}
    assert nav2_dds._plan_ts > 0.0


# ─── _on_odom ───


def test_on_odom_stores_every_documented_field():
    nav2_dds._pose, nav2_dds._pose_ts = None, 0.0
    q = _yaw_quat(0.4)
    msg = NS(header=NS(frame_id="odom"),
             pose=NS(pose=NS(position=NS(x=1.0, y=-2.0, z=0.35), orientation=q)))
    before = time.monotonic()
    nav2_dds._on_odom(msg)
    assert nav2_dds._pose_ts >= before
    pose = nav2_dds._pose
    assert set(pose) == {"frame_id", "x", "y", "z", "qx", "qy", "qz", "qw", "yaw"}
    assert pose["frame_id"] == "odom"
    assert (pose["x"], pose["y"], pose["z"]) == (1.0, -2.0, 0.35)
    assert pose["qx"] == 0.0 and pose["qy"] == 0.0
    assert pose["qz"] == pytest.approx(q.z) and pose["qw"] == pytest.approx(q.w)
    assert pose["yaw"] == pytest.approx(0.4)


# ─── Malformed messages must be swallowed, not propagated ───
# Each _on_* callback wraps its decode in try/except because it runs on a DDS
# reader thread where an exception would kill the subscription for good. Prove
# that actually holds instead of trusting the `try` is there.


@pytest.mark.parametrize("callback, msg", [
    ("_on_global_costmap", NS(header=NS(frame_id="map"))),          # no .metadata
    ("_on_local_costmap", NS(metadata=NS(resolution=0.05))),        # no .header
    ("_on_plan", NS(header=NS(frame_id="map"), poses=[NS(pose=NS())])),  # pose has no .position
    ("_on_odom", NS(header=NS(frame_id="odom"), pose=NS())),        # no .pose.pose
])
def test_malformed_message_is_caught_and_logged_not_raised(capsys, callback, msg):
    getattr(nav2_dds, callback)(msg)
    err = capsys.readouterr().out
    assert "[nav2_dds]" in err and "lỗi" in err


def test_malformed_message_leaves_the_previous_good_value_intact():
    good = NS(header=NS(frame_id="map"),
              poses=[_pose_stamped(1.0, 1.0, 0.0), _pose_stamped(2.0, 2.0, 0.0)])
    nav2_dds._on_plan(good)
    kept, kept_ts = nav2_dds._plan, nav2_dds._plan_ts
    nav2_dds._on_plan(NS(header=NS(frame_id="map"), poses=[NS(pose=NS())]))
    # A half-decoded plan must never overwrite the last good one.
    assert nav2_dds._plan is kept
    assert nav2_dds._plan_ts == kept_ts
