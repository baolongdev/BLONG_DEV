import pytest

from api.errors import build_error_response, normalize_error_payload
from api.message_codes import MESSAGE_CODES, validate_registry


def test_normalize_legacy_failure_keeps_error_and_adds_contract():
    result = normalize_error_payload({"ok": False, "error": "costmap unavailable"})
    assert result["ok"] is False
    assert result["error"] == "costmap unavailable"
    assert result["error_code"] == "nav2_costmap_unavailable"
    assert result["message"] == "costmap unavailable"
    assert result["error_info"]["displayCode"] == "E21002"


def test_normalize_preserves_specific_driver_code():
    result = normalize_error_payload({"ok": False, "error_code": "arm_release_failed", "error": "failed"})
    assert result["error_code"] == "arm_release_failed"
    assert result["message"] == "failed"


def test_normalize_http_status_codes():
    result = normalize_error_payload({"detail": "missing"}, 404)
    assert result["error_code"] == "not_found"
    assert result["message"] == "missing"
    assert result["error"] == "missing"


def test_registry_identifiers_are_unique_and_well_formed():
    validate_registry()
    assert MESSAGE_CODES
    for definition in MESSAGE_CODES.values():
        assert definition["displayCode"][0] in {"E", "W", "I", "S"}
        assert definition["number"] > 0
        assert definition["code"]
        assert definition["messageKey"]


def test_normalized_payload_contains_structured_metadata_and_legacy_fields():
    result = normalize_error_payload({"ok": False, "error_code": "motion_timeout", "error": "timed out"})
    assert result["error"] == "timed out"  # legacy clients
    assert result["error_info"]["code"] == "LOCOMOTION_MOTION_TIMEOUT"
    assert result["error_info"]["displayCode"] == "E20003"
    assert result["error_number"] == 20003


def test_registry_supports_explicit_warning_info_success_types():
    assert MESSAGE_CODES["battery_low"]["displayCode"] == "W10500"
    assert MESSAGE_CODES["processing"]["displayCode"] == "I10700"
    assert MESSAGE_CODES["command_completed"]["displayCode"] == "S10800"


def test_error_builder_rejects_non_error_codes():
    response = build_error_response("motion_timeout")
    assert response["ok"] is False
    assert response["error_info"]["code"] == "LOCOMOTION_MOTION_TIMEOUT"
    with pytest.raises(ValueError):
        build_error_response("command_completed")
