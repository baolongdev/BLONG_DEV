"""Audio library recursion, event mapping and edge/debounce behavior."""

import heapq
import io
import wave
import pytest

import state_store
from drivers import audio, audio_events, audio_monitor


def _wav_bytes() -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * 160)
    return out.getvalue()


def test_library_lists_and_resolves_nested_wav(tmp_path, monkeypatch):
    monkeypatch.setattr(audio, "AUDIO_LIBRARY_DIR", tmp_path)
    nested = tmp_path / "voice_pack"
    nested.mkdir()
    path = nested / "Destination reached.wav"
    path.write_bytes(_wav_bytes())

    items = audio.list_library()["items"]
    assert [item["name"] for item in items] == ["Destination reached"]
    assert items[0]["relative_path"] == "voice_pack/Destination reached.wav"
    assert audio._resolve_library_path("Destination reached")[1] == path


def test_every_default_event_has_tts_copy_and_cue():
    from drivers import speech_catalog

    assert set(speech_catalog.MESSAGES["vi"]) == set(audio_events.EVENT_SPECS)
    assert set(speech_catalog.MESSAGES["en"]) == set(audio_events.EVENT_SPECS)
    assert all(value == audio_events.TTS_VALUE
               for value in audio_events.default_mappings().values())
    assert all(spec.cue in {"info", "success", "warning", "critical"}
               for spec in audio_events.EVENT_SPECS.values())
    assert state_store._DEFAULTS["audioAlerts"] == audio_events.default_mappings()


def test_legacy_three_event_mapping_migrates_to_new_defaults(tmp_path, monkeypatch):
    state_file = tmp_path / "state.json"
    state_file.write_text(
        '{"audioAlerts":{"obstacleBlocked":"old-chime",'
        '"pathNotFound":"old-long-file","tooCloseToObstacle":"old-long-file"}}',
        encoding="utf-8",
    )
    monkeypatch.setattr(state_store, "_STATE_FILE", state_file)
    assert state_store._load_raw()["audioAlerts"] == audio_events.default_mappings()


def test_voice_pack_defaults_migrate_to_tts_but_custom_wav_is_kept(tmp_path, monkeypatch):
    state_file = tmp_path / "state.json"
    state_file.write_text(
        '{"audioAlerts":{"navigationStarted":"Stand clear robot is moving",'
        '"taskStarted":"my-custom-song"}}', encoding="utf-8",
    )
    monkeypatch.setattr(state_store, "_STATE_FILE", state_file)
    alerts = state_store._load_raw()["audioAlerts"]
    assert alerts["navigationStarted"] == audio_events.TTS_VALUE
    assert alerts["taskStarted"] == "my-custom-song"


def test_emit_prioritizes_safety_and_deduplicates(monkeypatch):
    monkeypatch.setattr(audio_events, "start", lambda: None)
    monkeypatch.setattr(audio_events, "_configured_file", lambda event: f"{event}-file")
    audio_events._queue.clear()
    audio_events._pending.clear()
    audio_events._last_accepted.clear()
    audio_events._playing_event = None
    audio_events._seq = 0

    assert audio_events.emit("taskStarted")["queued"] is True
    duplicate = audio_events.emit("taskStarted")
    assert duplicate.get("pending") or duplicate.get("cooldown")
    assert audio_events.emit("emergencyStop")["queued"] is True

    first = heapq.heappop(audio_events._queue)
    assert first.event == "emergencyStop"
    audio_events._queue.clear()
    audio_events._pending.clear()
    audio_events._last_accepted.clear()
    audio_events._playing_event = None


def test_set_muted_blocks_emit_without_touching_alert_mapping(monkeypatch):
    monkeypatch.setattr(audio_events, "start", lambda: None)
    monkeypatch.setattr(audio_events, "_configured_file", lambda event: f"{event}-file")
    audio_events._queue.clear()
    audio_events._pending.clear()
    audio_events._last_accepted.clear()

    audio_events.set_muted(True)
    try:
        result = audio_events.emit("targetLost")
        assert result == {"ok": True, "queued": False, "muted": True, "event": "targetLost"}
        assert audio_events._queue == []
    finally:
        audio_events.set_muted(False)

    assert audio_events.emit("taskStarted")["queued"] is True
    audio_events._queue.clear()
    audio_events._pending.clear()
    audio_events._last_accepted.clear()


def test_target_loss_requires_persistent_missing_samples(monkeypatch):
    emitted = []
    monkeypatch.setattr(audio_events, "emit", lambda event, **_: emitted.append(event))
    audio_events._target_visible = None
    audio_events._target_missing_since = None

    audio_events.observe_target(False, now=0.0)
    audio_events.observe_target(True, now=1.0)
    audio_events.observe_target(False, now=2.0)
    audio_events.observe_target(False, now=3.9)
    assert emitted == ["targetAcquired"]
    audio_events.observe_target(False, now=4.1)
    assert emitted == ["targetAcquired", "targetLost"]


def test_monitor_helpers_handle_nested_motor_temperatures():
    assert audio_monitor._max_temperature([[42, 43], [0, 71]]) == 71
    assert audio_monitor._max_temperature([]) is None
    assert audio_monitor._battery_zone(9) == "critical"
    assert audio_monitor._battery_zone(20) == "low"
    assert audio_monitor._battery_zone(21) == "normal"


def test_wifi_connection_helper_uses_only_wireless_links(tmp_path):
    eth = tmp_path / "eth0"
    eth.mkdir()
    (eth / "operstate").write_text("up\n", encoding="utf-8")
    assert audio_monitor._wifi_connected(tmp_path) is None

    wifi = tmp_path / "wlan0"
    (wifi / "wireless").mkdir(parents=True)
    (wifi / "operstate").write_text("down\n", encoding="utf-8")
    (wifi / "carrier").write_text("0\n", encoding="utf-8")
    assert audio_monitor._wifi_connected(tmp_path) is False

    (wifi / "operstate").write_text("up\n", encoding="utf-8")
    (wifi / "carrier").write_text("1\n", encoding="utf-8")
    assert audio_monitor._wifi_connected(tmp_path) is True


def test_connection_restore_requires_a_previously_queued_loss(monkeypatch):
    emitted = []

    def fake_emit(event):
        emitted.append(event)
        return {"ok": True, "queued": True}

    monkeypatch.setattr(audio_monitor.audio_events, "emit", fake_emit)
    previous = {"camera_connected": None}
    announced_lost = set()
    last_loss_at = {}
    missing_since = {}

    # Startup recovery is silent unless this process announced the loss.
    audio_monitor._observe_connection(
        previous, announced_lost, last_loss_at, missing_since,
        "camera_connected", False,
        "cameraConnectionLost", "cameraConnectionRestored",
        now=0.0,
    )
    audio_monitor._observe_connection(
        previous, announced_lost, last_loss_at, missing_since,
        "camera_connected", True,
        "cameraConnectionLost", "cameraConnectionRestored",
        now=1.0,
    )
    assert emitted == []

    audio_monitor._observe_connection(
        previous, announced_lost, last_loss_at, missing_since,
        "camera_connected", False,
        "cameraConnectionLost", "cameraConnectionRestored",
        now=2.0,
    )
    # Vẫn mất: chưa đủ 30 giây (CONNECTION_LOST_REPEAT_S) thì im, đủ thì nhắc lại.
    audio_monitor._observe_connection(
        previous, announced_lost, last_loss_at, missing_since,
        "camera_connected", False,
        "cameraConnectionLost", "cameraConnectionRestored",
        now=31.9,
    )
    audio_monitor._observe_connection(
        previous, announced_lost, last_loss_at, missing_since,
        "camera_connected", False,
        "cameraConnectionLost", "cameraConnectionRestored",
        now=32.0,
    )
    audio_monitor._observe_connection(
        previous, announced_lost, last_loss_at, missing_since,
        "camera_connected", True,
        "cameraConnectionLost", "cameraConnectionRestored",
        now=33.0,
    )
    assert emitted == [
        "cameraConnectionLost",
        "cameraConnectionLost",
        "cameraConnectionRestored",
    ]


def test_initial_disconnected_camera_warns_after_startup_grace(monkeypatch):
    emitted = []

    def fake_emit(event):
        emitted.append(event)
        return {"ok": True, "queued": True}

    monkeypatch.setattr(audio_monitor.audio_events, "emit", fake_emit)
    previous = {"camera_connected": None}
    announced_lost = set()
    last_loss_at = {}
    missing_since = {}
    args = (
        previous, announced_lost, last_loss_at, missing_since,
        "camera_connected", False,
        "cameraConnectionLost", "cameraConnectionRestored",
    )

    audio_monitor._observe_connection(*args, now=0.0)
    audio_monitor._observe_connection(*args, now=4.9)
    assert emitted == []

    audio_monitor._observe_connection(*args, now=5.0)
    assert emitted == ["cameraConnectionLost"]

    audio_monitor._observe_connection(
        previous, announced_lost, last_loss_at, missing_since,
        "camera_connected", True,
        "cameraConnectionLost", "cameraConnectionRestored",
        now=6.0,
    )
    assert emitted == ["cameraConnectionLost", "cameraConnectionRestored"]


def test_file_worker_keeps_final_sdk_delay_and_uses_stable_stream(monkeypatch):
    class FakeStopEvent:
        def __init__(self):
            self.waits = []

        def is_set(self):
            return False

        def wait(self, seconds):
            self.waits.append(seconds)
            return False

    class FakeClient:
        def __init__(self):
            self.stream_calls = []
            self.stop_calls = []
            self.codes = [7, 0]  # lần đầu bị từ chối tạm thời, retry thành công

        def PlayStream(self, app_name, stream_id, chunk):
            self.stream_calls.append((app_name, stream_id, chunk))
            return self.codes.pop(0), None

        def PlayStop(self, app_name):
            self.stop_calls.append(app_name)
            return 0

    stop_event = FakeStopEvent()
    client = FakeClient()
    monkeypatch.setattr(audio, "_client", client)
    monkeypatch.setattr(audio, "_play_stop", stop_event)
    monkeypatch.setattr(audio, "_play_state", {
        "playing": True, "name": "Long display name", "sent": 0,
        "total": 320, "error": None,
    })

    audio._play_worker(b"\x00\x00" * 160, "Long display name")

    assert [call[0] for call in client.stream_calls] == [
        audio.FILE_STREAM_APP_NAME, audio.FILE_STREAM_APP_NAME,
    ]
    assert client.stop_calls == [audio.FILE_STREAM_APP_NAME, audio.FILE_STREAM_APP_NAME]
    assert audio.PLAY_RPC_RETRY_S in stop_event.waits
    # Chờ đủ thời lượng chunk cuối là phần sửa lỗi PlayStop quá sớm.
    assert audio._chunk_pacing_s(320, True) in stop_event.waits
    assert audio._play_state["playing"] is False
    assert audio._play_state["error"] is None


@pytest.mark.parametrize("priority", [30, 85])
def test_ordinary_notification_waits_until_conversation_ends(monkeypatch, priority):
    calls = []
    busy = True

    class Stop:
        stopped = False

        def is_set(self):
            return self.stopped

        def wait(self, seconds):
            nonlocal busy
            calls.append("wait_for_conversation")
            busy = False
            return False

    stop = Stop()
    item = audio_events._QueuedEvent(-priority, 1, "cameraConnectionLost", "custom", priority, float("inf"))
    monkeypatch.setattr(audio_events, "_queue", [item])
    monkeypatch.setattr(audio_events, "_pending", set())
    monkeypatch.setattr(audio_events, "_stop_event", stop)
    monkeypatch.setattr(audio, "get_play_state", lambda: {"playing": False})
    monkeypatch.setattr(audio, "get_audio", lambda: {})
    monkeypatch.setattr(audio, "is_xiaozhi_playback_active", lambda: False)
    monkeypatch.setattr(audio, "is_xiaozhi_conversation_active", lambda: busy)

    def play(_name):
        assert not busy
        calls.append("notification")
        stop.stopped = True
        return {"ok": True}

    monkeypatch.setattr(audio, "play_from_library", play)
    audio_events._worker()
    assert calls == ["wait_for_conversation", "notification"]


def test_library_wav_cannot_start_during_xiaozhi_reply(monkeypatch):
    monkeypatch.setattr(audio, "_client", object())
    monkeypatch.setattr(audio, "_mic_stream_active", False)
    monkeypatch.setattr(audio, "_xiaozhi_active", True)
    result = audio.play_wav_bytes(_wav_bytes(), "system-announcement")
    assert result["ok"] is False
    assert "Xiaozhi" in result["error"]


def test_camera_alert_ignores_short_frame_gap_and_reports_confirmed_loss(monkeypatch):
    emitted = []
    monkeypatch.setattr(audio_events, "emit", lambda name: emitted.append(name) or {"queued": True})
    previous = {"camera": True}
    announced, last, missing = set(), {}, {}

    def observe(connected, now):
        audio_monitor._observe_connection(
            previous, announced, last, missing, "camera", connected,
            "cameraConnectionLost", "cameraConnectionRestored",
            now=now, loss_confirm_s=3)

    observe(False, 10)
    observe(True, 11)
    assert emitted == []
    observe(False, 20)
    observe(False, 22.9)
    assert emitted == []
    observe(False, 23)
    observe(True, 24)
    assert emitted == ["cameraConnectionLost", "cameraConnectionRestored"]
