"""
odometry.py — Vị trí robot trong world frame, đọc từ DDS.

QUAN TRỌNG — `rt/odom` KHÔNG TỒN TẠI trên G1 này. Trước đây module subscribe
đúng topic đó, subscribe "thành công" (DDS không báo lỗi khi topic không có ai
publish) rồi nhận 0 message mãi mãi. Hệ quả: get_pose() luôn valid=False, và
robot_frame rơi về nhánh "chỉ có IMU" với ox = oy = 0.0 — nên bản đồ đứng tại
(0,0), robot không bao giờ di chuyển, còn mỗi frame LiDAR lại ghi đè lên cùng
một chỗ thay vì tích luỹ như SLAM.

Liệt kê thật bằng `ddsls -t dcpspublication` trên eth0 (1050 dòng, 100 topic):
KHÔNG có `rt/odom`, `rt/lf/odom`, `rt/utlidar/robot_odom`. Các topic có pose:

    rt/odommodestate       unitree_go/SportModeState_   ~500 Hz   position+rpy
    rt/dog_odom            nav_msgs/Odometry_           ~51  Hz   odom→robot_center
    rt/lf/odommodestate    unitree_go/SportModeState_   ~20  Hz
    rt/sportmodestate      unitree_hg/SportModeState_   0 msg (không publish)

Đo trực tiếp: cả hai nguồn cho cùng số (0.4728, −0.9144, 0.7221) — tức chúng là
hai mặt của cùng một odometry, KHÁC 0 rõ ràng, chứng minh robot vẫn có pose và
lỗi nằm ở tên topic chứ không ở giải thuật mapping.

Chọn `rt/dog_odom` làm chính: cùng kiểu nav_msgs/Odometry_ nên khớp callback
sẵn có, và 51 Hz là vừa — `rt/odommodestate` 500 Hz sẽ nướng CPU cho một giá trị
mà occupancy_2d chỉ đọc 10 lần/giây. Vẫn subscribe `rt/odommodestate` làm dự
phòng, chỉ dùng khi dog_odom im (firmware khác có thể bỏ một trong hai).

Lưu ý frame: child_frame_id = "robot_center", KHÔNG phải base_footprint, nên z
≈ 0.72 là tâm thân chứ không phải mặt sàn. Không ảnh hưởng gì vì robot_frame chỉ
lấy x, y, yaw rồi tự dựng chiều cao từ URDF (TORSO_IN_FOOTPRINT + MOUNT_XYZ).

Đây là mảnh cho phép occupancy_2d TÍCH LUỸ bản đồ: không có pose thì mỗi frame
LiDAR chỉ là ảnh chụp quanh robot, cộng dồn lại sẽ nhoè thành vòng tròn vô nghĩa.
"""

import math
import threading
import time
from collections import deque
from typing import Optional

# Nguồn chính — nav_msgs/Odometry_, khớp _on_odom() không cần chuyển đổi.
TOPIC_ODOM = "rt/dog_odom"
# Dự phòng — unitree_go/SportModeState_, chỉ dùng khi TOPIC_ODOM không có dữ liệu.
TOPIC_ODOM_FALLBACK = "rt/odommodestate"

# Coi là mất tín hiệu nếu không có message mới trong khoảng này.
STALE_S = 1.0

# Ngưỡng "nhảy vị trí" đáng ngờ — có thể là nhiễu DDS hoặc relocalization thật
# (vd. Load Map với initial_pose khác gốc). Một mẫu nhảy > JUMP_MAX_M bị từ
# chối ngay, nhưng nếu các mẫu tiếp theo tiếp tục xác nhận cùng vị trí mới
# trong >= JUMP_CONFIRM_S liên tục thì coi là relocalization thật và chấp
# nhận — tránh đóng băng _x/_y vĩnh viễn chỉ vì một cú nhảy hợp lệ duy nhất.
JUMP_MAX_M = 0.3
JUMP_CONFIRM_S = 0.5

_lock = threading.Lock()
_x: float = 0.0
_y: float = 0.0
_z: float = 0.0
_qw: float = 1.0
_qx: float = 0.0
_qy: float = 0.0
# Gốc toạ độ: pose trả về là pose tương đối (x - origin), để "Xoá bản đồ" có
# thể đưa robot về (0,0) ngay cả khi odom thô của firmware đã tích luỹ hàng mét.
_origin_x: float = 0.0
_origin_y: float = 0.0
_origin_yaw: float = 0.0
_qz: float = 0.0
_vx: float = 0.0
_vy: float = 0.0
_vyaw: float = 0.0
# Mốc thời gian lần cuối _vx/_vy/_vyaw thực sự được cập nhật — CHỈ từ nguồn
# chính (_on_odom). Khác _latest_ts: khi fallback sportmode đang chủ động
# (xem _on_sportmode), _latest_ts vẫn tiến nhưng vận tốc bị giữ nguyên (đứng
# yên có chủ đích vì khác frame) — người dùng p["vy"] cần biết riêng số này
# có còn "tươi" hay không, tách khỏi việc pose valid hay không.
_vy_ts: float = 0.0
_latest_ts: float = 0.0
_pose_history = deque(maxlen=300)  # ~3–6 s at the normal odometry rate
_seq: int = 0
_msg_count: int = 0
_frame_id: str = ""
_child_frame_id: str = ""
# Topic đã ghi giá trị hiện tại. Cần cho quyền ưu tiên bên dưới, và để
# /odom nói được nó đang đọc từ đâu thay vì chỉ báo connected true/false.
_source: str = ""
_primary_ts: float = 0.0
# Mốc thời gian của mẫu "nhảy vị trí" đầu tiên bị từ chối liên tiếp (0 = không
# có nhảy đang chờ xác nhận). Dùng chung cho cả _on_odom và _on_sportmode vì
# cả hai cùng giữ _lock khi đọc/ghi.
_jump_since: float = 0.0

_subscriber = None
_subscriber_fb = None
_thread: Optional[threading.Thread] = None
_stop_event = threading.Event()


def _on_odom(msg):
    """nav_msgs/Odometry_ từ TOPIC_ODOM (nguồn chính)."""
    global _x, _y, _z, _qw, _qx, _qy, _qz, _vx, _vy, _vyaw
    global _latest_ts, _seq, _msg_count, _frame_id, _child_frame_id
    global _source, _primary_ts, _jump_since, _vy_ts
    try:
        p = msg.pose.pose.position
        q = msg.pose.pose.orientation
        tw = msg.twist.twist
        with _lock:
            new_x, new_y = float(p.x), float(p.y)
            jump = math.hypot(new_x - _x, new_y - _y)
            if _latest_ts > 0 and jump > JUMP_MAX_M:
                now = time.time()
                if _jump_since == 0.0:
                    _jump_since = now
                if now - _jump_since < JUMP_CONFIRM_S:
                    print(f"[odom] WARN: dog_odom position jump {jump:.3f}m, "
                          f"sprung from ({_x:.3f},{_y:.3f}) to ({new_x:.3f},{new_y:.3f}) — "
                          f"pending {now - _jump_since:.2f}s")
                    return
                print(f"[odom] dog_odom jump {jump:.3f}m persisted "
                      f">= {JUMP_CONFIRM_S}s — accepting as relocalization")
                _jump_since = 0.0
            else:
                _jump_since = 0.0
            _x, _y, _z = new_x, new_y, float(p.z)
            _qw, _qx = float(q.w), float(q.x)
            _qy, _qz = float(q.y), float(q.z)
            _vx, _vy = float(tw.linear.x), float(tw.linear.y)
            _vyaw = float(tw.angular.z)
            _latest_ts = time.time()
            _primary_ts = _latest_ts
            _vy_ts = _latest_ts
            _seq += 1
            _msg_count += 1
            _frame_id = str(msg.header.frame_id)
            _child_frame_id = str(msg.child_frame_id)
            _source = TOPIC_ODOM
            _pose_history.append((_latest_ts, _x, _y, _z, _qw, _qx, _qy, _qz))
    except Exception as e:
        print(f"[odom] callback error: {e}")


def _on_sportmode(msg):
    """SportModeState_ từ TOPIC_ODOM_FALLBACK.

    Cấu trúc khác Odometry_ nên phải map tay: position là mảng [x,y,z],
    quaternion nằm trong imu_state theo thứ tự [w,x,y,z], và vận tốc góc là
    yaw_speed (một số vô hướng) chứ không phải twist.angular.z.

    CHỈ ghi khi nguồn chính im: hai topic mang cùng một con số (đo được lệch
    < 1 mm) nên để cả hai cùng ghi thì chỉ tốn công và làm _seq nhảy gấp mười
    lần thật — 500 Hz so với 51 Hz.
    """
    global _x, _y, _z, _qw, _qx, _qy, _qz, _vx, _vy, _vyaw
    global _latest_ts, _seq, _msg_count, _frame_id, _child_frame_id, _source
    global _jump_since
    try:
        pos = msg.position
        quat = msg.imu_state.quaternion
        vel = msg.velocity
        now = time.time()
        with _lock:
            if now - _primary_ts < STALE_S:
                return  # nguồn chính còn sống, không cần fallback
            new_x, new_y = float(pos[0]), float(pos[1])
            jump = math.hypot(new_x - _x, new_y - _y)
            if _latest_ts > 0 and jump > JUMP_MAX_M:
                if _jump_since == 0.0:
                    _jump_since = now
                if now - _jump_since < JUMP_CONFIRM_S:
                    print(f"[odom] WARN: sportmode position jump {jump:.3f}m, "
                          f"sprung from ({_x:.3f},{_y:.3f}) to ({new_x:.3f},{new_y:.3f}) — "
                          f"pending {now - _jump_since:.2f}s")
                    return
                print(f"[odom] sportmode jump {jump:.3f}m persisted "
                      f">= {JUMP_CONFIRM_S}s — accepting as relocalization")
                _jump_since = 0.0
            else:
                _jump_since = 0.0
            _x, _y, _z = new_x, new_y, float(pos[2])
            _qw, _qx = float(quat[0]), float(quat[1])
            _qy, _qz = float(quat[2]), float(quat[3])
            # KHÔNG cập nhật _vx/_vy/_vyaw từ SportModeState_:
            # velocity trong SportModeState_ có thể là world-frame, khác với
            # body-frame twist của nav_msgs/Odometry_. _balance_vy() dùng
            # p["vy"] để tính response rate — nếu frame sai, gain sẽ sai
            #導致 lệnh bị lệch hướng. Giữ giá trị velocity từ nguồn chính
            #(_on_odom) — stale nhưng đúng frame.
            _latest_ts = now
            _seq += 1
            _msg_count += 1
            _frame_id = "odom"
            _child_frame_id = "robot_center"
            _source = TOPIC_ODOM_FALLBACK
            _pose_history.append((_latest_ts, _x, _y, _z, _qw, _qx, _qy, _qz))
    except Exception as e:
        print(f"[odom] fallback callback error: {e}")


def _reader_thread(iface: Optional[str]):
    """Subscribe pose topic. Chờ DDS factory giống livox_ros2._reader_thread."""
    global _subscriber, _subscriber_fb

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
            print(f"[odom] DDS factory chưa sẵn sàng trên {iface}: {err}")
            return
    else:
        for _ in range(30):
            if _stop_event.is_set():
                return
            if dds._factory_iface is not None:
                break
            _stop_event.wait(1.0)
        else:
            print("[odom] DDS factory chưa được init — bỏ qua odometry")
            return

    dds.ensure_sdk_path()
    try:
        from unitree_sdk2py.core.channel import ChannelSubscriber
        from unitree_sdk2py.idl.nav_msgs.msg.dds_ import Odometry_
        from unitree_sdk2py.idl.unitree_go.msg.dds_ import SportModeState_
    except ImportError as e:
        print(f"[odom] unitree_sdk2py not available: {e}")
        return

    ok_any = False
    try:
        with dds.entity_lock:
            _subscriber = ChannelSubscriber(TOPIC_ODOM, Odometry_)
            _subscriber.Init(_on_odom, 10)
        print(f"[odom] subscribed to {TOPIC_ODOM} (nav_msgs/Odometry_)")
        ok_any = True
    except Exception as e:
        print(f"[odom] subscribe {TOPIC_ODOM} error: {e}")

    # Đăng ký dự phòng ngay từ đầu, không chờ nguồn chính chết: firmware khác
    # có thể chỉ có một trong hai topic, mà subscribe muộn thì mất luôn khoảng
    # thời gian đầu — đúng lúc bản đồ cần pose nhất.
    try:
        with dds.entity_lock:
            _subscriber_fb = ChannelSubscriber(TOPIC_ODOM_FALLBACK, SportModeState_)
            _subscriber_fb.Init(_on_sportmode, 10)
        print(f"[odom] fallback {TOPIC_ODOM_FALLBACK} (SportModeState_)")
        ok_any = True
    except Exception as e:
        print(f"[odom] subscribe {TOPIC_ODOM_FALLBACK} error: {e}")

    if not ok_any:
        print("[odom] không subscribe được nguồn pose nào — bản đồ sẽ đứng ở (0,0)")
        return

    _stop_event.wait()


def start(iface: Optional[str] = None) -> bool:
    global _thread
    if _thread is not None and _thread.is_alive():
        return True
    _stop_event.clear()
    _thread = threading.Thread(
        target=_reader_thread, args=(iface,), daemon=True, name="odom-dds",
    )
    _thread.start()
    return True


def stop():
    global _subscriber, _subscriber_fb, _thread
    _stop_event.set()
    sub, _subscriber = _subscriber, None
    sub_fb, _subscriber_fb = _subscriber_fb, None
    for s in (sub, sub_fb):
        if s is None:
            continue
        try:
            s.Close()
        except Exception:
            pass
    if _thread is not None:
        _thread.join(timeout=2.0)
        _thread = None


def reset_origin() -> bool:
    """Chốt pose hiện tại làm gốc toạ độ mới (0,0).

    Sau lời gọi này, get_pose() trả về vị trí tương đối so với điểm robot đang
    đứng — frontend bấm "Xoá bản đồ" rồi nhìn thấy robot ở (0,0) là nhờ đây.
    Trả False khi chưa từng nhận message nào (không có pose để chốt).
    """
    global _origin_x, _origin_y, _origin_yaw
    with _lock:
        if _latest_ts <= 0:
            return False
        yaw = math.atan2(2.0 * (_qw * _qz + _qx * _qy),
                         1.0 - 2.0 * (_qy * _qy + _qz * _qz))
        _origin_x, _origin_y, _origin_yaw = _x, _y, yaw
        print(f"[odom] gốc toạ độ mới: x={_origin_x:.3f} y={_origin_y:.3f} "
              f"yaw={math.degrees(_origin_yaw):.1f}°")
    return True


def get_pose() -> dict:
    """Pose robot trong world frame (đã trừ gốc toạ độ nếu reset_origin gọi).

    yaw suy ra từ quaternion (chỉ dùng thành phần z/w vì odom là planar, nhưng
    vẫn tính công thức đầy đủ để đúng cả khi firmware đổi sang 3D).
    """
    with _lock:
        yaw = math.atan2(2.0 * (_qw * _qz + _qx * _qy),
                         1.0 - 2.0 * (_qy * _qy + _qz * _qz))
        age = time.time() - _latest_ts if _latest_ts else float("inf")
        if _origin_x or _origin_y or _origin_yaw:
            # Dịch về gốc rồi xoay theo -origin_yaw: biến đổi ngược của
            # (quay origin_yaw rồi tịnh tiến origin) trong mặt phẳng XY.
            c, s = math.cos(_origin_yaw), math.sin(_origin_yaw)
            dx, dy = _x - _origin_x, _y - _origin_y
            x, y = c * dx + s * dy, -s * dx + c * dy
            yaw -= _origin_yaw
            if yaw > math.pi:
                yaw -= 2.0 * math.pi
            elif yaw < -math.pi:
                yaw += 2.0 * math.pi
            # Quaternion cũng phải theo yaw tương đối, không giữ giá trị thô:
            # /slam/pose đóng gói quaternion này và frontend tính lại yaw từ nó
            # để quay group 3D — giữ thô thì model quay lệch đúng origin_yaw so
            # với costmap (được dựng bằng yaw tương đối). Odom là planar nên
            # dựng lại quaternion từ yaw là chính xác.
            _qw_rel = math.cos(yaw * 0.5)
            _qz_rel = math.sin(yaw * 0.5)
            qw, qx, qy, qz = _qw_rel, 0.0, 0.0, _qz_rel
        else:
            x, y = _x, _y
            qw, qx, qy, qz = _qw, _qx, _qy, _qz
        return {
            "x": x, "y": y, "z": _z,
            "qw": qw, "qx": qx, "qy": qy, "qz": qz,
            "yaw": yaw,
            "vx": _vx, "vy": _vy, "vyaw": _vyaw,
            "speed": math.hypot(_vx, _vy),
            "ts": _latest_ts,
            "seq": _seq,
            "valid": _latest_ts > 0 and age < STALE_S,
            # True chỉ khi vx/vy/vyaw được cập nhật gần đây TỪ NGUỒN CHÍNH —
            # False trong lúc fallback sportmode đang chủ động (vận tốc bị
            # giữ nguyên có chủ đích, xem _on_sportmode), dù "valid" vẫn True.
            "vy_valid": _vy_ts > 0 and (time.time() - _vy_ts) < STALE_S,
        }


def get_pose_at(timestamp: float) -> dict:
    """Return the odometry pose nearest to a LiDAR capture timestamp.

    Using the latest pose for an older scan makes walls smear into arcs when the
    robot rotates.  The history is deliberately bounded and falls back to the
    current pose when the requested sample is unavailable.
    """
    if not timestamp or not math.isfinite(float(timestamp)):
        return get_pose()
    no_history = False
    with _lock:
        history = list(_pose_history)
    if not history:
        no_history = True
    if no_history:
        return get_pose()
    with _lock:
        # Nội suy giữa hai mẫu gần timestamp LiDAR. Lấy yaw theo shortest arc
        # để không nhảy gần ±pi khi robot quay qua hướng Bắc/0 độ.
        target = float(timestamp)
        if target <= history[0][0]:
            sample = history[0]
            ts, x0, y0, z, qw0, qx0, qy0, qz0 = sample
        elif target >= history[-1][0]:
            sample = history[-1]
            ts, x0, y0, z, qw0, qx0, qy0, qz0 = sample
        else:
            before = history[0]
            after = history[-1]
            for candidate in history[1:]:
                if candidate[0] >= target:
                    after = candidate
                    break
                before = candidate
            span = max(1e-6, after[0] - before[0])
            alpha = max(0.0, min(1.0, (target - before[0]) / span))
            yaw_a = math.atan2(2.0 * (before[4] * before[7] + before[5] * before[6]),
                               1.0 - 2.0 * (before[6] ** 2 + before[7] ** 2))
            yaw_b = math.atan2(2.0 * (after[4] * after[7] + after[5] * after[6]),
                               1.0 - 2.0 * (after[6] ** 2 + after[7] ** 2))
            dyaw = (yaw_b - yaw_a + math.pi) % (2.0 * math.pi) - math.pi
            yaw_i = yaw_a + alpha * dyaw
            ts = target
            x0 = before[1] + alpha * (after[1] - before[1])
            y0 = before[2] + alpha * (after[2] - before[2])
            z = before[3] + alpha * (after[3] - before[3])
            qw0, qx0, qy0, qz0 = math.cos(yaw_i * 0.5), 0.0, 0.0, math.sin(yaw_i * 0.5)
        yaw = math.atan2(2.0 * (qw0 * qz0 + qx0 * qy0),
                         1.0 - 2.0 * (qy0 * qy0 + qz0 * qz0))
        if _origin_x or _origin_y or _origin_yaw:
            c, s = math.cos(_origin_yaw), math.sin(_origin_yaw)
            dx, dy = x0 - _origin_x, y0 - _origin_y
            x, y = c * dx + s * dy, -s * dx + c * dy
            yaw -= _origin_yaw
            if yaw > math.pi:
                yaw -= 2.0 * math.pi
            elif yaw < -math.pi:
                yaw += 2.0 * math.pi
            qw, qx, qy, qz = math.cos(yaw * 0.5), 0.0, 0.0, math.sin(yaw * 0.5)
        else:
            x, y, qw, qx, qy, qz = x0, y0, qw0, qx0, qy0, qz0
        age = time.time() - ts
        return {
            "x": x, "y": y, "z": z, "qw": qw, "qx": qx, "qy": qy, "qz": qz,
            "yaw": yaw, "vx": _vx, "vy": _vy, "vyaw": _vyaw,
            "speed": math.hypot(_vx, _vy), "ts": ts, "seq": _seq,
            "valid": age < STALE_S,
            "vy_valid": _vy_ts > 0 and (time.time() - _vy_ts) < STALE_S,
        }


def get_status() -> dict:
    with _lock:
        age = time.time() - _latest_ts if _latest_ts else float("inf")
        return {
            # Topic ĐANG ghi số liệu, không phải hằng số TOPIC_ODOM: khi nguồn
            # chính chết và fallback tiếp quản, báo tên cố định sẽ khiến người
            # đọc status đi tìm sai chỗ.
            "topic": _source or TOPIC_ODOM,
            "topic_primary": TOPIC_ODOM,
            "topic_fallback": TOPIC_ODOM_FALLBACK,
            "connected": _latest_ts > 0 and age < STALE_S,
            "msg_count": _msg_count,
            "frame_id": _frame_id,
            "child_frame_id": _child_frame_id,
            "ts": _latest_ts,
        }
