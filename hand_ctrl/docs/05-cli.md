# Sử dụng CLI (hand_cli.py)

## Tổng quan

```bash
python3 scripts/hand_cli.py [-n NETWORK] <command> [args...]
```

**Tùy chọn chung:**

| Flag            | Mô tả         | Mặc định |
| --------------- | ------------- | -------- |
| `-n, --network` | Giao diện DDS | `eth1`   |

---

## Các lệnh

### `state` — Đọc trạng thái

```bash
python3 scripts/hand_cli.py state
```

Hiển thị vị trí hiện tại (measured) và mục tiêu (goal) của cả hai tay.

### `open` — Mở tay

```bash
python3 scripts/hand_cli.py open [side] [--hold SECONDS]
```

- `side`: `left`, `right`, hoặc bỏ trống (cả hai tay)
- `--hold`: Thời gian giữ sau khi mở (mặc định: 0.5s)

```bash
python3 scripts/hand_cli.py open              # cả hai tay
python3 scripts/hand_cli.py open right         # tay phải
python3 scripts/hand_cli.py open left --hold 1 # tay trái, giữ 1s
```

### `close` — Đóng tay (nắm tay)

```bash
python3 scripts/hand_cli.py close [side] [--hold SECONDS]
```

```bash
python3 scripts/hand_cli.py close              # cả hai tay
python3 scripts/hand_cli.py close right        # tay phải
```

### `preset` — Áp dụng pose preset

```bash
python3 scripts/hand_cli.py preset <name> [side] [--ramp SECONDS] [--hold SECONDS]
```

- `name`: Tên preset (xem [Pose Presets](10-presets.md))
- `--ramp`: Thời gian ramp (mặc định: 0.5s)
- `--hold`: Thời gian giữ (mặc định: 0.5s)

```bash
python3 scripts/hand_cli.py preset pinch              # cả hai tay
python3 scripts/hand_cli.py preset point right         # tay phải
python3 scripts/hand_cli.py preset peace left --ramp 1 # ramp 1s
```

### `set` — Đặt vị trí ngón tay

**Đặt 1 ngón:**

```bash
python3 scripts/hand_cli.py set <side> <finger> <position> [--hold SECONDS]
```

```bash
python3 scripts/hand_cli.py set right index 0.8
python3 scripts/hand_cli.py set left thumb_bend 0.5
```

**Đặt 6 ngón 1 tay:**

```bash
python3 scripts/hand_cli.py set <side> <v1> <v2> <v3> <v4> <v5> <v6> [--hold SECONDS]
```

Thứ tự: `pinky ring middle index thumb_bend thumb_rotate`

```bash
python3 scripts/hand_cli.py set right 0.5 0.5 0.5 0.5 0.7 0.3
```

**Tên ngón tay (aliases):**

| Tên đầy đủ   | Alias  |
| ------------ | ------ |
| pinky        | pk     |
| ring         | rn     |
| middle       | md     |
| index        | ix     |
| thumb_bend   | tb, th |
| thumb_rotate | tr, tu |

### `list` — Liệt kê thông tin

```bash
python3 scripts/hand_cli.py list
```

Hiển thị motor IDs, finger names, và tất cả pose presets.

### `demo` — Chạy demo

```bash
python3 scripts/hand_cli.py demo [preset1 preset2 ...] [--ramp 0.5] [--hold 1.0]
```

```bash
python3 scripts/hand_cli.py demo                          # mặc định: open close half
python3 scripts/hand_cli.py demo pinch point peace         # custom presets
```

Nhấn `Ctrl+C` để dừng.

### `tui` — Giao diện TUI

```bash
python3 scripts/hand_cli.py tui [--step 0.05] [--hz 50]
```

Xem [Sử dụng TUI](06-tui.md).

### `repl` — REPL tương tác

```bash
python3 scripts/hand_cli.py repl
```

```
hand> open
hand> close right
hand> pinch
hand> set right index 0.8
hand> state
hand> help
hand> quit
```
