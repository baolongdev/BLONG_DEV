# Audio transport, Opus và audio RPC

> Cập nhật 2026-12-08 · AI-03 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · E07

**English technical abstract.** The transport negotiates mono Opus, resamples PCM where required and isolates robot speaker RPC from the main telemetry process.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

Transport audio đưa PCM thành Opus để gửi server và decode chiều về. Thiết bị loa G1 đi qua RPC riêng.

## 2. Cơ sở lý thuyết

Opus frame có sample rate, duration, channels cố định theo từng phiên. Resampling đổi rate giữa codec, browser và thiết bị chơi. Queue tách nhịp mạng khỏi nhịp thiết bị.

## 3. Kiến trúc và luồng dữ liệu

PCM → resample → Opus encoder → WebSocket binary. WebSocket binary → Opus decoder → queue/drain → browser hoặc `PlayStream` RPC.

## 4. Hiện thực trong mã nguồn

`negotiated_audio_params` kiểm tra mono/rate/duration. `OpusEncoder`, `OpusDecoder` gọi codec native. `resample_pcm16` chuẩn PCM. Audio RPC process phát lệnh và chờ response phù hợp.

## 5. Giao diện và hợp đồng dữ liệu

| Interface | Contract |
| --- | --- |
| `CLIENT_HELLO` | Opus 16 kHz mono 60 ms uplink |
| Downlink hello fallback | Opus 24 kHz mono 60 ms |
| Downlink rates kiểm tra | 8/12/16/24/48 kHz |
| `PlayStream` | PCM và stream ID theo driver RPC |

## 6. Cấu hình

Rate thực tế lấy từ server hello và input mode. Buffer/timeout lấy trong ConnectionManager và audio RPC. Không xem frame duration như audio latency.

## 7. Cài đặt và thực thi

Kiểm tra libopus trong backend target, negotiation và thiết bị audio. Dùng test codec/worker fixture khi cách ly. Không tự phát âm thanh trên robot.

## 8. Luồng vận hành

Handshake → thiết lập encoder/decoder → truyền frame → phát theo thứ tự → flush, drain → chốt lượt. Lỗi timeout được báo để tránh phát trùng gói.

## 9. Kiểm thử và kiểm chứng

E07 có test RPC và voice. Không đo latency browser, robot mic, network hoặc speaker trên host này.

## 10. Xử lý sự cố

| Hiện tượng | Khoanh vùng | Hướng xử lý |
| --- | --- | --- |
| TTS méo/nhanh | Negotiated rate/mono và resampler | So metadata với nguồn |
| Timeout hoặc âm phát đôi | ID request/sequence và replay | Kiểm tra queue, tránh gửi lại tự động |

## 11. Hạn chế và phát triển

Đo queue depth, dropout, STT/TTS split và thời gian từ mic đến loa theo mode. Upstream packet policy chưa xác minh.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Luồng thoại nén Opus trên WebSocket và thích nghi rate tại client. Nhánh loa vật lý dùng RPC độc lập để cô lập lỗi xử lý audio khỏi telemetry. Hiệu năng phụ thuộc điều kiện triển khai và cần đo end-to-end.

## Byte budget và đồng bộ phát

Ở mono PCM16, 16 kHz và 60 ms cho 960 mẫu, tương ứng 1.920 byte trước encode. Downlink mặc định 24 kHz/60 ms có 1.440 mẫu, 2.880 byte PCM trước buffer hoặc resample. Đây là payload chưa nén theo định dạng, không phải bitrate Opus hoặc latency đo trên mạng.

Đặt timestamp ở capture, trước/sau encode, WebSocket event, decode, enqueue và loa bắt đầu phát. `_flush_downlink` và `_drain_downlink_playback` xử lý boundary. Phân biệt queue đầy từ upstream nhanh, delay audio worker và task đã bị hủy do session close. Worker RPC có request/response nội bộ. Đo sang speaker vật lý cần trigger đo âm độc lập thay vì lấy thời điểm Python write làm playback. [Audio queue](../../web_dashboard/backend/xiaozhi/connection_manager.py#L1575) · [Audio RPC](../../web_dashboard/backend/drivers/audio_rpc_process.py).

## 13. Tham chiếu và truy xuất

- [`web_dashboard/backend/xiaozhi/protocol.py`](../../web_dashboard/backend/xiaozhi/protocol.py)
- [`web_dashboard/backend/xiaozhi/audio/codec.py`](../../web_dashboard/backend/xiaozhi/audio/codec.py)
- [`web_dashboard/backend/xiaozhi/audio/resampler.py`](../../web_dashboard/backend/xiaozhi/audio/resampler.py)
- [`web_dashboard/backend/drivers/audio.py`](../../web_dashboard/backend/drivers/audio.py)
- [`web_dashboard/backend/drivers/audio_rpc_process.py`](../../web_dashboard/backend/drivers/audio_rpc_process.py)
- [`web_dashboard/backend/drivers/audio_rpc_worker.py`](../../web_dashboard/backend/drivers/audio_rpc_worker.py)
