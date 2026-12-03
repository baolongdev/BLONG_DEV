import asyncio
import json
import os
import struct

import pytest
import websockets

from xiaozhi import storage
from xiaozhi.connection_manager import (
    ConnectionManager,
    SPEAKER_BATCH_FRAMES,
    require_wake_word_for_tts,
    should_suppress_tts,
    wake_word_in_text,
)
from xiaozhi.speech_filter import hallucination_match, is_hallucinated_stt
from xiaozhi import identity
from xiaozhi.identity import generate_device_id, normalize_device_id
from xiaozhi import one_click, storage
from xiaozhi.protocol import CLIENT_HELLO, authorization_header, negotiated_audio_params, valid_server_hello
from xiaozhi.audio import OpusEncoder


def test_real_device_mac_is_unicast_and_stable(tmp_path, monkeypatch):
    monkeypatch.setenv("G1_XIAOZHI_DB", str(tmp_path / "xiaozhi.sqlite3"))
    assert normalize_device_id("02-11-22-33-44-55") == "02:11:22:33:44:55"
    assert normalize_device_id("3c:6d:66:1f:79:6a") == "3c:6d:66:1f:79:6a"
    monkeypatch.setattr(identity, "get_device_id", lambda: "3c:6d:66:1f:79:6a")
    generated = generate_device_id()
    assert normalize_device_id(generated) == generated
    assert generated == "3c:6d:66:1f:79:6a"
    row = storage.save_profile({
        "name": "test", "device_id": generated, "websocket_url": "ws://127.0.0.1:8765",
        "token": None, "auto_reconnect": False,
    })
    assert row["client_id"]
    loaded = storage.get_profile(row["id"])
    assert loaded["device_id"] == generated
    assert loaded["client_id"] == row["client_id"]


def test_device_mac_reads_configured_interface_from_sysfs(tmp_path):
    address = tmp_path / "class" / "net" / "eth1" / "address"
    address.parent.mkdir(parents=True)
    address.write_text("3C:6D:66:1F:79:6A\n", encoding="ascii")
    assert identity.get_device_id("eth1", sysfs_root=tmp_path / "class" / "net") == "3c:6d:66:1f:79:6a"


def test_pinned_device_id_overrides_usb_wifi_mac_and_stays_stable(tmp_path, monkeypatch):
    monkeypatch.setenv("G1_XIAOZHI_DB", str(tmp_path / "pinned-id.sqlite3"))
    monkeypatch.setenv("G1_XIAOZHI_DEVICE_INTERFACE", "wlan0")
    monkeypatch.setenv("G1_XIAOZHI_DEVICE_ID", "02:00:00:00:20:26")
    row = storage.save_profile({
        "name": "pinned", "device_id": "3c:6d:66:1f:79:6a",
        "websocket_url": "ws://127.0.0.1:8765", "auto_reconnect": False,
    })
    updated = identity.synchronize_profile_device_id(row["id"], row)
    assert identity.device_interface() == "wlan0"
    assert identity.device_id_source() == "configured_override"
    assert identity.get_device_id() == "02:00:00:00:20:26"
    assert updated["device_id"] == "02:00:00:00:20:26"


def test_saved_virtual_device_id_is_not_replaced_by_nic_without_override(tmp_path, monkeypatch):
    monkeypatch.setenv("G1_XIAOZHI_DB", str(tmp_path / "stable-profile-id.sqlite3"))
    monkeypatch.delenv("G1_XIAOZHI_DEVICE_ID", raising=False)
    monkeypatch.setattr(identity, "get_device_id", lambda: "3c:6d:66:1f:79:6a")
    row = storage.save_profile({
        "name": "stable", "device_id": "02:00:00:00:20:26",
        "websocket_url": "ws://127.0.0.1:8765", "auto_reconnect": False,
    })
    unchanged = identity.synchronize_profile_device_id(row["id"], row)
    assert unchanged["device_id"] == "02:00:00:00:20:26"
    assert storage.get_profile(row["id"])["device_id"] == "02:00:00:00:20:26"


def test_one_click_creates_stable_profile_and_reports_setup(monkeypatch, tmp_path):
    monkeypatch.setenv("G1_XIAOZHI_DB", str(tmp_path / "one-click.sqlite3"))
    monkeypatch.setenv("G1_ENV", "development")
    monkeypatch.setattr(identity, "get_device_id", lambda: "3c:6d:66:1f:79:6a")
    monkeypatch.setattr(one_click, "DEFAULT_OTA_URL", "")
    result = __import__("asyncio").run(one_click.connect())
    assert result["setup_required"] is True
    profile = result["profile"]
    assert profile["name"] == "Unitree G1 Xiaozhi"
    assert profile["device_id"] == "3c:6d:66:1f:79:6a"
    saved = storage.list_profiles()[0]
    assert saved["id"] == profile["id"]
    again = __import__("asyncio").run(one_click.connect())
    assert again["profile"]["id"] == profile["id"]
    assert again["profile"]["device_id"] == profile["device_id"]


def test_protocol_hello_shape():
    assert CLIENT_HELLO["type"] == "hello"
    assert CLIENT_HELLO["audio_params"]["format"] == "opus"
    assert valid_server_hello({"type": "hello", "transport": "websocket"})
    assert not valid_server_hello({"type": "hello", "transport": "mqtt"})


def test_authorization_header_matches_xiaozhi_bearer_contract():
    assert authorization_header("secret-token") == "Bearer secret-token"
    assert authorization_header("Bearer secret-token") == "Bearer secret-token"
    assert authorization_header("") is None
    with pytest.raises(ValueError):
        authorization_header("secret\ntoken")


def test_server_audio_negotiation_rejects_formats_the_robot_cannot_play():
    assert negotiated_audio_params({"audio_params": {"format": "opus", "sample_rate": 24000,
                                                       "channels": 1, "frame_duration": 60}}) == {
        "format": "opus", "sample_rate": 24000, "channels": 1, "frame_duration": 60}
    assert negotiated_audio_params({})["sample_rate"] == 24000
    for audio_params in (
        {"format": "pcm", "sample_rate": 24000, "channels": 1},
        {"format": "opus", "sample_rate": 22050, "channels": 1},
        {"format": "opus", "sample_rate": 24000, "channels": 2},
    ):
        with pytest.raises(ValueError):
            negotiated_audio_params({"audio_params": audio_params})


def test_wake_word_matching():
    assert wake_word_in_text("Alex hãy kiểm tra robot")
    assert wake_word_in_text("ALEX, nghe tôi", "alex")
    assert not wake_word_in_text("Hãy subscribe cho kênh La La School", "Alex")


def test_manual_session_does_not_mute_tts_when_asr_omits_wake_word(monkeypatch):
    monkeypatch.delenv("G1_XIAOZHI_REQUIRE_WAKE_WORD", raising=False)
    assert require_wake_word_for_tts() is False
    assert should_suppress_tts(
        hallucination_blocked=False, require_wake_word=require_wake_word_for_tts(),
        wake_word_detected=False,
    ) is False


def test_optional_wake_word_gate_and_hallucination_gate(monkeypatch):
    monkeypatch.setenv("G1_XIAOZHI_REQUIRE_WAKE_WORD", "1")
    assert require_wake_word_for_tts() is True
    assert should_suppress_tts(
        hallucination_blocked=False, require_wake_word=True, wake_word_detected=False,
    ) is True


def test_robot_speaker_batches_in_order_and_flushes_final_partial(monkeypatch):
    from xiaozhi import connection_manager as module

    observed = []
    monkeypatch.setattr(module.robot_audio, "xiaozhi_playback_frame",
                        lambda pcm, rate: observed.append((pcm, rate)) or {"ok": True, "bytes": len(pcm)})

    async def run_sync_in_test(fn, *args, **kwargs):
        return fn(*args, **kwargs)

    monkeypatch.setattr(module.asyncio, "to_thread", run_sync_in_test)

    async def run():
        manager = ConnectionManager()
        queue = asyncio.Queue(maxsize=16)
        state = {"downlink_play_queue": queue, "metrics": {
            "audio_errors": 0, "robot_audio_frames_accepted": 0,
            "robot_audio_bytes_accepted": 0, "robot_audio_frames_failed": 0,
            "robot_audio_last_error": None,
        }}
        worker = asyncio.create_task(manager._downlink_playback_loop("p", state))
        for index in range(SPEAKER_BATCH_FRAMES + 1):
            await queue.put((bytes([index, index]), 24000, 12))
        await queue.put(None)
        await queue.join()
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        expected_full = b"".join(bytes([index, index]) for index in range(SPEAKER_BATCH_FRAMES))
        expected_partial = bytes([SPEAKER_BATCH_FRAMES, SPEAKER_BATCH_FRAMES])
        assert observed == [(expected_full, 24000), (expected_partial, 24000)]
        assert state["metrics"]["robot_audio_frames_accepted"] == SPEAKER_BATCH_FRAMES + 1

    asyncio.run(run())


def test_speaker_failure_remains_visible_after_audio_recovers(monkeypatch):
    from xiaozhi import connection_manager as module

    outcomes = iter([
        {"ok": False, "error": "robot PlayStream code=3104"},
        {"ok": True, "bytes": 2},
    ])
    monkeypatch.setattr(module.robot_audio, "xiaozhi_playback_frame",
                        lambda _pcm, _rate: next(outcomes))

    async def inline_to_thread(function, *args, **kwargs):
        return function(*args, **kwargs)

    monkeypatch.setattr(module.asyncio, "to_thread", inline_to_thread)

    async def run():
        manager = ConnectionManager()
        queue = asyncio.Queue(maxsize=4)
        state = {"downlink_play_queue": queue, "metrics": {
            "audio_errors": 0, "robot_audio_frames_accepted": 0,
            "robot_audio_bytes_accepted": 0, "robot_audio_frames_failed": 0,
            "robot_audio_last_error": None, "robot_audio_last_error_at": None,
        }}
        worker = asyncio.create_task(manager._downlink_playback_loop("p", state))
        await queue.put((b"\x01\x00", 24000, 2))
        for _ in range(100):
            if state["metrics"]["robot_audio_frames_failed"]:
                break
            await asyncio.sleep(0.01)
        assert state["metrics"]["robot_audio_frames_failed"] == 1

        await queue.put((b"\x02\x00", 24000, 2))
        await queue.put(None)
        await queue.join()
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)

        assert state["metrics"]["robot_audio_frames_accepted"] == 1
        assert state["metrics"]["robot_audio_last_error"] == "robot PlayStream code=3104"
        assert state["metrics"]["robot_audio_last_error_at"]
        assert any(event["type"] == "robot_audio_error" for event in manager.events("p"))

    asyncio.run(run())


@pytest.mark.parametrize("response_code", [0, 3104])
def test_xiaozhi_speaker_rpc_uses_longer_deadline_without_resending_on_timeout(
        monkeypatch, response_code):
    from drivers import audio as robot_audio

    class FakeClient:
        def __init__(self):
            self.timeouts = []
            self.writes = []

        def SetTimeout(self, seconds):
            self.timeouts.append(seconds)

        def PlayStop(self, _app_name):
            return 0

        def PlayStream(self, _app_name, _stream_id, pcm):
            self.writes.append(pcm)
            return response_code, None

    client = FakeClient()
    monkeypatch.setattr(robot_audio, "_client", client)
    monkeypatch.setattr(robot_audio, "_xiaozhi_stream_id", None)
    monkeypatch.setattr(robot_audio, "_xiaozhi_rate_state", None)
    monkeypatch.setattr(robot_audio, "get_play_state", lambda: {"playing": False})

    result = robot_audio.xiaozhi_playback_frame(b"\x01\x00" * 960, 16000)

    assert result["ok"] is (response_code == 0)
    assert client.timeouts == [robot_audio.XIAOZHI_PLAY_RPC_TIMEOUT_S,
                               robot_audio.RPC_TIMEOUT_S]
    assert len(client.writes) == 1


def test_speaker_backlog_recovery_discards_only_queued_frames_and_keeps_flush_marker():
    manager = ConnectionManager()
    queue = asyncio.Queue(maxsize=8)
    state = {"downlink_play_queue": queue, "metrics": {"speaker_queue_depth": 0}}
    for index in range(3):
        queue.put_nowait((bytes([index, index]), 24000, 2))
    queue.put_nowait(None)

    dropped = manager._discard_queued_speaker_frames(state)

    assert dropped == 3
    assert queue.qsize() == 1
    assert queue.get_nowait() is None
    queue.task_done()
    assert queue.empty()
    assert state["metrics"]["speaker_queue_depth"] == 1


def test_robot_speaker_flushes_short_partial_batch_without_waiting_for_tts_stop(monkeypatch):
    from xiaozhi import connection_manager as module

    observed = []
    flushed = asyncio.Event()

    def play(pcm, rate):
        observed.append((pcm, rate))
        flushed.set()
        return {"ok": True, "bytes": len(pcm)}

    monkeypatch.setattr(module.robot_audio, "xiaozhi_playback_frame", play)

    async def run_sync_in_test(fn, *args, **kwargs):
        return fn(*args, **kwargs)

    monkeypatch.setattr(module.asyncio, "to_thread", run_sync_in_test)

    async def run():
        manager = ConnectionManager()
        queue = asyncio.Queue(maxsize=16)
        state = {"downlink_play_queue": queue, "metrics": {"audio_errors": 0}}
        worker = asyncio.create_task(manager._downlink_playback_loop("p", state))
        await queue.put((b"\x01\x00", 24000, 12))
        # A sentence boundary may leave fewer than a full batch. It must still
        # reach the speaker promptly even when no next TTS frame arrives yet.
        await asyncio.wait_for(flushed.wait(), timeout=0.5)
        assert observed == [(b"\x01\x00", 24000)]
        await manager._drain_downlink_playback("p", state, 0.5)
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)

    asyncio.run(run())


def test_robot_input_loop_starts_after_stale_multicast_frames(monkeypatch):
    from xiaozhi import connection_manager as module

    observed_sequences = []
    monkeypatch.setattr(module.robot_audio, "latest_mic_frame_sequence", lambda: 73)
    monkeypatch.setattr(
        module.robot_audio, "wait_mic_frame",
        lambda after_seq, timeout: observed_sequences.append(after_seq) or None,
    )

    async def inline_to_thread(fn, *args, **kwargs):
        result = fn(*args, **kwargs)
        await asyncio.sleep(0)
        return result

    monkeypatch.setattr(module.asyncio, "to_thread", inline_to_thread)

    async def run():
        manager = ConnectionManager()
        task = asyncio.create_task(manager._robot_input_loop("p", {}, object(), object()))
        for _ in range(10):
            if observed_sequences:
                break
            await asyncio.sleep(0)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        assert observed_sequences
        assert observed_sequences[0] == 73

    asyncio.run(run())


def test_tts_stop_keeps_audio_status_listening_when_mic_task_restarted():
    manager = ConnectionManager()

    async def keep_listening():
        await asyncio.Event().wait()

    async def run():
        task = asyncio.create_task(keep_listening())
        state = {"status": {}, "robot_audio_task": task}
        manager._update_audio_state(state, {"type": "tts", "state": "stop"})
        assert state["status"]["audio_state"] == "LISTENING"
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())


def test_reconnect_setting_is_reread_after_connection_starts(tmp_path, monkeypatch):
    monkeypatch.setenv("G1_XIAOZHI_DB", str(tmp_path / "reconnect-setting.sqlite3"))
    monkeypatch.setenv("G1_ENV", "development")
    monkeypatch.setattr(identity, "get_device_id", lambda: "3c:6d:66:1f:79:6a")
    manager = ConnectionManager()
    accepted = 0
    close_connection = None

    async def no_robot_io(*args, **kwargs):
        return None

    monkeypatch.setattr(manager, "_start_robot_input", no_robot_io)
    monkeypatch.setattr(manager, "_stop_robot_input", no_robot_io)

    async def mock_server(ws):
        nonlocal accepted
        accepted += 1
        await ws.recv()
        await ws.send(json.dumps({"type": "hello", "transport": "websocket",
                                  "session_id": "reconnect-test"}))
        await close_connection.wait()
        await ws.close(code=1011, reason="test disconnect")

    async def run():
        nonlocal close_connection
        close_connection = asyncio.Event()
        server = await websockets.serve(mock_server, "127.0.0.1", 8771)
        try:
            row = storage.save_profile({
                "name": "reconnect-test", "device_id": "3c:6d:66:1f:79:6a",
                "websocket_url": "ws://127.0.0.1:8771", "auto_reconnect": True,
            })
            await manager.connect(row["id"])
            for _ in range(50):
                if manager.status(row["id"])["state"] == "READY":
                    break
                await asyncio.sleep(0.02)
            assert manager.status(row["id"])["state"] == "READY"
            storage.save_profile({"device_id": row["device_id"], "auto_reconnect": False}, row["id"])
            close_connection.set()
            for _ in range(50):
                if any(e["type"] == "error" for e in manager.events(row["id"])):
                    break
                await asyncio.sleep(0.02)
            await asyncio.sleep(0.05)
            assert accepted == 1
            assert not any(e["type"] == "reconnect" for e in manager.events(row["id"]))
            assert manager.status(row["id"])["state"] == "ERROR"
        finally:
            await manager.shutdown()
            server.close()
            await server.wait_closed()

    asyncio.run(run())


def test_hallucinated_transcript_always_suppresses_tts():
    assert should_suppress_tts(
        hallucination_blocked=True, require_wake_word=False, wake_word_detected=True,
    ) is True


def test_stt_hallucination_filter():
    assert is_hallucinated_stt("Hãy subscribe cho kênh La La School")
    assert hallucination_match("Ghiền Mì Gõ") == "ghien mi go"
    assert is_hallucinated_stt("Cảm ơn bạn đã theo dõi và like và share")
    assert not is_hallucinated_stt("Alex kiểm tra pin robot")


def test_manager_uses_custom_headers_and_requires_server_hello(tmp_path, monkeypatch):
    monkeypatch.setenv("G1_XIAOZHI_DB", str(tmp_path / "xiaozhi.sqlite3"))
    monkeypatch.setenv("G1_ENV", "development")
    monkeypatch.setenv("G1_XIAOZHI_SECRET_KEY", "test-secret-key")
    monkeypatch.setenv("G1_XIAOZHI_DEVICE_ID", "3c:6d:66:1f:79:6a")
    monkeypatch.setattr(identity, "get_device_id", lambda: "3c:6d:66:1f:79:6a")
    observed = {}

    async def no_robot_audio(*args, **kwargs):
        return None

    async def mock_server(ws):
        observed.update({k.lower(): v for k, v in ws.request.headers.raw_items()})
        await ws.send('{"type":"hello","transport":"websocket","session_id":"test-session"}')
        await asyncio.sleep(0.2)

    async def run():
        server = await websockets.serve(mock_server, "127.0.0.1", 8765)
        manager = ConnectionManager()
        monkeypatch.setattr(manager, "_start_robot_input", no_robot_audio)
        monkeypatch.setattr(manager, "_stop_robot_input", no_robot_audio)
        try:
            row = storage.save_profile({
                "name": "test", "device_id": "02:11:22:33:44:55",
                "websocket_url": "ws://127.0.0.1:8765", "token": "Bearer test-token", "auto_reconnect": False,
            })
            await manager.connect(row["id"])
            for _ in range(20):
                if manager.status(row["id"])["state"] == "READY":
                    break
                await asyncio.sleep(0.05)
            assert observed["device-id"] == "3c:6d:66:1f:79:6a"
            assert storage.get_profile(row["id"])["device_id"] == "3c:6d:66:1f:79:6a"
            assert observed["client-id"] == row["client_id"]
            assert observed["authorization"] == "Bearer test-token"
            assert manager.status(row["id"])["session_id"] == "test-session"
        finally:
            await manager.shutdown()
            server.close()
            await server.wait_closed()
    asyncio.run(run())


def test_manager_rejects_unsupported_server_audio_before_reporting_ready(tmp_path, monkeypatch):
    monkeypatch.setenv("G1_XIAOZHI_DB", str(tmp_path / "invalid-audio-hello.sqlite3"))
    monkeypatch.setenv("G1_ENV", "development")

    async def mock_server(ws):
        await ws.recv()
        await ws.send(json.dumps({"type": "hello", "transport": "websocket",
                                  "session_id": "bad-audio", "audio_params": {
                                      "format": "pcm", "sample_rate": 24000,
                                      "channels": 1, "frame_duration": 60}}))
        await asyncio.sleep(0.1)

    async def run():
        server = await websockets.serve(mock_server, "127.0.0.1", 8770)
        manager = ConnectionManager()
        async def no_robot_audio(*args, **kwargs):
            return None
        manager._start_robot_input = no_robot_audio
        manager._stop_robot_input = no_robot_audio
        try:
            row = storage.save_profile({"name": "invalid-audio", "device_id": "02:11:22:33:44:55",
                                        "websocket_url": "ws://127.0.0.1:8770", "auto_reconnect": False})
            await manager.connect(row["id"])
            for _ in range(50):
                if manager.status(row["id"])["state"] == "ERROR":
                    break
                await asyncio.sleep(0.02)
            status = manager.status(row["id"])
            assert status["state"] == "ERROR"
            assert status["session_id"] is None
            assert "audio negotiation" in status["last_error"]
        finally:
            await manager.shutdown()
            server.close()
            await server.wait_closed()

    asyncio.run(run())


def test_server_tts_without_transcribed_wake_word_reaches_robot_audio_sink(tmp_path, monkeypatch):
    monkeypatch.setenv("G1_XIAOZHI_DB", str(tmp_path / "audio-turn.sqlite3"))
    monkeypatch.setenv("G1_ENV", "development")
    # This is the explicit manual-listening contract; wake mode intentionally
    # suppresses TTS until Alex has been recognized.
    monkeypatch.setenv("G1_XIAOZHI_WAKE_WORD_MODE", "0")
    monkeypatch.setattr(identity, "get_device_id", lambda: "3c:6d:66:1f:79:6a")
    monkeypatch.delenv("G1_XIAOZHI_REQUIRE_WAKE_WORD", raising=False)
    manager = ConnectionManager()
    played = []

    async def no_robot_input(*args, **kwargs):
        return None

    monkeypatch.setattr(manager, "_start_robot_input", no_robot_input)
    monkeypatch.setattr(manager, "_stop_robot_input", no_robot_input)
    monkeypatch.setattr("xiaozhi.connection_manager.robot_audio.set_xiaozhi_playback_active", lambda active: None)
    monkeypatch.setattr("xiaozhi.connection_manager.robot_audio.stop_xiaozhi_playback", lambda: None)
    monkeypatch.setattr(
        "xiaozhi.connection_manager.robot_audio.xiaozhi_playback_frame",
        lambda pcm, rate: played.append((pcm, rate)) or {"ok": True, "bytes": len(pcm)},
    )

    encoder = OpusEncoder(24000, 1)
    pcm = struct.pack("<h", 4000) * 1440  # one 60 ms 24 kHz mono PCM frame
    packet = encoder.encode(pcm, 1440)
    encoder.close()

    async def mock_server(ws):
        await ws.recv()  # client hello
        await ws.send(json.dumps({"type": "hello", "transport": "websocket",
                                  "session_id": "audio-test", "audio_params": {
                                      "format": "opus", "sample_rate": 24000,
                                      "channels": 1, "frame_duration": 60}}))
        await ws.send(json.dumps({"type": "stt", "text": "Kiểm tra tình trạng pin"}))
        await ws.send(json.dumps({"type": "tts", "state": "start"}))
        for _ in range(SPEAKER_BATCH_FRAMES + 1):
            await ws.send(packet)
        await ws.send(json.dumps({"type": "tts", "state": "stop"}))
        await asyncio.sleep(0.2)

    async def run():
        server = await websockets.serve(mock_server, "127.0.0.1", 8768)
        try:
            row = storage.save_profile({
                "name": "audio-test", "device_id": "02:11:22:33:44:55",
                "websocket_url": "ws://127.0.0.1:8768", "auto_reconnect": False,
            })
            await manager.connect(row["id"])
            for _ in range(100):
                metrics = manager.status(row["id"])["audio"]
                if metrics.get("robot_audio_frames_accepted") == SPEAKER_BATCH_FRAMES + 1:
                    break
                await asyncio.sleep(0.02)
            metrics = manager.status(row["id"])["audio"]
            assert metrics["robot_audio_frames_accepted"] == SPEAKER_BATCH_FRAMES + 1
            assert metrics["robot_audio_frames_failed"] == 0
            assert len(played) == 2  # one full batch plus the flushed final partial batch
            assert all(rate == 24000 and pcm for pcm, rate in played)
            assert not any(event["type"] == "tts_suppressed" for event in manager.events(row["id"]))
        finally:
            await manager.shutdown()
            server.close()
            await server.wait_closed()

    asyncio.run(run())


def test_speaker_burst_is_paced_and_drain_preserves_the_final_batch(monkeypatch):
    from xiaozhi import connection_manager as module
    observed = []

    def play(pcm, rate):
        observed.append((asyncio.get_running_loop().time(), pcm, rate))
        return {"ok": True, "bytes": len(pcm)}

    async def inline_thread(function, *args):
        return function(*args)

    monkeypatch.setattr(module.asyncio, "to_thread", inline_thread)
    monkeypatch.setattr(module.robot_audio, "xiaozhi_playback_frame", play)

    async def run():
        manager = ConnectionManager()
        queue = asyncio.Queue(maxsize=32)
        state = {"downlink_play_queue": queue, "metrics": {
            "audio_errors": 0, "robot_audio_frames_failed": 0,
            "robot_audio_frames_accepted": 0, "robot_audio_bytes_accepted": 0}}
        worker = asyncio.create_task(manager._downlink_playback_loop("p", state))
        started = asyncio.get_running_loop().time()
        frame = b"\x01\x00" * 960  # exactly 60 ms at 16 kHz
        for _ in range(module.SPEAKER_BATCH_FRAMES * 3):
            await queue.put((frame, 16000, 10))
        try:
            # A tiny requested timeout must still account for queued PCM.
            assert await manager._drain_downlink_playback("p", state, 0.01)
            assert asyncio.get_running_loop().time() - started >= 2.0
            assert state["metrics"]["robot_audio_frames_accepted"] == 36
            assert len(observed) == 3
            # The second write gets a bounded lead; following writes retain
            # real-time pacing instead of adding another lead every batch.
            assert 0.30 <= observed[1][0] - observed[0][0] < 0.65
            assert observed[2][0] - observed[1][0] >= 0.65
            assert b"".join(item[1] for item in observed) == frame * 36
            assert not any(e["type"] == "robot_audio_drain_timeout" for e in manager.events("p"))
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)

    asyncio.run(run())


def test_audio_playback_status_does_not_wait_on_blocking_stream_lock(monkeypatch):
    from drivers import audio as robot_audio

    class BusyStreamLock:
        def __enter__(self):
            raise AssertionError("status must not acquire AudioHub stream lock")

        def __exit__(self, *_args):
            pass

    monkeypatch.setattr(robot_audio, "_xiaozhi_lock", BusyStreamLock())
    monkeypatch.setattr(robot_audio, "_xiaozhi_active", False)
    robot_audio.set_xiaozhi_playback_active(True)
    assert robot_audio.is_xiaozhi_playback_active() is True
    robot_audio.set_xiaozhi_playback_active(False)
    assert robot_audio.is_xiaozhi_playback_active() is False


def test_xiaozhi_voice_gain_boosts_quiet_pcm_without_clipping(monkeypatch):
    from drivers import audio as robot_audio
    import audioop
    import struct
    monkeypatch.setenv("G1_XIAOZHI_SPEAKER_GAIN", "1.25")
    quiet = struct.pack("<hh", 8000, -8000) * 100
    louder = robot_audio._xiaozhi_speech_gain(quiet)
    assert audioop.max(louder, 2) == 10000
    loud = struct.pack("<hh", 29000, -29000) * 100
    assert audioop.max(robot_audio._xiaozhi_speech_gain(loud), 2) <= 30000
    already_loud = struct.pack("<hh", 32760, -32760)
    assert robot_audio._xiaozhi_speech_gain(already_loud) == already_loud


@pytest.mark.parametrize("conversation,stream,file_playing", [
    (True, False, False), (False, True, False), (False, False, True),
])
def test_background_volume_poll_yields_to_audio(monkeypatch, conversation, stream, file_playing):
    from drivers import audio

    class Client:
        def GetVolume(self):
            raise AssertionError("background volume RPC must not interrupt playback")

    monkeypatch.setattr(audio, "_client", Client())
    monkeypatch.setattr(audio, "is_xiaozhi_conversation_active", lambda: conversation)
    monkeypatch.setattr(audio, "is_xiaozhi_playback_active", lambda: stream)
    monkeypatch.setattr(audio, "get_play_state", lambda: {"playing": file_playing})
    audio._refresh_volume()


def test_background_volume_poll_does_not_wait_for_busy_rpc(monkeypatch):
    from drivers import audio

    class BusyLock:
        def acquire(self, *, blocking):
            assert blocking is False
            return False

    monkeypatch.setattr(audio, "_client", object())
    monkeypatch.setattr(audio, "_audio_rpc_lock", BusyLock())
    monkeypatch.setattr(audio, "is_xiaozhi_conversation_active", lambda: False)
    monkeypatch.setattr(audio, "is_xiaozhi_playback_active", lambda: False)
    monkeypatch.setattr(audio, "get_play_state", lambda: {"playing": False})
    audio._refresh_volume()


def test_background_volume_poll_still_refreshes_when_idle(monkeypatch):
    from drivers import audio
    import threading

    class Client:
        def GetVolume(self):
            return 0, {"volume": 67}

    monkeypatch.setattr(audio, "_client", Client())
    monkeypatch.setattr(audio, "_audio_rpc_lock", threading.RLock())
    monkeypatch.setattr(audio, "_volume", 10)
    monkeypatch.setattr(audio, "_volume_err", "previous error")
    monkeypatch.setattr(audio, "is_xiaozhi_conversation_active", lambda: False)
    monkeypatch.setattr(audio, "is_xiaozhi_playback_active", lambda: False)
    monkeypatch.setattr(audio, "get_play_state", lambda: {"playing": False})
    audio._refresh_volume()
    assert audio._volume == 67
    assert audio._volume_err is None
