# Đợt thí nghiệm tiếp theo cho paper

**Trạng thái:** kế hoạch pilot, chưa phải kết quả; chưa cấp lệnh di chuyển thân/tay. Giữ nguyên `experiment_contract_g1_2026-09-25/OUTCOME_LOCK.yaml` (pilot-v1); mọi thay đổi tiêu chí cho thử nghiệm chính phải thành phiên bản protocol mới trước khi thu tập đánh giá.

## Đầu ra cần lấy, theo thứ tự

1. **Bimanual pre-grasp acquisition:** bảng `completion / total`, false-ready, từ chối/timeout, thời gian và số bước chỉnh thân cho B0–B4. Một trial chỉ thành công khi **hai tay thực sự đạt tiêu chí vật lý đã khóa**, không phải chỉ khi IK báo khả thi.
2. **Active-sensing ablation:** so B2–B3–B4 trên cùng layout, cùng giới hạn thời gian, lượt quan sát và chuyển động. Ghi quyết định quan sát, lợi ích dự đoán và lợi ích đo lại.
3. **Observation reliability:** đồ thị coverage trên tập test tách biệt với fitting/calibration, cùng độ rộng bound và baseline uncertainty cố định. Nếu vẫn dùng AprilTag trên cùng D435i, chỉ được diễn giải coverage *so với fiducial cùng camera*, không gọi là independent ground truth hay calibrated physical uncertainty.
4. **Recovery analysis:** dùng R001 và R002 hiện có như hai case study trái ngược. Chỉ chạy so sánh có/không guard nếu guard được giữ là contribution; hai case này không ước lượng được tỷ lệ lỗi hoặc hiệu quả guard.

## Ma trận phương pháp dự kiến

| Mã | Chính sách | So sánh chính |
| --- | --- | --- |
| B0 | Vùng đứng/khoảng cách và góc cố định | baseline hình học |
| B1 | Chọn stance theo nominal two-arm feasibility | B1 so với B0 |
| B2 | Chọn stance robust theo uncertainty | B2 so với B1 |
| B3 | Chủ động đổi góc nhìn để giảm uncertainty | B3 so với B2 |
| B4 | Chủ động đổi góc nhìn theo lợi ích cho tiếp cận hai tay | B4 so với B3 |

**Định hướng B3 mới:** dùng giảm uncertainty như đề xuất vừa nhận. `METHOD_SPEC.md` vẫn mô tả baseline active là tăng visibility/depth coverage (`GEOMETRIC_ACTIVE`), nên phải cập nhật đặc tả và đóng băng tiêu chí B3 trước khi tạo `main-v1`; không đổi nhãn baseline sau khi xem kết quả. B0–B4 dùng chung perception backbone, arm controller, grasp targets, ngân sách và định nghĩa thành công. Ghép cặp cùng bố trí xuất phát/hộp và xáo thứ tự phương pháp. Giữ cả trial thất bại, từ chối và safety stop trong mẫu số.

## Dữ liệu phải thu

- Một dòng/trial theo [`BIMANUAL_TRIALS_TEMPLATE.csv`](BIMANUAL_TRIALS_TEMPLATE.csv), liên kết bag/video qua `trial_id`; ghi code/config/protocol, bố trí và can thiệp của người vận hành.
- Log thời gian cho pose estimate, reference, health, TF, body/joint state, readiness reason, lựa chọn stance/view, command, controller feedback và kết quả vật lý từng tay.
- Với B3/B4: candidate views, lý do chọn, predicted và realized uncertainty/feasibility change, thời gian, số view, quãng đường/góc xoay và tracking loss.
- Với calibration: chia theo **phiên/layout độc lập** thành fitting, calibration và held-out test trước khi phân tích; không chia ngẫu nhiên các frame tương quan của cùng một trial sang nhiều tập.

## Cửa kiểm tra trực tiếp trước trial có chuyển động

Đây là các điều kiện để phép đo approach có ý nghĩa và an toàn, không phải một chiến dịch kết quả riêng:

1. B0–B4 và quy trình tiếp cận hai tay thực sự được triển khai với cùng controller; kiểm tra joint/velocity limits, collision/swept volume, vùng đứng và emergency stop với người vận hành. Hiện dữ liệu pilot **chưa có** lần arm approach nào; module stance hiện tại không chứng minh B1–B4 đã chạy được.
2. Khóa `box_T_left_palm_target`, `box_T_right_palm_target` và phép đo kết quả vật lý. Pilot-v1 yêu cầu đồng thời mỗi palm trong **30 mm / 10° trong 1 s**; nếu chỉ có một D435i và không đo độc lập được palm endpoints, không được chấm thành công theo ngưỡng này. Có thể thiết kế một tiêu chí vật lý nhị phân khác, nhưng phải ban hành protocol mới trước thử nghiệm chính và không gọi đó là độ chính xác palm 30 mm.
3. Đo pose age **ngay tại quyết định/lệnh** và áp ngưỡng đã khóa 200 ms; pose/TF hoặc tracking không hợp lệ thì không cho approach. Các pilot hiện có chỉ cho thấy source-to-bag-record p95 khoảng 690–711 ms ở hai trial 20/10, **không phải** phép đo pose age tại controller. Đây là tín hiệu cần kiểm tra ngay, không phải bằng chứng rằng ngưỡng lệnh đã được đáp ứng.
4. Chạy reacquisition guard ở shadow mode và kiểm tra tình huống sai đã thấy trong R001 trước khi cho pose mới hồi phục mở cổng arm. Giữ nút dừng và người vận hành trong mọi thử nghiệm chuyển động.

## Dữ liệu hiện có dùng ngay cho bản thảo

- [Bản review pilot và giới hạn claim](paper_evidence_g1_2026-10-20/PILOT_REVIEW_HANDOFF.md): S001–S005 và R001, dùng phân tích ghép đúng source timestamp.
- [Bảng S006/R002](experiment_data_g1_2026-10-20/TRIAL_SUMMARY_2026-10-20.csv) và [handoff 20/10](TEST_SESSION_HANDOFF_2026-10-20.md): thêm một pilot tĩnh và một case hồi phục đúng theo fiducial; R002 có marker thao tác trễ và dịch chuyển reference khoảng 16 mm.
- Experimental Setup: D435i onboard, tag 130 mm, hộp 355 × 235 × 145 mm, config/reference trong `experiment_contract_g1_2026-09-25/` và snapshot trong `robot_handoff/`.

**Việc kế tiếp:** hoàn thiện measurement + controller/guard ở mức đủ để chạy *một* pilot approach có giám sát, rồi khóa `main-v1` và mới thu B0–B4. Không đưa các trial tĩnh/recovery hiện có vào bảng thành công approach hay đồ thị calibration độc lập.
