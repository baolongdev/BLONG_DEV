# Chẩn đoán Xiaozhi theo giai đoạn

> Cập nhật 2026-12-08 · AI-OPS · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · quan sát theo guide

| Triệu chứng | Chỉ dấu | Kiểm tra an toàn |
| --- | --- | --- |
| Một nút kết nối báo activation | Profile verify chưa READY | Đối chiếu identity upstream, tránh tạo thêm thiết bị trùng |
| Codec báo unsupported | Hello rate/channels/duration | So negotiation theo [audio transport](AUDIO_TRANSPORT.md) |
| Gọi Alex bị bỏ | Detector offline, noise hoặc mic sai mode | Mức capture, wake diagnostics, thư viện model |
| Giọng thoại tự lặp | Mic reopen/playback drain | Phân tách browser vs robot và review trace |
| MCP tool không xuất hiện | Profile chưa enable, allowlist thiếu, version/cursor | Xem [MCP integration](MCP_INTEGRATION.md) |
| Trả nội dung ngoài nguồn | Retrieval và chính sách LLM | Ghi câu hỏi/candidate có quyền, tái kiểm provenance |

Chỉ ghi log đã redact. Trạng thái mic/loa thật ngày audit chưa xác nhận. Khi kết nối thất bại, xử lý giai đoạn bằng công cụ hiện có trên profile thử nghiệm, không đưa token vào bug report.
