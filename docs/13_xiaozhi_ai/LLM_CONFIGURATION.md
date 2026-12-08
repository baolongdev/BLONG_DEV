# Cấu hình STT, LLM, TTS và context phía server

> Cập nhật 2026-12-08 · AI-01/LLM · Revision `290c1b0fc1d32f7da332255745079185e215e235` · CONFIGURATION NOT VERIFIED

**English technical abstract.** Model selection and conversation retention are upstream responsibilities. This checkout implements client provisioning and per-session media handling.

`provisioning.provision` làm việc với nguồn OTA được cấp quyền. Verifier kiểm IP/endpoint theo chính sách code, activation và hello theo kết quả của profile. Client nhận event hội thoại và quản lý audio, chứ không chứa trọng số LLM/STT/TTS của server. Nhà cung cấp, model ID, system prompt đang hoạt động, bối cảnh còn lưu sau reconnect, thời gian retention và dữ liệu log đều REQUIRES DEVELOPER CONFIRMATION.

| Hạng mục | Cần bàn giao theo kênh được duyệt | Tiêu chí kiểm |
| --- | --- | --- |
| Upstream | `<XIAOZHI_SERVER_PROFILE>`, package/version, quyền quản trị và region | Profile test READY, không lộ token |
| STT/LLM/TTS | ID, phiên bản, ngôn ngữ, voice và giới hạn inference | Làm một lượt có transcript đối chiếu, phân biệt STT sai với LLM sai |
| Prompt và context | Bản persona được duyệt, revision và retention | Hỏi tiếp trong và sau cửa sổ, ghi rõ cùng hay khác phiên |
| MCP | Policy và allowlist theo profile | Capability discovery đúng với danh mục được duyệt |

Không dùng tài liệu persona làm bằng chứng cấu hình trên server. [Mã provisioning](../../web_dashboard/backend/xiaozhi/provisioning.py) · [Protocol](../../web_dashboard/backend/xiaozhi/protocol.py) · [Persona](SYSTEM_PROMPT_DESIGN.md).
