# Backend · `sensors.py` — đọc & parse cảm biến

> ⬆️ [Backend](./README.md) · Liên quan: [`config.md`](./config.md) · [`server.md`](./server.md)

Chứa: trạng thái snapshot, các hàm parse **thuần** (mục tiêu unit-test), và thread đọc subprocess. Tách khỏi `server.py` để parse logic test được độc lập với Flask.

---

## 1. Trạng thái snapshot (thread-safe)

```python
_latest = {"connected": False, "ts": 0.0, "error": None}   # bảo vệ bằng _lock
```

| Hàm            | Tác dụng                                             |
| -------------- | ---------------------------------------------------- |
| `get_latest()` | Trả **bản sao** snapshot (an toàn luồng)             |
| `set_error(m)` | Đặt trạng thái mất kết nối (`connected:False` + `ts`)|

## 2. Hàm parse thuần

| Hàm | Vào → Ra |
| --- | -------- |
| `safe_float(v)` | float hữu hạn; `0.0` nếu NaN/Inf/rác |
| `safe_int(v)` | int an toàn; `0` nếu lỗi |
| `parse_nums(line, parser)` / `floats` / `ints` | `"key: a,b,c,"` → list số, chịu được output lỗi |
| `json_safe(obj)` | đổi float không hữu hạn → `None` (JSON `null`) để `json.dumps` không vỡ |

## 3. `parse_block(block)` — định dạng dữ liệu

Mỗi "block" là các dòng text giữa hai dấu phân tách `-----`. Các trường nhận diện:

| Dòng vào (binary C++)         | Khóa output    | Kiểu / ý nghĩa                                   |
| ----------------------------- | -------------- | ------------------------------------------------ |
| `IMU.rpy: r p y`              | `rpy`          | `[roll, pitch, yaw]` (float, tách bằng dấu cách) |
| `gamepad_.A/B/X/Y.pressed:`   | `gamepad`      | `{A,B,X,Y: 0/1}`                                 |
| `mode:`                       | `mode`         | list int                                         |
| `pos:`                        | `pos`          | list float — **góc 29 khớp**                      |
| `vel:`                        | `vel`          | list float — vận tốc khớp                         |
| `tau_est:`                    | `tau_est`      | list float — mô-men ước lượng                     |
| `temperature:`                | `temperature`  | list cặp `[motor, driver]` (tách `;` rồi `,`)     |
| `vol:`                        | `vol`          | list float — điện áp                              |
| `motorstate:`                 | `motorstate`   | list int                                          |

> `pos` (29 phần tử) là đầu vào chính cho forward-kinematics ở frontend; thứ tự index khớp với `JOINT_NAMES` / `URDF_JOINTS` — xem [frontend/core-robot.md](../frontend/core-robot.md) và [frontend/visual-model.md](../frontend/visual-model.md).

## 4. Thread đọc — `_reader_loop` / `start_reader`

```
start_reader(iface)  →  Thread daemon  →  _reader_loop(iface)  (vòng lặp vô hạn)
```

- Chạy `subprocess.Popen([BIN, iface], stdout=PIPE, stderr=STDOUT, text=True)`.
- Gom dòng vào `block` tới khi gặp `-----` → `parse_block` → nếu có dữ liệu, gắn `connected:True` + `ts` rồi cập nhật `_latest` (trong lock).
- **Bền với lỗi:** binary không có / không chạy / dừng giữa chừng → `set_error(...)` (kèm thông điệp gợi ý), ngủ vài giây, thử lại. Dọn `terminate()/kill()` process cũ ở mỗi vòng.

---

**Tiếp:** [`server.md` — routes & SSE »](./server.md)
