# arm_ctrl — Tài liệu

Điều khiển **Unitree G1 EDU** cánh tay + đi bộ trên Jetson (eth1 / CycloneDDS).

| Doc                                                | Nội dung                                          |
| -------------------------------------------------- | ------------------------------------------------- |
| [**USAGE_GUIDE.md**](USAGE_GUIDE.md)               | **Hướng dẫn sử dụng chi tiết** (mới bắt đầu xem đây) |
| [ARCHITECTURE.md](ARCHITECTURE.md)                 | Ba mode (action/joint/walk), DDS topics, pipeline, xung đột teleop |
| [OPERATIONS.md](OPERATIONS.md)                     | Chạy CLI / TUI hàng ngày, checklist an toàn       |
| [JOINT_CONTROL.md](JOINT_CONTROL.md)               | Realtime `rt/arm_sdk`, PD, velocity clip, waist lock, safe release |
| [TUI.md](TUI.md)                                   | TUI arm + walk, phím mũi tên, WASD, BOTH arms, undo, save |
| [POSES_SEQUENCES.md](POSES_SEQUENCES.md)           | Lưu góc, xóa, sequence play                       |
| [JOINT_LIMITS.md](JOINT_LIMITS.md)                 | Bảng limit official Unitree G1 0–28               |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md)           | Búng khi thoát, không chỉnh được, 7400/7404       |

**Code:** `arm_ctrl/` · **CLI:** `scripts/control.py` · **Env:** Python + `~/projects/unitree_sdk2_python`
