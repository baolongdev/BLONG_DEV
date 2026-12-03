import subprocess
from drivers import nav2_admin


def test_nav_doctor_accepts_blocker_exit_code_and_parses_json(monkeypatch):
    class Result:
        returncode = 2
        stdout = '{"ready": false, "blockers": ["FSM is 1"]}\n'
        stderr = "[ros2run]: Process exited with failure 2\n"

    monkeypatch.setattr(nav2_admin, "get_ros_cli_env", lambda: None)
    monkeypatch.setattr(nav2_admin.subprocess, "run", lambda *a, **k: Result())
    result = nav2_admin.run_nav_doctor()
    assert result["ok"] is True
    assert result["ready"] is False
    assert result["report"]["blockers"] == ["FSM is 1"]

def test_allowed_services_are_fixed_constants():
    # Every value is a full ROS 2 service type string, not attacker-controlled.
    assert nav2_admin.ALLOWED_SERVICES["prepare_locomotion"] == \
        "g1_nav_interfaces/srv/PrepareLocomotion"
    assert "get_control_state" in nav2_admin.ALLOWED_SERVICES

def test_rejects_unknown_service_key():
    out = nav2_admin.run_service_call("rm_-rf_everything", "{}")
    assert out["ok"] is False
    assert "not allow-listed" in out["stderr"]

def test_timeout_is_reported_not_raised(monkeypatch):
    def fake_run(*a, **k):
        raise subprocess.TimeoutExpired(cmd="ros2", timeout=0.01)
    monkeypatch.setattr(nav2_admin.subprocess, "run", fake_run)
    out = nav2_admin.run_service_call("get_control_state", "{}", timeout_s=0.01)
    assert out == {"ok": False, "stdout": "", "stderr": "timeout after 0.01s",
                    "timed_out": True, "returncode": None}

def test_serializes_concurrent_calls(monkeypatch):
    # Two calls in flight at once must not both reach subprocess.run —
    # nav2_admin owns one lock so admin ops never race the robot.
    import threading, time
    calls = []
    lock_probe = threading.Lock()

    def fake_run(*a, **k):
        assert lock_probe.acquire(blocking=False), "concurrent subprocess.run() call"
        time.sleep(0.05)
        calls.append(1)
        lock_probe.release()
        class R: returncode = 0; stdout = "ok"; stderr = ""
        return R()
    monkeypatch.setattr(nav2_admin.subprocess, "run", fake_run)

    t1 = threading.Thread(target=nav2_admin.run_service_call, args=("get_control_state", "{}"))
    t2 = threading.Thread(target=nav2_admin.run_service_call, args=("get_control_state", "{}"))
    t1.start(); t2.start(); t1.join(); t2.join()
    assert len(calls) == 2

def test_lifecycle_commands_are_fixed_constants():
    assert nav2_admin.LIFECYCLE_COMMANDS == {
        "startup": 0, "pause": 1, "resume": 2, "reset": 3, "shutdown": 4,
    }

def test_lifecycle_rejects_unknown_command():
    out = nav2_admin.run_lifecycle_command("launch_the_missiles")
    assert out["ok"] is False
    assert "not a known lifecycle command" in out["stderr"]

def test_lifecycle_startup_calls_the_manager_service_with_correct_argv(monkeypatch):
    captured_argv = []

    def fake_run(argv, *args, **kwargs):
        captured_argv.append(argv)
        class R: returncode = 0; stdout = "response:\nManageLifecycleNodes_Response(success=True)\n"; stderr = ""
        return R()

    monkeypatch.setattr(nav2_admin.subprocess, "run", fake_run)
    out = nav2_admin.run_lifecycle_command("startup")
    assert out["ok"] is True
    argv = captured_argv[0]
    # Service data must remain positional arguments, outside the shell script.
    assert argv[4] == "/lifecycle_manager_navigation/manage_nodes"
    assert argv[5] == "nav2_msgs/srv/ManageLifecycleNodes"
    assert argv[6] == '{"command": 0}'
    assert "manage_nodes" not in argv[2]
    assert "command" not in argv[2]

def test_lifecycle_timeout_is_reported_not_raised(monkeypatch):
    def fake_run(*a, **k):
        raise subprocess.TimeoutExpired(cmd="ros2", timeout=0.01)
    monkeypatch.setattr(nav2_admin.subprocess, "run", fake_run)
    out = nav2_admin.run_lifecycle_command("startup", timeout_s=0.01)
    assert out == {"ok": False, "stdout": "", "stderr": "timeout after 0.01s",
                    "timed_out": True, "returncode": None}

def test_adversarial_yaml_request_not_shell_injected(monkeypatch):
    # yaml_request containing shell metacharacters must not break out of
    # positional parameter context. Malicious request should appear in argv,
    # not in the shell-interpreted cmd string.
    captured_argv = []

    def fake_run(argv, *args, **kwargs):
        captured_argv.append(argv)
        class R: returncode = 0; stdout = "ok"; stderr = ""
        return R()

    monkeypatch.setattr(nav2_admin.subprocess, "run", fake_run)

    malicious_request = "x: 1'; touch /tmp/should_not_exist; echo '"
    out = nav2_admin.run_service_call("get_control_state", malicious_request)

    assert out["ok"] is True
    assert len(captured_argv) == 1
    argv = captured_argv[0]

    # argv should be ["bash", "-c", cmd_string, "bash", service_path, srv_type, malicious_request]
    # The malicious_request should only appear as argv[6], never interpolated into argv[2] (the cmd)
    assert malicious_request in argv, "malicious request should be in argv"
    assert malicious_request not in argv[2], "malicious request must NOT be in the shell cmd string"
