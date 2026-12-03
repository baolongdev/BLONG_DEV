# G1 paper experiments — tập trung dữ liệu và bằng chứng

Đây là thư mục gốc cho toàn bộ **dữ liệu/bằng chứng thực nghiệm G1 hiện có**. Các đường dẫn tương đối trong bảng trial, manifest SHA-256 và tài liệu được hiểu từ thư mục này:

`/home/unitree/ACLAB_DEV/BLONG_DEV/g1_paper_experiments/`

| Vị trí | Nội dung |
| --- | --- |
| `experiment_data_g1_2026-09-25/` | 5 pilot tĩnh, 1 pilot che–hồi phục, và lần khởi động recorder lỗi được giữ riêng (không tính vào kết quả). Có rosbag gốc, CSV/JSON và manifest từng trial. |
| `experiment_data_g1_2026-10-20/` | Pilot tĩnh 006, hồi phục 002 và preflight; có rosbag gốc, phân tích và bảng `TRIAL_SUMMARY_2026-10-20.csv`. |
| `paper_evidence_g1_2026-10-20/` | Bảng/biểu đồ cho paper, phân tích ghép pose theo source timestamp và [bản handoff review](paper_evidence_g1_2026-10-20/PILOT_REVIEW_HANDOFF.md). |
| `experiment_contract_g1_2026-09-25/` | Protocol, ngưỡng đã khóa, cấu hình AprilTag/reference và script phân tích pilot. |
| `SESSION_HANDOFF_2026-09-25.md`, `TEST_SESSION_HANDOFF_2026-10-20.md` | Nhật ký bàn giao theo phiên; đọc bản 20/10 cùng phần reanalysis trước khi trích số. |
| `robot_handoff/` | Bản **snapshot** A–E của model/calibration/code/log từ 14/09 và các gói gửi; không phải code robot đang deploy. |
| `exports/` | Các archive gửi/review và checksum. Archive là snapshot tại thời điểm tạo, không tự cập nhật khi tài liệu hiện hành được sửa. |

Gói **đúng 7 tệp để xác minh bảng pilot S006/R002**, không ảnh/rosbag: `exports/pilot_verification_S006_R002_2026-10-20.tar.gz`. Gói [paper_figure_inputs_2026-10-20](exports/paper_figure_inputs_2026-10-20/README.md) là bộ rộng hơn để làm hình, chỉ dùng khi cần thêm R001/ảnh setup.

Đọc [chỉ mục bằng chứng](paper_evidence_g1_2026-10-20/ARTIFACT_INDEX.md) để tìm đúng trial/file. Dữ liệu 25/09 có hai kiểu ghép thời gian: các số receive-time gốc được giữ để audit; khi trích sai số pose cho paper, dùng `paper_evidence_g1_2026-10-20/source_time_reanalysis/` và đọc giới hạn khoa học trong handoff review. Dữ liệu 20/10 có phân tích source-time ngay trong từng trial. Chưa có ground truth từ cảm biến độc lập hay kết quả arm approach/grasp/active sensing.

Kế hoạch thu dữ liệu paper tiếp theo: [NEXT_PAPER_TESTS_2026-10-20.md](NEXT_PAPER_TESTS_2026-10-20.md). `BIMANUAL_TRIALS_TEMPLATE.csv` chỉ là **mẫu cột trống**, không phải kết quả đã đo.

Việc gom thư mục chỉ **di chuyển file**, không thay rosbag gốc hoặc code đang chạy trong `/home/unitree/unitreeg1_ws`. Script `reference_setup/run_reference.sh` đã được sửa để tìm config theo vị trí của chính nó. Script tạo biểu đồ vẫn chạy vì `paper_evidence_g1_2026-10-20/` và `experiment_data_g1_2026-09-25/` vẫn là hai thư mục ngang cấp.

Một số JSON phân tích cũ lưu trường đường dẫn tuyệt đối (`source_bag`/`bag`) tới vị trí trước khi gom. Đó là dấu vết lúc tạo phân tích, **không phải đường dẫn hiện tại**; thay tiền tố `/home/unitree/ACLAB_DEV/BLONG_DEV/` bằng đường dẫn thư mục gốc ở trên khi mở bag. Tương tự, đường dẫn bên trong các archive vẫn phản ánh layout ở thời điểm đóng gói. Không sửa các JSON/rosbag lịch sử chỉ để đổi đường dẫn.

Kiểm tra integrity (chạy từ thư mục này):

```bash
sha256sum -c experiment_data_g1_2026-10-20/pilot_static_006_2026-10-20/SHA256SUMS
sha256sum -c experiment_data_g1_2026-10-20/pilot_recovery_002_2026-10-20/SHA256SUMS
sha256sum -c paper_evidence_g1_2026-10-20/SHA256SUMS
```

Đối với các archive, chạy `sha256sum -c SHA256SUMS.*` trong `exports/`; gói A–E kiểm tra từ `robot_handoff/`. Hai manifest archive cũ bị lệch hash đã được sửa để khớp byte thực tế của archive, không sửa nội dung archive.
