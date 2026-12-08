# YOLOE và segmentation thùng carton

> Cập nhật 2026-12-08 · PER-02 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · EXPERIMENTAL · E02 pipeline

**English technical abstract.** The worker selects a local fine-tuned detector when present and can fall back to YOLOE. The selected carton mask seeds or validates 6D pose tracking.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

Detector cung cấp ROI/mask thùng cho bước đăng ký hoặc kiểm tra tracking 6D. Profile tên YOLOE của worker vẫn có thể dùng fine-tuned backend theo file model.

## 2. Cơ sở lý thuyết

Detection trả box và class/confidence. Segmentation cung cấp tập pixel vật thể. IoU = |A∩B|/|A∪B| so mask detector với silhouette CAD, phản ánh mức chồng lấp ảnh.

## 3. Kiến trúc và luồng dữ liệu

RGB từ DDS → detector trên device đã cấu hình → mask/bbox/score → chọn carton → FoundationPose registration hoặc watchdog dựa trên kết quả mới.

## 4. Hiện thực trong mã nguồn

`FoundationPoseSupervisor` chọn local export nếu có, nếu thiếu chuyển `yoloe` accurate/prompt-free. `FineTunedYoloRuntime` là nhánh local. `CartonYoloeRuntime` xử lý mô hình và prompt-mode. Theo dõi API worker thay vì dùng tên file test để suy model đang chạy.

## 5. Giao diện và hợp đồng dữ liệu

| Dữ liệu | Contract |
| --- | --- |
| `rt/camera/aligned/color/compressed` | DDS input JPEG của test DDS theo schema ROS 2 |
| `SegmentedObject` | Kết quả detection/segmentation nội bộ |
| Mask + depth + K | Dữ liệu đăng ký. Bbox hỗ trợ chọn vùng |

## 6. Cấu hình

| Parameter | CLI / supervisor | Tác động |
| --- | --- | --- |
| image size | 640 / 640 mặc định | Phù hợp export tĩnh được ghi trong code |
| confidence | 0,25 | Ngưỡng detection, khác độ chính xác |
| YOLO/CAD IoU | 0,25 | Gate/health, không phải pose error |
| prompt mode | prompt-free hoặc text | Profile text dùng danh sách class/prompt cấu hình |

## 7. Cài đặt và thực thi

Chuẩn bị weight hợp lệ theo manifest. Dùng ảnh lịch sử hoặc tool test trong môi trường tách. Không tự tải weight về Jetson vận hành.

## 8. Luồng vận hành

Đọc frame mới → xử lý detector → chấm kết quả → chuyển mask cho registration hoặc revalidation. Khi hết cửa sổ acquire phải xử lý nguyên nhân thiếu mask hoặc chất lượng.

## 9. Kiểm thử và kiểm chứng

E02 ghi median IoU 0,739 và confidence 0,818 trong một capture. E01 quan sát backend detector `finetuned-yolo` qua argv của worker ngày 08/12. Checksum trọng số và detection mAP riêng NOT VERIFIED.

## 10. Xử lý sự cố

| Hiện tượng | Kiểm tra | Khắc phục |
| --- | --- | --- |
| Mất mask khi worker chạy | Nhánh model, input, ánh sáng và threshold | So với recording cùng hình học |
| Export lỗi kích thước | Input 640 và format model | Xác minh revision/ABI trước thay weights |

## 11. Hạn chế và phát triển

Cần manifest băm model và test theo background, chủng loại thùng, tải sáng, che khuất và overlap với vật thật.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Cấu hình tích hợp cho phép một detector để lấy vùng đối tượng và một estimator chuyên biệt cho pose. Mask giúp giới hạn vùng hình học cần đánh giá. IoU lịch sử chỉ định lượng sự thống nhất của hai mask trong cảnh đo.

## Walkthrough V2 về lựa chọn detector và mask

`FoundationPoseSupervisor._worker_command` có hai nhánh. Khi export nội bộ hiện diện, supervisor truyền backend fine-tuned, model path và image size. Khi thiếu export, supervisor chọn YOLOE profile accurate/prompt-free. Worker `load_carton_yoloe` quyết định runtime theo backend. `CartonYoloeRuntime.update` bọc nhịp inference và tạo kết quả trên ảnh vào. `prepare_yoloe_mask` đưa mask về shape depth, giữ vùng depth hữu ích trước registration, còn `binary_mask_iou` và `mask_depth_centroid` phục vụ checks sau đó.

| Biên | Bảo toàn | Rủi ro khi đổi |
| --- | --- | --- |
| RGB DDS → inference | ID/stamp ảnh, BGR/RGB convention theo wrapper, image size theo weight | Đổi 640 với export tĩnh có thể lỗi shape. Không xem tên thuật toán như fingerprint |
| Output model → mask | Thứ tự resize/geometry, class hoặc prompt, score và vùng target | Nhãn sai, mask rỗng, vật bị crop biên |
| Mask → register | Mask đồng kích thước với depth, giữ pixel có z hợp lệ | Detector thấy box nhưng không có depth usable |
| Mask → watchdog | Chỉ so mask thực sự mới với projected CAD | Tính duplicate frame sẽ làm sai streak |

[Nguồn lựa chọn backend](../../unitreeg1_ws/scripts/foundationpose_service.py#L152) · [Mask utilities](../../unitreeg1_ws/scripts/foundationpose_dds.py#L656) · [Detector wrapper](../../unitreeg1_ws/scripts/test_carton_yoloe_dds.py#L275).

Tách hai bài toán đánh giá. Detection/segmentation cần annotation box/mask độc lập trên ảnh. Detector–CAD IoU chỉ là so hai kết quả từ một pipeline, hữu ích để phát hiện mất nhất quán. Reacquire cần đánh giá thời gian đến register hợp lệ trên cùng vật sau thấy lại, kể cả false reacquire vào thùng khác. Không có precision/recall riêng theo checkpoint hiện tại. So nhánh YOLOE và fine-tuned cần đồng nhất input, scene splits, unit ảnh và mức che khuất, rồi ghi model hash cùng output review.

## 13. Tham chiếu và truy xuất

- [`unitreeg1_ws/scripts/test_carton_yoloe_dds.py`](../../unitreeg1_ws/scripts/test_carton_yoloe_dds.py)
- [`unitreeg1_ws/scripts/carton_segmentation_runtime.py`](../../unitreeg1_ws/scripts/carton_segmentation_runtime.py)
- [`unitreeg1_ws/scripts/foundationpose_service.py`](../../unitreeg1_ws/scripts/foundationpose_service.py)
- [`unitreeg1_ws/scripts/foundationpose_dds.py`](../../unitreeg1_ws/scripts/foundationpose_dds.py)
- [Nguồn công khai](https://arxiv.org/abs/2503.07465)
