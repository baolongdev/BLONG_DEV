# Bàn giao dự án Unitree G1

Đọc [tóm tắt chức năng và công nghệ](TOM_TAT_CHUC_NANG_G1.md) trước để nắm hệ thống, các luồng thao tác trên robot và tình trạng kiểm chứng. Dùng các tài liệu dưới đây để đi vào từng mô-đun.

| Thành phần | Tài liệu bắt đầu |
| --- | --- |
| Web Dashboard, điều khiển, kịch bản và Xiaozhi | [README](web_dashboard/README.md) · [Tài liệu dashboard](web_dashboard/docs/) |
| ROS 2, Nav2, RGB-D và căn chỉnh thùng | [README workspace ROS 2](unitreeg1_ws/README.md) · [Tài liệu ROS 2](unitreeg1_ws/docs/) |
| Điều khiển cánh tay | [README](arm_ctrl/README.md) · [Hướng dẫn và kiến trúc](arm_ctrl/docs/README.md) |
| Điều khiển bàn tay Inspire | [README](hand_ctrl/README.md) · [Hướng dẫn](hand_ctrl/docs/) |
| Công cụ camera và marker | [Camera IP](ip-camera-viewer/) · [AprilTag](apriltag/) · [Image Marker](image-marker/) |
| Phương pháp, dữ liệu và kết quả thực nghiệm | [README thí nghiệm](g1_paper_experiments/README.md) · [Hướng dẫn sửa báo cáo](REVISION_GUIDE_VI.md) |

## Dữ liệu tải kèm

[Bản phát hành dữ liệu thực nghiệm](https://github.com/baolongdev/BLONG_DEV/releases/tag/handoff-data-2026-12-03) chứa rosbag, hai gói xuất dung lượng lớn và bản ghi âm thử nghiệm. [Danh sách tệp](DU_LIEU_BAN_GIAO.txt) ghi vị trí gốc của từng tệp.

Tải tất cả các phần `g1-handoff-data.tar.zst.part-*` và `SHA256SUMS` vào cùng thư mục. Với `zstd` và `tar` trên Linux, chạy các lệnh sau trong thư mục vừa tải. Đặt biến `repo` trỏ đến bản clone cần khôi phục dữ liệu.

```bash
repo=/duong/dan/toi/BLONG_DEV
sha256sum -c SHA256SUMS &&
  cat g1-handoff-data.tar.zst.part-* | zstd -dc | tar -xf - -C "$repo"
```

Gói `dashboard-runtime.tar.gz` chứa cấu hình giao diện đã lưu, một kịch bản và thư viện âm thanh tại thời điểm bàn giao. Tải thêm `SHA256SUMS-dashboard` để kiểm tra gói. Giải nén trong bản clone mới nếu cần các dữ liệu này.

```bash
sha256sum -c SHA256SUMS-dashboard &&
  tar -xzf dashboard-runtime.tar.gz -C "$repo"
```

Cài dependencies và chạy build theo README của từng mô-đun. Dùng các tệp `.env.example` để tạo cấu hình cho môi trường bàn giao. Thông tin xác thực cần được cấp riêng cho người vận hành.
