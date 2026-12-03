# Backend — `web_dashboard/backend`

> Cầu nối giữa robot Unitree G1 (binary C++ DDS) và frontend web: đọc cảm biến → phát **SSE**.
> ⬆️ [README dự án](../../README.md) · ➡️ [Frontend](../frontend/README.md)

---

## Tổng quan

App **Flask** nhỏ, làm 2 việc:

1. **Đọc cảm biến robot** — chạy binary C++ `g1_read_sensors_example` trong thread nền, parse stdout thành dict, giữ snapshot mới nhất (`_latest`).
2. **Phục vụ web** — phát snapshot qua **SSE** (`/stream`) và phục vụ bản build tĩnh Next.js (hoặc template Jinja dự phòng).

Mã tách thành 3 module thuần để **test được độc lập với phần cứng/Flask**.

## Bản đồ tài liệu

| Phần        | File                         | Nội dung                                                               |
| ----------- | ---------------------------- | ---------------------------------------------------------------------- |
| ⚙️ Cấu hình | [`config.md`](./config.md)   | đường dẫn, dò binary, chọn network interface                           |
| 📡 Cảm biến | [`sensors.md`](./sensors.md) | `_latest`, hàm parse thuần, **định dạng `parse_block`**, reader thread |
| 🌐 Server   | [`server.md`](./server.md)   | Flask routes, **cơ chế SSE**, `main()` entrypoint                      |

## Cấu trúc

```
backend/
├── server.py            # Flask app + routes + main() (entrypoint)   → server.md
├── sensors.py           # _latest + parse_block + reader thread       → sensors.md
├── config.py            # paths, dò binary, network interface          → config.md
├── requirements.txt     # deps runtime
├── requirements-dev.txt # pytest
├── templates/           # fallback Jinja (index.html, pose.html)
└── tests/               # conftest, test_parsing, test_app
```

| File         | Vai trò                                                          | Phụ thuộc                |
| ------------ | ---------------------------------------------------------------- | ------------------------ |
| `config.py`  | Đường dẫn, dò binary, chọn network interface                     | chỉ `os`                 |
| `sensors.py` | Trạng thái `_latest`, các hàm parse thuần, thread đọc subprocess | `config`                 |
| `server.py`  | Flask app, routes, `main()` (entrypoint)                         | `config`,`sensors`,Flask |

## Chạy & kiểm thử

```bash
python backend/server.py <iface> --port 8080   # vd iface = eth1 (LAN robot 192.168.123.x)
pytest backend/tests -q
```

- Chưa có binary? Đặt `G1_SENSOR_BIN=/abs/path/...` hoặc build: `mkdir -p build && cd build && cmake .. && make`.
- Chưa build frontend? Backend tự dùng template Jinja trong `templates/` cho tới khi `frontend/out/` sẵn sàng.

---

**Liên quan:** [README dự án](../../README.md) · [Frontend](../frontend/README.md)
