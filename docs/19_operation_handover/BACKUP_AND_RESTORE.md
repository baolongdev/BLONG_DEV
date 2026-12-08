# Backup, phân quyền và khôi phục

> Cập nhật 2026-12-08 · OPS-11 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · HƯỚNG DẪN · runtime tùy môi trường

Tách snapshot mã, dữ liệu nghiên cứu, map/calibration, thư viện audio và cấu hình runtime. Profile Xiaozhi SQLite mã hóa, secret, tài khoản và `.env` máy nằm trong quy trình backup hạn chế do người quản trị nắm. Khôi phục cấu hình được phân quyền trên máy đích khi profile đã chốt. Không đưa khóa bí mật vào tài liệu.

Bản release đã lưu được liệt kê trong [README gốc](../../README.md) và [DU_LIEU_BAN_GIAO.txt](../../DU_LIEU_BAN_GIAO.txt). Dùng checksum cung cấp và giải nén trong bản clone mới để bảo toàn cấu hình đang chạy. Xác nhận số tệp, revision, map/mesh provenance và kiểm đọc được trước khi sử dụng. [Manifest](MODEL_AND_DATA_ASSETS.md).

## Thực hiện và bàn giao kết quả

**Người dùng và điều kiện.** Owner triển khai và owner dữ liệu. Dùng profile và quyền được người phụ trách chỉ định.

Tách Git, artifact release, active map/calibration, environment specs, logs đã redact và secrets do quản trị giữ riêng. Lưu manifest hash theo mẫu, quyền truy cập và nơi restore staging.

Đối chiếu checksum, schema và frame sau giải nén. Có bản rollback đã kiểm khả năng đọc. Dừng trước khi overwrite profile đang chạy nếu không có phê duyệt và kế hoạch phục hồi.

[Tài liệu liên quan](REPRODUCIBILITY_MANIFEST.md).
