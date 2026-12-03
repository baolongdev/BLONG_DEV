# Kết quả thực nghiệm có thể đưa vào bản sửa paper

Ngày tổng hợp: 23/10/2026. Tài liệu này trả lời các chỗ cần điền số liệu trong `REVISION_GUIDE_VI.md`, theo dạng bảng kết quả và đoạn văn có thể chuyển vào manuscript. Không điền số giả định cho phép đo chưa thực hiện.

## 1. Kết quả tiếp cận hai tay B0–B4

Bảng dưới đây chép theo **bảng corrected counts trong hướng dẫn sửa**. Thành công được định nghĩa là người quan sát thấy cả hai tay đến pre-grasp. Tỷ lệ được tính lại từ các mẫu số tương ứng.

| Phương pháp | Tổng lượt | Được phép tiếp cận | Đã chạy tay | Đến pre-grasp | Được phép / tổng | Đã chạy / được phép | Thành công / đã chạy |
|---|---:|---:|---:|---:|---:|---:|---:|
| B0 | 120 | 117 | 115 | 115 | 97.50% | 98.29% | 100.00% |
| B1 | 110 | 102 | 102 | 95 | 92.73% | 100.00% | 93.14% |
| B2 | 99 | 97 | 94 | 89 | 97.98% | 96.91% | 94.68% |
| B3 | 94 | 90 | 86 | 82 | 95.74% | 95.56% | 95.35% |
| B4 | 101 | 97 | 94 | 90 | 96.04% | 96.91% | 95.74% |
| **Tổng** | **524** | **503** | **491** | **471** | **95.99%** | **97.61%** | **95.93%** |

Phân rã các lượt chưa hoàn tất:

| Phương pháp | Không được phép | Được phép nhưng chưa chạy tay | Đã chạy tay nhưng không đến pre-grasp |
|---|---:|---:|---:|
| B0 | 3 | 2 | 0 |
| B1 | 8 | 0 | 7 |
| B2 | 2 | 3 | 5 |
| B3 | 4 | 4 | 4 |
| B4 | 4 | 3 | 4 |
| **Tổng** | **21** | **12** | **20** |

Trong toàn bộ bảng, 471/491 = **95.93%** là tỷ lệ hoàn thành trong các lượt đã thực sự chạy tay; 471/524 = **89.89%** là tỷ lệ hoàn thành trên mọi lượt bắt đầu. Theo tỷ lệ trên mọi lượt, B4 hơn B3 **1.87 điểm phần trăm**, thấp hơn B2 **0.79 điểm** và thấp hơn B0 **6.72 điểm**. Theo tỷ lệ trong các lượt đã chạy tay, B4 là 95.74%; B3 là 95.35%.

### Đoạn Results tiếng Anh có thể dùng

> Across 524 recorded starts, 503 trials were authorized, 491 proceeded to physical arm approach, and 471 were visually judged to reach the two-hand pre-grasp. The resulting completion rate was 95.93% among attempted approaches and 89.89% across all starts. By method, the visually observed completed/attempted counts were 115/115 for B0, 95/102 for B1, 89/94 for B2, 82/86 for B3, and 90/94 for B4. B4 did not achieve the highest overall completion rate: its completion rate per start was 89.11%, compared with 95.83% for B0.

**Giới hạn cần đặt ngay cạnh bảng:** các số này là aggregate theo hướng dẫn sửa; chưa có bảng gốc từng trial trong workspace để kiểm tra lại. Kết quả “đến pre-grasp” là đánh giá bằng quan sát, không phải xác nhận sai số ≤30 mm, ≤10° và duy trì 1 giây. Chưa có thời gian từng trial, lý do thất bại, điều kiện thử, số lần chỉnh thân hoặc operator intervention theo trial. Vì vậy không kết luận B4 ưu thế thống kê hoặc đã đạt ngưỡng endpoint định lượng.

## 2. Sai khác FoundationPose so với AprilTag trong pilot

Các phép đo dưới đây ghép hai estimate theo cùng timestamp ảnh RGB. AprilTag và FoundationPose cùng dùng camera D435i; vì thế đây là **độ sai khác giữa hai estimate trong pilot**, không phải sai số tuyệt đối so với cảm biến ground truth độc lập. N là số frame ghép, không phải số trial độc lập.

| Pilot / giai đoạn | Số frame ghép | Sai khác vị trí: median (p95), mm | Sai khác hướng: median (p95), độ |
|---|---:|---:|---:|
| S006, cảnh tĩnh | 121 | 7.97 (9.10) | 1.32 (1.55) |
| S007, cảnh tĩnh gần biên ảnh | 112 | 6.66 (7.01) | 1.06 (1.09) |
| R001, trước che | 104 | 8.94 (9.83) | 0.96 (1.12) |
| R001, sau reacquisition sai | 27 | 81.61 (82.90) | 179.45 (179.64) raw; 88.41 (88.79) sau đối xứng hộp |
| R002, baseline | 294 | 8.08 (9.36) | 1.22 (1.32) |
| R002, che mạnh | 21 | 7.52 (8.65) | 1.85 (2.00) |
| R002, sau bỏ che | 175 | 8.95 (9.96) | 1.64 (1.93) |
| Camera reconnect, 23/10 | 112 | 7.05 (8.67) | 1.61 (1.95) |

R001 là ví dụ cụ thể về estimate sai sau khi trạng thái tracking quay lại: median disagreement khoảng **81.6 mm và 179.4° raw** trên 27 cặp frame. Đây là một sequence pilot, không phải tần suất lỗi. R002 có 21 frame ghép ở pha che mạnh; kết quả pha này không đủ để suy rộng. Mốc chat khi bỏ che bị trễ so với thao tác thật, nên không có recovery latency vật lý đáng tin cậy từ R002.

### Đoạn Results tiếng Anh có thể dùng

> In static same-camera comparisons, median translation disagreement ranged from 6.66 to 8.94 mm and median orientation disagreement from 0.96° to 1.61° across the reported pilot captures. One false-reacquisition sequence (R001) showed a substantially larger median disagreement after tracking resumed: 81.61 mm in translation and 179.45° in raw orientation (88.41° under the evaluated box-symmetry metric). Because the fiducial reference shared the RGB-D camera with FoundationPose and the frame samples were temporally correlated, these results characterize relative pilot behavior rather than independent absolute accuracy or calibrated uncertainty.

## 3. Thời gian xử lý perception đã đo

Các số dưới đây là thời gian của worker FoundationPose hoặc thời gian ghi nhận dữ liệu; **không phải** thời gian từ quyết định tới lệnh robot.

| Lần đo | Số frame | Đại lượng | Median, ms | p95, ms |
|---|---:|---|---:|---:|
| S006 | 121 | Ảnh nguồn đến lúc pose được ghi vào bag | 596.96 | 710.50 |
| S007 | 112 | Ảnh nguồn đến lúc pose được ghi vào bag | 576.51 | 717.31 |
| R002 | 490 | Ảnh nguồn đến lúc pose được ghi vào bag | 577.60 | 690.20 |
| Camera reconnect, 23/10 | 113 | Tính toán một chu kỳ FoundationPose | 267.74 | 342.73 |
| Capture theo dõi tĩnh, 23/10 | 92 | Tính toán một chu kỳ FoundationPose | 363.35 | 450.60 |
| Capture theo dõi tĩnh, 23/10 | 92 | Ảnh nguồn đến lúc record được ghi vào bag | 53.44 | 101.07 |
| Kiểm tra trạng thái live, 23/10 | 34 | Tính toán một chu kỳ FoundationPose | 456.08 | 569.51 |

Trong capture 34.485 giây ngày 23/10, có 92/92 pose hợp lệ, trạng thái tracking 100%, và RGB/depth source frame ID trùng nhau 92/92 lần. Độ phân tán pose khi camera và vật đứng yên: độ lệch chuẩn vị trí camera-frame X/Y/Z lần lượt **7.01/1.17/1.95 mm**; độ lệch hướng median/p95 **1.286°/2.631°**. Không có reference độc lập trong capture này, nên đây chỉ là độ lặp lại ngắn hạn.

**Chưa có số:** latency trọn decision cycle, latency của từng khối policy/IK/validation, pose age đúng tại thời điểm gửi lệnh, hoặc thời gian phản hồi command. Không điền các ô đó bằng worker timing ở bảng trên.

## 4. Calibration camera–body đã kiểm tra

Các vị trí tâm thùng được đo từ mốc sàn theo hướng trước/trái/lên: CAL01 `(0.620, +0.050, 0.850) m`, CAL02 `(0.750, +0.020, 0.825) m`, CAL03 `(0.800, +0.020, 0.830) m`. Sai số thước CAL01 được ước lượng ±10 mm; góc quay thùng chưa được đo độc lập.

- Dự đoán CAL02 từ phép đo CAL01 lệch phép đo trực tiếp khoảng **86.8 mm**.
- CAL02→CAL03: thay đổi tâm thùng được đo trực tiếp `( +50, 0, +5 ) mm`, trong khi phép đo qua tag cho `( +59.4, −7.5, +6.1 ) mm`; độ lệch giữa hai chuyển dịch khoảng **12.1 mm**. Góc yaw suy ra đổi 2.92° dù dự kiến không xoay.
- Kiểm tra CAL05 trên vị trí mới cho residual tịnh tiến median/p95 **15.33/17.29 mm** sau sửa ghép timestamp. Transform vẫn là candidate chưa xác thực và chưa được đưa vào TF/config điều khiển.

**Cách báo cáo:** đây là kết quả kiểm tra cho thấy camera–body extrinsic chưa được xác nhận; không được viết rằng calibration đã đạt độ chính xác cụ thể hoặc dùng nó làm ground truth palm error.

## 5. Một lần tiếp cận IK vật lý có đo khoảng hở

Trong một lần thử riêng ngày 23/10, bộ giải dùng ngưỡng kiểm tra vị trí 40 mm và hướng 40°. Controller báo hoàn tất chuyển động tới tư thế pre-grasp và không abort. Người vận hành đo khoảng hở tới thùng: **tay trái 12 mm, tay phải 8 mm**. Không thử grasp/lift.

Đây là khoảng hở vật lý đo bằng thước, không phải sai số 3D palm-target. FoundationPose còn tracking nhưng không có detection mới trong lúc đó, và pose chính xác đã dùng cho lệnh không được ghi đồng thời. Không gộp lần này vào tỷ lệ B0–B4 lịch sử.

## 6. Các kết quả paper hiện chưa có số đo

| Kết quả cần điền | Tình trạng hiện tại |
|---|---|
| Sai số từng tay theo XYZ/hướng và thời gian giữ trong ngưỡng | Chưa có cho bảng B0–B4; chỉ có một lần đo khe hở 12/8 mm riêng lẻ |
| Thời gian acquisition/approach và nguyên nhân lỗi từng trial | Chưa có log từng lượt |
| Đường cong authorize–failure theo nhiều ngưỡng | Chưa có sweep ngưỡng |
| Độ phủ uncertainty trên held-out independent reference | Chưa có predicted uncertainty regions, independent reference và tập held-out |
| Lợi ích active sensing và ablation | Chưa có paired before–after action measurements hoặc so sánh các baseline trên cùng budget |
| Sequence hoàn chỉnh B4 từ acquisition đến approach | Chưa có |
| Grasp/lift success | Chưa thử/đo |
| Latency quyết định và pose age lúc command | Chưa đo |

Các giá trị như target coverage 90%, giới hạn palm 30 mm/10°/1 s, tối đa 2 view/10 s/0.30 m và timeout là **ngưỡng/budget trong protocol pilot**, không phải kết quả thực nghiệm đo được.

## Nguồn kết quả

Các kết quả pilot perception, calibration và IK được ghi trong [PDF_MEASURED_RESULTS_2026-10-23.md](PDF_MEASURED_RESULTS_2026-10-23.md) và các báo cáo trial cùng thư mục. Bảng B0–B4 ở trên lấy từ phần corrected counts trong `REVISION_GUIDE_VI.md`; file dữ liệu từng trial/CSV tính toán được nêu trong guide hiện chưa có trong workspace để kiểm tra lại độc lập.
