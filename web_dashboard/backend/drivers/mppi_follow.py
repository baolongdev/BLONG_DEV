"""mppi_follow.py — bộ điều khiển bám đường kiểu MPPI (Model Predictive Path
Integral, Williams et al. 2017; đây là biến thể "thực dụng" hay dùng trong
robot thực tế — cùng kiểu Nav2's MPPI controller), THUẦN numpy, KHÔNG ROS.

Ý tưởng, khác pure-pursuit (locomotion.py's _follow_step hiện tại) thế nào:
pure-pursuit chỉ nhìn MỘT điểm lookahead trên đường và dùng một công thức P
tường minh cho omega — không biết gì về vật cản (việc né vật cản là của
_path_blocked(), chỉ nhìn tim đường phía trước rồi DỪNG CỨNG nếu bị chặn).
MPPI nhìn cả một cửa sổ T bước tới, thử NHIỀU chuỗi điều khiển ngẫu nhiên,
mô phỏng động học, CHẤM ĐIỂM từng chuỗi theo (bám đường + né vật cản + mượt
điều khiển + tiến lên phía trước), rồi lấy trung bình có trọng số (softmax
theo -cost/lambda) làm chuỗi điều khiển mới — receding horizon, dịch cửa sổ
mỗi bước.

Module này CHỈ tính (vx, omega) — không tự đọc occupancy_2d/path_planner,
không tự gửi lệnh xuống robot. Giữ vậy để test được với lưới/đường tổng hợp,
không cần map/robot thật. Caller (locomotion.py) tự quy đổi bản đồ ra
obstacle_cost_fn (world mét -> chi phí) và tự gọi set_velocity_raw() với kết
quả trả về, y hệt public API mà pure-pursuit vẫn dùng — MPPI không thay bất
cứ cổng an toàn nào xung quanh nó (P1-P6, turn-first-then-drive, deadman,
_path_blocked dừng cứng) — xem docstring locomotion.py._follow_step.
"""

from __future__ import annotations

import math
from typing import Callable, List, Optional, Sequence, Tuple

import numpy as np


def _wrap_to_pi(a: np.ndarray) -> np.ndarray:
    return (a + np.pi) % (2.0 * np.pi) - np.pi


def _point_segment_progress(px: np.ndarray, py: np.ndarray,
                            seg_a: np.ndarray, seg_b: np.ndarray,
                            seg_cum_len: np.ndarray):
    """Với MỖI điểm (px[i], py[i]), tìm đoạn gần nhất trong polyline
    seg_a[j]->seg_b[j] và trả về (khoảng_cách_vuông_góc, góc_tiếp_tuyến,
    tiến_độ_dọc_đường = độ dài luỹ kế tới đoạn đó + phần chiếu trong đoạn).

    Vector hoá trên CẢ hai trục (điểm × đoạn) — số đoạn sau khi A*/Theta* +
    string-pulling chỉ còn vài chục, số điểm rollout K*T cỡ vài nghìn, nên
    ma trận (n_pts, n_segs) vẫn rẻ.
    """
    ab = seg_b - seg_a  # (S,2)
    ab_len2 = np.sum(ab * ab, axis=-1)
    ab_len2 = np.where(ab_len2 < 1e-9, 1e-9, ab_len2)
    seg_len = np.sqrt(ab_len2)

    ar_x = px[:, None] - seg_a[None, :, 0]
    ar_y = py[:, None] - seg_a[None, :, 1]
    t = (ar_x * ab[None, :, 0] + ar_y * ab[None, :, 1]) / ab_len2[None, :]
    t = np.clip(t, 0.0, 1.0)

    proj_x = seg_a[None, :, 0] + t * ab[None, :, 0]
    proj_y = seg_a[None, :, 1] + t * ab[None, :, 1]
    dist = np.hypot(px[:, None] - proj_x, py[:, None] - proj_y)  # (n_pts, S)

    best = np.argmin(dist, axis=1)
    n = px.shape[0]
    idx = np.arange(n)
    best_dist = dist[idx, best]
    tangent = np.arctan2(ab[best, 1], ab[best, 0])
    progress = seg_cum_len[best] + t[idx, best] * seg_len[best]
    return best_dist, tangent, progress


class MPPIFollower:
    """Một bộ nhớ (chuỗi điều khiển danh nghĩa) + step() không trạng thái ẩn
    nào khác — reset() mỗi khi đường đổi hoặc follower vừa thoát "turning".
    """

    def __init__(self, *, k: int = 200, horizon: int = 18, dt: float = 0.1,
                v_max: float = 0.3, omega_max: float = 0.5,
                sigma_v: float = 0.12, sigma_omega: float = 0.5,
                noise_alpha: float = 0.35,
                lam: float = 0.05,
                w_lateral: float = 6.0, w_heading: float = 2.0,
                w_progress: float = 3.0,
                w_smooth_v: float = 0.5, w_smooth_omega: float = 0.5,
                w_obstacle: float = 1.0,
                rng: Optional[np.random.Generator] = None):
        self.k = int(k)
        self.horizon = int(horizon)
        self.dt = float(dt)
        self.v_max = float(v_max)
        self.omega_max = float(omega_max)
        self.sigma_v = float(sigma_v)
        self.sigma_omega = float(sigma_omega)
        self.noise_alpha = float(noise_alpha)
        self.lam = float(lam)
        self.w_lateral = float(w_lateral)
        self.w_heading = float(w_heading)
        self.w_progress = float(w_progress)
        self.w_smooth_v = float(w_smooth_v)
        self.w_smooth_omega = float(w_smooth_omega)
        self.w_obstacle = float(w_obstacle)
        self._rng = rng if rng is not None else np.random.default_rng()
        self._U = np.zeros((self.horizon, 2), dtype=np.float64)

    def reset(self):
        self._U[:] = 0.0

    def step(
        self,
        pose: Tuple[float, float, float],
        path_pts: Sequence[Tuple[float, float]],
        obstacle_cost_fn: Optional[Callable[[np.ndarray, np.ndarray], np.ndarray]] = None,
    ) -> Tuple[float, float, dict]:
        """pose: (x, y, yaw) hiện tại (world mét/rad).
        path_pts: các waypoint CÒN LẠI phía trước (world mét), >= 2 điểm.
        obstacle_cost_fn(xs, ys) -> mảng chi phí cùng shape, càng lớn càng
        tệ; None = bỏ qua chi phí vật cản (dùng khi test không có bản đồ).

        Trả (vx, omega, info) — info chỉ để debug/hiển thị, không ai bắt
        buộc phải đọc.
        """
        if len(path_pts) < 2:
            raise ValueError("path_pts cần ít nhất 2 điểm")

        x0, y0, yaw0 = pose
        path = np.asarray(path_pts, dtype=np.float64)
        seg_a, seg_b = path[:-1], path[1:]
        seg_len = np.hypot(*(seg_b - seg_a).T)
        seg_cum_len = np.concatenate([[0.0], np.cumsum(seg_len)[:-1]])
        total_len = float(seg_cum_len[-1] + seg_len[-1]) if len(seg_len) else 0.0

        K, T, dt = self.k, self.horizon, self.dt

        # --- lấy mẫu K chuỗi điều khiển quanh chuỗi danh nghĩa self._U ----
        # Nhiễu TRẮNG độc lập từng bước gần như luôn dở: một chuỗi 15-20 bước
        # cần NHIỀU bước liên tiếp cùng dấu mới thành "đi thẳng một đoạn" hay
        # "rẽ một góc" có ý nghĩa, mà xác suất cả chuỗi cùng lệch dương độc
        # lập từng bước rất thấp — hầu hết mẫu ra "confetti" dao động quanh
        # 0, trung bình softmax cuối cùng cũng gần 0 dù cost đã đúng hướng
        # (đo thực tế: không làm mượt, robot gần như đứng yên). Làm mượt
        # nhiễu theo trục THỜI GIAN (lọc mũ, noise_alpha) cho ra nhiễu có
        # tương quan — một "đợt" ngẫu nhiên kéo dài vài bước thay vì đổi dấu
        # mỗi bước — nên các chuỗi mang nghĩa (đi thẳng nhanh hơn, rẽ hẳn một
        # góc) được lấy mẫu thường xuyên hơn nhiều với cùng K.
        raw_noise = self._rng.normal(
            loc=0.0, scale=[self.sigma_v, self.sigma_omega], size=(K, T, 2)
        )
        noise = np.empty_like(raw_noise)
        noise[:, 0, :] = raw_noise[:, 0, :]
        a = self.noise_alpha
        for t in range(1, T):
            noise[:, t, :] = a * raw_noise[:, t, :] + (1.0 - a) * noise[:, t - 1, :]

        V = self._U[None, :, :] + noise
        V[:, :, 0] = np.clip(V[:, :, 0], -self.v_max, self.v_max)
        V[:, :, 1] = np.clip(V[:, :, 1], -self.omega_max, self.omega_max)

        # --- mô phỏng động học xe đạp (unicycle), vector hoá trên K -------
        xs = np.full(K, x0, dtype=np.float64)
        ys = np.full(K, y0, dtype=np.float64)
        yaws = np.full(K, yaw0, dtype=np.float64)

        cost = np.zeros(K, dtype=np.float64)
        all_x = np.empty((K, T), dtype=np.float64)
        all_y = np.empty((K, T), dtype=np.float64)

        for t in range(T):
            v_t = V[:, t, 0]
            om_t = V[:, t, 1]
            xs = xs + v_t * np.cos(yaws) * dt
            ys = ys + v_t * np.sin(yaws) * dt
            yaws = _wrap_to_pi(yaws + om_t * dt)
            all_x[:, t] = xs
            all_y[:, t] = ys

            lat_dist, tangent, _progress = _point_segment_progress(
                xs, ys, seg_a, seg_b, seg_cum_len)
            heading_err = _wrap_to_pi(yaws - tangent)
            cost += self.w_lateral * lat_dist ** 2
            cost += self.w_heading * heading_err ** 2

            if t > 0:
                dv = V[:, t, 0] - V[:, t - 1, 0]
                dom = V[:, t, 1] - V[:, t - 1, 1]
                cost += self.w_smooth_v * dv ** 2 + self.w_smooth_omega * dom ** 2

        if obstacle_cost_fn is not None:
            obs = obstacle_cost_fn(all_x.reshape(-1), all_y.reshape(-1)).reshape(K, T)
            cost += self.w_obstacle * obs.sum(axis=1)

        # Tiến độ: chỉ tính ở bước CUỐI (đủ để thưởng đi về phía trước, khỏi
        # phải tích luỹ tiến độ từng bước).
        _final_dist, _final_tangent, final_progress = _point_segment_progress(
            all_x[:, -1], all_y[:, -1], seg_a, seg_b, seg_cum_len)
        cost -= self.w_progress * final_progress

        # --- cập nhật MPPI: trung bình có trọng số softmax(-cost/lambda) --
        cost_min = cost.min()
        weights = np.exp(-(cost - cost_min) / max(self.lam, 1e-6))
        weights_sum = weights.sum()
        if weights_sum < 1e-12 or not np.isfinite(weights_sum):
            weights = np.ones(K) / K  # mọi rollout đều tệ như nhau — không thiên vị
        else:
            weights /= weights_sum

        U_new = np.tensordot(weights, V, axes=(0, 0))  # (T, 2)
        vx, omega = float(U_new[0, 0]), float(U_new[0, 1])
        vx = max(-self.v_max, min(self.v_max, vx))
        omega = max(-self.omega_max, min(self.omega_max, omega))

        # Dịch cửa sổ (receding horizon) — bước cuối lặp lại bước áp chót vì
        # chưa có thông tin gì mới cho nó.
        self._U[:-1] = U_new[1:]
        self._U[-1] = U_new[-1]

        info = {
            "cost_min": float(cost_min),
            "progress_m": float(final_progress.mean()),
            "path_len_m": total_len,
        }
        return vx, omega, info
