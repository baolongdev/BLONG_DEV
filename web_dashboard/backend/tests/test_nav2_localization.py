"""Unit tests for drivers/nav2_localization.py (health extract + restart)."""

import subprocess

from drivers import nav2_localization as nl


def _healthy_report():
    return {
        "ready": True,
        "blockers": ["controller_server lifecycle is unavailable"],
        "safety": {
            "localization_adapter": {"age_s": 0.001, "code": 2, "ready": True,
                                     "reason": "healthy"},
            "velocity_guard": {"age_s": 0.001, "code": 2, "ready": True,
                               "reason": "healthy"},
        },
    }


def _wedged_report():
    return {
        "ready": False,
        "blockers": ["map\u2192odom transform is unavailable or stale",
                     "localization_adapter: localization input is stale"],
        "safety": {
            "localization_adapter": {"age_s": 0.001, "code": 3, "ready": False,
                                     "reason": "localization input is stale"},
            "velocity_guard": {"age_s": 0.001, "code": 3, "ready": False,
                               "reason": "localization_adapter: localization input is stale"},
        },
    }


def _disabled_report():
    return {
        "ready": False,
        "blockers": ["map→odom transform is unavailable or stale"],
        "safety": {
            "localization_adapter": {
                "age_s": 0.001, "code": 1, "ready": False,
                "reason": "map-to-odom publication is disabled",
            },
            "velocity_guard": {"age_s": 0.001, "code": 1, "ready": False,
                               "reason": "localization_adapter disabled"},
        },
    }


def test_extract_healthy():
    m = nl._extract(_healthy_report())
    assert m["adapter"]["ready"] is True
    assert m["adapter"]["reason"] == "healthy"
    assert m["velocity_guard"]["ready"] is True
    assert m["map_to_odom_ok"] is True
    assert m["adapter_stuck"] is False


def test_extract_wedged_maps_blocker_to_stuck():
    m = nl._extract(_wedged_report())
    assert m["adapter"]["ready"] is False
    assert m["adapter"]["reason"] == "localization input is stale"
    assert m["map_to_odom_ok"] is False  # blocker present
    assert m["velocity_guard"]["ready"] is False
    assert m["adapter_stuck"] is True


def test_extract_missing_adapter_defaults_to_stuck():
    # A report with no safety section must not crash and must read stuck.
    m = nl._extract({"ready": False, "blockers": []})
    assert m["adapter"] == {"ready": False, "reason": None, "age_s": None}
    # not adapter_ready (False) => stuck even with no map blocker
    assert m["map_to_odom_ok"] is True
    assert m["adapter_stuck"] is True


def test_extract_operator_disabled_is_not_stuck():
    m = nl._extract(_disabled_report())
    assert m["intentionally_disabled"] is True
    assert m["map_to_odom_ok"] is False
    assert m["adapter_stuck"] is False


def test_restart_success(monkeypatch):
    calls = []
    monkeypatch.setattr(
        subprocess, "run",
        lambda cmd, **kw: calls.append(cmd) or subprocess.CompletedProcess(
            cmd, 0, stdout="", stderr=""),
    )
    out = nl.restart_service()
    assert out["ok"] is True
    assert out["returncode"] == 0
    assert calls and calls[0][-1] == "g1-nav-controller.service"


def test_restart_permission_denied_detected(monkeypatch):
    class FakeProc:
        returncode = 1
        stderr = "sudo: a password is required\n"
        stdout = ""

    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: FakeProc())
    out = nl.restart_service()
    assert out["ok"] is False
    assert out["permission_required"] is True


def test_publish_tf_toggle_always_clears_both_nav2_costmaps(monkeypatch):
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        stdout = "Set parameter successful" if cmd[:3] == ["ros2", "param", "set"] else ""
        return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(nl, "get_ros_cli_env", lambda: {})
    for enabled in (False, True):
        calls.clear()
        out = nl.set_publish_tf(enabled)
        assert out == {"ok": True, "enabled": enabled}
        assert [cmd[3] for cmd in calls[:2]] == list(nl._COSTMAP_CLEAR_SERVICES)
        assert calls[2][-1] == ("true" if enabled else "false")
