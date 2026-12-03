"""Unit test cho các hàm parse cảm biến (thuần, không cần phần cứng)."""
import math
import struct

from drivers import sensors


def test_safe_float():
    assert sensors.safe_float("1.5") == 1.5
    assert sensors.safe_float(2) == 2.0
    assert sensors.safe_float("abc") == 0.0      # fallback
    assert sensors.safe_float(None) == 0.0
    assert sensors.safe_float("nan") == 0.0      # NaN -> 0
    assert sensors.safe_float("inf") == 0.0      # Inf -> 0


def test_safe_int():
    assert sensors.safe_int("3") == 3
    assert sensors.safe_int("3.9") == 3          # qua float rồi int
    assert sensors.safe_int("x") == 0
    assert sensors.safe_int(None) == 0


def test_floats_and_ints():
    assert sensors.floats("pos: 1.0,2.5,3.0,") == [1.0, 2.5, 3.0]   # bỏ phần tử rỗng cuối
    assert sensors.ints("mode: 1,2,3") == [1, 2, 3]
    assert sensors.floats("rác không có dấu hai chấm") == []        # an toàn
    assert sensors.floats("pos: ") == []


def test_parse_block_full():
    block = [
        "IMU.rpy: 0.08 -0.02 -0.51",
        "pos: 0.1,0.2,0.3",
        "vel: 0.0,0.0,0.0",
        "mode: 1,1",
        "temperature: 30,31;32,33;",
        "gamepad_.A.pressed: 1",
        "gamepad_.L1.pressed: 0",
        "gamepad_.start.pressed: 1",
        "gamepad_.lx: 0.42",
        "gamepad_.ly: -0.15",
        "gamepad_.l2: 0.80",
        "motorstate: 0,1",
    ]
    data = sensors.parse_block(block)
    assert data["rpy"] == [0.08, -0.02, -0.51]
    assert data["pos"] == [0.1, 0.2, 0.3]
    assert data["mode"] == [1, 1]
    assert data["temperature"] == [[30, 31], [32, 33]]
    assert data["gamepad"]["A"] == 1
    assert data["gamepad"]["buttons"]["A"] == 1
    assert data["gamepad"]["buttons"]["start"] == 1
    assert data["gamepad"]["axes"]["lx"] == 0.42
    assert data["gamepad"]["axes"]["ly"] == -0.15
    assert data["gamepad"]["axes"]["l2"] == 0.8
    assert data["motorstate"] == [0, 1]


def test_parse_wireless_remote_bytes_full_gamepad():
    # btn mask: A(8)+start(2) = 0x0104 = 260
    raw = bytearray(40)
    raw[0], raw[1] = 0, 0
    raw[2], raw[3] = 0x04, 0x01
    struct.pack_into("<fffff", raw, 4, 0.5, -0.25, 0.1, 0.75, -0.3)

    gp = sensors.parse_wireless_remote_bytes(bytes(raw))
    assert gp["buttons"]["A"] == 1
    assert gp["buttons"]["start"] == 1
    assert gp["buttons"]["L1"] == 0
    assert gp["axes"]["lx"] == 0.5
    assert gp["axes"]["l2"] == 0.75


def test_parse_block_wireless_remote_overrides_legacy_lines():
    import struct

    raw = bytearray(40)
    struct.pack_into("<H", raw, 2, 0x0022)  # L1(bit1) + L2(bit5)
    struct.pack_into("<fffff", raw, 4, 0.0, 0.0, 0.0, 0.0, 0.0)
    wr_line = "wireless_remote:" + ",".join(str(b) for b in raw)

    block = [
        "gamepad_.A.pressed: 1",
        wr_line,
    ]
    data = sensors.parse_block(block)
    assert data["gamepad"]["buttons"]["L1"] == 1
    assert data["gamepad"]["buttons"]["L2"] == 1
    assert data["gamepad"]["buttons"]["A"] == 0


def test_parse_block_garbage_is_safe():
    # Dòng rác / thiếu giá trị không được làm vỡ parser.
    data = sensors.parse_block(["pos: x,y,z", "khong-lien-quan", "IMU.rpy:"])
    assert data["pos"] == [0.0, 0.0, 0.0]        # mỗi token lỗi -> 0.0
    assert data["rpy"] == []


def test_json_safe_replaces_non_finite():
    out = sensors.json_safe({"a": float("nan"), "b": [1.0, float("inf")], "c": "x"})
    assert out["a"] is None
    assert out["b"] == [1.0, None]
    assert out["c"] == "x"
    # mọi giá trị float còn lại đều hữu hạn hoặc None
    assert math.isfinite(out["b"][0])
