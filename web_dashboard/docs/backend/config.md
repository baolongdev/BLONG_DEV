# Backend · `config.py` — đường dẫn & cấu hình

> ⬆️ [Backend](./README.md) · Liên quan: [`sensors.md`](./sensors.md) · [`server.md`](./server.md)

Chỉ phụ thuộc thư viện chuẩn (`os`) → tách khỏi Flask để test/độc lập.

## Đường dẫn (suy ra từ vị trí file)

| Hằng           | Giá trị                      | Ý nghĩa                       |
| -------------- | ---------------------------- | ----------------------------- |
| `HERE`         | `backend/`                   | thư mục chứa `config.py`      |
| `PROJECT_ROOT` | `web_dashboard/`             | thư mục cha của `backend/`    |
| `SDK_ROOT`     | cha của `web_dashboard/`     | gốc SDK (nơi build binary)    |
| `NEXT_OUT`     | `web_dashboard/frontend/out` | bản static export của Next.js |

## Dò binary — `find_g1_binary()`

Tìm `g1_read_sensors_example` theo thứ tự ưu tiên:

1. Biến môi trường **`G1_SENSOR_BIN`** (hoặc `UNITREE_G1_SENSOR_BIN`).
2. `web_dashboard/build/bin/g1_read_sensors_example`.
3. `SDK_ROOT/build/bin/g1_read_sensors_example`.

Chỉ nhận file **tồn tại + có quyền chạy** (`os.access(..., X_OK)`); trả `None` nếu không thấy → reader báo lỗi kèm hướng dẫn build. Kết quả lưu ở hằng `BIN`.

## Network interface

- **`iface_state(name)`** — đọc `/sys/class/net/<name>/operstate` (Linux/sysfs); trả `None` trên OS khác / không đọc được.
- **`resolve_iface(requested)`** — nếu iface yêu cầu không `up`, thử lần lượt ứng viên:

  ```python
  ROBOT_IFACE_CANDIDATES = ("eth1", "eth0", "enP8p1s0", "enp2s0")
  ```

  Trả `(iface, note)` — `note != None` nghĩa là có cảnh báo / đã tự chuyển iface. (G1 onboard PC thường dùng `eth1` cho LAN robot `192.168.123.x`.)

## Trạng thái build frontend

- **`next_build_ready()`** — `True` nếu tồn tại `frontend/out/index.html`. `server.py` dùng cờ này để chọn phục vụ **Next build** hay **template Jinja**.

---

**Tiếp:** [`sensors.md` — đọc & parse »](./sensors.md)
