# Hướng dẫn bản sửa SAS — 23/10/2026

## Đọc và sử dụng bộ tệp

Đây là bản sửa trực tiếp từ `Pasted text(10).txt`, dựa trên nhận xét trong `Pasted text(20261023-010540).txt`. Giữ chủ đề task-aware bimanual pre-grasp acquisition, cấu trúc I–VI và hai đóng góp chính. Bản PDF là **bản làm việc có dấu chờ bổ sung**, không phải bản đã hoàn thành toàn bộ thực nghiệm.

- `main.tex`: toàn bộ nội dung tiếng Anh đã sửa, có thể nhập vào Prism.
- `SAS_Revised_Annotated.pdf`: bản biên dịch để đọc và kiểm tra.
- Các dấu **[ADD M00]…[ADD M06]**, **[ADD E01]…[ADD E06]** được in đỏ ngay trong PDF. `M` là thông tin phương pháp/triển khai; `E` là protocol, đo lường hoặc kết quả.
- `figures/r001_recovery.pdf`: figure vector được vẽ từ CSV đã ghép đúng source time; không phải hình mô phỏng.
- `data/physical_counts_corrected.csv`: bảng đếm mới nhất mà bạn xác nhận trong cuộc trò chuyện, thay cho các bản aggregate cũ.
- `data/computed_physical_metrics.csv`, `data/computed_summary.json`: toàn bộ tỷ lệ và phép tính có thể tái tạo.
- `analyze_and_plot.py`: chạy lại phép tính và figure, không điều khiển robot.

Mỗi dấu đỏ cần được thay bằng mô tả/kết quả thật. Không chỉ xóa dấu rồi giữ một câu khẳng định chưa được xác nhận. Với thành phần không có trong hệ thống đã chạy, sửa phương pháp cho đúng hoặc xác định nó là phần đề xuất/offline.

## 1. Abstract: tập trung vào quyết định và kết quả chính

Đã viết lại theo bốn bước: bài toán → cơ chế → kết quả → cách diễn giải. Giữ số B4 90/101, B3 82/94 và B0 115/120; bỏ việc liệt kê năm tỷ lệ ở Abstract. Chi tiết false reacquisition 81,22 mm/179,44° được chuyển về Results để một pilot không lấn át câu chuyện chính.

Không dùng lời khẳng định B4 có completion cao nhất. Abstract cũng không coi Hoeffding là một phát minh mới. Mô hình pose và predictor hỗ trợ hai cơ chế chính; chưa đưa thành hai contribution riêng.

## 2. Introduction: giải thích vì sao B4 cần tồn tại

Đã thêm tình huống hình học: viewpoint nhiều thông tin có thể bất lợi cho reachability/clearance của một tay; viewpoint ít giảm uncertainty hơn có thể vẫn hỗ trợ quỹ đạo hai tay tốt hơn. Đã ghi rõ đây là tình huống dùng để đặt vấn đề, không phải trial đã quan sát.

Câu hỏi nghiên cứu xoay quanh lựa chọn execute / acquire / stop khi cùng một chuyển động thân thay đổi cả góc nhìn và hình học thao tác. Hai contribution được giữ: đánh giá common synchronized trajectory dưới pose hypotheses; chọn sensing theo downstream decision cost. Kết quả robot được dùng để characterize phương pháp, không tự biến thành bằng chứng B4 thắng toàn bộ baseline.

## 3. Related Work: thêm đúng hai đối chiếu gần

Đã thêm và kiểm tra nguồn gốc hai reference:

1. Naik et al., *Robotic task success evaluation under multi-modal non-parametric object pose uncertainty*, Industrial Robot 52(5), 651–662, 2025, DOI 10.1108/IR-10-2024-0467. Công trình đã kết hợp acceptable error space và multimodal pose uncertainty để đánh giá task success. Vì vậy, kỳ vọng của feasibility dưới pose distribution không được kể như ý tưởng mới hoàn toàn.
   - https://doi.org/10.1108/IR-10-2024-0467
   - https://portal.findresearcher.sdu.dk/en/publications/robotic-task-success-evaluation-under-multi-modal-non-parametric-/
2. Wang et al., *Observe Then Act: Asynchronous Active Vision-Action Model for Robotic Manipulation*, IEEE RA-L 10(4), 3422–3429, 2025, DOI 10.1109/LRA.2025.3541334. Đã đối chiếu bản tác giả trên arXiv: viewpoint policy cho camera bên thứ ba được nối với manipulation policy, đánh giá trên RLBench.
   - https://doi.org/10.1109/LRA.2025.3541334
   - https://arxiv.org/html/2409.14891v3

Không khẳng định mọi nghiên cứu trước chỉ kiểm tra endpoint độc lập. Đối chiếu được giới hạn vào formulation của bài. Các bibliography cũ được kế thừa; lần sửa này không thay thế một cuộc kiểm tra toàn bộ metadata/DOI của mọi reference.

Đã bỏ đoạn conformal prediction mang tính tùy chọn và reference đi kèm khỏi bản chính, vì bản hiện tại không cho biết cơ chế đó đã triển khai ở đâu. Điều này **không quyết định thay team mô hình uncertainty**: nếu phiên bản thực thi là conformal thay vì mixture, M02 yêu cầu sửa lại biểu diễn cho đúng và khôi phục citation phù hợp.

## 4. Proposed Method: những thay đổi kỹ thuật cụ thể

### III-A — Descriptor và pose model

Đã bổ sung định nghĩa có căn cứ trong mã nguồn được cung cấp:

- `s_mask`: IoU giữa detector mask đã được chuẩn bị và projected CAD mask, có xử lý union rỗng trả 0.
- `r_depth`: tỷ lệ pixel depth hữu hạn và dương trong vùng CAD chiếu lên ảnh; đây là depth availability, không phải rendered-depth agreement.
- Đã giải thích yêu cầu motion compensation: pose liên tiếp phải được chuyển về cùng frame ở source time. Camera-frame pose speed trong snapshot cũ không tự trở thành world-consistency residual khi thân robot di chuyển.

Giữ conditional mixture như formulation và đánh dấu toàn bộ cấu hình học còn thiếu. Không tự điền số component, kiến trúc mạng hoặc train/test split.

### III-B — Quỹ đạo chung và constraints

- Làm rõ một candidate có cả stance, synchronized joint path và duration.
- Joint velocity/acceleration limits được viết dạng **componentwise vector inequalities**; dùng đạo hàm theo biến đường đi u và chia cho duration phù hợp. Bản cũ dùng norm/scalar chưa rõ giới hạn riêng từng khớp.
- Endpoint error được định nghĩa bằng sai lệch FK tới hand target; orientation dùng geodesic angle và identity-only task symmetry.
- Shared torso, nếu có, phải là biến dùng chung trong một cấu hình.
- Phân biệt điều kiện continuous-path lý tưởng và kiểm tra waypoint triển khai. Không tuyên bố continuous collision safety nếu chỉ có sampling rời rạc chưa có bound.
- Giữ điểm cốt lõi: mỗi pose hypothesis dùng **cùng một trajectory**, không tối ưu lại một trajectory khác cho từng “true pose” giả định.

### III-C — Acquisition

- Định nghĩa rõ interface `z=(v, ΔT, h', x')` và cách tạo future pose estimate/belief. Đây là đặc tả toán học được làm rõ; M04 yêu cầu xác nhận đúng với predictor thực tế.
- Xử lý rõ observation unavailable bằng recovery/stop cost trong terminal cost mở rộng, tránh để trạng thái này mất khỏi kỳ vọng.
- Nêu điều kiện chọn acquisition: expected benefit phải bù acquisition cost, đồng thời so với execute và stop.
- Không chuyển sang multi-step POMDP hoặc thêm mạng mới.
- B3 được đánh dấu M05 vì hiện chưa có scoring equation thực tế. Không tự chọn entropy, variance hay mixture volume rồi kể là baseline đã chạy.

### III-D — Readiness

- Dùng chỉ số sự kiện `r=1,2,…` cho phân bổ confidence, thay vì dùng `t` vừa là physical time vừa là số thứ tự sự kiện.
- Làm rõ validation samples độc lập với candidate construction; candidates không cần độc lập với nhau.
- Nêu K phải được cố định trước khi nhìn validation outcomes, nếu không cần sequential bound phù hợp.
- Lower bound được chặn dưới ở 0; vẫn chỉ là model-based feasibility.
- Confidence qua nhiều lần validation được diễn giải có điều kiện theo history; không biến thành bảo đảm thành công vật lý.
- Để trống M, K, alpha, delta, settling/confirmation thresholds thực chạy.

Lưu ý hữu ích khi lấy cấu hình: ngay cả khi tất cả validation samples đều feasible, cần `K >= log(M/delta_r)/(2*alpha^2)` để lower bound có thể đạt `1-alpha`. Đây là kiểm tra tính khả thi của cấu hình, không phải một số đo mới.

## 5. Experimental Setup: protocol và phép đo

Giữ đầy đủ robot, camera, độ phân giải, kích thước hộp, AprilTag, source-time pairing và symmetry. Chuyển CAL02/03/05 về đoạn timing/calibration ngắn ở Results.

Ngưỡng 200 ms / 100 ms, 30 mm / 10° / 1 s, 2 views / 10 s / 0,30 m và timeout đều đã có trong pilot-v1 nên được điền, nhưng ghi rõ phải xác định phiên bản áp dụng cho 524 lượt vật lý. Không dùng các con số này để suy ra measured compliance.

Các metric outcome được rút thành định nghĩa số đếm và hai tỷ lệ chính. Authorization, attempt và post-authorization non-completion vẫn được định nghĩa đầy đủ bằng văn bản. Bỏ công thức coverage chưa có kết quả khỏi phần Experimental Setup chính; yêu cầu đo coverage vẫn hiện ở E06.

Completion hiện được mô tả đúng theo visual criterion trong hồ sơ. Nếu team đã đo endpoint định lượng, cung cấp dữ liệu ở E03 để thay câu tương ứng; bản sửa không tự hạ hay nâng tiêu chí sau khi nhìn tỷ lệ.

## 6. Results: đã điền gì và tính lại gì?

### 6.1. Bảng đếm chính xác

| Method | N | Authorized | Attempted | Completed | Completion/N | Completion/attempted | Post-auth. non-completion |
|---|---:|---:|---:|---:|---:|---:|---:|
| B0 |120|117|115|115|95,83%|100,00%|2/117 = 1,71%|
| B1 |110|102|102|95|86,36%|93,14%|7/102 = 6,86%|
| B2 |99|97|94|89|89,90%|94,68%|8/97 = 8,25%|
| B3 |94|90|86|82|87,23%|95,35%|8/90 = 8,89%|
| B4 |101|97|94|90|89,11%|95,74%|7/97 = 7,22%|

Tổng: N=524, authorized=503, attempted=491, completed=471. Tổng không được coi là một treatment group riêng hay một thí nghiệm mới.

### 6.2. Phân rã theo giai đoạn

| Method | Chưa authorized | Authorized nhưng chưa attempted | Attempted nhưng chưa completed | Completed |
|---|---:|---:|---:|---:|
| B0 |3|2|0|115|
| B1 |8|0|7|95|
| B2 |2|3|5|89|
| B3 |4|4|4|82|
| B4 |4|3|4|90|

Mỗi hàng cộng đúng N. B3 và B4 có cùng 4 unsuccessful attempts, nhưng khác denominators và số pre-initiation attrition. Đây là phân tích mới từ dữ liệu đã có, không cần thêm thí nghiệm. Nó không xác định lỗi perception/controller hay chứng minh một policy thận trọng hơn.

### 6.3. Thống kê

Đã tính lại Fisher hai phía trên `[[90,11],[82,12]]`: odds ratio≈1,1973, p=0,8247762. Bản chính làm tròn p=0,825 và ghi rõ chỉ là exploratory calculation nếu trials và groups độc lập. Chưa xác nhận các giả định đó từ aggregate; khi có session/matched-pair records cần dùng thiết kế phân tích tương ứng. p cao không chứng minh tương đương hay không có tác động.

Chênh lệch B4−B3 tính trên tỷ số chưa làm tròn là +1,874868… điểm phần trăm → +1,87; B4−B2 = −0,79; B4−B0 = −6,72.

### 6.4. Pilot và figure

Đã giữ toàn bộ giá trị Table II của S006, ref_check_003, R001, R002. **Sửa lỗi subset R001:** 27 pose có mean translation 81,22 mm; subset 26 pose với latest preceding status valid là 81,18 mm. Bản đầu gán 81,22 cho cả hai nhóm.

Figure R001 được dựng lại từ source-time pairs và status timeline: top panel dùng status-record time, hai panel error dùng RGB source time, cùng một clock origin. Chỉ vẽ điểm có reference, không nối qua mất reference; operator markers chỉ là phase annotations. Figure này minh họa false reacquisition, **không đánh giá hiệu quả guard của B4**.

Đã giữ số đo stationary temporal variation 0,193/0,367 mm và 0,094/0,136°; timing S006/R002/ref_check_003; CAL05 và repeat. Không cần thêm một bảng riêng cho mỗi recording.

### 6.5. Acquisition-cost table

Đã tạo một bảng nhỏ cho B3–B4, điền completion đã có và đánh dấu E04 cho time, views, travel, realized cost. Không dùng 10 s hoặc 0,30 m của budget làm số đo thực tế. Nếu không lưu cost weights trước trial, không được tạo realized cost hậu nghiệm rồi trình bày như metric đã định trước; có thể báo các thành phần đo trực tiếp và nêu phạm vi phân tích.

## 7. Discussion và Conclusion

Discussion được chia theo ba ý: diễn giải kết quả thực; điều kiện giả thuyết mà task awareness có thể có ích; giới hạn đo lường/model. Không giải thích B0 tốt hơn bằng lý do chưa kiểm chứng. Không dùng offline replay để suy ra physical outcome của action chưa được thực hiện.

Conclusion ngắn hơn, không lặp toàn bộ năm tỷ lệ. Nêu rõ B4 nhỉnh hơn B3 trong quan sát hiện tại, còn B0 tốt nhất và B2 vẫn nhỉnh hơn B4. Giữ kết luận về tracker-validity/task-readiness ở đúng phạm vi pilot.

Đã bỏ lời cảm ơn riêng một đồng tác giả trong Acknowledgment, giữ lời ghi nhận hỗ trợ của HCMUT. Bỏ tiền tố template “1st/2nd/3rd” trước tên nhưng giữ tác giả, email và equal-contribution/corresponding footnotes.

## 8. Danh sách dấu cần bổ sung

| Dấu | Vị trí | Cần gửi/điền | Có cần chạy thêm robot ngay không? |
|---|---|---|---|
| M00 | Đầu III | Commit/config của 524 trials; mapping module deployed/offline/proposed | Ưu tiên tìm code/config trước |
| M01 | III-A | Depth residual, temporal compensation/window, normalization, missing features | Thường lấy từ code |
| M02 | III-A | Uncertainty representation thực tế; J/Cj/estimator/loss nếu mixture; reference và split | Code/model và training manifest; chưa có thì cần triển khai/đánh giá |
| M03 | III-B | Solver, shared joints, palm frames, trajectory generator, limits, clearance checking | Code/URDF/config; thử nghiệm xác nhận nếu chưa có |
| M04 | III-C | Motion primitives, predictor và paired before/after data, output mapping | Code + action records |
| M05 | III-C, Table I | B3 objective thật; B4 costs, L, planning threshold; shared budgets/components | Code/config trước; không tự chọn baseline mới |
| M06 | III-D | M/K/alpha/delta, sample independence, settling/confirmation và runtime | Config + validation logs |
| E01 | IV-A | Dates/sessions, deployed extrinsic, hands/robot/controller/hardware | Hồ sơ thí nghiệm và cấu hình |
| E02 | IV-B | Condition counts, trial protocol, reset/order/exclusions; budget version | Trial sheet/logs |
| E03 | IV-C | Cách chấm completion, video/observer, intervention; session IDs; endpoint nếu đã đo | Hồ sơ trước; đo bổ sung nếu muốn claim định lượng |
| E04 | V-C, Table IV | Acquisition time/views/travel/cost; prediction quality; actual decision examples | Phân tích action logs; thiếu log thì thí nghiệm mới có kiểm soát |
| E05 | V-D | Command-time age, decision runtime, worker timestamp audit | Phân tích timing log hoặc đo trực tiếp |
| E06 | V-E | Held-out coverage/region size, calibration split, feasibility versus outcome | Phân tích model + held-out data; thiếu thì thu thêm |

Không bắt buộc mọi ô đều dẫn đến thí nghiệm mới: M00–M06 phần lớn là thông tin implementation cần lấy đúng phiên bản; E04/E05 có thể tính lại nếu log đã lưu.

## 9. Những xung đột cần giải quyết trước khi khóa bản

`METHOD_SPEC.md` trong gói cũ mô tả split-conformal health bounds, bốn core methods và task-value-per-cost acquisition. Bản thảo mô tả conditional mixture, B3 uncertainty reduction và expected terminal decision cost. `B0_B4_PREFLIGHT_2026-10-21.md` là snapshot preflight cũ, không phải log 524 trials mới. Hai hồ sơ này không đủ để suy ra cấu hình của kết quả mới.

Bản sửa **giữ bảng thí nghiệm vật lý bạn đã xác nhận**. Việc cần bổ sung là commit/config chứng minh đoạn Method đang mô tả đúng phiên bản tạo ra bảng đó, không phải phủ nhận các lượt thí nghiệm.

Không tự copy solver/transform trong code cũ vào bài như cấu hình đã dùng ở 524 trials. Không biến conformal set thành probability distribution nếu chưa định nghĩa phép lấy mẫu và cơ sở xác suất.

## 10. Nguồn đã dùng để điền

- Bản LaTeX gốc `Pasted text(10).txt` và bản nhận xét mới.
- Bảng 5 hàng corrected counts do bạn gửi: B0 120/117/115/115; B1 110/102/102/95; B2 99/97/94/89; B3 94/90/86/82; B4 101/97/94/90.
- `paper_evidence_g1_2026-10-20/source_time_reanalysis/`: R001 CSV/JSON, status timing và subset correction.
- `pilot_verification_S006_R002_2026-10-20` và `report_evidence_g1_2026-10-21`: S006/R002/ref_check_003, temporal variation, latency và CAL05.
- Snapshot `foundationpose_dds.py`: binary_mask_iou, prepare_yoloe_mask, projected_pose_health. Định nghĩa này cần xác nhận lại cho revision của main trials (M01).
- `OUTCOME_LOCK.yaml`: các giá trị protocol; không dùng như outcome đo thực tế.
- Nguồn chính thức của hai reference mới ở mục 3.

## 11. Dùng trong Prism và tái tạo

Giải nén toàn bộ package, đặt `main.tex` làm main document và giữ thư mục `figures/`. `IEEEtran.cls` là class nguyên gốc tải từ CTAN, không sửa font hay margins. Có thể biên dịch `latexmk -pdf main.tex`.

Để cập nhật kết quả, sửa đúng `data/physical_counts_corrected.csv` từ trial records rồi chạy `python analyze_and_plot.py`; script chỉ tính toán và vẽ hình. Việc sửa các con số trong manuscript phải giữ đúng các mẫu số đã định nghĩa.

Trong Prism có thể dùng yêu cầu: “Use main.tex as the working manuscript. Preserve all measured results and visible ADD identifiers. Replace each ADD block only with the corresponding verified implementation detail or measurement that I provide. Do not invent values or turn protocol settings into measured outcomes. Keep the IEEE layout and check all denominator-dependent rates after any data update.”

Bản này là nền cho lần điền dữ liệu tiếp theo. Những đoạn có [ADD] được thiết kế để thay bằng nội dung khoa học cụ thể, không giữ như lời hướng dẫn trong bản nộp.
