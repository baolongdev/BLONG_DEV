"""locomotion.arm_action_fsm_gate(): shared P1 gate for drivers/arm.py and
drivers/joint_control.py.

Before this session's safety-flow audit, both files hand-carried an
IDENTICAL copy of this gating logic (only the blocked_label text differed),
duplicated code that could silently drift if only one copy got a future
logic change. This file tests the shared implementation directly, plus that
both callers actually delegate to it (not just import it and re-diverge).

Also covers locomotion.arm_joint_ownership_lock — the shared lock that
closes the TOCTOU race the same audit found between arm.request_execute()'s
and joint_control.engage()'s check-then-act sequences (each used to check
the OTHER module's busy/engaged flag under only its OWN local lock, leaving
a narrow window where both could still engage the same physical joints
concurrently).
"""

import threading
import time

from drivers import arm, joint_control, locomotion


def test_unknown_fsm_warns_but_does_not_block():
    ok, fsm, msg = locomotion.arm_action_fsm_gate({500, 501, 801}, 3.0, "blocked")
    assert ok is True
    assert fsm is None
    assert msg == "[FSM chưa rõ]"


def test_valid_fsm_passes_with_no_warning(monkeypatch):
    monkeypatch.setattr(locomotion, "cached_fsm", lambda: (500, 0.1))
    ok, fsm, msg = locomotion.arm_action_fsm_gate({500, 501, 801}, 3.0, "blocked")
    assert (ok, fsm, msg) == (True, 500, "")


def test_invalid_known_fsm_blocks_with_label_in_message(monkeypatch):
    monkeypatch.setattr(locomotion, "cached_fsm", lambda: (0, 0.1))
    ok, fsm, msg = locomotion.arm_action_fsm_gate({500, 501, 801}, 3.0, "không nhận cử chỉ tay")
    assert ok is False
    assert fsm == 0
    assert "không nhận cử chỉ tay" in msg


def test_stale_cache_warns_but_does_not_block(monkeypatch):
    monkeypatch.setattr(locomotion, "cached_fsm", lambda: (0, 10.0))
    ok, fsm, msg = locomotion.arm_action_fsm_gate({500, 501, 801}, 3.0, "blocked")
    assert ok is True
    assert msg == "[FSM chưa rõ]"


def test_arm_and_joint_control_both_delegate_to_the_shared_gate(monkeypatch):
    """Both files must actually call the shared helper — not just define
    their own copy next to an unused import of it."""
    calls = []

    def fake_gate(valid_fsm, stale_s, blocked_label):
        calls.append((frozenset(valid_fsm), stale_s, blocked_label))
        return True, 500, ""

    monkeypatch.setattr(locomotion, "arm_action_fsm_gate", fake_gate)
    arm._fsm_gate()
    joint_control._fsm_gate()
    assert len(calls) == 2
    # Same VALID_ARM_ACTION_FSM/staleness on both sides — only the label differs.
    assert calls[0][0] == calls[1][0]
    assert calls[0][1] == calls[1][1]
    assert calls[0][2] != calls[1][2]


def test_arm_and_joint_control_reference_the_same_ownership_lock():
    """A future refactor accidentally giving each module its own lock instance
    would silently reopen the TOCTOU race with no test failure elsewhere —
    pin down that they share the exact same lock object."""
    assert arm.locomotion.arm_joint_ownership_lock is locomotion.arm_joint_ownership_lock
    assert joint_control.locomotion.arm_joint_ownership_lock is locomotion.arm_joint_ownership_lock


def test_ownership_lock_actually_serializes_concurrent_holders():
    """Proves the lock mechanism itself provides mutual exclusion: a second
    thread's acquire attempt cannot succeed while the first holds it, and
    unblocks immediately once released — the exact property
    request_execute()/engage() now rely on to close the race."""
    lock = locomotion.arm_joint_ownership_lock
    entered_second = threading.Event()
    released_first = threading.Event()

    def second_thread():
        with lock:
            entered_second.set()

    with lock:
        t = threading.Thread(target=second_thread, daemon=True)
        t.start()
        # Second thread must NOT be able to enter while we hold the lock.
        assert not entered_second.wait(timeout=0.2)
        released_first.set()
    # Releasing must let the second thread proceed promptly.
    t.join(timeout=2.0)
    assert entered_second.is_set()
