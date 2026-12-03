# Troubleshooting

## Khớp búng mạnh khi thoát TUI

**Nguyên nhân (đã xử lý trong code):** cắt publish khi `arm_sdk` weight > 0.

**Đúng cách:**

1. Chỉ thoát bằng **`q`**
2. Chờ log:
   ```text
   Safe release: freeze pose, ramp arm_sdk weight → 0 ...
   arm_sdk released (weight=0). Stopping stream.
   ```
3. **Không** `kill -9` / đừng unplug giữa chừng

Nếu vẫn giật: kiểm tra mode robot (debug/AI); đảm bảo không có process thứ hai publish lowcmd/arm_sdk.

---

## Không chỉnh được góc (↑↓ không ăn)

| Nguyên nhân              | Xử lý                                                      |
| ------------------------ | ---------------------------------------------------------- |
| ESC/mũi tên bị hiểu nhầm | Dùng **`w`/`z`** hoặc **`+`/`-`**; update TUI đã parse CSI |
| Kẹt mode SAVE (`s`)      | Bấm mũi tên hoặc ESC cancel; rồi ↑↓ lại                    |
| `arm_sdk` weight ≈ 0     | Xem log start `engaged (weight=…)`; phải ~1.0              |
| Teleop đang chạy         | Tắt xr_teleoperate                                         |
| eth1 down                | `ip -br addr`                                              |

Thoát chỉ **`q`**, không ESC.

---

## RPC action lỗi

| Code     | Ý nghĩa          | Xử lý                                |
| -------- | ---------------- | ------------------------------------ |
| **7400** | arm_sdk occupied | Tắt TUI/teleop motion                |
| **7401** | Holding pose     | `python3 scripts/control.py release` |
| **7402** | Bad action id    | `list`                               |
| **7404** | Sai FSM          | Cần FSM 500/501/801, không stand(4)  |

```bash
python3 scripts/control.py check
```

---

## Eo (waist) bị lệch / không cố định

Realtime đã **LOCK** waist 12–14 lúc start.  
Nếu eo vẫn động: process khác đang command; hoặc weight không engage.

Log phải có: `Waist LOCKED (hold): ...`

---

## `Waiting lowstate` / timeout

- eth1 UP, IP `192.168.123.x`
- Robot bật, cùng subnet
- `-n eth1` (default)

```bash
python3 scripts/control.py q -n eth1
```

---

## Play sequence giật / quá nhanh

```bash
python3 scripts/control.py seq play main -y --play-ramp 2.5 --play-hold 1.5
# hoặc TUI:
python3 scripts/control.py tui -y --play-ramp 2.5 --max-speed 10
```

`--max-speed` default 20 (teleop); giảm nếu TUI quá nhạy.

---

## Pose file ở đâu?

`~/.config/arm_ctrl/poses.json`  
Xóa file = xóa toàn bộ slot/seq (backup trước nếu cần).

---

## Xung đột teleop

| Muốn         | Làm                                  |
| ------------ | ------------------------------------ |
| arm_ctrl TUI | Tắt teleop                           |
| teleop VR    | Tắt arm_ctrl; `q` safe release trước |
