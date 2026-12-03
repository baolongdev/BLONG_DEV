# Frontend · Visual — Model URDF · Mesh STL · Khung xương (Bone) G1 EDU

> ⬆️ [Frontend](./README.md) · Khung tính năng: [`pose-viewer.md`](./pose-viewer.md)

Tài liệu này mô tả **3 lớp trực quan** chồng lên nhau trong pose viewer của robot **Unitree G1 EDU 29-DOF**:

```
   (1) MODEL (URDF)  →  (2) MESH (STL)  →  (3) BONE (khung xương FK)
   cấu trúc động học     thân robot 3D       điểm khớp + cạnh nối
```

Triết lý căn chỉnh (rất quan trọng):

> **Khung xương = tâm khớp/đường link URDF thô (nguồn sự thật). KHÔNG dịch điểm skeleton để "vừa" mesh — chỉ dịch _mesh_ (offset thị giác) để khớp với skeleton đúng.**

---

## 0. Tài sản model (self-hosted)

```
frontend/public/models/g1/
├── g1_29dof.urdf            # URDF chính thức Unitree G1 EDU 29-DOF
└── meshes/                  # 36 file .STL (mỗi link một mesh)
    ├── pelvis.STL · torso_link.STL · head_link.STL · logo_link.STL · waist_support_link.STL
    ├── left_/right_  hip_pitch · hip_roll · hip_yaw · knee · ankle_pitch · ankle_roll
    ├── left_/right_  shoulder_pitch · shoulder_roll · shoulder_yaw · elbow · wrist_roll · wrist_pitch · wrist_yaw
    └── …
```

- Nạp tại `scene/robot/G1Model.jsx`: `const URDF_URL = "/models/g1/g1_29dof.urdf";`
- Sau `npm run build`, thư mục `public/` được copy vào `out/` → Flask phục vụ ở `/models/g1/...`.

---

## 1. MODEL — URDF (`G1Model.jsx`)

Dùng `URDFLoader` + `STLLoader` (three.js) nạp URDF; mỗi `<joint>` revolute điều khiển bằng góc khớp live.

### Thứ tự khớp — `URDF_JOINTS` (khớp 1:1 với `data.pos[0..28]`)

```
0–5   left_hip_pitch/roll/yaw, left_knee, left_ankle_pitch/roll
6–11  right_… (mirror)
12–14 waist_yaw, waist_roll, waist_pitch
15–21 left_shoulder_pitch/roll/yaw, left_elbow, left_wrist_roll/pitch/yaw
22–28 right_…
```

> Thứ tự này **phải đồng bộ** với `core/robot/joints.js` (`JOINT_NAMES`) và `core/robot/kinematics.js`. Lệch một index = sai toàn bộ tư thế.

### Cập nhật mỗi frame

1. Set 29 góc vào URDF joints (`pos`).
2. Xoay gốc robot theo IMU `rpy` → quaternion (`rpyQuat`, thứ tự Z·Y·X khớp FK).
3. `updateMatrixWorld()` → đọc `getWorldPosition()` của các frame để xuất ra skeleton (qua callback `onPose`).

---

## 2. MESH — STL & vật liệu

- Mỗi link nạp mesh STL tương ứng; nhóm hóa qua [`lib/partGroups.js`](#phụ-lục-partgroups).
- **Vật liệu theo nhóm:** tay/bàn chân (`DARK_LINKS`) render tối/kim loại; phần còn lại là vỏ thân (body shell). Màu tô theo `PART_GROUP_HEX`.
- **Edge overlay:** vẽ viền cạnh (`EDGE_ANGLE_THRESHOLD = 50°`, `EDGE_BASE_OPACITY = 0.4`) cho nét "kỹ thuật".

### Offset thị giác của mesh (chỉ dịch MESH, không dịch skeleton)

| Hằng (G1Model) | Giá trị hiện tại | Ý nghĩa |
| -------------- | ---------------- | ------- |
| `MESH_VISUAL_OFFSET` | `[0,0,0]` | dịch geometry STL so với frame động học (đặt nếu thân lệch skeleton) |
| `MESH_ROTATION_Y` | `π` | xoay 180° quanh trục đứng để sửa mesh "ngược trục" mà **không** đụng vị trí khớp |
| `MESH_HEIGHT_BIAS` / `MANUAL_OFFSET_X/Y` | `0` | tinh chỉnh thủ công (reset) |
| `HEAD_VISUAL_OFFSET` | `0.22` | đẩy marker đầu lên đúng tâm thị giác mesh đầu |
| `FOOT_DOWN` | `0.03` m | hạ model để đế chân chạm sàn (đế dưới tâm cổ chân ~3cm theo collision URDF) |
| `FOOT_TIP_EXTEND` | `0.06` | kéo điểm bàn chân về phía mũi, dọc theo trục mũi thật (lấy từ hướng quay link cổ chân) |

> `fin(v)` ép số an toàn (chặn NaN/Inf phá vỡ math của three.js).

---

## 3. BONE — khung xương FK (`Skeleton3D.jsx`)

Khung xương = **các điểm khớp** (sphere ở tâm trục motor) + **cạnh nối** (`BONES` từ [`joints.js`](./core-robot.md)). Vị trí lấy từ:

- **Real-time:** world-position các frame URDF do `G1Model` phát qua `onPose`, **hoặc**
- **Tính thuần:** `fk(pos, rpy)` trong `core/robot/kinematics.js` (cùng hệ tọa độ, khớp nhau).

### `FRAME_MAP` — ánh xạ tên xương → frame URDF

Ưu tiên **JOINT frame** (cho đúng tâm trục quay/motor); fallback sang **LINK** nếu không có joint:

| Loại | Ví dụ |
| ---- | ----- |
| `joint` (tâm trục quay) | `waist_yaw → waist_yaw_joint`, `l_knee → left_knee_joint`, `l_shoulder_pitch → left_shoulder_pitch_joint` |
| `link` (gốc link) | `pelvis → pelvis`, `head → head_link`, `l_hand → left_rubber_hand` |
| **synthesized** (suy diễn) | `l_foot`/`r_foot`: lấy từ AABB world của mesh cổ chân (`_footBox`/`_footCenter`) + hướng mũi (`_toeDir`) |

`LINK_FALLBACK` cung cấp tên link dự phòng (`torso→torso_link`, `pelvis`, `head→head_link`, `*_rubber_hand`).

### Nhãn khớp (billboard)

- Nhãn luôn quay mặt về camera (billboard) → offset tính trong **không gian màn hình** (`LABEL_DX`, `labelHeightForJoint`) nên không "quay sai hướng" khi xoay camera.
- `labelSideForJoint` đẩy nhãn trái/phải/giữa theo tiền tố `l_`/`r_`; `labelHeightForJoint` giãn dọc các cụm sát nhau (vai, cột sống, cổ chân) để giảm chồng chữ.
- Có **leader line** nối tâm khớp `[0,0,0]` → điểm đặt nhãn.

---

## 4. Hệ tọa độ & căn chỉnh (`lib/coords.js`)

- **Native URDF, không remap ROS:** `+X forward, +Y left, +Z up`; robot đứng theo trục Z, sàn studio = mặt phẳng XY tại `z=0` (`SCENE_UP` trong `sceneConstants`).
- `fkToScene` / `sceneToFk` hiện là **identity** (đã bỏ remap) → FK dùng thẳng trong scene.
- Các hằng tham chiếu (đa số đã reset `0`, giữ để tinh chỉnh sau): `NECK_BIAS = 0.35` (vẫn dùng ở FK), `SHOULDER_PITCH_RAISE = 0.015`, `WAIST_YAW_OFFSET`, `WAIST_ROLL_OFFSET`, `ROBOT_BASE_HEIGHT = 0.793 m` (fallback, thường bị ghi đè bởi tính toán thực tế).

> Quy tắc vàng: cần dịch hình → sửa **MESH offset** trong `G1Model`, **không** sửa điểm skeleton (skeleton phải là động học URDF thô để FK/overlay luôn khớp).

---

## 5. Scene bao quanh (`scene/`)

| Nhóm        | File                                                                  | Vai trò |
| ----------- | --------------------------------------------------------------------- | ------- |
| `core/`     | SceneCanvas, SceneEnvironment, SceneGlSettings, SceneZUp, StudioScene | Canvas R3F, ánh sáng/HDRI, GL settings, hệ trục **Z-up**, sàn studio |
| `robot/`    | **G1Model**, **Skeleton3D**, SkeletonTrail                            | Mesh URDF + khung xương + vệt |
| `overlays/` | DirectionArrow, PoseMotionIndicators                                  | Mũi tên hướng/HUD trong cảnh |
| `lib/`      | coords, sceneConstants, partGroups                                    | Hằng số + tiện ích **thuần** (không React/THREE) |

```js
// Import từ ngoài (PoseViewer3D) qua barrel:
import { G1Model, Skeleton3D, SceneCanvas, PART_GROUPS } from "@/features/pose/scene";
// kinematics (core) import THẲNG lib để tránh kéo THREE vào core/test:
import { NECK_BIAS } from "@/features/pose/scene/lib/coords";
```

---

## Phụ lục: partGroups

`lib/partGroups.js` phân loại link → nhóm cho part-picker & legend:

| id | Nhãn | Màu (`PART_GROUP_HEX`) |
| -- | ---- | ---------------------- |
| `head` | Đầu | `#e8940a` |
| `torso` | Thân / eo | `#a855f7` |
| `l_arm` / `r_arm` | Cánh tay T/P | `#18b87a` / `#18a89c` |
| `l_leg` / `r_leg` | Chân T/P | `#2f8af0` / `#5a68f2` |
| `other` | Khác | `#94a3b8` |

`groupForLink(linkName)` map theo từ khóa (shoulder/elbow/wrist/hand → arm; hip/knee/ankle/foot → leg; waist/pelvis/torso/logo → torso) + tiền tố `left_`/`right_`.

---

**Liên quan:** [`pose-viewer.md`](./pose-viewer.md) · [`core-robot.md`](./core-robot.md)
