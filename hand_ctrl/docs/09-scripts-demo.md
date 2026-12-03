# Các script Demo

## right_hand.py — Test nhanh tay phải

```bash
python3 scripts/right_hand.py
```

Vòng lặp: CLOSE → OPEN → PINCH → HALF (mỗi pose 2 giây, `Ctrl+C` để dừng).

---

## smooth_demo.py — Demo toàn bộ smooth

```bash
python3 scripts/smooth_demo.py                    # tay phải
python3 scripts/smooth_demo.py --side left         # tay trái
python3 scripts/smooth_demo.py --side both         # cả hai tay
python3 scripts/smooth_demo.py -n eth1             # chỉ định network
```

Demo bao gồm:

1. **Finger control** — curl/open từng ngón
2. **Gesture sequence** — open → pinch → point → peace → rock → grip → thumbsup → close → half → open
3. **Wave** — wave animation
4. **Grasp styles** — power, pinch, tripod
5. **Ripple** — ripple animation
6. **Both hands** — đồng bộ cả hai tay

---

## breathe.py — Open/close mượt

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

---

## four_fingers.py — TUI 4 ngón

```bash
python3 scripts/four_fingers.py
```

TUI điều khiển 4 ngón (pinky, ring, middle, index) với motion mượt, không có thumb.

| Phím  | Chức năng                 |
| ----- | ------------------------- |
| `1-4` | Chọn ngón                 |
| `↑ ↓` | Mở/dóng ngón đã chọn      |
| `[ ]` | Giảm/tăng step            |
| `a`   | Mở tất cả (smooth)        |
| `s`   | Đóng tất cả (smooth fist) |
| `h`   | Half open                 |
| `Tab` | Chuyển side               |
| `0`   | Mở cả hai tay             |
| `f`   | Đóng cả hai tay           |
| `q`   | Thoát                     |
