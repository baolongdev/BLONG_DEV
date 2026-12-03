# Pose & sequence (lưu / xóa / play)

Module: `arm_ctrl/pose_store.py`  
File mặc định: **`~/.config/arm_ctrl/poses.json`**

## Cấu trúc file

```json
{
  "version": 1,
  "poses": {
    "slot1": {
      "q": { "15": 0.1, "16": 0.0, "...": "..." },
      "note": "tui",
      "ts": "2026-07-15T12:00:00"
    },
    "ready": { "q": { "...": 0 }, "note": "cli", "ts": "..." }
  },
  "sequences": {
    "main": ["slot1", "slot2", "ready"]
  }
}
```

- Mỗi pose: **14 joint** arm (15–28), dual-arm
- Sequence: list tên pose theo thứ tự play

## TUI

| Thao tác           | Phím                                        |
| ------------------ | ------------------------------------------- |
| Lưu nhanh slot 1–9 | `s` + `1`…`9`                               |
| Load slot          | `g` + `1`…`9`                               |
| Xóa slot           | `x` + `1`…`9`                               |
| Append vào `main`  | `A` (tạo `seq_HHMMSS`)                      |
| Clear `main`       | `C`                                         |
| Play               | `p` — nếu `main` rỗng → play slot 1→9 đã có |

Play: S-curve `--play-ramp` giữa các pose + hold `--play-hold`.

## CLI

```bash
# List
python3 scripts/control.py pose list
python3 scripts/control.py pose show ready

# Chụp pose hiện tại — CHỈ ĐỌC lowstate, không bật arm_sdk, tay không cứng lại.
# Không cần -y vì không có gì chuyển động.
python3 scripts/control.py pose save ready
python3 scripts/control.py pose save ready --note "pre-grasp"

# Đi tới pose
python3 scripts/control.py pose go ready -y --ramp 1.5

# Xóa
python3 scripts/control.py pose delete ready

# Sequence
python3 scripts/control.py seq set slot1 slot2 ready --name main
python3 scripts/control.py seq append wave --name main
python3 scripts/control.py seq list
python3 scripts/control.py seq play main -y --hold 1 --ramp 1.5
python3 scripts/control.py seq clear --name main
```

## API

```python
from arm_ctrl.pose_store import PoseStore

store = PoseStore()  # ~/.config/arm_ctrl/poses.json
store.put_pose("ready", qmap_14, note="...")
store.put_slot(1, qmap_14)
q = store.get_pose_qmap("ready")
store.set_sequence("main", ["slot1", "ready"])
store.append_sequence("ready", "main")
steps = store.get_sequence("main")
store.delete_pose("ready")  # cũng gỡ khỏi mọi sequence
```

## Gợi ý workflow

1. `tui -y` → chỉnh tay (Tab để chọn BOTH nếu cần)
2. `s` `1` … `s` `2` … lưu các mốc
3. `p` thử chuỗi slot
4. Hoặc `A` nhiều lần → `p` play `main`
5. `u` undo nếu lỡ chỉnh
6. `q` safe release
