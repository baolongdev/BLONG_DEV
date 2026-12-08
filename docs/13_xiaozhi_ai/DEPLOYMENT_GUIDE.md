# Triển khai profile Xiaozhi

> Cập nhật 2026-12-08 · AI-01/DEP · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · quy trình live chưa kiểm lại

Cấp `<XIAOZHI_SERVER_PROFILE>`, tài khoản quản trị được phép, thiết bị audio và môi trường backend có libopus. Robot voice cần source SDK/audio RPC, local wake cần PocketSphinx và model ngôn ngữ được duyệt. Tạo profile bằng UI/service gốc, theo dõi từng bước provision/activation/hello và sử dụng input mode đã kiểm tra.

MCP chỉ enable với allowlist cần thiết. Xem camera/robot trạng thái bằng tool metadata trước khi dùng hội thoại. Ghi sample rate, tiếng nói, device mode, thời gian và privacy policy đã chốt cho demo. Stop qua controls hiện có và xác nhận mic/loa đóng sau phiên. Backup profile mã hóa và storage key giữ theo những nơi có quyền riêng. [Architecture](XIAOZHI_ARCHITECTURE.md) · [Audio](AUDIO_TRANSPORT.md) · [Profile sources](../../web_dashboard/backend/xiaozhi/one_click.py).
