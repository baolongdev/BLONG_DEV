# Dashboard × Nav2 Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the dead `navigation_api.py` HTTP-proxy scaffold with a real, DDS-native Nav2 integration in the dashboard (live map/costmap/pose/plan, goal submission, admin operations), while never running a second motion source alongside the already-deployed robot-side Nav2 stack.

**Architecture:** Data plane (costmap/plan/pose/health) is read directly off DDS via `unitree_sdk2py`/cyclonedds, mirroring `backend/drivers/foundationpose_dds.py`. Control plane (arm/disarm/goal/stop/mapping/maps) is a set of allow-listed, timeout-bounded `ros2 service call` / `ros2 action` subprocess invocations, per the spec's explicit permission to do this "because the dashboard is DDS-native" and doesn't want to link `rclpy` into the FastAPI process. Legacy `WalkController`/`DriveControl`/`path_planner` stays intact but becomes mutually exclusive with Nav2 mode via one feature flag, enforced server-side.

**Tech Stack:** FastAPI (existing `backend/`), `unitree_sdk2py`/cyclonedds (existing `drivers/dds.py` pattern), ROS 2 Humble CLI (`/opt/ros/humble` + `~/unitreeg1_ws/install`, subprocess-only, never imported), React/Vite frontend (existing `frontend/src/features/mapping/`).

**Spec:** `/home/unitree/unitreeg1_ws/docs/DASHBOARD_NAV2_SYSTEMD_INTEGRATION.md` (implementation contract, 2026-08-22). This plan implements it end to end; §§ references below point back into that document. This plan **supersedes** the older `g1_nav_web_bridge` HTTP-proxy design in `unitreeg1_ws/docs/UNIFIED_NAV2_DASHBOARD_ARCHITECTURE.md` — that bridge package was never built (confirmed: no such package exists in `unitreeg1_ws/src`), and §9 of the current spec explicitly says to replace the scaffold, not wire it up.

## Ground truth captured before writing this plan (do not re-derive — reuse)

Captured live against the robot on 2026-08-22 (`ros2` from `/opt/ros/humble` + `~/unitreeg1_ws/install`, both must be sourced in the same shell invocation — this shell does not persist env between tool calls):

- Robot-side stack is **already fully deployed and running** as systemd services (`g1-nav-controller.service`, `foundationpose.service`). Nodes live: `bt_navigator`, `controller_server`, `planner_server`, `velocity_smoother`, `lifecycle_manager_navigation`, `global_costmap`/`local_costmap`, `g1_robot_interface`, `g1_localization_adapter`, `g1_body_tf`, `g1_cloud_filter`, `g1_velocity_guard`. This means `ROS2_NAV2_INSPECTION_AND_IMPLEMENTATION_PLAN.md` Phases 0–4 (and much of 5) are **done** — this plan does **not** touch robot-side motion code, only the dashboard.
- Services live and answering `ros2 service list`: `/g1/robot/{get_control_state, prepare_locomotion, prepare_stand, stop_motion, zero_torque, start_mapping, close_slam, save_map, load_map}`.
- `GetControlState.srv` fields confirmed via `ros2 interface show`: `bool ready; bool armed; int32 fsm_id; string owner; string bridge_state; float64 command_age_s; int32 last_rpc_code; string fault`. Matches spec §4.1 exactly.
- **`ros2 service call /g1/robot/get_control_state ... "{}"` hangs (15s, no reply)** from an ad-hoc CLI shell even though the service is discoverable. Root cause not chased (out of scope — robot-side). **Design consequence for this plan: every subprocess call to a ROS service MUST have an enforced `timeout` and MUST treat timeout as a normal failure path, never assume a hang means "not ready yet."** This is exactly the risk §9 of the spec is defending against ("calls run outside the FastAPI event loop with timeouts").
- Nav2 lifecycle nodes are currently **unconfigured/inactive** (`autostart:=false`, as documented) — `/plan`, `/global_costmap/costmap_raw`, `/goal_pose` do not exist yet on the DDS graph (only `*/transition_event` topics are visible). `nav2_dds.py` (Task 3) must tolerate this permanently, not just at startup — a real operator may leave Nav2 inactive for long stretches.
- Confirmed exact IDL via `ros2 interface show` (safe, static — doesn't need a live publisher):
  - `nav2_msgs/msg/Costmap`: `std_msgs/Header header; CostmapMetaData metadata; uint8[] data` (row-major, see `CostmapMetaData` below).
  - `nav2_msgs/msg/CostmapMetaData`: `builtin_interfaces/Time map_load_time; builtin_interfaces/Time update_time; string layer; float32 resolution; uint32 size_x; uint32 size_y; geometry_msgs/Pose origin`.
  - `nav_msgs/msg/Path`: `std_msgs/Header header; geometry_msgs/PoseStamped[] poses`.
- `unitreeg1_ws` is a **git repo with a corrupted object** (`git status` fails: `error: object file .git/objects/af/... is empty`). Out of scope for this plan (different repo, not requested) — flagged here so nobody assumes `git` works there. The one file this plan adds there (`GetNavigationState.srv`, Task 1) is added via plain `Write`, not `git`, and the human partner owns committing it.
- `backend/api/navigation_api.py` today is a scaffold that proxies to `NAV_BRIDGE_URL` (`g1_nav_web_bridge`, port 8092) — a process that has never existed. Every route currently 503s. This plan deletes that proxy pattern entirely (Task 5).

## Global Constraints

These are the spec's project-wide MUSTs (§1, §4, §8, §11, §14). Every task below implicitly inherits them:

- Dashboard MUST NOT calculate or publish autonomous `(vx, vy, wz)` — no velocity math in this codebase, ever, for Nav2 mode.
- MUST NOT advance waypoints using a browser/backend timer or distance calculation.
- MUST NOT infer goal success/readiness from UI history — always re-derive from `GetControlState`/action feedback.
- MUST NOT re-publish goals to keep them alive.
- MUST NOT publish directly to Unitree sport RPC topics from the dashboard process.
- MUST NOT allow legacy `WalkController` and Nav2 motion concurrently (enforced server-side, not just hidden in the UI).
- Request bodies MUST NOT choose executables, topics, services, or paths — every subprocess call uses a fixed, allow-listed argv template; map filenames are validated as bare basenames under `/home/unitree/maps`.
- Every ROS subprocess call runs **outside** the FastAPI event loop (`asyncio.to_thread` / thread pool) with an explicit timeout; conflicting operations are serialized (one in-flight admin op at a time).
- Every state change requires a user gesture; mount/poll/reconnect/refresh is read-only (GETs never trigger `prepare_locomotion`, `start_mapping`, etc.).
- Do not gate the frontend's Run/Chạy affordance on the literal string `bridge_state == "ready"` — use the full predicate in spec §4.1 (`ready==true AND owner=="ai" AND fsm_id==500 AND fault=="" AND bridge_state in {ready,idle,stopped,stale_stopped,active} AND ...`).
- Nav2 mode and legacy mode (`WalkController`/`DriveControl.jsx`/`path_planner.py`) are mutually exclusive behind one feature flag; never both armed at once.

## Out of scope / requires a human operator, not automated by this plan

Per the spec's own operational-safety section and this session's standing rule not to actuate the robot without fresh, explicit permission each time: **no task in this plan calls `prepare_locomotion`, `start_mapping`, activates Nav2 lifecycle, or submits a goal against the real robot.** Task 10 (commissioning) is a checklist for a human operator with the physical remote in hand — an agent must not execute it unattended. Everything through Task 9 is buildable and testable (unit tests, mocked subprocess, `ros2 interface show`-verified types) without moving anything.

---

## File Structure

```
web_dashboard/
  backend/
    drivers/
      nav2_dds.py            # NEW — pure-read DDS getters (costmap/plan/pose/health)
      nav2_admin.py          # NEW — bounded subprocess wrapper for ros2 service/action calls
      nav2_map_coords.py     # NEW — origin-aware coordinate round-trip (spec §6)
      nav2_mode.py           # NEW — the one feature flag (legacy vs nav2), shared gate
    api/
      navigation_api.py      # REPLACED — real endpoints per spec §9 table
    tests/
      test_nav2_dds.py       # NEW
      test_nav2_admin.py     # NEW
      test_nav2_map_coords.py # NEW
      test_navigation_api.py # NEW
  frontend/src/features/mapping/
    nav2/
      useNav2State.js        # NEW — poll /api/navigation/state
      Nav2ControllerPanel.jsx # NEW — lifecycle/readiness/FSM/owner/bridge/fault panel
      Nav2Map2D.jsx           # NEW — Nav2 costmap+plan+goal rendering (separate from legacy Map2D)
    Map2D.jsx                 # UNCHANGED (legacy mode keeps using it, spec §5.1 "do not remove")
    DriveControl.jsx          # MODIFIED — disabled when nav2_mode active
    MappingSidebar.jsx        # MODIFIED — mode switch control
    MappingViewer3D.jsx       # MODIFIED — mounts Nav2ControllerPanel/Nav2Map2D behind the flag

unitreeg1_ws/src/g1_nav_interfaces/
  srv/GetNavigationState.srv  # NEW — file referenced by CMakeLists.txt but missing (spec §12)
```

---

### Task 1: Restore the missing `GetNavigationState.srv` (unblocks a clean `unitreeg1_ws` build)

**Files:**
- Create: `/home/unitree/unitreeg1_ws/src/g1_nav_interfaces/srv/GetNavigationState.srv`

**Interfaces:**
- Produces: the exact service response shape `nav2_dds.py`/`navigation_api.py` will parse in later tasks (field names below are load-bearing for Task 5's `/api/navigation/state`).

This is a robot-side repo file, not part of `web_dashboard`'s git history — the human partner commits it there separately. `CMakeLists.txt` (`g1_nav_interfaces`) already lists `"srv/GetNavigationState.srv"` in `rosidl_generate_interfaces`; only the file is missing, confirmed by `ls src/g1_nav_interfaces/srv/` (8 files present, this one absent) while the currently-*installed* package still works because it was built before this line was added. A fresh `colcon build` will fail today.

- [ ] **Step 1: Write the file using the schema already agreed in `ROS2_NAV2_INSPECTION_AND_IMPLEMENTATION_PLAN.md` §4** (this is the authoritative schema the robot-side team already committed to — do not invent a different one):

```text
---
string state
bool goal_active
geometry_msgs/PoseStamped goal
float64 distance_remaining_m
float64 navigation_time_s
string reason
```

- [ ] **Step 2: Verify the workspace builds clean**

Run (single shell invocation, env does not persist across tool calls):
```bash
source /opt/ros/humble/setup.bash && cd /home/unitree/unitreeg1_ws && colcon build --packages-select g1_nav_interfaces --symlink-install
```
Expected: `Summary: 1 package finished` with no errors. If other packages in the workspace are already mid-build/broken, scope the build to just `g1_nav_interfaces` as above rather than a full workspace build — that's the only package this task touches.

- [ ] **Step 3: Confirm the type is resolvable**

Run: `source /opt/ros/humble/setup.bash && source /home/unitree/unitreeg1_ws/install/setup.bash && ros2 interface show g1_nav_interfaces/srv/GetNavigationState`
Expected: prints the 6-field response block from Step 1, no "Unknown package" error.

- [ ] **Step 4: Tell the human partner to commit this in `unitreeg1_ws`**

This plan does not run `git` in `unitreeg1_ws` (corrupted object store, different repo, not requested). Report the new file's path so the robot-side maintainer commits it once the corruption is resolved there.

---

### Task 2: `nav2_mode.py` — the one feature flag gating legacy vs Nav2

**Files:**
- Create: `backend/drivers/nav2_mode.py`
- Test: `backend/tests/test_nav2_mode.py`

**Interfaces:**
- Produces: `nav2_mode.is_active() -> bool`, `nav2_mode.set_active(active: bool) -> dict`, `nav2_mode.require_inactive_for_legacy() -> Optional[str]` (returns a blocking-reason string or `None`).
- Consumed by: Task 5 (`navigation_api.py` refuses admin ops unless active), and `backend/drivers/locomotion.py` (Task 9, legacy gate — refuses velocity/FSM when Nav2 mode is active).

This is the single switch the spec's §10 item 2 requires ("one feature flag selecting legacy or guarded Nav2, never both"). In-process, not persisted across restarts (restart always starts in legacy/inactive — matches spec §14 "dashboard restart/refresh causes no robot state change").

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_nav2_mode.py
from drivers import nav2_mode

def test_starts_inactive():
    nav2_mode._active = False  # reset module state between tests
    assert nav2_mode.is_active() is False
    assert nav2_mode.require_inactive_for_legacy() is None

def test_set_active_blocks_legacy():
    nav2_mode._active = False
    out = nav2_mode.set_active(True)
    assert out == {"ok": True, "active": True}
    assert nav2_mode.is_active() is True
    reason = nav2_mode.require_inactive_for_legacy()
    assert reason is not None and "nav2" in reason.lower()
    nav2_mode.set_active(False)
    assert nav2_mode.require_inactive_for_legacy() is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/test_nav2_mode.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'drivers.nav2_mode'`

- [ ] **Step 3: Write minimal implementation**

```python
# backend/drivers/nav2_mode.py
"""nav2_mode.py — the one flag deciding whether Nav2 or the legacy
WalkController path may command the robot. Spec: DASHBOARD_NAV2_SYSTEMD_
INTEGRATION.md §10 item 2 ("one feature flag ... never both").

In-process only, not persisted: a backend restart always comes back
inactive/legacy, matching the spec's "restart causes no robot state change"
acceptance criterion (§14).
"""
import threading
from typing import Optional

_lock = threading.Lock()
_active = False


def is_active() -> bool:
    with _lock:
        return _active


def set_active(active: bool) -> dict:
    global _active
    with _lock:
        _active = bool(active)
        return {"ok": True, "active": _active}


def require_inactive_for_legacy() -> Optional[str]:
    """None if legacy control is allowed; else a user-facing block reason."""
    if is_active():
        return "Nav2 mode đang bật — tắt Nav2 trước khi dùng điều khiển thủ công/kịch bản cũ."
    return None
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && python -m pytest tests/test_nav2_mode.py -v`
Expected: PASS (2 tests)

- [ ] **Step 5: Commit**

```bash
git add backend/drivers/nav2_mode.py backend/tests/test_nav2_mode.py
git commit -m "feat: add nav2/legacy mutual-exclusion flag"
```

---

### Task 3: `nav2_admin.py` — bounded subprocess wrapper for control-plane ROS calls

**Files:**
- Create: `backend/drivers/nav2_admin.py`
- Test: `backend/tests/test_nav2_admin.py`

**Interfaces:**
- Produces: `run_service_call(service: str, srv_type: str, yaml_request: str, timeout_s: float = 5.0) -> dict` returning `{"ok": bool, "stdout": str, "stderr": str, "timed_out": bool, "returncode": int|None}`. Never raises.
- Produces: `ALLOWED_SERVICES: dict[str, str]` — the allow-list (service name → type string) from spec §9's endpoint table; callers pass a *key* from this dict, never a raw string, closing the "request body chooses the service" hole (Global Constraints).
- Consumed by: Task 5 (`navigation_api.py`).

This directly encodes the finding from "Ground truth" above: a bare `ros2 service call` **can hang past any reasonable UI timeout**, so this wrapper is the only place allowed to shell out, and it is the only place that has to get the timeout/serialization right.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_nav2_admin.py
import subprocess
from drivers import nav2_admin

def test_allowed_services_are_fixed_constants():
    # Every value is a full ROS 2 service type string, not attacker-controlled.
    assert nav2_admin.ALLOWED_SERVICES["prepare_locomotion"] == \
        "g1_nav_interfaces/srv/PrepareLocomotion"
    assert "get_control_state" in nav2_admin.ALLOWED_SERVICES

def test_rejects_unknown_service_key():
    out = nav2_admin.run_service_call("rm_-rf_everything", "{}", "{}")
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/test_nav2_admin.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'drivers.nav2_admin'`

- [ ] **Step 3: Write minimal implementation**

```python
# backend/drivers/nav2_admin.py
"""nav2_admin.py — bounded, allow-listed subprocess bridge to ROS 2 control-
plane services. Spec: DASHBOARD_NAV2_SYSTEMD_INTEGRATION.md §8/§9.

Confirmed live (2026-08-22): a bare `ros2 service call` CAN hang past any
timeout you'd want a browser to wait on, even against a service that answers
`ros2 service list`. So every call here is subprocess.run(..., timeout=...)
with TimeoutExpired treated as an ordinary failure — never assume "hasn't
replied yet" means "still coming."

Request bodies from the browser choose a KEY into ALLOWED_SERVICES, never a
raw service/type string — closes the "request picks the executable" class of
bug the spec calls out in §8.
"""
import os
import subprocess
import threading
from typing import Optional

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
    cmd = f"{ROS_SETUP} && ros2 service call {service_path} {srv_type} '{yaml_request}'"
    with _lock:
        try:
            r = subprocess.run(
                ["bash", "-c", cmd],
                capture_output=True, text=True, timeout=timeout_s,
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "stdout": "", "stderr": f"timeout after {timeout_s}s",
                     "timed_out": True, "returncode": None}
    return {"ok": r.returncode == 0, "stdout": r.stdout, "stderr": r.stderr,
             "timed_out": False, "returncode": r.returncode}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && python -m pytest tests/test_nav2_admin.py -v`
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add backend/drivers/nav2_admin.py backend/tests/test_nav2_admin.py
git commit -m "feat: bounded allow-listed subprocess bridge for Nav2 control-plane services"
```

---

### Task 4: `nav2_map_coords.py` — origin-aware coordinate round-trip (spec §6)

**Files:**
- Create: `backend/drivers/nav2_map_coords.py`
- Test: `backend/tests/test_nav2_map_coords.py`

**Interfaces:**
- Produces: `cell_to_world(x_cell: int, y_cell: int, resolution: float, origin_x: float, origin_y: float, theta: float) -> tuple[float, float]` and its inverse `world_to_cell(world_x: float, world_y: float, resolution: float, origin_x: float, origin_y: float, theta: float) -> tuple[int, int]`.
- Consumed by: Task 5 (`/api/navigation/map` origin metadata) and the frontend `Nav2Map2D.jsx` (Task 8) reimplements the same math in JS — this Python version is the one under test; keep the JS port textually identical to avoid the "ROS indexing vs canvas row-flip" bug class the spec warns about.

This is pure math, fully unit-testable without any robot/ROS dependency — do this before any DDS code so the frontend has a verified reference to port from.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_nav2_map_coords.py
import math
from drivers.nav2_map_coords import cell_to_world, world_to_cell

def test_round_trip_no_rotation():
    wx, wy = cell_to_world(10, 20, resolution=0.05, origin_x=-5.0, origin_y=-3.0, theta=0.0)
    cx, cy = world_to_cell(wx, wy, resolution=0.05, origin_x=-5.0, origin_y=-3.0, theta=0.0)
    assert (cx, cy) == (10, 20)

def test_round_trip_with_rotation():
    theta = math.pi / 4
    wx, wy = cell_to_world(7, 3, resolution=0.1, origin_x=1.0, origin_y=2.0, theta=theta)
    cx, cy = world_to_cell(wx, wy, resolution=0.1, origin_x=1.0, origin_y=2.0, theta=theta)
    assert (cx, cy) == (7, 3)

def test_cell_zero_zero_is_half_cell_from_origin_no_rotation():
    wx, wy = cell_to_world(0, 0, resolution=0.1, origin_x=0.0, origin_y=0.0, theta=0.0)
    assert math.isclose(wx, 0.05) and math.isclose(wy, 0.05)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/test_nav2_map_coords.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'drivers.nav2_map_coords'`

- [ ] **Step 3: Write minimal implementation**

```python
# backend/drivers/nav2_map_coords.py
"""nav2_map_coords.py — origin-aware costmap <-> world coordinate round trip.

Spec: DASHBOARD_NAV2_SYSTEMD_INTEGRATION.md §6. ROS indexing is
index = y_cell*width + x_cell; ROW-MAJOR from (0,0) — do not silently
redefine this to match a canvas's top-left origin. Any row flip for canvas
rendering happens exactly once, in the renderer, never here.
"""
import math


def cell_to_world(x_cell: int, y_cell: int, resolution: float,
                   origin_x: float, origin_y: float, theta: float) -> tuple:
    lx = (x_cell + 0.5) * resolution
    ly = (y_cell + 0.5) * resolution
    c, s = math.cos(theta), math.sin(theta)
    world_x = origin_x + c * lx - s * ly
    world_y = origin_y + s * lx + c * ly
    return world_x, world_y


def world_to_cell(world_x: float, world_y: float, resolution: float,
                   origin_x: float, origin_y: float, theta: float) -> tuple:
    dx, dy = world_x - origin_x, world_y - origin_y
    c, s = math.cos(-theta), math.sin(-theta)
    lx = c * dx - s * dy
    ly = s * dx + c * dy
    x_cell = int(math.floor(lx / resolution))
    y_cell = int(math.floor(ly / resolution))
    return x_cell, y_cell
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && python -m pytest tests/test_nav2_map_coords.py -v`
Expected: PASS (3 tests)

- [ ] **Step 5: Commit**

```bash
git add backend/drivers/nav2_map_coords.py backend/tests/test_nav2_map_coords.py
git commit -m "feat: add origin-aware Nav2 costmap coordinate round-trip"
```

---

### Task 5: `nav2_dds.py` — read-only DDS getters (data plane)

**Files:**
- Create: `backend/drivers/nav2_dds.py`
- Test: `backend/tests/test_nav2_dds.py`

**Interfaces:**
- Produces: `get_global_costmap() -> Optional[dict]`, `get_local_costmap() -> Optional[dict]`, `get_plan() -> Optional[dict]`, `get_robot_pose() -> Optional[dict]`, `get_navigation_health() -> dict` — each `None`/degraded when stale or the publisher is absent (Nav2 inactive), per spec §5 ("tolerate absent publishers ... expose stale state").
- Consumed by: Task 6 (`navigation_api.py`), Task 8 (indirectly, via the API).

Follow the exact pattern already proven in `backend/drivers/foundationpose_dds.py` (module-level lock + last-value + timestamp, lazy `start()`/`touch()`/idle `stop()`, shared `drivers/dds.py` factory + `entity_lock`) and `backend/drivers/locomotion.py`'s `_sport_state_thread` (now fixed in this session — same `global` pitfall applies here, watch for it). Topic names on the DDS wire follow the ROS 2 `rt/` convention already used for `TOPIC_SPORT_STATE = "rt/sportmodestate"` in `locomotion.py`, i.e. `/plan` → `rt/plan`, `/global_costmap/costmap_raw` → `rt/global_costmap/costmap_raw`.

- [ ] **Step 1: Write the failing test** (mock the subscriber the same way `test_foundationpose_dds.py` does — check that file's pattern first and mirror it):

```python
# backend/tests/test_nav2_dds.py
import time
from drivers import nav2_dds

def test_get_plan_returns_none_when_no_publisher():
    nav2_dds._plan, nav2_dds._plan_ts = None, 0.0
    assert nav2_dds.get_plan() is None

def test_get_plan_returns_fresh_data():
    nav2_dds._plan = {"frame_id": "map", "poses": [{"x": 1.0, "y": 2.0, "yaw": 0.0}]}
    nav2_dds._plan_ts = time.monotonic()
    out = nav2_dds.get_plan()
    assert out["frame_id"] == "map"
    assert out["poses"][0]["x"] == 1.0
    assert out["stale"] is False

def test_get_plan_marks_stale_past_threshold():
    nav2_dds._plan = {"frame_id": "map", "poses": []}
    nav2_dds._plan_ts = time.monotonic() - (nav2_dds.STALE_S + 1)
    out = nav2_dds.get_plan()
    assert out["stale"] is True

def test_get_navigation_health_reports_each_stream():
    nav2_dds._plan_ts = 0.0
    nav2_dds._costmap_ts = {"global": 0.0, "local": 0.0}
    nav2_dds._pose_ts = 0.0
    health = nav2_dds.get_navigation_health()
    assert health["plan"]["available"] is False
    assert health["pose"]["available"] is False
    assert health["global_costmap"]["available"] is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/test_nav2_dds.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'drivers.nav2_dds'`

- [ ] **Step 3: Write the implementation.** Read `backend/drivers/foundationpose_dds.py` in full first (its `_build_idl_types()`/lazy-start/idle-stop machinery is the exact skeleton to reuse) and `backend/drivers/locomotion.py`'s `_sport_state_thread`/`_on_sport` for the raw-IDL subscriber pattern including the `global` variable pitfall this session already hit once — declare every module-level name this file's `start()` touches in its `global` statement, then run `python -m py_compile backend/drivers/nav2_dds.py` before moving on, don't rely on tests alone to catch a scoping bug that only fires at runtime.

Shape (fill in against the confirmed IDL from "Ground truth" above — `nav2_msgs/msg/Costmap`, `nav2_msgs/msg/CostmapMetaData`, `nav_msgs/msg/Path`, plus `geometry_msgs/msg/PoseStamped` for `/plan` poses and robot pose — all standard ROS types already resolvable via `unitree_sdk2py`'s bundled `std_msgs`/`builtin_interfaces` IDL the same way `foundationpose_dds.py` uses `std_msgs.msg.dds_.String_`; only `nav2_msgs/Costmap` needs the manual `@dataclass` IDL declaration foundationpose_dds.py's `_build_idl_types()` demonstrates, mind the "no `from __future__ import annotations`" note in that file):

```python
"""nav2_dds.py — read-only Nav2 data plane: costmap/plan/pose/health straight
off DDS, no rclpy in this process. Spec: DASHBOARD_NAV2_SYSTEMD_
INTEGRATION.md §5. Same lazy start/idle-stop/lock pattern as
foundationpose_dds.py — read that file's docstring before touching this one.

MUST tolerate an absent publisher forever, not just at startup: Nav2's
lifecycle nodes are commonly left INACTIVE (confirmed live 2026-08-22 —
/plan and /global_costmap/costmap_raw don't exist on the DDS graph until an
operator activates lifecycle), and that is a normal, long-lived state, not a
transient error.
"""
STALE_S = 2.0
# ... subscriber setup mirroring foundationpose_dds.py's touch()/IDLE_STOP_S
# lazy lifecycle, dds.py's ensure_factory()/entity_lock for entity creation,
# and locomotion.py's _sport_state_thread for the manual dataclass IDL.
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && python -m pytest tests/test_nav2_dds.py -v`
Expected: PASS (4 tests)

- [ ] **Step 5: Manual live check (read-only, safe — no robot motion, this only subscribes)**

Run the backend, hit `GET` against a temporary debug route or a REPL: `python -c "from drivers import nav2_dds; nav2_dds.touch(); import time; time.sleep(2); print(nav2_dds.get_navigation_health())"`
Expected: every stream reports `"available": False` right now (Nav2 lifecycle inactive, confirmed above) — that is the CORRECT result today, not a bug. Re-run this same check after Task 10's operator activates lifecycle to confirm the subscriber actually decodes real data; don't skip that later re-check.

- [ ] **Step 6: Commit**

```bash
git add backend/drivers/nav2_dds.py backend/tests/test_nav2_dds.py
git commit -m "feat: add read-only Nav2 DDS data-plane driver"
```

---

### Task 6: Replace `backend/api/navigation_api.py`

**Files:**
- Modify: `backend/api/navigation_api.py` (full rewrite, same route table)
- Test: `backend/tests/test_navigation_api.py`

**Interfaces:**
- Consumes: `nav2_dds.get_*()` (Task 5), `nav2_admin.run_service_call()`/`ALLOWED_SERVICES` (Task 3), `nav2_mode.is_active()`/`set_active()` (Task 2).
- Produces: the 15 routes from spec §9's table, verbatim paths.

Use FastAPI's `TestClient` with `app.dependency_overrides`-style monkeypatching of the `drivers.*` modules (same style as `test_app.py` already in this repo — check it for the existing FastAPI app fixture before writing new test scaffolding).

- [ ] **Step 1: Write the failing tests** (representative subset — write the rest following the same shape for every route in spec §9's table):

```python
# backend/tests/test_navigation_api.py
from fastapi.testclient import TestClient
from server import app
from drivers import nav2_mode

client = TestClient(app)

def test_state_is_read_only_and_never_triggers_admin_calls(monkeypatch):
    calls = []
    monkeypatch.setattr("drivers.nav2_admin.run_service_call",
                         lambda *a, **k: calls.append(a) or {"ok": True, "stdout": "", "stderr": "", "timed_out": False, "returncode": 0})
    monkeypatch.setattr("drivers.nav2_dds.get_navigation_health", lambda: {})
    r = client.get("/api/navigation/state")
    assert r.status_code == 200
    assert calls == []  # GET must never mutate (Global Constraints)

def test_goal_rejects_when_nav2_mode_inactive(monkeypatch):
    nav2_mode._active = False
    r = client.post("/api/navigation/goal", json={"x": 1.0, "y": 2.0, "yaw": 0.0, "frame_id": "map"})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert "nav2" in body["error"].lower()

def test_maps_save_rejects_path_traversal(monkeypatch):
    nav2_mode._active = True
    r = client.post("/api/navigation/maps/save", json={"filename": "../../etc/passwd"})
    assert r.status_code == 200
    assert r.json()["ok"] is False
    nav2_mode._active = False

def test_arm_call_is_bounded_and_reports_timeout(monkeypatch):
    def fake_call(key, yaml_req, timeout_s=5.0):
        return {"ok": False, "stdout": "", "stderr": "timeout after 5.0s",
                "timed_out": True, "returncode": None}
    monkeypatch.setattr("drivers.nav2_admin.run_service_call", fake_call)
    nav2_mode._active = True
    r = client.post("/api/navigation/arm")
    assert r.status_code == 200
    assert r.json()["ok"] is False
    assert "timeout" in r.json()["error"].lower()
    nav2_mode._active = False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/test_navigation_api.py -v`
Expected: FAIL (old scaffold routes 503-proxy instead of validating/dispatching)

- [ ] **Step 3: Rewrite `navigation_api.py`.** Route table (spec §9), each POST validates its body against a fixed schema (Pydantic `BaseModel`, same style as `locomotion_api.py`'s `FsmRequest`) before ever building a `yaml_request` string for `nav2_admin`:

| Route | Behavior |
|---|---|
| `GET /api/navigation/state` | `nav2_dds.get_navigation_health()` + `nav2_mode.is_active()` + a **cached** last-known `GetControlState` (refreshed by a lightweight background poll thread inside this module — reading it live in-request via `nav2_admin` on every GET would violate the "never block, GET is read-only" constraint). **Exact response shape, pinned (Tasks 8/9 depend on these literal keys — do not rename):** `{"nav2_mode_active": bool, "lifecycle_active": bool, "localization_fresh": bool, "safety_healthy": bool, "control_state": {"ready": bool, "armed": bool, "fsm_id": int, "owner": str, "bridge_state": str, "command_age_s": float, "last_rpc_code": int, "fault": str} or null, "streams": <nav2_dds.get_navigation_health() return value, embedded as-is under this key>}`. `control_state` is `null` until the background poll's first successful `GetControlState` call lands (matches "tolerate absent publisher" — the poll itself uses `nav2_admin.run_service_call("get_control_state", "{}")` on its own thread, timeout per call, never blocking the GET handler). `lifecycle_active`/`localization_fresh`/`safety_healthy` are derived from `nav2_dds.get_navigation_health()`'s per-stream `available`/`stale` flags (global/local costmap availability ⇒ `lifecycle_active`; pose stream freshness ⇒ `localization_fresh`; conservatively `True` only when no stream reports a fault ⇒ `safety_healthy` — there is no dedicated safety-health source yet, so this field is a placeholder computed from stream health until one exists; note that explicitly in a code comment, don't silently invent a stronger guarantee than "no known-bad stream"). |
| `POST /api/navigation/goal` | validate `{x,y,yaw,frame_id}` (frame_id must equal `"map"`), 400/`ok:false` otherwise; requires `nav2_mode.is_active()`; dispatches `ros2 action send_goal` via a variant of `nav2_admin` bounded to background (fire-and-forget with a handle, action lifecycle is out of Task 6's scope — stub to `ok:false, error:"not yet wired"` and mark this row for Task 9 if action-client subprocess handling isn't done by then) |
| `DELETE /api/navigation/goal` | cancel — same caveat as above |
| `POST /api/navigation/stop` | `nav2_admin.run_service_call("stop_motion", "{}")` |
| `POST /api/navigation/start_mapping` / `stop_mapping` | `nav2_admin.run_service_call("start_mapping"/"close_slam", "{}")` |
| `POST /api/navigation/arm` | `nav2_admin.run_service_call("prepare_locomotion", "{}")` — requires `nav2_mode.is_active()` |
| `POST /api/navigation/disarm` | `nav2_admin.run_service_call("stop_motion", "{}")` then `nav2_mode.set_active(False)` |
| `POST /api/navigation/maps/save` / `load` | validate filename is a bare basename (`os.path.basename(name) == name` and no `..`) under `/home/unitree/maps` before building the yaml request |
| `GET /api/navigation/map` / `pose` / `plan` / `health` | pure `nav2_dds.get_*()` reads, no admin call |

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && python -m pytest tests/test_navigation_api.py -v`

- [ ] **Step 5: Full backend test suite still green**

Run: `cd backend && python -m pytest -v`
Expected: no regressions in unrelated modules (`locomotion_api`, `arm_api`, etc. — this task must not touch them).

- [ ] **Step 6: Commit**

```bash
git add backend/api/navigation_api.py backend/tests/test_navigation_api.py
git commit -m "feat: replace navigation_api scaffold with real Nav2 DDS/admin adapter"
```

---

### Task 7: Enforce mutual exclusion in the legacy driver

**Files:**
- Modify: `backend/drivers/locomotion.py` (`_check_can_move()`, `request_fsm()`)
- Test: `backend/tests/test_nav2_legacy_exclusion.py`

**Interfaces:**
- Consumes: `nav2_mode.require_inactive_for_legacy()` (Task 2).

Global Constraints requires this be enforced **server-side**, not just a disabled button — closes the gap where a stale browser tab or a direct `curl` to `/api/locomotion/velocity` could still drive `WalkController` while Nav2 is active.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_nav2_legacy_exclusion.py
from drivers import locomotion, nav2_mode

def test_set_velocity_blocked_when_nav2_active(monkeypatch):
    nav2_mode._active = True
    monkeypatch.setattr(locomotion, "_wc", object())  # bypass "not initialized"
    out = locomotion.set_velocity(0.1, 0, 0)
    assert out["ok"] is False
    assert "nav2" in out["error"].lower()
    nav2_mode._active = False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/test_nav2_legacy_exclusion.py -v`
Expected: FAIL (no such gate exists yet)

- [ ] **Step 3: Add the gate.** In `backend/drivers/locomotion.py`, at the top of `_check_can_move()` (used by `set_velocity`/`bump`) and `request_fsm()`:

```python
from . import nav2_mode  # new import at top of file

def _check_can_move() -> Tuple[bool, str]:
    blocked = nav2_mode.require_inactive_for_legacy()
    if blocked:
        return False, blocked
    ok, _fsm, msg = _fsm_gate()
    return (True, msg) if ok else (False, msg)
```
And an equivalent early return at the top of `request_fsm()` before the existing `stop_follow()` call.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && python -m pytest tests/test_nav2_legacy_exclusion.py -v`

- [ ] **Step 5: Commit**

```bash
git add backend/drivers/locomotion.py backend/tests/test_nav2_legacy_exclusion.py
git commit -m "fix: server-side block on legacy WalkController commands while Nav2 mode is active"
```

---

### Task 8: Frontend — `useNav2State.js` + `Nav2ControllerPanel.jsx`

**Files:**
- Create: `frontend/src/features/mapping/nav2/useNav2State.js`
- Create: `frontend/src/features/mapping/nav2/Nav2ControllerPanel.jsx`
- Modify: `frontend/src/features/mapping/MappingSidebar.jsx` (mount a "Nav2" toggle next to the existing FSM accordion, calling `POST /api/navigation/arm` / `disarm`)

**Interfaces:**
- Consumes: `GET /api/navigation/state` (Task 6).
- Produces: exports `useNav2State()` returning `{ state, loading, error }`, polled every 2s (match `MappingSidebar.jsx`'s existing 3s pattern for `/api/locomotion/status`, slightly faster since Nav2 readiness changes matter more during commissioning).

This is a **read-and-display** panel first — no goal submission UI yet (that's Task 9's `Nav2Map2D.jsx`). Implement the exact "Run/Chạy enabled" predicate from spec §4.1 as a pure function so it's independently testable:

```js
// inside Nav2ControllerPanel.jsx or a co-located nav2Predicate.js
const READY_BRIDGE_STATES = new Set(["ready", "idle", "stopped", "stale_stopped", "active"]);
export function canRun(state) {
  return !!state
    && state.control_state?.ready === true
    && state.control_state?.owner === "ai"
    && state.control_state?.fsm_id === 500
    && !state.control_state?.fault
    && READY_BRIDGE_STATES.has(state.control_state?.bridge_state)
    && state.lifecycle_active === true
    && state.localization_fresh === true
    && state.safety_healthy === true;
}
```

- [ ] **Step 1: Write the component test** (React Testing Library, matching whatever test setup already exists for `.jsx` files in this repo — check `frontend/` for an existing `*.test.jsx` to copy the harness from before writing a new one; if none exists, this step becomes "add a minimal Vitest+RTL config" and is its own sub-step, not skipped)

```js
// frontend/src/features/mapping/nav2/canRun.test.js
import { canRun } from "./Nav2ControllerPanel";

test("blocked when fault is set even if bridge_state is ready", () => {
  expect(canRun({
    control_state: { ready: true, owner: "ai", fsm_id: 500, fault: "rpc_timeout", bridge_state: "ready" },
    lifecycle_active: true, localization_fresh: true, safety_healthy: true,
  })).toBe(false);
});

test("allowed when bridge_state is idle, not just literal 'ready'", () => {
  expect(canRun({
    control_state: { ready: true, owner: "ai", fsm_id: 500, fault: "", bridge_state: "idle" },
    lifecycle_active: true, localization_fresh: true, safety_healthy: true,
  })).toBe(true);
});

test("blocked when owner is not ai", () => {
  expect(canRun({
    control_state: { ready: true, owner: "human", fsm_id: 500, fault: "", bridge_state: "idle" },
    lifecycle_active: true, localization_fresh: true, safety_healthy: true,
  })).toBe(false);
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npx vitest run src/features/mapping/nav2/canRun.test.js`
Expected: FAIL — module doesn't exist yet.

- [ ] **Step 3: Implement `useNav2State.js`** (mirror the polling `useEffect` shape already in `MappingSidebar.jsx` lines ~120-135 — same `busy` re-entrancy guard, same `active` cleanup flag):

```js
// frontend/src/features/mapping/nav2/useNav2State.js
import { useEffect, useState } from "react";
import { resolveApiBase } from "@/lib/resolveApiBase";

export function useNav2State(pollMs = 2000) {
  const [state, setState] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let active = true;
    let busy = false;
    const tick = async () => {
      if (busy) return;
      busy = true;
      try {
        const r = await fetch(`${resolveApiBase()}/api/navigation/state`, { cache: "no-store" });
        if (active && r.ok) { setState(await r.json()); setError(null); }
      } catch (e) { if (active) setError(e.message || String(e)); }
      finally { busy = false; }
    };
    tick();
    const id = setInterval(tick, pollMs);
    return () => { active = false; clearInterval(id); };
  }, [pollMs]);
  return { state, loading: state === null && !error, error };
}
```

- [ ] **Step 4: Implement `Nav2ControllerPanel.jsx`** exporting `canRun` (from Step 1's shape above) plus a component rendering: lifecycle state, `ready`/`owner`/`fsm_id`/`bridge_state`/`fault` from `control_state`, and one Arm/Disarm button pair calling `POST /api/navigation/arm` / `/disarm` — gate the buttons on `!nav2_mode` states the same disabled/title pattern `MappingSidebar.jsx` already uses for FSM buttons (`disabled={busy || !!blocked}` + `title` explaining why).

- [ ] **Step 5: Run test to verify it passes**

Run: `cd frontend && npx vitest run src/features/mapping/nav2/canRun.test.js`

- [ ] **Step 6: Mount the Nav2 toggle in `MappingSidebar.jsx`**

Add a new accordion item `"nav2"` next to the existing `"fsm"` one (same `AccordionItem`/`SIDEBAR_ACCORDION` pattern), rendering `<Nav2ControllerPanel />`. Do not remove or restructure the existing FSM accordion — spec §5.1/§10 requires legacy panels stay.

- [ ] **Step 7: Manual browser check**

Run the dev server (`npm run dev` in `frontend/`), open the dashboard, confirm the Nav2 accordion renders current `bridge_state`/`fsm_id`/`fault` without throwing, and that it shows all streams as stale/unavailable right now (matches Task 5 Step 5's finding — Nav2 lifecycle is inactive). Do **not** click Arm.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/features/mapping/nav2/ frontend/src/features/mapping/MappingSidebar.jsx
git commit -m "feat: add read-only Nav2 controller panel and state poll hook"
```

---

### Task 9: Frontend — `Nav2Map2D.jsx` (costmap/plan/goal rendering + click-to-goal)

**Files:**
- Create: `frontend/src/features/mapping/nav2/Nav2Map2D.jsx`
- Modify: `frontend/src/features/mapping/MappingViewer3D.jsx` (mount `Nav2Map2D` instead of `Map2D` when `nav2_mode` is active — toggle, not both at once)

**Interfaces:**
- Consumes: `GET /api/navigation/map`, `/pose`, `/plan` (Task 6); `nav2_map_coords`-equivalent JS port (Task 4's Python is the source of truth — port it verbatim, do not re-derive the rotation formula from scratch here).
- Produces: click handler that calls `POST /api/navigation/goal` exactly once per confirmed click (spec §7.2 — "one confirmation sends one goal request").

This is the largest remaining frontend task and depends on live costmap data to visually verify — since Nav2 lifecycle is currently inactive (Task 5 finding), rendering can only be verified against synthetic/mocked data until Task 10's operator activates lifecycle. Build it against a fixture first.

- [ ] **Step 1: Port `nav2_map_coords.py` to JS verbatim** as `frontend/src/features/mapping/nav2/mapCoords.js`, same function signatures (`cellToWorld`, `worldToCell`), and write the same three round-trip tests from Task 4 Step 1 in JS (`mapCoords.test.js`) before writing any canvas code.

- [ ] **Step 2: Run test, verify it fails, implement, verify it passes** (same TDD loop as Task 4 — do not skip re-deriving this in JS from prose, port the tested Python).

- [ ] **Step 3: Build `Nav2Map2D.jsx` canvas renderer** reusing `Map2D.jsx`'s canvas setup (zoom/pan, `COLORS` palette additions for Nav2 path vs legacy path so they're visually distinct if both files are ever open side by side during dev) but as a **new, separate component** — spec §5.1 explicitly says don't remove `Map2D.jsx`, and §7.1 says don't draw the legacy A*/Theta*/MPPI preview as if it were Nav2's path, which two-different-components enforces structurally rather than by convention.

- [ ] **Step 4: Click-to-goal.** One click sets a pending point; a second interaction (drag-to-set-heading or a confirm button, spec §7.2 offers both patterns — pick click-then-rotate-arrow-then-Go to match the existing `Map2D.jsx` "hold-drag to set heading" pattern already used for the legacy path planner's goal picker, for UI consistency) fires exactly one `POST /api/navigation/goal`. Disable the confirm control unless `canRun(state)` from Task 8 is true.

- [ ] **Step 5: Wire into `MappingViewer3D.jsx`**

```jsx
{showMap2d && (nav2Active ? <Nav2Map2D /> : <Map2D ... />)}
```
`nav2Active` sourced from `useNav2State()`'s `state?.nav2_mode_active` (add that field to Task 6's `/api/navigation/state` response if not already present).

- [ ] **Step 6: Manual browser check with a mocked `/api/navigation/map` response** (since live data isn't available yet) — temporarily stub the FastAPI route or use MSW/a local JSON fixture to confirm rendering, then revert the stub. Do not leave a stub in the committed route handler.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/features/mapping/nav2/Nav2Map2D.jsx frontend/src/features/mapping/nav2/mapCoords.js frontend/src/features/mapping/MappingViewer3D.jsx
git commit -m "feat: add Nav2 costmap/plan/goal map view"
```

---

### Task 10: Operator commissioning checklist — MANUAL, NOT AUTOMATED

**Do not execute this task as an agent.** Every item here changes real robot state or arms navigation. This is a checklist for the human partner, physical remote in hand, following spec §13 and `ROS2_NAV2_INSPECTION_AND_IMPLEMENTATION_PLAN.md`'s hardware test ladder (`read-only -> dry-run output -> zero-only RPC -> axis pulses -> short clear goal -> stationary obstacle -> moving obstacle stop -> longer goal`). An agent's role here, if asked, is to **observe and report** (tail logs, re-run Task 5 Step 5's health check, read `GetControlState`) between operator-driven steps — never to call `set_active(True)`, hit Arm, or submit a goal on the operator's behalf without them explicitly present and asking for that specific action in that moment.

- [ ] Operator activates Nav2 lifecycle manually (`ros2 service call ... /lifecycle_manager_navigation/manage_nodes` or the systemd-provided path) and confirms via Task 5 Step 5's health check that `/plan`/costmap streams go from `unavailable` to live.
- [ ] Operator sets `nav2_mode.set_active(True)` via the dashboard's Nav2 toggle (Task 8) and confirms `Nav2ControllerPanel` reflects real `fsm_id`/`bridge_state`.
- [ ] Operator confirms legacy `DriveControl.jsx`/FSM buttons are now blocked (Task 7's server-side gate) — try one and confirm the `ok:false` "tắt Nav2 trước" message.
- [ ] Operator sends one short (\<0.5 m) goal from `Nav2Map2D.jsx` with the physical remote ready, per the hardware ladder.
- [ ] Operator tests cancel, stop, and a stale-localization fault, confirming each produces the distinct verified outcome spec §14 requires.

---

## Self-review notes

- **Spec coverage:** §1 (ownership) → Task 7 (server-side gate) + Global Constraints. §2 (deployed services) → "Ground truth" section, consumed by Task 3's `ALLOWED_SERVICES`. §4/§4.1 (authoritative state, `canRun` predicate) → Task 8. §5 (DDS data plane) → Task 5. §5.2 (verify types first) → done during planning, captured in "Ground truth," reused not re-derived. §6 (map coords) → Task 4 + Task 9 Step 1. §7 (path/goals/waypoints) → Task 9 (waypoint *execution* deliberately NOT built — spec §7.3 says it must wait on a tested robot-side waypoint contract, which doesn't exist yet per "Ground truth"; only single-goal click-to-goal is in scope). §8 (command plane rules) → Task 3. §9 (HTTP API) → Task 6. §10 (frontend/legacy) → Tasks 7, 8, 9. §11 (future alignment) → out of scope, no task (spec says "keep this extension point," nothing to build yet). §12 (missing srv) → Task 1. §13/§14 (implementation order/acceptance) → Task 10 checklist covers the hardware-facing acceptance items; the rest are covered by each task's own test.
- **Placeholder scan:** no TBD/TODO left in committed code; Task 6's action-goal row is explicitly marked as a possible stub with a named follow-up condition rather than silently glossed over — that's a legitimate scope cut (ROS 2 action clients over bare subprocess are materially harder than services and the spec itself treats goal submission as needing "a robot-side action adapter... preferred," §7.2), not a placeholder.
- **Type consistency:** `nav2_mode.is_active()`/`set_active()`/`require_inactive_for_legacy()` used identically in Tasks 2, 6, 7. `nav2_admin.run_service_call(service_key, yaml_request, timeout_s=...)` signature identical in Tasks 3 and 6. `nav2_dds.get_plan()`/`get_navigation_health()` shapes used identically in Tasks 5, 6, 8.
