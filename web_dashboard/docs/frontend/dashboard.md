# Frontend · `features/dashboard/` — màn hình cảm biến (`/`)

> ⬆️ [Frontend](./README.md) · Liên quan: [`core-robot.md`](./core-robot.md)

Hiển thị dữ liệu lowstate trực tiếp từ [`robotStore`](./core-robot.md). Mỗi component đăng ký selector → re-render đúng phần khi frame mới về.

```
features/dashboard/
├── DashboardPage.jsx     # bố cục trang /
├── components/
│   ├── MotorTable.jsx        # bảng 29 motor: pos / vel / tau / nhiệt độ
│   ├── MotorUnifiedChart.jsx # đồ thị motor (recharts) theo motorHistory
│   ├── MotorsPanel.jsx       # panel gom nhóm motor
│   ├── ImuGauges.jsx         # đồng hồ roll / pitch / yaw
│   ├── Gamepad.jsx           # trạng thái nút A / B / X / Y
│   ├── StatsStrip.jsx        # dải chỉ số tổng hợp (điện áp, kết nối…)
│   └── index.js
└── hooks/
    └── useMotorHistory.js    # tích lũy snapshot motor vào ring buffer
```

## Thành phần

| Component | Nguồn dữ liệu (store) | Vai trò |
| --------- | --------------------- | ------- |
| `MotorTable` | `pos`, `vel`, `tau_est`, `temperature` | bảng 29 motor |
| `MotorUnifiedChart` / `MotorsPanel` | `motorHistory` | đồ thị theo thời gian |
| `ImuGauges` | `rpy` | đồng hồ roll/pitch/yaw |
| `Gamepad` | `gamepad` | nút A/B/X/Y |
| `StatsStrip` | `vol`, `connected`, `ts` | chỉ số tổng hợp + trạng thái |

## `hooks/useMotorHistory.js`

Mỗi frame mới, đẩy snapshot motor vào **ring buffer** trong store (`addHistorySnapshot`, tối đa 80 điểm) → đồ thị có chuỗi thời gian mà không giữ vô hạn dữ liệu.

---

**Tiếp:** [`pose-viewer.md` »](./pose-viewer.md)
