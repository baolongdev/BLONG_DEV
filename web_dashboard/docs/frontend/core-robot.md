# Frontend · `src/core/` — lõi robot (không phụ thuộc react-three)

> ⬆️ [Frontend](./README.md) · Liên quan: [`visual-model.md`](./visual-model.md) · [`dashboard.md`](./dashboard.md)

Logic thuần dùng chung, **không** import THREE/react-three → test nhẹ trong jsdom.

```
core/
├── robot/
│   ├── joints.js          # tên/index 29 khớp + BONES
│   ├── kinematics.js      # fk() — forward kinematics
│   ├── motorValues.js     # tiện ích đọc/định dạng giá trị motor
│   ├── robotStore.js      # Zustand store (nguồn sự thật)
│   ├── useSensorStream.js # kết nối SSE + auto-reconnect
│   └── __tests__/         # kinematics.test, joints.test
└── theme/
    ├── jointGroups.js     # màu theo nhóm khớp
    └── chartColors.js     # bảng màu đồ thị
```

---

## 1. `robot/joints.js` — dữ liệu khớp 29-DOF

- **`JOINT_NAMES`** — tên 29 motor theo index 0–28:

  | Index | Nhóm |
  | ----- | ---- |
  | 0–5   | chân trái (hip pitch/roll/yaw, knee, ankle pitch/roll) |
  | 6–11  | chân phải |
  | 12–14 | eo (waist yaw/roll/pitch) |
  | 15–21 | tay trái (shoulder pitch/roll/yaw, elbow, wrist roll/pitch/yaw) |
  | 22–28 | tay phải |

- **`JOINT_INDEX`** — ánh xạ tên → index motor.
- **`BONES`** — danh sách cạnh `[cha, con]` của khung xương, suy ra từ cây động học `g1_29dof.urdf` (`pelvis`→eo→`torso`→`head`; `pelvis`→chân; `torso`→tay; có thêm `head`/`foot`/`hand` ảo). Chi tiết hình học: [`visual-model.md`](./visual-model.md).
- Helper: `fkMotorIndex(name)`, `fkDisplayLabel(name)` (nhãn UI, vd `15 · L_shoulder_pitch`).

## 2. `robot/kinematics.js` — forward kinematics (`fk`)

- Tính vị trí 3D mọi khớp từ **góc khớp (`pos`)** + **IMU (`rpy`)**.
- **Hệ tọa độ native URDF dùng trực tiếp:** `x = forward, y = left, z = up` (không remap sang ROS) → khớp với mesh nạp trong scene.
- Dựng bằng phép biến đổi thuần (`rotX/Y/Z`, `trans`, `urdfJoint = trans · fixedRpy · rotAxis`) theo đúng origin khớp URDF — **phải đồng bộ** thứ tự khớp với `G1Model` (`URDF_JOINTS`).
- Import hằng số hình học từ `@/features/pose/scene/lib/coords` (vd `NECK_BIAS`) → đây là lý do `scene/lib/` là code **thuần**, tránh kéo THREE vào `core/`.
- Module được test kỹ nhất: `__tests__/kinematics.test.js` (đủ khớp, độ cao pelvis, đối xứng trái/phải, chống NaN).

## 3. `robot/robotStore.js` — Zustand store

State chính:

```text
data: { connected, ts, error, rpy, pos, vel, tau_est, temperature, vol, motorstate, gamepad, mode }
visual: { exposure, envIntensity }   // điều khiển render (sidebar)
motorHistory: []                     // ring buffer (tối đa 80 snapshot) cho đồ thị
isConnecting, streamUrl              // trạng thái kết nối + endpoint SSE
```

Điểm quan trọng:

- **`setData(frame)`** — chỉ ghi đè khóa **có mặt** trong frame → tránh dữ liệu cũ "dính" khi backend gửi block thiếu trường; tự **xóa** trường cảm biến khi mất kết nối (`connected:false`/`error`).
- **Persist chọn lọc:** chỉ lưu `streamUrl` vào localStorage (key `g1-robot-store`); dữ liệu cảm biến/history **không** persist.
- Default `streamUrl = http://localhost:8080/stream` (giá trị ổn định để tránh lệch hydration SSR/CSR).

## 4. `robot/useSensorStream.js` — kết nối SSE

- Sở hữu **EventSource** tới backend; mỗi frame `JSON.parse` → `setData(...)`.
- **Auto-reconnect backoff lũy thừa** (1s → tối đa 30s, tối đa 6 bậc); cờ `streamLost` để banner hiện cảnh báo "mất stream" thay vì lỗi đỏ.
- **`resolveStreamUrl`** — suy ra URL thực: nếu trang mở từ host từ xa (vd Tailscale) mà URL còn `localhost`, tự nâng host hiện tại + cổng `8080`.
- **`deriveDisplayHost`** — rút gọn URL thành `host:port` sạch để hiển thị; an toàn hydration (giá trị ổn định khi render đầu, "nâng cấp" trong effect sau mount).
- Trả về: `{ data, streamLost, isConnecting, streamHost, streamUrl, setStreamUrl }`.

## 5. `theme/`

- `jointGroups.js` — màu theo nhóm khớp (chân/eo/tay…), dùng cho skeleton + legend.
- `chartColors.js` — bảng màu đồ thị motor.

---

**Tiếp:** [`dashboard.md` »](./dashboard.md) · [`visual-model.md` »](./visual-model.md)
