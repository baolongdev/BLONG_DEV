# Architecture decision records hồi cứu

> Cập nhật 2026-12-08 · DEC-ADR · Revision `290c1b0fc1d32f7da332255745079185e215e235` · RETROSPECTIVE ENGINEERING ANALYSIS

Các lựa chọn hiện thực được xác nhận qua cấu hình và call sites. Phương án thay thế và lý do bên dưới là phân tích hồi cứu, chưa phải biên bản lựa chọn lịch sử.

| ADR | Context / problem | Lựa chọn đang thấy | Alternatives và rationale hồi cứu | Consequences / module / evidence |
| --- | --- | --- | --- | --- |
| ADR-01 | Tách định vị vật 2D và pose/thùng cho IK | Detector tạo mask, FoundationPose model-based với CAD, supervisor riêng | Detector-only nhẹ hơn nhưng không đủ orientation/metric depth. Pose bằng fiducial có reference dễ hơn nhưng thay đổi setup. CAD + RGB-D cho pose đối với thùng, giá phải trả là chất lượng mesh/depth và compute | Điều kiện mất mask/reacquire và revision weight cần pin. PER-01–03, [V2-S01/S02](../inventory/EVIDENCE_INDEX.md) |
| ADR-02 | Tích hợp motion controller trên robot legged | Nav2 Smac/MPPI và guard, bridge SDK vendor | Controller vendor-only giảm node nhưng không cung cấp hợp đồng costmap/planner tương đương trong workspace. Nav2 mở rộng, cần TF/costmap/velocity gates nhất quán | Thiếu trạng thái hardware đúng lúc sẽ dừng pipeline. NAV-01, MOT-01, V2-S03/S05 |
| ADR-03 | Tính nghiệm cho browser và runner | FK/IK damped least squares bằng JS/Python, nghiệm từng tay | Một solver service trung tâm giảm parity risk, thêm latency/node dependency. Hai solver cho preview và automation độc lập nhưng yêu cầu regression giữa implementation | Chưa có planner bimanual toàn thân/collision. MAN-01, [browser](../../web_dashboard/frontend/src/features/arm-ik/armIk.js), V2-S07 |
| ADR-04 | Điều phối kịch bản từ UI, media và robot control | FastAPI backend và graph runner tuần tự theo các driver | Behavior tree tập trung hoặc ROS action server end-to-end giúp lifecycle đồng bộ nhưng tăng ràng buộc runtime. Runner nhẹ cho prototype, phải theo nghĩa stop từng driver | Ownership, rollback và trace mỗi block cần theo dõi. WEB-01, SCN-01, V2-S08 |
| ADR-05 | Voice có thể truy telemetry và facts | Upstream Xiaozhi plus client backend, embedded MCP allowlist | Chèn context trực tiếp ít layer nhưng khó giữ freshness/provenance. Tool call giữ schema và nguồn, thêm session/timeout | Model server và profile cần quyền/manifest ngoài Git. AI-01–04, V2-S10 |
| ADR-06 | Tạo calibration từ tập setup không cân số frame | Candidate fit theo setup, holdout vị trí | Pool tất cả frame tạo bias theo thời lượng capture. Setup balance phù hợp dữ liệu tương quan, vẫn yêu cầu orientations độc lập | Ảnh hưởng IK, alignment và report. CAL-01, E04 và [calibration](../14_calibration/CAMERA_TF_AND_MECHANICAL_ACCURACY.md) |

Status tất cả ADR là “retrospective, historical rationale pending”. Khi nhận được biên bản hoặc thử A/B, đính revision, actor, quyết định và bằng chứng, giữ rõ nội dung retrospectively inferred.
