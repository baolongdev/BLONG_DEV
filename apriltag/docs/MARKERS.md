# AprilTag object map

Mỗi marker gắn cố định lên một vật thể / bề mặt. Detector chỉ cần đọc **ID** là biết đang nhìn gì.

## Bảng chính

| ID | `name`       | Tiếng Việt   | English     | `kind`    | Vai trò |
|----|--------------|--------------|-------------|-----------|---------|
| 0  | `carton_box` | Thùng carton | Carton box  | `object`  | Vật thể manipulation (pick / place / track) |
| 1  | `table_1`    | Bàn 1        | Table 1     | `surface` | Bề mặt đặt / thao tác 1 |
| 2  | `table_2`    | Bàn 2        | Table 2     | `surface` | Bề mặt đặt / thao tác 2 |
| 3  | `ground`     | Mặt đất      | Ground      | `reference` | Mốc không gian / floor plane |

## Kind

- **object** — có thể di chuyển; pose tag ≈ pose vật (nếu dán chắc).
- **surface** — bàn / kệ; dùng làm plane reference cho place.
- **reference** — mốc cố định (đất, tường); hỗ trợ localize / transform.

## Family & kích thước

- Dictionary: **tag36h11** (`DICT_APRILTAG_36h11`)
- `tag_size_m`: cạnh **outer black square** (mét), mặc định `0.08`

In tag: [AprilTag generation](https://github.com/AprilRobotics/apriltag-generation) hoặc các generator online 36h11 ID 0–3.

## File cấu hình

`config/markers.yaml` — nguồn sự thật cho mapping. Code fallback cứng trong `apriltag/markers.py` nếu YAML thiếu.
