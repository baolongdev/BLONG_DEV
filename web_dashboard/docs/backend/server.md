# Backend · `server.py` — Flask app, routes & SSE

> ⬆️ [Backend](./README.md) · Liên quan: [`config.md`](./config.md) · [`sensors.md`](./sensors.md)

Flask app + routes + `main()` (entrypoint). CORS mở (`origins:*`) để frontend dev (cổng 3001) gọi backend (cổng 8080).

---

## Routes

| Route                    | Phương thức | Trả về                                                                    |
| ------------------------ | ----------- | ------------------------------------------------------------------------- |
| `/`                      | GET         | `out/index.html` nếu đã build Next, ngược lại template Jinja `index.html`  |
| `/pose`, `/pose/`        | GET         | `out/pose.html` hoặc template `pose.html`                                  |
| `/_next/<path>`          | GET         | Asset build của Next (JS/CSS); 404 nếu không có                            |
| `/stream`                | GET         | **SSE** `text/event-stream` — đẩy `_latest`                               |
| `/<filename>`            | GET         | File tĩnh khác trong `out/`; loại trừ `stream`. **Đặt sau** các route API  |

> Thứ tự khai báo quan trọng: route bắt-tất `/<filename>` phải đứng **sau** `/stream` và `/pose`, nếu không nó nuốt mất các route API.

## Cơ chế SSE (`/stream`)

```python
def gen():
    last_ts = None
    while True:
        snap = sensors.get_latest()
        if snap.get("ts") != last_ts:      # chỉ gửi khi có frame mới
            last_ts = snap.get("ts")
            yield f"data: {json.dumps(sensors.json_safe(snap))}\n\n"
        time.sleep(0.05)                    # poll ~20 Hz
return Response(gen(), mimetype="text/event-stream")
```

- Chỉ phát khi `ts` đổi → tránh spam frame trùng.
- `json_safe` đảm bảo không vỡ JSON với giá trị không hữu hạn.
- Phía client: [`useSensorStream`](../frontend/core-robot.md) mở `EventSource`, auto-reconnect.

## `main()` — khởi động

```bash
python backend/server.py <iface> [--port 8080] [--host 0.0.0.0]
```

Tuần tự:

1. parse args (`iface`, `--port`, `--host`).
2. `config.resolve_iface(iface)` → cảnh báo nếu iface không UP (tự đổi sang ứng viên khác nếu có).
3. `sensors.start_reader(iface)` → thread đọc nền.
4. In thông tin: UI (Next build hay template), đường dẫn binary, gợi ý `eth1` cho LAN robot.
5. `app.run(threaded=True)`.

---

**Quay lại:** [Backend](./README.md) · **Xem tiếp Frontend:** [frontend/README.md »](../frontend/README.md)
