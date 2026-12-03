"""nav2_dds.py — read-only Nav2 data plane: costmap/plan/pose/health.

The robot's Nav2 graph publishes native ROS 2 topics, while the old reader
subscribed to Unitree ``rt/...`` mirrors which are not present on all G1
deployments.  Prefer a small native ROS 2 reader and retain the Unitree DDS
reader as a compatibility fallback for installations without rclpy.

Spec: DASHBOARD_NAV2_SYSTEMD_
INTEGRATION.md §5. Same lazy start/idle-stop/lock pattern as
foundationpose_dds.py — read that file's docstring before touching this one.

MUST tolerate an absent publisher forever, not just at startup: Nav2's
lifecycle nodes are commonly left INACTIVE (confirmed live 2026-08-22 —
/plan and /global_costmap/costmap_raw don't exist on the DDS graph until an
operator activates lifecycle), and that is a normal, long-lived state, not a
transient error.

=== Topic → kiểu, và vì sao ===

    rt/global_costmap/costmap_raw   nav2_msgs/Costmap    (application-specific,
    rt/local_costmap/costmap_raw    nav2_msgs/Costmap     KHÔNG có sẵn trong
                                                           unitree_sdk2py — tự
                                                           khai IDL, xem
                                                           _build_idl_types())
    rt/plan                         nav_msgs/Path         (cũng KHÔNG có sẵn —
                                                           chỉ MapMetaData_/
                                                           OccupancyGrid_/
                                                           Odometry_ được bundle
                                                           dưới nav_msgs, xem
                                                           _build_idl_types())
    rt/unitree/slam_mapping/odom    nav_msgs/Odometry     (CÓ sẵn —
                                                           unitree_sdk2py.idl.
                                                           nav_msgs.msg.dds_.
                                                           Odometry_ — dùng
                                                           THẲNG, không tự khai
                                                           lại, giống hệt cách
                                                           drivers/odometry.py
                                                           đã dùng type này)

std_msgs/Header_, geometry_msgs/Pose_/PoseStamped_/Point_/Quaternion_,
builtin_interfaces/Time_ ĐỀU có sẵn trong unitree_sdk2py — dùng thẳng làm kiểu
trường lồng bên trong 2 struct tự khai (Costmap, Path), đúng cách
foundationpose_dds.py dùng thẳng std_msgs.msg.dds_.String_ cho các topic JSON
của nó thay vì tự viết lại String_.

QUAN TRỌNG (giữ nguyên lý do gốc, xem foundationpose_dds.py's
_build_idl_types()): file này KHÔNG được có `from __future__ import
annotations` — PEP 563 biến annotation kiểu `metadata: CostmapMetaData` thành
CHUỖI "CostmapMetaData", cyclonedds resolve chuỗi đó qua globals() của MODULE
nên không thấy được biến cục bộ (CostmapMetaData/Costmap/Path) khai bên trong
hàm _build_idl_types() → lỗi "Type X ... cannot be resolved". Đã tự kiểm
chứng bằng roundtrip serialize()/deserialize() cục bộ (không cần DDS thật)
trước khi viết file này.

=== Trạng thái module & staleness ===

Mỗi luồng (plan/global costmap/local costmap/pose) có CẶP biến riêng: giá trị
đã giải mã lần cuối (None nếu CHƯA TỪNG nhận được message nào — publisher
"chưa từng tồn tại", đúng trạng thái Nav2 lifecycle INACTIVE hiện tại) và mốc
thời gian monotonic của lần nhận đó (0.0 = chưa từng, đúng quy ước
odometry.py's _latest_ts/foundationpose_dds.py's _status_ts). get_*() phân
biệt RÕ 2 tình huống khác nhau (đúng yêu cầu "tolerate absent publishers ...
expose stale state" — không được lẫn 2 cái làm một):

    - CHƯA TỪNG có dữ liệu (giá trị cache là None) → get_*() trả None thẳng.
      Đây là trạng thái Nav2 inactive HIỆN TẠI cho toàn bộ 3 topic Nav2 (chỉ
      /unitree/slam_mapping/odom có publisher độc lập với Nav2 lifecycle).
    - ĐÃ TỪNG có dữ liệu nhưng đã cũ (age > STALE_S) → get_*() vẫn trả dict
      (không rơi về None) nhưng kèm "stale": True — publisher CÓ THỂ đã chết
      giữa chừng, dashboard tự quyết định có hiển thị số liệu cũ mờ đi hay ẩn
      hẳn, không phải driver này quyết thay.

get_navigation_health() lại đo theo GÓC ĐỘ KHÁC — không quan tâm payload còn
hay mất, chỉ quan tâm luồng có "available" (tươi, age <= STALE_S) ngay bây
giờ hay không, dùng CHUNG _ts (không phải giá trị cache) để phân biệt 3 trạng
thái: chưa từng (ts<=0) / cũ (ts>0, age>STALE_S) / tươi (age<=STALE_S) — xem
_stream_health(). Task 6 (navigation_api.py) đọc cả "available" lẫn "stale"
của từng luồng để suy ra lifecycle_active/localization_fresh.
"""

import math
import os
import threading
import time
from dataclasses import dataclass
from typing import Optional

TOPIC_GLOBAL_COSTMAP = "rt/global_costmap/costmap_raw"
TOPIC_LOCAL_COSTMAP = "rt/local_costmap/costmap_raw"
TOPIC_PLAN = "rt/plan"
TOPIC_ODOM = "rt/unitree/slam_mapping/odom"
# Robot's SLAM stack only publishes rt/unitree/slam_mapping/odom while
# ACTIVELY BUILDING a map. Khi đã load map có sẵn và chạy navigate/relocate
# (nav2_mode_active nhưng lifecycle_active=false, localization_fresh=false —
# đúng trạng thái quan sát được: pose "stale" tăng vô hạn, không phải một cú
# blip), stack chuyển qua publish rt/unitree/slam_relocation/odom thay vào đó
# (xác nhận bằng `ddsls -t dcpssubscription`: nhiều subscriber nội bộ của
# robot đang lắng nghe đúng topic này trong lúc TOPIC_ODOM im hoàn toàn).
# KHÔNG subscribe cả hai thì "vị trí robot trên map2d" đứng yên/sai bất cứ
# khi nào robot ở chế độ navigate-trên-map-đã-lưu thay vì đang xây map mới.
TOPIC_ODOM_RELOCATION = "rt/unitree/slam_relocation/odom"

# Chỉ cần bản mới nhất mỗi luồng — cùng lý do QUEUE_DEPTH của
# foundationpose_dds.py ("chỉ cần bản mới nhất").
QUEUE_DEPTH = 1

# Quá tuổi này thì coi là cũ/publisher có thể đã chết. Theo đúng ngưỡng spec
# §5 nêu.
STALE_S = 2.0

# Không giữ subscriber sống suốt đời process — Nav2 có thể inactive hàng giờ
# (xem docstring module), subscribe không ai xem chỉ tốn CPU/GIL vô ích. CHỈ
# start() khi có client thật gọi touch() (qua bất kỳ get_*() nào), tự stop()
# sau IDLE_STOP_S giây không ai touch() nữa — cùng cơ chế foundationpose_dds.py.
IDLE_STOP_S = float(os.environ.get("NAV2_DDS_IDLE_STOP_S", "15"))

_lock = threading.Lock()

_plan: Optional[dict] = None
_plan_ts: float = 0.0

# 2 costmap dùng CHUNG 1 dict theo kind ("global"/"local") thay vì 4 biến rời
# — get_navigation_health() cần lặp cả 2 theo cùng một khoá, và test brief
# (test_get_navigation_health_reports_each_stream) trực tiếp gán
# nav2_dds._costmap_ts = {"global": ..., "local": ...} nguyên khối.
_costmap: dict = {"global": None, "local": None}
_costmap_ts: dict = {"global": 0.0, "local": 0.0}
# Tăng CHỈ khi nội dung costmap thực sự đổi (không phải mỗi lần Nav2 republish
# — nó lặp lại đều đặn dù bản đồ đứng yên). Frontend dùng số này để bỏ qua
# việc giải mã base64 + rasterize lại toàn bộ ô khi bản đồ không đổi giữa hai
# lần poll — xem Nav2Map2D.jsx.
_costmap_version: dict = {"global": 0, "local": 0}

_pose: Optional[dict] = None
_pose_ts: float = 0.0

_global_costmap_sub = None
_local_costmap_sub = None
_plan_sub = None
_pose_sub = None
_pose_reloc_sub = None
_thread: Optional[threading.Thread] = None
_stop_event = threading.Event()
_iface_configured: Optional[str] = None
_last_touch: float = 0.0
_ros_mode = False
_ros_context = None
_ros_node = None


def _yaw_from_quat(q) -> float:
    """Yaw (rad) từ quaternion (x,y,z,w) — công thức planar giống hệt
    odometry.py's get_pose()/reset_origin() (chỉ dùng z/w vì odom phẳng)."""
    return math.atan2(2.0 * (q.w * q.z + q.x * q.y),
                       1.0 - 2.0 * (q.y * q.y + q.z * q.z))


def _decode_costmap(msg) -> dict:
    """nav2_msgs/Costmap -> dict phẳng cho frontend/JSON. `data` giữ nguyên
    bytes (row-major theo size_x/size_y) — bytes(list[int]) là fast-path
    CPython đã đo nhanh hơn np.asarray trên list số nguyên nhỏ, xem cùng lý
    do drivers/livox_ros2.py và foundationpose_dds.py's _on_overlay()."""
    meta = msg.metadata
    origin = meta.origin
    return {
        "frame_id": str(msg.header.frame_id),
        "resolution": float(meta.resolution),
        "size_x": int(meta.size_x),
        "size_y": int(meta.size_y),
        "origin": {
            "x": float(origin.position.x),
            "y": float(origin.position.y),
            "yaw": _yaw_from_quat(origin.orientation),
        },
        "data": bytes(msg.data),
    }


def _costmap_content_changed(prev: Optional[dict], data: dict) -> bool:
    """So nội dung (không tính field tự thêm ở _get_costmap như 'stale')."""
    if prev is None:
        return True
    return (
        prev.get("data") != data.get("data")
        or prev.get("size_x") != data.get("size_x")
        or prev.get("size_y") != data.get("size_y")
        or prev.get("resolution") != data.get("resolution")
        or prev.get("origin") != data.get("origin")
    )


def _on_global_costmap(msg):
    global _costmap_ts, _costmap_version
    try:
        data = _decode_costmap(msg)
    except Exception as e:
        print(f"[nav2_dds] {TOPIC_GLOBAL_COSTMAP} callback lỗi: {e}")
        return
    with _lock:
        if _costmap_content_changed(_costmap.get("global"), data):
            _costmap_version["global"] += 1
        _costmap["global"] = data
        _costmap_ts["global"] = time.monotonic()


def _on_local_costmap(msg):
    global _costmap_ts, _costmap_version
    try:
        data = _decode_costmap(msg)
    except Exception as e:
        print(f"[nav2_dds] {TOPIC_LOCAL_COSTMAP} callback lỗi: {e}")
        return
    with _lock:
        if _costmap_content_changed(_costmap.get("local"), data):
            _costmap_version["local"] += 1
        _costmap["local"] = data
        _costmap_ts["local"] = time.monotonic()


def _on_plan(msg):
    global _plan, _plan_ts
    try:
        poses = [
            {
                "x": float(p.pose.position.x),
                "y": float(p.pose.position.y),
                "yaw": _yaw_from_quat(p.pose.orientation),
            }
            for p in msg.poses
        ]
        data = {"frame_id": str(msg.header.frame_id), "poses": poses}
    except Exception as e:
        print(f"[nav2_dds] {TOPIC_PLAN} callback lỗi: {e}")
        return
    with _lock:
        _plan = data
        _plan_ts = time.monotonic()


def _on_odom(msg, topic: str = TOPIC_ODOM):
    """nav_msgs/Odometry — chỉ cần pose.pose (position + orientation), bỏ qua
    covariance/twist (get_robot_pose() không cần vận tốc, khác odometry.py's
    get_pose() vốn phục vụ path follower).

    Dùng CHUNG cho cả TOPIC_ODOM (đang xây map) và TOPIC_ODOM_RELOCATION
    (đang navigate trên map đã load) — xem comment ở TOPIC_ODOM_RELOCATION.
    Ghi đè nhau vào cùng _pose/_pose_ts là ĐÚNG Ý: robot chỉ ở một trong hai
    chế độ tại một thời điểm nên chỉ một topic thật sự có traffic, bản mới
    nhất luôn là bản đúng bất kể đến từ topic nào."""
    global _pose, _pose_ts
    try:
        p = msg.pose.pose.position
        q = msg.pose.pose.orientation
        data = {
            "frame_id": str(msg.header.frame_id),
            "x": float(p.x), "y": float(p.y), "z": float(p.z),
            "qx": float(q.x), "qy": float(q.y), "qz": float(q.z), "qw": float(q.w),
            "yaw": _yaw_from_quat(q),
        }
    except Exception as e:
        print(f"[nav2_dds] {topic} callback lỗi: {e}")
        return
    with _lock:
        _pose = data
        _pose_ts = time.monotonic()


def _on_odom_relocation(msg):
    _on_odom(msg, topic=TOPIC_ODOM_RELOCATION)


def _build_idl_types():
    """Khai IDL nav2_msgs/Costmap (+CostmapMetaData) và nav_msgs/Path —
    unitree_sdk2py KHÔNG có sẵn 2 kiểu này (khác std_msgs/Header_,
    geometry_msgs/Pose_|PoseStamped_, builtin_interfaces/Time_ đã có sẵn,
    import thẳng bên dưới và dùng làm kiểu trường lồng — không tự viết lại).
    Cùng kỹ thuật _build_idl_types() của foundationpose_dds.py.

    QUAN TRỌNG: xem cảnh báo "KHÔNG được có `from __future__ import
    annotations`" ở docstring module — annotation ở đây dùng thẳng tên lớp
    cục bộ (CostmapMetaData, Header_, Pose_, PoseStamped_...) chứ không phải
    chuỗi forward-ref, nên phải resolve được ngay lúc class-body chạy.
    """
    from cyclonedds.idl import IdlStruct
    import cyclonedds.idl.types as types
    from unitree_sdk2py.idl.std_msgs.msg.dds_ import Header_
    from unitree_sdk2py.idl.geometry_msgs.msg.dds_ import Pose_, PoseStamped_
    from unitree_sdk2py.idl.builtin_interfaces.msg.dds_ import Time_

    @dataclass
    class CostmapMetaData(IdlStruct, typename="nav2_msgs::msg::dds_::CostmapMetaData_"):
        map_load_time: Time_
        update_time: Time_
        layer: str
        resolution: types.float32
        size_x: types.uint32
        size_y: types.uint32
        origin: Pose_

    @dataclass
    class Costmap(IdlStruct, typename="nav2_msgs::msg::dds_::Costmap_"):
        header: Header_
        metadata: CostmapMetaData
        data: types.sequence[types.uint8]

    @dataclass
    class Path(IdlStruct, typename="nav_msgs::msg::dds_::Path_"):
        header: Header_
        poses: types.sequence[PoseStamped_]

    return Costmap, Path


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
            print(f"[nav2_dds] DDS factory chưa sẵn sàng trên {iface}: {err}")
            return
    else:
        for _ in range(30):
            if _stop_event.is_set():
                return
            if dds._factory_iface is not None:
                break
            _stop_event.wait(1.0)
        else:
            print("[nav2_dds] DDS factory chưa được init — bỏ qua")
            return

    dds.ensure_sdk_path()
    try:
        from unitree_sdk2py.core.channel import ChannelSubscriber
        from unitree_sdk2py.idl.nav_msgs.msg.dds_ import Odometry_
    except ImportError as e:
        print(f"[nav2_dds] unitree_sdk2py not available: {e}")
        return

    Costmap, Path = _build_idl_types()

    global _global_costmap_sub, _local_costmap_sub, _plan_sub, _pose_sub, _pose_reloc_sub
    try:
        with dds.entity_lock:
            _global_costmap_sub = ChannelSubscriber(TOPIC_GLOBAL_COSTMAP, Costmap)
            _global_costmap_sub.Init(_on_global_costmap, QUEUE_DEPTH)
            _local_costmap_sub = ChannelSubscriber(TOPIC_LOCAL_COSTMAP, Costmap)
            _local_costmap_sub.Init(_on_local_costmap, QUEUE_DEPTH)
            _plan_sub = ChannelSubscriber(TOPIC_PLAN, Path)
            _plan_sub.Init(_on_plan, QUEUE_DEPTH)
            _pose_sub = ChannelSubscriber(TOPIC_ODOM, Odometry_)
            _pose_sub.Init(_on_odom, QUEUE_DEPTH)
            _pose_reloc_sub = ChannelSubscriber(TOPIC_ODOM_RELOCATION, Odometry_)
            _pose_reloc_sub.Init(_on_odom_relocation, QUEUE_DEPTH)
        print(f"[nav2_dds] subscribed to {TOPIC_GLOBAL_COSTMAP} + {TOPIC_LOCAL_COSTMAP} "
              f"+ {TOPIC_PLAN} + {TOPIC_ODOM} + {TOPIC_ODOM_RELOCATION}")
    except Exception as e:
        print(f"[nav2_dds] subscribe error: {e}")
        return

    global _thread, _plan, _pose
    while not _stop_event.is_set():
        if time.monotonic() - _last_touch > IDLE_STOP_S:
            print(f"[nav2_dds] idle {IDLE_STOP_S:.0f}s không ai xem — tự ngắt subscribe")
            _close_subs()
            _thread = None
            with _lock:
                _plan = None
                _pose = None
                _costmap["global"] = None
                _costmap["local"] = None
            return
        _stop_event.wait(1.0)


def _import_ros2():
    """Load ROS 2 Python modules without requiring the parent shell to source
    ``/opt/ros/humble/setup.bash``.  The backend is commonly started by
    systemd/make and therefore does not inherit that shell environment."""
    import sys
    ros_paths = (
        "/opt/ros/humble/local/lib/python3.10/dist-packages",
        "/opt/ros/humble/lib/python3.10/site-packages",
    )
    for path in ros_paths:
        if path not in sys.path:
            sys.path.insert(0, path)
    import rclpy
    from nav_msgs.msg import Odometry, Path
    from nav2_msgs.msg import Costmap
    from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy
    return rclpy, Costmap, Path, Odometry, QoSProfile, ReliabilityPolicy, DurabilityPolicy


def _update_pose_from_tf(tf_buffer):
    """Cache map->base_footprint from the live TF tree, if available."""
    global _pose, _pose_ts
    try:
        from rclpy.time import Time
        transform = tf_buffer.lookup_transform("map", "base_footprint", Time())
        t = transform.transform.translation
        q = transform.transform.rotation
        data = {
            "frame_id": "map",
            "child_frame_id": "base_footprint",
            "x": float(t.x), "y": float(t.y), "z": float(t.z),
            "qx": float(q.x), "qy": float(q.y), "qz": float(q.z), "qw": float(q.w),
            "yaw": _yaw_from_quat(q),
            "source": "ros2_tf",
        }
    except Exception:
        return
    with _lock:
        _pose = data
        _pose_ts = time.monotonic()


def _ros_reader_thread():
    """Read the actual ROS 2 Nav2 topics used by the running G1 stack.

    This is deliberately isolated in a daemon thread: rclpy callbacks only
    update the bounded latest-value caches and never call robot control APIs.
    """
    global _ros_context, _ros_node, _thread, _ros_mode
    tf_listener = None
    try:
        (rclpy, Costmap, Path, Odometry, QoSProfile, ReliabilityPolicy,
         DurabilityPolicy) = _import_ros2()
    except Exception as exc:
        print(f"[nav2_dds] native ROS2 reader unavailable: {exc}")
        _ros_mode = False
        return

    # Use rclpy's default context.  The Debian Humble build on the G1 wraps
    # its default executor correctly, while an explicitly-created Context has
    # a non-context-manager handle in this image (``with self._context.handle``
    # fails before the first callback).
    context = None
    _ros_context = context
    try:
        if not rclpy.ok():
            rclpy.init(args=None)
        node = rclpy.create_node("g1_dashboard_nav2_reader")
        _ros_node = node
        # Nav2's current G1 stack publishes pose through TF (map -> odom ->
        # base_footprint), not a nav_msgs/Odometry topic.  Keep the odom
        # subscriptions for older stacks, but use TF as the authoritative
        # map-frame pose when available.
        try:
            import tf2_ros
            tf_buffer = tf2_ros.Buffer()
            tf_listener = tf2_ros.TransformListener(tf_buffer, node, spin_thread=False)
        except Exception as exc:
            tf_buffer = None
            print(f"[nav2_dds] TF pose reader unavailable: {exc}")

        # Costmaps are latched/configuration-like data and must be received
        # immediately after the dashboard reader starts.  Depth one avoids a
        # backlog of obsolete grids.
        costmap_qos = QoSProfile(depth=1)
        costmap_qos.reliability = ReliabilityPolicy.RELIABLE
        costmap_qos.durability = DurabilityPolicy.TRANSIENT_LOCAL

        node.create_subscription(
            Costmap, "/global_costmap/costmap_raw", _on_global_costmap,
            costmap_qos)
        node.create_subscription(
            Costmap, "/local_costmap/costmap_raw", _on_local_costmap,
            costmap_qos)
        node.create_subscription(Path, "/plan", _on_plan, 10)
        node.create_subscription(
            Odometry, "/unitree/slam_mapping/odom", _on_odom, 10)
        node.create_subscription(
            Odometry, "/unitree/slam_relocation/odom", _on_odom_relocation, 10)
        _ros_mode = True
        print("[nav2_dds] subscribed to native ROS2 topics: "
              "/global_costmap/costmap_raw + /local_costmap/costmap_raw + "
              "/plan + /unitree/slam_mapping/odom + "
              "/unitree/slam_relocation/odom")

        while not _stop_event.is_set():
            if time.monotonic() - _last_touch > IDLE_STOP_S:
                print(f"[nav2_dds] idle {IDLE_STOP_S:.0f}s — stopping native ROS2 reader")
                break
            rclpy.spin_once(node, timeout_sec=0.25)
            if tf_buffer is not None:
                _update_pose_from_tf(tf_buffer)
    except Exception as exc:
        print(f"[nav2_dds] native ROS2 reader error: {exc}")
    finally:
        _ros_mode = False
        try:
            if _ros_node is not None:
                _ros_node.destroy_node()
        except Exception:
            pass
        _ros_node = None
        # Keep the process-wide rclpy context alive.  Other ROS adapters may
        # share it, and shutting it down here makes the next lazy touch race
        # into ``rclpy.init() has not been called``.
        _ros_context = None
        if _thread is threading.current_thread():
            _thread = None
def _close_subs():
    global _global_costmap_sub, _local_costmap_sub, _plan_sub, _pose_sub, _pose_reloc_sub
    gc_sub, _global_costmap_sub = _global_costmap_sub, None
    lc_sub, _local_costmap_sub = _local_costmap_sub, None
    plan_sub, _plan_sub = _plan_sub, None
    pose_sub, _pose_sub = _pose_sub, None
    pose_reloc_sub, _pose_reloc_sub = _pose_reloc_sub, None
    for sub in (gc_sub, lc_sub, plan_sub, pose_sub, pose_reloc_sub):
        if sub is not None:
            try:
                sub.Close()
            except Exception:
                pass


def configure(iface: Optional[str] = None) -> None:
    """Ghi nhớ iface cho touch() dùng lúc start() lười — gọi 1 LẦN lúc backend
    khởi động (navigation_api.py). KHÔNG tự start() subscriber ở đây (xem
    IDLE_STOP_S docstring) — chỉ thật sự subscribe khi touch() đầu tiên."""
    global _iface_configured
    _iface_configured = iface


def touch() -> None:
    """Báo còn client đang xem — gọi ở đầu MỌI get_*() bên dưới. start() lười
    nếu subscriber chưa chạy; reset đồng hồ idle để _reader_thread không tự
    ngắt giữa lúc đang xem."""
    global _last_touch
    _last_touch = time.monotonic()
    start(_iface_configured)


def start(iface: Optional[str] = None) -> bool:
    """Subscribe 4 topic trong thread nền. Gọi lại lần 2 là no-op."""
    global _thread, _last_touch
    if _thread is not None and _thread.is_alive():
        return True
    _last_touch = time.monotonic()
    _stop_event.clear()
    # Native ROS topics are the source of truth on the current G1.  Probe only
    # the import path here; the actual rclpy initialization happens in the
    # background thread.  If unavailable, preserve the legacy Unitree reader.
    try:
        _import_ros2()
        target, args, name = _ros_reader_thread, (), "nav2-ros2"
    except Exception:
        target, args, name = _reader_thread, (iface,), "nav2-dds"
    _thread = threading.Thread(target=target, args=args, daemon=True, name=name)
    _thread.start()
    return True


def stop():
    global _thread, _plan, _pose, _ros_node
    _stop_event.set()
    try:
        if _ros_node is not None:
            _ros_node.destroy_node()
    except Exception:
        pass
    _close_subs()
    if _thread is not None and _thread is not threading.current_thread():
        _thread.join(timeout=2.0)
    _thread = None
    with _lock:
        _plan = None
        _pose = None
        _costmap["global"] = None
        _costmap["local"] = None


def _stream_health(ts: float) -> dict:
    """3 trạng thái RÕ RÀNG cho một luồng, dùng CHUNG timestamp cache (không
    phải payload) — đúng phân biệt "chưa từng tồn tại" vs "đã từng nhưng cũ"
    mà get_navigation_health() cần trả cho Task 6 (xem docstring module):

        ts <= 0            -> chưa từng nhận (publisher chưa từng tồn tại)
        0 < age <= STALE_S -> available=True (đang sống)
        age > STALE_S      -> stale=True (đã từng, giờ có thể đã chết)
    """
    if ts <= 0:
        return {"available": False, "stale": False, "age_s": None}
    age = time.monotonic() - ts
    return {
        "available": age <= STALE_S,
        "stale": age > STALE_S,
        "age_s": round(age, 2),
    }


def get_global_costmap() -> Optional[dict]:
    return _get_costmap("global")


def get_local_costmap() -> Optional[dict]:
    return _get_costmap("local")


def _get_costmap(kind: str) -> Optional[dict]:
    touch()
    now = time.monotonic()
    with _lock:
        cm = _costmap.get(kind)
        ts = _costmap_ts.get(kind, 0.0)
        version = _costmap_version.get(kind, 0)
    if cm is None:
        return None
    out = dict(cm)
    out["stale"] = (now - ts) > STALE_S
    out["version"] = version
    return out


def get_plan() -> Optional[dict]:
    touch()
    now = time.monotonic()
    with _lock:
        plan, ts = _plan, _plan_ts
    if plan is None:
        return None
    out = dict(plan)
    out["stale"] = (now - ts) > STALE_S
    return out


def get_robot_pose() -> Optional[dict]:
    touch()
    now = time.monotonic()
    with _lock:
        pose, ts = _pose, _pose_ts
    if pose is None:
        return None
    out = dict(pose)
    out["stale"] = (now - ts) > STALE_S
    return out


def get_navigation_health() -> dict:
    """Trạng thái tươi/cũ/chưa-từng-có của cả 4 luồng — dùng cho
    /api/navigation/state (Task 6), KHÔNG phải payload thật (xem get_plan()/
    get_global_costmap()/... cho nội dung). touch() ở đây để riêng việc chỉ
    poll health (không đọc payload nào) vẫn giữ subscriber sống — dashboard
    có thể chỉ render panel trạng thái mà chưa mở Nav2Map2D."""
    touch()
    with _lock:
        plan_ts = _plan_ts
        pose_ts = _pose_ts
        global_ts = _costmap_ts["global"]
        local_ts = _costmap_ts["local"]
    return {
        "plan": _stream_health(plan_ts),
        "pose": _stream_health(pose_ts),
        "global_costmap": _stream_health(global_ts),
        "local_costmap": _stream_health(local_ts),
    }
