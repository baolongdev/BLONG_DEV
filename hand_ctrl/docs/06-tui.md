# Sử dụng TUI

## Hand TUI (6 ngón)

```bash
python3 scripts/hand_cli.py tui

/home/unitree/projects/DFX_inspire_service/build/inspire_g1 --right /dev/ttyUSB1 --left /dev/ttyUSB2 --network eth1
```

### Mô tả giao diện

```
┌─────────────────────────────────────────────────────────────────────┐
│ INSPIRE HAND TUI  ·  arrows  ·  q=quit                             │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  RIGHT hand:                                                        │
│    pk pinky          0.000  ----|--------------------------  goal=0.00│
│    rn ring           0.000  ----|--------------------------  goal=0.00│
│    md middle         0.000  ----|--------------------------  goal=0.00│
│    ix index          0.000  ----|--------------------------  goal=0.00 <│
│    tb thumb_bend     0.000  ----|--------------------------  goal=0.00│
│    tr thumb_rotate   0.000  ----|--------------------------  goal=0.00│
│                                                                     │
│  LEFT hand:                                                         │
│    pk pinky          0.000  ----|--------------------------  goal=0.00│
│    rn ring           0.000  ----|--------------------------  goal=0.00│
│    md middle         0.000  ----|--------------------------  goal=0.00│
│    ix index          0.000  ----|--------------------------  goal=0.00│
│    tb thumb_bend     0.000  ----|--------------------------  goal=0.00│
│    tr thumb_rotate   0.000  ----|--------------------------  goal=0.00│
│                                                                     │
│  side=[RIGHT]  step=0.050  undo=0  lastΔ=+0.0000                  │
│  msg ready  (←→ finger  ↑↓ position  Tab side)                    │
│                                                                     │
│  ←→ finger  ↑↓ adjust  Tab side  [ ] step  u undo                 │
│  0 open  f fist  1-9 preset  q quit                                │
│  1=open  2=close  3=half  4=pinch  5=point  6=peace  7=rock  8=grip  9=thumbsup│
└─────────────────────────────────────────────────────────────────────┘
```

### Giải thích từng phần

#### 1. Header (dòng đầu)

```
INSPIRE HAND TUI  ·  arrows  ·  q=quit
```

Thanh tiêu đề với tên TUI và hướng dẫn nhanh.

#### 2. RIGHT hand (6 dòng)

Hiển thị 6 ngón tay phải, mỗi dòng gồm:

| Cột | Ý nghĩa |
|-----|----------|
| `pk` | Alias của ngón tay |
| `pinky` | Tên đầy đủ |
| `0.000` | Vị trí measured (đọc từ robot) |
| `----|----` | Thanh bar trực quan (0.0 → 1.0) |
| `goal=0.00` | Vị trí mục tiêu (commanded) |
| `<` | Dấu hiệu ngón đang được chọn |

**Vị trí ngón tay:**
- `0.000` = mở hoàn toàn
- `1.000` = đóng hoàn toàn (nắm tay)
- Thanh bar: `|` di chuyển từ trái (0.0) sang phải (1.0)

#### 3. LEFT hand (6 dòng)

Tương tự RIGHT hand nhưng cho tay trái.

#### 4. Thông tin trạng thái

```
side=[RIGHT]  step=0.050  undo=0  lastΔ=+0.0000
```

| Thông số | Ý nghĩa |
|----------|----------|
| `side=[RIGHT]` | Tay đang chọn (RIGHT / LEFT / BOTH) |
| `step=0.050` | Bước nhảy khi nhấn ↑↓ |
| `undo=0` | Số lần undo còn lại trong stack |
| `lastΔ=+0.0000` | Thay đổi vị trí cuối cùng |

#### 5. Thông báo (message bar)

```
msg ready  (←→ finger  ↑↓ position  Tab side)
```

Hiển thị thông báo ngắn về hành động vừa thực hiện.

#### 6. Hướng dẫn phím

```
←→ finger  ↑↓ adjust  Tab side  [ ] step  u undo
0 open  f fist  1-9 preset  q quit
```

Thanh hướng dẫn phím tắt nhanh.

---

### Phím tắt chi tiết

#### Điều hướng cơ bản

| Phím | Chức năng | Mô tả chi tiết |
|------|-----------|-----------------|
| `←` / `a` | Chọn ngón trước | Di chuyển sang ngón bên trái (pinky ← ring ← ...) |
| `→` / `d` | Chọn ngón tiếp | Di chuyển sang ngón bên phải (... index ← thumb_rotate) |
| `↑` / `w` / `+` | Tăng vị trí | Tăng vị trí ngón đang chọn theo step |
| `↓` / `z` / `-` | Giảm vị trí | Giảm vị trí ngón đang chọn theo step |
| `Tab` | Chuyển tay | LEFT → RIGHT → BOTH (lặp lại) |

#### Điều chỉnh step

| Phím | Chức năng |
|------|-----------|
| `[` | Giảm step (x0.5) — chính xác hơn |
| `]` | Tăng step (x2) — nhanh hơn |

Ví dụ: step = 0.05 → `[` → 0.025 → `[` → 0.0125

#### Hành động nhanh

| Phím | Chức năng |
|------|-----------|
| `0` | Mở cả hai tay (tất cả về 0.0) |
| `f` | Đóng cả hai tay (tất cả về 1.0 — nắm tay) |
| `u` | Undo — quay lại trạng thái trước |

#### Pose presets (phím 1-9)

| Phím | Preset | Giá trị |
|------|--------|---------|
| `1` | open | 0.0 0.0 0.0 0.0 0.0 0.0 |
| `2` | close | 1.0 1.0 1.0 1.0 1.0 1.0 |
| `3` | half | 0.5 0.5 0.5 0.5 0.5 0.5 |
| `4` | pinch | 0.0 0.0 0.0 0.8 0.8 0.0 |
| `5` | point | 1.0 1.0 1.0 0.0 0.5 0.0 |
| `6` | peace | 1.0 1.0 0.0 0.0 0.5 0.0 |
| `7` | rock | 0.0 1.0 1.0 0.0 0.5 0.0 |
| `8` | grip | 0.6 0.6 0.6 0.6 0.7 0.3 |
| `9` | thumbsup | 1.0 1.0 1.0 1.0 0.0 0.5 |

#### Thoát

| Phím | Chức năng |
|------|-----------|
| `q` | Thoát TUI, giải phóng stream |
| `ESC` | Hiển thị "press q to quit" (không thoát ngay) |

---

### Ví dụ sử dụng

#### Điều chỉnh ngón tay

1. Nhấn `Tab` để chọn `RIGHT`
2. Nhấn `→` 3 lần để chọn `index`
3. Nhấn `↑` nhiều lần để tăng vị trí lên 0.8
4. Nhấn `0` để mở lại

#### Áp dụng preset

1. Nhấn `4` để áp dụng pose `pinch`
2. Quan sát thanh bar di chuyển

#### Undo

1. Nhấn `f` để đóng tay (nắm tay)
2. Nhấn `u` để undo (quay lại trạng thái trước)

---

## Four Fingers TUI (4 ngón, không thumb)

```bash
python3 scripts/four_fingers.py
```

### Mô tả giao diện

```
┌─────────────────────────────────────────────────────────────────────┐
│  4 FINGERS  [RIGHT]  smooth  ·  q=quit                             │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  pk pinky       meas=0.000  ----|-------------------------- goal=0.00│
│  rn ring        meas=0.000  ----|-------------------------- goal=0.00│
│  md middle      meas=0.000  ----|-------------------------- goal=0.00 ▸│
│  ix index       meas=0.000  ----|-------------------------- goal=0.00│
│                                                                     │
│  step=0.050                                                         │
│                                                                     │
│  1-4 select  ↑↓ adjust  [ ] step  a=open  s=close  h=half         │
│  Tab=side  0=open all  f=fist all  q=quit                         │
└─────────────────────────────────────────────────────────────────────┘
```

TUI này chỉ điều khiển 4 ngón (pinky, ring, middle, index) với motion mượt (S-curve), không có thumb.

### Phím tắt

| Phím | Chức năng |
|------|-----------|
| `1-4` | Chọn ngón (1=pinky, 2=ring, 3=middle, 4=index) |
| `↑ ↓` | Mở/dóng ngón đã chọn (smooth) |
| `[ ]` | Giảm/tăng step |
| `a` | Mở tất cả 4 ngón (smooth) |
| `s` | Đóng tất cả 4 ngón (smooth fist) |
| `h` | Half open (0.5 cho tất cả) |
| `Tab` | Chuyển side (right ↔ left) |
| `0` | Mở cả hai tay |
| `f` | Đóng cả hai tay |
| `q` | Thoát |

### So sánh với Hand TUI

| Tính năng | Hand TUI | Four Fingers TUI |
|-----------|----------|------------------|
| Số ngón | 6 (có thumb) | 4 (không thumb) |
| Motion | Linear ramp | S-curve smooth |
| Preset keys | 1-9 | Không có |
| Undo | Có | Không có |
| Phù hợp | Điều chỉnh chi tiết | Test motion mượt |
