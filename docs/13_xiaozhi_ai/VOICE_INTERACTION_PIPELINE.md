# Voice interaction, wake word và quản lý lượt

> Cập nhật 2026-12-08 · AI-02 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · E08 lịch sử

**English technical abstract.** Browser and robot audio are distinct sources. Local wake detection can gate robot microphone upload and coordinate playback and follow-up turns.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

Có hai đường hội thoại: microphone/loa browser qua gateway và thiết bị vật lý G1 qua driver. Với mode wake cục bộ, PocketSphinx nghe để kích hoạt truyền lên server.

## 2. Cơ sở lý thuyết

Voice activity và threshold im lặng phân đoạn lượt. Trong half-duplex có kiểm soát, tạm dừng input khi phát giúp giảm loop mic/loa. Các cơ chế hiện tại không định lượng được echo-cancellation.

## 3. Kiến trúc và luồng dữ liệu

Robot mic → local detector hoặc uplink → Xiaozhi STT/LLM/TTS → decoder → loa G1. Browser mở gateway song song theo profile/ownership, dùng capture/playback trình duyệt theo mode.

## 4. Hiện thực trong mã nguồn

`OfflineWakeService` và `KeywordDetector` xử lý từ đánh thức. `accept_local_wake`, `_robot_input_loop`, `_downlink_playback_loop` quản lý mở lượt và phát. `_drain_downlink_playback` duy trì thứ tự trước khi mở nghe lại.

## 5. Giao diện và hợp đồng dữ liệu

| Dữ liệu | Contract |
| --- | --- |
| Robot capture PCM | Được lọc/lấy frame và encode Opus |
| Upstream JSON | hello, event text và lượt hội thoại |
| Downlink Opus | Decode PCM, queue và phát theo mode |
| Browser gateway | WS media có kiểm tra auth và ownership |

## 6. Cấu hình

| Parameter | Default | Range/đơn vị |
| --- | --- | --- |
| G1_XIAOZHI_FOLLOWUP_WINDOW_S | 20 | 5–30 s |
| G1_XIAOZHI_WAKE_LISTEN_TIMEOUT_S | 10 | 3–30 s |
| G1_XIAOZHI_MAX_UTTERANCE_S | 15 | 5–30 s |
| high-pass input | 180 Hz theo hàm lọc | Tuỳ profile callback |

## 7. Cài đặt và thực thi

Chọn input/output theo profile và cấp quyền browser hoặc SDK. Xác minh nguồn đang được nghe qua mode/status. Để demo live, có consent cho audio và operator tại chỗ.

## 8. Luồng vận hành

Standby → wake → cue/nhận lời nói → STT và xử lý → phát TTS → drain → follow-up hay standby. Xử lý cửa sổ trống, transcript không hợp lệ và session đóng trước khi tiếp tục.

## 9. Kiểm thử và kiểm chứng

E08 là lịch sử browser, còn test wake có trong E07. Chưa có benchmark dài hạn về noise, false accept, false reject hoặc round-trip tại địa điểm hiện tại.

## 10. Xử lý sự cố

| Hiện tượng | Xác nhận | Hướng xử lý |
| --- | --- | --- |
| Gọi Alex không có tác dụng | Mode, detector model, mức mic | Xem nguồn capture và diagnostics |
| Loa nói rồi tự nghe | Playback drain và mic reopen | Đo thử lượt trên môi trường tách biệt |

## 11. Hạn chế và phát triển

Đo tỉ lệ wake và hội thoại theo SPL/SNR, thiết bị output đã chọn và phiên bản server. Chính sách lưu audio thuộc người vận hành và upstream.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Client hỗ trợ hai đường tương tác. Đánh thức cục bộ, ngưỡng giọng nói và thứ tự phát-nghe giúp giới hạn uplink và hồi tiếp. Mức hiệu quả trong tiếng ồn công nghiệp chưa xác nhận.

## Trạng thái theo profile và race giữa lượt nghe/phát

`ConnectionManager.connect` tạo state theo profile dưới lock. `_run` mở WebSocket, validate hello và cấu hình decoder. Media listener phân loại JSON control/event và binary Opus. Playback task lấy gói từ queue hữu hạn. Robot input có lock riêng nhằm tuần tự khởi/dừng mic và `_send_ws` khóa riêng thứ tự gửi. Khi rearm sau abort, generation ngăn task cũ mở mic sau khi phiên đã sang trạng thái mới.

| Trạng thái biên | Tác vụ có quyền | Điểm quan sát |
| --- | --- | --- |
| Standby local wake | Offline detector lấy nguồn mic được chọn | Detector availability, age mic và wake diagnostics |
| Listening | Robot input loop mã hóa và truyền Opus hoặc browser gateway với owner | Uplink source, sequence, pending frames |
| Downlink | Decode và enqueue, playback loop ghi tới loa | queue depth/drop và tuổi packet |
| Drain / follow-up | Đợi playback, xử lý wake generation rồi mở lượt mới | `followup_window_s`, transcript reject, rearm status |
| Close/reconnect | Hủy/dọn task theo connection cleanup | Cũ/mới theo session, owner release và reason |

[Connect và state](../../web_dashboard/backend/xiaozhi/connection_manager.py#L677) · [Drain](../../web_dashboard/backend/xiaozhi/connection_manager.py#L1618) · [Capture](../../web_dashboard/backend/xiaozhi/connection_manager.py#L1941).

Không coi `READY` như bằng chứng thiết bị capture/phát đang dùng. Mỗi trial cần ghi mode, input/output, sample rate, event wake, first decoded packet, playback bắt đầu/kết thúc, và user success. Nếu kết quả có STT sai, lỗi tra cứu hay TTS bị mắc queue, đo ở các biên khác nhau. So wake rate theo scene và speaker; context/hallucination từ server cần xác nhận dữ liệu được phép lưu. [Metric voice](../16_testing_validation/EVALUATION_PROTOCOLS.md#voice-và-mcp).

## 13. Tham chiếu và truy xuất

- [`web_dashboard/backend/xiaozhi/connection_manager.py`](../../web_dashboard/backend/xiaozhi/connection_manager.py)
- [`web_dashboard/backend/xiaozhi/offline_wake.py`](../../web_dashboard/backend/xiaozhi/offline_wake.py)
- [`web_dashboard/backend/xiaozhi/speech_filter.py`](../../web_dashboard/backend/xiaozhi/speech_filter.py)
- [`web_dashboard/backend/api/xiaozhi_api.py`](../../web_dashboard/backend/api/xiaozhi_api.py)
- [`web_dashboard/backend/tests/test_xiaozhi_wake.py`](../../web_dashboard/backend/tests/test_xiaozhi_wake.py)
