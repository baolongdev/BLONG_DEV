import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import extended_vacuum_hand_api, script_api
from drivers import extended_vacuum_hand as vacuum, script_runner


@pytest.fixture
def device(monkeypatch):
    calls = []
    reply = {"state": "OFF", "status": 200, "raw": None, "exception": None}
    real_client = httpx.Client

    def handler(request):
        calls.append(request)
        if reply["exception"]:
            raise reply["exception"]
        if reply["raw"] is not None:
            return httpx.Response(reply["status"], content=reply["raw"])
        return httpx.Response(reply["status"], json={"POWER2": reply["state"]})

    def factory(**kwargs):
        assert kwargs["follow_redirects"] is False
        assert kwargs["trust_env"] is False
        assert 0 < kwargs["timeout"] <= 30
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(vacuum.httpx, "Client", factory)
    monkeypatch.setenv("TASMOTA_HOST", "device.local")
    return vacuum.VacuumHandClient(), calls, reply


def test_status_is_read_only_and_commands_are_explicit(device):
    client, calls, reply = device
    assert client.status() == {"ok": True, "connected": True, "system": "OFF"}
    reply["state"] = "ON"
    assert client.set_system(True)["system"] == "ON"
    reply["state"] = "OFF"
    assert client.set_system(False)["system"] == "OFF"
    assert [r.url.params["cmnd"] for r in calls] == ["Power2", "Power2 1", "Power2 0"]
    assert all(r.url.host == "device.local" for r in calls)


@pytest.mark.parametrize("change,code", [
    ({"raw": b"not json"}, "vacuum_invalid_response"),
    ({"raw": b'{"POWER1":"ON"}'}, "vacuum_invalid_response"),
    ({"state": True}, "vacuum_invalid_response"),
    ({"status": 403}, "vacuum_http_error"),
    ({"status": 302}, "vacuum_http_error"),
    ({"exception": httpx.ReadTimeout("timeout")}, "vacuum_unreachable"),
    ({"exception": httpx.RemoteProtocolError("empty reply")}, "vacuum_unreachable"),
])
def test_failed_api_never_confirms_state(device, change, code):
    client, calls, reply = device
    reply.update(change)
    result = client.set_system(True)
    assert result["ok"] is False
    assert result["connected"] is False
    assert result["system"] == "UNKNOWN"
    assert result["error_code"] == code
    assert len(calls) == 1  # No retries of physical commands.


def test_mismatched_confirmation_is_an_error_with_actual_state(device):
    client, _, _ = device
    result = client.set_system(True)
    assert result["ok"] is False
    assert result["system"] == "OFF"
    assert result["error_code"] == "vacuum_state_mismatch"


def test_recovery_only_reads_state(device):
    client, calls, reply = device
    reply["exception"] = httpx.ConnectError("offline")
    assert not client.status()["connected"]
    reply.update(exception=None, state="ON")
    assert client.status()["system"] == "ON"
    assert [r.url.params["cmnd"] for r in calls] == ["Power2", "Power2"]


def test_off_invalidates_an_older_queued_on(monkeypatch):
    client = vacuum.VacuumHandClient()
    calls = []
    submitted = threading.Event()
    original_order_lock = client._order_lock

    class NotifyOrderLock:
        def __enter__(self):
            original_order_lock.acquire()
        def __exit__(self, *_):
            original_order_lock.release()
            submitted.set()

    client._order_lock = NotifyOrderLock()
    monkeypatch.setattr(client, "_request", lambda enabled: calls.append(enabled) or {"ok": True})
    client._io_lock.acquire()
    with ThreadPoolExecutor(2) as pool:
        on = pool.submit(client.set_system, True)
        assert submitted.wait(1)
        submitted.clear()
        off = pool.submit(client.set_system, False)
        assert submitted.wait(1)
        client._io_lock.release()
        assert on.result(timeout=1)["error_code"] == "vacuum_superseded"
        assert off.result(timeout=1)["ok"]
    assert calls == [False]


def test_active_on_finishes_before_off(monkeypatch):
    client = vacuum.VacuumHandClient()
    entered, release = threading.Event(), threading.Event()
    calls = []

    def request(enabled):
        calls.append(enabled)
        if enabled:
            entered.set()
            assert release.wait(1)
        return {"ok": True}

    monkeypatch.setattr(client, "_request", request)
    with ThreadPoolExecutor(2) as pool:
        on = pool.submit(client.set_system, True)
        assert entered.wait(1)
        off = pool.submit(client.set_system, False)
        release.set()
        assert on.result(timeout=1)["ok"]
        assert off.result(timeout=1)["ok"]
    assert calls == [True, False]


def test_routes_validate_boolean_and_use_shared_client(monkeypatch):
    app = FastAPI()
    app.include_router(extended_vacuum_hand_api.router)
    calls = []
    monkeypatch.setattr(vacuum.client, "set_system", lambda enabled: calls.append(enabled) or {
        "ok": True, "connected": True, "system": "ON" if enabled else "OFF"})
    with TestClient(app) as browser:
        assert browser.post("/api/extended-vacuum-hand/system", json={"enabled": "false"}).status_code == 422
        assert browser.post("/api/extended-vacuum-hand/system", json={"enabled": True}).json()["system"] == "ON"
    assert script_runner._BLOCK_RUNNERS["vacuumSystemOff"]({})["system"] == "OFF"
    assert calls == [True, False]


def test_route_reports_device_failure(monkeypatch):
    app = FastAPI()
    app.include_router(extended_vacuum_hand_api.router)
    monkeypatch.setattr(vacuum.client, "status", lambda: vacuum.client._failure("Tasmota unreachable"))
    with TestClient(app) as browser:
        result = browser.get("/api/extended-vacuum-hand/status")
    assert result.status_code == 502
    assert result.json()["system"] == "UNKNOWN"
    assert result.headers["cache-control"] == "no-store"


def test_saved_blocks_survive_backend_round_trip(monkeypatch, tmp_path):
    monkeypatch.setattr(script_api, "_SCRIPTS_DIR", tmp_path)
    app = FastAPI()
    app.include_router(script_api.router)
    blocks = [{"id": t, "blockType": t, "params": {}} for t in ("vacuumSystemOn", "vacuumSystemOff")]
    with TestClient(app) as browser:
        assert browser.post("/api/script/saved", json={"name": "vacuum", "blocks": blocks}).json()["ok"]
        assert browser.get("/api/script/saved/vacuum").json()["definition"]["blocks"] == blocks
