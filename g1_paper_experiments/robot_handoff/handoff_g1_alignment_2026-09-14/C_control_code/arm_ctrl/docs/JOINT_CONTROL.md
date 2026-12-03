# Điều khiển khớp realtime (`rt/arm_sdk`)

Entry: `ArmJointController` — `arm_ctrl/joint_controller.py`

## Pipeline

```text
User goal q_goal[15..28]
        │
        ▼
Velocity clip @ 250 Hz   (giống teleop clip_arm_q_target)
  scale = max|Δq| / (vmax × dt)
  q_cmd += Δq / max(scale, 1)
        │
        ▼
LowCmd:
  motor[12,13,14]  waist HOLD (frozen @ start)
  motor[15..28]    arms q_cmd, dq=0, kp/kd
  motor[29].q      weight 0..1  (arm_sdk enable)
  CRC → Write(rt/arm_sdk)
        │
        ▼
sub rt/lowstate → measured q (feedback / freeze)
```

## PD gains (khớp xr_teleoperate)

| Nhóm             | Motors       | kp     | kd      |
| ---------------- | ------------ | ------ | ------- |
| Shoulder / elbow | 15–18, 22–25 | **80** | **3.0** |
| Wrist            | 19–21, 26–28 | **40** | **1.5** |
| Waist (hold)     | 12–14        | **80** | **3.0** | ← `--kp-waist` / `--kd-waist` |

## Velocity limit

- `max_joint_speed = 20` rad/s (teleop `arm_velocity_limit`)
- `control_dt = 1/250` → max step ≈ **0.08 rad/frame** nếu 1 joint chạy full speed
- Clip **scale cả 14 joint** theo joint lệch nhiều nhất (cùng teleop)

## Khóa eo (waist)

Lúc `start()`:

1. Đọc measured waist 12, 13, 14
2. Lưu `_waist_hold`
3. Mỗi frame publish lại q hold — **CLI không chỉnh eo**

Log:

```text
Waist LOCKED (hold): WAIST_YAW=..., WAIST_ROLL=..., WAIST_PITCH=...
arm_sdk engaged (weight=1.00)
```

### Nếu eo vẫn thấy mềm / thả lỏng

"LOCKED" chỉ có nghĩa **lệnh đã được gửi**, không có nghĩa eo cứng. Độ cứng nằm
hoàn toàn ở `kp`/`kd`, mà eo phải đỡ **toàn bộ phần thân trên** — nên `kp=80`
vừa đủ giữ một cánh tay nhẹ vẫn có thể oằn ở eo.

**Chẩn đoán trước, chỉnh sau.** Dòng `waist` trong TUI ARM in cả hai số:

```text
waist  YAW=0.05(m0.06)  ROLL=0.00(m0.01)  PITCH=0.00(m0.00)  [LOCK kp=80 kd=3 err=0.010]
```

`YAW=0.05` là lệnh, `(m0.06)` là đo được, `err` là sai lệch lớn nhất trong ba trục.

| Quan sát | Kết luận | Xử lý |
|---|---|---|
| `err` nhỏ (≲0.02) nhưng đẩy vào thân vẫn thấy oằn | Lệnh **có** tới khớp, chỉ là gain mềm | Tăng `--kp-waist` |
| `err` lớn và không co lại | Lệnh **không** tới khớp | Gain vô dụng — xem mục dưới |
| Eo rung / lắc | kp quá cao so với kd | Tăng `--kd-waist` |

Chỉnh:

```bash
# Tăng dần, mỗi lần một bước, luôn tăng kd cùng kp
python3 scripts/control.py tui -y --kp-waist 150 --kd-waist 5
python3 scripts/control.py tui -y --kp-waist 250 --kd-waist 8

# Không command eo nữa, để controller của robot tự giữ
python3 scripts/control.py tui -y --no-waist-lock
```

> **Tăng kp một mình sẽ gây dao động.** Kp là lực kéo về, kd là giảm chấn; nâng
> kp mà không nâng kd thì eo sẽ lắc quanh vị trí đích. Nếu bắt đầu rung thì hạ
> kp về mức trước đó ngay — đừng cố nâng kd để chữa.

**Nếu `err` lớn (lệnh không tới khớp)** thì đây không phải chuyện gain. Hai khả
năng, và **chưa xác minh được** ở đây vì SDK không cài trên máy dev:

1. `arm_sdk` (weight ở `motor_cmd[29]`) có thể **không** được cấp quyền điều
   khiển khớp eo 12–14 ở firmware/FSM hiện tại — chỉ cấp cho tay 15–28. Kiểm tra
   bằng cách đọc source `g1_arm7_sdk_dds_example` trên máy điều khiển robot xem
   nó có ghi motor_cmd[12..14] hay không.
2. FSM: ở damp(1) / zero-torque(0) toàn thân mềm. Ở 500/stand thì controller
   locomotion đang hoạt động và có thể **tranh** quyền eo với arm_sdk.

Thử `--no-waist-lock` để so sánh: nếu eo mềm **y như nhau** dù có lock hay
không, thì lệnh eo đang bị bỏ qua và vấn đề nằm ở quyền điều khiển, không phải
ở `kp`.

## Joint limits

Mọi `set` / `nudge` / publish clamp theo bảng official Unitree (15–28).  
Chi tiết: [JOINT_LIMITS.md](JOINT_LIMITS.md).

## Safe release (thoát không búng)

**Nguyên nhân búng:** cắt thread publish khi `weight > 0`.

`stop(release=True)`:

1. Freeze goal/cmd = **measured**, `dq=0`
2. `_releasing=True` — không chase
3. Ramp **weight 1→0** ~3s, **vẫn publish**
4. Force weight=0, giữ thêm ~0.4s
5. Mới `join` thread

```text
Safe release: freeze pose, ramp arm_sdk weight → 0 ...
arm_sdk released (weight=0). Stopping stream.
```

**Không** `kill -9` process.

## Engage (start)

- Weight ramp 0→1
- Chờ weight ≥ 0.95 trước khi vào TUI
- Goal/cmd seed từ measured (không jump)

## go_pose / sequence

- Goal nội suy **S-curve (smootherstep)** theo `--play-ramp`
- Online vẫn clip 20 rad/s → chuyển động mượt theo goal curve

## API ngắn

```python
from arm_ctrl import ArmJointController

with ArmJointController(network="eth1") as arm:
    arm.nudge("le", 0.05)           # left elbow +0.05 rad
    arm.set_joint("L3", 0.5)        # absolute
    arm.go_pose({18: 0.8}, duration_s=1.5)
    arm.print_q()
# auto safe stop
```
