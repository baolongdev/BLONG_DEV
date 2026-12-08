# Tám workflow xuyên mô-đun và trạng thái hệ thống

> Cập nhật 2026-12-08 · SYS-02 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · Phân tích tĩnh và bằng chứng lịch sử

## Từ input đến điểm xác nhận

| Workflow | Data/control flow đã truy mã | Hợp đồng xuyên module | Failure và điều kiện quan sát |
| --- | --- | --- | --- |
| A · Monitoring | Vendor LowState/BMS → driver snapshot → REST/UI và MCP | Index joints, age/source và availability | Đọc source/age, không suy posture thật từ stale data |
| B · Mapping | LiDAR và odom → SLAM vendor → adapter/TF → Nav và UI | map/odom authority, TF stamp, map ID, resolution/origin | Tách endpoint tồn tại khỏi odom thực, tách SLAM readiness khỏi Nav lifecycle |
| C · Navigation | Goal dashboard → action → planner/controller → smoother → mux/guard → bridge RPC | Goal UUID, map frame, source ownership, Twist freshness | Terminal state ngắt nguồn Nav. So zero output và dừng cơ khí riêng |
| D · Box pose | D435i → cặp RGB/D → detector mask → scorer/refiner → DDS String | Source stamp, K, object mesh, matrix/valid trong optical frame | Mất cặp hoặc reset làm old pose không còn phù hợp |
| E · Tay đôi | camera_T_object → body/object + size → IK target hai bên → driver | Frame/tool, position/orientation residual, apply ack và feedback | Reject out-of-range; kiểm palm độc lập và dừng theo quy trình |
| F · Scenario | Editor graph → API → validators → runner → driver steps | IDs/handles, block args, stop event, driver terminal status | Driver timeout có thể để thread còn sống; chặn runner song song |
| G · Xiaozhi | Profile → media capture → WS/Opus → server → decoded audio; MCP → lookup/snapshot | Profile session, input/output mode, rate/channels, invocation scope | Kiểm READY, queue và freshness riêng; dữ liệu thương hiệu theo duyệt |
| H · Box task | Navigation → pose → correction → IK/actuator → xác nhận giữ → carry profile và đặt tải | Mốc lệnh/pose/feedback, holding event và quyền operator | PARTIALLY IMPLEMENTED. Chưa có chứng cứ full grasp/lift/place |

## State authority và veto

| State | Chủ sở hữu | Nơi xác nhận | Veto lệnh |
| --- | --- | --- | --- |
| UI settings | State store/phiên frontend | Persistence/load | Không thay quyền vận động |
| Auth/owner | security, operator_lock và driver | Cookie/CSRF/WS ticket và own lock | Có thể từ chối ngay trước xét robot |
| Trajectory/goal | Nav action/managed motion | action status, mux latch, command health | Terminal phải ngắt nguồn hợp lệ |
| Payload geometry | Dashboard profile, costmaps và cloud filter | Profile ack và freshness từng đích | Đang đổi/không ready ảnh hưởng goal |
| Perception | SDK capture và FoundationPose worker/supervisor | ID cặp, status/valid, epoch sau reset | Consumer xác nhận quality/freshness |
| Scenario | runner lock/thread/event | Error code, active ID, state terminal | Cancel event và ownership chặn start |
| Voice | ConnectionManager theo profile | session, queue, READY và device flags | WS owner, MCP allowlist và session guard |

Khi một vòng tích hợp dừng, ghi state ở từng chủ sở hữu và thứ tự thay đổi. Một dấu "ok" không đồng nghĩa tất cả veto đã qua. Ngừng ở gate đầu tiên chưa xác nhận. [Sơ đồ](../assets/diagrams/README.md) · [Module inventory](../inventory/MODULE_INVENTORY.md) · [Failure database](../16_testing_validation/FAILURE_CASE_DATABASE.md).
