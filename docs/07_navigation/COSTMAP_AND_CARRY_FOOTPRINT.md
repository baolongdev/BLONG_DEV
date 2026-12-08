# Costmap, phát hiện vật cản và footprint khi mang thùng

> Cập nhật 2026-12-08 · NAV-02 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · EXPERIMENTAL E06

**English technical abstract.** A payload request updates costmaps and the cloud filter before subsequent navigation, with explicit operator confirmation on unload.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

Global/local costmap biểu diễn khả năng đi qua. Profile tải điều chỉnh bề rộng và vùng obstacle dựa trên footprint mới, phối hợp với lọc cloud.

## 2. Cơ sở lý thuyết

Costmap rời rạc dùng resolution bản đồ. Footprint là polygon hình chiếu, còn inflation biểu diễn vùng chi phí lân cận. Vật cản thật sát thùng và tín hiệu tự phản xạ cần phân biệt bằng hình học theo frame.

## 3. Kiến trúc và luồng dữ liệu

Pose tay có tên `box_grasp_pose` → quản lý goal hiện tại → tay đạt pose lệnh → payload footprint trong hai costmap và cloud filter → refresh → gate cho goal mới.

## 4. Hiện thực trong mã nguồn

`managed_motion` quản lý trạng thái chuyển profile và huỷ goal. API joint có lệnh payload unloaded để quay về robot footprint. Plugin C++ của nhóm cung cấp logic costmap/critic theo cấu hình Nav2. Operator release tay và xác nhận đã bỏ tải là hai sự kiện.

## 5. Giao diện và hợp đồng dữ liệu

| Interface | Contract |
| --- | --- |
| `POST /api/joints/payload/unloaded` | Operator xác nhận đã bỏ thùng |
| `/local_costmap/footprint` | Polygon input filter/costmap |
| Costmap/footprint profiles | Giới hạn geometry, kích thước và đơn vị m theo config |

## 6. Cấu hình

`nav2.yaml` và `footprint_profile.py` định nghĩa profile, inflation và map refresh. Xác nhận geometry tải thực so với profile, giữ vùng an toàn cho người và vật cản.

## 7. Cài đặt và thực thi

Chỉ áp dụng profile đang được nhóm duyệt trong demo có giám sát. Dùng evidence và test logic khi cách ly phần cứng để phân tích gate và refresh.

## 8. Luồng vận hành

Goal đang quản lý phải được dừng trước đổi profile. Chờ settle và dữ liệu mới. Chặn goal nếu đang áp dụng hoặc lỗi. Khi bỏ tải, người vận hành xác nhận rồi cập nhật mới.

## 9. Kiểm thử và kiểm chứng

E06 có test tại chỗ về raster, inflation, lùi và carry, giới hạn theo log từng probe. Bằng chứng grasp/slip sensing và tự mang-đặt trọn chu trình chưa có.

## 10. Xử lý sự cố

| Hiện tượng | Đối chiếu | Biện pháp |
| --- | --- | --- |
| Goal bị chặn sau khi pose tay | trạng thái payload và độ mới costmap | Xem nguyên nhân refresh. Giữ halt |
| Thùng bị xem như obstacle | cloud và polygon trong frame | Đo geometry, giữ vùng tránh vật thật |

## 11. Hạn chế và phát triển

Tải có thể trượt dù trạng thái profile đạt. Cần xác nhận holding độc lập, capture vùng bị che và đánh giá detection khi vật thật sát thùng.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Profile footprint thay đổi theo thao tác mang thùng và đồng bộ ở tầng nguồn điểm cùng costmap. Đây là cơ chế cấu hình hình học dựa trên lệnh và xác nhận operator. Các ghi nhận có giám sát cần được tái lập với đối tượng cản thật trước mở rộng triển khai.

## Kiểm giao dịch đổi profile và biên vật cản

Coi profile như một tập trạng thái từ các thành phần, gồm local costmap, global costmap, self-mask cloud và điều kiện dữ liệu mới. Nếu thao tác thay đổi chỉ một nơi thành công, kết quả phần mềm có thể có footprint không nhất quán. Đối chiếu geometry, tên profile và thời điểm cập nhật từng nguồn. `g1_cloud_filter` có quyền từ chối polygon không hợp lệ và giữ giá trị trước.

Đường căn thùng có `managed_motion.run_alignment` riêng. Wrapper tạm đổi inflation và footprint, gọi driver, rồi cố đưa về profile robot trong `finally`. Nếu restore trả lỗi, code ghi log. Điều đó tạo tình huống kết quả căn thùng và kết quả hoàn nguyên cần được kiểm riêng. Không dùng status goal để xác nhận hoàn nguyên. [Wrapper](../../web_dashboard/backend/drivers/managed_motion.py#L259) · [Consumer polygon](../../unitreeg1_ws/src/g1_nav_safety/src/cloud_filter_node.cpp#L139).

Một bài thử phù hợp cần ba đối chứng trong vùng được phép: tự thân/thùng không có vật cản ngoài, vật thật sát cạnh thùng và một vùng che khuất khó quan sát. So raw cloud, cloud sau lọc, occupancy, plan và clearance thực theo cùng timestamp. Mức áp dụng profile và trạng thái xác nhận đã đặt tải phải được ghi trước khi đánh giá bất kỳ chuyển động mang thùng nào.

## 13. Tham chiếu và truy xuất

- [`web_dashboard/docs/BOX_GRASP_PAYLOAD_AUTOMATION.md`](../../web_dashboard/docs/BOX_GRASP_PAYLOAD_AUTOMATION.md)
- [`web_dashboard/backend/api/joint_control_api.py`](../../web_dashboard/backend/api/joint_control_api.py)
- [`web_dashboard/backend/drivers/managed_motion.py`](../../web_dashboard/backend/drivers/managed_motion.py)
- [`unitreeg1_ws/src/g1_nav_collision/src/plugins.cpp`](../../unitreeg1_ws/src/g1_nav_collision/src/plugins.cpp)
- [`unitreeg1_ws/src/g1_nav_bringup/config/nav2.yaml`](../../unitreeg1_ws/src/g1_nav_bringup/config/nav2.yaml)
- [`unitreeg1_ws/src/g1_nav_tools/scripts/footprint_profile.py`](../../unitreeg1_ws/src/g1_nav_tools/scripts/footprint_profile.py)
