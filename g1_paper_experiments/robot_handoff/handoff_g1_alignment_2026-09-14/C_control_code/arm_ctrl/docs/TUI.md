# TUI arm + walk (realtime)

```bash
cd ~/ACLAB_DEV/BLONG_DEV/arm_ctrl

# TUI arm only
python3 scripts/control.py tui -y

# TUI arm + walk (\ chuyển ARM ↔ WALK)
python3 scripts/control.py tui -y --walk
python3 scripts/control.py tui -y --walk --joint le --step 0.03

# Walk standalone REPL (không arm stream)
python3 scripts/control.py walk
```

Module: `arm_ctrl/tui_arrows.py` (curses) + `arm_ctrl/walk_controller.py` (LocoClient).

## Hai mode trong 1 TUI

**`\` (backslash)** chuyển giữa **ARM mode** và **WALK mode**; trong WALK, **Tab**
cũng quay lại ARM. Arm stream và walk RPC chạy **song song** trên DDS khác nhau.

> **Tab KHÔNG vào được WALK.** Trong ARM mode Tab dành cho vòng chọn side
> LEFT → RIGHT → BOTH — phím dùng liên tục nhất. Không gộp WALK vào vòng đó:
> bấm lỡ một nhịp mà robot chuyển sang chế độ đi bộ là cái giá quá đắt.

- ARM mode: điều khiển khớp tay bằng mũi tên
- WALK mode: điều khiển đi bộ bằng WASD
- Không chạy với `--walk` thì `\` báo `walk disabled` và ở nguyên ARM mode
- **ESC** thoát cả hai mode (safe release arm + stop walk). `q` là phím di chuyển, không phải thoát

---

## ARM mode — Phím điều khiển

| Phím                     | Việc                                       |
| ------------------------ | ------------------------------------------ |
| **← →**                  | Chọn khớp (trong side hiện tại)            |
| **↑ ↓**                  | +step / −step (góc nhỏ)                    |
| **w / q** hoặc **+ / −** | Cùng ↑ / ↓ (dự phòng khi mũi tên lỗi SSH)  |
| **Tab**                  | Side: **LEFT → RIGHT → BOTH**              |
| **\\**                   | Chuyển sang **WALK mode**                  |
| **[ ]**                  | Step nhỏ hơn / lớn hơn                     |
| **u**                    | Undo pose dual-arm trước                   |
| **0**                    | Về pose lúc **vào** TUI                    |
| **h**                    | Hold: goal ← measured                      |
| **s** rồi **1–9**        | Lưu pose 2 tay → `slotN`                   |
| **g** rồi **1–9**        | Goto (load) slot                           |
| **x** rồi **1–9**        | Xóa slot                                   |
| **A**                    | Append pose vào sequence `main`            |
| **C**                    | Clear sequence `main`                      |
| **p**                    | Play sequence (hoặc slot 1→9 nếu seq rỗng) |
| **l**                    | Xem slots / seq                            |
| **ESC**                  | **Thoát** + safe release (~3s)             |

### Lưu ý phím ARM

- **Thoát bằng ESC.** `q` là phím di chuyển (−step), **không** thoát
- **`s` = SAVE**, không phải down — down dùng **↓** hoặc **q** / **-**
- Mode save/goto/delete: bấm ESC hoặc mũi tên để hủy pending. Khi có prompt đang
  mở, ESC **thứ nhất** huỷ prompt, ESC **thứ hai** mới thoát
- Đang `p` play hoặc `0`/`g` ramp: ESC **huỷ ramp**, không thoát TUI

> **Đánh đổi của việc dùng ESC làm phím thoát.** ESC cũng là **prefix của mũi
> tên** (`ESC [ A`). `read_key()` tự giải mã bằng cửa sổ 30ms: nếu byte `[` tới
> trong 30ms thì đó là mũi tên, không thì coi là ESC thật. Trên link SSH lag
> nặng, một phím mũi tên có thể bị đọc thành ESC và **thoát TUI**. Bản cũ chọn
> `q` làm phím thoát đúng vì lý do này.
>
> Hệ quả bị chặn ở mức "bất tiện", không phải "nguy hiểm": thoát luôn gửi
> `StopMove` rồi ramp `arm_sdk` về 0 trong 3s, nên mất kết nối kiểu này khiến
> bạn phải mở lại TUI chứ không làm rơi cánh tay. Nếu gặp thoát ngoài ý muốn,
> có hai cách xử lý: nới `_ESCDELAY_MS` / cửa sổ 30ms trong `read_key()`, hoặc
> đổi sang yêu cầu **bấm ESC hai lần** mới thoát.

## BOTH arms

Tab → `BOTH`: ↑↓ áp **cùng Δ** lên L và R cùng index DOF (L3+R3 elbow, …).

---

## WALK mode — Phím điều khiển

Phím **không phân biệt hoa/thường**: `x` và `X` đều dừng. (Trước đây chỉ nhận
chữ thường — bật Caps Lock là phím dừng khẩn im lặng không làm gì.)

| Phím        | Việc                                      |
| ----------- | ----------------------------------------- |
| **w**       | Forward (tăng vx)                         |
| **s**       | Back (giảm vx)                            |
| **a**       | Strafe left (tăng vy)                     |
| **d**       | Strafe right (giảm vy)                    |
| **q**       | Rotate left (tăng omega)                  |
| **e**       | Rotate right (giảm omega)                 |
| **x**       | Emergency stop (vx=vy=ω=0)                |
| **f**       | FSM tiến một bậc: damp(1) → stand(4) → walk(500), dừng ở walk |
| **1**       | FSM 1 (damp)                              |
| **3**       | FSM 3 (sit)                               |
| **4**       | FSM 4 (stand)                             |
| **5**       | FSM 500 (walk/ready)                      |
| **+/-**     | Speed step ±0.01 (0.01 – 0.20)            |
| **v**       | Hiển thị status FSM + velocity            |
| **Tab · \\**| Quay lại **ARM mode**                     |

Lệnh FSM **không** blocking trên thread curses nữa. Phím f/1/3/4/5 chỉ **xếp
hàng** một yêu cầu cho thread heartbeat (`request_fsm`), thread đó gửi RPC ở
tick kế tiếp (≤50ms) và kết quả hiện ở dòng `fsm` trên màn hình WALK:
`FSM → 500 (walk/ready)`, `rejected (code=…)`, hoặc `NO REPLY`. Trước đây RPC
chạy thẳng trên thread vẽ: mỗi lần bấm phím FSM có thể đóng băng TUI tới 1 giây,
và mọi phím gõ trong lúc đó nằm lại trong buffer tty rồi xả ra một loạt.

`x` (stop) vẫn blocking — dừng khẩn phải tới robot ngay — nhưng chỉ đúng **một**
round-trip có chặn thời gian, và **không** còn `join()` thread heartbeat. Trước
đây `stop()` join một thread mà nó không hề yêu cầu thoát, nên luôn đốt trọn
1.5s timeout: phím dừng khẩn đóng băng UI 1.5–3.5s. Sau khi `stop()` trả về, TUI
gọi `flushinp()` để **vứt** phím dồn trong lúc đó thay vì thi hành chúng.

### FSM transitions

```text
damp (1) ──► stand (4) ──► walk/ready (500) ──►走路
   │                        │
   └── zero_torque (0)      └── stop_move
```

- **f** tiến một bậc **tính từ FSM thật của robot**: damp → stand → walk, và
  **dừng ở walk/ready, không quay vòng**. Trước đây f chạy theo một bộ đếm mù
  khởi tạo ở 0 (=damp), nên lần bấm f **đầu tiên** luôn nhắm stand(4) kể cả khi
  robot đang đứng sẵn — bấm f một cái rồi gõ WASD thì không có gì xảy ra, phải
  bấm f lần thứ hai mới vào 500. Không quay vòng là chủ ý: khi đã bám theo FSM
  thật, một vòng lặp sẽ biến "bấm f lúc đang đi" thành damp, tức một phím làm
  robot mềm khớp. Muốn damp thì bấm **1**.
- Phím số **1/3/4/5** nhảy trực tiếp tới FSM cụ thể
- **Walk chỉ nhận velocity ở FSM 500/501/801.** Ở FSM khác, `Move()` vẫn được
  robot trả code 0 nhưng robot **không nhấc chân**. TUI nay **chặn** phím WASD
  khi biết chắc FSM sai và báo `press 5 for walk/ready`, thay vì in
  `walk → vx=+0.05` như thể thành công. Nếu cache FSM chưa có hoặc đã cũ (>3s)
  thì phím vẫn qua, kèm cảnh báo `[FSM unknown]` — mất một lần GetFsmId không
  đáng để khoá cứng cả TUI.

### Velocity

- Mỗi phím WASD thay đổi **speed_step** (mặc định 0.05)
- **+/-** điều chỉnh speed_step (0.01 – 0.20)
- Velocity re-send mỗi 50ms (heartbeat 20Hz)
- Ngừng nhấn phím **0.8s** (`decay_grace_s`) → vx/vy/omega mới bắt đầu tự
  **giảm dần về 0** (spring-return). Trong lúc còn đang nhấn/giữ phím thì không
  bị giảm.
- Decay là **hàm mũ** `v *= exp(-Δt / tau)` với `tau = 0.3s`
  (`decay_tau_s`), **không phải tuyến tính**. Đây là điểm quan trọng: decay
  tuyến tính đủ nhanh để dừng robot gọn (1.5/s) sẽ trừ `1.5 × 0.05 = 0.075` mỗi
  tick heartbeat — **nhiều hơn** cả một lần nhấn phím (`speed_step = 0.05`).
  Hàm decay kẹp ở 0, nên mọi lần nhấn đều bị xoá sạch trong **một** tick và
  công thức hoà vốn `T = grace + step/decay` **chưa từng tồn tại**. Thứ tồn tại
  là một vách nhị phân đúng tại `T = grace`: gõ nhanh hơn thì tốc độ chạy thẳng
  lên max, gõ chậm hơn một mili-giây thì **mười lần gõ ra đúng bằng một lần** —
  chính là triệu chứng "bấm w mãi mà nó không đi".
- Hàm mũ không có vách. Gõ đều mỗi `T` giây thì tốc độ hội tụ về một chu trình
  ổn định, **đỉnh** (ngay sau mỗi lần nhấn) là
  `v_peak = speed_step / (1 - d)` với `d = exp(-(T - grace) / tau)`, và **đáy**
  (ngay trước lần nhấn kế) là `v_peak · d`:

  | nhịp gõ | đỉnh | đáy |
  |---|---|---|
  | ≤ 0.8s | tăng dần tới max 0.6 | không giảm (grace chưa hết) |
  | 0.9s | 0.18 m/s | 0.13 m/s |
  | 1.0s | 0.10 m/s | 0.05 m/s |
  | 1.5s | 0.055 m/s | 0.005 m/s |

  Số trên màn hình **dao động giữa đỉnh và đáy** — đó là bình thường. Đọc nhầm
  đáy thành "tốc độ ổn định" chính là cách một bộ điều khiển tích luỹ bị hiểu
  lầm là không tích luỹ.

  Buông tay hẳn ở tốc độ tối đa: `grace + tau·ln(0.6/eps)` ≈ **2.2s**.
- Hàm mũ cũng làm nhẹ lỗi link chậm: một tick bị RPC kéo dài 250ms chỉ nhân lần
  nhấn mới với `exp(-0.25/0.3) = 0.43` thay vì trừ 0.375 và xoá sạch, nên lệnh
  vẫn tới được robot.
- `WALK_VEL_EPS` (0.005) phải **nhỏ hơn hẳn** `WALK_SPEED_STEP_MIN` (0.01). Cổng
  gửi của heartbeat là `abs(v) > eps`; hồi hai số bằng nhau (đều 0.01), ai bấm
  `-` xuống bước nhỏ nhất rồi nhấn một phím từ trạng thái đứng sẽ ra đúng 0.01,
  trượt phép `>` ngặt, và lệnh **không bao giờ được gửi** — trên link hoàn hảo.
- **X** stop ngay lập tức
- Khi decay chạm 0, heartbeat gửi một lệnh `Move(0,0,0)` tường minh rồi mới im
  — không để robot trôi theo lệnh cũ.

  > **Giả định chưa kiểm chứng.** Nhịp re-send 20Hz được chọn cho một "firmware
  > watchdog ~500ms", nhưng mọi lệnh gửi đi đều kèm `continous_move=True`, mà
  > upstream `unitree_sdk2py` dịch thành `duration = 864000s` (10 ngày) — tức
  > robot **latch** vận tốc và không có watchdog nào để nuôi. Nếu đúng vậy thì
  > re-send chỉ là dự phòng, còn thứ thực sự quan trọng là lệnh `Move(0,0,0)`
  > kia phải được giao. Cần kiểm tra source SDK trên máy điều khiển robot trước
  > khi tin vào một trong hai cách hiểu; SDK không cài trên máy dev nên chưa
  > xác minh được.

### Màn hình WALK

```text
FSM    4  (stand)
       NOT READY — press 5 (walk/ready); WASD does nothing here
cycle  1(damp) → 4(stand) → 500(walk/ready)

vx     +0.00 m/s  [------|------]  W/S
vy     +0.00 m/s  [------|------]  A/D
omega  +0.00 r/s  [------|------]  Q/E

step   0.05  (+/- to adjust)

        [W fwd]
[A left] [X stop] [D right]
        [S back]

msg  FSM 500 (walk/ready) requested…
fsm  FSM → 500 (walk/ready)
```

Dòng banner dưới `FSM` là thứ quan trọng nhất màn hình này: `READY TO WALK`,
`NOT READY — press 5` (đảo màu), hoặc `FSM UNKNOWN`. Không có nó thì manh mối
duy nhất cho việc WASD sẽ bị bỏ qua là một con số FSM hai chữ số, mà người đọc
"4 (stand)" chẳng có lý do gì để nối nó với "phím đi bộ không ăn".

Dòng `fsm` là kết quả thật của lần bấm f/1/3/4/5 gần nhất (gửi bất đồng bộ).

---

## Tùy chỉnh

| Flag            | Default            |
| --------------- | ------------------ |
| `--max-speed`   | 20 rad/s (teleop)  |
| `--hz`          | 250                |
| `--kp` / `--kd` | 80 / 3             |
| `--step`        | 0.04 rad           |
| `--max-delta`   | 0.08 rad / lần bấm |
| `--play-ramp`   | 1.5 s              |
| `--play-hold`   | 1.0 s              |

## Thoát an toàn

1. Bấm **ESC**
2. Walk dừng trước: heartbeat tắt, rồi `StopMove()`
3. ARM mode: chờ log `Safe release` … `weight=0`
4. Không Ctrl+C giữa release nếu tránh được; `finally` vẫn cố safe-stop

Hai bước walk/arm nằm trong hai khối `try` riêng — lỗi ở bước này không được
phép nuốt mất bước kia. Nếu thread heartbeat chưa kịp thoát khỏi RPC đang chờ,
`StopMove()` được gửi **lần thứ hai** sau khi đợi nó xong: lệnh `Move()` cuối
của thread đó có thể về đích *sau* `StopMove()` đầu tiên và robot đi tiếp.

Khi đang `p` play chuỗi, **ESC** hủy được ngay cả giữa lúc ramp — cánh tay dừng
tại chỗ chứ không chạy nốt tới pose đích.

Xem thêm: [JOINT_CONTROL.md](JOINT_CONTROL.md) · [POSES_SEQUENCES.md](POSES_SEQUENCES.md)
