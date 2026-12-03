# Vận hành arm_ctrl

## Chuẩn bị

1. Robot G1 bật, LAN eth1 UP (`192.168.123.x`)
2. SDK: `~/projects/unitree_sdk2_python` trên `PYTHONPATH` (code tự thêm)
3. **Tắt** `xr_teleoperate` / process chiếm `rt/lowcmd` hoặc `rt/arm_sdk`
4. Dọn không gian quanh hai tay

```bash
cd ~/ACLAB_DEV/BLONG_DEV/arm_ctrl
ip -br addr | grep eth1   # phải UP
```

## CLI nhanh

```bash
# Trạng thái + FSM + đọc q
python3 scripts/control.py check

# High-level actions
python3 scripts/control.py list
python3 scripts/control.py run high_wave -y
python3 scripts/control.py release

# Chỉ đọc joint
python3 scripts/control.py q

# ★ Realtime TUI (khuyến nghị)
python3 scripts/control.py tui -y

# ★ TUI arm + walk (\ chuyển ARM ↔ WALK)
python3 scripts/control.py tui -y --walk

# ★ Walk standalone REPL (không arm stream)
python3 scripts/control.py walk

# Pose / sequence
python3 scripts/control.py pose list
python3 scripts/control.py pose save ready -y
python3 scripts/control.py pose go ready -y
python3 scripts/control.py seq set slot1 slot2 slot3 --name main
python3 scripts/control.py seq play main -y
```

## High-level action — FSM

Action RPC cần FSM **500 / 501 / 801** (walk/ready), **không** stand-only (FSM 4).

| Lỗi  | Ý nghĩa               | Xử lý                        |
| ---- | --------------------- | ---------------------------- |
| 7400 | `rt/arm_sdk` occupied | Tắt teleop / process arm_sdk |
| 7401 | Arm holding pose      | `release`                    |
| 7402 | Invalid action id     | `list`                       |
| 7404 | Invalid FSM           | Đưa robot về 500/501/801     |

Actions hay dùng: `shake_hand` (27), `high_wave` (26), `hug` (19), `release arm` (99).  
Một số action auto-release sau `--hold` giây.

## Realtime joints — checklist

- [ ] eth1 UP
- [ ] Không teleop
- [ ] `tui -y` → thấy `Waist LOCKED` + `arm_sdk engaged (weight≈1)`
- [ ] ↑↓ (hoặc **w**/**q**) chỉnh góc; **ESC** thoát
- [ ] Khi thoát: chờ **Safe release** ~3s (đừng kill -9)

## Walk — checklist

- [ ] eth1 UP, robot trên cùng subnet
- [ ] `tui -y --walk` hoặc `walk`
- [ ] FSM: `f` tiến một bậc damp→stand→walk, hoặc `5` vào thẳng walk/ready
- [ ] **Chờ banner đổi thành `READY TO WALK`** trước khi gõ WASD. Ở FSM khác
      (`NOT READY`) phím đi bộ bị TUI chặn — robot sẽ không nhấc chân dù
      `Move()` được chấp nhận
- [ ] WASD điều khiển (**q**/**e** xoay); **X** stop; **ESC** thoát
- [ ] Walk + arm chạy song song được (không xung đột DDS)

## Walk standalone

```bash
# REPL walk — không cần arm stream
python3 scripts/control.py walk

# Trong REPL:
walk> f        # CHỈ hiện FSM hiện tại (REPL khác TUI — không cycle)
walk> 5        # vào FSM 500 (walk/ready) — bắt buộc, nếu không w/a/s/d vô hiệu
walk> w        # forward
walk> w        # forward thêm
walk> d        # strafe phải
walk> x        # stop
walk> v        # xem status
walk> q        # thoát
```

## Defaults quan trọng (teleop-aligned)

| Flag            | Default      | Nguồn teleop          |
| --------------- | ------------ | --------------------- |
| `-n` / network  | `eth1`       | Robot LAN             |
| `--hz`          | **250**      | motor publish         |
| `--kp` / `--kd` | **80 / 3**   | kp_low / kd_low       |
| `--max-speed`   | **20** rad/s | arm_velocity_limit    |
| `--play-ramp`   | **1.5** s    | S-curve goal sequence |
| `--play-hold`   | **1.0** s    | hold giữa poses       |
| `--step`        | 0.04 rad     | nudge TUI             |

## An toàn

1. Không `kill -9` khi arm_sdk weight > 0 → dễ **búng khớp**
2. Thoát TUI chỉ bằng **`q`** (không ESC)
3. Limit joint Unitree luôn clamp (xem [JOINT_LIMITS.md](JOINT_LIMITS.md))
4. Eo (waist 12–14) **khóa** lúc start realtime — không chỉnh eo bằng CLI
5. Clear space trước `run` / `tui` / `seq play`
6. Walk: robot sẽ **đi thực** — dọn đường trước khi start FSM 500
