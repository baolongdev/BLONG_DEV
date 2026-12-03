"""Wake detection must reflect actual audio/ASR evidence, not DDS subscription alone."""

import asyncio
import json
import struct
import time
from collections import deque
from types import SimpleNamespace

import websockets
import pytest

from drivers import audio as robot_audio
from xiaozhi import identity, storage
from xiaozhi.audio import OpusEncoder
from xiaozhi.connection_manager import (ConnectionManager, rearm_hallucinated_followup,
                                        wake_word_in_text, wake_word_only)
from xiaozhi.speech_filter import hallucination_match


def test_local_keyword_detector_ignores_silence():
    from xiaozhi.offline_wake import KeywordDetector
    detector = KeywordDetector()
    try:
        assert detector.feed(bytes(32000)) is False
    finally:
        detector.close()


def test_local_keyword_detector_can_reset_after_conversation():
    from xiaozhi.offline_wake import KeywordDetector
    detector = KeywordDetector()
    try:
        detector.feed(bytes(3200))
        detector.reset()
        assert detector.feed(bytes(3200)) is False
    finally:
        detector.close()


def test_local_wake_arms_question_turn_after_ready(monkeypatch):
    manager = ConnectionManager()
    calls = []
    sent = []
    state = {"status": {"state": "READY", "audio_state": "WAITING_FOR_WAKE_WORD"},
             "ws": object(), "awaiting_wake_word": True,
             "wake_word": "Alex", "wake_word_mode": True,
             "robot_input_lock": asyncio.Lock()}
    manager._connections["profile"] = state

    async def stop(_state):
        calls.append("stop")

    async def start(*args, **kwargs):
        calls.append(("start", kwargs))

    async def send(_state, _ws, payload):
        sent.append(payload)

    monkeypatch.setattr(manager, "_stop_robot_input", stop)
    monkeypatch.setattr(manager, "_start_robot_input", start)
    monkeypatch.setattr(manager, "_send_ws", send)
    assert asyncio.run(manager.accept_local_wake("profile")) is True
    assert state["wake_command_active"] is True
    assert state["awaiting_wake_word"] is False
    assert calls == ["stop", ("start", {"cue": True})]
    assert sent == []  # Local wake must not abort a fresh server session.
    assert asyncio.run(manager.accept_local_wake("profile")) is False


def test_wake_opened_connection_sends_greeting_before_opening_mic(monkeypatch):
    from xiaozhi import one_click
    manager = ConnectionManager()
    monkeypatch.setattr(one_click, "manager", manager)
    monkeypatch.setattr(manager, "status", lambda _key: {
        "state": "READY", "session_id": "wake-greeting"})
    state = {"status": {"state": "READY", "session_id": "wake-greeting"},
             "ws": object(), "awaiting_wake_word": True,
             "wake_word": "Alex", "wake_word_mode": True}
    manager._connections["profile"] = state
    manager._offline_wake_pending.add("profile")
    sent = []
    mic_starts = []

    async def stop(_state):
        return None

    async def send(_profile, payload):
        sent.append(payload)

    async def start(*_args, **kwargs):
        mic_starts.append(kwargs)

    monkeypatch.setattr(manager, "_stop_robot_input", stop)
    monkeypatch.setattr(manager, "send_json", send)
    monkeypatch.setattr(manager, "_start_robot_input", start)
    assert asyncio.run(manager.accept_local_wake("profile")) is True
    assert sent == [{"session_id": "wake-greeting", "type": "listen",
                     "state": "detect", "mode": "manual", "text": "Hello"}]
    assert state["wake_word_mode"] is True
    assert state["wake_command_transcript_seen"] is True
    assert state["suppress_tts"] is False
    assert mic_starts == []
    assert "profile" not in manager._offline_wake_pending
    assert [event["type"] for event in manager.events("profile")] == [
        "wake_word_accepted", "greeting_sent"]
    # A duplicate detection cannot send another greeting over the same turn.
    assert asyncio.run(manager.accept_local_wake("profile")) is False
    assert len(sent) == 1


def test_unanswered_spoken_turn_returns_to_alex_standby(monkeypatch):
    manager = ConnectionManager()
    state = {
        "status": {"session_id": "session", "audio_state": "PROCESSING"},
        "wake_word_mode": True, "wake_command_active": True,
        "wake_command_transcript_seen": False, "awaiting_wake_word": False,
        "stt_deadline": 10.0,
    }
    sent = []
    rearmed = []

    async def send(_state, _ws, payload):
        sent.append(json.loads(payload))

    monkeypatch.setattr(manager, "_send_ws", send)
    monkeypatch.setattr(manager, "_schedule_wake_rearm",
                        lambda *_args, **kwargs: rearmed.append(kwargs))
    ws = object()
    assert asyncio.run(manager._expire_stt_wait("profile", state, ws, 9.0)) is False
    assert sent == []
    assert asyncio.run(manager._expire_stt_wait("profile", state, ws, 10.1)) is True
    assert sent == [{"session_id": "session", "type": "abort", "reason": "stt_response_timeout"}]
    assert state["awaiting_wake_word"] is True
    assert state["wake_command_active"] is False
    assert rearmed == [{"cue": False}]
    assert asyncio.run(manager._expire_stt_wait("profile", state, ws, 20.0)) is False


def test_alex_transcription_variants_are_token_bounded():
    assert wake_word_only("Alex ơi")
    assert wake_word_only("A Lếch")
    assert wake_word_in_text("Alec, pin robot còn bao nhiêu?")
    assert not wake_word_in_text("Alexander")
    assert not wake_word_only("Alex, kiểm tra pin")


def test_video_sign_off_hallucination_is_blocked_without_blocking_normal_thanks():
    assert hallucination_match("Cảm ơn các bạn đã theo dõi và hẹn gặp lại.")
    assert hallucination_match("Cảm ơn bạn đã theo dõi")
    assert hallucination_match("Cảm ơn bạn") is None


def test_false_stt_reopens_one_followup_without_requiring_alex(monkeypatch):
    monkeypatch.setenv("G1_XIAOZHI_FOLLOWUP_WINDOW_S", "12")
    state = {"wake_word_mode": True, "followup_turn_active": True,
             "hallucination_retry_count": 0, "status": {"audio_state": "PROCESSING"}}
    assert rearm_hallucinated_followup(state, 100.0)
    assert state["followup_pending"] is True
    assert state["followup_deadline"] == 112.0
    assert state["awaiting_wake_word"] is False
    assert state["wake_command_active"] is True
    assert state["turn_blocked"] is True
    assert state["status"]["audio_state"] == "FOLLOWUP_LISTENING"
    # Repeated false positives must not keep the microphone open forever.
    state["followup_turn_active"] = True
    assert not rearm_hallucinated_followup(state, 101.0)


def test_suppressed_probe_tts_does_not_mark_robot_speaking():
    manager = ConnectionManager()
    state = {"wake_word_mode": True, "awaiting_wake_word": True,
             "wake_probe_waiting_stt": False, "suppress_tts": True,
             "status": {"audio_state": "DETECTING_WAKE_WORD"}}
    manager._update_audio_state(state, {"type": "tts", "state": "start"})
    assert state["status"]["audio_state"] == "DETECTING_WAKE_WORD"


def test_disconnected_session_does_not_claim_wake_detector_ready(monkeypatch):
    manager = ConnectionManager()
    manager._connections["profile"] = {
        "status": {"state": "DISCONNECTED", "session_id": None,
                   "audio_state": "IDLE"},
        "metrics": {}, "wake_word_mode": True,
        "wake_source": "xiaozhi_server_stt", "wake_word": "Alex",
        "robot_audio_task": None,
    }
    monkeypatch.setattr(robot_audio, "get_audio", lambda: {
        "mic_streaming": True, "mic_packets": 100,
        "mic_last_nonzero_age_s": 0.0, "native_asr": {},
    })

    status = manager.status("profile")

    assert status["state"] == "DISCONNECTED"
    assert status["session_id"] is None
    assert status["wake_detector_ready"] is False


def test_disconnected_session_reports_live_local_wake_detector(monkeypatch):
    from xiaozhi.offline_wake import service

    manager = ConnectionManager()
    manager._connections["profile"] = {
        "status": {"state": "DISCONNECTED", "audio_state": "IDLE"},
        "metrics": {}, "wake_word_mode": True,
        "wake_source": "local_pocketsphinx", "wake_word": "Alex",
        "robot_audio_task": None,
    }
    monkeypatch.setattr(service, "available", True)
    monkeypatch.setattr(robot_audio, "get_audio", lambda: {
        "mic_streaming": True, "mic_packets": 100,
        "mic_last_nonzero_age_s": 0.0, "native_asr": {},
    })

    status = manager.status("profile")

    assert status["state"] == "DISCONNECTED"
    assert status["wake_detector_ready"] is True
    assert status["audio_state"] == "WAITING_FOR_WAKE_WORD"
    assert status["robot_mic"]["capturing_locally"] is True


def test_late_probe_tts_does_not_cancel_current_mic_capture(tmp_path, monkeypatch):
    monkeypatch.setenv("G1_XIAOZHI_DB", str(tmp_path / "late-probe.sqlite3"))
    monkeypatch.setenv("G1_ENV", "development")
    monkeypatch.setenv("G1_XIAOZHI_WAKE_WORD_MODE", "1")
    monkeypatch.setattr(identity, "get_device_id", lambda: "02:11:22:33:44:55")
    manager = ConnectionManager()
    stops = []
    playback = []

    async def fake_stop(_state):
        stops.append("stop")

    monkeypatch.setattr(manager, "_stop_robot_input", fake_stop)
    monkeypatch.setattr(manager, "_start_wake_monitor", lambda *_args: None)
    monkeypatch.setattr(robot_audio, "set_xiaozhi_playback_active",
                        lambda active: playback.append(active))

    async def run():
        async def server_handler(ws):
            await ws.recv()
            await ws.send(json.dumps({"type": "hello", "transport": "websocket",
                                      "session_id": "probe", "audio_params": {
                                          "format": "opus", "sample_rate": 24000,
                                          "channels": 1, "frame_duration": 60}}))
            await ws.send(json.dumps({"type": "tts", "state": "start"}))
            await ws.wait_closed()

        server = await websockets.serve(server_handler, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        row = storage.save_profile({"name": "late probe", "device_id": "02:11:22:33:44:55",
                                    "websocket_url": f"ws://127.0.0.1:{port}"})
        try:
            await manager.connect(row["id"])
            for _ in range(100):
                if any(e["type"] == "tts_suppressed" for e in manager.events(row["id"])):
                    break
                await asyncio.sleep(0.02)
            assert any(e["type"] == "tts_suppressed" for e in manager.events(row["id"]))
            assert manager.status(row["id"])["audio_state"] != "SPEAKING"
            assert stops == []
            assert playback[-1] is False
        finally:
            await manager.disconnect(row["id"])
            server.close()
            await server.wait_closed()

    asyncio.run(run())


def test_native_asr_subscription_alone_is_not_wake_evidence():
    assert not ConnectionManager._native_asr_recent({"subscribed": True, "message_count": 0,
                                                      "last_message_age_s": None})
    assert ConnectionManager._native_asr_recent({"subscribed": True, "message_count": 1,
                                                  "last_message_age_s": 2})
    assert not ConnectionManager._native_asr_recent({"subscribed": True, "message_count": 1,
                                                      "last_message_age_s": 90})


def test_wake_source_falls_back_to_speech_gated_server_stt(monkeypatch):
    manager = ConnectionManager()
    state = {"wake_word_mode": True, "awaiting_wake_word": True,
             "wake_source": "unavailable", "status": {"audio_state": "READY"},
             "robot_audio_task": None}
    starts = []

    async def fake_start(*args, **kwargs):
        starts.append(kwargs)

    monkeypatch.setattr(manager, "_start_robot_input", fake_start)
    monkeypatch.setattr(robot_audio, "get_audio", lambda: {
        "mic_streaming": True,
        "native_asr": {"subscribed": True, "message_count": 0,
                       "last_message_age_s": None},
    })
    asyncio.run(manager._arm_wake_input("profile", state, object()))
    assert state["wake_source"] == "xiaozhi_server_stt"
    assert state["status"]["audio_state"] == "DETECTING_WAKE_WORD"
    assert starts == [{"cue": False, "probe": True}]


def test_local_alex_detector_prevents_server_stt_probe_after_tts(monkeypatch):
    from xiaozhi import offline_wake

    manager = ConnectionManager()
    state = {"wake_word_mode": True, "awaiting_wake_word": True,
             "wake_source": "xiaozhi_server_stt",
             "status": {"audio_state": "READY", "wake_detector_ready": False},
             "robot_audio_task": None}
    starts = []

    async def fake_start(*args, **kwargs):
        starts.append(kwargs)

    monkeypatch.setattr(manager, "_start_robot_input", fake_start)
    monkeypatch.setattr(offline_wake.service, "available", True)
    monkeypatch.setattr(robot_audio, "get_audio", lambda: {
        "mic_streaming": True,
        "mic_packets": 300,
        "mic_last_nonzero_age_s": 0.1,
        "native_asr": {"subscribed": True, "message_count": 0,
                       "last_message_age_s": None},
    })

    asyncio.run(manager._arm_wake_input("profile", state, object()))

    assert state["wake_source"] == "local_pocketsphinx"
    assert state["status"]["audio_state"] == "WAITING_FOR_WAKE_WORD"
    assert state["status"]["wake_detector_ready"] is True
    assert starts == []  # no remote probe can consume the user's next question


def test_native_asr_requires_explicit_selection_and_recent_messages(monkeypatch):
    manager = ConnectionManager()
    state = {"wake_word_mode": True, "awaiting_wake_word": True,
             "status": {"audio_state": "READY"}, "robot_audio_task": None}
    starts = []

    async def fake_start(*args, **kwargs):
        starts.append(kwargs)

    monkeypatch.setattr(manager, "_start_robot_input", fake_start)
    monkeypatch.setattr(robot_audio, "get_audio", lambda: {
        "mic_streaming": True,
        "native_asr": {"subscribed": True, "message_count": 3,
                       "last_message_age_s": 1},
    })
    monkeypatch.delenv("G1_XIAOZHI_WAKE_SOURCE", raising=False)
    asyncio.run(manager._arm_wake_input("profile", state, object()))
    assert state["wake_source"] == "xiaozhi_server_stt"
    assert starts[-1]["probe"] is True
    monkeypatch.setenv("G1_XIAOZHI_WAKE_SOURCE", "native_asr")
    asyncio.run(manager._arm_wake_input("profile", state, object()))
    assert state["wake_source"] == "unitree_rt_audio_msg"
    assert len(starts) == 1


def test_no_pcm_and_no_asr_is_reported_unavailable(monkeypatch):
    manager = ConnectionManager()
    state = {"wake_word_mode": True, "awaiting_wake_word": True,
             "status": {"audio_state": "READY"}, "robot_audio_task": None}
    monkeypatch.setattr(robot_audio, "get_audio", lambda: {
        "mic_streaming": False, "native_asr": {"subscribed": True,
                                                "last_message_age_s": None},
    })
    asyncio.run(manager._arm_wake_input("profile", state, object()))
    assert state["wake_source"] == "unavailable"
    assert state["status"]["audio_state"] == "WAKE_WORD_UNAVAILABLE"


def test_zero_pcm_reports_unavailable_but_keeps_wake_probe_armed(monkeypatch):
    manager = ConnectionManager()
    state = {"wake_word_mode": True, "awaiting_wake_word": True,
             "wake_source": "unavailable", "status": {"audio_state": "READY"},
             "robot_audio_task": None}
    starts = []

    async def fake_start(*args, **kwargs):
        starts.append(kwargs)

    audio_status = {"mic_streaming": True, "mic_packets": 200,
                    "mic_last_nonzero_age_s": None,
                    "native_asr": {"subscribed": True, "last_message_age_s": None}}
    monkeypatch.setattr(manager, "_start_robot_input", fake_start)
    monkeypatch.setattr(robot_audio, "get_audio", lambda: audio_status)
    asyncio.run(manager._arm_wake_input("profile", state, object()))
    assert state["status"]["audio_state"] == "NO_MIC_SIGNAL"
    assert state["status"]["wake_detector_ready"] is False
    assert starts == [{"cue": False, "probe": True}]

    state["robot_audio_task"] = SimpleNamespace(done=lambda: False)
    state["metrics"] = {}
    state["wake_word"] = "Alex"
    state["status"].update(state="READY", profile_id="profile")
    manager._connections["profile"] = state
    audio_status["mic_last_nonzero_age_s"] = 0.1
    asyncio.run(manager._arm_wake_input("profile", state, object()))
    live = manager.status("profile")
    assert live["audio_state"] == "DETECTING_WAKE_WORD"
    assert live["wake_detector_ready"] is True
    assert starts == [{"cue": False, "probe": True}]


def test_wake_readiness_uses_selected_source_not_unrelated_asr(monkeypatch):
    manager = ConnectionManager()
    state = {"status": {"state": "READY", "audio_state": "DETECTING_WAKE_WORD"},
             "metrics": {}, "wake_word_mode": True, "wake_source": "xiaozhi_server_stt",
             "robot_audio_task": None}
    manager._connections["profile"] = state
    monkeypatch.setattr(robot_audio, "get_audio", lambda: {
        "mic_streaming": True, "mic_packets": 200,
        "mic_last_nonzero_age_s": None,
        "native_asr": {"subscribed": True, "last_message_age_s": 1},
    })

    server_stt = manager.status("profile")
    assert server_stt["wake_detector_ready"] is False
    assert server_stt["audio_state"] == "NO_MIC_SIGNAL"

    state["wake_source"] = "unitree_rt_audio_msg"
    native_asr = manager.status("profile")
    assert native_asr["wake_detector_ready"] is True
    assert native_asr["wake_detector"]["source"] == "unitree_rt_audio_msg"


def test_json_asr_envelope_extracts_text_without_accepting_tts(monkeypatch):
    monkeypatch.setattr(robot_audio, "_asr_events", deque(maxlen=32))
    monkeypatch.setattr(robot_audio, "_asr_seq", 0)
    monkeypatch.setattr(robot_audio, "_asr_count", 0)
    robot_audio._on_asr(SimpleNamespace(data=json.dumps({"type": "tts", "text": "Alex"})))
    assert robot_audio.latest_asr_sequence() == 0
    robot_audio._on_asr(SimpleNamespace(data=json.dumps({"type": "asr", "text": "A Lếch"})))
    assert robot_audio.wait_asr_message(0, 0)[1] == "A Lếch"


def test_server_wake_probe_starts_listen_after_local_speech(monkeypatch):
    manager = ConnectionManager()
    sent = []
    voice = struct.pack("<hh", 10000, -10000) * 160
    frames = [b"\x00" * 640, voice, voice, voice] + [b"\x00" * 640] * 15

    def next_frame(after_seq, _timeout):
        time.sleep(0.08)
        if not frames:
            return None
        if after_seq == 0:
            assert sent == []  # no Xiaozhi listen turn while the room is quiet
        return after_seq + 1, frames.pop(0)

    async def send(_state, _ws, payload):
        sent.append(payload)

    class Encoder:
        def encode(self, pcm, samples):
            assert len(pcm) == 1920 and samples == 960
            return b"opus-frame"

    monkeypatch.setattr(robot_audio, "wait_mic_frame", next_frame)
    monkeypatch.setattr(robot_audio, "get_play_state", lambda: {"playing": False})
    monkeypatch.setattr(robot_audio, "is_xiaozhi_playback_active", lambda: False)
    monkeypatch.setattr(manager, "_send_ws", send)
    state = {
        "status": {"session_id": "mock-session", "audio_state": "DETECTING_WAKE_WORD"},
        "metrics": {"mic_packets_skipped": 0, "packets_sent": 0,
                    "mic_gate_open": False},
        "wake_word_mode": True, "awaiting_wake_word": True,
        "wake_command_active": False, "wake_probe_waiting_stt": False,
    }
    try:
        asyncio.run(asyncio.wait_for(manager._robot_input_loop(
            "profile", state, object(), Encoder(), start_sequence=0, probe=True,
        ), timeout=3))
    except asyncio.TimeoutError as exc:
        raise AssertionError(f"probe stalled: sent={sent!r}, state={state!r}, remaining={len(frames)}") from exc
    assert json.loads(sent[0])["state"] == "start"
    assert b"opus-frame" in sent
    assert json.loads(sent[-1])["state"] == "stop"
    assert state["wake_probe_waiting_stt"] is True
    assert state["suppress_tts"] is True


def test_single_motor_noise_spike_does_not_open_wake_probe(monkeypatch):
    spike = struct.pack("<hh", 12000, -12000) * 160
    frames = deque([b"\x00" * 640, spike] + [b"\x00" * 640] * 20)
    sequence = 0

    def next_frame(_after, _timeout):
        nonlocal sequence
        time.sleep(0.01)
        if not frames:
            return None
        sequence += 1
        return sequence, frames.popleft()

    monkeypatch.setattr(robot_audio, "wait_mic_frame", next_frame)
    monkeypatch.setattr(robot_audio, "get_play_state", lambda: {"playing": False})
    manager = ConnectionManager()
    sent = []

    async def send(_state, _ws, payload):
        sent.append(payload)

    monkeypatch.setattr(manager, "_send_ws", send)
    state = {"status": {"session_id": "s", "audio_state": "DETECTING_WAKE_WORD"},
             "metrics": {"mic_packets_skipped": 0, "packets_sent": 0},
             "wake_word_mode": True, "awaiting_wake_word": True}

    async def run():
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(manager._robot_input_loop(
                "profile", state, SimpleNamespace(close_code=None), object(),
                start_sequence=0, probe=True), timeout=0.4)

    asyncio.run(run())
    assert sent == []


def test_server_stt_alex_rearms_command_window_with_beep(monkeypatch):
    manager = ConnectionManager()
    state = {"wake_word_mode": True, "awaiting_wake_word": True,
             "wake_word": "Alex", "wake_probe_in_flight": False,
             "wake_probe_waiting_stt": True,
             "status": {"session_id": "mock-session", "audio_state": "PROCESSING_WAKE_WORD"}}
    sent = []
    rearmed = []

    async def send(_state, _ws, payload):
        sent.append(json.loads(payload))

    async def stop(_state):
        return None

    monkeypatch.setattr(manager, "_send_ws", send)
    monkeypatch.setattr(manager, "_stop_robot_input", stop)
    monkeypatch.setattr(manager, "_schedule_wake_rearm",
                        lambda *_args, **kwargs: rearmed.append(kwargs))
    consumed = asyncio.run(manager._handle_wake_word_transcript(
        "profile", state, object(), "A Lếch ơi",
    ))
    assert consumed is True
    assert state["awaiting_wake_word"] is False
    assert state["wake_probe_waiting_stt"] is False
    assert state["last_wake_at"]
    assert sent[0]["type"] == "abort"
    assert rearmed == [{"cue": True}]


def test_server_stt_command_with_alex_is_not_discarded(monkeypatch):
    manager = ConnectionManager()
    state = {"wake_word_mode": True, "awaiting_wake_word": True,
             "wake_word": "Alex", "wake_probe_in_flight": False,
             "wake_probe_waiting_stt": True, "wake_probe_rejected": True,
             "suppress_tts": True}
    consumed = asyncio.run(manager._handle_wake_word_transcript(
        "profile", state, object(), "Alex, pin robot còn bao nhiêu?",
    ))
    assert consumed is False
    assert state["wake_command_transcript_seen"] is True
    assert state["wake_probe_rejected"] is False
    assert state["suppress_tts"] is False


def test_finished_cue_is_distinct_and_emitted_only_once(monkeypatch):
    async def inline_thread(function, *args, **kwargs):
        return function(*args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", inline_thread)
    manager = ConnectionManager()
    played = []
    monkeypatch.setattr(robot_audio, "play_xiaozhi_finished_beep",
                        lambda: played.append("finished") or {"ok": True, "duration_s": 0})
    state = {"wake_word_mode": True, "tts_cue_played": False,
             "tts_drain_ok": True, "tts_frames_accepted_start": 0,
             "metrics": {"robot_audio_frames_accepted": 1}}

    async def run():
        await manager._play_finished_cue("profile", state)
        await manager._play_finished_cue("profile", state)

    asyncio.run(run())
    assert played == ["finished"]
    assert [e["type"] for e in manager.events("profile")] == ["answer_finished_beep"]


def test_blocked_turn_beeps_once_before_rearming(monkeypatch):
    async def inline_thread(function, *args, **kwargs):
        return function(*args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", inline_thread)
    manager = ConnectionManager()
    order = []

    async def stop_input(_state):
        order.append("stop_mic")

    async def stop_playback(_key):
        order.append("stop_speaker")

    monkeypatch.setattr(manager, "_stop_robot_input", stop_input)
    monkeypatch.setattr(manager, "_stop_robot_playback", stop_playback)
    monkeypatch.setattr(manager, "_schedule_wake_rearm",
                        lambda *_args, **kwargs: order.append(("rearm", kwargs["cue"])))
    monkeypatch.setattr(robot_audio, "play_xiaozhi_finished_beep",
                        lambda: order.append("end_beep") or {"ok": True, "duration_s": 0})
    state = {"wake_word_mode": True, "tts_cue_played": False,
             "tts_cue_eligible": False, "metrics": {"robot_audio_frames_accepted": 0}}

    async def run():
        await manager._finish_blocked_turn("profile", state, object(), cue=True)
        await manager._finish_blocked_turn("profile", state, object(), cue=False)

    asyncio.run(run())
    assert order[:4] == ["stop_mic", "stop_speaker", "end_beep", ("rearm", True)]
    assert order.count("end_beep") == 1
    assert manager.events("profile")[0]["reason"] == "blocked_transcript"


def test_finished_cue_failure_does_not_break_connection(monkeypatch):
    async def inline_thread(function, *args, **kwargs):
        return function(*args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", inline_thread)
    manager = ConnectionManager()

    def broken_speaker():
        raise RuntimeError("speaker unavailable")

    monkeypatch.setattr(robot_audio, "play_xiaozhi_finished_beep", broken_speaker)
    state = {"wake_word_mode": True, "tts_cue_played": False, "metrics": {}}
    asyncio.run(manager._play_finished_cue(
        "profile", state, force=True, reason="blocked_transcript"))
    assert state["tts_cue_played"] is True
    assert manager.events("profile")[0]["type"] == "answer_finished_beep_error"


def test_new_listening_window_allows_its_own_end_cue(monkeypatch):
    from xiaozhi import connection_manager as module

    async def inline_thread(function, *args, **kwargs):
        return function(*args, **kwargs)

    async def no_input(*_args, **_kwargs):
        return None

    monkeypatch.setattr(asyncio, "to_thread", inline_thread)
    monkeypatch.setattr(module, "OpusEncoder", lambda *_args: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(robot_audio, "play_listening_beep",
                        lambda: {"ok": True, "duration_s": 0})
    monkeypatch.setattr(robot_audio, "latest_mic_frame_sequence", lambda: 0)
    manager = ConnectionManager()
    monkeypatch.setattr(manager, "_robot_input_loop", no_input)
    state = {"wake_word_mode": True, "wake_command_active": True,
             "awaiting_wake_word": False, "followup_pending": True,
             "tts_cue_played": True, "status": {"session_id": "mock"},
             "metrics": {"mic_stale_frames_discarded": 0}}

    async def run():
        await manager._start_robot_input(
            "profile", state, SimpleNamespace(close_code=None), cue=True)
        await manager._stop_robot_input(state)

    asyncio.run(run())
    assert state["tts_cue_played"] is False


def test_followup_speech_is_sent_without_repeating_alex(monkeypatch):
    monkeypatch.setattr(robot_audio, "get_play_state", lambda: {"playing": False})
    async def inline_thread(function, *args, **kwargs):
        await asyncio.sleep(0)
        return function(*args, **kwargs)
    monkeypatch.setattr(asyncio, "to_thread", inline_thread)
    quiet = struct.pack("<hh", 200, -200) * 256
    speech = struct.pack("<hh", 7000, -7000) * 256
    # Silence must exceed the production 1 s end-of-utterance threshold.
    frames = deque([quiet] + [speech] * 8 + [quiet] * 26)
    sequence = 0

    def next_frame(_after, _timeout):
        nonlocal sequence
        time.sleep(0.05)
        if not frames:
            return None
        sequence += 1
        return sequence, frames.popleft()

    monkeypatch.setattr(robot_audio, "wait_mic_frame", next_frame)
    manager = ConnectionManager()
    sent = []

    async def send(_state, _ws, payload):
        sent.append(json.loads(payload) if isinstance(payload, str) else payload)

    monkeypatch.setattr(manager, "_send_ws", send)
    state = {"wake_word_mode": True, "awaiting_wake_word": False,
             "wake_command_active": True, "wake_command_transcript_seen": False,
             "followup_pending": True, "followup_deadline": None,
             "suppress_tts": True, "status": {"session_id": "followup", "audio_state": "FOLLOWUP_LISTENING"},
             "metrics": {"mic_packets_skipped": 0, "packets_sent": 0, "mic_gate_open": False}}

    async def run():
        state["followup_deadline"] = asyncio.get_running_loop().time() + 30
        encoder = OpusEncoder(16000, 1)
        try:
            await asyncio.wait_for(manager._robot_input_loop(
                "profile", state, SimpleNamespace(close_code=None), encoder,
                start_sequence=0, defer_listen_start=True), timeout=6)
        finally:
            encoder.close()

    asyncio.run(run())
    assert state["followup_pending"] is False
    assert state["wake_command_speech_started"] is True
    assert state["metrics"]["packets_sent"] > 0
    assert sent[0]["type"] == "listen" and sent[0]["state"] == "start"
    assert isinstance(sent[1], bytes)
    assert sent[-1]["type"] == "listen" and sent[-1]["state"] == "stop"
    assert any(isinstance(item, dict) and item.get("type") == "listen"
               and item.get("state") == "stop" for item in sent)
    assert not any(isinstance(item, dict) and item.get("state") == "detect" for item in sent)


def test_followup_waits_for_speech_before_server_listen(monkeypatch):
    """A slow user response must not consume the remote manual listen timeout."""
    monkeypatch.setattr(robot_audio, "latest_mic_frame_sequence", lambda: 0)
    monkeypatch.setattr(robot_audio, "get_play_state", lambda: {"playing": False})
    monkeypatch.setattr(robot_audio, "wait_mic_frame", lambda _seq, _timeout: None)
    monkeypatch.setattr(robot_audio, "play_listening_beep", lambda: {"ok": False, "error": "no speaker"})
    manager = ConnectionManager()
    sent = []

    async def send(_state, _ws, payload):
        sent.append(json.loads(payload))

    monkeypatch.setattr(manager, "_send_ws", send)
    state = {"wake_word_mode": True, "awaiting_wake_word": False,
             "wake_command_active": True, "wake_command_transcript_seen": False,
             "followup_pending": True, "followup_deadline": None,
             "status": {"session_id": "followup", "audio_state": "READY"},
             "metrics": {"mic_packets_skipped": 0, "packets_sent": 0,
                         "mic_stale_frames_discarded": 0, "mic_gate_open": False}}

    async def run():
        state["followup_deadline"] = asyncio.get_running_loop().time() + 30
        await manager._start_robot_input("profile", state,
                                         SimpleNamespace(close_code=None), cue=False)
        assert state["status"]["audio_state"] == "FOLLOWUP_LISTENING"
        assert sent == []
        await manager._stop_robot_input(state)

    asyncio.run(run())


def test_unanswered_followup_does_not_stop_unopened_server_turn(monkeypatch):
    monkeypatch.setattr(robot_audio, "latest_mic_frame_sequence", lambda: 0)
    manager = ConnectionManager()
    sent = []
    cues = []
    monkeypatch.setattr(manager, "_send_ws", lambda *_args: sent.append(_args))

    async def finished(_key, _state, **kwargs):
        cues.append(kwargs)

    monkeypatch.setattr(manager, "_play_finished_cue", finished)
    monkeypatch.setattr(manager, "_start_wake_monitor", lambda *_args: None)
    state = {"wake_word_mode": True, "wake_command_active": True,
             "followup_pending": True, "followup_deadline": 0,
             "status": {"session_id": "followup", "audio_state": "FOLLOWUP_LISTENING"},
             "metrics": {"mic_gate_open": False}}

    async def run():
        await manager._robot_input_loop("profile", state,
                                        SimpleNamespace(close_code=None), object(),
                                        start_sequence=0, defer_listen_start=True)

    asyncio.run(run())
    assert sent == []
    assert cues == [{"force": True, "reason": "followup_timeout"}]
    assert state["awaiting_wake_word"] is True


@pytest.mark.parametrize("probe", [False, True])
def test_noise_held_gate_finalizes_question_but_rejects_wake_probe(monkeypatch, probe):
    from xiaozhi import connection_manager as module
    monkeypatch.setattr(module, "speech_gate_config", lambda: 0.08)
    monkeypatch.setattr(module, "_high_pass_pcm16", lambda payload, _state: payload)
    monkeypatch.setattr(robot_audio, "get_play_state", lambda: {"playing": False})
    loud = struct.pack("<hh", 7000, -7000) * 256
    sequence = 0

    def next_frame(_after, _timeout):
        nonlocal sequence
        sequence += 1
        if sequence > 20:
            return None
        return sequence, bytes(len(loud)) if sequence <= 2 else loud

    monkeypatch.setattr(robot_audio, "wait_mic_frame", next_frame)
    async def fake_to_thread(function, *args):
        await asyncio.sleep(0.02)
        return function(*args)

    monkeypatch.setattr(module.asyncio, "to_thread", fake_to_thread)
    manager = ConnectionManager()
    sent = []
    rearmed = []
    beeps = []
    monkeypatch.setattr(robot_audio, "play_xiaozhi_finished_beep",
                        lambda: beeps.append("end") or {"ok": True, "duration_s": 0})

    async def send(_state, _ws, payload):
        sent.append(json.loads(payload) if isinstance(payload, str) else payload)

    monkeypatch.setattr(manager, "_send_ws", send)
    monkeypatch.setattr(manager, "_schedule_wake_rearm",
                        lambda *_args, **kwargs: rearmed.append(kwargs))
    state = {"wake_word_mode": True, "awaiting_wake_word": probe,
             "wake_command_active": not probe, "followup_pending": not probe,
             "followup_deadline": None,
             "status": {"session_id": "mock", "audio_state": "FOLLOWUP_LISTENING"},
             "metrics": {"mic_packets_skipped": 0, "packets_sent": 0,
                         "mic_gate_open": False}}

    async def run():
        state["followup_deadline"] = asyncio.get_running_loop().time() + 30
        await asyncio.wait_for(manager._robot_input_loop(
            "profile", state, SimpleNamespace(close_code=None),
            SimpleNamespace(encode=lambda *_args: b"opus"),
            start_sequence=0, probe=probe, defer_listen_start=True), timeout=2)

    asyncio.run(run())
    controls = [(item.get("type"), item.get("state"), item.get("reason"))
                for item in sent if isinstance(item, dict)]
    assert ("listen", "start", None) in controls
    assert ("listen", "stop", None) in controls
    if not probe:
        assert not any(control[0] == "abort" for control in controls)
        assert state["turn_blocked"] is False
        assert state["wake_command_active"] is True
        assert state["status"]["audio_state"] == "PROCESSING"
        assert state["stt_deadline"] is not None
        assert rearmed == [] and beeps == []
    else:
        assert ("abort", None, "speech_gate_cutoff") in controls
        assert state["awaiting_wake_word"] is True
        assert state["followup_pending"] is False
        assert state["status"]["audio_state"] == "RETURNING_TO_STANDBY"
        assert beeps == ["end"]
        assert rearmed == [{"cue": False}]


@pytest.mark.parametrize("server_closes_after_reply,send_tts_stop", [
    (False, True), (True, True), (True, False),
])
def test_reply_rearms_alex_with_or_without_server_close(
        tmp_path, monkeypatch, server_closes_after_reply, send_tts_stop):
    """Finishing TTS must rearm Alex whether the server keeps or closes WS."""
    monkeypatch.setenv("G1_XIAOZHI_DB", str(tmp_path / "second-alex.sqlite3"))
    monkeypatch.setenv("G1_ENV", "development")
    monkeypatch.setenv("G1_XIAOZHI_WAKE_WORD_MODE", "1")
    monkeypatch.setenv("G1_XIAOZHI_WAKE_SOURCE", "server_stt")
    monkeypatch.setenv("G1_XIAOZHI_REQUIRE_WAKE_WORD", "1")
    monkeypatch.setattr(identity, "get_device_id", lambda: "02:11:22:33:44:55")
    monkeypatch.setattr(robot_audio, "get_audio", lambda: {
        "mic_streaming": True, "mic_packets": 1,
        "native_asr": {"subscribed": False, "message_count": 0},
    })
    monkeypatch.setattr(robot_audio, "latest_asr_sequence", lambda: 0)
    def no_asr(_seq, _timeout):
        time.sleep(0.03)
        return None

    monkeypatch.setattr(robot_audio, "wait_asr_message", no_asr)
    monkeypatch.setattr(robot_audio, "set_xiaozhi_playback_active", lambda _active: None)
    monkeypatch.setattr(robot_audio, "is_xiaozhi_playback_active", lambda: False)
    monkeypatch.setattr(robot_audio, "stop_xiaozhi_playback", lambda: None)
    monkeypatch.setattr(robot_audio, "xiaozhi_playback_frame",
                        lambda pcm, _rate: {"ok": True, "bytes": len(pcm)})
    beeps = []
    monkeypatch.setattr(robot_audio, "play_xiaozhi_finished_beep",
                        lambda: beeps.append("end") or {"ok": True, "duration_s": 0})
    manager = ConnectionManager()
    arms = []

    async def fake_start(_key, state, _ws, **kwargs):
        arms.append((state["status"].get("session_id"), kwargs))

    async def fake_stop(*_args):
        return None

    monkeypatch.setattr(manager, "_start_robot_input", fake_start)
    monkeypatch.setattr(manager, "_stop_robot_input", fake_stop)
    encoder = OpusEncoder(24000, 1)
    packet = encoder.encode(struct.pack("<h", 4000) * 1440, 1440)
    encoder.close()

    async def run():
        accepted = 0
        send_answer = asyncio.Event()

        async def server_handler(ws):
            nonlocal accepted
            accepted += 1
            await ws.recv()
            await ws.send(json.dumps({
                "type": "hello", "transport": "websocket", "session_id": f"turn-{accepted}",
                "audio_params": {"format": "opus", "sample_rate": 24000,
                                 "channels": 1, "frame_duration": 60},
            }))
            if accepted == 1:
                await send_answer.wait()
                await ws.send(json.dumps({"type": "tts", "state": "start"}))
                await ws.send(packet)
                if send_tts_stop:
                    await ws.send(json.dumps({"type": "tts", "state": "stop"}))
                if server_closes_after_reply:
                    await ws.close(code=1000)
                else:
                    await ws.wait_closed()
            else:
                await ws.wait_closed()

        server = await websockets.serve(server_handler, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        row = storage.save_profile({
            "name": "two turns", "device_id": "02:11:22:33:44:55",
            "websocket_url": f"ws://127.0.0.1:{port}", "auto_reconnect": True,
        })
        try:
            await manager.connect(row["id"])
            for _ in range(100):
                if manager.status(row["id"])["state"] == "READY":
                    break
                await asyncio.sleep(0.02)
            assert manager.status(row["id"])["state"] == "READY"
            state = manager._connections[str(row["id"])]
            state.update(awaiting_wake_word=False, wake_command_active=True,
                         wake_command_transcript_seen=True, wake_probe_rejected=False,
                         wake_word_detected=True, suppress_tts=False)
            send_answer.set()
            expected_session = "turn-2" if server_closes_after_reply else "turn-1"
            for _ in range(100):
                status = manager.status(row["id"])
                expected_connections = 2 if server_closes_after_reply else 1
                if (accepted >= expected_connections and status["state"] == "READY"
                        and state.get("followup_pending")
                        and any(session == expected_session and not options.get("probe")
                                for session, options in arms)):
                    break
                await asyncio.sleep(0.04)
            assert accepted == expected_connections
            assert manager.status(row["id"])["state"] == "READY"
            assert manager.status(row["id"])["wake_detector"]["source"] == "xiaozhi_server_stt"
            assert any(session == expected_session and not options.get("probe")
                       for session, options in arms)
            assert state["followup_pending"] is True
            assert state["wake_word_detected"] is True
            assert beeps == []
            state["followup_deadline"] = asyncio.get_running_loop().time() - 1
            await manager._robot_input_loop(str(row["id"]), state, state["ws"], object(),
                                            start_sequence=0)
            assert beeps == ["end"]
            assert state["awaiting_wake_word"] is True
            assert state["followup_pending"] is False
            for _ in range(20):
                if any(session == expected_session and options.get("probe")
                       for session, options in arms):
                    break
                await asyncio.sleep(0.04)
            assert any(session == expected_session and options.get("probe")
                       for session, options in arms)
            assert manager.status(row["id"])["audio"]["robot_audio_frames_accepted"] >= 1
            reconnects = [e for e in manager.events(row["id"]) if e["type"] == "reconnect"]
            if server_closes_after_reply:
                assert reconnects and reconnects[-1]["delay_s"] <= 1.0
            else:
                assert not reconnects
        finally:
            await manager.shutdown()
            server.close()
            await server.wait_closed()

    asyncio.run(run())


def test_old_wake_rearm_timer_does_not_open_mic_during_tts(monkeypatch):
    manager = ConnectionManager()
    starts = []
    state = {"wake_rearm_generation": 2, "wake_abort_pending": True,
             "tts_in_progress": True, "awaiting_wake_word": False}
    manager._connections["profile"] = state

    async def start(*_args, **_kwargs):
        starts.append(True)

    monkeypatch.setattr(manager, "_start_robot_input", start)
    asyncio.run(manager._wake_rearm_after_abort("profile", state, object(), 2, 0))
    assert starts == []
    assert state["wake_abort_pending"] is False
    assert manager.events("profile")[0]["type"] == "stale_wake_rearm_ignored_during_tts"


def test_stt_timeout_and_mic_start_do_not_interrupt_an_accepted_answer(monkeypatch):
    manager = ConnectionManager()
    state = {"tts_in_progress": True, "stt_deadline": 1.0,
             "status": {"audio_state": "SPEAKING"}}

    async def run():
        assert not await manager._expire_stt_wait("profile", state, object(), 100)
        await manager._start_robot_input("profile", state, object(), cue=True)

    asyncio.run(run())
    assert state["status"]["audio_state"] == "SPEAKING"
    assert state["stt_deadline"] is None
    assert manager.events("profile")[0]["type"] == "mic_start_deferred_during_tts"


def test_local_wake_receives_quiet_word_tail_instead_of_dropping_it(monkeypatch):
    from xiaozhi.offline_wake import OfflineWakeService
    received = []

    class Detector:
        def feed(self, pcm):
            received.append(pcm)
            return len(received) == 2

    async def inline_thread(function, *args):
        return function(*args)

    monkeypatch.setattr(asyncio, "to_thread", inline_thread)
    service = OfflineWakeService()

    async def run():
        state = [0.0, 0.0]
        assert not await service._detect_frame(Detector(), struct.pack("<h", 2000) * 512, state)
        assert await service._detect_frame(Detector(), bytes(1024), state)

    asyncio.run(run())
    assert len(received) == 2
    assert service.diagnostics()["frames_processed"] == 2
    assert service.diagnostics()["last_frame_age_s"] < 1


def test_naturally_drained_answer_releases_audiohub_stream_before_next_cue(monkeypatch):
    manager = ConnectionManager()
    order = []

    async def inline_thread(function, *args):
        return function(*args)

    monkeypatch.setattr(asyncio, "to_thread", inline_thread)
    monkeypatch.setattr(robot_audio, "is_xiaozhi_playback_active", lambda: True)
    monkeypatch.setattr(robot_audio, "stop_xiaozhi_playback", lambda: order.append("release_stream"))
    monkeypatch.setattr("xiaozhi.connection_manager.xiaozhi_speaker_tail_ms", lambda: 0)
    asyncio.run(manager._stop_robot_playback("profile", immediate=False))
    assert order == ["release_stream"]
    assert manager.events("profile")[0]["type"] == "robot_audio_tail_drained"


def test_late_tts_cannot_end_a_new_question_or_clear_its_stt_deadline(tmp_path, monkeypatch):
    monkeypatch.setenv("G1_XIAOZHI_DB", str(tmp_path / "late-tts.sqlite3"))
    monkeypatch.setenv("G1_ENV", "development")
    monkeypatch.setattr(identity, "get_device_id", lambda: "02:11:22:33:44:55")
    manager = ConnectionManager()
    ready_to_send = asyncio.Event()

    async def no_mic(*_args, **_kwargs):
        return None

    monkeypatch.setattr(manager, "_start_robot_input", no_mic)
    monkeypatch.setattr(manager, "_stop_robot_input", no_mic)
    monkeypatch.setattr(manager, "_start_wake_monitor", lambda *_args: None)

    async def run():
        async def server(ws):
            await ws.recv()
            await ws.send(json.dumps({"type": "hello", "transport": "websocket",
                                      "session_id": "late-test"}))
            await ready_to_send.wait()
            # These are delayed markers from the preceding aborted answer.
            await ws.send(json.dumps({"type": "tts", "state": "start"}))
            await ws.send(json.dumps({"type": "tts", "state": "stop"}))
            await ws.wait_closed()

        handle = await websockets.serve(server, "127.0.0.1", 0)
        port = handle.sockets[0].getsockname()[1]
        row = storage.save_profile({"name": "late answer test",
                                    "device_id": "02:11:22:33:44:55",
                                    "websocket_url": f"ws://127.0.0.1:{port}",
                                    "auto_reconnect": False})
        try:
            await manager.connect(row["id"])
            for _ in range(100):
                if manager.status(row["id"])["state"] == "READY":
                    break
                await asyncio.sleep(.02)
            state = manager._connections[str(row["id"])]
            deadline = asyncio.get_running_loop().time() + 20
            state.update(wake_word_mode=True, awaiting_wake_word=False,
                         wake_command_active=True, wake_command_speech_started=True,
                         wake_command_transcript_seen=False, turn_blocked=False,
                         stt_deadline=deadline)
            state["status"]["audio_state"] = "LISTENING"
            ready_to_send.set()
            for _ in range(100):
                ignored = [e for e in manager.events(row["id"])
                           if e["type"] == "stale_tts_ignored_before_transcript"]
                if len(ignored) == 2:
                    break
                await asyncio.sleep(.02)
            assert len(ignored) == 2
            assert state["status"]["audio_state"] == "LISTENING"
            assert state["stt_deadline"] == deadline
            assert state["wake_command_active"] is True
            assert state["wake_command_speech_started"] is True
        finally:
            await manager.shutdown()
            handle.close()
            await handle.wait_closed()

    asyncio.run(run())


def test_offline_wake_profile_lookup_does_not_block_audio_loop(monkeypatch):
    import threading
    from xiaozhi import offline_wake

    entered, finished = threading.Event(), threading.Event()

    class Detector:
        def close(self):
            pass

    def slow_profiles():
        entered.set()
        time.sleep(0.15)  # Simulate SQLite waiting on a lock or storage.
        finished.set()
        return []

    monkeypatch.setattr(offline_wake, "KeywordDetector", Detector)
    monkeypatch.setattr(offline_wake.storage, "list_profiles", slow_profiles)
    monkeypatch.setattr(offline_wake.robot_audio, "latest_mic_frame_sequence", lambda: 0)

    async def run():
        task = asyncio.create_task(offline_wake.OfflineWakeService()._run())
        try:
            while not entered.is_set():
                await asyncio.sleep(0.001)
            # An unrelated audio coroutine can run while the DB call is busy.
            assert not finished.is_set()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())


def test_wake_configuration_is_not_read_again_for_each_mic_packet(monkeypatch):
    from xiaozhi.offline_wake import OfflineWakeService
    reads = []
    monkeypatch.setattr(storage, "list_profiles", lambda: reads.append(1) or [{"id": "p"}])

    async def run():
        service = OfflineWakeService()
        for _ in range(100):
            assert await service._profiles_for_wake() == [{"id": "p"}]
        assert len(reads) == 1
        service._profile_refresh_at = 0.0
        await service._profiles_for_wake()
        assert len(reads) == 2

    asyncio.run(run())


def test_wake_reports_gaps_in_consumed_pcm_sequence():
    from xiaozhi.offline_wake import OfflineWakeService
    service = OfflineWakeService()
    for sequence in [100, 101, 105, 106]:
        service._track_mic_sequence(sequence)
    assert service.diagnostics()["mic_frames_skipped"] == 3
