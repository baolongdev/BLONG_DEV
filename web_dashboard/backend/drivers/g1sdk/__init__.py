"""g1sdk — Điều khiển G1 mức thấp (joint_controller, walk_controller,
pose_store, constants) port nội bộ từ repo arm_ctrl (sibling ngoài
web_dashboard) — để backend/ không còn phụ thuộc runtime vào repo đó nữa.

Port lúc robot đã xác nhận có eo 3 bậc tự do thật (g1_29dof.urdf:
waist_yaw/roll/pitch_joint đều type="revolute") và ví dụ chính hãng Unitree
g1_arm7_sdk_dds_example.py cũng điều khiển eo qua rt/arm_sdk cùng cách với
tay — nhân dịp port, joint_controller.py thêm luôn set_waist_joint() (gửi
target thật cho eo, xem module đó) thay vì chỉ giữ nguyên như arm_ctrl gốc.

Lịch sử tinh chỉnh/sửa lỗi thật trên robot (đặc biệt walk_controller.py's
exponential decay, joint_controller.py's ramp/velocity-clamp) nằm ở git log
của repo arm_ctrl gốc — các file port ở đây giữ nguyên logic/comment đó,
không viết lại.
"""
