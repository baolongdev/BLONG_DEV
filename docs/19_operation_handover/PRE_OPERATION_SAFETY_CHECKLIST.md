# Checklist trước vận hành có giám sát

> Cập nhật 2026-12-08 · OPS-09 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · HƯỚNG DẪN · runtime tùy môi trường

- [ ] Người vận hành và người giám sát, vùng thử và quy trình dừng được xác nhận.
- [ ] Tình trạng nguồn, tải, bề mặt, actuator, grip và cơ cấu dừng độc lập đủ điều kiện.
- [ ] Nhánh launch, active controller, ownership, phiên và latch đúng profile.
- [ ] Localization, cloud, costmap và payload state tươi. Xác nhận vùng cảm biến bị che.
- [ ] Không chuyển sang bước gắp/lift/carry khi thiếu xác nhận giữ tải vật lý.
- [ ] Bắt đầu từ preview/dry-run an toàn. Dừng khi health, TF, grip, nhiệt hoặc đường di chuyển mất điều kiện.

[Safety architecture](../15_safety_reliability/SAFETY_ARCHITECTURE.md).

## Thực hiện và bàn giao kết quả

**Người dùng và điều kiện.** Operator có giám sát phần cứng. Dùng profile và quyền được người phụ trách chỉ định.

Xác nhận giới hạn vùng, tải được đỡ, clearance, trạng thái dừng độc lập, ownership và cable/actuator. Sau đó kiểm freshness cảm biến, TF, profile footprint, driver status và lỗi tồn.

Bất kỳ cổng nào UNKNOWN hoặc hết quyền, giữ trạng thái an toàn theo quy trình và ngừng bước thử. Tạo record điều kiện start/stop để phân biệt lỗi công nghệ và điều kiện nghiệm thu.

[Tài liệu liên quan](OPERATOR_MANUAL.md).
