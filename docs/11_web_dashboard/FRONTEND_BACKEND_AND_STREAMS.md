# Dashboard, API, realtime stream và mô hình 3D

> Cập nhật 2026-12-08 · WEB-01 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · E07/E08

**English technical abstract.** A Next.js/React dashboard consumes FastAPI state and media endpoints and visualizes an articulated G1 using Three.js and URDF assets.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

Dashboard là giao diện vận hành, xác lập quyền điều khiển qua phiên operator, quan sát telemetry/map, mô hình 3D, camera, IK, kịch bản và Xiaozhi.

## 2. Cơ sở lý thuyết

REST biểu diễn snapshot, cấu hình và action nghiệp vụ. WebSocket phù hợp stream liên tục, còn MJPEG mang frame bitmap. Viewer URDF áp trạng thái góc lên từng joint và hiển thị dưới camera 3D.

## 3. Kiến trúc và luồng dữ liệu

Next.js/React panel → FastAPI router → driver/StateBus → ROS 2/DDS/SDK. Response, media và trạng thái quay lại canvas/map/3D. Lớp operator auth áp theo route.

## 4. Hiện thực trong mã nguồn

`create_app` trong server đăng ký router, middleware, lifespan và WS auth. `state_store.py` giữ cấu hình bền vững, tách khỏi sensor transient. Frontend dùng Three.js, React Three Fiber, urdf-loader và `features/mapping` cho bản đồ.

## 5. Giao diện và hợp đồng dữ liệu

| Interface | Transport |
| --- | --- |
| `POST /api/auth/login`, `GET /api/auth/session` | HTTP session operator |
| `POST /api/auth/ws-ticket` | Vé stream ngắn hạn theo auth |
| `/api/sensors/audio/mic/ws` | WebSocket audio |
| `/api/perception/foundationpose/mjpeg` | HTTP MJPEG |
| `GET /api/navigation/map`, `/api/navigation/pose` | REST snapshot map/pose |

## 6. Cấu hình

Frontend scripts trong package.json, backend `.env.example` và config.py. Giữ CORS/session, secrets và hostname theo profile. Build output không đại diện cho source checkout nếu chưa tái build.

## 7. Cài đặt và thực thi

Chuẩn bị Python requirements và Node lockfile. Script frontend `npm run build` được khai báo. Entrypoint backend `server.py` dùng Uvicorn. Đọc argv, profile và startup docs trước chạy ở máy tách biệt.

## 8. Luồng vận hành

Mở dashboard, xác nhận phiên, kiểm tra data age và freshness, chọn tác vụ. Với streaming, kiểm tra auth/WS ticket và phản hồi reconnect trước kết luận mất DDS.

## 9. Kiểm thử và kiểm chứng

E07 có test security, API và frontend. E08 có lịch sử Phase 3 browser. Audit không mở phiên operator hoặc gọi endpoint.

## 10. Xử lý sự cố

| Triệu chứng | Kiểm tra | Biện pháp |
| --- | --- | --- |
| 401/403 sau reconnect | Phiên, CSRF, ticket, route | Khôi phục qua login hợp lệ |
| 3D tư thế cũ | Snapshot timestamp và mapping joint | Kiểm tra đường dữ liệu trước mesh |
| Map/pose sai layer | Origin, resolution, frame | Giữ goal chưa cấp |

## 11. Hạn chế và phát triển

Cần chốt build fingerprint, xác nhận các route tĩnh và deploy origin, test tải với nhiều stream đồng thời. Không suy rate UI từ rate DDS.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Dashboard dùng frontend Next.js/React và backend FastAPI để quan sát, cấu hình và gửi yêu cầu thông qua driver. Trình bày URDF cùng trạng thái cảm biến giúp đối chiếu cấu hình số trong khi luồng thao tác có phiên và kiểm tra quyền riêng.

## Luồng application và riêng biệt hai tầng trạng thái

`create_app` tạo FastAPI, đăng ký middleware/routers và dùng lifespan để điều phối driver. Frontend dựng route, gọi HTTP bằng phiên và mở WS theo từng media. Đọc tĩnh `server.py` và router trước khi quy kết frontend lỗi; dữ liệu có thể đã stale trước tới API. `StateBus` và state store không sở hữu vòng đời của goal hoặc audio session. Cấu hình lưu bền của UI và snapshot thời gian thực là hai hợp đồng khác.

| Producer | Consumer | Hợp đồng và failure |
| --- | --- | --- |
| nav2_dds callbacks | API map/plan/robot pose | Cache có time/frame/source. Pose TF và pose odometry cần giữ nguồn riêng |
| drivers camera/pose | API MJPEG hoặc data JSON | Frame tuổi và validity khác với kết nối HTTP |
| security middleware | HTTP và WebSocket handlers | Read/mutate/ticket theo route hoặc policy. Authorization kiểm trước stream |
| poseRecordingFormat | PoseViewer3D | Browser clip và display state. Record file không phải trajectory robot |
| operator_lock | Các driver/operation có gate | Tab token/ownership có vòng đời riêng với cookie/session |

Triage một trang mất dữ liệu: xác định chính endpoint sử dụng từ browser module, kiểm error/auth, sau đó kiểm nguồn data và freshness. Nếu xem state và quyền thay nhau bị reset, lưu thứ tự reconnect thay vì lặp lệnh. Khi đổi schema REST hoặc WS, lập danh sách consumer, thêm version/field tương thích và kiểm authorized read, unauthorized mutation và stale path theo test hiện có. [Backend entry](../../web_dashboard/backend/server.py#L186) · [Nav cache](../../web_dashboard/backend/drivers/nav2_dds.py#L192) · [Clip](POSE_RECORDING_AND_TELEOP_SCOPE.md).

## 13. Tham chiếu và truy xuất

- [`web_dashboard/frontend/package.json`](../../web_dashboard/frontend/package.json)
- [`web_dashboard/backend/server.py`](../../web_dashboard/backend/server.py)
- [`web_dashboard/backend/security.py`](../../web_dashboard/backend/security.py)
- [`web_dashboard/backend/api/sensors_api.py`](../../web_dashboard/backend/api/sensors_api.py)
- [`web_dashboard/backend/state_store.py`](../../web_dashboard/backend/state_store.py)
- [`web_dashboard/docs/frontend/visual-model.md`](../../web_dashboard/docs/frontend/visual-model.md)
- [`web_dashboard/docs/frontend/dashboard.md`](../../web_dashboard/docs/frontend/dashboard.md)
