"""_balance_vy(): equalize left/right vy response for manual driving.

Measured 2026-08-25 driving the real robot: for the same commanded |vy| and
duration, RIGHT (vy<0) reaches close to the commanded speed while LEFT
(vy>0) reaches only a small fraction of it, even at full command — a real
gait asymmetry, not noise (5/5 trials same direction). Since the weak side
can never be fixed by amplifying past the user's requested value (that would
mean commanding more than asked, risking exceeding configured vy limits),
the algorithm must equalize by holding the STRONG side back to match the
WEAK side's actual achieved rate — never amplify (gain <= 1 always).
"""

import time

from drivers import locomotion


def _reset_balance_state():
    locomotion._vy_rate["pos"] = 1.0
    locomotion._vy_rate["neg"] = 1.0
    locomotion._vy_last_cmd = 0.0
    locomotion._vy_last_cmd_ts = 0.0
    locomotion._vy_last_sign = 0


def test_no_history_passes_through_unchanged():
    _reset_balance_state()
    assert locomotion._balance_vy(0.15) == 0.15
    _reset_balance_state()
    assert locomotion._balance_vy(-0.15) == -0.15


def test_zero_command_resets_history(monkeypatch):
    _reset_balance_state()
    locomotion._balance_vy(0.15)
    assert locomotion._balance_vy(0.0) == 0.0
    assert locomotion._vy_last_sign == 0
    assert locomotion._vy_last_cmd == 0.0


def test_stale_or_sign_changed_history_does_not_learn(monkeypatch):
    _reset_balance_state()
    monkeypatch.setattr("drivers.odometry.get_pose",
                        lambda: {"valid": True, "vy_valid": True, "vy": 0.15})
    locomotion._balance_vy(0.15)
    # Opposite sign next: must NOT treat the previous LEFT command as
    # feedback for RIGHT's own rate.
    locomotion._balance_vy(-0.15)
    assert locomotion._vy_rate["neg"] == 1.0
    assert locomotion._vy_rate["pos"] == 1.0  # first call had no prior history either


def test_weak_left_pulls_right_gain_down_to_match(monkeypatch):
    """Core scenario from the real measurement: right tracks its own command
    almost perfectly (rate~1.0), left only achieves ~20% of its command even
    at full request. Right's applied gain must shrink toward left's rate —
    left's own gain must stay at 1.0 (never amplified beyond what was asked)."""
    _reset_balance_state()

    # Teach RIGHT: commands track well (measured ~= commanded).
    measured = {"vy": 0.0}
    monkeypatch.setattr("drivers.odometry.get_pose",
                        lambda: {"valid": True, "vy_valid": True, "vy": measured["vy"]})
    for _ in range(30):
        cmd = locomotion._balance_vy(-0.15)
        measured["vy"] = cmd * 0.95  # right nearly tracks the sent command
        locomotion._vy_last_cmd_ts = time.monotonic()  # keep history "fresh"
    rate_right = locomotion._vy_rate["neg"]
    assert rate_right > 0.85, "right should converge close to its own commanded rate"

    # Teach LEFT: only ~20% of the command is ever achieved, even sustained.
    _reset_balance_state.__wrapped__ = None  # no-op, keep right's learned rate
    locomotion._vy_last_cmd, locomotion._vy_last_cmd_ts, locomotion._vy_last_sign = 0.0, 0.0, 0
    for _ in range(30):
        cmd = locomotion._balance_vy(0.15)
        measured["vy"] = cmd * 0.20  # left only ever achieves 20% of what's sent
        locomotion._vy_last_cmd_ts = time.monotonic()
    rate_left = locomotion._vy_rate["pos"]
    assert rate_left < 0.35, "left's learned rate should reflect its real weakness"

    # Now the balance must show up: sending -0.15 (right) again must come out
    # SMALLER in magnitude than 0.15 (left), because right gets held back to
    # match left's weaker real-world rate.
    locomotion._vy_last_cmd, locomotion._vy_last_cmd_ts, locomotion._vy_last_sign = 0.0, 0.0, 0
    right_out = locomotion._balance_vy(-0.15)
    left_out = locomotion._balance_vy(0.15)
    assert abs(right_out) < 0.15 - 1e-9, "right must be held back once left is known weaker"
    assert left_out == 0.15, "left must never be amplified past the requested value"
    assert abs(right_out) < abs(left_out) + 1e-9


def test_gain_never_amplifies_past_requested_value(monkeypatch):
    """Even if a side's measured rate comes back ABOVE 1.0 (odometry noise,
    overshoot), the applied gain must never exceed 1.0 for that side alone —
    balance only ever holds the relatively-stronger side back."""
    _reset_balance_state()
    monkeypatch.setattr("drivers.odometry.get_pose",
                        lambda: {"valid": True, "vy_valid": True, "vy": 0.5})  # way over-reports
    for _ in range(20):
        locomotion._balance_vy(0.15)
        locomotion._vy_last_cmd_ts = time.monotonic()
    out = locomotion._balance_vy(0.15)
    assert abs(out) <= 0.15 + 1e-9


def test_stale_vy_during_sportmode_fallback_does_not_learn(monkeypatch):
    """odometry.get_pose() reports valid=True but vy_valid=False while the
    sportmode fallback is active (primary odom stale >1s) — its own vx/vy/vyaw
    are deliberately frozen (different frame, see odometry.py _on_sportmode).
    Learning from that frozen value would skew the gain based on data that no
    longer reflects the robot's actual current response."""
    _reset_balance_state()
    monkeypatch.setattr("drivers.odometry.get_pose",
                        lambda: {"valid": True, "vy_valid": False, "vy": 0.5})
    for _ in range(20):
        locomotion._balance_vy(0.15)
        locomotion._vy_last_cmd_ts = time.monotonic()
    assert locomotion._vy_rate["pos"] == 1.0, "gain must not move while vy is stale"


def test_forced_alignment_velocity_preserves_explicit_lateral_bias(monkeypatch):
    sent = []

    class FakeWalkController:
        def set_velocity_raw(self, vx, vy, omega):
            sent.append((vx, vy, omega))
            return vx, vy, omega

    monkeypatch.setattr(locomotion, "_wc", FakeWalkController())
    monkeypatch.setattr(locomotion, "_follow_owner", None)
    monkeypatch.setattr(locomotion, "stop_follow", lambda: None)
    monkeypatch.setattr(
        locomotion,
        "_balance_vy",
        lambda _vy: (_ for _ in ()).throw(
            AssertionError("forced alignment command must bypass auto-balance")),
    )

    result = locomotion.set_velocity(0.0, 0.35, 0.0, _force=True)

    assert result["ok"] is True
    assert sent == [(0.0, 0.35, 0.0)]
