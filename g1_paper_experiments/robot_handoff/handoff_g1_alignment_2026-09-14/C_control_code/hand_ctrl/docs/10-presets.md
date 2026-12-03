# Pose Presets Reference

## Bảng pose presets

| Tên      | Giá trị (pinky ring mid index tb tr) | Mô tả                          |
| -------- | ------------------------------------ | ------------------------------ |
| open     | 0.0 0.0 0.0 0.0 0.0 0.0              | Mở hoàn toàn                   |
| close    | 1.0 1.0 1.0 1.0 1.0 1.0              | Đóng hoàn toàn (nắm tay)       |
| half     | 0.5 0.5 0.5 0.5 0.5 0.5              | Nửa chừng                      |
| pinch    | 0.0 0.0 0.0 0.8 0.8 0.0              | Ấn nhẹ (index + thumb)         |
| point    | 1.0 1.0 1.0 0.0 0.5 0.0              | Chỉ tay (index extended)       |
| peace    | 1.0 1.0 0.0 0.0 0.5 0.0              | Peace sign (index + middle)    |
| rock     | 0.0 1.0 1.0 0.0 0.5 0.0              | Rock sign (index + pinky)      |
| grip     | 0.6 0.6 0.6 0.6 0.7 0.3              | Grip nhẹ (bắt đầu power grasp) |
| thumbsup | 1.0 1.0 1.0 1.0 0.0 0.5              | Thumbs up                      |

## Sử dụng

```bash
# CLI
python3 scripts/hand_cli.py preset pinch
python3 scripts/hand_cli.py preset point right

# Python API
hc.go_preset("pinch", side="right", duration_s=0.5)

# SmoothHand
sh.gesture("pinch", side="right", duration=0.5)
```

## Tùy chỉnh preset

Để tạo preset mới, thêm vào `POSE_PRESETS` trong `hand_ctrl/constants.py`:

```python
POSE_PRESETS = {
    ...
    "custom_gesture": [pinky, ring, middle, index, thumb_bend, thumb_rotate],
}
```
