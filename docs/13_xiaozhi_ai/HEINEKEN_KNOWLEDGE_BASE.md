# Kho tri thức HEINEKEN và ranh giới nguồn

> Cập nhật 2026-12-08 · AI-04/KNOWLEDGE · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · nội dung cần duyệt trước chia sẻ

**English technical abstract.** The project implements local lexical retrieval over Markdown and forwards speech-ready extracts to Xiaozhi via MCP.

`_documents` thu thập Markdown và metadata. `search` chuẩn hóa từ/cụm, xử lý alias và lọc market, phân biệt câu hỏi cần dữ liệu thay đổi hoặc ngoài phạm vi. Tool trả đoạn đọc được thành tiếng và dấu `requires_review`. Source URL/record ID được giữ ở lớp tri thức để người biên tập truy xuất. Đây là retrieval từ tài liệu. Không có căn cứ xác nhận vector database, embedding hay external live search ở đường này.

| Phân loại | Nguồn/thời điểm | Cách dùng |
| --- | --- | --- |
| Hồ sơ sản phẩm, chiến dịch, tin công khai | Link và ngày theo từng record trong kho imported. Không sao chép số liệu chưa duyệt | Giữ kèm năm của số liệu lịch sử, kiểm URL và market trước trích |
| Danh tính Alex và bối cảnh dự án | `robot_identity.md` và record dự án, trường review nếu có | Trình diễn nghiên cứu. Không mô tả robot là người phát ngôn hay dây chuyền đã chứng nhận |
| Tài liệu nội bộ/đề xuất | Record `requires_review`, nguồn cập nhật theo người phụ trách | Cần xác nhận phạm vi chia sẻ và trạng thái đề xuất |
| Telemetry | Tool `self.g1.*` theo timestamp hiện tại | Dữ liệu robot, tách khỏi tri thức thương hiệu |
| Kiến thức nền của LLM | Server upstream CONFIGURATION NOT VERIFIED | Trả lời thiếu bằng chứng theo persona, không gán nguồn sai |

Chẩn đoán nội dung sai bằng truy vấn lưu cục bộ: phân biệt retrieval thiếu record, date/alias mismatch và câu trả lời vượt evidence. [Mã retriever](../../web_dashboard/backend/xiaozhi/knowledge/heineken/retriever.py) · [Nguồn imported](../../web_dashboard/backend/xiaozhi/knowledge/heineken/imported/knowledge_base_source.md) · [Ghi chú tích hợp](../../web_dashboard/docs/XIAOZHI_HEINEKEN_RAG.md).

Ví dụ kiểm nguồn trong bàn giao: record Vũng Tàu phân biệt sự kiện mở rộng năm 2022 với mốc heat-pump năm 2024. Record nghiên cứu đóng gói mô tả đề xuất và ghi nguồn bài công bố hợp tác ngày 24/06/2026. Cả hai record mang trạng thái `pending_review`. Chốt phần được phép dùng và ngày kiểm nguồn trước khi đưa vào báo cáo đối tác. [Record Vũng Tàu](../../web_dashboard/backend/xiaozhi/knowledge/heineken/imported/brand/brand-vung-tau-013.md) · [Record đề xuất nghiên cứu](../../web_dashboard/backend/xiaozhi/knowledge/heineken/imported/brand/brand-robotics-pilot-014.md).

## Thẩm định retrieval và phát ngôn trong handover

Dùng corpus snapshot và query set phân lớp theo loại câu hỏi: dữ kiện lịch sử có năm, thị trường/sản phẩm, đề xuất nghiên cứu, câu hỏi ngoài phạm vi và truy vấn telemetry. Chấm bước retrieval riêng theo record ID/market và bước phát ngôn theo câu kiểm được và thời điểm. Nếu câu trả lời thiếu nguồn, đánh dấu lỗi knowledge/LLM sau khi tách lỗi STT. Với các record trạng thái cần review, giữ provenance và chờ owner cấp quyền trước đưa vào tài liệu gửi bên ngoài. Không đọc lại dữ liệu riêng, prompt nội bộ hoặc thông tin thiết bị qua demo thoại.

Cặp issue dễ gặp là entity/market mismatch và lịch sử bị trình bày như thông tin hiện tại. Chốt công bố mỗi record theo source, timestamp tri thức, ngày fact-check và hướng dẫn không suy chứng nhận nhà máy từ đề xuất thử nghiệm. Khi thêm nguồn bên ngoài, cập nhật registry description nếu thay scope, test query hỗn hợp và đánh giá missing/no-answer trước rollout. [retriever](../../web_dashboard/backend/xiaozhi/knowledge/heineken/retriever.py#L496) · [Phương án đánh giá](../16_testing_validation/EVALUATION_PROTOCOLS.md#voice-và-mcp).
