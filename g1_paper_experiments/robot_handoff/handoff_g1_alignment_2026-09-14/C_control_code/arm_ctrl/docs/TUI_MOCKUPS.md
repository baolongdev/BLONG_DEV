# TUI Mockup — Màn hình thật khi chạy

> **Lưu ý:** Đây là mockup ASCII chính xác theo code `_draw_arm` / `_draw_walk`
> trong `arm_ctrl/tui_arrows.py`. Dữ liệu mẫu là ví dụ, giá trị thực thay đổi
> theo pose hiện tại của robot.

---

## ARM mode — Màn hình chính

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ G1 ARM TUI  ·  MODE: ARM  ·  \=WALK  ·  Tab=side  ·  ESC=quit         │
│ side   [LEFT]   Tab=cycle side   undo=0     store=poses.json           │
│ joint  L3   id=18   LeftElbow                                          │
│ limit  [-1.0472,2.0944] rad  (-60°..120°)                              │
│ waist  YAW=0.05(m0.06)  ROLL=0.00(m0.01)  PITCH=0.00(m0.00)          │
│        [LOCK kp=80 kd=3 err=0.010]                                     │
│                                                                          │
│ meas    0.1234 rad  (   7.07°)                                          │
│ cmd     0.1234 rad  (   7.07°)                                          │
│ goal    0.1234 rad  (   7.07°)                                          │
│ bar    [------------|------------------]                                 │
│                                                                          │
│ step 0.0400rad (2.29°)  maxΔ 0.0800  lastΔ +0.0000                     │
│ msg  ready  (ARM: arrows move joints · Tab=side · \=walk · ESC=quit)   │
│                                                                          │
│  [L0]  L1   L2   L3   L4   L5   L6                                     │
│ slots  *1*  2   *3*  4   5   6   7   8   9                             │
│ seq main (0): (empty — p uses slots 1-9)                                │
│                                                                          │
│ ←→ joint  ↑↓/w,q angle  [ ] step  u undo  0 start  h hold             │
│ s+1-9 save  g+1-9 goto  x+1-9 del  A/C seq  p play  Tab=side  \=walk  │
└──────────────────────────────────────────────────────────────────────────┘
```

### Giải thích từng dòng

| Dòng | Nội dung |
|------|----------|
| **Header** (row 0) | Mode hiện tại + phím tắt chuyển mode |
| **side** | Side đang chọn: LEFT / RIGHT / BOTH |
| **joint** | Joint đang chọn + motor id + tên |
| **limit** | Giới hạn góc Joint (rad + độ) |
| **waist** | Trạng thái eo: lệnh (hold) vs đo được (measured), sai số `err` |
| **meas** | Góc đo được từ robot (lowstate) |
| **cmd** | Góc đang được publish lên robot |
| **goal** | Góc mục tiêu (user set) |
| **bar** | Thanh trực quan vị trí góc trong khoảng limit |
| **step** | Step size hiện tại + max delta + delta cuối cùng |
| **msg** | Thông báo / hướng dẫn |
| **Joint selector** | Hàng `[L0] L1 L2 [L3] ...` — joint được chọn có `[...]` |
| **slots** | Slot đã lưu có `*N*`, slot trống có ` N ` |
| **seq** | Sequence `main` hiện tại |
| **Help rows** | Phím tắt ở dưới cùng |

---

## ARM mode — BOTH arms

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ G1 ARM TUI  ·  MODE: ARM  ·  \=WALK  ·  Tab=side  ·  ESC=quit         │
│ side   [BOTH]   Tab=cycle side   undo=0     store=poses.json           │
│ joint  L3   id=18   LeftElbow                                          │
│ limit  [-1.0472,2.0944] rad  (-60°..120°)                              │
│ waist  YAW=0.05(m0.06)  ROLL=0.00(m0.01)  PITCH=0.00(m0.00)          │
│        [LOCK kp=80 kd=3 err=0.010]                                     │
│                                                                          │
│ meas    0.1234 rad  (   7.07°)                                          │
│ cmd     0.1234 rad  (   7.07°)                                          │
│ goal    0.1234 rad  (   7.07°)                                          │
│ bar    [------------|------------------]                                 │
│ mirror R id=25  goal= 0.1234  (↑↓ moves L+R together)                 │
│                                                                          │
│ step 0.0400rad (2.29°)  maxΔ 0.0800  lastΔ +0.0400                     │
│ msg  +step Δ=+0.0400  goal ok                                          │
│                                                                          │
│  L0   L1   L2  [L3]  L4   L5   L6                                     │
│ slots  *1*  2   *3*  4   5   6   7   8   9                             │
│ seq main (0): (empty — p uses slots 1-9)                                │
│                                                                          │
│ ←→ joint  ↑↓/w,q angle  [ ] step  u undo  0 start  h hold             │
│ s+1-9 save  g+1-9 goto  x+1-9 del  A/C seq  p play  Tab=side  \=walk  │
└──────────────────────────────────────────────────────────────────────────┘
```

**Khi BOTH:** ↑↓ áp cùng Δ lên L3 (left elbow) + R3 (right elbow) đồng thời.
Dòng `mirror R` hiển thị goal của joint phải tương ứng.

---

## ARM mode — Đang SAVE prompt

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ G1 ARM TUI  ·  MODE: ARM  ·  \=WALK  ·  Tab=side  ·  ESC=quit         │
│ side   [LEFT]   Tab=cycle side   undo=0     store=poses.json           │
│ joint  L3   id=18   LeftElbow                                          │
│ limit  [-1.0472,2.0944] rad  (-60°..120°)                              │
│ ...                                                                      │
│ msg  SAVE slot: press 1-9  (ESC cancel)  [save…]                      │
│                                                                          │
│  L0   L1   L2  [L3]  L4   L5   L6                                     │
│ ...                                                                      │
└──────────────────────────────────────────────────────────────────────────┘
```

**Prompt `[save…]`** hiển thị khi bấm `s`. Bấm `1`–`9` để lưu, ESC để hủy.

---

## ARM mode — Đang GOTO prompt

```text
│ msg  GOTO slot: press 1-9  (ESC cancel)  [goto…]                      │
```

---

## ARM mode — Đang DELETE prompt

```text
│ msg  DELETE slot: press 1-9  (ESC cancel)  [delete…]                   │
```

---

## WALK mode — NOT READY (FSM 4 stand)

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ G1 WALK TUI  ·  MODE: WALK  ·  Tab or \=ARM  ·  ESC=quit              │
│ FSM    4  (stand)                                                      │
│        NOT READY — press 5 (walk/ready); WASD does nothing here         │
│ cycle  1(damp) → 4(stand) → 500(walk/ready)                           │
│                                                                          │
│ vx     +0.00 m/s  [----------|----------]  W/S                          │
│ vy     +0.00 m/s  [----------|----------]  A/D                          │
│ omega  +0.00 r/s  [----------|----------]  Q/E                          │
│                                                                          │
│ step   0.05  (+/- to adjust)                                            │
│                                                                          │
│         [W fwd]                                                         │
│ [A left] [X stop] [D right]                                             │
│         [S back]                                                        │
│                                                                          │
│ msg  ready                                                              │
│                                                                          │
│ wasd move  q/e rotate  x stop  f FSM step                              │
│ 1=damp 3=sit 4=stand 5=walk  +/- speed  v status                       │
│ Tab or \ = arm mode   ESC=quit                                          │
└──────────────────────────────────────────────────────────────────────────┘
```

**Banner `NOT READY`** đảo màu (reverse video) — rõ ràng rằng WASD sẽ bị bỏ qua.

---

## WALK mode — READY TO WALK (FSM 500)

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ G1 WALK TUI  ·  MODE: WALK  ·  Tab or \=ARM  ·  ESC=quit              │
│ FSM    500  (walk/ready)                                                │
│        READY TO WALK                                                    │
│ cycle  1(damp) → 4(stand) → 500(walk/ready)                           │
│                                                                          │
│ vx     +0.15 m/s  [---------++---------]  W/S                           │
│ vy     +0.00 m/s  [----------|----------]  A/D                          │
│ omega  -0.05 r/s  [-----+----|----------]  Q/E                         │
│                                                                          │
│ step   0.05  (+/- to adjust)                                            │
│                                                                          │
│         [W fwd]                                                         │
│ [A left] [X stop] [D right]                                             │
│         [S back]                                                        │
│                                                                          │
│ msg  walk → vx=+0.15                                                   │
│                                                                          │
│ wasd move  q/e rotate  x stop  f FSM step                              │
│ 1=damp 3=sit 4=stand 5=walk  +/- speed  v status                       │
│ Tab or \ = arm mode   ESC=quit                                          │
└──────────────────────────────────────────────────────────────────────────┘
```

**`READY TO WALK`** — phím WASD hoạt động. Velocity bars hiển thị `+` tại vị trí hiện tại.

---

## WALK mode — Đang bấm `f` (FSM transition)

```text
│ msg  FSM 500 (walk/ready) requested…                                   │
│ fsm  FSM → 500 (walk/ready)                                            │
```

Dòng `fsm` là kết quả thật (async) — có thể `rejected (code=…)` hoặc `NO REPLY`.

---

## WALK mode — RPC lỗi

```text
│ !! 3 RPC lỗi liên tiếp — robot không phản hồi                          │
```

Banner đảo màu đỏ khi robot không trả lời liên tục.

---

## So sánh ARM vs WALK

| Thành phần | ARM mode | WALK mode |
|------------|----------|-----------|
| Header | `MODE: ARM · \=WALK` | `MODE: WALK · \=ARM` |
| Dòng chính | Joint + angle + bar | FSM + velocity bars |
| Phím di chuyển | ↑↓ (angle) | WASD (velocity) |
| Phím `q` | −step (xuống) | Rotate left |
| Phím `x` | Pending delete | Emergency stop |
| Joint selector | `[L0] L1 ...` | Không có |
| Velocity bars | Không có | `[---+---|---]` |
| FSM display | Không có | `FSM 500 (walk/ready)` |

---

## Kích thước Terminal

TUI cần terminal tối thiểu **80×21** ký tự. Nếu nhỏ hơn, một số dòng bị cắt.

```
Chiều rộng:  ≥ 80 cột
Chiều cao:   ≥ 21 hàng (20 hàng nội dung + header)
```

---

## Workflow minh họa

### Bước 1: Vào TUI

```bash
python3 scripts/control.py tui -y --walk
```

### Bước 2: ARM mode — Chỉnh tay

```
Bấm ← →  để chọn joint (L0..L6)
Bấm ↑ ↓  để tăng/giảm góc
Bấm Tab   để chuyển LEFT → RIGHT → BOTH
Bấm s + 3 để lưu pose vào slot 3
```

### Bước 3: Chuyển sang WALK

```
Bấm \
→ Header đổi thành "MODE: WALK"
→ Banner hiện "NOT READY"
```

### Bước 4: Vào walk/ready

```
Bấm 5
→ "FSM 500 (walk/ready) requested…"
→ Chờ banner đổi thành "READY TO WALK"
```

### Bước 5: Đi bộ

```
Bấm w → vx tăng (forward)
Bấm w → vx tăng thêm
Bấm d → vy giảm (strafe phải)
Bấm x → STOP
```

### Bước 6: Quay lại ARM

```
Bấm Tab hoặc \
→ Header đổi thành "MODE: ARM"
→ Tiếp tục chỉnh tay
```

### Bước 7: Thoát

```
Bấm ESC
→ Walk: StopMove
→ ARM: Safe release ~3s
→ Thoát TUI
```
