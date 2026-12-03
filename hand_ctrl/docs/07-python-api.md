# Python API

## InspireHandController

```python
from hand_ctrl.controller import InspireHandController

# Khởi tạo
hc = InspireHandController(network="eth1", control_hz=50.0)
hc.start()

# Hoặc dùng context manager
with InspireHandController(network="eth1") as hc:
    # Đọc trạng thái
    state = hc.get_state()  # Dict[int, float]
    print(state)  # {0: 0.5, 1: 0.3, ...}

    # Đọc 1 ngón
    pos = hc.get_finger_state("right", "index")

    # Đặt 1 ngón tay
    hc.set_finger("right", "index", 0.8)

    # Đặt 6 ngón 1 tay
    hc.set_hand("right", [0.5, 0.5, 0.5, 0.5, 0.7, 0.3])

    # Đặt cả hai tay
    hc.set_both(
        left=[0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        right=[0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
    )

    # Mở/dóng tay
    hc.open_hand()          # cả hai
    hc.open_hand("right")   # tay phải
    hc.close_hand()         # cả hai

    # Áp dụng preset (có ramp)
    hc.go_preset("pinch", side="right", duration_s=0.5)

    # Hiển thị trạng thái
    hc.print_state()

    # Danh sách presets
    print(hc.list_presets())

hc.stop()
```

### Phương thức chính

| Phương thức                                  | Mô tả                                    |
| -------------------------------------------- | ---------------------------------------- |
| `start(timeout=3.0)`                         | Bắt đầu publish hand commands            |
| `stop()`                                     | Dừng publish                             |
| `get_state()`                                | Đọc vị trí hiện tại {motor_id: position} |
| `get_finger_state(side, finger)`             | Đọc vị trí 1 ngón                        |
| `set_finger(side, finger, position)`         | Đặt vị trí 1 ngón [0, 1]                 |
| `set_hand(side, positions)`                  | Đặt 6 ngón 1 tay                         |
| `set_both(left, right)`                      | Đặt cả hai tay                           |
| `open_hand(side=None)`                       | Mở tay (0.0)                             |
| `close_hand(side=None)`                      | Đóng tay (1.0)                           |
| `go_preset(name, side=None, duration_s=0.5)` | Áp dụng preset có ramp                   |
| `print_state()`                              | In trạng thái measured + goal            |
| `list_presets()`                             | Danh sách preset names                   |

---

## constants.py — Hằng số & utilities

```python
from hand_ctrl.constants import (
    FINGER_NAMES,          # ["pinky", "ring", "middle", "index", "thumb_bend", "thumb_rotate"]
    HAND_FINGER_IDS,       # {"pinky": (0, 6), "ring": (1, 7), ...}
    RIGHT_HAND_IDS,        # [0, 1, 2, 3, 4, 5]
    LEFT_HAND_IDS,         # [6, 7, 8, 9, 10, 11]
    ALL_HAND_IDS,          # [0..11]
    HAND_NAMES,            # ["R_pinky", "R_ring", ..., "L_pinky", ...]
    POSE_PRESETS,          # {"open": [...], "close": [...], ...}
    resolve_finger,        # "pk" -> "pinky"
    finger_index,          # "index" -> 3
    motor_id,              # ("right", "index") -> 3
)

# Resolve alias
name = resolve_finger("pk")  # "pinky"

# Lấy motor ID
mid = motor_id("right", "index")  # 3
mid = motor_id("left", "pinky")   # 6
```
