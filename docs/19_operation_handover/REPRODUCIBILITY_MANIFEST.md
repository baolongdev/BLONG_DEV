# Manifest tái lập môi trường và điểm chặn

> Cập nhật 2026-12-08 · OPS-REPRO · Revision `290c1b0fc1d32f7da332255745079185e215e235` · Phân tích tĩnh và bằng chứng lịch sử

Clone snapshot cung cấp source, schema, template và một phần tài sản. Để tái lập, giữ profile ở staging riêng cho tới khi mọi lớp readiness được xác định. Các giá trị bên dưới tách quan sát máy khỏi pin chuẩn bên nhận.

| Nhóm | Có thể truy xuất | Pin/giấy phép và tình trạng | Phục hồi/điều kiện xác nhận |
| --- | --- | --- | --- |
| Repo | BLONG_DEV snapshot, checkout phụ theo [repo map](../inventory/REPOSITORY_MAP.md) | SHA root pin; branch/dirty state phụ được ghi | Kiểm bỏ artifacts và giữ kinematic assets tương đối |
| System/ROS | Ubuntu 22.04, aarch64, R35.3.1, Humble/Nav2 1.1.20 theo quan sát E01 | Hãng firmware/RMW overrides UNKNOWN | Dùng host tương thích, kiểm overlay dependencies và ROS package catalog |
| Node/backend | Next 14, React 18 theo package, lockfile frontend, Python requirements | Pin tại build theo lockfile/manifest, bundle commit cần ghi | Staging frontend/backend, giữ media disabled/mocked trước review |
| GPU/perception | CUDA 11.4 packages và venv riêng | exact PyTorch/nvdiffrast/weights/ABI, license cần chủ sở hữu | Phục hồi từ asset được phép, ghi hash và mode detector, check preprocess |
| Models | URDF/mesh và box.obj trong Git, weight detector ngoài Git | Repo blob pin cho mesh checkout, effective mesh/hash UNKNOWN | Xác nhận dimensions, m và object origin, so với checkpoint |
| Calibration | CAL05 candidate, YAML ROS và Python transforms | Candidate unvalidated, deploy revision và giấy phép raw data cần giao | Record sensor mount, intrinsics, $T_{AB}$ và holdout, không áp candidate chưa duyệt |
| Map | YAML/asset theo người vận hành, vendor SLAM | Map effective, origin/frame/resolution và hash UNKNOWN | Khôi phục tách rồi kiểm TF/costmap/goal readiness |
| Inspire/Vacuum | Driver repo và config schema | Firmware DFX/Tasmota, access profile tách riêng | Verify state offline hoặc giám sát theo nguồn được duyệt |
| Voice | Xiaozhi client/settings schema | Server URI/account, profile, model/voice và retention ngoài Git | Quản trị cấp theo quyền, dùng placeholders, đính profile capability fingerprint |
| Capture | Manifest Release và checksum theo phần nén | Dữ liệu thô thuộc quyền quản lý của bên giao | Verify checksum, giải nén bản tách và đối chiếu path E02–E11 |

## Thứ tự acceptance khi khôi phục

1. Xác nhận version, quyền repo/binary, vật tư đo và dataset. Ghi các mục BLOCKED nếu thiếu.
2. Resolve path template và native dependencies trước khi đụng runtime. Tái dựng trong staging được phép rồi lưu build identifiers.
3. Phân loại readiness platform, data, consumer, command. Dùng map/TF, clock, QoS và source ownership checklist để phân biệt.
4. Khôi phục calibration/map/asset theo chủ sở hữu và kiểm chứng checksum. Không tự inject secrets giờ bàn giao.
5. So report kết quả với fixture/capture. Chốt approval hardware riêng trước demo và cung cấp rollback.

[Startup architecture](../03_environment_deployment/DEPLOYMENT_ARCHITECTURE.md) · [Asset manifest gốc](MODEL_AND_DATA_ASSETS.md).
