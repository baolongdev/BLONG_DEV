# Tương tác hội thoại và tri thức

> Cập nhật 2026-12-08 · RPT-12 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · TỔNG HỢP · kiểm chứng theo evidence

## Bối cảnh và mục tiêu

Robot tương tác như nguyên mẫu nghiên cứu, có thể trình bày thông tin dự án/HEINEKEN và hỗ trợ hỏi thuộc tính robot. Mục tiêu là giữ giọng hội thoại và dữ liệu rõ nguồn.

## Cơ sở phương pháp và kiến trúc

Client quản lý provision/activation và phiên thoại qua Opus WebSocket. Dữ liệu vào có browser hoặc mic vật lý và có mode đánh thức cục bộ. MCP cấp telemetry/lookup Markdown theo allowlist. [Sơ đồ nguồn](../assets/diagrams/README.md).

## Kết quả theo bằng chứng

E08 ghi một số phase browser và MCP. Static audit xác định chín tool đọc snapshot hoặc tìm kiếm cục bộ.

## Thảo luận và giới hạn

Cấu hình provider và thiết bị thực đang hoạt động chưa xác minh. Nội dung được kiểm theo nguồn/ngày và policy chia sẻ, đồng thời đo WER/wake/latency theo từng mode.

## Tham chiếu

- [Tài liệu kỹ thuật gốc](../13_xiaozhi_ai/XIAOZHI_ARCHITECTURE.md)
- [Chỉ mục bằng chứng và nguồn gốc số liệu](../inventory/EVIDENCE_INDEX.md)
- [Trạng thái hiện thực](../SYSTEM_STATUS.md)

## English research abstract

The client controls device media and per-profile MCP access while speech and language services remain upstream. The deployment target determines the measured audio path.

## Phiên và nguồn tri thức

Thiết bị provision theo profile, validate hello và chọn codec. Browser và robot có capture/playback khác nhau. Local wake và drain trao đổi lượt với thiết bị. MCP giới hạn danh sách tool, đọc cache có metadata tuổi và thực hiện retrieval tri thức cục bộ theo tập nội dung trong phiên bản đã duyệt.

## Kết luận chương và điều kiện trích dẫn

So WER/first audio/reconnect theo từng mode và điều kiện tiếng ồn. Content score cần reference theo thời điểm, ground truth cho công cụ và kiểm ranh giới profile. Đánh dấu thông tin nhà máy/đề xuất cần duyệt trước trích.

[Phương pháp và điểm nguồn](../13_xiaozhi_ai/MCP_INTEGRATION.md) · [Evidence](../inventory/EVIDENCE_INDEX.md).
