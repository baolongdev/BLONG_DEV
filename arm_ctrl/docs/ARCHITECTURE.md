# Kiến trúc arm_ctrl

## Vị trí trong monorepo

```text
~/ACLAB_DEV/BLONG_DEV/
├── arm_ctrl/          ← package này
├── hand_ctrl/         # Inspire hand
└── xr_teleoperate/    # VR teleop (IK + rt/lowcmd)
```

## Ba chế độ điều khiển

| Mode                  | Module                                | Đường dữ liệu                             | Use case                  |
| --------------------- | ------------------------------------- | ----------------------------------------- | ------------------------- |
| **High-level action** | `controller.ArmActionController`      | RPC `G1ArmActionClient.ExecuteAction(id)` | wave, hug, shake hand…    |
| **Realtime joints**   | `joint_controller.ArmJointController` | DDS **`rt/arm_sdk`** stream `LowCmd`      | TUI / CLI chỉnh từng khớp |
| **Walk/locomotion**   | `walk_controller.WalkController`      | RPC `LocoClient` → `rt/api/sport`         | Đi bộ, FSM, velocity      |

```text
# High-level
CLI run ──RPC ExecuteAction──► arm-action service (robot)
       ──sub rt/lowstate──►    đọc q

# Realtime
CLI/TUI ──pub rt/arm_sdk──►    LowCmd (q, kp, kd) motors 12–14 waist + 15–28 arms
        ──sub rt/lowstate──►   feedback q
        motor[29].q = weight   1=enable arm_sdk, 0=release

# Walk
CLI/TUI ──RPC LocoClient──►    rt/api/sport/request (velocity, FSM)
        ──RPC response──►      rt/api/sport/response
```

**Walk + Realtime chạy song song** trên DDS khác nhau — robot vừa đi vừa giữ pose tay.

## Mạng

| NIC      | Vai trò                                                   |
| -------- | --------------------------------------------------------- |
| **eth1** | Robot LAN `192.168.123.x` (mặc định `DDS_IF` / `-n eth1`) |
| wlan0    | Không dùng cho DDS robot                                  |

```python
ChannelFactoryInitialize(0, "eth1")  # domain 0 = real robot
```

## Topic DDS

| Topic                   | Hướng       | Type                          | Mode            |
| ----------------------- | ----------- | ----------------------------- | --------------- |
| `rt/arm_sdk`            | Pub → robot | `unitree_hg.msg.dds_.LowCmd_` | Realtime joints |
| `rt/lowstate`           | Sub ← robot | `LowState_`                   | Cả hai mode     |
| `rt/api/sport/request`  | Client →    | JSON (velocity/FSM)           | Walk            |
| `rt/api/sport/response` | ← Server    | JSON (code/data)              | Walk            |
| (RPC arm-action)        | Client call | JSON `{"data": action_id}`    | High-level only |

**xr_teleoperate (debug)** publish `rt/lowcmd` — **không** chạy song song với arm_ctrl realtime.

## Cấu trúc package

```text
arm_ctrl/
├── README.md                 # entry ngắn
├── docs/                     # tài liệu (thư mục này)
├── scripts/control.py        # CLI thống nhất
└── arm_ctrl/
    ├── constants.py          # limits, gains, defaults (khớp teleop) + FSM/walk
    ├── controller.py         # ArmActionController (RPC)
    ├── joint_controller.py   # ArmJointController (arm_sdk stream)
    ├── walk_controller.py    # WalkController (LocoClient, FSM, velocity)
    ├── pose_store.py         # poses.json + sequences
    └── tui_arrows.py         # curses TUI (arm + walk, \ switches mode)
```

## Xung đột với xr_teleoperate

| Teleop              | arm_ctrl     | Kết quả                   |
| ------------------- | ------------ | ------------------------- |
| Debug `rt/lowcmd`   | RPC action   | Có thể lỗi / tranh chấp   |
| Debug `rt/lowcmd`   | `rt/arm_sdk` | Tranh chấp điều khiển tay |
| Motion `rt/arm_sdk` | `rt/arm_sdk` | **7400** occupied         |
| Tắt teleop          | arm_ctrl     | OK                        |

**Quy tắc:** tắt teleop trước khi dùng arm_ctrl TUI/joint.

Walk (LocoClient) **không** xung đột với arm_sdk — dùng DDS topic riêng (`rt/api/sport`).

## So khớp xr_teleoperate (realtime)

`ArmJointController` bám `G1_29_ArmController` trong teleop:

| Tham số                | Giá trị                                  |
| ---------------------- | ---------------------------------------- |
| Publish Hz             | **250**                                  |
| kp / kd shoulder–elbow | **80 / 3**                               |
| kp / kd wrist          | **40 / 1.5**                             |
| Velocity clip          | **20 rad/s** (`clip_arm_q_target` style) |
| LowCmd `dq`            | **0**                                    |

Khác: teleop dùng `rt/lowcmd` + IK; arm_ctrl dùng `rt/arm_sdk` + joint goal trực tiếp + **khóa eo**.
