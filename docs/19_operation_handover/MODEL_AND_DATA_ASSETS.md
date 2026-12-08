# Manifest model, dữ liệu và cấu hình

> Cập nhật 2026-12-08 · OPS-15 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · HƯỚNG DẪN · runtime tùy môi trường

| Tài sản | Nguồn lấy theo quyền | Phiên bản/checksum và license | Khôi phục |
| --- | --- | --- | --- |
| G1 URDF/mesh | [Frontend model](../../web_dashboard/frontend/public/models/g1) | Pin SHA repo. Quyền phân phối upstream cần chốt | Giữ path liên kết mesh |
| Box CAD | [box.obj](../../unitreeg1_ws/scripts/box.obj) và material trong scripts | Pin SHA repo. Xác minh đúng biến thể/hình đo | Xác nhận đơn vị vertex m và origin |
| FoundationPose scorer/refiner | Bản upstream đã được người phụ trách duyệt | Local deployed SHA và license NOT VERIFIED | Khôi phục vào venv, kiểm ABI/CUDA |
| YOLOE weights hoặc fine-tuned export | Profile model được cấp. [Loader](../../unitreeg1_ws/scripts/test_carton_yoloe_dds.py) nêu release v8.4.0 và model mapping | Bản active, hash, điều khoản NOT VERIFIED | Ghi đường dẫn, model size, class/mode và hash |
| Map và calibration | Bản gốc của operator/site. [CAL evidence](../inventory/EVIDENCE_INDEX.md) có candidate | Hash/revision bản deploy NOT VERIFIED | Phục hồi theo phiên robot/map, kiểm TF/scale, không dùng candidate như production |
| Rosbag và export | [Manifest](../../DU_LIEU_BAN_GIAO.txt), hướng dẫn checksum trong [README](../../README.md) | Checksum phần nén theo release. License/dữ liệu camera theo bên sở hữu | Giải nén tách, xác nhận phạm vi chia sẻ |
| Profile voice và runtime keys | Bên vận hành cấp riêng | Khóa theo môi trường, metadata model server cần xác nhận | Dùng tài khoản thử nghiệm và verify chính sách |

Bên giao cần cung cấp checksum cho asset ngoài Git hoặc đánh dấu rõ chưa xác minh. Tài liệu không lưu đường dẫn chứa credential, dữ liệu cá nhân hoặc bản weight chưa được phép phân phối.

## Thực hiện và bàn giao kết quả

**Người dùng và điều kiện.** Maintainer mô hình và dataset. Dùng profile và quyền được người phụ trách chỉ định.

Bảo toàn object dimensions, scale/origin, paired ROS schema và loại firmware. Xác nhận metadata training/use/license và hash cùng Model IDs. Artifact version phải đi cùng map/calibration revision.

Không suy basename model ra checkpoint. Test source bị crop/mismatch chiều hoặc abi trong staging, review quyền phát hành trước chia sẻ dữ liệu thu tại đối tác.

[Tài liệu liên quan](BACKUP_AND_RESTORE.md).
