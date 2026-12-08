# SLAM vendor, localization, odometry và TF

> Cập nhật 2026-12-08 · MAP-02 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · E09 recovery lịch sử

**English technical abstract.** Vendor SLAM odometry is reconciled with local odometry by a ROS 2 adapter to produce map-frame localization for Nav2 and dashboard rendering.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

SLAM cấp map/relocation odometry từ robot. Map server/Nav2 và dashboard cần pose trong cùng map frame để hiển thị và gửi goal. Thuật toán nội bộ của vendor SOURCE CODE NOT FOUND.

## 2. Cơ sở lý thuyết

Odometry local liên tục nhưng có drift. Localization trong `map` có thể hiệu chỉnh toàn cục. Tích T(map,odom) = T(map,base) × inv(T(odom,base)) tại thời điểm phù hợp giữ nhất quán hai hệ.

## 3. Kiến trúc và luồng dữ liệu

Odometry local tiếp sức body TF và adapter. Adapter dùng timestamps của vendor SLAM, ghép mẫu local và phát map→odom. Body TF cung cấp odom→base/body và transform lắp LiDAR. Viewer dùng pose, map, plan cùng frame.

## 4. Hiện thực trong mã nguồn

`g1_localization_adapter` kiểm tra clock pairing, tuổi và jump. `g1_body_tf` lấy local pose hợp lệ và đưa ra các biến đổi body/LiDAR. `navigation_api.py` có map save/load, status và reset/recovery qua bridge. `nav2_map_coords.py` đổi cell/world theo resolution và origin.

## 5. Giao diện và hợp đồng dữ liệu

| Interface | Kiểu | Nguồn/đích |
| --- | --- | --- |
| `/dog_odom` | Odometry | Local source → body/adapter |
| `/unitree/slam_mapping/odom`, `/unitree/slam_relocation/odom` | Odometry | SLAM vendor → adapter |
| `/odom` | Odometry | Adapter → Nav2 |
| `/api/navigation/maps/save`, `/api/navigation/maps/load` | REST POST | Operator và bridge, có tác động trạng thái |

## 6. Cấu hình

| Parameter | Giá trị YAML | Đơn vị/ảnh hưởng |
| --- | --- | --- |
| `maximum_pairing_skew_s` | 0,20 | s |
| `maximum_translation_jump_m` | 0,25 | m |
| `maximum_yaw_jump_rad` | 0,35 | rad |
| `localization_timeout_s` | 3,0 | s |
| `lidar_z`, `tracking_z` | 0,47618 | m, transform cấu hình cần đối chiếu cơ khí |

## 7. Cài đặt và thực thi

Xem hướng dẫn workspace để khôi phục map theo profile. Tách backup map khỏi thao tác chọn pose/định vị. Không khởi chạy, gọi map mutator hoặc reset trong audit.

## 8. Luồng vận hành

Thu cloud và odometry → tạo/lưu map tại mốc đã đặt → load đúng tài sản → xác nhận map frame/TF còn tươi → sử dụng cho goal. Sai pose hoặc mất TF thì giữ trạng thái chẩn đoán.

## 9. Kiểm thử và kiểm chứng

E09 ghi trường hợp phục hồi SLAM. Audit chưa đo TF live hoặc accuracy định vị. Giả thuyết góc đầu ảnh hưởng extrinsic được đặt kiểm tra bởi transform cấu hình cố định theo lắp đặt.

## 10. Xử lý sự cố

| Triệu chứng | Đối chiếu | Hướng xử lý |
| --- | --- | --- |
| Robot lệch trên map | frame/origin/yaw, freshness và clock | Không dùng pose khác frame để ra goal |
| TF lệch khi đổi góc đầu | Transform cố định, joint pose thực tế | Đo lại đa góc do giám sát phê duyệt |

## 11. Hạn chế và phát triển

Cần đo sai số định vị trên mốc survey, so sánh lặp lại theo tư thế đầu và egress khi che LiDAR. Không gọi pipeline Fast-LIO, Point-LIO hay thuật toán cụ thể khi không có evidence.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Mô-đun định vị sử dụng odometry cục bộ và pose SLAM vendor để cung cấp phép biến đổi giữa hệ bản đồ và hệ robot. Bộ kiểm tra skew và bước nhảy giúp xác định những estimate chưa phù hợp cho mục tiêu điều hướng. Độ chính xác định vị theo mốc khảo sát còn cần đo.

## Walkthrough V2 của localization acceptance

`on_local_odom` thu cặp timestamp và planar pose local vào bộ đệm. `on_slam_odom` kiểm đúng parent/child, clock ổn định và buffer sẵn trước khi chọn mẫu gần nhất theo stamp. Lỗi frame, skew vượt ngưỡng hoặc bad geometry không sinh correction mới. Tracking pose của SLAM được đổi qua mount LiDAR trước tính correction. Trên SE(2), dùng $T_{MO}=T_{MB}T_{OB}^{-1}$ với chung mốc thời gian. Độ lệch đồng hồ làm hai vế mô tả hai body pose khác nhau khi đang bước.

Khác biệt translation/yaw so với correction trước đưa candidate vào nhánh jump. Candidate phải duy trì đủ lâu theo steady clock và các mẫu kế tiếp phải còn cùng vùng. Nếu candidate bất đồng, thời điểm bắt đầu xác nhận đổi. Khi đủ cửa sổ, node nhận baseline mới, phát TF nếu enabled và cập nhật health. Một sample outlier vẫn bị từ chối. Cơ chế này xử lý tình huống có thể giữ baseline cũ mãi sau relocalization, được mô tả trong code. Không suy rằng mọi discontinuity là relocalization thật. [Callback và chống nhảy](../../unitreeg1_ws/src/g1_nav_safety/src/localization_adapter_node.cpp#L257).

| Tham số | Default source | Snapshot YAML | Runtime effective | Ảnh hưởng |
| --- | --- | --- | --- | --- |
| maximum_pairing_skew_s | 0,05 s | 0,20 s | UNKNOWN | Giá trị lớn tăng cửa sổ mismatch khi robot chuyển động |
| required_jump_confirm_s | 0,5 s | Không khai báo trong safety.yaml | UNKNOWN | Chống outlier theo thời gian, trì hoãn nhận relocalization |
| maximum_translation_jump_m | Xem declare trong node | 0,25 m | UNKNOWN | Phân loại delta giữa correction |
| maximum_yaw_jump_rad | Xem declare trong node | 0,35 rad | UNKNOWN | Chặn correction bất thường theo yaw |

Kiểm map tiếp nhận bằng pose khảo sát độc lập và schema stamp. Sau một relocalization, map→odom có thể đổi trong khi vật cản đã đánh dấu trước đó chưa được chiếu lại. Chỉ xem Nav2 READY khi TF, costmap, action/lifecycle và frame của goal đều có bằng chứng tương ứng. E09 ghi recovery ở tầng SLAM, trong khi lần dry-run E05 còn thiếu action/costmap/lifecycle Nav. Đó là hai mức readiness khác nhau. [Sơ đồ TF](../assets/diagrams/README.md#5-tf-theo-cấu-hình) · [Failure database](../16_testing_validation/FAILURE_CASE_DATABASE.md).

## 13. Tham chiếu và truy xuất

- [`unitreeg1_ws/src/g1_nav_safety/src/body_tf_node.cpp`](../../unitreeg1_ws/src/g1_nav_safety/src/body_tf_node.cpp)
- [`unitreeg1_ws/src/g1_nav_safety/src/localization_adapter_node.cpp`](../../unitreeg1_ws/src/g1_nav_safety/src/localization_adapter_node.cpp)
- [`unitreeg1_ws/src/g1_nav_bringup/config/safety.yaml`](../../unitreeg1_ws/src/g1_nav_bringup/config/safety.yaml)
- [`web_dashboard/backend/api/navigation_api.py`](../../web_dashboard/backend/api/navigation_api.py)
- [`web_dashboard/backend/drivers/nav2_map_coords.py`](../../web_dashboard/backend/drivers/nav2_map_coords.py)
- [`g1_paper_experiments/experiment_data_g1_2026-10-23/SLAM_RECOVERY_2026-10-23.md`](../../g1_paper_experiments/experiment_data_g1_2026-10-23/SLAM_RECOVERY_2026-10-23.md)
