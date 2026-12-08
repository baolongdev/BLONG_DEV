# Câu hỏi tiếp nhận tri thức từ developer

> Cập nhật 2026-12-08 · DOC-KNOWLEDGE · Revision `290c1b0fc1d32f7da332255745079185e215e235` · Chờ người sở hữu từng lĩnh vực trả lời

| Nhóm | Thông tin cần người phụ trách xác nhận | Vì sao và cập nhật ở đâu |
| --- | --- | --- |
| Platform | Hardware revision, approved stop procedure, firmware/safety specifications và ai có quyền nghiệm thu | Phân biệt giới hạn nhà sản xuất với tham số code. [Safety](15_safety_reliability/SAFETY_ARCHITECTURE.md) |
| Pin/nhiệt/workspace | Các số 30–45 phút và 1,5–2 giờ đo workload nào, SOC đầu/cuối, điều kiện nhiệt và tải. 60–80 cm là đại lượng gì? | Nguồn con số chưa có protocol. [Limitations](18_limitations_future_work/TECHNICAL_LIMITATIONS.md) |
| Camera/AI | Phiên bản weights, hash, model format, quyền dùng, lý do chọn default và lần đổi mount gần nhất | Tái lập backend fine-tuned đã thấy ở E01. [Manifest](19_operation_handover/REPRODUCIBILITY_MANIFEST.md) |
| Calibration và geometry | Ngày và người duyệt transform đang deploy, tool/palm reference, hướng các frame và có reference yaw độc lập chưa? | CAL05 chưa xác nhận deploy. [Calibration](14_calibration/CAMERA_TF_AND_MECHANICAL_ACCURACY.md) |
| Nav/SLAM | Map/profile được chọn cho demo, quyền SLAM firmware, recovery đã tái lập và carry shape đúng release nào? | Cần phân biệt E09 với active profile và E06. [Navigation](07_navigation/README.md) |
| IK/hand | Nguyên nhân giữ hai solver, setpoint nào chỉnh tay, test giữ/lift fail đã thấy và người đo? | Giữ provenance cho parity, grasp result và trial log. [IK](09_manipulation/BIMANUAL_INVERSE_KINEMATICS.md) |
| Dashboard/VR | Có checkout được phép cho retarget/VR hoặc playback vật lý khác clip browser? Route và cấu hình nào dùng làm mặc định khi demo? | Tránh bỏ sót source ngoài scope. [Recording](11_web_dashboard/POSE_RECORDING_AND_TELEOP_SCOPE.md) |
| Voice | Profile server/model, mic và loa đang chạy thật ở demo nào, retention và quyền content? | Cần setup để diễn giải WER/retrieval latency và fact provenance. [Xiaozhi](13_xiaozhi_ai/README.md) |
| End-to-end | Bước nào chỉ người vận hành biết, hồ sơ nào chưa lưu và failure nào loại vì lý do nào? | Cập nhật denominator và tránh bias. [Experiment Register](16_testing_validation/EXPERIMENT_REGISTER.md) |
| Triển khai | Các file unit/overrides bên ngoài Git, người quản lý asset/license và phương thức cấp quyền theo môi trường? | Yêu cầu phục hồi ngoài snapshot. [Handover checklist](19_operation_handover/HANDOVER_CHECKLIST.md) |

Khi trả lời, ghi nguồn, ngày, config scope và trạng thái duyệt. Dùng placeholder cho credential và quyền thực tế do owner cấp ngoài tài liệu.
