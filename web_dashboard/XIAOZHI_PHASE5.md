# Xiaozhi Phase 5

Phase 5 hiện đã triển khai nhóm production security gate đầu tiên.

## Đã thực hiện

- Production không khởi động khi `G1_AUTH_MODE=disabled`.
- Production yêu cầu operator username, Argon2id password hash,
  `G1_XIAOZHI_SECRET_KEY`, secure cookie và không cho phép CORS wildcard.
- `make start` dùng cấu hình production mặc định.
- `make start-dev` là đường chạy development rõ ràng, có bypass auth.
- Browser Xiaozhi audio WebSocket dùng ticket ngắn hạn, single-use, gắn với
  session cookie; không đưa CSRF token hoặc robot token vào URL.
- Ticket bị thu hồi ngay sau lần sử dụng đầu tiên.

## Chưa xác minh

- HTTPS/Tailscale Serve thật trên môi trường triển khai.
- Xiaozhi server thật và luồng STT → MCP → TTS.
- Microphone/speaker vật lý của G1; chỉ browser audio route hiện có được giữ.

## Vận hành

Production cần cấu hình `.env` ngoài Git:

```text
G1_ENV=production
G1_AUTH_MODE=required
G1_OPERATOR_USERNAME=operator
G1_OPERATOR_PASSWORD_HASH=<argon2id-hash>
G1_XIAOZHI_SECRET_KEY=<stable-server-secret>
G1_COOKIE_SECURE=1
G1_CORS_ALLOW_ALL=0
G1_ALLOWED_ORIGINS=https://dashboard.example.internal
```

Không dùng `make start-dev` để mở dashboard ra mạng ngoài.
