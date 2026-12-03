import asyncio
from uuid import UUID

import pytest
from websockets.exceptions import ConnectionClosedError
from websockets.frames import Close

from xiaozhi import activation, identity, one_click, provisioning, storage, verification
from xiaozhi.connection_manager import ConnectionManager, _is_normal_session_close


def _profile(tmp_path, monkeypatch, **extra):
    monkeypatch.setenv("G1_XIAOZHI_DB", str(tmp_path / "phase3.sqlite3"))
    monkeypatch.setenv("G1_ENV", "development")
    monkeypatch.setenv("G1_XIAOZHI_SECRET_KEY", "phase3-test-secret")
    monkeypatch.setenv("G1_XIAOZHI_DEVICE_ID", "3c:6d:66:1f:79:6a")
    monkeypatch.setattr(identity, "get_device_id", lambda: "3c:6d:66:1f:79:6a")
    data = {"name": "phase3", "device_id": "02:11:22:33:44:55", "websocket_url": "ws://127.0.0.1:8765", "mode": "ota", "ota_url": "http://127.0.0.1:8766"}
    data.update(extra)
    return storage.save_profile(data)


def test_ssrf_blocks_private_destination_in_production(monkeypatch):
    monkeypatch.setenv("G1_ENV", "production")
    monkeypatch.delenv("G1_XIAOZHI_ALLOW_PRIVATE_URLS", raising=False)
    with pytest.raises(provisioning.ProvisioningError) as error:
        provisioning.validate_outbound_url("http://127.0.0.1:8766")
    assert error.value.code == "PRIVATE_URL_BLOCKED"


def test_ota_response_preserves_identity_and_marks_hardware_challenge(tmp_path, monkeypatch):
    row = _profile(tmp_path, monkeypatch)

    class Response:
        status_code = 200

        def json(self):
            return {
                "websocket": {"url": "ws://127.0.0.1:9000", "token": "server-token"},
                "activation": {"code": "ABCD", "message": "activate this device", "challenge": "efuse-challenge", "timeout_ms": 60000},
                "firmware": {"version": "ignored-no-update"},
            }

    class Client:
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def post(self, url, **kwargs):
            assert kwargs["headers"]["Device-Id"] == "3c:6d:66:1f:79:6a"
            assert kwargs["headers"]["Activation-Version"] == "1"
            assert kwargs["headers"]["Accept-Language"] == "en-US"
            assert kwargs["json"]["version"] == 2
            assert kwargs["json"]["mac_address"] == "3c:6d:66:1f:79:6a"
            assert kwargs["json"]["uuid"] == row["client_id"]
            assert kwargs["json"]["chip_model_name"] == "virtual-device"
            assert kwargs["json"]["board"]["mac"] == "3c:6d:66:1f:79:6a"
            assert "flash_size" not in kwargs["json"]
            assert "chip_info" not in kwargs["json"]
            assert kwargs["headers"]["Client-Id"] == row["client_id"]
            return Response()

    monkeypatch.setattr(provisioning.httpx, "AsyncClient", lambda **kwargs: Client())
    result = asyncio.run(provisioning.provision(row["id"]))
    updated = storage.get_profile(row["id"])
    assert result["provisioning"]["activation_status"] == "UNSUPPORTED_HARDWARE_ACTIVATION"
    assert updated["device_id"] == "3c:6d:66:1f:79:6a"
    assert updated["client_id"] == row["client_id"]
    assert storage.token_for(updated) == "server-token"


def test_mqtt_only_response_is_explicitly_unsupported(tmp_path, monkeypatch):
    row = _profile(tmp_path, monkeypatch)

    class Response:
        status_code = 200
        def json(self): return {"mqtt": {"endpoint": "mqtt://example"}}

    class Client:
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def post(self, *args, **kwargs): return Response()

    monkeypatch.setattr(provisioning.httpx, "AsyncClient", lambda **kwargs: Client())
    result = asyncio.run(provisioning.provision(row["id"]))
    assert result["provisioning"]["activation_status"] == "UNSUPPORTED_TRANSPORT"


def test_ota_activation_message_without_code_is_not_silently_treated_as_not_required(tmp_path, monkeypatch):
    row = _profile(tmp_path, monkeypatch)

    class Response:
        status_code = 200
        def json(self):
            return {"websocket": {"url": "ws://127.0.0.1:9000"},
                    "activation": {"message": "Complete device activation"}}

    class Client:
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def post(self, *args, **kwargs): return Response()

    monkeypatch.setattr(provisioning.httpx, "AsyncClient", lambda **kwargs: Client())
    result = asyncio.run(provisioning.provision(row["id"]))
    assert result["provisioning"]["activation_status"] == "WAITING_FOR_USER"
    assert activation.status(row["id"])["status"] == "WAITING_FOR_USER"


def test_malformed_ota_websocket_response_does_not_leave_provisioning_stuck(tmp_path, monkeypatch):
    row = _profile(tmp_path, monkeypatch)

    class Response:
        status_code = 200
        def json(self): return {"websocket": {"url": 123}, "activation": {}}

    class Client:
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def post(self, *args, **kwargs): return Response()

    monkeypatch.setattr(provisioning.httpx, "AsyncClient", lambda **kwargs: Client())
    with pytest.raises(provisioning.ProvisioningError) as error:
        asyncio.run(provisioning.provision(row["id"]))
    assert error.value.code == "INVALID_RESPONSE"
    saved = storage.get_profile(row["id"])
    assert saved["activation_status"] == "PROVISIONING_FAILED"
    assert saved["last_provision_error"] == "invalid WebSocket URL"


def test_activation_without_server_evidence_is_not_reported_as_confirmed(tmp_path, monkeypatch):
    row = _profile(tmp_path, monkeypatch, mode="manual")
    storage.update_provisioning(row["id"], activation_status="ACTIVATED")
    assert activation.status(row["id"])["status"] == "NOT_CONFIGURED"


def test_changing_device_identity_clears_old_activation_and_preserves_token(tmp_path, monkeypatch):
    row = _profile(tmp_path, monkeypatch, token="stored-token")
    storage.update_provisioning(
        row["id"], activation_status="WAITING_FOR_USER", activation_code="123456",
        activation_message="old identity", activation_challenge="old-challenge",
        activation_timeout_ms=30000, firmware_version="old-firmware",
    )

    updated = storage.save_profile({"device_id": "02:00:00:00:20:26"}, row["id"])

    assert updated["device_id"] == "02:00:00:00:20:26"
    assert updated["activation_status"] == "NOT_CONFIGURED"
    assert updated["activation_code"] is None
    assert updated["activation_message"] is None
    assert updated["activation_challenge"] is None
    assert updated["activation_timeout_ms"] is None
    assert updated["firmware_version"] is None
    assert storage.token_for(updated) == "stored-token"


def test_one_click_provisions_once_and_reuses_cached_ota_result(tmp_path, monkeypatch):
    row = _profile(tmp_path, monkeypatch)
    calls = []

    async def fake_provision(profile_id):
        calls.append(profile_id)
        storage.update_provisioning(
            profile_id, activation_status="NOT_REQUIRED", websocket_url="ws://127.0.0.1:8765",
            firmware_version="3",
        )
        return {"ok": True}

    async def fake_verify(profile_id, *, provision=True):
        assert provision is False
        return {"ok": True, "status": "READY", "connection": {"state": "READY"}}

    monkeypatch.setattr(one_click.provisioning, "provision", fake_provision)
    monkeypatch.setattr(one_click.verification, "verify", fake_verify)
    monkeypatch.setattr(one_click.manager, "status", lambda _profile_id: {"state": "DISCONNECTED"})

    first = asyncio.run(one_click.connect(row["id"]))
    second = asyncio.run(one_click.connect(row["id"]))

    assert first["ok"] and second["ok"]
    assert len(calls) == 1


def test_wake_triggered_connect_keeps_wake_mode_and_skips_greeting(tmp_path, monkeypatch):
    row = _profile(tmp_path, monkeypatch)
    row = storage.save_profile({"device_id": "3c:6d:66:1f:79:6a"}, row["id"])
    storage.update_provisioning(row["id"], activation_status="NOT_REQUIRED")
    greeting_calls = []
    verify_calls = []

    async def fake_verify(profile_id, *, provision=True, wake_word_mode=None):
        verify_calls.append((profile_id, provision, wake_word_mode))
        return {"ok": True, "status": "READY", "connection": {"state": "READY"}}

    async def fake_greeting(profile_id):
        greeting_calls.append(profile_id)

    monkeypatch.setattr(one_click.verification, "verify", fake_verify)
    monkeypatch.setattr(one_click, "send_greeting", fake_greeting)
    monkeypatch.setattr(one_click.manager, "status", lambda _profile_id: {"state": "DISCONNECTED"})

    result = asyncio.run(one_click.connect(row["id"], wake_triggered=True))

    assert result["ok"] is True
    assert verify_calls == [(UUID(row["id"]), False, True)]
    assert greeting_calls == []


def test_normal_session_close_rearms_alex_but_preserves_followup():
    connection_manager = ConnectionManager()
    state = {
        "wake_word_mode_configured": True,
        "wake_word_mode": False,
        "awaiting_wake_word": False,
        "wake_command_active": True,
        "wake_command_transcript_seen": True,
        "followup_pending": False,
        "status": {"wake_word_mode": False},
    }

    assert connection_manager._restore_wake_standby_after_close("profile", state) is True
    assert state["wake_word_mode"] is True
    assert state["awaiting_wake_word"] is True
    assert state["wake_command_active"] is False

    state["followup_pending"] = True
    state["awaiting_wake_word"] = False
    assert connection_manager._restore_wake_standby_after_close("profile", state) is False
    assert state["awaiting_wake_word"] is False


def test_websocket_received_1005_is_classified_as_normal_session_close():
    close = ConnectionClosedError(Close(1005, ""), Close(1005, ""), True)

    assert "received 1005" in str(close)
    assert _is_normal_session_close(close) is True
    assert _is_normal_session_close(RuntimeError("received 1011 (internal error)")) is False


def test_one_click_keeps_pending_activation_code_and_does_not_reprovision(tmp_path, monkeypatch):
    row = _profile(tmp_path, monkeypatch)
    row = storage.save_profile({"device_id": "3c:6d:66:1f:79:6a"}, row["id"])
    storage.update_provisioning(row["id"], activation_status="WAITING_FOR_USER",
                                activation_code="123456", activation_message="Open xiaozhi.me")
    provision_calls = []

    async def unexpected_provision(profile_id):
        provision_calls.append(profile_id)
        raise AssertionError("pending activation must not rotate its code on Connect")

    monkeypatch.setattr(one_click.provisioning, "provision", unexpected_provision)
    monkeypatch.setattr(one_click.manager, "status", lambda _profile_id: {"state": "DISCONNECTED"})

    result = asyncio.run(one_click.connect(row["id"]))

    assert result["workflow"] == "activation_required"
    assert result["activation"]["status"] == "WAITING_FOR_USER"
    assert result["activation"]["code"] == "123456"
    assert provision_calls == []


def test_one_click_refreshes_ota_token_after_secret_key_change(tmp_path, monkeypatch):
    row = _profile(tmp_path, monkeypatch, token="old-server-token")
    row = storage.save_profile({"device_id": "3c:6d:66:1f:79:6a"}, row["id"])
    storage.update_provisioning(row["id"], activation_status="NOT_REQUIRED")
    monkeypatch.setenv("G1_XIAOZHI_SECRET_KEY", "new-server-key")
    calls = []

    async def fake_provision(profile_id):
        calls.append(profile_id)
        saved = storage.get_profile(profile_id)
        storage.save_profile({"device_id": saved["device_id"],
                              "token": "new-server-token"}, profile_id)
        storage.update_provisioning(profile_id, activation_status="NOT_REQUIRED")
        return {"ok": True}

    async def fake_verify(profile_id, *, provision=True):
        assert provision is False
        assert storage.token_for(storage.get_profile(profile_id)) == "new-server-token"
        return {"ok": True, "status": "READY", "connection": {"state": "READY"}}

    monkeypatch.setattr(one_click.provisioning, "provision", fake_provision)
    monkeypatch.setattr(one_click.verification, "verify", fake_verify)
    monkeypatch.setattr(one_click.manager, "status", lambda _profile_id: {"state": "DISCONNECTED"})

    result = asyncio.run(one_click.connect(row["id"]))

    assert result["status"] == "READY"
    assert len(calls) == 1
    assert storage.get_profile(row["id"])["client_id"] == row["client_id"]


def test_verification_does_not_connect_while_activation_is_pending(tmp_path, monkeypatch):
    row = _profile(tmp_path, monkeypatch)
    storage.update_provisioning(row["id"], activation_status="WAITING_FOR_USER",
                                activation_code="123456")
    connect_calls = []

    async def unexpected_connect(_profile_id):
        connect_calls.append(_profile_id)
        raise AssertionError("handshake must wait for activation")

    monkeypatch.setattr(verification.manager, "connect", unexpected_connect)

    result = asyncio.run(verification.verify(row["id"], provision=False))

    assert result["ok"] is False
    assert result["status"] == "WAITING_FOR_USER"
    assert connect_calls == []


def test_stale_unsupported_status_without_challenge_is_not_reported_as_hardware_block(tmp_path, monkeypatch):
    row = _profile(tmp_path, monkeypatch)
    storage.update_provisioning(row["id"], activation_status="UNSUPPORTED_HARDWARE_ACTIVATION",
                                activation_code=None, activation_challenge=None)
    assert activation.status(row["id"])["status"] == "NOT_CONFIGURED"


def test_real_hardware_challenge_explains_virtual_device_limit(tmp_path, monkeypatch):
    row = _profile(tmp_path, monkeypatch)
    storage.update_provisioning(row["id"], activation_status="UNSUPPORTED_HARDWARE_ACTIVATION",
                                activation_challenge="challenge")
    status = activation.status(row["id"])
    assert status["status"] == "UNSUPPORTED_HARDWARE_ACTIVATION"
    assert "eFuse" in status["explanation"]


def test_changing_ota_host_invalidates_old_endpoint_credentials_and_activation(tmp_path, monkeypatch):
    row = _profile(tmp_path, monkeypatch, token="old-server-token")
    storage.update_provisioning(row["id"], activation_status="WAITING_FOR_USER",
                                activation_code="old-code", activation_challenge="old-challenge",
                                firmware_version="old")

    updated = storage.save_profile({"device_id": row["device_id"], "ota_url": "https://new.example/ota/"}, row["id"])

    assert updated["ota_url"] == "https://new.example/ota/"
    assert updated["websocket_url"] == ""
    assert updated["token_ciphertext"] is None
    assert updated["activation_status"] == "NOT_CONFIGURED"
    assert updated["activation_code"] is None
    assert updated["activation_challenge"] is None
