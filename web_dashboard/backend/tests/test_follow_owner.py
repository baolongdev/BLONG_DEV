"""_follow_owner — kịch bản (script_runner.py) vs thủ công (Map2D) phải chặn
lẫn nhau rõ ràng thay vì âm thầm giẫm lên nhau khi cùng dùng chung một bộ
đi-theo-đường (locomotion.py's follow loop). Patterned after
test_follow_controller_dispatch.py's fakes/monkeypatch style.
"""

import time

from drivers import locomotion, path_planner


class FakeWalkController:
    def __init__(self):
        self.calls = []

    def set_velocity_raw(self, vx, vy, omega):
        self.calls.append((vx, vy, omega))
        return (vx, vy, omega)

    def bump(self, dvx, dvy, domega):
        self.calls.append((dvx, dvy, domega))
        return (dvx, dvy, domega)

    def velocity(self):
        return (0.0, 0.0, 0.0)


def _prepare(monkeypatch):
    fake_wc = FakeWalkController()
    monkeypatch.setattr(locomotion, "_wc", fake_wc)
    monkeypatch.setattr(locomotion, "_check_can_move", lambda: (True, ""))
    monkeypatch.setattr(locomotion, "_pose_fresh", lambda: ({"x": 0.0, "y": 0.0, "yaw": 0.0}, ""))
    monkeypatch.setattr(path_planner, "get_path", lambda: {
        "path": [{"x": 0.0, "y": 0.0}, {"x": 1.0, "y": 0.0}],
        "goal": {"x": 1.0, "y": 0.0}, "goal_yaw": None, "version": 1,
    })
    # _follow_loop thật sự nói chuyện với path_planner/occupancy_2d/WalkController
    # ở một thread nền — không cần cho test này (chỉ kiểm tra start_follow()'s
    # phần đồng bộ: cờ owner + early-return), thay bằng no-op cho khỏi động
    # tới DDS/hardware thật.
    monkeypatch.setattr(locomotion, "_follow_loop", lambda: None)
    monkeypatch.setattr(locomotion, "_follow_run", False)
    monkeypatch.setattr(locomotion, "_follow_owner", None)
    monkeypatch.setattr(locomotion, "_follow_state", "idle")
    return fake_wc


def _join_follow_thread():
    # start_follow() spawn thread ngay lập tức — _follow_loop là no-op nên
    # thread thoát gần tức thì, join ngắn để tránh nhiễu giữa các test case.
    t = locomotion._follow_thread
    if t is not None:
        t.join(timeout=1.0)


def test_start_follow_rejects_when_held_by_other_owner(monkeypatch):
    _prepare(monkeypatch)
    ok = locomotion.start_follow(owner="script")
    assert ok["ok"] is True
    _join_follow_thread()
    assert locomotion._follow_owner == "script"

    # Thủ công (Map2D) bấm điểm trong lúc kịch bản đang giữ follow — PHẢI bị
    # từ chối rõ ràng, KHÔNG được âm thầm cướp quyền của kịch bản.
    rejected = locomotion.start_follow(owner="manual")
    assert rejected["ok"] is False
    assert "kịch bản" in rejected["error"]
    # Vẫn còn là kịch bản đang giữ — cú bấm thủ công không hề đổi state.
    assert locomotion._follow_owner == "script"


def test_stop_follow_wrong_owner_is_noop(monkeypatch):
    _prepare(monkeypatch)
    locomotion.start_follow(owner="script")
    _join_follow_thread()

    result = locomotion.stop_follow(owner="manual")
    assert result["ok"] is True
    assert result["following"] is True  # vẫn đang chạy — không phải chủ, bỏ qua
    assert locomotion._follow_owner == "script"

    result2 = locomotion.stop_follow(owner="script")
    assert result2["ok"] is True
    assert result2["following"] is False
    assert locomotion._follow_owner is None


def test_stop_follow_force_ignores_owner(monkeypatch):
    # owner=None (mặc định) = ép dừng bất kể ai giữ — dùng cho estop/disarm,
    # PHẢI luôn dừng được kể cả khi kịch bản đang lái.
    _prepare(monkeypatch)
    locomotion.start_follow(owner="script")
    _join_follow_thread()

    result = locomotion.stop_follow()
    assert result["ok"] is True
    assert result["following"] is False
    assert locomotion._follow_owner is None


def test_set_velocity_blocked_while_script_owns_follow(monkeypatch):
    fake_wc = _prepare(monkeypatch)
    locomotion.start_follow(owner="script")
    _join_follow_thread()

    result = locomotion.set_velocity(0.1, 0.0, 0.0)
    assert result["ok"] is False
    assert "kịch bản" in result["error"]
    # Không hề gửi vận tốc xuống WalkController — chặn hẳn trước khi tới đó.
    assert fake_wc.calls == []
    # Follow của kịch bản KHÔNG bị huỷ bởi cú bấm D-pad thủ công.
    assert locomotion._follow_owner == "script"


def test_bump_blocked_while_script_owns_follow(monkeypatch):
    fake_wc = _prepare(monkeypatch)
    locomotion.start_follow(owner="script")
    _join_follow_thread()

    result = locomotion.bump(0.1, 0.0, 0.0)
    assert result["ok"] is False
    assert "kịch bản" in result["error"]
    assert fake_wc.calls == []
    assert locomotion._follow_owner == "script"


def test_manual_follow_and_stop_unaffected_by_owner_change(monkeypatch):
    # Hành vi cũ (chỉ một nguồn gọi, owner mặc định "manual") không đổi.
    fake_wc = _prepare(monkeypatch)
    ok = locomotion.start_follow()
    assert ok["ok"] is True
    _join_follow_thread()
    assert locomotion._follow_owner == "manual"

    result = locomotion.set_velocity(0.1, 0.0, 0.0)
    assert result["ok"] is True
    # stop_follow() (huỷ follow thủ công trước khi lái tay) tự zero vận tốc
    # trước — chỉ cú gửi CUỐI mới là lệnh tay thật sự.
    assert fake_wc.calls[-1] == (0.1, 0.0, 0.0)
    # D-pad thủ công tự huỷ follow thủ công đang chạy — hành vi cũ giữ nguyên.
    assert locomotion._follow_owner is None
    time.sleep(0)  # nhường lượt cho thread no-op (nếu còn) kết thúc gọn


def test_manual_velocity_does_not_inject_zero_when_no_follow(monkeypatch):
    fake_wc = _prepare(monkeypatch)

    result = locomotion.set_velocity(0.3, 0.0, 0.0)

    assert result["ok"] is True
    # Không có follower đang chạy nên lệnh tay phải đi thẳng xuống controller,
    # không có lệnh zero trung gian gây bước-dừng-bước.
    assert fake_wc.calls == [(0.3, 0.0, 0.0)]
