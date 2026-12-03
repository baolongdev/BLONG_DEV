"""Central message-code registry.

Legacy driver codes remain accepted during migration.  Each entry below maps a
legacy code to a unique semantic code/number and an existing frontend i18n key.
The registry is deliberately data-only so ROS/DDS drivers do not depend on it.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Any


def _entry(number: int, code: str, message_key: str, *, kind: str = "ERROR",
           http_status: int = 400, fallback: str = "Request failed") -> dict[str, Any]:
    prefix = {"ERROR": "E", "WARNING": "W", "INFO": "I", "SUCCESS": "S"}[kind]
    return {
        "number": number,
        "displayCode": f"{prefix}{number}",
        "code": code,
        "type": kind,
        "http_status": http_status,
        "messageKey": message_key,
        "safe_fallback_message": fallback,
    }


# Generic HTTP/system and operator ownership ranges.
_DEFINITIONS: dict[str, dict[str, Any]] = {
    "not_found": _entry(10003, "COMMON_NOT_FOUND", "common.notFound", http_status=404, fallback="Resource not found."),
    "conflict": _entry(10004, "COMMON_CONFLICT", "common.conflict", http_status=409, fallback="The request conflicts with current state."),
    "validation_error": _entry(10002, "COMMON_VALIDATION_ERROR", "common.validationError", fallback="Invalid request."),
    "timeout": _entry(10005, "COMMON_TIMEOUT", "common.requestTimeout", fallback="The request timed out."),
    "service_unavailable": _entry(10006, "COMMON_SERVICE_UNAVAILABLE", "common.serviceUnavailable", http_status=503, fallback="The service is unavailable."),
    "internal_error": _entry(10001, "COMMON_INTERNAL_ERROR", "common.internalError", http_status=500, fallback="An internal error occurred."),
    "request_failed": _entry(10007, "COMMON_REQUEST_FAILED", "common.requestFailed", fallback="The request failed."),
    "state_revision_conflict": _entry(11001, "STATE_REVISION_CONFLICT", "common.conflict", http_status=409, fallback="The state changed before this request completed."),
    "operator_token_missing": _entry(12001, "OPERATOR_TOKEN_MISSING", "common.operatorTokenMissing", http_status=409, fallback="An operator token is required."),
    "operator_control_conflict": _entry(12002, "OPERATOR_CONTROL_CONFLICT", "common.operatorControlConflict", http_status=409, fallback="Another operator tab currently owns control."),
}

# Nav2 command/state failures are kept separate from generic HTTP failures.
_add_nav2 = [
    ("nav2_inactive", "NAV2_INACTIVE", "mapping.nav2.inactive", "Nav2 is not active."),
    ("nav2_costmap_unavailable", "NAV2_COSTMAP_UNAVAILABLE", "mapping.nav2.costmapUnavailable", "The Nav2 costmap is unavailable."),
    ("nav2_pose_unavailable", "NAV2_POSE_UNAVAILABLE", "mapping.nav2.poseUnavailable", "The robot pose is unavailable."),
    ("nav2_plan_unavailable", "NAV2_PLAN_UNAVAILABLE", "mapping.nav2.planUnavailable", "A navigation plan is unavailable."),
    ("nav2_bridge_not_ready", "NAV2_BRIDGE_NOT_READY", "mapping.nav2.bridgeNotReady", "The Nav2 bridge is not ready."),
    ("nav2_robot_not_ready", "NAV2_ROBOT_NOT_READY", "mapping.nav2.robotNotReady", "The robot is not ready for navigation."),
    ("nav2_goal_active", "NAV2_GOAL_ACTIVE", "mapping.nav2.goalActive", "A navigation goal is already active."),
]
for _offset, (_legacy, _code, _key, _fallback) in enumerate(_add_nav2):
    _DEFINITIONS[_legacy] = _entry(21001 + _offset, _code, _key, fallback=_fallback)

# Only reusable user-facing statuses receive W/I/S codes; ordinary loading and
# telemetry states remain inline UI and do not create registry entries.
_DEFINITIONS.update({
    "battery_low": _entry(10500, "COMMON_BATTERY_LOW", "common.batteryLow", kind="WARNING", http_status=200, fallback="Battery level is low."),
    "processing": _entry(10700, "COMMON_PROCESSING", "common.processing", kind="INFO", http_status=200, fallback="Processing request."),
    "command_completed": _entry(10800, "COMMON_COMMAND_COMPLETED", "common.commandCompleted", kind="SUCCESS", http_status=200, fallback="Command completed."),
})


def _add_range(items: list[tuple[str, str, str, str]], start: int) -> None:
    for offset, (legacy, code, key, fallback) in enumerate(items):
        _DEFINITIONS[legacy] = _entry(start + offset, code, key, fallback=fallback)


_add_range([
    ("motion_busy", "LOCOMOTION_MOTION_BUSY", "mapping.script.runtimeErrors.motion_busy", "Another motion is running."),
    ("motion_launch_failed", "LOCOMOTION_MOTION_LAUNCH_FAILED", "mapping.script.runtimeErrors.motion_launch_failed", "Could not start motion."),
    ("motion_timeout", "LOCOMOTION_MOTION_TIMEOUT", "mapping.script.runtimeErrors.motion_timeout", "Motion timed out."),
    ("motion_failed", "LOCOMOTION_MOTION_FAILED", "mapping.script.runtimeErrors.motion_failed", "Motion failed."),
    ("motion_not_stopped", "LOCOMOTION_MOTION_NOT_STOPPED", "mapping.script.runtimeErrors.motion_not_stopped", "Robot did not stop safely."),
    ("follow_start_failed", "LOCOMOTION_FOLLOW_START_FAILED", "mapping.script.runtimeErrors.follow_start_failed", "Could not start path following."),
    ("blocked_retries", "LOCOMOTION_PATH_BLOCKED", "mapping.script.runtimeErrors.blocked_retries", "The path remains blocked."),
], 20001)

_add_range([
    ("plan_failed", "MAPPING_PLAN_FAILED", "mapping.script.runtimeErrors.plan_failed", "Could not plan a safe path."),
    ("invalid_distance", "MAPPING_INVALID_DISTANCE", "mapping.script.runtimeErrors.invalid_distance", "The target distance is invalid."),
    ("invalid_inflation_radius", "MAPPING_INVALID_INFLATION_RADIUS", "common.error", "The inflation radius is invalid."),
    ("inflation_update_failed", "MAPPING_INFLATION_UPDATE_FAILED", "common.error", "Could not update inflation settings."),
    ("footprint_update_failed", "MAPPING_FOOTPRINT_UPDATE_FAILED", "common.error", "Could not update the robot footprint."),
    ("alignment_failed", "MAPPING_ALIGNMENT_FAILED", "mapping.script.runtimeErrors.alignment_failed", "Could not align the robot."),
], 22001)

_SCRIPT_ITEMS = [
    ("empty_script", "SCRIPT_EMPTY", "mapping.script.runtimeErrors.empty_script", "The script is empty."),
    ("blocks_after_stop", "SCRIPT_BLOCKS_AFTER_STOP", "mapping.script.runtimeErrors.blocks_after_stop", "A block cannot follow Stop."),
    ("arm_release_required", "SCRIPT_ARM_RELEASE_REQUIRED", "mapping.script.runtimeErrors.arm_release_required", "Arm Engage requires a Release."),
    ("arm_engage_without_release", "SCRIPT_ARM_ENGAGE_WITHOUT_RELEASE", "mapping.script.runtimeErrors.arm_engage_without_release", "Arm joints must be released before Engage again."),
    ("arm_release_without_engage", "SCRIPT_ARM_RELEASE_WITHOUT_ENGAGE", "mapping.script.runtimeErrors.arm_release_without_engage", "Arm Release requires Engage first."),
    ("arm_release_before_motion", "SCRIPT_ARM_RELEASE_BEFORE_MOTION", "mapping.script.runtimeErrors.arm_release_before_motion", "Release the arm before motion."),
    ("invalid_block_params", "SCRIPT_INVALID_BLOCK_PARAMS", "mapping.script.runtimeErrors.invalid_block_params", "A block has invalid parameters."),
    ("invalid_footprint_profile", "SCRIPT_INVALID_FOOTPRINT_PROFILE", "mapping.script.runtimeErrors.invalid_footprint_profile", "The footprint profile is invalid."),
    ("invalid_variable_name", "SCRIPT_INVALID_VARIABLE_NAME", "mapping.script.runtimeErrors.invalid_variable_name", "The variable name is invalid."),
    ("invalid_condition", "SCRIPT_INVALID_CONDITION", "mapping.script.runtimeErrors.invalid_condition", "The condition is invalid."),
    ("invalid_loop_limit", "SCRIPT_INVALID_LOOP_LIMIT", "mapping.script.runtimeErrors.invalid_loop_limit", "The loop limit is invalid."),
    ("loop_limit_exceeded", "SCRIPT_LOOP_LIMIT_EXCEEDED", "mapping.script.runtimeErrors.loop_limit_exceeded", "The loop safety limit was reached."),
    ("script_step_limit", "SCRIPT_STEP_LIMIT", "mapping.script.runtimeErrors.script_step_limit", "The script step limit was reached."),
    ("variable_not_found", "SCRIPT_VARIABLE_NOT_FOUND", "mapping.script.runtimeErrors.variable_not_found", "The variable was not found."),
    ("duplicate_node", "SCRIPT_DUPLICATE_NODE", "mapping.script.runtimeErrors.duplicate_node", "The script contains duplicate block IDs."),
    ("unreachable_node", "SCRIPT_UNREACHABLE_NODE", "mapping.script.runtimeErrors.unreachable_node", "A script block is unreachable."),
    ("graph_cycle", "SCRIPT_GRAPH_CYCLE", "mapping.script.runtimeErrors.graph_cycle", "The script contains an invalid loop."),
    ("unsupported_block", "SCRIPT_UNSUPPORTED_BLOCK", "mapping.script.runtimeErrors.unsupported_block", "The block type is unsupported."),
    ("invalid_edge", "SCRIPT_INVALID_EDGE", "mapping.script.runtimeErrors.invalid_edge", "The script link is invalid."),
    ("no_start", "SCRIPT_START_MISSING", "mapping.script.runtimeErrors.no_start", "The Start block is missing."),
    ("start_not_connected", "SCRIPT_START_NOT_CONNECTED", "mapping.script.runtimeErrors.start_not_connected", "The Start block is not connected."),
    ("missing_node", "SCRIPT_NODE_MISSING", "mapping.script.runtimeErrors.missing_node", "A referenced block is missing."),
    ("invalid_graph", "SCRIPT_GRAPH_INVALID", "mapping.script.runtimeErrors.invalid_graph", "The script graph is invalid."),
    ("already_running", "SCRIPT_ALREADY_RUNNING", "mapping.script.runtimeErrors.already_running", "Another script is running."),
    ("step_exception", "SCRIPT_STEP_EXCEPTION", "mapping.script.runtimeErrors.step_exception", "A script step failed unexpectedly."),
    ("step_failed", "SCRIPT_STEP_FAILED", "mapping.script.runtimeErrors.step_failed", "The script step failed."),
    ("script_exception", "SCRIPT_EXCEPTION", "mapping.script.runtimeErrors.script_exception", "The script failed unexpectedly."),
    ("stopped", "SCRIPT_STOPPED", "mapping.script.runtimeErrors.stopped", "The script was stopped."),
]
_add_range(_SCRIPT_ITEMS, 30001)

_add_range([
    ("gesture_required", "ARM_GESTURE_REQUIRED", "mapping.script.runtimeErrors.gesture_required", "Select a hand gesture."),
    ("gesture_failed", "ARM_GESTURE_FAILED", "mapping.script.runtimeErrors.gesture_failed", "The hand gesture failed."),
    ("gesture_timeout", "ARM_GESTURE_TIMEOUT", "mapping.script.runtimeErrors.gesture_timeout", "The hand gesture timed out."),
    ("arm_engage_failed", "ARM_ENGAGE_FAILED", "mapping.script.runtimeErrors.arm_engage_failed", "Could not engage the arm joints."),
    ("arm_engage_timeout", "ARM_ENGAGE_TIMEOUT", "mapping.script.runtimeErrors.arm_engage_timeout", "Arm Engage timed out."),
    ("arm_release_failed", "ARM_RELEASE_FAILED", "mapping.script.runtimeErrors.arm_release_failed", "Could not release the arm joints."),
    ("arm_release_timeout", "ARM_RELEASE_TIMEOUT", "mapping.script.runtimeErrors.arm_release_timeout", "Arm Release timed out."),
    ("pose_required", "ARM_POSE_REQUIRED", "mapping.script.runtimeErrors.pose_required", "Select a saved pose."),
    ("goto_pose_failed", "ARM_GOTO_POSE_FAILED", "mapping.script.runtimeErrors.goto_pose_failed", "Could not move to the saved pose."),
    ("goto_pose_timeout", "ARM_GOTO_POSE_TIMEOUT", "mapping.script.runtimeErrors.goto_pose_timeout", "Moving to the pose timed out."),
    ("box_ik_failed", "ARM_BOX_IK_FAILED", "mapping.script.runtimeErrors.box_ik_failed", "Could not solve box IK."),
    ("box_ik_timeout", "ARM_BOX_IK_TIMEOUT", "mapping.script.runtimeErrors.box_ik_timeout", "Box IK timed out."),
    ("send_ik_failed", "ARM_SEND_IK_FAILED", "mapping.script.runtimeErrors.send_ik_failed", "Could not send the IK solution."),
    ("invalid_arm_action", "ARM_INVALID_ACTION", "mapping.script.runtimeErrors.invalid_arm_action", "The arm action is invalid."),
], 40001)

_add_range([
    ("hand_preset_required", "HAND_PRESET_REQUIRED", "mapping.script.runtimeErrors.hand_preset_required", "Select a hand preset."),
    ("hand_preset_failed", "HAND_PRESET_FAILED", "mapping.script.runtimeErrors.hand_preset_failed", "The hand preset failed."),
    ("hand_preset_timeout", "HAND_PRESET_TIMEOUT", "mapping.script.runtimeErrors.hand_preset_timeout", "The hand preset timed out."),
    ("inspire_engage_failed", "HAND_INSPIRE_ENGAGE_FAILED", "mapping.script.runtimeErrors.inspire_engage_failed", "Could not engage the Inspire hand."),
    ("inspire_engage_timeout", "HAND_INSPIRE_ENGAGE_TIMEOUT", "mapping.script.runtimeErrors.inspire_engage_timeout", "Inspire Engage timed out."),
    ("inspire_release_failed", "HAND_INSPIRE_RELEASE_FAILED", "mapping.script.runtimeErrors.inspire_release_failed", "Could not release the Inspire hand."),
    ("inspire_release_timeout", "HAND_INSPIRE_RELEASE_TIMEOUT", "mapping.script.runtimeErrors.inspire_release_timeout", "Inspire Release timed out."),
    ("invalid_inspire_action", "HAND_INVALID_INSPIRE_ACTION", "mapping.script.runtimeErrors.invalid_inspire_action", "The Inspire action is invalid."),
], 41001)

_add_range([
    ("camera_failed", "CAMERA_OPERATION_FAILED", "mapping.script.runtimeErrors.camera_failed", "The camera operation failed."),
    ("camera_process_unreachable", "CAMERA_PROCESS_UNAVAILABLE", "mapping.script.runtimeErrors.camera_process_unreachable", "The camera service is unavailable."),
    ("invalid_camera_action", "CAMERA_INVALID_ACTION", "mapping.script.runtimeErrors.invalid_camera_action", "The camera action is invalid."),
    ("camera_control_unsupported", "CAMERA_CONTROL_UNSUPPORTED", "mapping.script.runtimeErrors.camera_control_unsupported", "Camera power control is unavailable."),
], 50001)

_add_range([
    ("invalid_detection_action", "FOUNDATIONPOSE_INVALID_ACTION", "mapping.script.runtimeErrors.invalid_detection_action", "The detection action is invalid."),
    ("detection_failed", "FOUNDATIONPOSE_COMMAND_FAILED", "mapping.script.runtimeErrors.detection_failed", "The detection command failed."),
    ("detection_worker_unavailable", "FOUNDATIONPOSE_UNAVAILABLE", "mapping.script.runtimeErrors.detection_worker_unavailable", "The detection service is unavailable."),
], 51001)

_add_range([
    ("audio_required", "AUDIO_FILE_REQUIRED", "mapping.script.runtimeErrors.audio_required", "Select an audio file."),
    ("audio_failed", "AUDIO_PLAYBACK_FAILED", "mapping.script.runtimeErrors.audio_failed", "Audio playback failed."),
    ("audio_timeout", "AUDIO_TIMEOUT", "mapping.script.runtimeErrors.audio_timeout", "Audio playback timed out."),
    ("invalid_mute_action", "AUDIO_INVALID_MUTE_ACTION", "mapping.script.runtimeErrors.invalid_mute_action", "The audio mute action is invalid."),
    ("invalid_livox_processing_action", "MAPPING_INVALID_PROCESSING_ACTION", "mapping.script.runtimeErrors.invalid_livox_processing_action", "The LiDAR processing action is invalid."),
], 60001)

MESSAGE_CODES = MappingProxyType(_DEFINITIONS)


def get_message_definition(legacy_code: str | None, *, status_code: int = 400) -> dict[str, Any]:
    """Return a copy suitable for an API response; never expose registry mutability."""
    if legacy_code and legacy_code in MESSAGE_CODES:
        return dict(MESSAGE_CODES[legacy_code])
    fallback = "not_found" if status_code == 404 else "conflict" if status_code == 409 else "validation_error" if status_code == 422 else "internal_error" if status_code >= 500 else "request_failed"
    return dict(MESSAGE_CODES[fallback])


def validate_registry() -> None:
    numbers = [item["number"] for item in MESSAGE_CODES.values()]
    codes = [item["code"] for item in MESSAGE_CODES.values()]
    displays = [item["displayCode"] for item in MESSAGE_CODES.values()]
    if len(numbers) != len(set(numbers)) or len(codes) != len(set(codes)) or len(displays) != len(set(displays)):
        raise RuntimeError("message code registry contains duplicate identifiers")


validate_registry()
