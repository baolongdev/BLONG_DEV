# Thiết lập reference chỉ với D435i onboard và chiếc thùng

## Giới hạn khoa học

AprilTag và FoundationPose sẽ dùng cùng camera D435i nhưng hai thuật toán khác nhau. Vì vậy đây là **fiducial reference / pseudo-ground-truth**, không phải ground truth từ cảm biến độc lập. Nó phù hợp để dựng pipeline, pilot, phát hiện lỗi lớn và đánh giá tương đối. Khi viết claim cuối, phải nêu giới hạn này; không nên gọi là independent-sensor ground truth.

## Vật dụng cần thêm

- Máy in hoặc dịch vụ in A4.
- Thước có vạch mm; thước cặp càng tốt.
- Bìa cứng/phẳng và băng keo hai mặt.
- Tag có sẵn: `../../../apriltag/print/apriltag_id0_carton_box.png` hoặc trang A4 `../../../apriltag/print/apriltag_all_A4_print.png`.

Không dùng tag hiển thị trên điện thoại: kích thước/độ phẳng và phản xạ màn hình làm pose kém ổn định.

## Cách in và gắn

1. In ở `100% / Actual size`, tắt `Fit to page`.
2. Đo cạnh ngoài của hình vuông đen tại ít nhất hai hướng. Ghi trung bình bằng mét vào `tag_size_m`.
3. Dán tag lên bìa phẳng, không nhăn và không cong.
4. Gắn tag ID 0 vào **chính giữa mặt đứng 355 x 145 mm** của thùng.
5. Cạnh tag phải song song với cạnh thùng. Đánh dấu trên thùng: `+X` sang phải, `+Z` lên trên; `+Y` đi vào trong từ mặt có tag.
6. Nếu tâm tag lệch tâm mặt thùng, đo lệch ngang và dọc. Cập nhật translation trong `tag_T_box`; sai số 5 mm ở vị trí dán sẽ trở thành sai số 5 mm của reference.
7. Đo lại ba kích thước thùng. Config hiện giả định `355 x 235 x 145 mm`.

Phép đo ngày 2026-09-25 dùng cạnh tag `130 mm` và hộp `355 x 235 x 145 mm`.
Config giả định tag nằm đúng tâm mặt 355 x 145 mm, nên tâm hộp cách mặt tag `235/2 = 117.5 mm`.

## Chạy reference node — không làm robot chuyển động

```bash
cd /home/unitree/ACLAB_DEV/BLONG_DEV/g1_paper_experiments
source /opt/ros/humble/setup.bash
source /home/unitree/unitreeg1_ws/install/setup.bash
export RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
export ROS_DOMAIN_ID=0
export G1_NAV_DDS_INTERFACE=eth0
export CYCLONEDDS_URI=file:///home/unitree/unitreeg1_ws/src/g1_nav_bringup/config/cyclonedds_robot.xml

python3 experiment_contract_g1_2026-09-25/reference_setup/apriltag_reference_node.py \
  --config experiment_contract_g1_2026-09-25/reference_setup/reference_tag_box_front.yaml
```

Kiểm tra ở terminal khác:

```bash
ros2 topic echo /experiment/reference/status --once
ros2 topic hz /experiment/reference/box_pose
ros2 topic echo /experiment/reference/box_pose --once
```

Mẫu chỉ hợp lệ khi `valid=true`, `reason=OK`, cạnh tag ít nhất 40 px, reprojection error không quá 2 px và tag không sát biên ảnh.

## Bố trí pilot tĩnh đầu tiên

1. G1 đứng yên; không bật arm/locomotion command.
2. Mặt tag hướng gần vuông góc camera, toàn bộ thùng và tag nằm trong ảnh.
3. Bắt đầu ở khoảng 0.7–0.8 m.
4. Thu 20–30 giây đồng thời FoundationPose và AprilTag reference.
5. Lặp ở 0.6, 0.8 và 1.0 m; yaw hộp `-30°, 0°, +30°`.
6. Với che khuất, che phần hộp nhưng giữ toàn bộ tag nhìn thấy. Ghi tỷ lệ che khuất theo mask hoặc ảnh, không chỉ ghi `low/medium/high`.

So sánh ban đầu nên thực hiện trực tiếp trong `camera_color_optical_frame` để không đưa camera-to-body extrinsic provisional vào sai số. Các thử nghiệm sau bước chỉnh thân và palm-target trong body frame vẫn cần hiệu chuẩn camera-to-body hoặc phải công bố đó là một giới hạn.

## Khi nào chưa được dùng mẫu

- Tag bị cong, lóa, mờ chuyển động hoặc che một góc.
- Tag nhỏ hơn 40 px/cạnh hoặc sát biên ảnh.
- Reprojection error vượt 2 px.
- `CameraInfo` và ảnh không cùng frame.
- FoundationPose nhìn nhầm vật hoặc timestamp không ghép được trong 33 ms.
