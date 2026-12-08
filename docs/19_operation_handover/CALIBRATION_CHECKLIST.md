# Checklist calibration trước bàn giao

> Cập nhật 2026-12-08 · OPS-08 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · HƯỚNG DẪN · runtime tùy môi trường

- [ ] Ghi serial qua hồ sơ riêng, revision sensor, resolution, intrinsics và depth scale.
- [ ] Ghi chiều hệ trục, đơn vị, parent/child và cách đồng bộ timestamp.
- [ ] Xác nhận camera/body, LiDAR/body và profile góc đầu bằng mốc đo độc lập.
- [ ] Ghi size/mesh/object frame của thùng và dấu đối xứng.
- [ ] Đo tool/palm offset, kiểm joint zero và mốc map-to-robot.
- [ ] Fit và holdout khác vị trí/góc, ghi uncertainty. Phê duyệt trước deploy.

[Calibration module](../14_calibration/CAMERA_TF_AND_MECHANICAL_ACCURACY.md) · [Holdout E04](../inventory/EVIDENCE_INDEX.md).

## Thực hiện và bàn giao kết quả

**Người dùng và điều kiện.** Kỹ sư đo và người giám sát. Dùng profile và quyền được người phụ trách chỉ định.

Ghi example frame, resolution, depth scale, optical axes và transform direction cùng timestamp. Chọn setup giữ lại khác góc/vị trí. Ghi uncertainty survey, point/marker identities và độc lập reference.

Chấp nhận candidate khi chứng cứ đủ theo tiêu chí nghiên cứu đã chốt. Giữ candidate unvalidated khi yaw không được đo hoặc sample thiếu mount provenance. Cập nhật manifest sau phê duyệt.

[Tài liệu liên quan](MODEL_AND_DATA_ASSETS.md).
