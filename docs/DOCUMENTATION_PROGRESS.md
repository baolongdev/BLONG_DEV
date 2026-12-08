# Tiến độ bộ tài liệu kỹ thuật

> Cập nhật 2026-12-08 · DOC-PROGRESS · Revision `290c1b0fc1d32f7da332255745079185e215e235` · HOÀN THÀNH KHẢO SÁT VÀ BIÊN SOẠN CẤP WORKSPACE

| Giai đoạn | Kết quả lưu trong repo |
| --- | --- |
| Discovery | [Repository map](inventory/REPOSITORY_MAP.md), [runtime snapshot](inventory/ENVIRONMENT_SNAPSHOT.md), [dependency matrix](inventory/DEPENDENCY_MATRIX.md), [configuration index](inventory/CONFIGURATION_INDEX.md) |
| Inventory và kiến trúc | [31 mục module](inventory/MODULE_INVENTORY.md), [ROS package catalog](03_environment_deployment/ROS_PACKAGE_CATALOG.md), [sơ đồ](assets/diagrams/README.md) |
| Tài liệu kỹ thuật | HW/Jetson, SDK/DDS, telemetry, RealSense/YOLOE/FoundationPose, marker, Livox/SLAM/TF, Nav2/costmap, locomotion/IK/hand, alignment, dashboard/runner, Xiaozhi/MCP, calibration/safety |
| Workflow và bằng chứng | [Luồng carton 15 bước](10_box_handling/BOX_HANDLING_WORKFLOW.md), [Evidence IDs](inventory/EVIDENCE_INDEX.md), [System status](SYSTEM_STATUS.md), [hạn chế](18_limitations_future_work/TECHNICAL_LIMITATIONS.md) |
| Báo cáo và vận hành | [17 chương](report_sections/README.md), [15 tài liệu vận hành](19_operation_handover/README.md), [bảo trì tài liệu](MAINTENANCE_GUIDE.md) |
| Audit | [Kết quả và giới hạn review](DOCUMENTATION_AUDIT.md) |

## Việc cần developer và người phụ trách robot xác nhận

1. Phiên bản phần cứng G1 EDU/firmware, quy trình dừng và quyền vận hành, tải tối đa ở điều kiện nghiên cứu.
2. SLAM vendor, map/profile chính thức, calibration LiDAR khi đổi góc đầu, provenance của file map và extrinsic đang deploy.
3. Trọng số/snapshot chính thức, SHA-256 của model/mesh deploy, revision upstream, ABI môi trường và giấy phép chia sẻ.
4. Mốc palm/tool, định nghĩa 60–80 cm, lần đo pin theo SOC và duty cycle, dữ liệu thermal/torque và giới hạn vendor.
5. Mức hoàn thiện của contact/hold/lift/place/release. Bổ sung trial đo độc lập, điều kiện dừng và bằng chứng carry an toàn.
6. Nhà cung cấp Xiaozhi, model, prompt đang dùng, mic/loa đang tham gia phiên, retention và quyền dataset về thương hiệu.

Điểm tiếp tục là chốt metadata/tài sản theo [handover checklist](19_operation_handover/HANDOVER_CHECKLIST.md), rồi thu evidence hardware theo [validation method](16_testing_validation/VALIDATION_METHOD.md). Tài liệu hiện ghi chính xác phạm vi đã thấy. Các bước xác minh vật lý chờ phiên được phê duyệt.

## Tiến độ nâng cấp V2 theo batch

| Batch | Tài liệu và source đã đối chiếu | Kết quả hoặc điểm còn mở |
| --- | --- | --- |
| 1 · Discovery | Metadata/nội dung của baseline 112 tệp, repo manifests, tracked source paths, Evidence Index | Gap theo tệp, typed evidence, bổ sung sáu mục inventory và provenance |
| 2 · Core | URDF, ROS launch/env, SDK RPC, runtime capabilities đã ghi E01, driver telemetry | Bổ sung quy ước frame và readiness. Firmware/effective hardware stops chờ owner |
| 3 · Perception | RealSense C++, full DDS pair, supervisor, tracker, YOLO wrapper, summary RX-04 | Sửa khác schema stdout/DDS, tách ROS exact pairing/legacy tolerance. Hash model và benchmark còn thiếu |
| 4 · Navigation | localization adapter, cloud filter, Nav2 YAML/BT, mux/guard/master bridge | Bổ sung correction persistence, reissued stamp, retry và profile. No fresh ROS graph |
| 5 · Manipulation | IK JS/Python, joint and peripheral drivers, dashboard alignment, RX-06 | Phân tích DLS, nhiều seed, gate, fallback và cleanup, giữ khác biệt gap/accuracy |
| 6 · Application | FastAPI, cache/ownership, paths/occupancy, recording hook, runner | Phát hiện clip preview và parallel Python paths. VR source chưa tìm thấy |
| 7 · Xiaozhi | Profile, verifier, audio queues, wake generation, registry/dispatcher | Khoanh race/metadata và metric. Profile upstream thực tế chưa xác nhận |
| 8 · Evidence | Calibration fit/holdout, static and failure capture, retrospective operator | Experience register, negative cases, metric và technical debt. Hardware, pin, thermal và grasp trial chưa có phép đo đủ |
| 9 · Báo cáo | Mở rộng 17 chương từ source walk/evidence | Abstract tiếng Anh và phần thảo luận theo mức evidence |
| 10 · Handover | Mở rộng 15 hướng dẫn, thêm manifest và playbooks | Readiness, điều kiện dừng, owner và restore staging |
| 11 · Audit | Kiểm Markdown, traceability và phạm vi Git | Xem kết quả trong [Audit](DOCUMENTATION_AUDIT.md). Các module chi tiết theo [Depth matrix](DOCUMENTATION_DEPTH_MATRIX.md) |

Điểm tiếp tục là chốt [câu hỏi developer](DEVELOPER_KNOWLEDGE_QUESTIONNAIRE.md) rồi tạo test artifacts có các mốc clock/source độc lập. Trình tự ưu tiên: pin model/map/firmware → reference camera/body/palm → trial kiểm grasp/lift/place → replication navigation và voice.
