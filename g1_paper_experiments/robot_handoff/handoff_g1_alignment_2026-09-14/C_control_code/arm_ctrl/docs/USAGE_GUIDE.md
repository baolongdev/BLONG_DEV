# Hướng dẫn sử dụng arm_ctrl — Chi tiết

Điều khiển **Unitree G1 EDU** cánh tay + đi bộ trên Jetson (eth1 / CycloneDDS).

---

## Mục lục

1. [Yêu cầu hệ thống](#1-yêu-cầu-hệ-thống)
2. [Cài đặt & Kiểm tra](#2-cài-đặt--kiểm-tra)
3. [Kiến trúc tổng quan](#3-kiến-tổng-quan)
4. [Chế độ điều khiển](#4-chế-điều-khiển)
5. [CLI tham chiếu đầy đủ](#5-cli-tham-chiếu-đầy-đủ)
6. [TUI — Điều khiển bằng phím](#6-tui--điều-khiển-bằng-phím)
7. [Pose & Sequence](#7-pose--sequence)
8. [Walk / Đi bộ](#8-walk--đi-bộ)
9. [Tham số & Tùy chỉnh](#9-tham-số--tùy-chỉnh)
10. [API Python](#10-api-python)
11. [An toàn](#11-an-toàn)
12. [Xử lý sự cố](#12-xử-lý-sự-cố)

---

## 1. Yêu cầu hệ thống

| Mục | Yêu cầu |
|-----|----------|
| Robot | Unitree G1 EDU, bật nguồn |
| Network | eth1 UP, IP `192.168.123.x` (robot LAN) |
| SDK | `~/projects/unitree_sdk2_python` (code tự thêm `sys.path`) |
| Python | 3.10+ |
| Teleop | **Phải tắt** `xr_teleoperate` trước khi dùng arm_ctrl |

```bash
# Kiểm tra eth1
ip -br addr | grep eth1   # phải UP

# Kiểm tra robot trên subnet
ping 192.168.123.x        # IP của robot
```

---

## 2. Cài đặt & Kiểm tra

```bash
cd ~/ACLAB_DEV/BLONG_DEV/arm_ctrl

# Kiểm tra trạng thái robot (FSM, joints, connection)
python3 scripts/control.py check

# Danh sách actions + joint limits
python3 scripts/control.py list
```

### `check` — Kiểm tra nhanh

```bash
python3 scripts/control.py check
python3 scripts/control.py check -n eth1
```

Output:
```
=== G1 arm check ===
  network: eth1
  ifaces:  eth0, eth1

  motion mode: <mode>
  FSM id:      500  (need 500/501/801 for arm actions)
  arm-action OK FSM: True
  lowstate:    yes

  LEFT  {'LeftShoulderPitch': 0.1, 'LeftShoulderRoll': -0.2, ...}
  RIGHT {'RightShoulderPitch': 0.1, ...}
```

---

## 3. Kiến trúc tổng quan

```text
arm_ctrl/
├── README.md
├── docs/                     # Tài liệu
├── scripts/control.py        # CLI thống nhất
└── arm_ctrl/
    ├── constants.py          # Limits, gains, defaults, FSM labels
    ├── controller.py         # ArmActionController (RPC high-level)
    ├── joint_controller.py   # ArmJointController (rt/arm_sdk stream)
    ├── walk_controller.py    # WalkController (LocoClient, FSM, velocity)
    ├── pose_store.py         # poses.json + sequences
    └── tui_arrows.py         # curses TUI (arm + walk)
```

### Ba pipeline điều khiển

```text
┌─────────────────────────────────────────────────────────────────┐
│  Pipeline 1: High-level Action (RPC)                           │
│  CLI ──RPC ExecuteAction──► robot arm-action service            │
│  CLI ──sub rt/lowstate──►  đọc q                               │
│  Dùng cho: shake_hand, wave, hug, ...                          │
│  Cần FSM 500/501/801                                           │
└─────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────┐
│  Pipeline 2: Realtime Joints (DDS rt/arm_sdk)                  │
│  TUI ──pub rt/arm_sdk──►  LowCmd @ 250 Hz                     │
│  motor_cmd[12..14] = waist LOCK (frozen)                      │
│  motor_cmd[15..28] = arms (q, kp, kd)                         │
│  motor_cmd[29].q   = weight (0..1 enable)                     │
│  Dùng cho: TUI chỉnh từng khớp, fine control                  │
└─────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────┐
│  Pipeline 3: Walk / Locomotion (RPC LocoClient)                │
│  TUI ──RPC LocoClient──►  rt/api/sport (velocity / FSM)       │
│  Walk chạy song song — không trùng DDS với arm_sdk             │
│  Dùng cho: đi bộ, FSM transitions, velocity control           │
└─────────────────────────────────────────────────────────────────┘
```

**Quan trọng:** Walk + Realtime chạy **song song** trên DDS topic riêng nhau — robot vừa đi vừa giữ pose tay.

---

## 4. Chế độ điều khiển

### 4.1 High-level Action (RPC)

```bash
# Liệt kê actions
python3 scripts/control.py list

# Chạy action
python3 scripts/control.py run shake_hand -y
python3 scripts/control.py run high_wave -y
python3 scripts/control.py run hug -y
python3 scripts/control.py run release arm

# Không auto-release
python3 scripts/control.py run shake_hand -y --no-release --hold 5
```

**Actions có sẵn:**

| ID  | Action          | Cần release? |
|-----|-----------------|:------------:|
| 11  | two-hand kiss   |      |
| 12  | left kiss       |      |
| 13  | right kiss      |      |
| 15  | hands up        |  ✓   |
| 17  | clap            |      |
| 18  | high five       |  ✓   |
| 19  | hug             |  ✓   |
| 20  | heart           |  ✓   |
| 21  | right heart     |  ✓   |
| 22  | reject          |  ✓   |
| 23  | right hand up   |  ✓   |
| 24  | x-ray           |  ✓   |
| 25  | face wave       |      |
| 26  | high wave       |      |
| 27  | shake hand      |  ✓   |
| 99  | release arm     |      |

**Lỗi thường gặp:**

| Code | Ý nghĩa                | Xử lý |
|------|------------------------|-------|
| 7400 | `rt/arm_sdk` occupied  | Tắt teleop / process arm_sdk |
| 7401 | Arm holding pose       | `python3 scripts/control.py release` |
| 7402 | Invalid action id      | `list` để xem danh sách |
| 7404 | Invalid FSM            | Đưa robot về 500/501/801 |

### 4.2 Realtime Joint Control (TUI)

```bash
# TUI cơ bản — chỉnh góc bằng mũi tên
python3 scripts/control.py tui -y

# TUI với walk mode (\ chuyển ARM ↔ WALK)
python3 scripts/control.py tui -y --walk

# Tùy chỉnh
python3 scripts/control.py tui -y --joint le --step 0.03 --max-speed 10
```

### 4.3 Fine Control (Text REPL)

```bash
# REPL nhỏ giọt — an toàn hơn TUI cho lần đầu
python3 scripts/control.py fine -y

# Nudge một bước
python3 scripts/control.py nudge le + -y
python3 scripts/control.py nudge le 3deg -y --deg 3
python3 scripts/control.py nudge L3 -0.05 -y

# Set joint tuyệt đối
python3 scripts/control.py set le 0.5 -y
python3 scripts/control.py set le 0.5 -y --force  # bỏ max_delta
```

### 4.4 Walk Standalone

```bash
python3 scripts/control.py walk
```

---

## 5. CLI tham chiếu đầy đủ

### Cú pháp chung

```bash
python3 scripts/control.py [global-flags] <command> [command-flags]
```

**Global flags:**

| Flag | Mô tả | Default |
|------|-------|---------|
| `-n`, `--network` | DDS interface | `eth0` |

### `check` — Kiểm tra trạng thái

```bash
python3 scripts/control.py check [-n eth1]
```

### `list` — Danh sách actions + joint limits

```bash
python3 scripts/control.py list [-n eth1]
```

### `run` — Chạy high-level action

```bash
python3 scripts/control.py run <action> [-y] [--no-release] [--hold N]
```

| Flag | Mô tả | Default |
|------|-------|---------|
| `action` | Tên action (shake_hand, high_wave, ...) | — |
| `-y` | Bỏ qua confirm | — |
| `--no-release` | Không auto-release sau pose | — |
| `--hold` | Giữ pose trước khi release (giây) | 2.0 |

### `release` — Release arm action

```bash
python3 scripts/control.py release [-n eth1]
```

### `q` — Đọc góc joints

```bash
python3 scripts/control.py q [-n eth1]
```

### `tui` — TUI toàn màn hình

```bash
python3 scripts/control.py tui [-y] [--walk] [--joint <name>]
    [--step <rad>] [--max-delta <rad>] [--max-speed <rad/s>]
    [--hz <freq>] [--kp <val>] [--kd <val>]
    [--kp-waist <val>] [--kd-waist <val>] [--no-waist-lock]
    [--play-ramp <s>] [--play-hold <s>]
```

| Flag | Mô tả | Default |
|------|-------|---------|
| `-y` | Bỏ qua confirm | — |
| `--walk`, `-w` | Bật walk mode | — |
| `--joint` | Joint bắt đầu | `le` |
| `--step` | Step size mỗi lần bấm (rad) | 0.04 |
| `--max-delta` | Max \|Δq\| mỗi lệnh (rad) | 0.08 |
| `--max-speed` | Max joint speed (rad/s) | 20.0 |
| `--hz` | Publish frequency | 250 |
| `--kp` | Arm PD kp | 80.0 |
| `--kd` | Arm PD kd | 3.0 |
| `--kp-waist` | Waist hold kp | 80.0 |
| `--kd-waist` | Waist hold kd | 3.0 |
| `--no-waist-lock` | Không command waist 12-14 | — |
| `--play-ramp` | S-curve ramp giữa poses (s) | 1.5 |
| `--play-hold` | Hold mỗi pose khi play (s) | 1.0 |

### `fine` / `joints` — REPL nhỏ giọt

```bash
python3 scripts/control.py fine [-y] [--joint <name>] [joint-flags]
python3 scripts/control.py joints [-y] [--joint <name>] [joint-flags]
```

### `nudge` — Một bước nhỏ

```bash
python3 scripts/control.py nudge <joint> [delta] [-y] [--deg <N>] [--sign +|-]
```

| Arg | Mô tả | Default |
|-----|-------|---------|
| `joint` | L0..L6, R0..R6, le, re, 15..28 | — |
| `delta` | `+`, `-`, `+2`, `-3`, `0.05`, `3deg` | `+` |
| `--deg` | Delta bằng độ (override delta) | — |
| `--sign` | Sign khi dùng `--deg` | `+` |

### `set` — Set joint tuyệt đối

```bash
python3 scripts/control.py set <joint> <q_rad> [-y] [--relative] [--force]
```

| Flag | Mô tả | Default |
|------|-------|---------|
| `--relative`, `-r` | Cộng vào goal hiện tại | — |
| `--force` | Bỏ max_delta (vẫn clamp Unitree limit) | — |

### `set-side` — Set 7 joints một bên

```bash
python3 scripts/control.py set-side <left|right> --q <v1,v2,...,v7> [-y]
```

### `home` — Ramp tất cả về 0

```bash
python3 scripts/control.py home [-y] [--ramp <s>]
```

### `hold-pose` — Giữ pose hiện tại

```bash
python3 scripts/control.py hold-pose [-y] [--hold <s>]
```

### `pose` — Quản lý poses

```bash
python3 scripts/control.py pose list
python3 scripts/control.py pose show <name>
python3 scripts/control.py pose save <name> [-y] [--note <text>]
python3 scripts/control.py pose delete <name>
python3 scripts/control.py pose go <name> [-y] [--ramp <s>] [--hold <s>]
```

### `seq` — Quản lý sequences

```bash
python3 scripts/control.py seq list
python3 scripts/control.py seq set <pose1> <pose2> ... [--name main]
python3 scripts/control.py seq append <pose> [--name main]
python3 scripts/control.py seq clear [--name main]
python3 scripts/control.py seq play [name] [-y] [--hold <s>] [--ramp <s>]
```

### `walk` — Walk standalone REPL

```bash
python3 scripts/control.py walk [-n eth1]
```

---

## 6. TUI — Điều khiển bằng phím

```bash
python3 scripts/control.py tui -y          # ARM only
python3 scripts/control.py tui -y --walk   # ARM + WALK
```

### ARM mode

| Phím | Việc |
|------|------|
| **← →** | Chọn joint (trong side hiện tại) |
| **↑ ↓** | +step / −step (góc nhỏ) |
| **w / q** hoặc **+ / −** | Cùng ↑ / ↓ (dự phòng) |
| **Tab** | Side: **LEFT → RIGHT → BOTH** |
| **\\** | Chuyển sang **WALK mode** |
| **[ ]** | Step nhỏ hơn / lớn hơn |
| **u** | Undo pose trước |
| **0** | Về pose lúc vào TUI |
| **h** | Hold: goal ← measured |
| **s** rồi **1–9** | Lưu pose → slot N |
| **g** rồi **1–9** | Load slot N |
| **x** rồi **1–9** | Xóa slot N |
| **A** | Append pose vào sequence `main` |
| **C** | Clear sequence `main` |
| **p** | Play sequence (hoặc slot 1→9 nếu seq rỗng) |
| **l** | Xem slots / sequence |
| **r** | Reset step về default |
| **ESC** | **Thoát** + safe release (~3s) |

**Lưu ý quan trọng:**
- **`q` KHÔNG thoát** — `q` là phím di chuyển (−step)
- **ESC** là phím thoát duy nhất
- Khi có prompt `s`/`g`/`x` đang mở: ESC **thứ nhất** hủy prompt, ESC **thứ hai** thoát

### WALK mode

| Phím | Việc |
|------|------|
| **w** | Forward (tăng vx) |
| **s** | Back (giảm vx) |
| **a** | Strafe left (tăng vy) |
| **d** | Strafe right (giảm vy) |
| **q** | Rotate left (tăng omega) |
| **e** | Rotate right (giảm omega) |
| **x** | Emergency stop (vx=vy=ω=0) |
| **f** | FSM tiến một bậc: damp→stand→walk, dừng ở walk |
| **1** | FSM 1 (damp) |
| **3** | FSM 3 (sit) |
| **4** | FSM 4 (stand) |
| **5** | FSM 500 (walk/ready) |
| **+/-** | Speed step ±0.01 |
| **v** | Hiển thị status |
| **Tab / \\** | Quay lại ARM mode |
| **ESC** | Thoát cả hai mode |

**FSM transitions:**

```text
damp (1) ──► stand (4) ──► walk/ready (500) ──► walk
```

- **f** tính từ FSM thật của robot, **dừng ở walk/ready**, không quay vòng
- Phím **không phân biệt hoa/thường**: `x` hay `X` đều dừng

### BOTH arms

Tab → `BOTH`: ↑↓ áp **cùng Δ** lên L và R cùng index DOF (L3+R3 elbow, ...).

### Màn hình TUI

ARM mode:
```
 G1 ARM TUI  ·  MODE: ARM  ·  \=WALK  ·  Tab=side  ·  ESC=quit
side   [LEFT]   Tab=cycle side   undo=0     store=poses.json
joint  L3   id=18   LeftElbow
limit  [-1.0472,2.0944] rad  (-60°..120°)

meas    0.1234 rad  (   7.07°)
cmd     0.1234 rad  (   7.07°)
goal    0.1234 rad  (   7.07°)
bar    [------------|------------------]

step 0.0400rad (2.29°)  maxΔ 0.0800  lastΔ +0.0000
msg  ready  (ARM: arrows move joints · Tab=side · \=walk · ESC=quit)

 [L0] [L1] [L2] [L3] [L4] [L5] [L6]
slots  *1*  2   *3*  4   5   6   7   8   9
seq main (0): (empty — p uses slots 1-9)
```

WALK mode:
```
 G1 WALK TUI  ·  MODE: WALK  ·  Tab or \=ARM  ·  ESC=quit
FSM    500  (walk/ready)
       READY TO WALK
cycle  1(damp) → 4(stand) → 500(walk/ready)

vx     +0.00 m/s  [------|------]  W/S
vy     +0.00 m/s  [------|------]  A/D
omega  +0.00 r/s  [------|------]  Q/E

step   0.05  (+/- to adjust)

        [W fwd]
[A left] [X stop] [D right]
        [S back]
```

---

## 7. Pose & Sequence

### Lưu trữ

File: `~/.config/arm_ctrl/poses.json`

```json
{
  "version": 1,
  "poses": {
    "slot1": {
      "q": { "15": 0.1, "16": 0.0, "18": 0.5, "22": 0.1, ... },
      "note": "tui",
      "ts": "2026-07-15T12:00:00"
    }
  },
  "sequences": {
    "main": ["slot1", "slot2", "ready"]
  }
}
```

- Mỗi pose: **14 joint** arm (motor id 15–28), dual-arm
- Sequence: list tên pose theo thứ tự play

### TUI workflow

```text
1. tui -y            → chỉnh tay bằng mũi tên
2. Tab               → chọn BOTH nếu cần cả 2 tay
3. s + 1             → lưu pose hiện tại vào slot 1
4. s + 2             → lưu pose khác vào slot 2
5. p                 → play chuỗi (slot 1 → 2 → ...)
6. A                 → append pose hiện tại vào sequence 'main'
7. p                 → play sequence 'main'
8. u                 → undo nếu lỡ chỉnh
```

### CLI workflow

```bash
# Lưu pose hiện tại
python3 scripts/control.py pose save ready -y
python3 scripts/control.py pose save ready --note "pre-grasp"

# Đọc pose
python3 scripts/control.py pose list
python3 scripts/control.py pose show ready

# Đi tới pose
python3 scripts/control.py pose go ready -y --ramp 1.5

# Xóa
python3 scripts/control.py pose delete ready

# Sequence
python3 scripts/control.py seq set slot1 slot2 ready --name main
python3 scripts/control.py seq append wave --name main
python3 scripts/control.py seq list
python3 scripts/control.py seq play main -y --hold 1 --ramp 1.5
python3 scripts/control.py seq clear --name main
```

### Lưu ý khi play

- S-curve `--play-ramp` giữa các pose (mặc định 1.5s)
- Hold `--play-hold` mỗi pose (mặc định 1.0s)
- **ESC** hủy play giữa chừng (dừng tại pose hiện tại)

---

## 8. Walk / Đi bộ

### Walk trong TUI

```bash
python3 scripts/control.py tui -y --walk
```

1. Bấm `\` chuyển sang WALK mode
2. Bấm **5** hoặc **f** để vào FSM 500 (walk/ready)
3. **Chờ banner đổi thành `READY TO WALK`**
4. WASD điều khiển

### Walk standalone REPL

```bash
python3 scripts/control.py walk
```

```
walk> 5        # vào FSM 500 (walk/ready)
walk> w        # forward
walk> w        # forward thêm
walk> d        # step phải
walk> x        # stop
walk> v        # status
walk> q        # thoát
```

**Lệnh REPL:**

| Lệnh | Mô tả |
|-------|-------|
| `w` | Forward (tăng vx) |
| `s` | Back (giảm vx) |
| `a` | Strafe left (tăng vy) |
| `d` | Strafe right (giảm vy) |
| `z` | Rotate left (tăng omega) |
| `e` | Rotate right (giảm omega) |
| `x` | Emergency stop |
| `f` | Hiện FSM hiện tại |
| `v` | Status FSM + velocity |
| `+` | Tăng speed step |
| `-` | Giảm speed step |
| `1` | FSM 1 (damp) |
| `3` | FSM 3 (sit) |
| `4` | FSM 4 (stand) |
| `5` | FSM 500 (walk/ready) |
| `damp` | FSM 1 (damp) |
| `stand` | FSM 4 (stand) |
| `walk` | FSM 500 (walk/ready) |
| `q` | Thoát |

### Velocity decay

Khi ngừng nhấn phím **0.8s** → velocity tự giảm về 0 theo hàm mũ.

| Nhịp gõ | Vận tốc đỉnh | Vận tốc đáy |
|----------|-------------|-------------|
| ≤ 0.8s | Tăng dần tới max 0.6 | Không giảm |
| 0.9s | 0.18 m/s | 0.13 m/s |
| 1.0s | 0.10 m/s | 0.05 m/s |
| 1.5s | 0.055 m/s | 0.005 m/s |

---

## 9. Tham số & Tùy chỉnh

### Defaults (khớp xr_teleoperate)

| Tham số | Giá trị | Ghi chú |
|---------|---------|---------|
| Network | `eth0` | Robot LAN通常是 `eth1` |
| Publish Hz | **250** | motor publish rate |
| kp arm | **80.0** | shoulder/elbow |
| kd arm | **3.0** | shoulder/elbow |
| kp wrist | **40.0** | wrist roll/pitch/yaw |
| kd wrist | **1.5** | wrist roll/pitch/yaw |
| kp waist | **80.0** | waist hold |
| kd waist | **3.0** | waist hold |
| max_joint_speed | **20.0** rad/s | velocity clip |
| step (TUI) | **0.04** rad | nudge step |
| max_delta | **0.08** rad | max \|Δq\| per command |
| play_ramp | **1.5** s | S-curve goal |
| play_hold | **1.0** s | hold giữa poses |
| walk_speed_step | **0.05** | velocity increment |
| walk_max_speed | **0.6** | max velocity |

### Tùy chỉnh waist

```bash
# Tăng waist stiffness (khi eo mềm)
python3 scripts/control.py tui -y --kp-waist 150 --kd-waist 5

# Không lock waist
python3 scripts/control.py tui -y --no-waist-lock
```

### Tùy chỉnh fine control

```bash
# Step nhỏ hơn (chính xác hơn)
python3 scripts/control.py tui -y --step 0.02 --max-delta 0.04

# Max speed thấp hơn (an toàn hơn)
python3 scripts/control.py tui -y --max-speed 10

# Play chậm hơn
python3 scripts/control.py tui -y --play-ramp 2.5 --play-hold 1.5
```

---

## 10. API Python

### ArmJointController

```python
from arm_ctrl import ArmJointController

# Context manager — auto safe stop
with ArmJointController(network="eth1") as arm:
    # Đọc góc
    measured = arm.get_measured_q()  # {15: 0.1, 16: -0.2, ...}
    targets = arm.get_target_q()
    cmds = arm.get_cmd_q()

    # Nudge (an toàn, capped)
    arm.nudge("le", 0.05)           # left elbow +0.05 rad
    arm.nudge("L3", -0.02)          # left elbow -0.02 rad

    # Set joint tuyệt đối
    arm.set_joint("le", 0.5)        # absolute
    arm.set_joint(18, 0.5)          # motor id 18

    # Set side
    arm.set_side("left", [0.1, 0.2, 0.3, 0.5, 0.1, 0.1, 0.1])

    # Set all 14 joints
    arm.set_all([0.1] * 14)

    # Go pose với S-curve
    arm.go_pose({18: 0.8, 25: 0.8}, duration_s=1.5)

    # Go home (zeros)
    arm.go_home(duration_s=2.0)

    # Hold current
    arm.hold_current()

    # Print
    arm.print_q()
    arm.print_q("left")
```

### ArmActionController

```python
from arm_ctrl import ArmActionController

c = ArmActionController(network="eth1")
time.sleep(0.3)

# Status
c.print_status()

# List actions
actions = c.list_actions()

# Execute
code = c.execute("shake_hand", auto_release=True, hold=2.0)

# Release
c.release()
```

### WalkController

```python
from arm_ctrl import WalkController

wc = WalkController(network="eth1")
wc.start_heartbeat()

# Velocity
wc.bump(dvx=0.05)     # forward
wc.bump(dvy=-0.05)    # strafe right
wc.bump(domega=0.1)   # rotate left
wc.stop()              # emergency stop

# FSM
wc.set_fsm(500)        # walk/ready
wc.fsm_id()            # current FSM id
wc.fsm_cached()        # (fsm_id, age_seconds)

wc.stop_heartbeat()
wc.stop()
```

### PoseStore

```python
from arm_ctrl.pose_store import PoseStore

store = PoseStore()  # ~/.config/arm_ctrl/poses.json

# Poses
store.put_pose("ready", qmap_14, note="...")
store.put_slot(1, qmap_14)
q = store.get_pose_qmap("ready")
store.delete_pose("ready")

# Sequences
store.set_sequence("main", ["slot1", "ready"])
store.append_sequence("ready", "main")
steps = store.get_sequence("main")
store.clear_sequence("main")

# Summary
print(store.format_summary())
```

---

## 11. An toàn

### Quy tắc vàng

1. **Không `kill -9`** khi arm_sdk weight > 0 → dễ **búng khớp**
2. **Thoát TUI bằng ESC** (không Ctrl+C giữa release)
3. **Clear space** trước khi `run` / `tui` / `seq play`
4. **Tắt teleop** trước khi dùng arm_ctrl
5. **Limit joint** Unitree luôn clamp — không thể vượt biên hãng

### Safe release khi thoát

```text
ESC → StopMove (walk) → freeze pose → ramp weight 1→0 (~3s) → stop stream
```

Luôn chờ log:
```
Safe release: freeze pose, ramp arm_sdk weight → 0 ...
arm_sdk released (weight=0). Stopping stream.
```

### Walk an toàn

- Robot sẽ **đi thực** — dọn đường trước khi start FSM 500
- **X** stop ngay lập tức
- WASD chỉ hoạt động ở FSM 500/501/801

### Xung đột với teleop

| Teleop | arm_ctrl | Kết quả |
|--------|----------|---------|
| Debug `rt/lowcmd` | RPC action | Lỗi / tranh chấp |
| Debug `rt/lowcmd` | `rt/arm_sdk` | Tranh chấp điều khiển |
| Motion `rt/arm_sdk` | `rt/arm_sdk` | **7400** occupied |
| Tắt teleop | arm_ctrl | OK |

---

## 12. Xử lý sự cố

### Khớp búng khi thoát

**Nguyên nhân:** Cắt publish khi weight > 0.

**Xử lý:**
1. Thoát bằng **ESC** (không kill -9)
2. Chờ log `Safe release ... weight=0`
3. Nếu vẫn giật: kiểm tra có process khác publish arm_sdk không

### Không chỉnh được góc (↑↓ không ăn)

| Nguyên nhân | Xử lý |
|-------------|-------|
| Kẹt mode SAVE (`s`) | Bấm mũi tên hoặc ESC cancel |
| `arm_sdk` weight ≈ 0 | Kiểm tra log `engaged (weight≈1)` |
| Teleop đang chạy | Tắt xr_teleoperate |
| eth1 down | `ip -br addr` |

### Eo (waist) không cố định

Kiểm tra TUI ARM dòng `waist`:
```text
waist  YAW=0.05(m0.06)  ROLL=0.00(m0.01)  [LOCK kp=80 kd=3 err=0.010]
```

| Quan sát | Kết luận | Xử lý |
|----------|----------|-------|
| `err` nhỏ, đẩy vẫn mềm | Gain mềm | Tăng `--kp-waist` |
| `err` lớn, không co lại | Lệnh không tới joint | Thử `--no-waist-lock` |
| Eo rung | kp quá cao | Tăng `--kd-waist` |

### Timeout / không kết nối

```bash
# Kiểm tra eth1
ip -br addr | grep eth1

# Kiểm tra lowstate
python3 scripts/control.py q -n eth1

# Kiểm tra interface
python3 scripts/control.py list
```

### Walk không di chuyển

1. Kiểm tra banner: `READY TO WALK` hay `NOT READY`
2. Nếu `NOT READY` → bấm **5** (FSM 500)
3. Nếu `FSM UNKNOWN` → robot có thể chưa kết nối

### Pose file ở đâu?

```
~/.config/arm_ctrl/poses.json
```

Xóa file = xóa toàn bộ slot/sequence. Backup trước nếu cần.

---

## Quick Reference Card

```bash
# Kiểm tra
python3 scripts/control.py check

# High-level action
python3 scripts/control.py run shake_hand -y

# TUI arm
python3 scripts/control.py tui -y

# TUI arm + walk
python3 scripts/control.py tui -y --walk

# Walk standalone
python3 scripts/control.py walk

# Nudge
python3 scripts/control.py nudge le + -y

# Pose
python3 scripts/control.py pose save ready -y
python3 scripts/control.py pose go ready -y

# Sequence
python3 scripts/control.py seq play main -y

# Thoát TUI: ESC
```
