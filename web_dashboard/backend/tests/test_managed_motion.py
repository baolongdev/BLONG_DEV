import io
import threading
from types import SimpleNamespace

from drivers import managed_motion as mm


class FakeProcess:
    def __init__(self, output="", returncode=0):
        self.stdout = io.StringIO(output)
        self.returncode = returncode
        self.pid = 4242

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        self.returncode = 130
        return self.returncode


def test_nav_goal_uses_managed_helper_and_parses_json(monkeypatch):
    made = {}

    def popen(argv, **kwargs):
        made["argv"] = argv
        made["kwargs"] = kwargs
        return FakeProcess('{"event":"result","success":true,"status":4}\n')

    monkeypatch.setattr(mm.subprocess, "Popen", popen)
    result = mm.run_nav_goal(1.0, -2.0, 0.5, 9.0)
    assert result["ok"] is True
    assert result["events"][-1]["success"] is True
    assert made["argv"][:4] == ["ros2", "run", "g1_nav_tools", "g1_nav_goal"]
    assert made["kwargs"]["start_new_session"] is True


def test_nav_goal_streams_events_and_can_require_existing_readiness(monkeypatch):
    seen = []
    monkeypatch.setattr(
        mm.subprocess, "Popen",
        lambda *a, **k: FakeProcess(
            '{"event":"accepted"}\n'
            '{"event":"feedback","distance_remaining":1.25,"recoveries":0}\n'
            '{"event":"result","success":true,"status":4}\n'),
    )
    result = mm.run_nav_goal(1.0, 2.0, 0.0, 5.0,
                             event_callback=seen.append, require_ready=True)
    assert result["ok"] is True
    assert [item["event"] for item in seen] == ["accepted", "feedback", "result"]


def test_nav_goal_temporarily_changes_and_restores_xy_tolerance(monkeypatch):
    param_calls = []

    def fake_run(argv, **kwargs):
        param_calls.append(argv)
        if argv[2] == "get":
            return SimpleNamespace(returncode=0, stdout="Double value is: 0.1\n", stderr="")
        return SimpleNamespace(returncode=0, stdout="Set parameter successful\n", stderr="")

    monkeypatch.setattr(mm.subprocess, "run", fake_run)
    monkeypatch.setattr(mm, "_run", lambda *a, **k: {"ok": True})

    result = mm.run_nav_goal(1.0, 2.0, 0.0, 5.0, xy_goal_tolerance=0.02)

    assert result == {"ok": True}
    set_values = [call[-1] for call in param_calls if call[2] == "set"]
    assert set_values == ["0.02", "0.1"]


def test_cancel_interrupts_entire_ros_process_group(monkeypatch):
    """2026-08-26: run_alignment() no longer spawns a ROS2 subprocess at all
    (see drivers/box_alignment.py) — its own stop_event handling is covered
    directly in tests/test_box_alignment.py. run_nav_goal() still uses this
    exact subprocess-cancellation mechanism, so cover it here instead."""
    proc = FakeProcess(returncode=None)
    signals = []
    stop = threading.Event()
    stop.set()
    monkeypatch.setattr(mm.subprocess, "Popen", lambda *a, **k: proc)
    monkeypatch.setattr(mm, "_signal_group", lambda p, sig: signals.append((p, sig)))
    result = mm.run_nav_goal(1.0, 2.0, 0.0, 10.0, stop)
    assert result["ok"] is False
    assert result["error_code"] == "stopped"
    assert signals and signals[0][0] is proc


def test_motion_slot_rejects_concurrent_helper(monkeypatch):
    """2026-08-26: run_alignment() no longer occupies this subprocess "slot"
    (see drivers/box_alignment.py) — exercise the same busy-rejection via
    run_nav_goal(), which still uses it."""
    busy = FakeProcess(returncode=None)
    monkeypatch.setattr(mm, "_active", busy)
    result = mm.run_nav_goal(1.0, 2.0, 0.0, 10.0)
    assert result["error_code"] == "motion_busy"


def test_cancel_nav_goal_stops_alignment_between_child_goals(monkeypatch):
    stop_event = threading.Event()
    monkeypatch.setattr(mm, "_alignment_active", True)
    monkeypatch.setattr(mm, "_alignment_stop_event", stop_event)
    result = mm.cancel_nav_goal()
    assert result == {"ok": True, "cancel_requested": True, "confirmed": True}
    assert stop_event.is_set()


def test_alignment_owns_motion_slot_but_may_launch_its_child_goal(monkeypatch):
    from drivers import box_alignment

    results = {}

    def fake_alignment(distance, stop_event, event_callback=None, **kwargs):
        thread = threading.Thread(
            target=lambda: results.setdefault(
                "external", mm.run_nav_goal(9.0, 9.0, 0.0, 5.0)))
        thread.start()
        thread.join()
        results["child"] = mm.run_nav_goal(1.0, 2.0, 0.0, 5.0)
        return {"ok": True}

    monkeypatch.setattr(box_alignment, "run_alignment", fake_alignment)
    monkeypatch.setattr(
        mm.subprocess, "Popen",
        lambda *a, **k: FakeProcess('{"event":"result","success":true}\n'),
    )
    assert mm.run_alignment(0.35)["ok"] is True
    assert results["external"]["error_code"] == "motion_busy"
    assert results["child"]["ok"] is True
    assert mm.status()["active"] is False


def test_run_alignment_shrinks_then_restores_footprint_profile(monkeypatch):
    """2026-08-29 (same day, after a live run diverged with direct vx/vy/omega
    — see box_alignment.py's module docstring): run_alignment() is back to
    sending Nav2 goals, so it must shrink the Nav2 footprint (needed to walk
    within 0.30m of the box) before starting and always restore the normal
    footprint afterwards, success or failure."""
    from drivers import box_alignment

    profiles = []
    monkeypatch.setattr(
        mm, "set_footprint_profile",
        lambda profile, *a, **k: profiles.append(profile) or {"ok": True},
    )
    monkeypatch.setattr(mm, "set_nav2_inflation_radius", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(
        box_alignment, "run_alignment",
        lambda *a, **k: {"ok": True, "final_state": "ALIGNED"},
    )

    result = mm.run_alignment(0.35)

    assert result["ok"] is True
    assert profiles == ["alignment", "robot"]


def test_run_alignment_restores_footprint_profile_even_on_failure(monkeypatch):
    from drivers import box_alignment

    profiles = []
    monkeypatch.setattr(
        mm, "set_footprint_profile",
        lambda profile, *a, **k: profiles.append(profile) or {"ok": True},
    )
    monkeypatch.setattr(mm, "set_nav2_inflation_radius", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(
        box_alignment, "run_alignment",
        lambda *a, **k: {"ok": False, "error_code": "alignment_failed", "error": "no box"},
    )

    result = mm.run_alignment(0.35)

    assert result["ok"] is False
    assert profiles == ["alignment", "robot"]


def test_run_alignment_never_starts_if_shrinking_footprint_fails(monkeypatch):
    from drivers import box_alignment

    calls = {"run_alignment": 0}
    monkeypatch.setattr(mm, "set_nav2_inflation_radius", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(
        mm, "set_footprint_profile",
        lambda profile, *a, **k: {"ok": False, "error": "param server unreachable"}
        if profile == "alignment" else {"ok": True},
    )
    monkeypatch.setattr(
        box_alignment, "run_alignment",
        lambda *a, **k: calls.__setitem__("run_alignment", calls["run_alignment"] + 1)
        or {"ok": True, "final_state": "ALIGNED"},
    )

    result = mm.run_alignment(0.35)

    assert result["ok"] is False
    assert result["error_code"] == "footprint_update_failed"
    assert calls["run_alignment"] == 0  # never started box_alignment.run_alignment


def test_run_alignment_lowers_then_restores_nav2_inflation_radius(monkeypatch):
    """2026-08-29 (operator request): the robot must walk very close to the
    box (0.30m target center) while the Nav2 costmap keeps running in
    parallel for other blocks — lower the inflation radius right before
    alignment starts and always restore the normal value afterwards, success
    or failure."""
    from drivers import box_alignment

    radii = []
    monkeypatch.setattr(
        mm, "set_nav2_inflation_radius",
        lambda radius, *a, **k: radii.append(radius) or {"ok": True},
    )
    monkeypatch.setattr(mm, "set_footprint_profile", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(
        box_alignment, "run_alignment",
        lambda *a, **k: {"ok": True, "final_state": "ALIGNED"},
    )

    result = mm.run_alignment(0.35)

    assert result["ok"] is True
    assert radii == [mm._ALIGNMENT_INFLATION_RADIUS_M, mm._NORMAL_NAV2_INFLATION_RADIUS_M]


def test_run_alignment_restores_nav2_inflation_radius_even_on_failure(monkeypatch):
    from drivers import box_alignment

    radii = []
    monkeypatch.setattr(
        mm, "set_nav2_inflation_radius",
        lambda radius, *a, **k: radii.append(radius) or {"ok": True},
    )
    monkeypatch.setattr(mm, "set_footprint_profile", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(
        box_alignment, "run_alignment",
        lambda *a, **k: {"ok": False, "error_code": "alignment_failed", "error": "no box"},
    )

    result = mm.run_alignment(0.35)

    assert result["ok"] is False
    assert radii == [mm._ALIGNMENT_INFLATION_RADIUS_M, mm._NORMAL_NAV2_INFLATION_RADIUS_M]


def test_run_alignment_never_starts_if_lowering_inflation_fails(monkeypatch):
    from drivers import box_alignment

    calls = {"run_alignment": 0}
    monkeypatch.setattr(
        mm, "set_nav2_inflation_radius",
        lambda radius, *a, **k: {"ok": False, "error": "param server unreachable"}
        if radius == mm._ALIGNMENT_INFLATION_RADIUS_M else {"ok": True},
    )
    monkeypatch.setattr(mm, "set_footprint_profile", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(
        box_alignment, "run_alignment",
        lambda *a, **k: calls.__setitem__("run_alignment", calls["run_alignment"] + 1)
        or {"ok": True, "final_state": "ALIGNED"},
    )

    result = mm.run_alignment(0.35)

    assert result["ok"] is False
    assert result["error_code"] == "inflation_update_failed"
    assert calls["run_alignment"] == 0  # never started box_alignment.run_alignment


def test_nav_goal_passes_alignment_behavior_tree(monkeypatch):
    made = {}
    monkeypatch.setattr(
        mm.subprocess, "Popen",
        lambda argv, **_kwargs: made.setdefault("argv", argv)
        and FakeProcess('{"event":"result","success":true}\n'),
    )

    result = mm.run_nav_goal(
        1.0, 2.0, 0.0, 5.0,
        behavior_tree="/tmp/align_box_no_recovery.xml",
    )

    assert result["ok"] is True
    index = made["argv"].index("--behavior-tree")
    assert made["argv"][index + 1] == "/tmp/align_box_no_recovery.xml"


def test_process_launch_failure_is_structured(monkeypatch):
    monkeypatch.setattr(mm.subprocess, "Popen",
                        lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("ros2")))
    result = mm.run_nav_goal(1.0, 2.0, 0.0, 5.0, require_ready=True)
    assert result["ok"] is False
    assert result["error_code"] == "motion_launch_failed"
    assert "ros2" in result["error"]


def test_fallback_detail_skips_trailing_cleanup_noise_line(monkeypatch):
    """2026-08-26: this scenario (a bounded ROS2 CLI helper printing plain
    text, with a "cleanup=..." line AFTER its own real result line) no
    longer applies to alignment specifically — box_alignment.py replaced
    alignment_commission.py's subprocess entirely (see its module docstring)
    — but _fallback_detail()'s "skip known noise-line prefixes, don't just
    take the last line" behavior is still generic/shared code used by any
    bounded helper here (run_nav_goal, set_footprint_profile), so keep
    covering it via run_nav_goal()."""
    monkeypatch.setattr(
        mm.subprocess, "Popen",
        lambda *a, **k: FakeProcess(
            "goal accepted; Ctrl+C will cancel and restore Nav2\n"
            "result=timed_out: goal did not converge within max_duration_s\n"
            "cleanup: commanding zero and restoring navigation ownership\n"
            "cleanup=OK: navigation source and locomotion readiness restored\n",
            returncode=2,
        ))
    result = mm.run_nav_goal(1.0, 2.0, 0.0, 20.0)
    assert result["ok"] is False
    assert result["error_code"] == "motion_failed"
    assert result["error"] == "result=timed_out: goal did not converge within max_duration_s"


def test_fallback_detail_skips_ros2run_wrapper_line_too(monkeypatch):
    monkeypatch.setattr(
        mm.subprocess, "Popen",
        lambda *a, **k: FakeProcess(
            "result=rejected: goal was invalid\n"
            "cleanup=BLOCKED: prepare_locomotion timed out during cleanup\n"
            "[ros2run]: Process exited with failure 1\n",
            returncode=1,
        ))
    result = mm.run_nav_goal(1.0, 2.0, 0.0, 20.0)
    assert result["error"] == "result=rejected: goal was invalid"


def test_terminal_nav_result_does_not_report_successful_ready_message(monkeypatch):
    monkeypatch.setattr(
        mm.subprocess, "Popen",
        lambda *a, **k: FakeProcess(
            '{"event":"ready","message":"source already active"}\n'
            '{"event":"accepted"}\n'
            '{"event":"result","success":false,"status":6}\n',
            returncode=2,
        ),
    )

    result = mm.run_nav_goal(1.0, 2.0, 0.0, 20.0)

    assert result["ok"] is False
    assert result["error"] == "Nav2 result status 6"


def test_footprint_profile_uses_bounded_ros_helper(monkeypatch):
    made = {}

    def popen(argv, **kwargs):
        made["argv"] = argv
        return FakeProcess('{"event":"result","success":true,"profile":"carrying"}\n')

    monkeypatch.setattr(mm.subprocess, "Popen", popen)
    result = mm.set_footprint_profile("carrying")
    assert result["ok"] is True
    assert made["argv"] == [
        "ros2", "run", "g1_nav_tools", "g1_footprint_profile",
        "--profile", "carrying",
    ]


def test_alignment_footprint_profile_passes_scoped_inflation(monkeypatch):
    made = {}

    def popen(argv, **kwargs):
        made["argv"] = argv
        return FakeProcess('{"event":"result","success":true}\n')

    monkeypatch.setattr(mm.subprocess, "Popen", popen)
    result = mm.set_footprint_profile(
        "alignment", inflation_radius=0.05)
    assert result["ok"] is True
    assert made["argv"][-4:] == [
        "--profile", "alignment", "--inflation-radius", "0.05",
    ]


def test_footprint_profile_rejects_unknown_value_before_launch(monkeypatch):
    monkeypatch.setattr(
        mm.subprocess, "Popen",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not launch")),
    )
    result = mm.set_footprint_profile("oversized")
    assert result["error_code"] == "invalid_footprint_profile"


def test_nav2_inflation_updates_both_costmaps(monkeypatch):
    calls = []
    monkeypatch.setattr(
        mm, "_run",
        lambda argv, stop, timeout, **kwargs: calls.append(argv) or {"ok": True},
    )
    result = mm.set_nav2_inflation_radius(0.05)
    assert result == {"ok": True, "inflation_radius_m": 0.05}
    assert [call[3] for call in calls] == [
        "/local_costmap/local_costmap", "/global_costmap/global_costmap",
    ]
    assert all(call[-2:] == ["inflation_layer.inflation_radius", "0.05"]
               for call in calls)


def test_nav2_inflation_cleanup_attempts_both_costmaps(monkeypatch):
    calls = []

    def run(argv, *_args, **_kwargs):
        calls.append(argv)
        return {"ok": len(calls) != 1, "error": "local unavailable"}

    monkeypatch.setattr(mm, "_run", run)
    result = mm.set_nav2_inflation_radius(2.0, continue_on_error=True)
    assert result["error_code"] == "inflation_update_failed"
    assert len(calls) == 2
