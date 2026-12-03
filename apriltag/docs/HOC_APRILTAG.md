# Học AprilTag (từ zero → detect + pose)

> **AprilTag** ≠ Apple AirTag.  
> AprilTag là **mã QR kiểu robot**: hình vuông đen-trắng in trên giấy, camera nhìn vào để biết *ID* và *vị trí 3D*.

---

## 1. AprilTag dùng để làm gì?

| Việc | Ý nghĩa trên robot G1 |
|------|------------------------|
| **ID** | Tag 0 = thùng carton, tag 1 = bàn 1… |
| **Corners** | 4 góc pixel trên ảnh |
| **Pose** | Tag nằm đâu so với camera (mét, góc) |

Luồng xử lý:

```
Camera RGB → ảnh BGR
    → grayscale
    → detectMarkers (OpenCV ArUco AprilTag dict)
    → tag_id + 4 corners
    → solvePnP (cần K + tag_size_m)
    → rvec, tvec  →  khoảng cách, hướng
    → map ID → object (markers.yaml)
```

---

## 2. Thuật ngữ nhanh

| Thuật ngữ | Giải thích |
|-----------|------------|
| **Family** `tag36h11` | Bộ mã. 36h11 phổ biến, nhiều ID, chống nhầm tốt |
| **Tag ID** | Số nguyên in trên marker (0, 1, 2, 3…) |
| **tag_size_m** | Cạnh ngoài hình vuông đen (mét). In 8 cm → `0.08` |
| **Camera matrix K** | Nội tại camera (fx, fy, cx, cy) |
| **rvec / tvec** | Xoay + tịnh tiến tag trong **hệ camera** |
| **T_cam_tag** | Ma trận 4×4: biến đổi điểm từ tag → camera |

Hệ camera OpenCV (xấp xỉ):

- **X** sang phải  
- **Y** xuống dưới  
- **Z** ra phía trước (hướng nhìn)

---

## 3. Cấu trúc code trong repo

```
apriltag/
├── config/markers.yaml     # ID → tên vật thể + màu + size
├── apriltag/
│   ├── detector.py         # AprilTagDetector.detect / .draw
│   ├── markers.py          # MarkerRegistry
│   └── pose.py             # tag_object_points, estimate_pose
├── examples/                 # ← HỌC TẠI ĐÂY
│   ├── 01_hello_apriltag.py
│   ├── 02_pose_explained.py
│   └── 03_live_camera.py
├── print/                    # PNG in sẵn
└── scripts/detect_live.py    # bản “production-ish”
```

### Lộ trình học (chạy lần lượt)

```bash
cd ~/ACLAB_DEV/BLONG_DEV/apriltag
pip install -r requirements.txt   # nếu chưa

# Bài 1: pipeline giả lập (không cần camera)
python examples/01_hello_apriltag.py
# → output/hello_apriltag.jpg

# Bài 2: hiểu solvePnP + tag_size
python examples/02_pose_explained.py

# Bài 3: camera thật (D435i RGB = index 4)
python examples/03_live_camera.py --device 4
```

---

## 4. Mapping marker workspace G1

File [`config/markers.yaml`](../config/markers.yaml):

| ID | Object | Gắn ở đâu |
|----|--------|-----------|
| 0 | Thùng carton | Mặt phẳng thùng |
| 1 | Bàn 1 | Mặt bàn |
| 2 | Bàn 2 | Mặt bàn |
| 3 | Mặt đất | Mốc reference |

In: `print/apriltag_all_A4_print.png` — **scale 100%**, không “fit to page”.  
Đo cạnh → sửa `tag_size_m` nếu không đúng 8 cm.

---

## 5. Camera trên Orin NX (RealSense D435i)

| Node | Loại | Dùng AprilTag? |
|------|------|----------------|
| `/dev/video4` | RGB | **Có** (OpenCV `--device 4`) |
| `/dev/video0` | Depth Z16 | Không (không phải ảnh màu giấy) |
| `/dev/video2` | IR | Kém / không khuyến nghị cho tag in mực |

```bash
python examples/03_live_camera.py --device 4 --width 640 --height 480
```

---

## 6. Dùng trong code của bạn

```python
import cv2
from apriltag import AprilTagDetector, load_registry
from apriltag.pose import default_camera_matrix

registry = load_registry()          # đọc markers.yaml
frame = cv2.imread("scene.jpg")     # hoặc cam.read()
h, w = frame.shape[:2]
K = default_camera_matrix(w, h)     # hoặc load calib

det = AprilTagDetector(registry=registry, camera_matrix=K)
for d in det.detect(frame):
    print(d.tag_id, d.label_vi, d.distance_m)
    # d.tvec  — (3,1) mét, tâm tag trong camera frame
    # d.corners — (4,2) pixel TL,TR,BR,BL

vis = det.draw(frame.copy(), det.detect(frame))
```

Lấy theo tên object:

```python
objs = det.detect_objects(frame)
if "carton_box" in objs:
    print(objs["carton_box"].tvec)
```

---

## 7. Lỗi thường gặp khi học

| Hiện tượng | Nguyên nhân / cách xử |
|------------|------------------------|
| Không thấy tag | Thiếu sáng, tag cong, mờ, quá nhỏ, sai family |
| ID sai / nhảy | In mờ, góc xiên mạnh, glare đèn |
| Distance sai | `tag_size_m` không khớp bản in; K chưa calibrate |
| Mở camera fail | Sai index; D435i RGB = 4 không phải 0 |
| `cv2.aruco` missing | Cần `opencv-contrib-python` |

---

## 8. Bài tập tự làm

1. Đổi `tag_size_m` trong yaml thành `0.16` rồi live — quan sát distance ×2.  
2. Thêm marker ID 4 (kệ) vào `markers.yaml`, generate print, detect.  
3. Lưu 10 frame có tag → tính mean/std `distance_m` khi đứng yên.  
4. (Nâng cao) Calibrate camera chessboard → thay `default_camera_matrix`.

---

## 9. Tài liệu thêm

- OpenCV ArUco / AprilTag: docs OpenCV `cv::aruco`  
- AprilTag gốc (University of Michigan): family & paper  
- Repo: `README.md`, `docs/MARKERS.md`
