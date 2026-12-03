"""Tests for single-operator ownership across browser tabs."""

import time

import pytest

from drivers import operator_lock


@pytest.fixture(autouse=True)
def _reset():
    operator_lock.reset_for_tests()
    yield
    operator_lock.reset_for_tests()


def test_first_caller_acquires_free_lock():
    result = operator_lock.try_acquire("tab-a")
    assert result == {"ok": True}


def test_same_token_can_keep_acquiring():
    operator_lock.try_acquire("tab-a")
    assert operator_lock.try_acquire("tab-a") == {"ok": True}
    assert operator_lock.try_acquire("tab-a") == {"ok": True}


def test_different_token_is_rejected_while_owner_active():
    operator_lock.try_acquire("tab-a")
    result = operator_lock.try_acquire("tab-b")
    assert result["ok"] is False
    assert result["locked"] is True
    assert "owner_idle_s" in result


def test_missing_token_is_rejected_without_locked_flag():
    result = operator_lock.try_acquire(None)
    assert result["ok"] is False
    assert result["locked"] is False


def test_empty_string_token_is_rejected():
    result = operator_lock.try_acquire("")
    assert result["ok"] is False


def test_owner_expires_after_idle_timeout(monkeypatch):
    operator_lock.try_acquire("tab-a")
    monkeypatch.setattr(operator_lock, "_owner_last_seen",
                         time.monotonic() - operator_lock.IDLE_TIMEOUT_S - 1)
    result = operator_lock.try_acquire("tab-b")
    assert result == {"ok": True}


def test_take_over_forces_new_owner_even_while_active():
    operator_lock.try_acquire("tab-a")
    result = operator_lock.take_over("tab-b")
    assert result == {"ok": True}
    assert operator_lock.try_acquire("tab-a")["ok"] is False
    assert operator_lock.try_acquire("tab-b")["ok"] is True


def test_take_over_without_token_is_rejected():
    result = operator_lock.take_over(None)
    assert result["ok"] is False


def test_release_by_owner_frees_the_lock():
    operator_lock.try_acquire("tab-a")
    operator_lock.release("tab-a")
    assert operator_lock.try_acquire("tab-b") == {"ok": True}


def test_release_by_non_owner_is_a_noop():
    operator_lock.try_acquire("tab-a")
    operator_lock.release("tab-b")
    assert operator_lock.try_acquire("tab-b")["ok"] is False


def test_status_reports_no_owner_when_free():
    assert operator_lock.status() == {"has_owner": False, "is_owner": True}


def test_status_reports_is_owner_true_for_matching_token():
    operator_lock.try_acquire("tab-a")
    result = operator_lock.status("tab-a")
    assert result["has_owner"] is True
    assert result["is_owner"] is True
    assert "idle_s" in result


def test_status_reports_is_owner_false_for_other_token():
    operator_lock.try_acquire("tab-a")
    result = operator_lock.status("tab-b")
    assert result["has_owner"] is True
    assert result["is_owner"] is False
