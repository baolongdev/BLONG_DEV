"""Bounded, allow-listed subprocess bridge to ROS 2 control services.

Browser requests select fixed service keys, and every CLI call has a timeout.
"""
import json
import re
import subprocess
import threading

from .ros_env import get_ros_cli_env

# Shared regex atoms for the tolerant CLI-output parsers below (`ros2 service
# call` prints a Python-repr-ish response line, not JSON/YAML).
_QUOTED = r"(?:'([^']*)'|\"([^\"]*)\")"
_SUCCESS_RE = re.compile(r"\bsuccess\s*=\s*(True|False)\b")
_MESSAGE_RE = re.compile(r"\bmessage\s*=\s*" + _QUOTED)


def parse_service_success(stdout: str):
    """Extract a service-level (success, message) result from `ros2 service
    call` CLI output, or (None, None) when the response carries no
    `success=` field at all.

    Every service this module allow-lists responds with a `success` bool —
    a subprocess exiting 0 only means the CLI ran, NOT that the robot
    accepted the request (see run_service_call's docstring). Callers that
    mutate robot state (stop_motion, prepare_locomotion, ...) must check
    this, not just `run_service_call(...)["ok"]`, or a robot-side rejection
    (owner mismatch, wrong FSM, stale telemetry) is silently swallowed.
    """
    text = stdout or ""
    # `ros2 service call` echoes the REQUEST first ("requester: making
    # request: ...SaveMap_Request(filename='x')") and only then the
    # response. Scope the search to the response section when present, so
    # request-supplied text can never smuggle a "success=False" into the
    # echo and fake a robot-side rejection.
    marker = text.rfind("response:")
    if marker != -1:
        text = text[marker:]
    m = _SUCCESS_RE.search(text)
    if m is None:
        return None, None
    mm = _MESSAGE_RE.search(text)
    message = next((g for g in mm.groups() if g is not None), "") if mm else ""
    return m.group(1) == "True", message

ROS_SETUP = "source /opt/ros/humble/setup.bash && " \
            "source /home/unitree/unitreeg1_ws/install/setup.bash"

# name -> full ROS 2 service type. Fixed constants only (Global Constraints).
ALLOWED_SERVICES = {
    "get_control_state": "g1_nav_interfaces/srv/GetControlState",
    "get_navigation_state": "g1_nav_interfaces/srv/GetNavigationState",
    "prepare_locomotion": "g1_nav_interfaces/srv/PrepareLocomotion",
    "prepare_stand": "g1_nav_interfaces/srv/PrepareStand",
    "stop_motion": "g1_nav_interfaces/srv/StopMotion",
    "zero_torque": "g1_nav_interfaces/srv/ZeroTorque",
    "start_mapping": "g1_nav_interfaces/srv/SlamTrigger",
    "close_slam": "g1_nav_interfaces/srv/SlamTrigger",
    "save_map": "g1_nav_interfaces/srv/SaveMap",
    "load_map": "g1_nav_interfaces/srv/LoadMap",
}

# One admin op in flight at a time (Global Constraints: "conflicting
# operations are serialized"). Data-plane reads (nav2_dds.py) don't use this
# lock — they're a separate DDS subscriber, not a mutating RPC.
_lock = threading.Lock()
# Keep frequent control-state reads separate from serialized mutations.
_control_read_lock = threading.Lock()


def run_service_call(service_key: str, yaml_request: str, timeout_s: float = 5.0) -> dict:
    """Blocking. Call via asyncio.to_thread from FastAPI handlers — never
    await this directly, it must not block the event loop (Global
    Constraints)."""
    srv_type = ALLOWED_SERVICES.get(service_key)
    if srv_type is None:
        return {"ok": False, "stdout": "", "stderr":
                 f"'{service_key}' not allow-listed (know: {sorted(ALLOWED_SERVICES)})",
                 "timed_out": False, "returncode": None}
    service_path = f"/g1/robot/{service_key}"
    # Pass service_path, srv_type, yaml_request as positional bash parameters ($1, $2, $3)
    # to prevent shell injection — they're never re-parsed as shell syntax.
    cmd = f"{ROS_SETUP} && exec ros2 service call \"$1\" \"$2\" \"$3\""
    call_lock = _control_read_lock if service_key == "get_control_state" else _lock
    with call_lock:
        try:
            r = subprocess.run(
                ["bash", "-c", cmd, "bash", service_path, srv_type, yaml_request],
                capture_output=True, text=True, timeout=timeout_s,
                # The child needs the robot-side DDS environment for discovery.
                env=get_ros_cli_env(),
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "stdout": "", "stderr": f"timeout after {timeout_s}s",
                     "timed_out": True, "returncode": None}
        except Exception as e:
            # Catch all other exceptions (OSError, decode errors, etc) as structured failures
            return {"ok": False, "stdout": "", "stderr": str(e),
                     "timed_out": False, "returncode": None}
    return {"ok": r.returncode == 0, "stdout": r.stdout, "stderr": r.stderr,
             "timed_out": False, "returncode": r.returncode}


# Nav2 lifecycle setup is software-only and does not command motion or FSM.
_LIFECYCLE_SERVICE = "/lifecycle_manager_navigation/manage_nodes"
_LIFECYCLE_TYPE = "nav2_msgs/srv/ManageLifecycleNodes"
# name -> ManageLifecycleNodes.srv's `command` enum value (see that .srv).
LIFECYCLE_COMMANDS = {
    "startup": 0,
    "pause": 1,
    "resume": 2,
    "reset": 3,
    "shutdown": 4,
}


def run_lifecycle_command(command_key: str, timeout_s: float = 8.0) -> dict:
    """Blocking, same rules as run_service_call — call via asyncio.to_thread.
    command_key must be one of LIFECYCLE_COMMANDS; anything else is rejected
    without touching the robot."""
    command = LIFECYCLE_COMMANDS.get(command_key)
    if command is None:
        return {"ok": False, "stdout": "", "stderr":
                 f"'{command_key}' not a known lifecycle command (know: {sorted(LIFECYCLE_COMMANDS)})",
                 "timed_out": False, "returncode": None}
    yaml_request = json.dumps({"command": command})
    cmd = f"{ROS_SETUP} && exec ros2 service call \"$1\" \"$2\" \"$3\""
    with _lock:
        try:
            r = subprocess.run(
                ["bash", "-c", cmd, "bash", _LIFECYCLE_SERVICE, _LIFECYCLE_TYPE, yaml_request],
                capture_output=True, text=True, timeout=timeout_s,
                env=get_ros_cli_env(),
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "stdout": "", "stderr": f"timeout after {timeout_s}s",
                     "timed_out": True, "returncode": None}
        except Exception as e:
            return {"ok": False, "stdout": "", "stderr": str(e),
                     "timed_out": False, "returncode": None}
    return {"ok": r.returncode == 0, "stdout": r.stdout, "stderr": r.stderr,
             "timed_out": False, "returncode": r.returncode}


def run_nav_doctor(timeout_s: float = 15.0) -> dict:
    """Run the fixed read-only diagnostic once and parse its JSON report.

    Exit 2 means blockers were found, not that the doctor failed. Sharing the
    admin lock prevents this explicit deep check from piling up with the
    periodic GetControlState CLI process.
    """
    cmd = f"{ROS_SETUP} && exec ros2 run g1_nav_tools g1_nav_doctor --json"
    with _lock:
        try:
            result = subprocess.run(
                ["bash", "-c", cmd], capture_output=True, text=True,
                timeout=timeout_s, env=get_ros_cli_env(),
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"diagnosis timed out after {timeout_s}s",
                    "timed_out": True, "returncode": None}
        except Exception as error:
            return {"ok": False, "error": str(error), "timed_out": False,
                    "returncode": None}
    stdout = result.stdout or ""
    start, end = stdout.find("{"), stdout.rfind("}")
    try:
        report = json.loads(stdout[start:end + 1]) if start >= 0 and end >= start else None
    except json.JSONDecodeError:
        report = None
    if result.returncode not in (0, 2) or not isinstance(report, dict):
        return {
            "ok": False,
            "error": (result.stderr or stdout or "doctor returned no JSON").strip()[-2000:],
            "timed_out": False,
            "returncode": result.returncode,
        }
    return {"ok": True, "ready": bool(report.get("ready")), "report": report,
            "stdout": stdout.strip(), "returncode": result.returncode}
