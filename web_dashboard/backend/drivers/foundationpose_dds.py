"""
drivers/foundationpose_dds.py — Đọc pose vật thể đang bám từ
foundationpose.service (unitreeg1_ws) qua DDS, KHÔNG qua file.

Kiến trúc mới (2026-08, xem unitreeg1_ws/docs/FOUNDATIONPOSE_DDS_SERVICE.md):
service chạy tách biệt hoàn toàn (tiến trình CUDA riêng, venv riêng), publish
qua 3 topic ROS 2 tiêu chuẩn:

    rt/foundationpose/status              — String_ JSON, heartbeat 2 Hz:
                                            model_state/session_state/
                                            pose_valid/...
    rt/foundationpose/pose                — String_ JSON kèm matrix
                                            camera_T_object 4x4, publish cùng
                                            nhịp pipeline (~3 Hz) khi tracking
    rt/foundationpose/overlay/compressed  — CompressedImage (JPEG) đã vẽ sẵn
                                            trục pose + mask, RGB ghép depth —
                                            publish bất cứ khi nào camera đang
                                            subscribe (kể cả lúc mất dấu vật
                                            thể — giúp NGƯỜI XEM tự biết camera
                                            đang thấy gì mà không cần hỏi qua
                                            CLI foundationposectl.py)

Module này CHỈ subscribe (đọc), giống hệt cách livox_ros2.py đọc point cloud
— dùng CHUNG factory/entity_lock của drivers/dds.py, không mở kết nối DDS
riêng. KHÔNG publish control (start/reset/stop) — việc đó vẫn dùng
foundationposectl.py trên unitreeg1_ws, xem docstring module cho phạm vi.
KHÔNG mở RealSense, KHÔNG import Torch/YOLOE/FoundationPose, KHÔNG gửi signal
gì cho worker — đúng yêu cầu "dashboard side" trong doc trên.

Std_msgs/String đã có sẵn trong unitree_sdk2py (unitree_sdk2py.idl.std_msgs
.msg.dds_.String_). sensor_msgs/CompressedImage thì KHÔNG có sẵn — tự khai
IDL giống hệt drivers/d435i_depth/aligned_rgbd_subscriber.py's
_build_idl_types() (copy nguyên schema, đã kiểm chứng chạy đúng cho đúng kiểu
CompressedImage này rồi) — kể cả điểm quan trọng: KHÔNG được có
`from __future__ import annotations` trong file này, xem comment ở
_build_idl_types() dưới đây.
"""

import json
import math
import os
import threading
import time
from dataclasses import dataclass
from typing import Optional, Tuple

import numpy as np

TOPIC_STATUS = "rt/foundationpose/status"
TOPIC_POSE = "rt/foundationpose/pose"
TOPIC_OVERLAY = "rt/foundationpose/overlay/compressed"
TOPIC_CONTROL = "rt/foundationpose/control"

# 4 lệnh service hiểu (xem doc "Dashboard commands"). Driver chấp nhận cả 4
# cho đúng hợp đồng DDS, nhưng API (foundationpose_api.py) hiện CHỈ mount
# "start" (bắt đầu track) và "reset" (đăng ký lại pose đang track) — 2 nút
# trên CameraPanel.jsx. "stop" vẫn để foundationposectl.py làm (chưa có nhu
# cầu nút Stop trên dashboard).
VALID_COMMANDS = {"start", "reset", "stop", "status"}
QUEUE_DEPTH = 1  # chỉ cần bản mới nhất, xem doc "queue depth 1 for pose/overlay data"

# Quá tuổi này thì coi như dữ liệu cũ/service đã dừng — đúng ngưỡng doc nêu
# ("Treat status as unavailable when its timestamp is more than two seconds
# old"). Áp dụng cho status/pose; overlay dùng riêng OVERLAY_STALE_S (ảnh vẫn
# hữu ích để xem ngay cả khi hơi cũ một nhịp, không cần khắt khe như pose).
STALE_S = 2.0
OVERLAY_STALE_S = 3.0

# (2026-08-19) Không giữ subscriber sống suốt đời process như d435i_depth —
# service ngoài (foundationpose.service) publish overlay LIÊN TỤC khi có ai
# subscribe (xem docstring module), nên cứ subscribe không cần thiết là tốn
# CPU/GIL vô ích ở camera_process.py (cùng lý do RGB/Depth từng phải tách
# process riêng). CHỈ start() khi có client thật đang gọi get_pose()/
# get_overlay_jpeg() (touch() lười), tự stop() sau IDLE_STOP_S giây không ai
# touch() nữa — touch() lần xem tiếp theo start() lại ngay (không cần chờ gì).
IDLE_STOP_S = float(os.environ.get("FOUNDATIONPOSE_IDLE_STOP_S", "15"))

# --- (2026-08-22) Watchdog AUTO-RESET khi YOLO và FoundationPose lệch nhau ---
#
# Hiện tượng quan sát được: YOLO segmentation vẫn đúng (mask bám thùng), nhưng
# pose FoundationPose KHÔNG theo — khung wireframe/trục đứng yên ở chỗ cũ dù
# thùng đã di chuyển, và pipeline vẫn tự báo state="tracking" + pose_valid.
# Người dùng phải bấm Reset tay mỗi lần vậy. Watchdog dưới đây so sánh TÂM
# vùng YOLO thấy (yolo_bbox_norm) với tâm vật thể theo pose (chiếu pinhole
# position_m qua intrinsics D435i cùng tiến trình): lệch quá
# AUTO_RESET_MAX_DIV (tỉ lệ bề rộng ảnh) TRONG SUỐT AUTO_RESET_CONFIRM nhịp
# liên tiếp (~0.3s/nhịp) thì tự publish lệnh "reset" (đăng ký lại — y hệt nút
# Reset trên CameraPanel). Cooldown sau mỗi lần reset để registration kịp chạy
# và không dội lệnh. Chỉ can thiệp khi pipeline KHÔNG đang tự phục hồi
# (reacquiring/registering/lost/out_of_view thì bỏ qua — nó đã tự làm) và khi
# tin cậy YOLO đủ cao (dưới ngưỡng thì bbox có thể là báo nhiễu, reset theo
# đó chỉ tổ đăng ký sai).
AUTO_RESET_ENABLED = os.environ.get("FOUNDATIONPOSE_AUTO_RESET", "1").lower() not in ("0", "false")
AUTO_RESET_MAX_DIV = float(os.environ.get("FOUNDATIONPOSE_AUTO_RESET_MAX_DIVERGENCE", "0.12"))
AUTO_RESET_CONFIRM = int(os.environ.get("FOUNDATIONPOSE_AUTO_RESET_CONFIRM_SAMPLES", "6"))
AUTO_RESET_COOLDOWN_S = float(os.environ.get("FOUNDATIONPOSE_AUTO_RESET_COOLDOWN_S", "8"))
AUTO_RESET_MIN_CONF = float(os.environ.get("FOUNDATIONPOSE_AUTO_RESET_MIN_CONF", "0.4"))
_AUTO_RESET_POLL_S = 0.3
# Pipeline đang TỰ phục hồi — watchdog không can thiệp các trạng thái này.
_AUTO_RESET_SKIP_STATES = {"acquiring", "registering", "reacquiring", "lost",
                           "out_of_view"}

_auto_reset_count = 0
_auto_reset_last_div: Optional[float] = None
_auto_reset_thread: Optional[threading.Thread] = None

_lock = threading.Lock()
_status: Optional[dict] = None
_status_ts: float = 0.0
_pose: Optional[dict] = None
_pose_ts: float = 0.0
_pose_seq: int = 0
_overlay_bytes: Optional[bytes] = None
_overlay_ts: float = 0.0
_overlay_event = threading.Event()  # set() ở _on_overlay — cho overlay_mjpeg_frames() chờ theo sự kiện thay vì poll sleep()

_status_sub = None
_pose_sub = None
_overlay_sub = None
_control_pub = None
_control_seq = 0
_String_cls = None  # gán ở _reader_thread (chỉ import được sau dds.ensure_sdk_path()) — khai None ở đây để send_command() kiểm tra sẵn sàng được mà không NameError khi subscriber CHƯA từng chạy lần nào
_thread: Optional[threading.Thread] = None
_stop_event = threading.Event()
_iface_configured: Optional[str] = None
_last_touch: float = 0.0

# 2026-08-27 (chẩn đoán tạm — "Searching for box…" kéo dài 5-7s liên tục lúc
# đang align, dù state_since của service THẬT không đổi suốt lúc đó, tức
# service không hề rời "tracking"): log CẠNH (chỉ lúc running true->false và
# false->true), in kèm status_age/pose_age/status thật nhận được, để xác định
# đây là subscriber DDS của dashboard bị gián đoạn nhận message, hay service
# thật sự báo pose_valid=False. Thuần print(), không đổi hành vi — xoá sau
# khi xác định xong nguyên nhân.
_diag_was_running: Optional[bool] = None
_diag_drop_since: float = 0.0


def _on_status(msg):
    global _status, _status_ts
    try:
        data = json.loads(msg.data)
    except (ValueError, TypeError):
        return
    with _lock:
        _status = data
        _status_ts = time.monotonic()


def _on_pose(msg):
    global _pose, _pose_ts, _pose_seq
    try:
        data = json.loads(msg.data)
    except (ValueError, TypeError):
        return
    with _lock:
        _pose = data
        _pose_ts = time.monotonic()
        _pose_seq += 1


def _on_overlay(msg):
    global _overlay_bytes, _overlay_ts
    with _lock:
        # bytes(list[int]) — cùng fast-path CPython đã đo nhanh hơn hẳn
        # np.asarray trên list số nguyên nhỏ, xem drivers/livox_ros2.py.
        _overlay_bytes = bytes(msg.data)
        _overlay_ts = time.monotonic()
    _overlay_event.set()


def _build_idl_types():
    """Khai IDL sensor_msgs/CompressedImage — unitree_sdk2py KHÔNG có sẵn
    (khác std_msgs/String_ đã có). Copy NGUYÊN schema từ
    drivers/d435i_depth/aligned_rgbd_subscriber.py's _build_idl_types(), đã
    chạy đúng trong dashboard này cho đúng kiểu CompressedImage_ này rồi.

    QUAN TRỌNG (giữ nguyên comment gốc): file này KHÔNG được có
    `from __future__ import annotations` — PEP 563 biến annotation kiểu
    `stamp: RosTime` thành CHUỖI "RosTime", cyclonedds resolve chuỗi đó qua
    globals() của MODULE nên không thấy được biến cục bộ trong hàm này →
    lỗi "Type X ... cannot be resolved" (đã gặp thật ở file gốc).
    """
    from cyclonedds.idl import IdlStruct
    import cyclonedds.idl.types as types

    @dataclass
    class RosTime(IdlStruct, typename="builtin_interfaces::msg::dds_::Time_"):
        sec: types.int32
        nanosec: types.uint32

    @dataclass
    class Header(IdlStruct, typename="std_msgs::msg::dds_::Header_"):
        stamp: RosTime
        frame_id: str

    @dataclass
    class CompressedImage(IdlStruct, typename="sensor_msgs::msg::dds_::CompressedImage_"):
        header: Header
        format: str
        data: types.sequence[types.uint8]

    return CompressedImage


def _reader_thread(iface: Optional[str]):
    from drivers import dds

    if iface:
        for _ in range(30):
            if _stop_event.is_set():
                return
            ok, err = dds.ensure_factory(iface)
            if ok:
                break
            _stop_event.wait(1.0)
        else:
            print(f"[foundationpose] DDS factory chưa sẵn sàng trên {iface}: {err}")
            return
    else:
        for _ in range(30):
            if _stop_event.is_set():
                return
            if dds._factory_iface is not None:
                break
            _stop_event.wait(1.0)
        else:
            print("[foundationpose] DDS factory chưa được init — bỏ qua")
            return

    dds.ensure_sdk_path()
    try:
        from unitree_sdk2py.core.channel import ChannelPublisher, ChannelSubscriber
        from unitree_sdk2py.idl.std_msgs.msg.dds_ import String_
    except ImportError as e:
        print(f"[foundationpose] unitree_sdk2py not available: {e}")
        return

    global _String_cls
    _String_cls = String_
    CompressedImage = _build_idl_types()

    global _status_sub, _pose_sub, _overlay_sub, _control_pub
    try:
        with dds.entity_lock:
            _status_sub = ChannelSubscriber(TOPIC_STATUS, String_)
            _status_sub.Init(_on_status, QUEUE_DEPTH)
            _pose_sub = ChannelSubscriber(TOPIC_POSE, String_)
            _pose_sub.Init(_on_pose, QUEUE_DEPTH)
            _overlay_sub = ChannelSubscriber(TOPIC_OVERLAY, CompressedImage)
            _overlay_sub.Init(_on_overlay, QUEUE_DEPTH)
            _control_pub = ChannelPublisher(TOPIC_CONTROL, String_)
            _control_pub.Init()
        print(f"[foundationpose] subscribed to {TOPIC_STATUS} + {TOPIC_POSE} + {TOPIC_OVERLAY}, "
              f"publisher ready on {TOPIC_CONTROL}")
    except Exception as e:
        print(f"[foundationpose] subscribe error: {e}")
        return

    # KHÔNG chờ mãi tới khi stop() nữa (khác bản gốc) — tự thoát khi idle quá
    # IDLE_STOP_S giây không ai touch() (xem docstring IDLE_STOP_S), để
    # start() lười lần touch() kế tiếp subscribe lại. _close_subs() dùng
    # chung với stop() nhưng KHÔNG join() ở đây — thread không tự join chính
    # nó được (RuntimeError), stop() gọi từ tiến trình khác mới join.
    while not _stop_event.is_set():
        if time.monotonic() - _last_touch > IDLE_STOP_S:
            print(f"[foundationpose] idle {IDLE_STOP_S:.0f}s không ai xem — "
                  f"tự ngắt subscribe DDS (touch() lần xem tiếp theo start() lại)")
            _close_subs()
            global _thread, _status, _pose, _overlay_bytes
            _thread = None
            with _lock:
                _status = None
                _pose = None
                _overlay_bytes = None
            return
        _stop_event.wait(1.0)


def _close_subs():
    global _status_sub, _pose_sub, _overlay_sub
    status_sub, _status_sub = _status_sub, None
    pose_sub, _pose_sub = _pose_sub, None
    overlay_sub, _overlay_sub = _overlay_sub, None
    for sub in (status_sub, pose_sub, overlay_sub):
        if sub is not None:
            try:
                sub.Close()
            except Exception:
                pass


def configure(iface: Optional[str] = None) -> None:
    """Ghi nhớ iface cho touch() dùng lúc start() lười — gọi 1 LẦN lúc
    camera_process khởi động. KHÔNG tự start() subscriber ở đây (xem
    IDLE_STOP_S docstring) — chỉ thật sự subscribe khi touch() đầu tiên."""
    global _iface_configured
    _iface_configured = iface
    _ensure_auto_reset_thread()


def _camera_intrinsics():
    """(fx, fy, cx, cy, width, height) từ subscriber D435i CÙNG tiến trình
    (camera_process.py chạy cả hai driver) — xem d435i_depth's
    get_camera_intrinsics(). None nếu chưa có camera_info (chưa thấy frame
    nào / realsense service chưa lên) — caller tự bỏ qua nhịp kiểm tra."""
    try:
        from drivers import d435i_depth
        info = d435i_depth.get_camera_intrinsics()
    except Exception:
        return None
    if not info:
        return None
    try:
        fx, fy = float(info["fx"]), float(info["fy"])
        cx, cy = float(info["cx"]), float(info["cy"])
        width, height = int(info["width"]), int(info["height"])
    except (KeyError, TypeError, ValueError):
        return None
    if not fx or not fy or not width or not height:
        return None
    return fx, fy, cx, cy, width, height


def _pose_yolo_divergence() -> Optional[float]:
    """Tỉ lệ lệch tâm (chia bề rộng ảnh, 0-1+) giữa FoundationPose và YOLO.

    Tâm pose: chiếu pinhole position_m (hệ OPTICAL — xem docstring get_pose())
    u = fx·X/Z + cx. Tâm YOLO: trung điểm yolo_bbox_norm nhân kích thước ảnh.
    None khi không đủ điều kiện đánh giá (dữ liệu cũ, pipeline đang tự phục
    hồi, tin cậy YOLO thấp, thiếu bbox/intrinsics...) — KHÔNG phải 0.
    """
    now = time.monotonic()
    with _lock:
        status_ok = (_status is not None and now - _status_ts <= STALE_S
                     and bool(_status.get("pose_valid")))
        pose, pose_age = _pose, now - _pose_ts
    if not status_ok or pose is None or pose_age > STALE_S or not pose.get("valid"):
        return None

    diagnostic = pose.get("diagnostic") or {}
    state = diagnostic.get("tracking_state")
    if state and str(state).lower() in _AUTO_RESET_SKIP_STATES:
        return None   # pipeline đang tự reacquire/đăng ký lại — đừng đụng vào
    conf = diagnostic.get("yolo_confidence")
    if conf is None or float(conf) < AUTO_RESET_MIN_CONF:
        return None
    bbox = diagnostic.get("yolo_bbox_norm")

    matrix = pose.get("matrix")
    if not (isinstance(bbox, list) and len(bbox) == 4) or not matrix or len(matrix) != 4:
        return None
    cam = _camera_intrinsics()
    if cam is None:
        return None
    fx, fy, cx_px, cy_px, width, height = cam

    z = float(matrix[2][3])
    if z <= 0.05:
        return None   # tại/sau mặt phẳng camera — chiếu vô nghĩa
    u_fp = fx * float(matrix[0][3]) / z + cx_px
    v_fp = fy * float(matrix[1][3]) / z + cy_px
    x0, y0, x1, y1 = (float(v) for v in bbox)
    u_yolo = (x0 + x1) / 2 * width
    v_yolo = (y0 + y1) / 2 * height
    return math.hypot(u_fp - u_yolo, v_fp - v_yolo) / width


def _auto_reset_loop():
    """Nhịp kiểm tra lệch YOLO↔FoundationPose; lệch dai dẳng thì tự reset.

    CỐ Ý KHÔNG gọi get_pose()/touch(): watchdog phải im lặng khi không ai
    đang xem (đúng cơ chế IDLE_STOP_S — nếu touch() ở đây thì subscriber sẽ
    sống mãi kể cả khi không có client nào). Chỉ send_command("reset") lúc
    THẬT SỰ reset mới chạm vào touch().
    """
    global _auto_reset_count, _auto_reset_last_div
    consecutive = 0
    next_allowed_at = 0.0
    while True:
        time.sleep(_AUTO_RESET_POLL_S)
        div = _pose_yolo_divergence()
        _auto_reset_last_div = div
        if div is None or div <= AUTO_RESET_MAX_DIV:
            consecutive = 0
            continue
        now = time.monotonic()
        if now < next_allowed_at:
            continue          # đang cooldown sau lần auto-reset trước
        consecutive += 1
        if consecutive < AUTO_RESET_CONFIRM:
            continue          # chưa dai đủ — có thể chỉ là chuyển động nhanh
        consecutive = 0
        next_allowed_at = now + AUTO_RESET_COOLDOWN_S
        _auto_reset_count += 1
        print(f"[foundationpose] auto-reset #{_auto_reset_count}: YOLO lệch pose "
              f"{div * 100:.0f}% bề rộng ảnh (> {AUTO_RESET_MAX_DIV * 100:.0f}%) "
              f"trong {AUTO_RESET_CONFIRM} nhịp liên tiếp — gửi lệnh reset")
        send_command("reset")


def _ensure_auto_reset_thread():
    global _auto_reset_thread
    if not AUTO_RESET_ENABLED or _auto_reset_thread is not None:
        return
    _auto_reset_thread = threading.Thread(
        target=_auto_reset_loop, daemon=True, name="foundationpose-auto-reset",
    )
    _auto_reset_thread.start()


def touch() -> None:
    """Báo còn client đang xem — gọi ở get_pose()/get_overlay_jpeg() (mọi
    route + mỗi khung MJPEG đều đi qua 2 hàm này). start() lười nếu subscriber
    chưa chạy; reset đồng hồ idle để _reader_thread không tự ngắt giữa lúc
    đang xem."""
    global _last_touch
    _last_touch = time.monotonic()
    start(_iface_configured)


def start(iface: Optional[str] = None) -> bool:
    """Subscribe status+pose trong thread nền. Gọi lại lần 2 là no-op."""
    global _thread, _last_touch
    if _thread is not None and _thread.is_alive():
        return True
    _last_touch = time.monotonic()
    _stop_event.clear()
    _thread = threading.Thread(
        target=_reader_thread, args=(iface,), daemon=True, name="foundationpose-dds",
    )
    _thread.start()
    return True


def stop():
    global _thread, _status, _pose, _overlay_bytes
    _stop_event.set()
    _close_subs()
    if _thread is not None and _thread is not threading.current_thread():
        _thread.join(timeout=2.0)
    _thread = None
    with _lock:
        _status = None
        _pose = None
        _overlay_bytes = None


def send_command(command: str, timeout_s: float = 3.0) -> dict:
    """Publish 1 lệnh lên rt/foundationpose/control (JSON qua std_msgs/String,
    xem doc "Control message" — {"command": ..., "command_id": ...}). Dùng
    cho nút Reset (đăng ký lại pose) ở CameraPanel.jsx — xem VALID_COMMANDS ở
    trên cho phạm vi (CHỈ "reset" mount ở foundationpose_api.py, start/stop
    vẫn để foundationposectl.py làm).

    touch() trước để đảm bảo subscriber (+ control publisher) đã/đang
    start() — chờ tối đa timeout_s giây nếu publisher chưa kịp Init() xong
    (vừa touch() lần đầu, thread nền chưa chạy tới đoạn tạo ChannelPublisher).
    KHÔNG chờ status.last_command_id khớp ở đây — dashboard chỉ cần BẮN lệnh,
    xác nhận qua status/pose poll sẵn có ở CameraPanel.jsx (round-trip đồng bộ
    chờ ack là quá mức cần cho một nút bấm)."""
    if command not in VALID_COMMANDS:
        return {"ok": False, "error": f"lệnh không hợp lệ: {command!r}"}
    touch()
    deadline = time.monotonic() + timeout_s
    while _control_pub is None or _String_cls is None:
        if time.monotonic() > deadline:
            return {"ok": False, "error": "control publisher chưa sẵn sàng (DDS/service chưa kết nối) — thử lại sau vài giây"}
        time.sleep(0.05)
    global _control_seq
    with _lock:
        _control_seq += 1
        command_id = f"dashboard-{int(time.time())}-{_control_seq}"
    try:
        _control_pub.Write(_String_cls(data=json.dumps({"command": command, "command_id": command_id})))
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    return {"ok": True, "command": command, "command_id": command_id}


def wait_for_command_ack(command_id: str, timeout_s: float = 5.0, stop_event=None) -> dict:
    """Wait for the service heartbeat that acknowledges one control command."""
    touch()
    deadline = time.monotonic() + max(0.1, timeout_s)
    while time.monotonic() < deadline:
        if stop_event is not None and stop_event.is_set():
            return {"ok": False, "stopped": True, "error": "đã dừng chờ xác nhận FoundationPose"}
        with _lock:
            status = dict(_status) if isinstance(_status, dict) else None
            status_age = time.monotonic() - _status_ts
        if status and status_age <= STALE_S and status.get("last_command_id") == command_id:
            error = str(status.get("last_error") or "").strip()
            if error:
                return {"ok": False, "error": error, "status": status}
            return {"ok": True, "status": status}
        if stop_event is not None:
            stop_event.wait(0.05)
        else:
            time.sleep(0.05)
    return {
        "ok": False,
        "error": f"dịch vụ FoundationPose không xác nhận lệnh {command_id}",
    }


def _rotation_to_quaternion_xyzw(r: np.ndarray) -> Tuple[float, float, float, float]:
    """3x3 rotation -> [x,y,z,w] chuẩn hoá (thuật toán trace chuẩn, đủ 4
    nhánh cho ổn định số — cùng công thức đã dùng lúc đọc tay pose để dựng
    Artifact trước đó trong phiên này)."""
    tr = float(np.trace(r))
    if tr > 0:
        s = math.sqrt(tr + 1.0) * 2
        qw = 0.25 * s
        qx = (r[2, 1] - r[1, 2]) / s
        qy = (r[0, 2] - r[2, 0]) / s
        qz = (r[1, 0] - r[0, 1]) / s
    elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
        s = math.sqrt(1.0 + r[0, 0] - r[1, 1] - r[2, 2]) * 2
        qw = (r[2, 1] - r[1, 2]) / s
        qx = 0.25 * s
        qy = (r[0, 1] + r[1, 0]) / s
        qz = (r[0, 2] + r[2, 0]) / s
    elif r[1, 1] > r[2, 2]:
        s = math.sqrt(1.0 + r[1, 1] - r[0, 0] - r[2, 2]) * 2
        qw = (r[0, 2] - r[2, 0]) / s
        qx = (r[0, 1] + r[1, 0]) / s
        qy = 0.25 * s
        qz = (r[1, 2] + r[2, 1]) / s
    else:
        s = math.sqrt(1.0 + r[2, 2] - r[0, 0] - r[1, 1]) * 2
        qw = (r[1, 0] - r[0, 1]) / s
        qx = (r[0, 2] + r[2, 0]) / s
        qy = (r[1, 2] + r[2, 1]) / s
        qz = 0.25 * s
    return qx, qy, qz, qw


# Worker (foundationpose_dds.py --service-worker) publish status định kỳ; nếu
# quá lâu không có status mới coi như worker service đã chết — UI hiện
# "không check được" thay vì treo số liệu cũ.
WORKER_ALIVE_S = 10.0


def _yolo_fields(status: Optional[dict], status_age: float) -> dict:
    """Trích trạng thái YOLO từ status json của worker để UI CHECK được việc
    detect KỂ CẢ khi FoundationPose đang không track — trước đây get_pose()
    trả {"running": False} trơn trên mọi nhánh lỗi nên panel không có gì để
    hiển thị ("đặt thùng trước camera rồi mà sao không thấy segment?").

    Trả về: worker_alive, yolo_detected, yolo_miss_count, yolo_age_ms (ms kể
    từ lần detect cuối theo đồng hồ của worker)."""
    if not isinstance(status, dict):
        return {"worker_alive": False}
    out = {
        "worker_alive": status_age <= WORKER_ALIVE_S,
        "yolo_detected": status.get("last_yolo_result") == "detected",
        "yolo_miss_count": status.get("yolo_miss_count"),
    }
    ts = status.get("timestamp")
    yt = status.get("last_yolo_timestamp")
    if isinstance(ts, (int, float)) and isinstance(yt, (int, float)):
        out["yolo_age_ms"] = round(max(0.0, (ts - yt) * 1000.0), 1)
    return out


def _diag_log_running_edge(running: bool, drop_reason: Optional[str],
                            status: Optional[dict], status_age: float,
                            pose_age: float) -> None:
    """CHẨN ĐOÁN TẠM (xem comment ở _diag_was_running) — chỉ log lúc running
    ĐỔI (true->false hoặc false->true), kèm status thật (state/tracking_state/
    state_since) để so với latest_status.json trên robot: nếu state thật vẫn
    "tracking" suốt lúc running=False bên dashboard, xác nhận đây là gián
    đoạn subscriber, không phải service thật mất track."""
    global _diag_was_running, _diag_drop_since
    if _diag_was_running is None:
        _diag_was_running = running
        return
    if running == _diag_was_running:
        return
    now_wall = time.time()
    if not running:
        _diag_drop_since = now_wall
        real_state = (status or {}).get("state")
        real_tracking_state = (status or {}).get("tracking_state")
        real_state_since = (status or {}).get("state_since")
        print(
            f"[foundationpose] DIAG running True->False: {drop_reason} | "
            f"status_age={status_age:.2f}s pose_age={pose_age:.2f}s | "
            f"real_status.state={real_state!r} tracking_state={real_tracking_state!r} "
            f"state_since={real_state_since!r} (now={now_wall:.1f})",
            flush=True,
        )
    else:
        downtime = now_wall - _diag_drop_since if _diag_drop_since else float("nan")
        print(
            f"[foundationpose] DIAG running False->True: recovered after "
            f"{downtime:.2f}s downtime",
            flush=True,
        )
    _diag_was_running = running


def get_pose() -> dict:
    """{"running": bool, "position_m": [x,y,z], "quaternion_xyzw": [x,y,z,w],
    "pose_seq": int, "yolo_confidence": float|None, "detector": str|None,
    "tracking_state": str|None,
    "yolo_bbox_norm": [x0,y0,x1,y1]|None, "yolo_contour_norm": [[x,y],...]|None}.

    "running" ĐÚNG khi VÀ CHỈ KHI: status còn mới (<=STALE_S) VÀ
    status.pose_valid VÀ pose message còn mới (<=STALE_S) VÀ pose.valid —
    đúng yêu cầu doc ("The dashboard should require both pose.valid and the
    latest status.pose_valid"). Thiếu bất kỳ điều kiện nào thì trả
    running=False, KHÔNG trả toạ độ cũ — frontend (FoundationPoseObject3D.jsx)
    tự ẩn vật thể khi running=False, không vẽ nhầm vị trí cũ.

    yolo_confidence/detector/tracking_state/yolo_bbox_norm/yolo_contour_norm:
    đọc từ pose message's "diagnostic" (foundationpose_service.py's
    _publish_pose() gắn kèm — CÙNG topic rt/foundationpose/pose, không phải
    topic riêng — trước đây module này chỉ lấy "matrix"/"valid", bỏ qua
    "diagnostic" nên phần hiển thị "đã detect bằng YOLO với độ tin cậy bao
    nhiêu" trên camera visual không có gì để vẽ).

    yolo_bbox_norm: khung chữ nhật quanh mask, CHUẨN HOÁ 0-1 theo
    [x0,y0,x1,y1] (mask_bbox_norm() ở unitreeg1_ws). yolo_contour_norm:
    ĐƯỜNG VIỀN THẬT của mask phân đoạn (mask_contour_norm(), tối đa 40 điểm
    [x,y] đã đơn giản hoá bằng approxPolyDP) — hình dạng segmentation thật
    YOLO/YOLOE nhận ra, chính xác hơn hẳn hộp chữ nhật, dashboard nên ưu tiên
    vẽ contour, chỉ dùng bbox làm phương án dự phòng nếu contour rỗng. Cả hai
    CHUẨN HOÁ theo kích thước ảnh RGB — dashboard tự nhân lại theo kích thước
    ảnh đang hiện để vẽ đúng, KHÔNG phải khung hộp theo pose (đó là
    PoseOverlayImage's drawPoseOverlay, một khung KHÁC). None nếu field đó
    thiếu (vd service bản cũ chưa publish, hoặc YOLO đang "miss" không có
    mask).
    """
    touch()
    now = time.monotonic()
    with _lock:
        status, status_age = _status, now - _status_ts
        pose, pose_age = _pose, now - _pose_ts
        pose_seq = _pose_seq

    running = True
    drop_reason = None
    if status is None or status_age > STALE_S or not status.get("pose_valid"):
        running = False
        drop_reason = (
            "status=None" if status is None else
            f"status_age={status_age:.2f}s>{STALE_S}s" if status_age > STALE_S else
            "status.pose_valid=False"
        )
    elif pose is None or pose_age > STALE_S or not pose.get("valid"):
        running = False
        drop_reason = (
            "pose=None" if pose is None else
            f"pose_age={pose_age:.2f}s>{STALE_S}s" if pose_age > STALE_S else
            "pose.valid=False"
        )
    else:
        matrix = pose.get("matrix")
        if not matrix or len(matrix) != 4:
            running = False
            drop_reason = "pose.matrix missing/malformed"

    _diag_log_running_edge(running, drop_reason, status, status_age, pose_age)

    if not running:
        return {"running": False, **_yolo_fields(status, status_age)}

    matrix = pose.get("matrix")

    m = np.array(matrix, dtype=np.float64)
    position_m = [round(float(v), 6) for v in m[:3, 3]]
    qx, qy, qz, qw = _rotation_to_quaternion_xyzw(m[:3, :3])
    quaternion_xyzw = [round(v, 6) for v in (qx, qy, qz, qw)]

    diagnostic = pose.get("diagnostic") or {}
    return {
        "running": True,
        "position_m": position_m,
        "quaternion_xyzw": quaternion_xyzw,
        "pose_seq": pose_seq,
        "yolo_confidence": diagnostic.get("yolo_confidence"),
        "detector": diagnostic.get("detector"),
        "tracking_state": diagnostic.get("tracking_state"),
        "yolo_bbox_norm": diagnostic.get("yolo_bbox_norm"),
        "yolo_contour_norm": diagnostic.get("yolo_contour_norm"),
        # Trạng thái YOLO từ status json (xem _yolo_fields) — cùng nguồn với
        # các nhánh running=False để UI hiển thị nhất quán.
        **_yolo_fields(status, status_age),
        # Watchdog auto-reset (xem _auto_reset_loop): số lần đã TỰ gửi reset vì
        # YOLO lệch pose quá ngưỡng, và tỉ lệ lệch lần đo gần nhất (None = không
        # đủ điều kiện đánh giá). UI hiện để người dùng biết reset đã tự chạy.
        "auto_reset_count": _auto_reset_count,
        "auto_reset_divergence": (
            round(_auto_reset_last_div, 3) if _auto_reset_last_div is not None else None
        ),
    }


def get_overlay_jpeg() -> Optional[bytes]:
    """JPEG mới nhất từ rt/foundationpose/overlay/compressed, hoặc None nếu
    chưa có/đã cũ. KHÔNG gắn điều kiện pose_valid/status như get_pose() —
    ảnh vẫn hữu ích để NGƯỜI XEM tự thấy camera đang thấy gì kể cả lúc mất
    dấu vật thể (đúng lý do thêm tính năng này: tự chẩn đoán thay vì phải hỏi
    qua foundationposectl.py mỗi lần)."""
    touch()
    now = time.monotonic()
    with _lock:
        data, age = _overlay_bytes, now - _overlay_ts
    if data is None or age > OVERLAY_STALE_S:
        return None
    return data


def overlay_mjpeg_frames(max_fps: float = 5.0):
    """Generator multipart MJPEG từ overlay cache — cùng _mjpeg_part() và
    kiểu generator mà drivers/d435i_depth/mjpeg.py đã dùng cho RGB/Depth, để
    frontend dùng lại nguyên <img src=".../mjpeg"> thay vì phải tự poll.

    Chờ theo _overlay_event thay vì time.sleep(interval) mù — khung mới tới
    (pipeline ~3Hz, xem docstring module) được đẩy ra gần như ngay lập tức
    thay vì đợi thêm tới interval kế tiếp; timeout=interval giữ nguyên vai trò
    cũ (trần chờ) khi service tạm ngưng publish (mất dấu vật thể vẫn publish,
    xem get_overlay_jpeg(), nên timeout hiếm khi cần tới trừ lúc service tắt
    hẳn). touch() mỗi vòng — giữ subscriber sống đúng lúc còn client đang mở
    kết nối MJPEG này (xem IDLE_STOP_S/_reader_thread)."""
    from drivers.d435i_depth.mjpeg import _mjpeg_part

    interval = 1.0 / max(0.1, max_fps)
    last = None
    while True:
        touch()
        _overlay_event.wait(timeout=interval)
        _overlay_event.clear()
        jpg = get_overlay_jpeg()
        if jpg is not None and jpg is not last:
            last = jpg
            yield _mjpeg_part(jpg)
