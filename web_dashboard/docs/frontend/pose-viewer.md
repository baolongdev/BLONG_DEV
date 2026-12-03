# Frontend · `features/pose/` — trình xem tư thế 3D (`/pose`)

> ⬆️ [Frontend](./README.md) · Phần trực quan model/mesh/bone: **[`visual-model.md`](./visual-model.md)**

Dựng tư thế robot 3D theo thời gian thực từ `pos` + `rpy` (qua [`fk()`](./core-robot.md)). Trang này lo **khung tính năng** (page, overlay HUD, hooks chuyển động, scene); chi tiết hình học model/mesh/bone nằm ở [`visual-model.md`](./visual-model.md).

```
features/pose/
├── PosePage.jsx          # trang /pose
├── PoseViewer3D.jsx      # ghép scene + overlay
├── constants/
│   └── poseVisualDefaults.js  # màu/kích thước mặc định
├── hooks/
│   ├── usePoseMotion.js  # làm mượt chuyển động (react-spring)
│   └── usePoseTrail.js   # vệt chuyển động (trail)
├── overlay/              # HUD NGOÀI canvas
│   ├── PoseViewControls.jsx   # điều khiển góc nhìn / hiển thị
│   ├── JointSelector.jsx      # chọn khớp/nhóm
│   ├── JointGroupLegend.jsx   # chú giải màu nhóm khớp
│   ├── PoseJointTooltip.jsx   # tooltip thông tin khớp
│   └── VisualViewport.jsx     # khung viewport
└── scene/                # cảnh 3D (xem visual-model.md)
```

## Thành phần chính

| Phần | Vai trò |
| ---- | ------- |
| `PosePage` | bố cục trang `/pose` (canvas + sidebar overlay) |
| `PoseViewer3D` | ghép `scene/` (3D) với `overlay/` (HUD 2D) |
| `constants/poseVisualDefaults` | màu/kích thước/độ dày mặc định cho skeleton & nhãn |

## Hooks chuyển động

- **`usePoseMotion`** — nội suy mượt giữa các frame (tránh giật khi SSE ~20Hz) bằng `@react-spring/three`.
- **`usePoseTrail`** — sinh **vệt** (trail) theo thời gian cho khớp/chi đã chọn → quan sát quỹ đạo.

## Overlay (HUD ngoài canvas)

`PoseViewControls` (góc nhìn, bật/tắt mesh/skeleton/nhãn, exposure…), `JointSelector` (chọn khớp/nhóm — dùng `PART_GROUPS`), `JointGroupLegend` (chú giải màu), `PoseJointTooltip` (giá trị khớp khi hover), `VisualViewport` (khung canvas). Các điều khiển ghi vào `robotStore.visual` và state cục bộ.

## Scene 3D

`scene/` gom 4 nhóm (`core/`, `robot/`, `overlays/`, `lib/`) + barrel `index.js`. **Toàn bộ chi tiết model URDF, STL mesh G1 EDU, khung xương (bone) và căn chỉnh tọa độ** ở **[`visual-model.md`](./visual-model.md)**.

---

**Tiếp:** [`visual-model.md` — URDF · mesh · bone »](./visual-model.md)
