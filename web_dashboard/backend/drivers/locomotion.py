#!/usr/bin/env python3
"""
drivers/locomotion.py — Điều khiển đi (walk) cho G1 từ web dashboard.

Bọc arm_ctrl.walk_controller.WalkController cho tiến trình FastAPI, cộng thêm
một LỚP POLICY vì ở đây lệnh đến từ trình duyệt (có thể mất mạng, có thể đóng
tab giữa lúc robot đang đi) chứ không phải từ bàn phím người đang đứng cạnh
robot.

=== 6 POLICY BẮT BUỘC (xem docs trong arm_ctrl/constants.py) ===

P1. ARM/DISARM. Mặc định DISARMED — mọi lệnh vận tốc bị từ chối cho tới khi
    client gọi /arm. Mở trang dashboard KHÔNG được làm robot đi.

P2. CỔNG FSM — theo đúng arm_ctrl/tui_arrows.py:555, không tự chế:
    LocoClient.Move() trả code 0 NGAY CẢ KHI robot không bước, nếu FSM nằm
    ngoài VALID_WALK_FSM = {500, 501, 801}. Vì vậy không bao giờ báo thành công
    dựa vào code trả về — phải đọc FSM.

    CHỈ FSM SAI ĐÃ BIẾT MỚI CHẶN. FSM chưa đọc được / cache cũ thì VẪN CHO ĐI
    kèm cảnh báo "[FSM chưa rõ]" — nguyên văn arm_ctrl: "a TUI that refuses to
    drive because one GetFsmId failed is worse than one that warns".

    Lý do thực tế: rt/api/sport/response là topic QUẢNG BÁ; PC nội bộ của robot
    (192.168.123.161) cũng hỏi FSM ~2.85 Hz. Reader queue sâu 10 + backend
    100% CPU → thỉnh thoảng reply của ta bị đẩy khỏi queue → code 3104 → cache
    thành None. Chặn vì chuyện đó là chặn nhầm 18-30% thời gian.

P3. TRẦN TỐC ĐỘ RIÊNG CHO WEB. arm_ctrl cho tới 0.6 m/s. Điều khiển qua mạng
    thì thấp hơn: WEB_MAX_SPEED (mặc định 0.3). Truyền vào max_speed của
    WalkController luôn để clamp nằm ngay trong lớp dưới, không chỉ ở API.

P4. DEADMAN. Không có lệnh mới trong DEADMAN_S → vận tốc về 0. Thực tế
    WalkController đã tự decay (grace 0.8s, tau 0.3s hàm exp) nên mất mạng là
    robot tự dừng; deadman ở đây là lớp thứ hai và chặn cả follower.

P5. E-STOP LUÔN CHẠY ĐƯỢC. estop() gọi stop() blocking (đúng thiết kế của
    arm_ctrl: "an emergency stop has to reach the robot now") và disarm.

P6. FOLLOWER CẦN POSE TƯƠI. Đi theo đường mà pose cũ quá (ODOM_STALE_S) thì
    dừng — bám đường bằng pose chết là lái mù.

=== HAI BẪY HẠ TẦNG ĐÃ KIỂM TRA TRÊN MÁY NÀY ===

B1. CÓ 2 BẢN unitree_sdk2py trên máy này:
      site-packages 1.0.1                       → channel_config KHÔNG có
                                                  <SharedMemory> → factory OK
      ~/projects/unitree_sdk2_python (source)    → CÓ <SharedMemory>, libddsc
                                                  /usr/local/lib từ chối
                                                  ("SharedMemory: unknown
                                                  element") → factory FAIL
    TRƯỚC ĐÂY (còn phụ thuộc arm_ctrl ngoài): arm_ctrl.walk_controller tự chèn
    đường dẫn SOURCE vào sys.path[0] lúc import, và nếu nó được import TRƯỚC
    khi unitree_sdk2py vào sys.modules thì cả tiến trình dùng bản source và
    DDS chết. KHÔNG CÒN ÁP DỤNG: drivers/g1sdk/ (port nội bộ, xem
    g1sdk/__init__.py) không tự chèn đường dẫn nào vào sys.path cả — chỉ còn
    lại một chốt kiểm tra phòng hờ (bản source lỡ vào sys.modules qua đường
    khác, ví dụ biến môi trường) ở _import_walk_controller() dưới đây.

B2. iface trên máy này là eth0 (192.168.123.164), KHÔNG phải eth1 như
    DEFAULT_NETWORK của arm_ctrl (giữ nguyên trong g1sdk.constants — chỉ là
    giá trị mặc định, backend luôn truyền iface đã resolve của riêng nó).
    dds.ensure_factory là một-lần-một-tiến-trình → phải dùng lại iface
    backend đã bind, và init_factory=False.
"""

import math
import os
import sys
import threading
import time
from typing import Optional, Tuple

import numpy as np

from . import dds
from . import nav2_mode, motion_calibration

# --- P3: trần tốc độ riêng cho điều khiển qua web ---
# Giới hạn bảo thủ cho mọi lệnh đi qua dashboard (teleop, follower và script).
# Có thể ghi đè bằng WALK_WEB_MAX_SPEED khi cần thử nghiệm.
WEB_MAX_SPEED = float(os.environ.get("WALK_WEB_MAX_SPEED", "0.40"))
# --- P4 ---
DEADMAN_S = float(os.environ.get("WALK_DEADMAN_S", "1.5"))
# --- P6 ---
ODOM_STALE_S = float(os.environ.get("WALK_ODOM_STALE_S", "0.5"))
# --- P2 (phần 2): cache cũ hơn ngưỡng này thì coi là CHƯA RÕ ---
# Heartbeat refresh FSM mỗi _FSM_REFRESH_S = 1.0s, nên 3s = 3 chu kỳ lỡ.
# "Chưa rõ" KHÔNG chặn — chỉ kèm cảnh báo, đúng luật arm_ctrl (tui_arrows.py).
# Ngưỡng này chỉ quyết định khi nào NGỪNG TIN con số cũ, không phải khi nào cấm.
FSM_STALE_S = float(os.environ.get("WALK_FSM_STALE_S", "3.0"))

# Nguồn FSM THỤ ĐỘNG: firmware robot tự broadcast state ~100 Hz (gói ~16B,
# mang sẵn fsm_id — cùng nguồn g1_robot_interface của nav tin để chặn velocity,
# đo được gap max ~20ms kể cả khi máy nghẽn). GetFsmId thì là RPC round-trip
# qua hàng đợi reply broadcast sâu 10 mà PC nội bộ robot cũng poll ~2.85 Hz:
# tải cao khiến thread rút reply (Python, cần GIL) trễ quá ~3.5s là reply của
# ta bị DROP ÂM THẦM (BQueue.Put trả False khi đầy, unitree_sdk2py bqueue.py)
# → timeout → cache đứng tuổi → UI "[FSM chưa rõ]" khoá nút. Với broadcast,
# lỡ vài mẫu chẳng mất gì — mẫu kế tới sau 10ms, không có request/reply nào
# để thất lạc cả.
TOPIC_SPORT_STATE = "rt/sportmodestate"

# Follower (pure pursuit)
FOLLOW_HZ = 20.0
LOOKAHEAD_M = float(os.environ.get("WALK_LOOKAHEAD", "0.6"))
GOAL_TOL_M = float(os.environ.get("WALK_GOAL_TOL", "0.25"))
# Ngưỡng vị trí Ở LẠI trạng thái "aligning" (quay tại chỗ về goal_yaw) — LỚN
# HƠN GOAL_TOL_M có chủ ý: robot 2 chân xoay tại chỗ góc lớn (gần 180°) không
# đứng yên tuyệt đối, tự trôi vị trí vài chục cm giữa lúc quay. Ngưỡng VÀO
# aligning vẫn chặt (GOAL_TOL_M) — chỉ ngưỡng Ở LẠI mới nới, để không bị rớt
# hẳn khỏi aligning (mất mục tiêu góc đang quay dở) chỉ vì trôi vị trí bình
# thường trong lúc xoay.
ALIGN_DRIFT_TOL_M = float(os.environ.get("WALK_ALIGN_DRIFT_TOL", "0.6"))
# Ghim vị trí NHẸ bằng vy (đi ngang) trong lúc aligning — bù lại đúng phần
# trôi mà ALIGN_DRIFT_TOL_M ở trên chỉ đang THA (không sửa). K_LATERAL: hệ số
# tỉ lệ (m/s mỗi m lệch ngang so với thân robot); ALIGN_LATERAL_MAX_MPS: trần
# vy riêng cho pha này — thấp hơn hẳn WEB_MAX_SPEED vì đây là đi ngang TRONG
# LÚC đang xoay (kết hợp 2 chuyển động cùng lúc), không phải đi thẳng bình
# thường, nên cần bảo thủ hơn cho thăng bằng.
K_LATERAL = float(os.environ.get("WALK_K_LATERAL", "1.0"))
ALIGN_LATERAL_MAX_MPS = float(os.environ.get("WALK_ALIGN_LATERAL_MAX", "0.15"))
# Sai số góc cho phép khi quay về ĐÚNG HƯỚNG ĐÍCH lúc đã tới nơi (dùng riêng ở
# _follow_step's khối "Tới đích" — KHÔNG dùng chung với TURN_EXIT_RAD nữa: hai
# ý nghĩa khác nhau — cái này là "coi như đã quay đủ", còn TURN_EXIT_RAD là
# ngưỡng hysteresis thoát trạng thái "turning" giữa đường. Gộp chung trước đây
# khiến nới rộng cái này (để dễ "tới đích" hơn) vô tình thu hẹp luôn biên độ
# hysteresis quay/đi giữa đường, gây robot xoay-dừng-xoay-dừng liên tục khi
# head_err dao động quanh ngưỡng thoát bị đẩy sát ngưỡng vào.
GOAL_YAW_TOL_RAD = float(os.environ.get("WALK_GOAL_YAW_TOL", "0.3"))
# Lệch hướng quá ngưỡng này thì quay tại chỗ trước, không vừa đi vừa quay —
# robot người máy bước chéo ở góc lớn rất dễ mất thăng bằng.
TURN_FIRST_RAD = float(os.environ.get("WALK_TURN_FIRST", "0.6"))
# Hai ngưỡng RIÊNG (hysteresis) thay vì một mốc duy nhất: VÀO chế độ quay khi
# lệch > TURN_FIRST_RAD, nhưng phải quay tới khi lệch < TURN_EXIT_RAD (nhỏ
# hơn hẳn) mới cho đi tiếp. Một mốc duy nhất trước đây khiến vừa lệch xuống
# dưới 34° là đã bắt đầu vừa đi vừa chỉnh hướng (cos(head_err) vẫn đủ lớn để
# có vx) — không phải "quay xong rồi mới đi" như cần, ưu tiên quay hẳn trước.
TURN_EXIT_RAD = float(os.environ.get("WALK_TURN_EXIT", "0.15"))
K_OMEGA = float(os.environ.get("WALK_K_OMEGA", "1.2"))
# Giảm cả tốc độ quay để robot không xoay quá gấp khi bám đường.
MAX_OMEGA = float(os.environ.get("WALK_MAX_OMEGA", "0.8"))
# Tính lại đường mỗi chu kỳ này trong lúc đang đi — path lúc lập chỉ biết bản
# đồ tại đúng thời điểm bấm điểm; không tính lại thì path (và cả đường vẽ
# trên Map2D) đứng yên suốt hành trình dù robot đã đi được một đoạn và bản đồ
# có thể đã đổi. plan_to() không cần start_x/start_y — mặc định tự lấy pose
# hiện tại, nên chỉ cần truyền lại đúng goal cũ.
REPLAN_PERIOD_S = float(os.environ.get("WALK_REPLAN_PERIOD", "1.5"))

# Vật cản MỚI chắn đường đang đi (xem _path_blocked): thay vì dừng+xoá đường
# ngay, thử lại plan_to() về ĐÚNG đích cũ mỗi BLOCKED_RETRY_PERIOD_S — bản đồ
# occupancy đang sống nên A* có thể tự tìm được lối khác quanh vật cản, hoặc
# vật cản chỉ tạm thời (người đi ngang). Bỏ cuộc hẳn (dừng + xoá đường) sau
# BLOCKED_MAX_RETRIES lần không thành.
BLOCKED_RETRY_PERIOD_S = float(os.environ.get("WALK_BLOCKED_RETRY_S", "2.0"))
BLOCKED_MAX_RETRIES = int(os.environ.get("WALK_BLOCKED_MAX_RETRIES", "10"))
# Cảnh báo (_play_alert("obstacleBlocked")) lặp lại mỗi BLOCKED_RETRY_PERIOD_S
# TỐI ĐA bấy nhiêu lần trong một chuỗi thử-lại — dừng kêu sau đó (đỡ phiền
# nếu vật cản đứng yên lâu) nhưng VẪN âm thầm thử tìm đường tiếp cho tới hết
# BLOCKED_MAX_RETRIES. Tìm được đường mới bất kỳ lúc nào thì dừng cảnh báo và
# đi tiếp NGAY, không cần đợi đủ số lần này.
BLOCKED_ALERT_MAX_REPEATS = int(os.environ.get("WALK_BLOCKED_ALERT_MAX_REPEATS", "3"))

# Bộ điều khiển cho nhánh "driving" (đã đủ thẳng hướng, xem TURN_FIRST_RAD ở
# trên) — "pure_pursuit" (MẶC ĐỊNH, hành vi cũ đã kiểm chứng trên robot thật)
# hoặc "mppi" (xem drivers/mppi_follow.py — nhìn cả đường lẫn vật cản trong
# một cửa sổ T bước thay vì chỉ một điểm lookahead, linh hoạt hơn quanh vật
# cản/khúc cua, cùng ý tưởng bộ điều khiển cục bộ của Nav2 — đã thử làm mặc
# định 2026-08-20 nhưng quay lại pure_pursuit theo yêu cầu). Nhánh "turning"
# (quay tại chỗ khi lệch hướng lớn) KHÔNG đổi dù chọn kiểu nào — hành vi đó
# tuned theo lo ngại thăng bằng đã kiểm chứng trên robot thật, và v_max/
# omega_max của MPPI vẫn bị kẹp đúng WEB_MAX_SPEED/MAX_OMEGA như pure_pursuit
# — không đi nhanh/quay gắt hơn.
FOLLOW_CONTROLLER = os.environ.get("WALK_FOLLOW_CONTROLLER", "pure_pursuit")
MPPI_K = int(os.environ.get("WALK_MPPI_K", "200"))
MPPI_HORIZON = int(os.environ.get("WALK_MPPI_HORIZON", "18"))
MPPI_DT = float(os.environ.get("WALK_MPPI_DT", "0.1"))

_lock = threading.RLock()
_wc = None                      # WalkController | None
_iface: Optional[str] = None
_err: Optional[str] = None
_armed = False
_arm_ts = 0.0
_last_cmd_ts = 0.0
_deadman_trips = 0

# ── Bù lệch trái/phải khi lái tay (P.16) ──
# Đo thực tế 2026-08-25: cùng lệnh vy, cùng thời gian, robot đi lệch PHẢI xa
# hơn TRÁI 2-9 lần (bất đối xứng gait thật, không phải nhiễu — lặp lại ở 5/5
# lần đo). PHẢI gần đạt đúng vận tốc lệnh; TRÁI thì hụt rất nhiều dù đã full
# lệnh — nên KHÔNG THỂ "mỗi bên tự đuổi 100% lệnh của chính nó" (bên yếu sẽ
# kẹt ở gain=1 mãi, không cải thiện gì). Thay vào đó: đo tỉ lệ đạt-được/lệnh
# thật ("response rate") của MỖI bên qua odometry, rồi ép CẢ HAI bên về đúng
# mức của bên YẾU HƠN (chỉ hãm bên mạnh lại, KHÔNG bao giờ khuếch đại bên yếu
# vượt quá giá trị người dùng yêu cầu — an toàn, không vượt vy_max cấu hình).
# Nav2/MPPI không cần bù (closed-loop tự sửa theo localization); lái tay là
# open-loop nên lệch lộ thẳng ra, cần bù ở đây.
_VY_RATE_LR = 0.25          # tốc độ học EMA — nhỏ để không dao động/overshoot
_VY_RATE_MIN = 0.05         # kẹp mẫu đo bất thường (odometry nhiễu/gián đoạn)
_VY_RATE_MAX = 2.0
_vy_rate = {"pos": 1.0, "neg": 1.0}   # EMA |đạt được/lệnh| — pos=trái, neg=phải
_vy_last_cmd = 0.0          # vy ĐÃ GỬI (sau khi nhân gain) của lệnh trước
_vy_last_cmd_ts = 0.0
_vy_last_sign = 0

_follow_thread: Optional[threading.Thread] = None
_follow_run = False
# "manual" (Map2D bấm điểm/DELETE /api/locomotion/follow) | "script" (kịch
# bản, xem drivers/script_runner.py) | None (không ai đang giữ). Robot chỉ có
# MỘT thân vật lý — không cho 2 nguồn lệnh giẫm lên nhau ÂM THẦM: start_follow()
# từ chối nếu đang bị bên KHÁC giữ; D-pad thủ công (set_velocity()/bump(), vốn
# tự huỷ follow trước đây) giờ CHẶN HẲN nếu đang là "script" thay vì âm thầm
# huỷ follow của kịch bản; stop_follow(owner=...) chỉ thực dừng nếu đúng chủ
# hoặc owner=None (ép dừng — dùng cho estop/disarm/đổi FSM, luôn phải chạy
# được bất kể ai đang giữ).
_follow_owner: Optional[str] = None
_follow_state = "idle"          # idle | turning | driving | aligning | reached | blocked
_follow_msg = ""
_follow_idx = 0
_follow_version = -1
_follow_last_replan = 0.0

# Đích GỐC của phiên follow đang chạy (x, y) — set lúc start_follow(), KHÔNG
# đổi qua các lần replan/retry (khác goal có thể bị snap khác đôi chút mỗi
# lần plan_to() thử lại) — xem nhánh retry-and-avoid trong _follow_step().
_follow_goal: Optional[Tuple[float, float]] = None
# Hướng đích đi kèm _follow_goal (xem api/map2d_api.py's PlanRequest.yaw) —
# giữ RIÊNG khỏi _follow_goal (không phải None-trong-tuple) để chỗ gọi
# plan_to(*_follow_goal) hiện có không phải đổi thành unpack 3 phần tử.
_follow_goal_yaw: Optional[float] = None
# None = không đang trong chuỗi thử lại vì vật cản. Khác None = mốc thời gian
# (monotonic) lúc BẮT ĐẦU chuỗi thử lại hiện tại — dùng để không lặp lại lời
# nói cảnh báo mỗi tick trong lúc đang thử.
_blocked_since: Optional[float] = None
_blocked_retries = 0
_follow_last_retry = 0.0
# Số lần đã PHÁT cảnh báo trong chuỗi thử-lại-vì-vật-cản hiện tại (KHÁC
# _blocked_retries — retries đếm số lần thử tìm đường, còn số này đếm số lần
# đã KÊU, dừng lại ở BLOCKED_ALERT_MAX_REPEATS để khỏi kêu liên tục làm phiền
# nếu vật cản đứng yên lâu — vẫn âm thầm thử tìm đường tiếp cho tới hết
# BLOCKED_MAX_RETRIES). Reset về 0 CÙNG LÚC với _blocked_since/_blocked_retries.
_blocked_alert_count = 0

# FSM tốt cuối cùng + thời điểm đọc (monotonic). Xem _fsm_seen().
_fsm_last: Optional[int] = None
_fsm_last_ts: float = 0.0

# arm.py (cử chỉ dựng sẵn) và joint_control.py (arm_sdk thô) nhắm CÙNG khớp
# vật lý — mỗi module tự kiểm tra module kia trước khi engage/execute
# (arm._joint_control_engaged(), joint_control._arm_gesture_busy()), nhưng
# hai kiểm-tra-rồi-hành-động đó dùng lock RIÊNG của từng module, nên vẫn có
# một khe hẹp giữa "kiểm tra" và "đặt cờ busy/engaged của mình" nơi cả hai có
# thể lọt qua cùng lúc (race TOCTOU — nêu ra ở audit luồng an toàn phiên
# này). Lock CHUNG này bọc ngoài lock riêng của từng module ở đúng hai điểm
# kiểm-tra-rồi-hành-động đó (LUÔN giữ lock này TRƯỚC, rồi mới tới lock riêng
# của module — thứ tự cố định để không có nguy cơ deadlock AB-BA).
arm_joint_ownership_lock = threading.Lock()

# Nguồn thụ động rt/sportmodestate (xem TOPIC_SPORT_STATE ở trên): giá trị mới
# nhất + mốc monotonic của mẫu đó. Handler chạy ~100 Hz nên dùng lock RIÊNG
# nhẹ, không chung _lock (bị các HTTP handler giữ trong lúc tính toán).
_sport_lock = threading.Lock()
_sport_fsm: Optional[int] = None
_sport_ts: float = 0.0
_sport_thread: Optional[threading.Thread] = None
_sport_stop = threading.Event()
_sport_sub = None

# Trạng thái riêng của bộ điều khiển MPPI (chỉ dùng khi FOLLOW_CONTROLLER ==
# "mppi") — instance giữ chuỗi điều khiển danh nghĩa giữa các tick (warm
# start, xem mppi_follow.py). Costmap cache theo map_version: BFS toàn lưới
# trong occ2d_native.costmap() không rẻ, không muốn dựng lại ở 20 Hz khi bản
# đồ chưa đổi (cùng ý tưởng cache theo seq của livox_ros2.py).
_mppi = None                        # mppi_follow.MPPIFollower | None
_mppi_was_driving = False           # phát hiện MỚI vào "driving" để reset()
_mppi_costmap_version = -1
_mppi_costmap = None

# Hằng số policy, lấy từ arm_ctrl (nguồn sự thật) — gán khi start().
VALID_WALK_FSM = {500, 501, 801}
_FSM_LABELS = {}


def _import_walk_controller():
    """Import WalkController (g1sdk, port nội bộ) + unitree_sdk2py.

    Vẫn giữ chốt kiểm tra "unitree_sdk2py có đang là bản source không" (B1) —
    không còn phải NÉ arm_ctrl tự chèn sys.path (g1sdk không làm việc đó),
    nhưng bản source vẫn có thể lỡ vào sys.modules qua đường khác (biến môi
    trường UNITREE_SDK2PY_PATH, sys.path bị sửa tay...), nên vẫn đáng kiểm.
    """
    dds.ensure_sdk_path()
    import unitree_sdk2py  # noqa: F401

    cfg = sys.modules["unitree_sdk2py"].__file__ or ""
    if "unitree_sdk2_python" in cfg:
        raise RuntimeError(
            "unitree_sdk2py đang là bản source (~/projects/unitree_sdk2_python) — "
            "bản này có <SharedMemory> trong channel_config, libddsc ở "
            "/usr/local/lib từ chối và DDS sẽ chết. Cần bản site-packages."
        )

    from .g1sdk import constants as ac_constants
    from .g1sdk.walk_controller import WalkController
    return WalkController, ac_constants


def _sport_state_thread(iface: Optional[str]) -> None:
    """Đọc FSM thụ động từ rt/sportmodestate (TOPIC_SPORT_STATE).

    Firmware broadcast ~100 Hz kèm fsm_id — không phải RPC nên không thể bị
    drop kiểu reply-queue (nguyên nhân "[FSM chưa rõ]" khi tải cao, xem hằng
    TOPIC_SPORT_STATE ở đầu file). Cấu trúc message theo unitree_hg
    SportModeState 4 trường — SDK Python KHÔNG có sẵn class này nên tự khai
    typename đúng như firmware đăng ký (đã probe khớp trên máy này: ~100 Hz,
    gap ≤20ms). Mẫu nào tới cũng ghi đè mẫu cũ; _fsm_seen() tự hợp với cache
    RPC của heartbeat.

    Chờ DDS factory sẵn sàng rồi mới subscribe — giống odometry._reader_thread;
    tạo entity dưới dds.entity_lock (cùng lý do B2/entity_lock ở start()).
    """
    global _sport_sub
    if iface:
        for _ in range(30):
            if _sport_stop.is_set():
                return
            ok, err = dds.ensure_factory(iface)
            if ok:
                break
            time.sleep(1.0)
        else:
            print(f"[loco] sport-state: DDS chưa sẵn sàng trên {iface}: {err}")
            return
    else:
        for _ in range(30):
            if _sport_stop.is_set():
                return
            if dds._factory_iface is not None:
                break
            time.sleep(1.0)
        else:
            print("[loco] sport-state: factory chưa init — bỏ qua nguồn thụ động")
            return

    dds.ensure_sdk_path()
    try:
        from dataclasses import dataclass

        import cyclonedds.idl as idl
        import cyclonedds.idl.annotations as annotate
        import cyclonedds.idl.types as types
        from unitree_sdk2py.core.channel import ChannelSubscriber

        @dataclass
        @annotate.final
        @annotate.autoid("sequential")
        class _SportModeState_(idl.IdlStruct,
                               typename="unitree_hg.msg.dds_.SportModeState_"):
            fsm_id: types.uint32
            fsm_mode: types.uint32
            task_id: types.uint32
            task_time: types.float32

    except Exception as e:
        print(f"[loco] sport-state: không dựng được IDL/SDK: {e}")
        return

    def _on_sport(msg) -> None:
        # ~100 Hz, chỉ 2 phép gán — rẻ hơn mọi nhánh xử lý khác của tiến trình.
        global _sport_fsm, _sport_ts
        now = time.monotonic()
        with _sport_lock:
            previous_fsm = _sport_fsm
            _sport_fsm = int(msg.fsm_id)
            _sport_ts = now
        if previous_fsm != int(msg.fsm_id):
            print(f"[loco-observed] FSM {previous_fsm} -> {int(msg.fsm_id)} "
                  "source=robot_broadcast")

    try:
        with dds.entity_lock:
            _sport_sub = ChannelSubscriber(TOPIC_SPORT_STATE, _SportModeState_)
            _sport_sub.Init(_on_sport, 10)
    except Exception as e:
        print(f"[loco] sport-state: subscribe {TOPIC_SPORT_STATE} lỗi: {e}")
        return

    print(f"[loco] sport-state: đọc FSM thụ động từ {TOPIC_SPORT_STATE}")
    _sport_stop.wait()


def start(iface: Optional[str] = None) -> bool:
    """Tạo WalkController + bật heartbeat + nguồn FSM thụ động.

    KHÔNG arm — robot chưa nhận lệnh đi nào cho tới khi gọi arm() (P1).
    """
    global _wc, _iface, _err, VALID_WALK_FSM, _FSM_LABELS
    global _fsm_last, _fsm_last_ts
    global _sport_fsm, _sport_ts, _sport_thread
    with _lock:
        if _wc is not None:
            return True
        _iface = iface
        # Không mang FSM của lần chạy trước sang — robot có thể đã đổi trạng
        # thái trong lúc backend tắt.
        _fsm_last, _fsm_last_ts = None, 0.0
        with _sport_lock:
            _sport_fsm, _sport_ts = None, 0.0
        _sport_stop.clear()
        ok, err = dds.ensure_factory(iface)
        if not ok:
            _err = f"DDS chưa sẵn sàng: {err}"
            print(f"[loco] {_err}")
            return False
        try:
            WalkController, ac = _import_walk_controller()
            VALID_WALK_FSM = set(ac.VALID_WALK_FSM)
            _FSM_LABELS = dict(ac.FSM_LABELS)
            # entity_lock: LocoClient.Init() tạo entity DDS — cyclonedds encode
            # TypeObject không thread-safe khi trùng với livox/odom/sensors.
            with dds.entity_lock:
                wc = WalkController(
                    network=iface,
                    init_factory=False,   # B2: backend đã sở hữu factory
                    max_speed=WEB_MAX_SPEED,   # P3: clamp ngay trong lớp dưới
                    max_omega=MAX_OMEGA,   # turn rate riêng, không bị trần bởi WEB_MAX_SPEED
                    # A delayed browser refresh must not decay the target
                    # before the outer deadman can make the safety decision.
                    # The previous 0.8s grace caused visible step-stop-step
                    # motion when one HTTP refresh was delayed.
                    decay_grace_s=DEADMAN_S,
                )
            wc.start_heartbeat()
            _wc = wc
            _err = None
            if _sport_thread is None or not _sport_thread.is_alive():
                _sport_thread = threading.Thread(
                    target=_sport_state_thread, args=(iface,), daemon=True,
                    name="loco-sportstate",
                )
                _sport_thread.start()
            print(f"[loco] ready on {iface} (max {WEB_MAX_SPEED} m/s, DISARMED)")
            return True
        except Exception as e:
            _err = f"{type(e).__name__}: {e}"
            print(f"[loco] init failed: {_err}")
            return False


def stop():
    """Teardown. Dừng follower, dừng robot, rồi mới bỏ controller.

    Hai try RIÊNG BIỆT, copy từ arm_ctrl/scripts/control.py cmd_walk: việc dừng
    robot không được bị bỏ qua chỉ vì thread heartbeat không join sạch.
    """
    global _wc, _armed, _sport_sub
    stop_follow()
    # Nguồn FSM thụ động dừng TRƯỚC controller: thread này chỉ đọc broadcast,
    # không gửi gì lên robot — bỏ nó đi trước không ảnh hưởng an toàn.
    _sport_stop.set()
    sub = _sport_sub
    if sub is not None:
        try:
            sub.Close()
        except Exception:
            pass
        _sport_sub = None
    with _lock:
        wc = _wc
        _armed = False
        if wc is None:
            return
        try:
            wc.stop_heartbeat()
        except Exception as e:
            print(f"[loco] WARN heartbeat: {e}")
        try:
            wc.stop()
        except Exception as e:
            print(f"[loco] WARN stop: {e}")
        try:
            wc.close()
        except Exception as e:
            print(f"[loco] WARN sport worker: {e}")
        _wc = None


# ---------------------------------------------------------------- policy gate

def _fsm_seen() -> Tuple[Optional[int], float]:
    """FSM tốt cuối cùng + tuổi (giây). Dùng cho HIỂN THỊ, không phải cổng chặn.

    HAI NGUỒN, lấy nguồn TƯƠI hơn:
      1. Thụ động rt/sportmodestate (~100 Hz, xem TOPIC_SPORT_STATE) — nguồn
         chính. Không phải RPC nên không bao giờ dính cơ chế drop-reply-queue
         đã gây "[FSM chưa rõ]" khi máy tải cao.
      2. Cache RPC của heartbeat (wc.fsm_cached()) — dự phòng khi broadcast
         chưa lên (mới khởi động, subscribe lỗi...).

    Giữ giá trị tốt cuối cùng và để nó GIÀ ĐI khi cả hai nguồn im — UI đứng
    yên nhưng vẫn biết dữ liệu cũ bao lâu qua fsm_age_s. Đọc được số MỚI thì
    cập nhật ngay, kể cả khi robot tụt về damp — không bao giờ giữ lại một
    giá trị đã bị bác bỏ.
    """
    global _fsm_last, _fsm_last_ts
    best_fsm: Optional[int] = None
    best_age = float("inf")

    with _sport_lock:
        fsm_p, ts_p = _sport_fsm, _sport_ts
    if fsm_p is not None and ts_p > 0:
        age_p = time.monotonic() - ts_p
        if age_p <= FSM_STALE_S:
            best_fsm, best_age = fsm_p, age_p

    wc = _wc
    if wc is not None:
        fsm_r, age_r = wc.fsm_cached()
        if fsm_r is not None and age_r < best_age and age_r <= FSM_STALE_S:
            best_fsm, best_age = fsm_r, age_r

    now = time.monotonic()
    if best_fsm is not None:
        _fsm_last = best_fsm
        _fsm_last_ts = now - best_age
        return best_fsm, best_age
    if _fsm_last is None:
        return None, float("inf")
    return _fsm_last, now - _fsm_last_ts


def _fsm_gate() -> Tuple[bool, Optional[int], str]:
    """P2. (cho_phep, fsm, canh_bao). Không blocking — chỉ đọc cache.

    LUẬT LẤY NGUYÊN TỪ arm_ctrl/tui_arrows.py:555 — CHỈ FSM SAI ĐÃ BIẾT mới
    chặn. FSM chưa đọc được hoặc cache cũ thì VẪN CHO ĐI, kèm cảnh báo:

        "Only a *known* wrong FSM blocks the key. An unknown or stale cache
         lets it through with a warning — a TUI that refuses to drive because
         one GetFsmId failed is worse than one that warns."

    Trước đây tôi làm ngược (None/cũ → chặn) nên UI nhấp nháy 18-30%: topic
    `rt/api/sport/response` là QUẢNG BÁ, PC nội bộ của robot (192.168.123.161)
    cũng hỏi FSM ~2.85 Hz, reader queue sâu 10 + backend 100% CPU → thỉnh
    thoảng reply của ta bị đẩy khỏi queue → code 3104 → cache thành None. Một
    lần lỡ reply KHÔNG phải bằng chứng robot đổi trạng thái, và chặn vì nó là
    chặn nhầm.

    An toàn thật vẫn còn nguyên: FSM sai đọc được → chặn ngay; và mọi lệnh vẫn
    phải qua P1 (arm) + P4 (deadman) + P5 (e-stop).
    """
    wc = _wc
    if wc is None:
        return False, None, _err or "chưa khởi tạo locomotion"
    # Dùng _fsm_seen() (giữ giá trị tốt cuối cùng) chứ không đọc thẳng cache:
    # cổng và UI phải nhìn CÙNG một con số, nếu không UI hiện xanh trong khi
    # cổng đang chặn.
    fsm, age = _fsm_seen()
    if fsm is None or age > FSM_STALE_S:
        # Không biết → cho qua kèm cảnh báo (đúng như arm_ctrl).
        return True, fsm, "[FSM chưa rõ]"
    if fsm not in VALID_WALK_FSM:
        label = _FSM_LABELS.get(fsm, str(fsm))
        return False, fsm, (
            f"FSM {fsm} ({label}) không nhận lệnh đi. Cần {sorted(VALID_WALK_FSM)} — "
            f"bấm Walk trước."
        )
    return True, fsm, ""


def cached_fsm() -> Tuple[Optional[int], float]:
    """FSM tốt cuối cùng + tuổi (giây) — cho DRIVER KHÁC đọc (arm.py).

    Không để arm.py tự mở LocoClient riêng gọi GetFsmId: hai RPC client cùng
    hỏi FSM song song chính là nguyên nhân timeout 37% mô tả ở _fsm_seen() —
    thêm một client thứ hai chỉ làm cả hai chỗ tệ hơn. Cử chỉ tay và đi bộ
    dùng CHUNG một số FSM đọc được (cache này), mỗi driver tự áp luật riêng
    của mình lên trên (VALID_WALK_FSM vs VALID_ARM_ACTION_FSM).
    """
    with _lock:
        return _fsm_seen()


def arm_action_fsm_gate(
    valid_fsm: set, stale_s: float, blocked_label: str,
) -> Tuple[bool, Optional[int], str]:
    """Shared P1 gate for arm-action callers (drivers/arm.py, drivers/
    joint_control.py) — both used to hand-carry an IDENTICAL copy of this
    logic (only their VALID_ARM_ACTION_FSM/blocked_label text differed),
    flagged in this session's safety-flow audit as a duplication that could
    silently drift if only one copy got a future logic change. Same
    "unknown/stale FSM warns but doesn't block" rule as _fsm_gate() above,
    parametrized instead of walking-specific.
    """
    fsm, age = cached_fsm()
    if fsm is None or age > stale_s:
        return True, fsm, "[FSM chưa rõ]"
    if fsm not in valid_fsm:
        return False, fsm, (
            f"FSM {fsm} {blocked_label} — cần ở {sorted(valid_fsm)} (bấm Walk trước)."
        )
    return True, fsm, ""


def _check_can_move() -> Tuple[bool, str]:
    """P2 (P1 — cổng arm/disarm — đã BỎ theo yêu cầu người dùng: D-pad chạy
    ngay, chỉ còn cổng FSM, giống cử chỉ tay ở drivers/arm.py. arm()/disarm()/
    estop() vẫn giữ nguyên cho các mục đích khác (estop dừng khẩn + đánh dấu
    _armed=False để hiển thị), chỉ không còn là ĐIỀU KIỆN BẮT BUỘC để đi nữa).

    Trả (ok, lý_do_chặn_hoặc_cảnh_báo). ok=True mà chuỗi khác rỗng = CẢNH BÁO
    (FSM chưa rõ), vẫn đi được — không phải lý do từ chối. Caller không được
    coi chuỗi khác rỗng là lỗi.
    """
    blocked = nav2_mode.require_inactive_for_legacy()
    if blocked:
        return False, blocked
    ok, _fsm, msg = _fsm_gate()
    return (True, msg) if ok else (False, msg)


def arm() -> dict:
    """P1. Bật quyền điều khiển. Vẫn phải qua cổng FSM khi gửi lệnh."""
    global _armed, _arm_ts, _last_cmd_ts
    with _lock:
        if _wc is None:
            return {"ok": False, "error": _err or "chưa khởi tạo locomotion"}
        ok, fsm, msg = _fsm_gate()
        if not ok:
            # Cho arm nhưng nói rõ FSM chưa sẵn sàng, để UI hiện lý do.
            _armed = True
            _arm_ts = _last_cmd_ts = time.monotonic()
            return {"ok": True, "armed": True, "fsm": fsm, "warning": msg}
        _armed = True
        _arm_ts = _last_cmd_ts = time.monotonic()
        return {"ok": True, "armed": True, "fsm": fsm}


def disarm() -> dict:
    """Bỏ quyền điều khiển + dừng hẳn (an toàn hơn là chỉ bỏ cờ)."""
    global _armed
    stop_follow()
    with _lock:
        _armed = False
        wc = _wc
        if wc is not None:
            try:
                wc.stop()
            except Exception:
                pass
        return {"ok": True, "armed": False}


def estop() -> dict:
    """P5. Dừng khẩn — blocking, luôn chạy được, kèm disarm."""
    global _armed
    stop_follow()
    with _lock:
        _armed = False
        wc = _wc
        if wc is None:
            result = {"ok": False, "error": "chưa khởi tạo locomotion"}
        else:
            code = wc.stop()          # blocking, đúng thiết kế
            result = {"ok": True, "armed": False, "code": code}
    # Kể cả WalkController chưa sẵn sàng, thao tác E-stop của người vận hành
    # vẫn là sự kiện quan trọng cần thông báo nếu loa đang dùng được.
    _play_alert("emergencyStop")
    return result


# ------------------------------------------------------------- manual control

def _balance_vy(vy: float) -> float:
    """Cân bằng lệch trái/phải: đo tỉ lệ đạt-được/lệnh (response rate) của
    lệnh vy TRƯỚC qua odometry, cập nhật EMA cho đúng bên (trái/phải), rồi áp
    gain cho lệnh HIỆN TẠI sao cho response rate hiệu dụng của bên này KHÔNG
    VƯỢT bên yếu hơn — chỉ hãm bên mạnh, không bao giờ khuếch đại (gain<=1),
    xem comment ở khai báo _vy_rate. Chỉ học khi lệnh trước CÙNG DẤU và vừa
    gửi gần đây (< 0.4s — trong command_timeout_s, còn phản ánh đúng lệnh đó,
    chưa bị deadman/lệnh khác đè lên). Phải gọi trong _lock (từ set_velocity)."""
    global _vy_last_cmd, _vy_last_cmd_ts, _vy_last_sign
    if abs(vy) < 1e-6:
        _vy_last_cmd, _vy_last_sign = 0.0, 0
        return vy
    sign = "pos" if vy > 0 else "neg"
    now = time.monotonic()
    if (_vy_last_sign == (1 if sign == "pos" else -1)
            and (now - _vy_last_cmd_ts) < 0.4 and abs(_vy_last_cmd) > 1e-6):
        from . import odometry
        p = odometry.get_pose()
        if p and p.get("valid") and p.get("vy_valid"):
            measured = abs(float(p.get("vy") or 0.0))
            rate = measured / abs(_vy_last_cmd)
            rate = max(_VY_RATE_MIN, min(_VY_RATE_MAX, rate))
            _vy_rate[sign] = (1 - _VY_RATE_LR) * _vy_rate[sign] + _VY_RATE_LR * rate
    weaker = min(_vy_rate["pos"], _vy_rate["neg"])
    gain = min(1.0, weaker / max(_vy_rate[sign], 1e-3))
    adjusted = vy * gain
    _vy_last_cmd, _vy_last_cmd_ts, _vy_last_sign = adjusted, now, (1 if sign == "pos" else -1)
    return adjusted


def get_vy_balance_status() -> dict:
    """Debug/hiển thị: response rate đo được (đạt/lệnh) mỗi hướng — gần 1.0
    là bám lệnh tốt, thấp hơn là bên đó yếu hơn/đang bị hãm để cân bằng."""
    with _lock:
        return {"rate_left": _vy_rate["pos"], "rate_right": _vy_rate["neg"]}


def set_velocity(vx: float, vy: float, omega: float, _force: bool = False) -> dict:
    """Đặt vận tốc tuyệt đối. NON-BLOCKING (heartbeat gửi đi).

    _force: Bỏ qua cổng Nav2/FSM và auto-balance trái/phải. Dùng cho script
    box_alignment vốn đã có bias trái/phải cố ý theo cơ khí robot; nếu vẫn
    balance ở đây thì hướng trái mạnh/phải yếu sẽ bị tầng này triệt tiêu.
    """
    global _last_cmd_ts
    with _lock:
        if not _force:
            can, msg = _check_can_move()
            if not can:
                return {"ok": False, "error": msg, **status_brief()}
        else:
            msg = ""
        # D-pad thủ công tự huỷ follow ĐANG CHẠY — nhưng KHÔNG được âm thầm
        # huỷ follow của KỊCH BẢN (script), xem docstring _follow_owner: chặn
        # hẳn, báo rõ, để người dùng tự dừng kịch bản trước nếu thật sự muốn
        # lái tay đè lên.
        if _follow_owner == "script":
            return {"ok": False, "error": "kịch bản đang lái — dừng kịch bản trước"}
        # Chỉ huỷ follower khi thực sự có follower đang chạy. Gọi
        # stop_follow() ở mỗi heartbeat thủ công sẽ chèn một lệnh 0 trước mỗi
        # lệnh mới; heartbeat DDS có thể bắt đúng khe đó và tạo nhịp
        # bước-dừng-bước.
        if _follow_run:
            stop_follow()         # lệnh tay huỷ chế độ đi theo đường
        _last_cmd_ts = time.monotonic()
        balanced_vy = float(vy) if _force else _balance_vy(float(vy))
        # Calibration is for manual teleoperation only.  Follower/script
        # callers use their own frame/bias and pass _force=True.
        calibrated = (
            (float(vx), balanced_vy, float(omega))
            if _force
            else motion_calibration.apply(float(vx), balanced_vy, float(omega))
        )
        out = _wc.set_velocity_raw(*calibrated)
        # msg khác rỗng ở đây là CẢNH BÁO (FSM chưa rõ), không phải lỗi.
        return {"ok": True, "vx": out[0], "vy": out[1], "omega": out[2],
                "vy_requested": vy,
                "vy_gain": (balanced_vy / vy) if abs(vy) > 1e-9 else 1.0,
                "calibration": motion_calibration.snapshot(),
                "warning": msg or None}


def bump(dvx: float = 0.0, dvy: float = 0.0, domega: float = 0.0) -> dict:
    """Cộng thêm vào vận tốc. NON-BLOCKING. Trả giá trị SAU khi cộng."""
    global _last_cmd_ts
    with _lock:
        can, msg = _check_can_move()
        if not can:
            return {"ok": False, "error": msg, **status_brief()}
        if _follow_owner == "script":
            return {"ok": False, "error": "kịch bản đang lái — dừng kịch bản trước"}
        stop_follow()
        _last_cmd_ts = time.monotonic()
        out = _wc.bump(float(dvx), float(dvy), float(domega))
        return {"ok": True, "vx": out[0], "vy": out[1], "omega": out[2],
                "warning": msg or None}


def _fsm_source_allows(button: dict, cur: Optional[int], age: float):
    """(cho_phép, lý_do). Nút FSM này có hợp lệ từ FSM hiện tại không.

    KHÁC _fsm_gate (vận tốc): đổi tư thế là động tác toàn thân — gửi nhầm hại
    hơn một cú bấm phải chờ vài giây — nên FSM chưa rõ hoặc cache cũ thì CHẶN
    LUÔN. Không bị kẹt: Damp (from=None) luôn khả dụng, và cache tự tươi lại
    sau FSM_STALE_S vì heartbeat refresh FSM mỗi 1s.
    """
    src = button.get("from")
    if src is None:
        return True, ""
    if cur is None or age > FSM_STALE_S:
        return False, "[FSM chưa rõ] — chưa biết robot đang ở tư thế nào, " \
                      "chỉ Damp luôn khả dụng"
    if cur not in src:
        cur_label = _FSM_LABELS.get(cur, str(cur))
        need = ", ".join(_FSM_LABELS.get(s, str(s)) for s in src)
        return False, (
            f"FSM {cur} ({cur_label}) không sang được {button['label']} — "
            f"cần ở {need} trước"
        )
    return True, ""


# RPC reply bị đẩy khỏi hàng đợi do backend tải cao (xem docstring _fsm_seen())
# — timeout THẬT của mạng/robot, không phải robot từ chối lệnh. Cùng nhóm lỗi
# TẠM THỜI còn có "NO REPLY" (RPC timeout trọn vẹn, code=None) — nặng hơn nữa:
# reply không về nghĩa lệnh gần như CHẮC CHẮN chưa tới robot. Trước đây chỉ tự
# gửi lại đúng mã 3104 và BỎ QUA NO REPLY — một phần lời giải thích cho hiện
# tượng "đôi khi bấm nút FSM mà robot chả nhận lệnh": cú bấm rơi vào lúc link
# nghẽn, lần gửi gốc lẫn (duy nhất) lần gửi lại đều dính lỗi truyền rồi im lặng.
# Mã khác (ví dụ chuyển FSM sai luật) là từ chối THẬT, gửi lại chỉ tổ lặp lại
# đúng cái đã bị chặn.
_FSM_RETRY_CODE = 3104
_FSM_RETRY_MAX = 3   # tổng số lần gửi: 1 gốc + tối đa 2 lần gửi lại


def _fsm_note_transient(note: str) -> bool:
    """Note kết quả gửi FSM có phải LỖI TRUYỀN TIN (đáng gửi lại) không."""
    return "NO REPLY" in note or f"code={_FSM_RETRY_CODE}" in note


def _fsm_note_pending(note: str) -> bool:
    """Note chưa phải kết quả cuối: rỗng, hoặc heartbeat đang gửi ("sending…")."""
    return not note or note.rstrip().endswith("sending\u2026")


_fsm_req_seq = 0   # tăng mỗi cú bấm — watcher của lệnh CŨ tự bỏ cuộc
_fsm_inflight = False
_fsm_inflight_id: Optional[int] = None


def _fsm_retry_watch_impl(fsm_id: int, seq: int, prev_note: Optional[str]):
    """Đợi kết quả lần gửi NÀY rồi đánh giá; lỗi truyền tin thì TỰ GỬI LẠI.

    Từng thử ngủ cố định 0.7s rồi đọc — SAI dưới tải cao: RPC tự timeout ở
    tầng dưới có thể mất hơn 0.7s, nên đọc trúng note CŨ (của lần gửi trước,
    hoặc rỗng), tưởng "không phải code=3104" nên im lặng bỏ qua — quan sát
    được tại chỗ: gửi FSM 1, /fsm/result báo rejected code=3104, nhưng log
    không có dòng gửi-lại nào cả. Sửa: chờ đến khi note THỰC SỰ đổi so với
    prev_note (khác request trước), tối đa 2.5s — không đoán mốc thời gian.

    Sau khi GỬI LẠI phải tiếp tục chờ kết quả CỦA LẦN GỬI LẠI: request_fsm()
    ghi ngay note "...sending…" nên nếu cứ so với note-lỗi-vừa-rồi thì note
    sending sẽ bị tưởng là "có kết quả mới". prev_note được xoá sau mỗi lần
    gửi lại — lần sau chỉ cần thấy note KHÔNG pending (xem _fsm_note_pending).

    seq: mỗi cú bấm tăng _fsm_req_seq. Watcher thấy seq đổi (bấm nút khác
    chồng lên) thì bỏ cuộc NGAY — không gửi lại lệnh cũ đè lên lệnh mới.
    """
    note = ""
    for attempt in range(1, _FSM_RETRY_MAX + 1):
        deadline = time.monotonic() + 2.5
        while True:
            time.sleep(0.2)
            with _lock:
                wc = _wc
                if wc is None or _fsm_req_seq != seq:
                    return
                note = wc.fsm_request_result() or ""
            if not _fsm_note_pending(note) and note != (prev_note or ""):
                break
            if time.monotonic() >= deadline:
                return  # heartbeat không bao giờ ghi kết quả — bỏ, không đoán mò
        if not _fsm_note_transient(note):
            return  # thành công, hoặc lỗi khác — không phải lỗi truyền, không gửi lại
        # Damp releases all joint torque; retrying it automatically can make a
        # single operator click look like several "spawn damp" commands and
        # is unsafe while the robot is settling.  Leave retrying Damp to an
        # explicit click after the operator sees the error.
        if fsm_id == 1:
            print(f"[loco] FSM Damp: không tự gửi lại sau lỗi truyền ({note.strip()})")
            return
        if attempt >= _FSM_RETRY_MAX:
            print(f"[loco] FSM {fsm_id}: hết {_FSM_RETRY_MAX} lần gửi vẫn lỗi truyền ({note.strip()})")
            return
        print(f"[loco] FSM {fsm_id}: {note.strip()} — gửi lại lần {attempt + 1}")
        with _lock:
            wc = _wc
            if wc is None or _fsm_req_seq != seq:
                return
            wc.request_fsm(fsm_id)
        prev_note = ""


def _fsm_retry_watch(fsm_id: int, seq: int, prev_note: Optional[str]):
    """Run the retry watcher and always release its in-flight marker."""
    global _fsm_inflight, _fsm_inflight_id
    try:
        _fsm_retry_watch_impl(fsm_id, seq, prev_note)
    finally:
        with _lock:
            # A newer request owns the marker now; never clear that request.
            if _fsm_req_seq == seq:
                _fsm_inflight = False
                _fsm_inflight_id = None


def request_fsm(fsm_id: int) -> dict:
    """Đổi FSM. NON-BLOCKING — heartbeat thread thực hiện round-trip.

    Chỉ nhận id nằm trong FSM_BUTTONS. arm_ctrl/scripts/control.py đã gặp đúng
    lỗi này: dùng startswith nên gõ nhầm "12"/"400" là gửi thẳng số đó xuống
    robot làm FSM id. Danh sách trắng cắt hẳn cả nhóm lỗi đó.

    VÀ chặn chuyển trạng thái không hợp lệ: cùng luật với UI (_fsm_source_allows)
    — UI chỉ phản ánh, quyết định nằm ở đây để không thể lách bằng cách gọi API
    thẳng.
    """
    # FSM changes remain available from the dedicated sidebar. Nav2 ownership
    # only gates continuous motion commands in _check_can_move().
    fsm_id = int(fsm_id)
    button = next((b for b in FSM_BUTTONS if b["id"] == fsm_id), None)
    if button is None:
        return {"ok": False,
                "error": f"FSM {fsm_id} không nằm trong danh sách cho phép "
                         f"{sorted(b['id'] for b in FSM_BUTTONS)}"}
    # Ngoài _lock: stop_follow() tự lấy _lock và join thread follower.
    # Đổi FSM mà follower còn chạy thì nó ghi vận tốc đè lên ngay tick sau.
    stop_follow()
    global _fsm_req_seq, _fsm_inflight, _fsm_inflight_id
    with _lock:
        if _wc is None:
            return {"ok": False, "error": _err or "chưa khởi tạo locomotion"}
        # A double-click (or two browser tabs) can arrive before React has
        # disabled the button.  Do not enqueue the same Damp/FSM RPC twice
        # while the previous request is still pending/retrying.
        if _fsm_inflight and _fsm_inflight_id == fsm_id:
            return {"ok": True, "requested": fsm_id, "duplicate": True}
        cur, age = _fsm_seen()
        can, why = _fsm_source_allows(button, cur, age)
        if not can:
            return {"ok": False, "error": why}
        # Zero vận tốc trước khi chuyển: không để lệnh cũ treo lúc đổi trạng thái.
        _wc.set_velocity_raw(0.0, 0.0, 0.0)
        prev_note = _wc.fsm_request_result()
        _wc.request_fsm(fsm_id)
        _fsm_req_seq += 1
        seq = _fsm_req_seq
        _fsm_inflight = True
        _fsm_inflight_id = fsm_id
        print(f"[loco-request] FSM {cur} -> {fsm_id} seq={seq} source=dashboard")
    threading.Thread(
        target=_fsm_retry_watch, args=(fsm_id, seq, prev_note), daemon=True,
    ).start()
    return {"ok": True, "requested": fsm_id}


# Các FSM cho phép bấm từ web, theo thứ tự an toàn của quy trình đứng dậy.
#
# Lấy đúng chuỗi arm_ctrl dùng (FSM_WALK_CYCLE = damp → stand → walk/ready).
# "Preparation" trong app Unitree chính là bước Stand(4) — tư thế chuẩn bị
# trước khi sang walk/ready.
#
# "from": các FSM được phép GỐC để bấm nút này (None = luôn được). Đây là luật
# chuyển trạng thái: walk chỉ từ stand, đứng lên phải qua stand(4)/walk.
# KHÁC vận tốc (P2): FSM chưa rõ/cũ cũng CHẶN — đổi tư thế là động tác toàn thân,
# gửi nhầm hại hơn một cú bấm phải chờ (xem _fsm_source_allows). Damp luôn khả
# dụng nên không bao giờ kẹt UI.
#
# KHÔNG đưa vào: expert(801). Nó bỏ qua nhiều lớp bảo vệ của firmware — không
# thuộc về một nút bấm trên web.
FSM_BUTTONS = [
    {"id": 0,   "key": "zero_torque", "label": "Zero Torque",
     "desc": "Xả toàn bộ mô-men. Robot SẼ ĐỔ nếu đang đứng.",
     "danger": True,
     "from": [0, 1]},
    {"id": 1,   "key": "damp",        "label": "Damp",
     "desc": "Giảm chấn — khớp mềm, giữ được tư thế. Trạng thái nghỉ an toàn.",
     "danger": False,
     "from": None},
    {"id": 4,   "key": "stand",       "label": "Preparation",
     "desc": "Đứng thẳng, tư thế chuẩn bị trước khi đi.",
     "danger": False,
     "from": [1]},
    {"id": 500, "key": "walk_ready",  "label": "Walk",
     "desc": "Sẵn sàng đi — FSM duy nhất nhận lệnh vận tốc.",
     "danger": False,
     "from": [4, 500, 501]},
]


def list_fsm() -> dict:
    """Danh sách FSM bấm được + FSM đang ở. UI không tự chế số."""
    cur, age = _fsm_seen()
    return {
        "ok": True,
        "current": cur,
        "current_label": _FSM_LABELS.get(cur, str(cur)) if cur is not None else None,
        "buttons": FSM_BUTTONS,
        "walk_fsm": sorted(VALID_WALK_FSM),
        "stale": age > FSM_STALE_S,
    }


def fsm_result() -> dict:
    with _lock:
        if _wc is None:
            return {"ok": False, "error": "chưa khởi tạo locomotion"}
        return {"ok": True, "result": _wc.fsm_request_result()}


# ------------------------------------------------------------------ deadman

def _deadman_tick():
    """P4. Quá DEADMAN_S không có lệnh mới → zero vận tốc.

    KHÔNG còn gate theo _armed: di chuyển giờ không cần arm nữa (bỏ P1 ở
    _check_can_move()), nên deadman phải tự bảo vệ độc lập — nếu vẫn gate
    theo _armed thì khi không ai gọi /arm nữa, deadman sẽ im re, chỉ còn decay
    nội bộ của WalkController (0.8-1.5s) làm lớp bảo vệ duy nhất.
    """
    global _deadman_trips
    wc = _wc
    if wc is None or _follow_run:
        return
    if time.monotonic() - _last_cmd_ts <= DEADMAN_S:
        return
    vx, vy, om = wc.velocity()
    if abs(vx) > 1e-6 or abs(vy) > 1e-6 or abs(om) > 1e-6:
        wc.set_velocity_raw(0.0, 0.0, 0.0)
        _deadman_trips += 1
        print(f"[loco] deadman: không có lệnh {DEADMAN_S}s → dừng")


# ------------------------------------------------------- path follower (P6)

def _pose_fresh():
    """(pose|None, lý do). Pose phải valid và tươi."""
    from . import odometry
    p = odometry.get_pose()
    if not p or not p.get("valid"):
        return None, "chưa có odometry hợp lệ"
    age = time.time() - float(p.get("ts") or 0.0)
    if age > ODOM_STALE_S:
        return None, f"odometry cũ {age:.1f}s (> {ODOM_STALE_S}s)"
    return p, ""


def _follow_loop():
    """Pure pursuit: bám đường của path_planner bằng pose odometry."""
    global _follow_state, _follow_msg, _follow_idx, _follow_version
    from . import path_planner, occupancy_2d

    period = 1.0 / FOLLOW_HZ
    while _follow_run:
        t0 = time.monotonic()
        try:
            _follow_step(path_planner, occupancy_2d)
        except Exception as e:
            _follow_state, _follow_msg = "blocked", f"{type(e).__name__}: {e}"
            _safe_zero()
        time.sleep(max(0.002, period - (time.monotonic() - t0)))
    _safe_zero()


def _path_blocked(x, y, tx, ty, occupancy_2d) -> bool:
    """Có ô OCCUPIED nào trên đoạn tim đường (x,y)→(tx,ty) không.

    Bắt vật cản MỚI xuất hiện sau lúc lập đường — A* (path_planner.plan_to())
    chỉ biết bản đồ tại đúng thời điểm bấm điểm, không tự nhìn lại. Đây là
    chốt AN TOÀN kiểu "phát hiện thì dừng hẳn", không phải né/replan (việc đó
    để sau — xem trao đổi lúc thêm nút Đi theo đường). Chỉ xét đường tim, chưa
    cộng bề rộng robot: đủ để không đâm thẳng vào vật cản rõ ràng, nhưng vật
    mỏng sát mép hành lang có thể lọt qua — chấp nhận được cho một chốt dừng
    khẩn, không phải nơi tính bề rộng an toàn (chỗ đó path_planner đã lo lúc
    lập đường, ROBOT_RADIUS_M + CLEARANCE_M).
    """
    # TỰ làm mới bản đồ ở đây — không dựa vào SSE/frontend đang mở để giữ
    # occupancy grid tươi. get_class_grid() chỉ ĐỌC _logodds, không tự
    # integrate; nếu không ai đang xem trang Mapping (không subscriber SSE
    # nào gọi get_grid_wire()) thì grid có thể cũ, robot sẽ đi xuyên qua vật
    # cản MỚI mà cổng an toàn không kịp biết — đúng lỗi robot "đi qua thẳng
    # điểm" quan sát được. integrate_frame() tự rẻ khi không có frame mới
    # (get_frames_since() trả rỗng ngay), nên gọi mỗi tick ở đây (20Hz) không
    # tốn thêm gì ngoài đúng lúc THẬT SỰ có dữ liệu mới cần xử lý.
    occupancy_2d.integrate_frame()
    grid = occupancy_2d.get_class_grid()
    if grid is None:
        return False
    dist = math.dist((x, y), (tx, ty))
    if dist < 1e-6:
        return False
    dim = grid.shape[0]
    steps = max(1, int(dist / (occupancy_2d.RESOLUTION * 2)))
    for i in range(1, steps + 1):
        t = i / steps
        ix, iy = occupancy_2d.world_to_cell_xy(x + (tx - x) * t, y + (ty - y) * t)
        if 0 <= ix < dim and 0 <= iy < dim and grid[iy, ix] == 2:
            return True
    return False


def _wrap_to_pi(a: float) -> float:
    """Quy góc (rad) về khoảng (-pi, pi] — dùng cho sai lệch hướng-tới-đích."""
    return (a + math.pi) % (2.0 * math.pi) - math.pi


def _safe_zero():
    wc = _wc
    if wc is not None:
        try:
            wc.set_velocity_raw(0.0, 0.0, 0.0)
        except Exception:
            pass


def _mppi_obstacle_cost_fn(occupancy_2d, grid):
    """Đóng gói occ2d_native.costmap() (0-254 kiểu ROS costmap_2d, đã dùng
    sẵn cho /costmap của Map2D — xem occupancy_2d.get_costmap_wire()) thành
    một callback (xs, ys world mét) -> chi phí, cho MPPIFollower.step().

    Cache theo map_version — costmap là một lượt BFS toàn lưới 800×800,
    không rẻ để dựng lại mỗi tick 20 Hz khi bản đồ chưa đổi (cùng ý tưởng
    cache-theo-phiên-bản của drivers/livox_ros2.py's get_pointcloud_binary).
    Trả None nếu native chưa nạp được — caller tự bỏ qua chi phí vật cản,
    KHÔNG rơi về nhân Python (bản đồ 800×800 mỗi tick 20 Hz là quá đắt cho
    một BFS Python thuần — xem cùng lý do occ2d_native.cluster() không có
    đường lui numpy).
    """
    global _mppi_costmap_version, _mppi_costmap
    from native import occ2d_native
    if not occ2d_native.available():
        return None

    ver = occupancy_2d.get_map_version()
    if ver != _mppi_costmap_version or _mppi_costmap is None:
        radius = int(math.ceil(0.30 / occupancy_2d.RESOLUTION))     # ~ROBOT_RADIUS_M
        infl = int(math.ceil(0.55 / occupancy_2d.RESOLUTION))       # ~+CLEARANCE_M
        cm = occ2d_native.costmap(grid, radius, infl, weight=4.0, mark_unknown=True)
        if cm is None:
            return None
        _mppi_costmap = cm
        _mppi_costmap_version = ver

    costmap = _mppi_costmap
    dim = costmap.shape[0]
    res = occupancy_2d.RESOLUTION
    half = dim // 2

    def cost_fn(xs, ys):
        ix = np.floor(xs / res).astype(np.int64) + half
        iy = np.floor(ys / res).astype(np.int64) + half
        out = np.full(xs.shape, 254.0, dtype=np.float64)   # ngoài lưới = coi như lethal
        inb = (ix >= 0) & (ix < dim) & (iy >= 0) & (iy < dim)
        out[inb] = costmap[iy[inb], ix[inb]].astype(np.float64)
        # 255 (unknown) không phải "chắc chắn va" như 254/253 — hạ về mức
        # phạt nhẹ giống UNKNOWN_COST của path_planner, tránh MPPI coi vùng
        # chưa quét y hệt vật cản thật rồi đứng khựng lại giữa phòng trống.
        out[out >= 255] = 20.0
        return out

    return cost_fn


def _get_mppi():
    global _mppi
    if _mppi is None:
        from . import mppi_follow
        _mppi = mppi_follow.MPPIFollower(
            k=MPPI_K, horizon=MPPI_HORIZON, dt=MPPI_DT,
            v_max=WEB_MAX_SPEED, omega_max=MAX_OMEGA,
        )
    return _mppi


# Cảnh báo đi qua dispatcher dùng chung để có priority/cooldown/hàng đợi ngắn.
# Âm thanh chỉ là thông báo; hành động dừng an toàn luôn xảy ra trước lời gọi.
def _play_alert(key: str) -> None:
    try:
        from . import audio_events
        audio_events.emit(key)
    except Exception as e:
        print(f"[loco] _play_alert({key!r}) lỗi: {e}")


def _follow_step(path_planner, occupancy_2d):
    global _follow_state, _follow_msg, _follow_idx, _follow_version, _last_cmd_ts, _follow_run
    global _follow_last_replan, _blocked_since, _blocked_retries, _follow_last_retry
    global _blocked_alert_count, _mppi_was_driving, _follow_owner

    can, why = _check_can_move()
    if not can:
        _follow_state, _follow_msg = "blocked", why
        _safe_zero()
        return

    pose, why = _pose_fresh()
    if pose is None:
        _follow_state, _follow_msg = "blocked", why      # P6
        _safe_zero()
        return

    # Tính lại đường định kỳ (REPLAN_PERIOD_S) — path lúc lập chỉ biết bản đồ
    # tại đúng thời điểm bấm điểm, không tự nhìn lại. Goal lấy từ path ĐANG CÓ
    # (không đổi qua các lần replan, chỉ đoạn từ vị trí hiện tại tới nó đổi).
    # plan_to() tự lấy pose hiện tại làm điểm xuất phát khi không truyền start.
    # Lỗi replan (mất bản đồ, đích tạm không thấy...) thì cứ đi tiếp với
    # đường cũ — một lần tính lại trục trặc không phải lý do huỷ cả chuyến.
    now_mono = time.monotonic()
    if now_mono - _follow_last_replan >= REPLAN_PERIOD_S:
        _follow_last_replan = now_mono
        prev = path_planner.get_path()
        goal = prev.get("goal") or {}
        if goal.get("x") is not None:
            # PHẢI truyền lại goal_yaw đang có — thiếu dòng này thì mỗi lần
            # replan (mỗi REPLAN_PERIOD_S=1.5s, gần như chắc chắn xảy ra
            # trước khi robot tới nơi) sẽ gọi plan_to() với goal_yaw mặc
            # định None, XOÁ MẤT hướng người dùng đã chọn trước khi robot
            # kịp tới đích để quay theo nó (bug quan sát thực tế: robot chỉ
            # đi tới điểm chứ không quay theo hướng đã chọn).
            path_planner.plan_to(goal["x"], goal["y"], goal_yaw=prev.get("goal_yaw"))

    info = path_planner.get_path()
    pts = [(p["x"], p["y"]) for p in info.get("path") or []]
    if len(pts) < 2:
        _follow_state, _follow_msg = "blocked", "chưa có đường đi"
        _safe_zero()
        return

    # Đường mới (user bấm điểm khác) → bắt đầu lại từ đầu.
    ver = info.get("version", -1)
    if ver != _follow_version:
        _follow_version, _follow_idx = ver, 0
        _mppi_was_driving = False   # đường đổi — chuỗi điều khiển MPPI cũ hết nghĩa

    x, y, yaw = pose["x"], pose["y"], pose["yaw"]

    # Tới đích (vị trí)? Nếu Map2D.jsx có gửi kèm goal_yaw (bấm-rồi-rê chuột
    # chọn hướng — xem api/map2d_api.py's PlanRequest.yaw), quay tại chỗ về
    # đúng hướng đó trước khi báo "reached", thay vì dừng ngay. Không có
    # goal_yaw thì y hệt hành vi cũ.
    #
    # Hysteresis vị trí — ĐÃ vào "aligning" thì tha rộng hơn (ALIGN_DRIFT_TOL_M)
    # thay vì soi lại đúng GOAL_TOL_M mỗi tick: robot 2 chân xoay tại chỗ góc
    # lớn (gần 180°) KHÔNG đứng yên tuyệt đối — bước chân khi xoay tự trôi vị
    # trí vài chục cm. Soi GOAL_TOL_M (0.25m) suốt lúc đang xoay khiến quay dở
    # (chưa đủ GOAL_YAW_TOL_RAD) đã bị rớt hẳn khỏi "aligning" giữa chừng (quay
    # lại lái theo waypoint, MẤT mục tiêu góc đang xoay dở) — đúng triệu chứng
    # "không dừng đúng góc". Ngưỡng VÀO aligning vẫn chặt (GOAL_TOL_M) như cũ,
    # chỉ ngưỡng Ở LẠI mới nới.
    gx, gy = pts[-1]
    dist_to_goal = math.dist((x, y), (gx, gy))
    pos_tol = ALIGN_DRIFT_TOL_M if _follow_state == "aligning" else GOAL_TOL_M
    if dist_to_goal <= pos_tol:
        goal_yaw = info.get("goal_yaw")
        if goal_yaw is not None:
            yaw_err = _wrap_to_pi(goal_yaw - yaw)
            # CẦN CẢ HAI trước khi báo "reached": góc đã đúng (GOAL_YAW_TOL_RAD)
            # VÀ vị trí đã thật sự về lại GOAL_TOL_M (KHÔNG phải ALIGN_DRIFT_
            # TOL_M nới ở trên — cái đó chỉ để không bị rớt khỏi pha "aligning"
            # giữa chừng, KHÔNG có nghĩa được phép dừng hẳn khi còn lệch tới
            # đó). Thiếu bước so lại GOAL_TOL_M ở đây từng khiến robot dừng
            # "đã tới đích" dù còn lệch tới 0.6m — đúng triệu chứng "góc đúng
            # nhưng lệch xa điểm". Còn thiếu điều kiện nào thì tiếp tục quay
            # (nếu góc chưa đúng) + ghim vị trí bằng vy (luôn chạy, kể cả khi
            # góc đã đúng rồi mà vị trí còn lệch) tới khi cả hai đạt.
            need_turn = abs(yaw_err) > GOAL_YAW_TOL_RAD
            if need_turn or dist_to_goal > GOAL_TOL_M:
                omega = max(-MAX_OMEGA, min(MAX_OMEGA, K_OMEGA * yaw_err)) if need_turn else 0.0
                # Ghim vị trí nhẹ bằng đi ngang (vy) trong lúc xoay/đứng yên —
                # bù đúng phần trôi mà ALIGN_DRIFT_TOL_M ở trên chỉ đang THA,
                # không tự sửa. Sai số vị trí quy về khung THÂN ROBOT (trái/
                # phải so với hướng đang đứng), chỉ lấy phần "trái/phải" (vy) —
                # phần "trước/sau" bỏ qua có chủ ý, kẹp vx=0 xuyên suốt pha này
                # (không vừa tiến/lùi vừa xoay góc lớn, lo ngại thăng bằng như
                # TURN_FIRST_RAD ở trên).
                dx_goal, dy_goal = gx - x, gy - y
                lat_err = -dx_goal * math.sin(yaw) + dy_goal * math.cos(yaw)
                vy = max(-ALIGN_LATERAL_MAX_MPS,
                         min(ALIGN_LATERAL_MAX_MPS, K_LATERAL * lat_err))
                _follow_state = "aligning"
                _follow_msg = (f"quay về hướng đích, lệch {math.degrees(yaw_err):.0f}°" if need_turn
                                else f"ghim lại vị trí, còn lệch {dist_to_goal:.2f}m")
                _last_cmd_ts = time.monotonic()
                _wc.set_velocity_raw(0.0, vy, omega)
                return
        first_reached = _follow_state != "reached"
        _follow_state, _follow_msg = "reached", "đã tới đích"
        _safe_zero()
        if first_reached:
            _play_alert("destinationReached")
        return

    # Con trỏ chỉ tiến, không lùi — tránh nhảy về đoạn đã đi khi đường cắt nhau.
    while _follow_idx < len(pts) - 2 and \
            math.dist((x, y), pts[_follow_idx + 1]) < math.dist((x, y), pts[_follow_idx]):
        _follow_idx += 1

    # Điểm lookahead: đi dọc các waypoint còn lại tới khi vượt LOOKAHEAD_M.
    tx, ty = pts[-1]
    for i in range(_follow_idx, len(pts)):
        if math.dist((x, y), pts[i]) >= LOOKAHEAD_M:
            tx, ty = pts[i]
            break

    # P6 (mới): vật cản MỚI chắn đoạn sắp đi tới → dừng NGAY, báo bằng âm
    # thanh (lặp lại tối đa BLOCKED_ALERT_MAX_REPEATS lần, mỗi lần cách nhau
    # BLOCKED_RETRY_PERIOD_S — xem docstring hằng số đó), rồi TỰ THỬ LẠI
    # plan_to() về đúng đích gốc (_follow_goal) mỗi nhịp đó — bản đồ occupancy
    # đang sống nên A* có thể tự tìm được lối khác quanh vật cản, hoặc vật cản
    # chỉ tạm thời (người đi ngang). Tìm được đường mới bất kỳ lúc nào (kể cả
    # sau khi đã hết lượt kêu) thì dừng cảnh báo và đi tiếp NGAY. Chỉ bỏ cuộc
    # hẳn (dừng + xoá đường + báo lại bằng âm thanh) sau BLOCKED_MAX_RETRIES
    # lần không tìm được đường nào không bị chặn ngay từ đoạn đầu.
    if _path_blocked(x, y, tx, ty, occupancy_2d):
        _safe_zero()
        now = time.monotonic()

        if _blocked_since is None:
            # Lần đầu vào trạng thái này — kêu lần 1/BLOCKED_ALERT_MAX_REPEATS.
            _blocked_since = now
            _blocked_retries = 0
            _follow_last_retry = now
            _blocked_alert_count = 1
            _play_alert("obstacleDetected")
            _follow_state = "blocked"
            _follow_msg = "vật cản chắn đường — đang thử tìm đường khác"
            return

        if now - _follow_last_retry < BLOCKED_RETRY_PERIOD_S:
            _follow_msg = f"vật cản chắn đường — đã thử {_blocked_retries}/{BLOCKED_MAX_RETRIES} lần"
            return

        _follow_last_retry = now
        _blocked_retries += 1
        _play_alert("routeReplanning")
        result = (path_planner.plan_to(*_follow_goal, goal_yaw=_follow_goal_yaw)
                 if _follow_goal else {"ok": False})
        still_blocked = True
        if result.get("ok"):
            new_pts = [(p["x"], p["y"]) for p in result.get("path") or []]
            if len(new_pts) >= 2:
                still_blocked = _path_blocked(
                    new_pts[0][0], new_pts[0][1], new_pts[1][0], new_pts[1][1], occupancy_2d
                )
            else:
                still_blocked = False   # đích quá gần để có đoạn đầu, coi như hết chặn

        if result.get("ok") and not still_blocked:
            # Tìm được đường khác — đi tiếp bình thường ngay từ tick sau (đọc
            # lại info/pts ở đầu _follow_step()). Dừng cảnh báo ngay, kể cả
            # đang giữa chừng chuỗi lặp — không cần kêu đủ 3 lần mới cho đi.
            _blocked_since = None
            _blocked_alert_count = 0
            _blocked_retries = 0
            _follow_version = -1
            _follow_state = "turning"
            _follow_msg = "đã tìm được đường khác, tiếp tục"
            _play_alert("obstacleCleared")
            return

        if _blocked_retries >= BLOCKED_MAX_RETRIES:
            _play_alert("pathNotFound")
            _follow_state = "blocked"
            _follow_msg = f"không tìm được đường sau {_blocked_retries} lần thử — đã dừng hẳn"
            _follow_run = False
            _follow_owner = None   # tự bỏ cuộc — trả quyền cho bên khác gọi start_follow()
            _blocked_since = None
            _blocked_alert_count = 0
            path_planner.clear()
        else:
            # Vẫn chưa tìm được đường — kêu lại nếu CHƯA đủ BLOCKED_ALERT_MAX_
            # REPEATS lần, còn không thì âm thầm thử tiếp (đỡ phiền), vẫn tiếp
            # tục thử tới hết BLOCKED_MAX_RETRIES như cũ.
            if _blocked_alert_count < BLOCKED_ALERT_MAX_REPEATS:
                _blocked_alert_count += 1
                _play_alert("obstacleDetected")
            _follow_msg = f"vật cản chắn đường — đã thử {_blocked_retries}/{BLOCKED_MAX_RETRIES} lần"
        return

    # Không (còn) bị chặn — dọn cờ retry nếu vừa thoát khỏi một chuỗi thử lại
    # (vd vật cản tự biến mất đúng lúc chưa tới giờ thử lại tiếp theo).
    if _blocked_since is not None:
        _blocked_since = None
        _blocked_retries = 0
        _blocked_alert_count = 0
        _play_alert("obstacleCleared")

    dx, dy = tx - x, ty - y
    fwd = dx * math.cos(yaw) + dy * math.sin(yaw)
    left = -dx * math.sin(yaw) + dy * math.cos(yaw)
    head_err = math.atan2(left, fwd)

    omega = max(-MAX_OMEGA, min(MAX_OMEGA, K_OMEGA * head_err))
    # Hysteresis: đang quay (_follow_state=="turning") thì dùng ngưỡng THOÁT
    # nhỏ hơn hẳn (TURN_EXIT_RAD) — phải quay gần xong mới cho đi, không nhả
    # ra ngay lúc vừa lọt dưới ngưỡng VÀO (TURN_FIRST_RAD). KHÔNG đổi dù chọn
    # bộ điều khiển nào cho nhánh "driving" bên dưới — ngưỡng quay-trước-rồi-
    # đi này tuned theo lo ngại thăng bằng khi bước chéo góc lớn, đã kiểm
    # chứng trên robot thật (xem docstring module).
    threshold = TURN_EXIT_RAD if _follow_state == "turning" else TURN_FIRST_RAD
    if abs(head_err) > threshold:
        # Quay tại chỗ trước — chưa đủ thẳng hướng thì không bước.
        vx = 0.0
        _follow_state = "turning"
        _mppi_was_driving = False
    elif FOLLOW_CONTROLLER == "mppi":
        # MPPI: nhìn cả đường VÀ vật cản trong cửa sổ T bước, xem
        # drivers/mppi_follow.py. Reset chuỗi điều khiển danh nghĩa khi VỪA
        # vào "driving" (từ "turning"/"blocked") — chuỗi cũ ứng với hướng đi
        # trước đó, giữ lại chỉ làm chậm hội tụ chứ không sai.
        mppi = _get_mppi()
        if not _mppi_was_driving:
            mppi.reset()
        _mppi_was_driving = True
        obstacle_cost_fn = _mppi_obstacle_cost_fn(occupancy_2d, occupancy_2d.get_class_grid())
        vx, omega, _mppi_info = mppi.step((x, y, yaw), pts[_follow_idx:], obstacle_cost_fn)
        _follow_state = "driving"
    else:
        # Vào cua thì chậm lại; scale theo cos để góc lớn tự nhỏ vx.
        vx = WEB_MAX_SPEED * max(0.25, math.cos(head_err))
        _follow_state = "driving"
    _follow_msg = f"err={math.degrees(head_err):.0f}° wp={_follow_idx + 1}/{len(pts)}"

    _last_cmd_ts = time.monotonic()
    _wc.set_velocity_raw(vx, 0.0, omega)


_FOLLOW_OWNER_LABELS = {"manual": "điều khiển thủ công", "script": "kịch bản"}


def start_follow(owner: str = "manual") -> dict:
    """Bắt đầu đi theo đường đã tính. Vẫn qua đủ P1/P2/P6.

    owner: "manual" (mặc định, Map2D/DELETE-POST /api/locomotion/follow) hay
    "script" (drivers/script_runner.py) — xem docstring _follow_owner. Từ
    chối (KHÔNG âm thầm ghi đè) nếu đang bị BÊN KHÁC giữ; cùng bên gọi lại thì
    coi như "đang đi rồi" như hành vi cũ.
    """
    global _follow_thread, _follow_run, _follow_state, _follow_msg, _follow_version
    global _follow_goal, _follow_goal_yaw, _blocked_since, _blocked_retries, _blocked_alert_count
    global _follow_owner
    with _lock:
        can, why = _check_can_move()
        if not can:
            return {"ok": False, "error": why, **status_brief()}
        if _follow_run and _follow_owner is not None and _follow_owner != owner:
            other = _FOLLOW_OWNER_LABELS.get(_follow_owner, _follow_owner)
            return {"ok": False, "error": f"đang bị chiếm bởi {other} — dừng đó trước"}
        from . import path_planner
        info = path_planner.get_path()
        if len(info.get("path") or []) < 2:
            return {"ok": False, "error": "chưa có đường đi — chọn điểm trên bản đồ trước"}
        pose, pwhy = _pose_fresh()
        if pose is None:
            return {"ok": False, "error": pwhy}
        if _follow_run:
            return {"ok": True, "following": True, "note": "đang đi rồi"}
        goal = info.get("goal") or {}
        _follow_goal = (goal["x"], goal["y"]) if goal.get("x") is not None else None
        _follow_goal_yaw = info.get("goal_yaw")
        _blocked_since = None
        _blocked_retries = 0
        _blocked_alert_count = 0
        _follow_run = True
        _follow_owner = owner
        _follow_state, _follow_msg = "turning", ""
        _follow_version = -1
        _follow_thread = threading.Thread(
            target=_follow_loop, name="loco_follow", daemon=True
        )
        _follow_thread.start()
        _play_alert("navigationStarted")
        return {"ok": True, "following": True, "waypoints": info.get("waypoints")}


def stop_follow(owner: Optional[str] = None) -> dict:
    """Dừng bám đường + zero vận tốc. An toàn khi gọi lúc không chạy.

    owner=None (mặc định) = ÉP DỪNG bất kể ai đang giữ — dùng cho estop/
    disarm/đổi FSM/teardown, các đường an toàn PHẢI luôn dừng được. owner=
    "manual"/"script" = chỉ dừng nếu ĐÚNG bên đang giữ (_follow_owner khớp);
    khác thì no-op, KHÔNG cho bên kia dừng nhầm follow không phải của mình
    (xem docstring _follow_owner) — trả ok=True vẫn (không phải lỗi, chỉ đơn
    giản là "không có gì của bạn để dừng").
    """
    global _follow_run, _follow_thread, _follow_state, _follow_owner
    global _blocked_since, _blocked_retries, _blocked_alert_count
    t = None
    with _lock:
        if owner is not None and _follow_owner is not None and _follow_owner != owner:
            return {"ok": True, "following": _follow_run, "note": "không phải chủ, bỏ qua"}
        was = _follow_run
        _follow_run = False
        _follow_owner = None
        _blocked_since = None
        _blocked_retries = 0
        _blocked_alert_count = 0
        t, _follow_thread = _follow_thread, None
    if t is not None and t.is_alive():
        t.join(timeout=1.0)
    _safe_zero()
    if was:
        _follow_state = "idle"
    return {"ok": True, "following": False}


# ------------------------------------------------------------------- status

def _fsm_ok(fsm: Optional[int], age: float) -> bool:
    """FSM có CHẶN không — dùng chung điều kiện với _fsm_gate().

    True = không có gì cản (kể cả khi FSM chưa rõ, đúng luật arm_ctrl). Chỉ
    False khi ĐỌC ĐƯỢC một FSM nằm ngoài VALID_WALK_FSM.
    """
    if fsm is None or age > FSM_STALE_S:
        return True                      # chưa rõ → không chặn, chỉ cảnh báo
    return fsm in VALID_WALK_FSM


def status_brief() -> dict:
    fsm, age = _fsm_seen()
    return {
        "armed": _armed,
        "fsm": fsm,
        "fsm_label": _FSM_LABELS.get(fsm, str(fsm)) if fsm is not None else None,
        "fsm_ok": _fsm_ok(fsm, age),
    }


def get_status() -> dict:
    """Không blocking — chỉ đọc cache. An toàn để UI poll."""
    _deadman_tick()
    wc = _wc
    if wc is None:
        return {
            "ready": False, "error": _err, "iface": _iface,
            "armed": False, "following": False,
            "policies": _policies(),
        }
    vx, vy, om = wc.velocity()
    fsm, fsm_age = _fsm_seen()          # giữ giá trị tốt cuối cùng + tuổi
    # Nguồn đang thắng trong _fsm_seen — để phân biệt "broadcast" (thụ động,
    # đáng tin) vs "rpc" (cache heartbeat) khi chẩn đoán từ ngoài.
    with _sport_lock:
        _fsm_src_p, _ts_p = _sport_fsm, _sport_ts
    if _fsm_src_p is not None and _ts_p > 0 and time.monotonic() - _ts_p <= FSM_STALE_S:
        fsm_source = "broadcast"
    else:
        fsm_source = "rpc" if wc.fsm_cached()[0] is not None else None
    can, msg = _check_can_move()
    return {
        "ready": True,
        "error": None,
        "iface": _iface,
        "armed": _armed,
        "can_move": can,
        # Tách hẳn hai khái niệm: chặn thật vs chỉ cảnh báo. Gộp chung thì UI
        # hiện "FSM chưa rõ" như một lỗi và người dùng tưởng không bấm được.
        "blocked_reason": (msg or None) if not can else None,
        "warning": (msg or None) if can else None,
        "fsm": fsm,
        "fsm_label": _FSM_LABELS.get(fsm, str(fsm)) if fsm is not None else None,
        "fsm_ok": _fsm_ok(fsm, fsm_age),
        "fsm_age_s": (round(fsm_age, 2) if fsm_age != float("inf") else None),
        "fsm_source": fsm_source,
        "vx": round(vx, 3), "vy": round(vy, 3), "omega": round(om, 3),
        "rpc_errors": wc.rpc_errors,
        # Transport success and firmware command acceptance are separate
        # signals; expose both for diagnosing a robot that does not move.
        "move_ack": wc.move_status(),
        "following": _follow_run,
        "follow_state": _follow_state,
        "follow_msg": _follow_msg,
        # None = không đang trong chuỗi thử né vật cản. Khác None = đang thử,
        # xem retry-and-avoid trong _follow_step() — frontend dùng để hiện
        # "đang thử lại (3/10)" thay vì chỉ "blocked" im lặng.
        "blocked_retries": _blocked_retries if _blocked_since is not None else None,
        "blocked_retry_max": BLOCKED_MAX_RETRIES,
        "deadman_trips": _deadman_trips,
        "policies": _policies(),
    }


def _policies() -> dict:
    return {
        "valid_walk_fsm": sorted(VALID_WALK_FSM),
        "max_speed": WEB_MAX_SPEED,
        "max_omega": MAX_OMEGA,
        "deadman_s": DEADMAN_S,
        "odom_stale_s": ODOM_STALE_S,
        "goal_tol_m": GOAL_TOL_M,
        "lookahead_m": LOOKAHEAD_M,
    }
