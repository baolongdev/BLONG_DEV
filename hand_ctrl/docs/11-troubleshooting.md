# Troubleshooting

## "No rt/inspire/state — check DFX_inspire_service"

- DFX_inspire_service chưa chạy trên Jetson
- Kiểm tra: `ps aux | grep inspire` trên robot
- Khởi động service nếu cần

## "Interface eth1 not found"

- Kiểm tra ethernet đã kết nối chưa: `ip link show`
- Thử giao diện khác: `-n eth0` hoặc `-n auto`
- Robot LAN thường ở subnet `192.168.123.x`

## Timeout khi start

```python
hc = InspireHandController(network="eth1")
hc.start(timeout=5.0)  # tăng timeout
```

## Tay không di chuyển

1. Kiểm tra `state` có data không
2. Kiểm tra ethernet kết nối
3. Kiểm tra DFX_inspire_service đang chạy
4. Thử `open` / `close` đơn giản trước

## Kết nối tốt nhưng motion giật

- Giảm `control_hz` (ví dụ 30 Hz)
- Sử dụng `SmoothHand` thay vì `InspireHandController` cho motion mượt
- Kiểm tra load CPU trên Jetson

## Undo trong TUI không hoạt động

- Undo stack lưu tối đa 40 trạng thái
- Chỉ undo được trong cùng 1 phiên TUI
