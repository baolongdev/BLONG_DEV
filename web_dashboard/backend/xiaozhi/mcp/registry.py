"""Explicit read-only MCP tool registry for Unitree G1."""

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: dict
    handler: Callable[[dict], Any]
    timeout_s: float = 2.0


def _envelope(available, source, measured_at, data=None, *, stale=False, reason=None):
    import time
    age_ms = round(max(0.0, time.time() - measured_at) * 1000) if measured_at else None
    result = {"available": bool(available), "source": source, "measured_at": measured_at,
              "age_ms": age_ms, "stale": bool(stale), "data": data if available else None}
    if reason:
        result["reason"] = reason
    return result


def robot_status(args):
    import time
    from drivers import odometry, sensors
    snap = sensors.get_latest()
    ts = snap.get("ts") or 0
    stale = not snap.get("connected", False)
    return _envelope(not stale, "g1_lowstate", ts, {"connected": bool(snap.get("connected")), "mode": None,
        "motion_state": {"rpy": snap.get("rpy")}, "safety_state": None,
        "odometry": odometry.get_status()}, stale=stale, reason=None if not stale else snap.get("error") or "lowstate unavailable")


def battery_status(args):
    import time
    from drivers import battery
    value = battery.get_battery()
    ts = time.time() - value["age_s"] if value.get("age_s") is not None else 0
    data = {key: value.get(key) for key in ("soc", "soh", "voltage_v", "current_a", "temp_max_c", "temp_min_c", "charging", "cell_count", "cell_delta_mv") if key in value}
    return _envelope(value.get("connected", False), "g1_bms", ts, data, stale=not value.get("connected", False), reason=value.get("error") or "BMS unavailable")


def joint_states(args):
    import time
    from constants import G1_JOINT_SERIAL_NAMES
    from drivers import sensors
    snap = sensors.get_latest()
    group = (args or {}).get("group", "all")
    groups = {"all": set(range(29)), "legs": set(range(12)), "waist": {12, 13, 14}, "left_arm": set(range(15, 22)), "right_arm": set(range(22, 29)), "arms": set(range(15, 29))}
    ids = groups.get(group)
    if ids is None:
        raise ValueError("group must be one of all, legs, waist, arms, left_arm, right_arm")
    pos, vel, tau = snap.get("pos") or [], snap.get("vel") or [], snap.get("tau_est") or []
    if not snap.get("connected") or not pos:
        return _envelope(False, "g1_lowstate", snap.get("ts") or 0, reason=snap.get("error") or "joint telemetry unavailable", stale=True)
    joints = []
    for index in sorted(ids)[:29]:
        if index >= len(pos):
            continue
        joints.append({"name": G1_JOINT_SERIAL_NAMES.get(index, f"joint_{index}"), "index": index,
                       "position_rad": pos[index], "velocity_rad_s": vel[index] if index < len(vel) else None,
                       "torque_nm": tau[index] if index < len(tau) else None})
    return _envelope(True, "g1_lowstate", snap.get("ts") or time.time(), {"group": group, "joints": joints})


def camera_status(args):
    from drivers.d435i_depth import _rgbd
    value = _rgbd.get_status()
    measured = None
    ages = [x for x in (value.get("rgb_age_s"), value.get("depth_age_s")) if x is not None]
    if ages:
        import time
        measured = time.time() - min(ages)
    available = bool(value.get("rgb_connected") or value.get("depth_connected"))
    return _envelope(available, "realsense_rgbd_service", measured, {"rgb_connected": value.get("rgb_connected"), "depth_connected": value.get("depth_connected"), "resolution": value.get("depth_shape"), "error": value.get("error")}, stale=not available, reason=value.get("error") or "camera frames unavailable")


def connectivity_status(args):
    from drivers import odometry, sensors
    snap = sensors.get_latest()
    return _envelope(True, "dashboard_connectivity", snap.get("ts"), {"lowstate_connected": bool(snap.get("connected")), "odometry": odometry.get_status()}, stale=False)


def system_health(args):
    from drivers.system_monitor import get_system_stats
    stats = get_system_stats()
    return _envelope(bool(stats), "dashboard_system_monitor", stats.get("ts") if stats else None, stats, stale=False if stats else True, reason=None if stats else "system monitor unavailable")


def active_alerts(args):
    from drivers import battery, sensors
    low = sensors.get_latest()
    batt = battery.get_battery()
    alerts = []
    if not low.get("connected"):
        alerts.append({"code": "robot_telemetry_unavailable", "severity": "warning"})
    if batt.get("connected") and batt.get("soc") is not None and batt["soc"] < 20:
        alerts.append({"code": "battery_low", "severity": "warning", "soc": batt["soc"]})
    if not low.get("connected") and not batt.get("connected"):
        return _envelope(False, "g1_alert_sources", None, reason="alert sources unavailable", stale=True)
    return _envelope(True, "g1_alert_sources", low.get("ts") or None, {"alerts": alerts})


def capabilities(args):
    return _envelope(True, "dashboard_mcp_registry", None, {"read_only": True, "control_tools": False, "image_upload": False, "tools": sorted(registry.tools)})


def heineken_search(args):
    from xiaozhi.knowledge.heineken import search
    args = args or {}
    result = search(args.get("query", ""), args.get("top_k", 3), args.get("market", "VN"))
    # Keep the model context focused on speech-ready facts. Internal aliases,
    # record IDs and source URLs can contain abbreviations and must not be
    # passed back as candidate wording for Xiaozhi to read aloud.
    return {
        "available": bool(result.get("available")),
        "reason": result.get("reason"),
        "answer_guidance": result.get("answer_guidance") or (
            "Reply briefly in English: I do not have verified information for that question. "
            "Ask for clarification only when needed; never invent facts."
        ),
        "results": [
            {
                "title": item.get("title", ""),
                "text": item.get("text", ""),
                "requires_review": bool(item.get("requires_review")),
            }
            for item in result.get("results", [])
        ],
    }


class Registry:
    def __init__(self):
        self.tools = {
            "self.g1.get_robot_status": Tool("self.g1.get_robot_status", "Read current G1 telemetry and motion summary.", {"type": "object", "properties": {}}, robot_status),
            "self.g1.get_battery_status": Tool("self.g1.get_battery_status", "Read G1 battery and BMS status.", {"type": "object", "properties": {}}, battery_status),
            "self.g1.get_joint_states": Tool("self.g1.get_joint_states", "Read bounded G1 joint telemetry.", {"type": "object", "properties": {"group": {"type": "string", "enum": ["all", "legs", "waist", "arms", "left_arm", "right_arm"]}}}, joint_states),
            "self.g1.get_camera_status": Tool("self.g1.get_camera_status", "Read camera frame and connection health without capturing an image.", {"type": "object", "properties": {}}, camera_status),
            "self.g1.get_connectivity_status": Tool("self.g1.get_connectivity_status", "Read robot telemetry and DDS connectivity health.", {"type": "object", "properties": {}}, connectivity_status),
            "self.g1.get_system_health": Tool("self.g1.get_system_health", "Read bounded dashboard CPU, memory and system health metrics.", {"type": "object", "properties": {}}, system_health),
            "self.g1.get_active_alerts": Tool("self.g1.get_active_alerts", "Read known G1 warnings and alerts.", {"type": "object", "properties": {}}, active_alerts),
            "self.g1.get_capabilities": Tool("self.g1.get_capabilities", "List read-only capabilities of this G1 integration.", {"type": "object", "properties": {}}, capabilities),
            "self.heineken.search_knowledge": Tool(
                "self.heineken.search_knowledge",
                "Search source-backed Heineken knowledge and local robot identity. "
                "Alex is the nickname of this Unitree G 1 robot; call this tool when the user asks "
                "who Alex is, the robot's name, or for a self-introduction. "
                "Also call it for Heineken, its products, Vietnam, or the related research project; "
                "spoken variants such as Heiniken or hai ni ken count. Pass the original user question. "
                "Answer only from retrieved facts in fluent English, even for Vietnamese questions. "
                "Use a friendly, energetic, intelligent female voice, usually 2–4 concise sentences "
                "and 30–70 spoken words. Keep Vietnamese proper nouns, slogans and cheers when needed. "
                "Retrieve Vung Tau, Phu My or My Xuan brewery history, and supervised robotics research "
                "for brewery teams, carton handling, pallet unloading, packaging pilots and safety questions. "
                "For a follow-up, include its subject from the conversation in query. "
                "Always date the 2022 capacity figures and the 2024 heat-pump results. "
                "Describe proposed pilots as proposals, never certified installations. "
                "Expand abbreviations: say Unitree G 1 and Ho Chi Minh City University of Technology, "
                "Vietnam National University Ho Chi Minh City. Do not read internal metadata aloud. "
                "After answering, stop without numbered choices or unsolicited follow-up questions. "
                "Never invent prices, performance improvements or current factory details.",
                {"type": "object", "required": ["query"], "properties": {
                    "query": {"type": "string", "minLength": 1, "maxLength": 500},
                    "market": {"type": "string", "enum": ["VN"]},
                    "top_k": {"type": "integer", "minimum": 1, "maximum": 5},
                }}, heineken_search),
        }

    def list(self, enabled=None, cursor=""):
        names = sorted(set(enabled or self.tools) & set(self.tools))
        start = int(cursor) if str(cursor or "").isdigit() else 0
        page = names[start:start + 50]
        next_cursor = str(start + 50) if start + 50 < len(names) else ""
        return [{"name": self.tools[name].name, "description": self.tools[name].description, "inputSchema": self.tools[name].schema} for name in page], next_cursor


registry = Registry()
