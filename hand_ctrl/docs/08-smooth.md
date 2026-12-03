# SmoothHand — Motion mượt

SmoothHand sử dụng **S-curve interpolation** (smootherstep) để tạo chuyển động tự nhiên, mượt mà với gia tốc/gia giảm tốc.

## So sánh InspireHandController vs SmoothHand

| Tính năng       | InspireHandController | SmoothHand       |
| --------------- | --------------------- | ---------------- |
| Motion type     | Linear ramp           | S-curve          |
| Chuyển động     | Đồng đều, robotic     | Tự nhiên, mượt   |
| Preset gesture  | `go_preset()`         | `gesture()`      |
| Wave animation  | Không có              | `wave()`         |
| Grasp animation | Không có              | `grasp()`        |
| Phù hợp         | Test, debug           | Demo, production |

---

## Sử dụng

```python
from hand_ctrl.smooth import SmoothHand

# Khởi tạo
sh = SmoothHand(
    network="eth1",
    control_hz=50.0,
    max_speed=2.0,
    max_accel=8.0,
)
sh.start()

# Hoặc context manager
with SmoothHand(network="eth1") as sh:
    # Di chuyển 1 ngón mượt
    sh.move_finger("right", "index", 0.8, duration=0.5)

    # Di chuyển cả tay mượt
    sh.move_hand("right", [0.0, 0.0, 0.0, 0.8, 0.8, 0.0], duration=0.5)

    # Di chuyển cả hai tay
    sh.move_both(
        left=[0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        right=[0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        duration=0.5,
    )

    # Áp dụng gesture mượt
    sh.gesture("pinch", side="right", duration=0.5)

    # Chuỗi gesture
    sh.gesture_sequence("right", [
        ("open", 0.3),
        ("pinch", 0.4),
        ("point", 0.4),
        ("peace", 0.4),
        ("open", 0.3),
    ])

    # Wave animation
    sh.wave(side="right", cycles=3, speed=1.0)

    # Grasp animation
    sh.grasp(side="right", style="power")   # power | pinch | tripod

    # Ripple animation
    sh.ripple(side="right", cycles=2)

sh.stop()
```

### Phương thức chính

| Phương thức                                       | Mô tả                                |
| ------------------------------------------------- | ------------------------------------ |
| `start()`                                         | Bắt đầu smooth motion loop           |
| `stop()`                                          | Dừng                                 |
| `move_finger(side, finger, target, duration=0.5)` | Di chuyển 1 ngón mượt                |
| `move_hand(side, positions, duration=0.5)`        | Di chuyển cả tay mượt                |
| `move_both(left, right, duration=0.5)`            | Di chuyển cả hai tay                 |
| `gesture(name, side=None, duration=0.5)`          | Gesture preset mượt                  |
| `gesture_sequence(side, sequence)`                | Chuỗi gesture liên tục               |
| `wave(side, cycles=3, speed=1.0)`                 | Wave animation                       |
| `grasp(side, style="power")`                      | Grasp animation (power/pinch/tripod) |
| `ripple(side, cycles=2)`                          | Ripple animation                     |

---

## Breathe script — Open/close mượt liên tục

```bash
python3 scripts/breathe.py --mode all --side right --speed 1.0
python3 scripts/breathe.py --mode ripple --side right --speed 1.0
python3 scripts/breathe.py --mode wave --side right --speed 1.0
```

| Flag      | Giá trị                                      | Mặc định |
| --------- | -------------------------------------------- | -------- |
| `--side`  | right / left                                 | right    |
| `--speed` | 0.5 (chậm) / 1.0 (bình thường) / 2.0 (nhanh) | 1.0      |
| `--mode`  | all / ripple / wave                          | all      |
