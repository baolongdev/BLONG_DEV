# AprilTag — gắn marker lên vật thể

Module phát hiện **AprilTag** và map mỗi ID sang một vật thể trong workspace G1.

## Mapping mặc định

| Tag ID | Object (`name`) | Tiếng Việt   | Kind      |
|--------|-----------------|--------------|-----------|
| **0**  | `carton_box`    | Thùng carton | object    |
| **1**  | `table_1`       | Bàn 1        | surface   |
| **2**  | `table_2`       | Bàn 2        | surface   |
| **3**  | `ground`        | Mặt đất      | reference |

Cấu hình: [`config/markers.yaml`](./config/markers.yaml)  
Family mặc định: **tag36h11** · kích thước tag mặc định: **0.08 m** (đo lại cạnh in thật).

## Học AprilTag (bắt đầu từ đây)

> AprilTag là **marker in giấy** cho robot (không phải Apple AirTag).

Lộ trình 3 bài trong [`examples/`](./examples/) + lý thuyết [`docs/HOC_APRILTAG.md`](./docs/HOC_APRILTAG.md):

```bash
cd apriltag
pip install -r requirements.txt

python examples/01_hello_apriltag.py    # pipeline giả lập → output/hello_apriltag.jpg
python examples/02_pose_explained.py    # corners + solvePnP + tag_size
python examples/03_live_camera.py --device 4   # D435i RGB realtime
```

| Bài | Nội dung |
|-----|----------|
| 01 | Sinh tag → detect ID/corners → pose → vẽ |
| 02 | `solvePnP`, `tvec`, sai số khi `tag_size_m` sai |
| 03 | Camera live (Orin: RGB = index **4**) |

## Cấu trúc

```
apriltag/
├── config/markers.yaml     # ID → object
├── apriltag/
│   ├── markers.py          # MarkerRegistry
│   ├── detector.py         # AprilTagDetector
│   └── pose.py             # solvePnP helpers
├── examples/               # code học từng bước
│   ├── 01_hello_apriltag.py
│   ├── 02_pose_explained.py
│   └── 03_live_camera.py
├── docs/
│   ├── HOC_APRILTAG.md     # giáo trình ngắn
│   └── MARKERS.md
├── scripts/
│   ├── list_markers.py
│   └── detect_live.py      # webcam realtime
├── requirements.txt
└── README.md
```

## Cài đặt

```bash
cd apriltag
pip install -r requirements.txt
```

> Cần `opencv-contrib-python` (có `cv2.aruco` + AprilTag dictionaries).  
> Nếu đã cài `opencv-python` thuần, gỡ rồi cài contrib để tránh conflict.

## Dùng nhanh

### Liệt kê marker

```bash
python scripts/list_markers.py
python scripts/list_markers.py --json
```

### Detect realtime (camera)

```bash
python scripts/detect_live.py --device 0
# D435i / V4L2 index khác:
python scripts/detect_live.py --device 4 --width 640 --height 480
```

Phím: `q` thoát · `s` lưu frame annotated.

### Trong code Python

```python
import cv2
from apriltag import AprilTagDetector, load_registry

registry = load_registry()  # đọc config/markers.yaml
detector = AprilTagDetector(registry=registry)

frame = cv2.imread("scene.jpg")
for d in detector.detect(frame):
    print(d.tag_id, d.label_vi, d.marker.name, d.distance_m)

# Index theo tên object
objs = detector.detect_objects(frame)
if "carton_box" in objs:
    print("Thùng carton @", objs["carton_box"].tvec)

annotated = detector.draw(frame, detector.detect(frame))
```

### Lấy object theo ID

```python
from apriltag import load_registry

reg = load_registry()
print(reg.object_name(0))   # "Thùng carton"
print(reg.get(1).name)      # "table_1"
print(reg.known_ids())      # [0, 1, 2, 3]
```

## Ảnh in sẵn

Thư mục [`print/`](./print/) đã có PNG để in:

| File | Nội dung |
|------|----------|
| `apriltag_id0_carton_box.png` | Tag ID 0 — Thùng carton |
| `apriltag_id1_table_1.png` | Tag ID 1 — Bàn 1 |
| `apriltag_id2_table_2.png` | Tag ID 2 — Bàn 2 |
| `apriltag_id3_ground.png` | Tag ID 3 — Mặt đất |
| `apriltag_all_A4_print.png` | **1 trang A4** đủ 4 tag (~80 mm) |
| `*_print.png` | Tag + nhãn chữ (dễ phân biệt khi cắt) |
| `HUONG_DAN_IN.txt` | Hướng dẫn in |

Tạo lại ảnh:

```bash
python scripts/generate_print_tags.py
python scripts/generate_print_tags.py --tag-mm 80 --dpi 300
```

**In:** giấy trắng, scale **100% / Actual size** (không *fit to page*). Đo cạnh vuông đen ngoài ≈ **80 mm**.

## Gắn marker thực tế

1. In file trong `print/` (khuyến nghị `apriltag_all_A4_print.png` hoặc từng `apriltag_idN_*.png`).
2. Dán:
   - **ID 0** lên thùng carton (mặt phẳng, nhìn thấy từ camera robot)
   - **ID 1** lên Bàn 1
   - **ID 2** lên Bàn 2
   - **ID 3** lên mặt đất (mốc reference)
3. Đo cạnh tag thật → sửa `tag_size_m` để pose/khoảng cách chính xác.
4. (Tuỳ chọn) Calibrate camera → truyền `camera_matrix` / `dist_coeffs` vào `AprilTagDetector`.

## Ghi chú pose

- Pose dùng `cv2.solvePnP` (IPPE square); `tvec` là vị trí **tâm tag** trong camera frame (mét).
- Khi chưa calibrate, detector dùng camera matrix xấp xỉ từ FOV — đủ demo, không đủ precision pick-and-place.

## Mở rộng

Thêm marker mới trong `config/markers.yaml`:

```yaml
  4:
    name: "shelf_a"
    label_vi: "Kệ A"
    label_en: "Shelf A"
    kind: surface
    color: [255, 0, 255]
    tag_size_m: 0.08
```
