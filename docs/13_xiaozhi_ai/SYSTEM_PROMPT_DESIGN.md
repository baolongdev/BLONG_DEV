# Persona Alex và chính sách nội dung

> Cập nhật 2026-12-08 · AI-01/PROMPT · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED theo tài liệu · active prompt chưa xác nhận

**English technical abstract.** The proposed Alex persona answers in English, cites retrieved facts in substance and identifies the robot as a supervised research demonstrator.

Persona gợi ý và description của tool định hướng giọng tiếng Anh, trả lời ngắn, gọi lookup cho tri thức HEINEKEN và thông tin dự án, và giữ ngày số liệu lịch sử. Prompt triển khai trên server phải được xác nhận riêng. Không sao chép thông tin nội bộ từ kho tri thức vào prompt. Không đưa lời hứa triển khai sản xuất, phát ngôn doanh nghiệp hay số liệu không có nguồn.

Kiểm trên profile thử nghiệm bằng một câu nhận diện Alex, một câu fact có nguồn/năm, một câu ngoài phạm vi, một câu hỏi tiếp và một yêu cầu telemetry. Mỗi câu ghi nhánh tool được gọi, nguồn và ngôn ngữ trả lời. [Persona đề xuất](../../web_dashboard/docs/XIAOZHI_HEINEKEN_PERSONA_EN.md) · [Kho tri thức](HEINEKEN_KNOWLEDGE_BASE.md) · [LLM config](LLM_CONFIGURATION.md).
