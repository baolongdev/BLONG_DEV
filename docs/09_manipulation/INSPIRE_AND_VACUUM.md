# Inspire robotic hands và cơ cấu hút

> Cập nhật 2026-12-08 · MAN-02 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · REQUIRES HARDWARE VALIDATION

**English technical abstract.** Inspire has a DDS command and state contract, while Tasmota Power2 provides electrical-state readback for the external vacuum attachment.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

Inspire thực thi preset và chuyển động từng ngón theo kênh actuator. Cơ cấu hút phát lệnh qua một kênh Tasmota của hệ thống mở rộng.

## 2. Cơ sở lý thuyết

Feedback vị trí truyền động, trạng thái relay và xác nhận giữ vật là ba đại lượng khác nhau. Dùng mẫu cấp lực/áp hoặc cách đo độc lập để xác nhận grasp.

## 3. Kiến trúc và luồng dữ liệu

Dashboard/kịch bản → driver Inspire → service robot và DDS state. Dashboard/kịch bản → VacuumHandClient → Power2 → trả confirmed/UNKNOWN.

## 4. Hiện thực trong mã nguồn

`hand_ctrl.controller` bao gói DDS, preset và đọc trạng thái. `smooth.py` nội suy dần. `VacuumHandClient._request` kiểm tra timeout, HTTP và JSON, đọc POWER2, so trạng thái trả về. Client tuần tự hóa I/O và xử lý xung đột lệnh.

## 5. Giao diện và hợp đồng dữ liệu

| Interface | Contract |
| --- | --- |
| `rt/inspire/cmd`, `rt/inspire/state` | Command/feedback theo schema DFX |
| `GET /api/extended-vacuum-hand/status` | Kết nối và ON/OFF/UNKNOWN |
| `POST /api/extended-vacuum-hand/system` | Yêu cầu đổi trạng thái, đọc xác nhận kênh |

## 6. Cấu hình

| Parameter | Giá trị/nguồn | Ý nghĩa |
| --- | --- | --- |
| `TASMOTA_TIMEOUT_S` | 3 s mặc định, code nhận (0,30] | Timeout request |
| `TASMOTA_HOST` | `<VACUUM_CONTROLLER_HOST>` | LAN phụ trợ do bên vận hành cấp |
| Preset Inspire | Theo constants/preset docs | Hình dáng tay theo model đang lắp |

## 7. Cài đặt và thực thi

Xác minh firmware/service Inspire và wiring hút, profile kênh, nguồn và phương thức kiểm tra độc lập. Bảo vệ thông tin backend. Đọc trạng thái và điều kiện cơ khí trước khi cấp lệnh trong khu giám sát.

## 8. Luồng vận hành

Chuẩn bị thiết bị và vật mẫu → đọc status → xác minh quyền → thao tác preset hoặc relay → so feedback hợp lệ → xác minh giữ/vị trí vật bằng phép đo riêng.

## 9. Kiểm thử và kiểm chứng

E07 có test backend về vacuum và runner. E03 ghi cửa sổ feedback không có mẫu Dex3. Chưa có capture lực giữ hoặc pressure sensor theo tải.

## 10. Xử lý sự cố

| Triệu chứng | Kiểm tra | Biện pháp |
| --- | --- | --- |
| UNKNOWN | Network, timeout, HTTP/JSON | Dừng kịch bản và xác minh cơ khí |
| ON nhưng không giữ | Nguồn, kín khí, vật liệu và seal | Không suy ra giữ tải từ relay |

## 11. Hạn chế và phát triển

Cần đo giữ vật theo bề mặt, phát hiện tuột, fail-safe khi mất nguồn và công suất theo duty cycle. Xác minh chéo cấu hình cho hai tay.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Thao tác đầu cuối được tổ chức qua hai kênh thiết bị. Inspire có DDS feedback, còn cơ cấu hút báo trạng thái relay. Mức bằng chứng hiện tại chưa xác nhận khả năng giữ vật theo profile tải.

## Đường command, phản hồi và vệ sinh state

Dashboard `_HandDDS` nhận feedback theo DDS state vào buffer measured, giữ các biến command và goal độc lập và xuất trong vòng publish khi đã bật. Đọc `get_measured`/status để xác nhận nguồn và độ mới sau một preset. Khi xác nhận hold, không dùng goal đã lưu thay thế actual finger feedback. Neo geometry ngón và tool variant cùng snapshot test. [Inspire dashboard driver](../../web_dashboard/backend/drivers/inspire_hand.py#L122).

`VacuumHandClient.status` và `set_system` khóa I/O và đọc xác nhận POWER2. Client dùng địa chỉ backend provision, timeout 3 s mặc định và không dùng redirect/proxy môi trường. Response lỗi/timeout báo UNKNOWN. Với race giữa ON/OFF, driver theo dõi epoch để những yêu cầu không còn hợp lệ không bị áp theo thứ tự cũ. [Vacuum driver](../../web_dashboard/backend/drivers/extended_vacuum_hand.py#L12).

Tiêu chí nghiệm thu ngoại vi có ba lớp: trạng thái DDS/relay, phản hồi actuation, và cơ cấu thực sự giữ vật tại scene đo. Tách phép đo leak, ghi thời gian giữ, tải/bề mặt và trạng thái nguồn. Nếu phản hồi bị mất sau gắp, giữ tải được đỡ và dùng quy trình operator trước khi giải phóng.

## 13. Tham chiếu và truy xuất

- [`hand_ctrl/hand_ctrl/controller.py`](../../hand_ctrl/hand_ctrl/controller.py)
- [`hand_ctrl/hand_ctrl/constants.py`](../../hand_ctrl/hand_ctrl/constants.py)
- [`hand_ctrl/hand_ctrl/smooth.py`](../../hand_ctrl/hand_ctrl/smooth.py)
- [`hand_ctrl/docs/07-python-api.md`](../../hand_ctrl/docs/07-python-api.md)
- [`web_dashboard/backend/drivers/extended_vacuum_hand.py`](../../web_dashboard/backend/drivers/extended_vacuum_hand.py)
- [`web_dashboard/backend/api/extended_vacuum_hand_api.py`](../../web_dashboard/backend/api/extended_vacuum_hand_api.py)
- [`web_dashboard/docs/backend/extended-vacuum-hand.md`](../../web_dashboard/docs/backend/extended-vacuum-hand.md)
