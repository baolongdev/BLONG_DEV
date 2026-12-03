# Frontend — `web_dashboard/frontend`

> UI dashboard + trình xem tư thế 3D cho robot Unitree G1 (29-DOF).
> ⬆️ [README dự án](../../README.md) · ⬅️ [Backend](../backend/README.md)

---

## Tổng quan

- **Next.js 14** (App Router, **static export** ra `frontend/out/` để Flask phục vụ) + **React 18**.
- **3D:** `@react-three/fiber` + `@react-three/drei` + `three` + `urdf-loader` (nạp mesh robot), `@react-spring/three` (nội suy chuyển động mượt).
- **State:** **Zustand** (`robotStore`) — một nguồn sự thật cho dữ liệu cảm biến, kết nối, cài đặt hiển thị.
- **UI:** Tailwind + `@radix-ui/*` + `lucide-react`; `recharts` (đồ thị motor); `@uiw/react-color` (color picker).
- **Alias:** `@/* → src/*` (`jsconfig.json`) — luôn import liên-module bằng `@/…`.

## Bản đồ tài liệu

| Phần                | File                                   | Nội dung                                                                        |
| ------------------- | -------------------------------------- | ------------------------------------------------------------------------------- |
| 🤖 Lõi robot        | [`core-robot.md`](./core-robot.md)     | joints 29-DOF, **kinematics (FK)**, robotStore (Zustand), useSensorStream (SSE) |
| 📊 Dashboard        | [`dashboard.md`](./dashboard.md)       | bảng/đồ thị motor, IMU, gamepad                                                 |
| 🎞️ Pose viewer      | [`pose-viewer.md`](./pose-viewer.md)   | trang `/pose`, overlay HUD, hooks chuyển động, scene 3D                         |
| 🦴 **Visual model** | [`visual-model.md`](./visual-model.md) | **URDF model + STL mesh G1 EDU + khung xương (bone) + căn chỉnh tọa độ**        |

## Quy ước tổ chức

| Tầng        | Thư mục           | Nguyên tắc                                                         |
| ----------- | ----------------- | ------------------------------------------------------------------ |
| Dùng chung  | `src/core/`       | Logic thuần (FK, store, SSE, theme) — **không** import react-three |
| Tính năng   | `src/features/`   | Mỗi feature tự chứa page + components + hooks                      |
| UI tái dùng | `src/components/` | `common/` (khung app) + `ui/` (primitive shadcn-style)             |
| Tiện ích    | `src/lib/`        | format, gộp className…                                             |

## Cấu trúc

```
frontend/
├── app/                  # App Router: page.jsx (/), pose/page.jsx, layout.jsx, globals.css
├── src/
│   ├── components/       # common/ + ui/
│   ├── core/             # robot/ (joints, kinematics, store, stream) + theme/   → core-robot.md
│   ├── features/
│   │   ├── dashboard/    # → dashboard.md
│   │   └── pose/         # → pose-viewer.md + visual-model.md
│   └── lib/
├── public/models/g1/     # g1_29dof.urdf + 36 STL mesh (G1 EDU)                  → visual-model.md
└── package.json · jsconfig.json (alias) · vitest.config.mjs · .eslintrc.json
```

## Định tuyến (Next App Router)

| File                | Đường dẫn | Nội dung                           |
| ------------------- | --------- | ---------------------------------- |
| `app/page.jsx`      | `/`       | Dashboard (render `DashboardPage`) |
| `app/pose/page.jsx` | `/pose`   | Pose viewer (render `PosePage`)    |
| `app/layout.jsx`    | —         | Layout gốc + `globals.css`         |

Lệnh: `npm run dev` (cổng 3001) · `npm run build` → `out/` (Flask phục vụ, chạy thật không cần Node).

## Luồng dữ liệu trong frontend

```
useSensorStream (EventSource /stream)
        │ setData(frame)
        ▼
   robotStore (Zustand)  ──selector──>  Dashboard components (bảng/đồ thị)
        │
        └─ pos + rpy ──> fk() ──> {tên khớp → vị trí 3D} ──> Skeleton3D + G1Model (PoseViewer3D)
```

## Kiểm thử & lệnh

```bash
cd frontend
npm run dev · npm run build · npm run lint
npm run test · npm run test:run · npm run test:cov
```

Test logic thuần đặt cạnh mã (`src/**/__tests__/*.test.js`): hiện có `kinematics.test`, `joints.test`. Component 3D nặng (THREE/WebGL) khó test trong jsdom → tập trung phần tính toán (đó cũng là lý do tách `core/` khỏi react-three).

---

**Liên quan:** [README dự án](../../README.md) · [Backend](../backend/README.md)
