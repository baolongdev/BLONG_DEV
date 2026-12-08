# Kiểm thử, tái phân tích và mức bằng chứng

> Cập nhật 2026-12-08 · TEST-01 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · VERIFIED bằng chứng lịch sử · không chạy test robot trong audit

| Mức | Dữ liệu/triển khai | Expected và observed |
| --- | --- | --- |
| Contract | [ROS nav/safety tests](../../unitreeg1_ws/src/g1_nav_bringup/test), [pytest backend](../../web_dashboard/backend/tests), Vitest từ package frontend | Goal latch, stop, security và runner có test. Không chạy suite trong audit |
| Offline | [Bag analyzer](../../g1_paper_experiments/tools/analyze_foundationpose_bag.py), [calibration tool](../../g1_paper_experiments/tools/CAMERA_BODY_CALIBRATION.md) | Kết quả cần giữ cùng input/hash/script. Staging data theo manifest |
| Capture tĩnh | E02, 34,485 s | 92 frame nguồn duy nhất có pose valid. Đối chiếu stamp và sample selection |
| Dry-run stance | E05 | Ghi các điều kiện chọn target, phạm vi không chuyển động |
| Supervised probe | E06/E03 | Ghi phạm vi tải, map, phiên bản, người giám sát và điều kiện dừng. Không suy từ probe thành end-to-end |
| Task validation | PLANNED | Chọn trial độc lập, xác nhận contact/hold/lift/place, ghi fail taxonomy và ngừng phiên theo tiêu chí đã duyệt |

Thứ tự tái phân tích: kiểm checksum và asset revision, đọc schema/contracts, thống nhất cửa sổ timestamp, tách frame/phiên/trial, giữ missing và duplicate policy, xuất số đếm/median/p95 kèm đơn vị. So ước lượng pose với reference độc lập trước khi báo accuracy. So với [bằng chứng](../inventory/EVIDENCE_INDEX.md) và [kết quả báo cáo](../report_sections/14_Experimental_Results.md).
