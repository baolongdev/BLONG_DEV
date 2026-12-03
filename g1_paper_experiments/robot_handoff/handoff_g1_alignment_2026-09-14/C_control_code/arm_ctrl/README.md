# arm_ctrl

Điều khiển **Unitree G1 EDU** cánh tay + đi bộ (Jetson · eth1 · CycloneDDS).

**Tài liệu đầy đủ:** [`docs/`](docs/README.md)

| Doc                                                | Nội dung                                          |
| -------------------------------------------------- | ------------------------------------------------- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)       | Ba mode (action/joint/walk), DDS, xung đột teleop |
| [docs/OPERATIONS.md](docs/OPERATIONS.md)           | Chạy hàng ngày, checklist                         |
| [docs/JOINT_CONTROL.md](docs/JOINT_CONTROL.md)     | `rt/arm_sdk`, PD, clip, waist lock, safe release  |
| [docs/TUI.md](docs/TUI.md)                         | TUI arm + walk, phím mũi tên, BOTH, undo, save    |
| [docs/POSES_SEQUENCES.md](docs/POSES_SEQUENCES.md) | Lưu / xóa / play chuỗi                            |
| [docs/JOINT_LIMITS.md](docs/JOINT_LIMITS.md)       | Limit official Unitree 0–28                       |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Búng thoát, không chỉnh được, 740x                |

---

## Nhanh

```bash
cd ~/ACLAB_DEV/BLONG_DEV/arm_ctrl

# High-level (RPC actions) — FSM 500/501/801
python3 scripts/control.py check
python3 scripts/control.py run high_wave -y

# Realtime joints (TUI) — tắt teleop trước
python3 scripts/control.py tui -y
# ESC = thoát an toàn (~3s safe release)

# TUI arm + walk (\ chuyển ARM ↔ WALK, Tab quay lại ARM)
python3 scripts/control.py tui -y --walk
python3 scripts/control.py tui -y --walk --kp-waist 150 --kd-waist 20

# Walk standalone REPL
python3 scripts/control.py walk
```

### Ba pipeline

```text
Action:  CLI ──RPC ExecuteAction──► robot skills
         CLI ──sub rt/lowstate──►  đọc q

Joint:   TUI ──pub rt/arm_sdk──►  LowCmd @ 250 Hz (teleop-aligned gains)
         TUI ──sub rt/lowstate──► feedback
         waist 12–14 LOCK · arms 15–28 · weight[29]

Walk:    TUI ──RPC LocoClient──►  rt/api/sport (velocity / FSM)
         Walk独立 — không trùng DDS với arm_sdk
```

Walk + Joint chạy **song song** trên DDS khác nhau — robot vừa đi vừa giữ pose tay.

### TUI phím chính

#### ARM mode

| Phím        | Việc                      |
| ----------- | ------------------------- |
| ← → ↑ ↓     | Chọn khớp / ±step         |
| Tab         | LEFT / RIGHT / **BOTH**   |
| u / 0       | Undo / về pose start      |
| s·g·x + 1–9 | Lưu / goto / xóa slot     |
| A · C · p   | Seq append / clear / play |
| **\\**      | Chuyển sang **WALK** mode |

#### WALK mode

Phím **không phân biệt hoa/thường** — `w` hay `W` đều được.

| Phím         | Việc                                                               |
| ------------ | ------------------------------------------------------------------ |
| w / s        | Forward / back (vx)                                                |
| a / d        | Strafe left / right (vy)                                           |
| q / e        | Rotate left / right (omega)                                        |
| x            | Emergency stop                                                     |
| f            | FSM tiến một bậc từ trạng thái thật: damp→stand→walk (dừng ở walk) |
| 1 / 3 / 4    | FSM: 1=damp 3=sit 4=stand                                          |
| 5            | FSM 500 (walk/ready)                                               |
| +/-          | Speed step adjust                                                  |
| **Tab · \\** | Chuyển sang **ARM** mode                                           |

**ESC** — thoát cả hai mode, safe release arm + stop walk. `q` **không** thoát: nó là phím di chuyển (ARM −step, WALK xoay trái).

Chi tiết phím: [docs/TUI.md](docs/TUI.md).

### Defaults (khớp xr_teleoperate arm)

|                  |                                 |
| ---------------- | ------------------------------- |
| Network          | `eth1`                          |
| Publish          | **250 Hz**                      |
| kp/kd arm        | **80 / 3** · wrist **40 / 1.5** |
| max-speed        | **20 rad/s**                    |
| play-ramp / hold | **1.5 s / 1.0 s**               |

### Cấu trúc

```text
arm_ctrl/
├── README.md
├── docs/                 # ← tài liệu
├── scripts/control.py
└── arm_ctrl/
    ├── constants.py
    ├── controller.py         # RPC actions
    ├── joint_controller.py   # arm_sdk stream
    ├── walk_controller.py    # LocoClient (walk/FSM)
    ├── pose_store.py
    └── tui_arrows.py         # curses TUI (arm + walk)
```

Pose lưu: `~/.config/arm_ctrl/poses.json`
