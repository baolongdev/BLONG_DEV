# Tổng quan

## Hệ thống

- **Phần cứng**: Inspire RH56DFQ — mỗi bàn tay có 6 motor (pinky, ring, middle, index, thumb_bend, thumb_rotate)
- **Giao thức DDS**: pub `rt/inspire/cmd` / sub `rt/inspire/state`
- **Tin nhắn**: `unitree_go::msg::dds_::MotorCmds_` (12 motor: 6 phải + 6 trái)
- **Vị trí ngón tay**: `[0.0, 1.0]` — 0.0 = mở hoàn toàn, 1.0 = đóng hoàn toàn (nắm tay)
- **Tần số điều khiển mặc định**: 50 Hz

## Motor Layout

| Motor ID | Ngón tay     | Tay  |
| -------- | ------------ | ---- |
| 0        | pinky        | Phải |
| 1        | ring         | Phải |
| 2        | middle       | Phải |
| 3        | index        | Phải |
| 4        | thumb_bend   | Phải |
| 5        | thumb_rotate | Phải |
| 6        | pinky        | Trái |
| 7        | ring         | Trái |
| 8        | middle       | Trái |
| 9        | index        | Trái |
| 10       | thumb_bend   | Trái |
| 11       | thumb_rotate | Trái |

## Kiến trúc

```
CLI / Python API
      │  set finger positions [0..1]
      ▼
InspireHandController  ──pub rt/inspire/cmd──►  DFX_inspire_service
      │  MotorCmds_: 12x MotorCmd_ (q = position)
      │
      └──sub rt/inspire/state──►  MotorStates_ (measured q)
```

## Cấu trúc thư mục

```
hand_ctrl/
├── hand_ctrl/                  # Package chính
│   ├── __init__.py             # Export InspireHandController
│   ├── constants.py            # Motor IDs, finger names, presets
│   ├── controller.py           # InspireHandController (DDS pub/sub)
│   ├── smooth.py               # SmoothHand (S-curve interpolation)
│   └── tui.py                  # Giao diện TUI fullscreen
├── scripts/                    # Các script CLI & demo
│   ├── hand_cli.py             # CLI đa năng
│   ├── right_hand.py           # Test nhanh tay phải
│   ├── breathe.py              # Open/close mượt liên tục
│   ├── four_fingers.py         # TUI 4 ngón (không thumb)
│   └── smooth_demo.py          # Demo toàn bộ smooth
├── docs/                       # Tài liệu hướng dẫn
└── README.md
```
