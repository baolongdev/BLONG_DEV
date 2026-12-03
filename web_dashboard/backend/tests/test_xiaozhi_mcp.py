import asyncio
import json
import websockets

from xiaozhi.mcp.dispatcher import Dispatcher, contains_blocked_content
from xiaozhi.mcp.registry import registry
from xiaozhi import storage
from xiaozhi.connection_manager import ConnectionManager


def test_registry_is_explicit_read_only_and_has_no_control_tools():
    names = set(registry.tools)
    assert names
    assert all(name.startswith(("self.g1.", "self.heineken.")) for name in names)
    assert not any(word in name for name in names for word in ("move", "walk", "reboot", "script", "command", "stop"))


def test_mcp_saved_configuration_is_distinct_from_closed_session(tmp_path, monkeypatch):
    from api import xiaozhi_api

    monkeypatch.setenv("G1_XIAOZHI_DB", str(tmp_path / "saved-mcp.sqlite3"))
    row = storage.save_profile({
        "name": "saved", "device_id": "02:11:22:33:44:55",
        "websocket_url": "", "mcp_enabled": True,
        "mcp_tools": ["self.g1.get_battery_status"],
    })
    monkeypatch.setattr(xiaozhi_api.manager, "status", lambda _id: {
        "state": "DISCONNECTED", "mcp_enabled": True,
        "mcp_tools": ["self.g1.get_battery_status"],
    })

    result = xiaozhi_api.mcp_status(row["id"])

    assert result["enabled"] is True
    assert result["tools"] == ["self.g1.get_battery_status"]
    assert result["connection"] is False
    assert result["active_tools"] == []


def test_tools_list_is_stable_and_paginates():
    first, cursor = registry.list(sorted(registry.tools), "")
    assert first
    assert all("inputSchema" in item for item in first)
    assert cursor == ""  # current allowlist has fewer than one page


def test_dispatcher_preserves_id_and_rejects_unknown_tool():
    dispatcher = Dispatcher()
    result = asyncio.run(dispatcher.handle("profile", {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "self.g1.reboot", "arguments": {}}}, session_id="s", envelope_session_id="s", enabled=list(registry.tools)))
    assert result["id"] == 7
    assert result["error"]["code"] == -32601


def test_dispatcher_blocks_lala_school_media_content():
    assert contains_blocked_content("La La School")
    result = asyncio.run(Dispatcher().handle(
        "profile",
        {"jsonrpc": "2.0", "id": 70, "method": "tools/call",
         "params": {"name": "self.g1.get_battery_status",
                     "arguments": {"query": "lalaschool"}}},
        session_id="s", envelope_session_id="s", enabled=["self.g1.get_battery_status"]))
    assert result["id"] == 70
    assert result["error"]["code"] == -32004


def test_dispatcher_returns_real_adapter_envelope_without_fabricating_values(monkeypatch):
    from drivers import battery
    monkeypatch.setattr(battery, "get_battery", lambda: {
        "connected": False, "age_s": None, "error": "BMS unavailable",
    })
    dispatcher = Dispatcher()
    result = asyncio.run(dispatcher.handle("profile", {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "self.g1.get_battery_status", "arguments": {}}}, session_id="s", envelope_session_id="s", enabled=["self.g1.get_battery_status"]))
    assert result["id"] == 8
    assert result["result"]["isError"] is False
    payload = json.loads(result["result"]["content"][0]["text"])
    assert "available" in payload and "stale" in payload
    if not payload["available"]:
        assert payload["data"] is None


def test_dispatcher_rejects_session_mismatch():
    # The session id belongs to the outer Xiaozhi envelope, not JSON-RPC payload.
    result = asyncio.run(Dispatcher().handle("profile", {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}, session_id="new", envelope_session_id="old", enabled=list(registry.tools)))
    assert result["error"]["code"] == -32003


def test_dispatcher_rejects_malformed_params_without_dropping_request():
    result = asyncio.run(Dispatcher().handle(
        "profile", {"jsonrpc": "2.0", "id": 12, "method": "tools/list", "params": []},
        session_id="s", envelope_session_id="s", enabled=list(registry.tools)))
    assert result["id"] == 12
    assert result["error"]["code"] == -32602


def test_tools_list_last_page_has_no_next_cursor():
    result = asyncio.run(Dispatcher().handle(
        "profile", {"jsonrpc": "2.0", "id": 13, "method": "tools/list",
                    "params": {"cursor": ""}},
        session_id="s", envelope_session_id="s",
        enabled=["self.heineken.search_knowledge"]))
    assert [tool["name"] for tool in result["result"]["tools"]] == [
        "self.heineken.search_knowledge"]
    assert "nextCursor" not in result["result"]


def test_manager_advertises_mcp_only_for_enabled_profile_and_answers_call(tmp_path, monkeypatch):
    monkeypatch.setenv("G1_XIAOZHI_DB", str(tmp_path / "mcp.sqlite3"))
    monkeypatch.setenv("G1_ENV", "development")
    observed = {}

    async def server(ws):
        hello = json.loads(await ws.recv())
        observed["mcp"] = hello["features"]["mcp"]
        await ws.send(json.dumps({"type": "hello", "transport": "websocket", "session_id": "mcp-session", "audio_params": {"format": "opus", "sample_rate": 16000, "channels": 1}}))
        await ws.send(json.dumps({"session_id": "mcp-session", "type": "mcp", "payload": {"jsonrpc": "2.0", "id": 9, "method": "tools/list", "params": {}}}))
        for _ in range(4):
            reply = json.loads(await ws.recv())
            if "payload" in reply:
                observed["reply"] = reply["payload"]
                break

    async def run():
        server_handle = await websockets.serve(server, "127.0.0.1", 8767)
        manager = ConnectionManager()
        async def no_robot_audio(*args, **kwargs):
            return None
        manager._start_robot_input = no_robot_audio
        manager._stop_robot_input = no_robot_audio
        try:
            row = storage.save_profile({"name": "mcp", "device_id": "02:11:22:33:44:55", "websocket_url": "ws://127.0.0.1:8767", "auto_reconnect": False, "mcp_enabled": True, "mcp_tools": ["self.g1.get_battery_status"]})
            await manager.connect(row["id"])
            for _ in range(30):
                if observed.get("reply"):
                    break
                await asyncio.sleep(0.05)
            assert observed["mcp"] is True
            assert observed["reply"]["id"] == 9
            assert observed["reply"]["result"]["tools"][0]["name"] == "self.g1.get_battery_status"
        finally:
            await manager.shutdown()
            server_handle.close()
            await server_handle.wait_closed()

    asyncio.run(run())


def test_connection_does_not_advertise_mcp_when_enabled_allowlist_is_empty(tmp_path, monkeypatch):
    monkeypatch.setenv("G1_XIAOZHI_DB", str(tmp_path / "mcp-empty.sqlite3"))
    monkeypatch.setenv("G1_ENV", "development")
    observed = {}

    async def server(ws):
        hello = json.loads(await ws.recv())
        observed["mcp"] = hello["features"]["mcp"]
        await ws.send(json.dumps({"type": "hello", "transport": "websocket", "session_id": "empty-session"}))
        await asyncio.sleep(0.05)

    async def run():
        server_handle = await websockets.serve(server, "127.0.0.1", 8769)
        manager = ConnectionManager()
        async def no_robot_audio(*args, **kwargs):
            return None
        manager._start_robot_input = no_robot_audio
        manager._stop_robot_input = no_robot_audio
        try:
            row = storage.save_profile({"name": "mcp-empty", "device_id": "02:11:22:33:44:55", "websocket_url": "ws://127.0.0.1:8769", "auto_reconnect": False, "mcp_enabled": True, "mcp_tools": []})
            await manager.connect(row["id"])
            for _ in range(30):
                if "mcp" in observed:
                    break
                await asyncio.sleep(0.02)
            assert observed["mcp"] is False
        finally:
            await manager.shutdown()
            server_handle.close()
            await server_handle.wait_closed()

    asyncio.run(run())


def test_mcp_discovery_burst_keeps_session_alive_and_replies_to_each_id(tmp_path, monkeypatch):
    monkeypatch.setenv("G1_XIAOZHI_DB", str(tmp_path / "mcp-burst.sqlite3"))
    monkeypatch.setenv("G1_ENV", "development")
    monkeypatch.setenv("G1_XIAOZHI_WAKE_WORD_MODE", "0")
    manager = ConnectionManager()
    done = asyncio.Event()
    observed = {}

    async def no_robot_audio(*args, **kwargs):
        return None

    manager._start_robot_input = no_robot_audio
    manager._stop_robot_input = no_robot_audio

    async def server(ws):
        await ws.recv()
        await ws.send(json.dumps({"type": "hello", "transport": "websocket",
                                  "session_id": "burst-session"}))
        for index in range(40):
            await ws.send(json.dumps({"session_id": "burst-session", "type": "mcp",
                                      "payload": {"jsonrpc": "2.0", "id": index,
                                                  "method": "tools/list", "params": {}}}))
        replies = [json.loads(await asyncio.wait_for(ws.recv(), timeout=5))["payload"]
                   for _ in range(40)]
        observed["ids"] = {reply["id"] for reply in replies}
        observed["all_answered"] = all("result" in reply or "error" in reply for reply in replies)
        done.set()
        await ws.wait_closed()

    async def run():
        server_handle = await websockets.serve(server, "127.0.0.1", 0)
        port = server_handle.sockets[0].getsockname()[1]
        row = storage.save_profile({"name": "burst", "device_id": "02:11:22:33:44:55",
                                    "websocket_url": f"ws://127.0.0.1:{port}",
                                    "auto_reconnect": False, "mcp_enabled": True,
                                    "mcp_tools": ["self.g1.get_battery_status"]})
        try:
            await manager.connect(row["id"])
            await asyncio.wait_for(done.wait(), timeout=6)
            assert manager.status(row["id"])["state"] == "READY"
            assert manager.status(row["id"])["audio"]["mcp_list_requests"] == 40
            assert not any(event["type"] == "mcp_error" for event in manager.events(row["id"]))
        finally:
            await manager.shutdown()
            server_handle.close()
            await server_handle.wait_closed()

    asyncio.run(run())
    assert observed["ids"] == set(range(40))
    assert observed["all_answered"] is True
