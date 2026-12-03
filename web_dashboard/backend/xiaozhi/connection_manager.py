import asyncio
import audioop
from array import array
from collections import deque
import json
import os
import random
import re
import unicodedata
from datetime import datetime, timezone
from urllib.parse import urlparse

import websockets

from . import storage
from .audio import OpusDecoder, OpusEncoder
from .mcp import dispatcher, registry
from .protocol import CLIENT_HELLO, authorization_header, decode_text, negotiated_audio_params, valid_server_hello
from .provisioning import validate_outbound_url
from .speech_filter import hallucination_match
from .identity import synchronize_profile_device_id
from drivers import audio as robot_audio

SPEAKER_BATCH_FRAMES = 12  # 720 ms per AudioHub RPC; reduce small-call timeout pressure.
SPEAKER_LEAD_S = 0.35  # Bounded audio queued ahead of playback; not added per batch.
SPEAKER_PARTIAL_FLUSH_S = 0.18  # Let bursty 60 ms frames form a useful PCM batch.
SPEAKER_DRAIN_TIMEOUT_S = 5.0
SPEAKER_QUEUE_FRAMES = 64  # Bound queued TTS to 3.84 s instead of allowing stale speech to pile up.
MCP_MAX_PENDING = 16  # Bound tool discovery bursts without blocking audio frames.


def _iso():
    return datetime.now(timezone.utc).isoformat()


def _is_normal_session_close(exc):
    """Recognize normal Xiaozhi turn closes across websockets error formats."""
    for candidate in (exc, getattr(exc, "rcvd", None), getattr(exc, "sent", None)):
        if candidate is None:
            continue
        code = candidate if isinstance(candidate, int) else getattr(candidate, "code", None)
        if code in {1000, 1005}:
            return True
    message = str(exc)
    return bool(re.search(r"(?:code\s*=\s*|(?:received|sent)\s+)(?:1000|1005)\b", message))


def _high_pass_pcm16(payload, state, sample_rate=16000, cutoff_hz=180.0):
    """Remove low-frequency motor/ fan hum from the Xiaozhi mic path.

    This is a stateful one-pole high-pass filter.  State is kept across UDP
    packets so packet boundaries do not create clicks.  It is deliberately
    applied only before Xiaozhi Opus encoding; the dashboard's raw mic stream
    remains untouched.
    """
    if not payload or len(payload) < 2:
        return payload
    samples = array("h")
    samples.frombytes(payload[: len(payload) - (len(payload) % 2)])
    dt = 1.0 / sample_rate
    rc = 1.0 / (2.0 * 3.141592653589793 * cutoff_hz)
    alpha = rc / (rc + dt)
    previous_x, previous_y = state
    for index, value in enumerate(samples):
        current_y = alpha * (previous_y + value - previous_x)
        if current_y > 32767:
            current_y = 32767
        elif current_y < -32768:
            current_y = -32768
        samples[index] = int(current_y)
        previous_x, previous_y = value, current_y
    state[0], state[1] = previous_x, previous_y
    return samples.tobytes()


def validate_url(url):
    parsed = urlparse(url)
    try:
        validate_outbound_url(url, websocket=True)
    except Exception as exc:
        if not isinstance(exc, ValueError):
            raise ValueError(str(exc)) from exc
        raise
    production = os.environ.get("G1_ENV", "production").lower() == "production"
    if production and parsed.scheme != "wss" and parsed.hostname not in {"localhost", "127.0.0.1"}:
        raise ValueError("production Xiaozhi connections require wss://")


def xiaozhi_cushion_ms():
    raw = os.environ.get("TRACK_BUFFER_MS", os.environ.get("G1_XIAOZHI_CUSHION_MS", "400"))
    try:
        return max(0, min(1000, int(raw)))
    except ValueError:
        return 400


def xiaozhi_speaker_tail_ms():
    """Allow AudioHub's last accepted PCM block to finish on the robot."""
    try:
        return max(0, min(1500, int(os.environ.get("G1_XIAOZHI_SPEAKER_TAIL_MS", "500"))))
    except ValueError:
        return 500


def wake_word_in_text(text, wake_word=None):
    """Match the configured word as a transcript token, not a substring."""
    value = _wake_tokens(text)
    for word in _wake_aliases(wake_word):
        if any(value[index:index + len(word)] == word
               for index in range(len(value) - len(word) + 1)):
            return True
    return False


def _wake_tokens(value):
    normalized = unicodedata.normalize("NFKD", str(value or "").casefold())
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    return re.findall(r"[a-z0-9]+", normalized)


def _wake_aliases(wake_word):
    word = _wake_tokens(wake_word or os.environ.get("G1_XIAOZHI_WAKE_WORD", "Alex"))
    # English/Vietnamese ASR commonly writes the spoken name in these forms.
    # Keep the list small and token-bound to avoid waking on other sentences.
    if word == ["alex"]:
        return (word, ["alec"], ["aleks"], ["alexa"],
                ["a", "lex"], ["a", "lec"], ["a", "lech"])
    return (word,) if word else ()


def wake_word_only(text, wake_word=None):
    """Allow a short polite wrapper around the wake word, but not a command."""
    tokens = _wake_tokens(text)
    # ASR commonly adds a short call such as “Alex ơi”. Any substantive words
    # mean the user already included a command, so keep that turn intact.
    fillers = {"oi", "hey", "hello", "hi", "nghe", "toi", "please"}
    for wake in _wake_aliases(wake_word):
        for index in range(len(tokens) - len(wake) + 1):
            if tokens[index:index + len(wake)] == wake:
                surrounding = tokens[:index] + tokens[index + len(wake):]
                if all(token in fillers for token in surrounding):
                    return True
    return False


def wake_word_mode_enabled():
    return os.environ.get("G1_XIAOZHI_WAKE_WORD_MODE", "1").strip().lower() not in {
        "0", "false", "no", "off"
    }


def wake_abort_grace_s():
    try:
        value = int(os.environ.get("G1_XIAOZHI_WAKE_ABORT_GRACE_MS", "700"))
        return max(100, min(3000, value)) / 1000
    except ValueError:
        return 0.7


def require_wake_word_for_tts():
    """Text transcript wake gating is opt-in for manual listen sessions."""
    return os.environ.get("G1_XIAOZHI_REQUIRE_WAKE_WORD", "0").strip().lower() in {
        "1", "true", "yes", "on"
    }


def should_suppress_tts(*, hallucination_blocked, require_wake_word, wake_word_detected):
    return bool(hallucination_blocked or (require_wake_word and not wake_word_detected))


def speech_gate_config():
    try:
        maximum = max(5.0, min(30.0, float(os.environ.get("G1_XIAOZHI_MAX_UTTERANCE_S", "15"))))
    except ValueError:
        maximum = 15.0
    return maximum


def wake_listen_timeout_s():
    try:
        return max(3.0, min(30.0, float(os.environ.get("G1_XIAOZHI_WAKE_LISTEN_TIMEOUT_S", "10"))))
    except ValueError:
        return 10.0


def followup_window_s():
    """Time to answer the assistant without repeating Alex after a reply."""
    try:
        return max(5.0, min(30.0, float(os.environ.get("G1_XIAOZHI_FOLLOWUP_WINDOW_S", "20"))))
    except ValueError:
        return 20.0


def rearm_hallucinated_followup(state, now):
    """Preserve one valid follow-up after a false server transcript."""
    if not (state.get("wake_word_mode") and state.get("followup_turn_active")
            and state.get("hallucination_retry_count", 0) < 1):
        state["followup_turn_active"] = False
        return False
    state["followup_turn_active"] = False
    state["hallucination_retry_count"] = 1
    state.update(awaiting_wake_word=False,
                 wake_command_active=True,
                 wake_command_speech_started=False,
                 wake_command_transcript_seen=False,
                 wake_input_speech_started=False,
                 wake_probe_rejected=False,
                 wake_word_detected=True,
                 followup_pending=True,
                 followup_deadline=now + followup_window_s(),
                 turn_blocked=True,
                 hallucination_rearm_pending=True)
    state["status"]["audio_state"] = "FOLLOWUP_LISTENING"
    return True


class ConnectionManager:
    def __init__(self):
        self._connections = {}
        self._events = {}
        self._event_sequences = {}
        self._lock = asyncio.Lock()
        self._offline_wake_pending = set()

    def events(self, profile_id):
        return list(self._events.get(str(profile_id), []))[-100:]

    def status(self, profile_id):
        state = self._connections.get(str(profile_id))
        if not state:
            from .offline_wake import service
            audio_status = robot_audio.get_audio()
            mic_ready = bool(audio_status.get("mic_streaming")) and not self._mic_signal_missing(audio_status)
            wake_ready = service.available and mic_ready
            return {"profile_id": str(profile_id), "state": "DISCONNECTED", "reconnect_count": 0,
                    "audio_state": "WAITING_FOR_WAKE_WORD" if wake_ready else "NO_MIC_SIGNAL"
                                   if service.available else "IDLE",
                    "wake_word": os.environ.get("G1_XIAOZHI_WAKE_WORD", "Alex"),
                    "wake_detector_ready": wake_ready,
                    "wake_detector": {"source": "local_pocketsphinx", "available": wake_ready,
                                      "word": os.environ.get("G1_XIAOZHI_WAKE_WORD", "Alex"),
                                      "error": service.error, "last_wake_at": service.last_wake_at,
                                      "local": service.diagnostics()},
                    "robot_mic": {"receiving_pcm": bool(audio_status.get("mic_streaming")),
                                  "signal_present": mic_ready,
                                  "packets": audio_status.get("mic_packets", 0),
                                  "last_packet_age_s": audio_status.get("mic_age_s"),
                                  "last_nonzero_age_s": audio_status.get("mic_last_nonzero_age_s"),
                                  "rms": audio_status.get("mic_last_packet_rms"),
                                  "capturing_locally": wake_ready,
                                  "uploading_speech": False},
                    "audio": {"packets_sent": 0, "packets_received": 0}}
        result = dict(state["status"])
        result["audio"] = dict(state["metrics"])
        audio_status = robot_audio.get_audio()
        native_asr = audio_status.get("native_asr", {})
        asr_recent = self._native_asr_recent(native_asr)
        mic_signal_missing = self._mic_signal_missing(audio_status)
        mic_task = state.get("robot_audio_task")
        wake_source = state.get("wake_source", "unavailable")
        if wake_source == "unitree_rt_audio_msg":
            wake_available = asr_recent
        elif wake_source == "xiaozhi_server_stt":
            wake_available = bool(audio_status.get("mic_streaming")) and not mic_signal_missing
        elif wake_source == "local_pocketsphinx":
            from .offline_wake import service as offline_wake
            wake_available = (offline_wake.available and bool(audio_status.get("mic_streaming"))
                              and not mic_signal_missing)
        else:
            wake_available = False
        result["robot_mic"] = {
            "receiving_pcm": bool(audio_status.get("mic_streaming")),
            "signal_present": bool(audio_status.get("mic_streaming")) and not mic_signal_missing,
            "packets": audio_status.get("mic_packets", 0),
            "last_packet_age_s": audio_status.get("mic_age_s"),
            "last_nonzero_age_s": audio_status.get("mic_last_nonzero_age_s"),
            "rms": audio_status.get("mic_last_packet_rms"),
            "capturing_locally": bool(mic_task and not mic_task.done()) or (
                wake_source == "local_pocketsphinx" and wake_available
                and result.get("state") == "DISCONNECTED"
            ),
            "uploading_speech": bool(state["metrics"].get("mic_gate_open")),
        }
        result["wake_detector"] = {
            "source": wake_source,
            "word": state.get("wake_word"),
            "available": wake_available,
            "asr_subscribed": bool(native_asr.get("subscribed")),
            "asr_receiving": asr_recent,
            "message_count": native_asr.get("message_count", 0),
            "last_message_age_s": native_asr.get("last_message_age_s"),
            "last_message_at": native_asr.get("last_message_at"),
            "error": native_asr.get("error"),
            "last_wake_at": state.get("last_wake_at"),
        }
        if wake_source == "local_pocketsphinx":
            result["wake_detector"]["local"] = offline_wake.diagnostics()
        if state.get("wake_word_mode"):
            result["wake_detector_ready"] = (
                result["wake_detector"]["available"]
                and (result.get("state") == "READY" or (
                    result.get("state") == "DISCONNECTED"
                    and wake_source == "local_pocketsphinx"
                ))
            )
            if (result.get("state") == "DISCONNECTED"
                    and result["wake_detector_ready"]):
                result["audio_state"] = "WAITING_FOR_WAKE_WORD"
            if (result.get("audio_state") == "NO_MIC_SIGNAL"
                    and result["wake_detector_ready"]
                    and state.get("wake_source") == "xiaozhi_server_stt"):
                result["audio_state"] = "DETECTING_WAKE_WORD"
        if (wake_source == "xiaozhi_server_stt" and mic_signal_missing
                and result.get("audio_state") in {
                    "DETECTING_WAKE_WORD", "WAITING_FOR_WAKE_WORD", "WAKE_WORD_UNAVAILABLE"
                }):
            result["audio_state"] = "NO_MIC_SIGNAL"
            result["wake_detector_ready"] = False
        return result

    @staticmethod
    def _native_asr_recent(native_asr):
        age = native_asr.get("last_message_age_s")
        return bool(native_asr.get("subscribed") and age is not None and age <= 60)

    @staticmethod
    def _mic_signal_missing(audio_status):
        """Packets can arrive while the G1 sends digital silence (all zero PCM)."""
        if not audio_status.get("mic_streaming") or audio_status.get("mic_packets", 0) < 50:
            return False
        age = audio_status.get("mic_last_nonzero_age_s")
        return age is None or age > 3.0

    async def _arm_wake_input(self, key, state, ws, *, cue=False):
        """Prefer local Alex detection; use remote STT only as a fallback."""
        if (getattr(ws, "close_code", None) is not None
                or not state.get("wake_word_mode") or not state.get("awaiting_wake_word")
                or state.get("wake_abort_pending") or state.get("wake_probe_waiting_stt")
                or state.get("wake_probe_in_flight")
                or state["status"].get("audio_state") == "SPEAKING"):
            return
        task = state.get("robot_audio_task")
        if task and not task.done():
            return
        robot_audio.set_xiaozhi_conversation_active(False)
        audio_status = robot_audio.get_audio()
        from .offline_wake import service as offline_wake
        if offline_wake.available:
            # PocketSphinx already consumes the robot PCM ring locally. Do not
            # also upload a wake probe to Xiaozhi: the probe can consume the
            # user's next utterance and wait for an STT response before the
            # real conversation microphone is opened.
            source = "local_pocketsphinx"
            mic_ready = (bool(audio_status.get("mic_streaming"))
                         and not self._mic_signal_missing(audio_status))
            source_changed = state.get("wake_source") != source
            state["wake_source"] = source
            state["status"]["wake_detector_ready"] = mic_ready
            state["status"]["audio_state"] = (
                "WAITING_FOR_WAKE_WORD" if mic_ready else "NO_MIC_SIGNAL"
            )
            if source_changed:
                self._event(key, "wake_source_changed", source=source)
            return
        native_asr = audio_status.get("native_asr", {})
        prefer_native = os.environ.get("G1_XIAOZHI_WAKE_SOURCE", "server_stt") == "native_asr"
        if prefer_native and self._native_asr_recent(native_asr):
            source = "unitree_rt_audio_msg"
            state["status"]["audio_state"] = "WAITING_FOR_WAKE_WORD"
        elif audio_status.get("mic_streaming"):
            source = "xiaozhi_server_stt"
            state["status"]["audio_state"] = (
                "NO_MIC_SIGNAL" if self._mic_signal_missing(audio_status)
                else "DETECTING_WAKE_WORD"
            )
        else:
            source = "unavailable"
            state["status"]["audio_state"] = (
                "NO_MIC_SIGNAL" if self._mic_signal_missing(audio_status)
                else "WAKE_WORD_UNAVAILABLE"
            )
        if state.get("wake_source") != source:
            state["wake_source"] = source
            self._event(key, "wake_source_changed", source=source)
        state["status"]["wake_detector_ready"] = (
            source != "unavailable" and
            (source != "xiaozhi_server_stt" or not self._mic_signal_missing(audio_status))
        )
        if source == "xiaozhi_server_stt":
            await self._start_robot_input(key, state, ws, cue=cue, probe=True)

    async def _play_finished_cue(self, key, state, *, force=False, reason=None):
        """Signal a finished turn once, including blocked/empty turns without TTS."""
        if state.get("tts_cue_played") or (not force and not state.get("wake_word_mode")):
            return
        if (not force and (not state.get("tts_drain_ok", True)
                           or (not state.get("tts_cue_eligible") and
                               state["metrics"].get("robot_audio_frames_accepted", 0)
                               <= state.get("tts_frames_accepted_start", 0)))):
            return
        state["tts_cue_played"] = True
        try:
            result = await asyncio.to_thread(robot_audio.play_xiaozhi_finished_beep)
        except Exception as exc:
            result = {"ok": False, "error": str(exc)}
        if result.get("ok"):
            self._event(key, "answer_finished_beep", reason=reason)
            await asyncio.sleep(min(1.0, max(0.0, float(result.get("duration_s") or 0))) + 0.12)
        else:
            self._event(key, "answer_finished_beep_error",
                        message=str(result.get("error") or "speaker unavailable")[:160])

    async def _finish_blocked_turn(self, key, state, ws, *, cue=False):
        """Notify the operator before resuming wake or follow-up listening."""
        await self._stop_robot_input(state)
        await self._stop_robot_playback(key)
        await self._play_finished_cue(
            key, state, force=True, reason="blocked_transcript")
        self._schedule_wake_rearm(key, state, ws, cue=cue)

    def _event(self, profile_id, kind, **data):
        key = str(profile_id)
        sequence = self._event_sequences.get(key, 0) + 1
        self._event_sequences[key] = sequence
        payload = {"seq": sequence, "timestamp": _iso(), "type": kind, **data}
        self._events.setdefault(key, []).append(payload)
        self._events[key] = self._events[key][-100:]

    def workflow_event(self, profile_id, stage, status, *, operation_id=None,
                       error_code=None, message=None, retryable=False, **data):
        self._event(profile_id, "workflow", operation_id=operation_id,
                    stage=stage, status=status, error_code=error_code,
                    message=message, retryable=retryable, **data)

    def _cancel_wake_rearm(self, state):
        task = state.get("wake_rearm_task")
        state["wake_rearm_task"] = None
        state["wake_rearm_generation"] = state.get("wake_rearm_generation", 0) + 1
        if task and not task.done():
            task.cancel()

    def _schedule_wake_rearm(self, key, state, ws, *, cue, delay_s=None):
        self._cancel_wake_rearm(state)
        generation = state["wake_rearm_generation"]
        state["wake_abort_pending"] = True
        state["wake_rearm_cue"] = bool(cue)
        state["wake_rearm_task"] = asyncio.create_task(
            self._wake_rearm_after_abort(key, state, ws, generation,
                                         wake_abort_grace_s() if delay_s is None else delay_s)
        )

    async def _wake_rearm_after_abort(self, key, state, ws, generation, delay_s):
        try:
            await asyncio.sleep(delay_s)
            if (self._connections.get(key) is not state
                    or state.get("wake_rearm_generation") != generation
                    or not state.get("wake_abort_pending")):
                return
            cue = state.get("wake_rearm_cue", False)
            state["wake_abort_pending"] = False
            state["wake_rearm_task"] = None
            state["wake_probe_in_flight"] = False
            state["hallucination_rearm_pending"] = False
            if state.get("tts_in_progress"):
                # An older abort timer must not reopen the mic during a new,
                # accepted answer. Its own tts/stop will start follow-up.
                self._event(key, "stale_wake_rearm_ignored_during_tts")
                return
            if state.get("awaiting_wake_word"):
                await self._arm_wake_input(key, state, ws, cue=cue)
            else:
                await self._start_robot_input(key, state, ws, cue=cue)
                if state.get("hallucination_blocked"):
                    self._event(key, "manual_listening_resumed_after_hallucination")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._event(key, "wake_word_rearm_error", message=str(exc)[:160])

    def _start_wake_monitor(self, key, state, ws):
        """Keep robot-native ASR subscribed while Xiaozhi is not receiving PCM."""
        task = state.get("wake_monitor_task")
        if task is not None and not task.done():
            return
        state["wake_monitor_task"] = asyncio.create_task(
            self._wake_monitor_loop(key, state, ws),
            name=f"xiaozhi-wake-{key}",
        )

    async def _stop_wake_monitor(self, state):
        task = state.get("wake_monitor_task")
        state["wake_monitor_task"] = None
        if task and task is not asyncio.current_task():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _expire_stt_wait(self, key, state, ws, now):
        """Return to Alex standby if a completed question gets no server reply."""
        deadline = state.get("stt_deadline")
        if state.get("tts_in_progress"):
            state["stt_deadline"] = None
            return False
        if deadline is None or now < deadline:
            return False
        state["stt_deadline"] = None
        if (not state.get("wake_word_mode") or not state.get("wake_command_active")
                or state.get("wake_command_transcript_seen")):
            return False
        self._event(key, "stt_response_timeout", timeout_s=20)
        state.update(awaiting_wake_word=True, wake_command_active=False,
                     wake_command_speech_started=False,
                     wake_input_speech_started=False,
                     wake_probe_rejected=True, suppress_tts=True,
                     turn_blocked=True)
        try:
            await self._send_ws(state, ws, json.dumps({
                "session_id": state["status"].get("session_id"),
                "type": "abort", "reason": "stt_response_timeout",
            }))
        except Exception:
            pass
        await self._play_finished_cue(key, state, force=True, reason="stt_response_timeout")
        self._schedule_wake_rearm(key, state, ws, cue=False)
        return True

    async def _wake_monitor_loop(self, key, state, ws):
        sequence = robot_audio.latest_asr_sequence()
        while self._connections.get(key) is state and state.get("ws") is ws:
            await self._expire_stt_wait(key, state, ws, asyncio.get_running_loop().time())
            if (state.get("wake_probe_waiting_stt")
                    and asyncio.get_running_loop().time() >= state.get("wake_probe_deadline", float("inf"))):
                state.update(wake_probe_waiting_stt=False,
                             wake_input_speech_started=False,
                             wake_probe_in_flight=False)
                self._event(key, "wake_probe_stt_timeout")
                try:
                    await self._send_ws(state, ws, json.dumps({
                        "session_id": state["status"].get("session_id"),
                        "type": "abort", "reason": "wake_probe_timeout",
                    }))
                except Exception:
                    pass
                self._schedule_wake_rearm(key, state, ws, cue=False)
            if state.get("awaiting_wake_word"):
                await self._arm_wake_input(key, state, ws)
            message = await asyncio.to_thread(robot_audio.wait_asr_message, sequence, 0.5)
            if message is None:
                continue
            sequence, text, _observed_at = message
            if (state.get("wake_source") != "unitree_rt_audio_msg"
                    and state["status"].get("audio_state") not in {
                        "PROCESSING", "PROCESSING_WAKE_WORD"
                    }):
                continue
            if not wake_word_only(text, state.get("wake_word")):
                continue

            now = asyncio.get_running_loop().time()
            if now - state.get("wake_last_trigger_mono", 0.0) < 2.0:
                continue
            if state.get("wake_abort_pending"):
                continue
            if state.get("robot_audio_task") and not state["robot_audio_task"].done():
                # Ignore the G1 ASR's duplicate transcript while the same PCM
                # turn is already being sent to Xiaozhi.
                continue
            if (robot_audio.get_play_state().get("playing")
                    or robot_audio.is_xiaozhi_playback_active()
                    or state["status"].get("audio_state") == "SPEAKING"):
                self._event(key, "wake_word_ignored_during_playback")
                continue
            if now < state.get("wake_ignore_until_mono", 0.0):
                self._event(key, "wake_word_ignored_after_playback")
                continue

            state["wake_last_trigger_mono"] = now
            state["last_wake_at"] = _iso()
            processing = state["status"].get("audio_state") in {
                "PROCESSING", "PROCESSING_WAKE_WORD"
            }
            state.update(awaiting_wake_word=False,
                         wake_command_active=True,
                         offline_wake_turn=True,
                         wake_command_speech_started=False,
                         wake_command_transcript_seen=False,
                         wake_input_speech_started=False,
                         wake_probe_rejected=False,
                         wake_probe_in_flight=False,
                         wake_word_detected=True,
                         turn_blocked=processing,
                         hallucination_blocked=False,
                         suppress_tts=True)
            state["status"]["audio_state"] = "WAKE_WORD_ACCEPTED"
            self._event(key, "wake_word_accepted", source="unitree_rt_audio_msg",
                        word=state.get("wake_word"), interrupted_processing=processing)

            if processing:
                # A new wake phrase during the server's thinking phase starts
                # a fresh request instead of being lost behind the old turn.
                try:
                    await self._send_ws(state, ws, json.dumps({
                        "session_id": state["status"].get("session_id"),
                        "type": "abort", "reason": "local_wake_word",
                    }, separators=(",", ":")))
                    self._event(key, "wake_word_interrupted_processing")
                except Exception as exc:
                    self._event(key, "wake_word_abort_error", message=str(exc)[:160])
                self._schedule_wake_rearm(key, state, ws, cue=True,
                                          delay_s=wake_abort_grace_s())
                continue

            try:
                await self._start_robot_input(key, state, ws, cue=True)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                state["status"]["audio_state"] = "ERROR"
                state["metrics"]["audio_errors"] += 1
                self._event(key, "wake_word_start_error", message=str(exc)[:160])

    async def _handle_wake_word_transcript(self, key, state, ws, text):
        """Use server STT for a wake probe, then arm the next spoken turn."""
        if not state.get("wake_word_mode") or not state.get("awaiting_wake_word"):
            return False
        if state.get("wake_probe_in_flight"):
            self._event(key, "wake_probe_duplicate_ignored")
            return True
        state["wake_probe_waiting_stt"] = False

        detected = wake_word_in_text(text, state.get("wake_word"))
        if detected and not wake_word_only(text, state.get("wake_word")):
            # “Alex, do X” is already a complete request. Do not throw away
            # the command just to force a second turn.
            state.update(awaiting_wake_word=False, wake_command_active=True,
                         wake_command_speech_started=True,
                         wake_command_transcript_seen=True, wake_word_detected=True,
                         wake_probe_in_flight=False, wake_probe_rejected=False,
                         suppress_tts=False)
            state["last_wake_at"] = _iso()
            self._event(key, "wake_word_command_in_same_turn",
                        word=state.get("wake_word"))
            return False

        state["wake_probe_in_flight"] = True
        state["suppress_tts"] = True
        state["wake_probe_rejected"] = True
        state["status"]["audio_state"] = "PROCESSING_WAKE_WORD"
        if detected:
            state.update(awaiting_wake_word=False, wake_command_active=True,
                         wake_command_speech_started=False,
                         wake_command_transcript_seen=False, wake_word_detected=True,
                         offline_wake_turn=True)
            self._event(key, "wake_word_accepted", word=state.get("wake_word"))
            state["last_wake_at"] = _iso()
            cue = True
        else:
            state.update(awaiting_wake_word=True, wake_command_active=False,
                         wake_command_speech_started=False,
                         wake_command_transcript_seen=False, wake_word_detected=False)
            self._event(key, "wake_word_not_detected", word=state.get("wake_word"),
                        transcript=str(text)[:160])
            cue = False

        try:
            await self._send_ws(state, ws, json.dumps({
                "session_id": state["status"].get("session_id"),
                "type": "abort", "reason": "wake_word_probe" if detected else "wake_word_required",
            }, separators=(",", ":")))
            self._event(key, "wake_probe_aborted", matched=detected)
        except Exception as exc:
            self._event(key, "wake_probe_abort_error", message=str(exc)[:160])

        await self._stop_robot_input(state)
        self._schedule_wake_rearm(key, state, ws, cue=cue)
        return True

    async def connect(self, profile_id, *, wake_word_mode=None):
        key = str(profile_id)
        async with self._lock:
            state = self._connections.get(key)
            if state and not state["task"].done():
                return self.status(profile_id)
            row = storage.get_profile(profile_id)
            if not row:
                raise KeyError("profile not found")
            row = synchronize_profile_device_id(profile_id, row)
            validate_url(row["websocket_url"])
            configured_wake_word_mode = (
                wake_word_mode_enabled() if wake_word_mode is None else bool(wake_word_mode)
            )
            state = {
                "task": asyncio.create_task(self._run(row)), "ws": None, "subscribers": {},
                "audio_owner": None, "audio_buffer": bytearray(), "decoder": None,
                "downlink_buffer": deque(), "downlink_first_at": None,
                "downlink_ready": False,
                # Decoded TTS is queued separately from the websocket reader.
                # PlayStream may take longer than one 60 ms Opus frame; doing
                # it inline made the reader stall and caused gaps/early TTS
                # termination.  The worker is the only writer of the G1
                # speaker stream, preserving packet order.
                "downlink_play_queue": None, "downlink_play_task": None,
                "ws_send_lock": asyncio.Lock(),
                "robot_audio_task": None, "robot_encoder": None,
                "robot_input_lock": asyncio.Lock(),
                "wake_monitor_task": None,
                "wake_source": "unavailable",
                "tts_audio_received": False,
                "tts_cue_played": False,
                "tts_drain_ok": True,
                "tts_cue_eligible": False,
                "tts_frames_accepted_start": 0,
                "response_seen_this_connection": False,
                "pending_completion_beep": False,
                "followup_pending": False,
                "followup_deadline": None,
                "followup_turn_active": False,
                "hallucination_retry_count": 0,
                "ready_since_mono": None,
                "status": {"profile_id": key, "state": "CONNECTING", "session_id": None,
                            "server_audio_params": None, "connected_at": None, "last_error": None,
                            "reconnect_count": 0, "audio_state": "IDLE",
                            "wake_word": os.environ.get("G1_XIAOZHI_WAKE_WORD", "Alex"),
                            "wake_word_mode": configured_wake_word_mode,
                            "wake_detector_ready": False},
                "metrics": {"packets_sent": 0, "packets_received": 0, "dropped_frames": 0,
                            "mic_packets_skipped": 0,
                            "audio_errors": 0, "queue_depth": 0, "upstream_sample_rate": 16000,
                            "downstream_sample_rate": None, "frame_duration_ms": 60,
                            "downlink_buffer_ms": 0, "downlink_cushion_ms": xiaozhi_cushion_ms(),
                            "robot_audio_frames_accepted": 0, "robot_audio_bytes_accepted": 0,
                            "robot_audio_frames_failed": 0, "robot_audio_last_error": None,
                            "robot_audio_last_error_at": None,
                            "robot_audio_write_last_ms": None, "robot_audio_write_max_ms": 0,
                            "robot_audio_write_slow_count": 0, "robot_audio_drain_timeouts": 0,
                            "robot_audio_frames_dropped": 0,
                            "speaker_queue_depth": 0, "mic_stale_frames_discarded": 0,
                            "mic_rms_last": None, "mic_noise_floor": None,
                            "mic_voice_threshold": None, "mic_gate_open": False},
                "wake_word": os.environ.get("G1_XIAOZHI_WAKE_WORD", "Alex"),
                "wake_word_mode": configured_wake_word_mode,
                "wake_word_mode_configured": configured_wake_word_mode,
                "awaiting_wake_word": configured_wake_word_mode,
                "wake_command_active": False,
                "wake_command_speech_started": False,
                "wake_command_transcript_seen": False,
                "wake_input_speech_started": False,
                "wake_probe_rejected": configured_wake_word_mode,
                "wake_probe_in_flight": False,
                "wake_probe_waiting_stt": False,
                "wake_probe_deadline": None,
                "wake_abort_pending": False,
                "wake_rearm_cue": False,
                "wake_rearm_generation": 0,
                "wake_rearm_task": None,
                "wake_last_trigger_mono": 0.0,
                "wake_ignore_until_mono": 0.0,
                "last_wake_at": None,
                "require_wake_word": require_wake_word_for_tts(),
                "wake_word_detected": False,
                "suppress_tts": False,
                "hallucination_blocked": False,
                "turn_blocked": False,
            }
            configured_tools = list(row.get("mcp_tools_json") and json.loads(row.get("mcp_tools_json")) or [])
            enabled_tools = [name for name in configured_tools if name in registry.tools] if row.get("mcp_enabled") else []
            state["status"]["mcp_enabled"] = bool(enabled_tools)
            state["status"]["mcp_tools"] = enabled_tools
            self._connections[key] = state
            self._event(key, "connection_attempt", device_id=row["device_id"])
            return state["status"]

    async def disconnect(self, profile_id):
        key = str(profile_id)
        async with self._lock:
            state = self._connections.pop(key, None)
            if state:
                self._cancel_wake_rearm(state)
                state["task"].cancel()
                await self._stop_robot_input(state)
                state["status"]["audio_state"] = "DISCONNECTED"
                self._event(key, "disconnect")
                robot_audio.set_xiaozhi_conversation_active(False)

    async def accept_local_wake(self, profile_id):
        """Arm the question turn after the offline decoder recognized Alex."""
        key = str(profile_id)
        state = self._connections.get(key)
        if not state or state["status"].get("state") != "READY" or not state.get("ws"):
            return False
        if not state.get("awaiting_wake_word"):
            return False
        await self._stop_robot_input(state)
        robot_audio.set_xiaozhi_conversation_active(True)
        state.update(awaiting_wake_word=False, wake_command_active=True,
                     wake_command_speech_started=False,
                     wake_command_transcript_seen=False,
                     wake_probe_rejected=False, wake_probe_in_flight=False,
                     wake_probe_waiting_stt=False, wake_word_detected=True,
                     offline_wake_turn=True,
                     last_wake_at=_iso(), turn_blocked=False,
                     hallucination_blocked=False, stt_deadline=None)
        state["status"]["audio_state"] = "WAKE_WORD_ACCEPTED"
        newly_connected = key in self._offline_wake_pending
        self._offline_wake_pending.discard(key)
        self._event(key, "wake_word_accepted", source="local_pocketsphinx",
                    word=state.get("wake_word"))
        if newly_connected:
            # Only a wake that opened a new connection gets a greeting. Keep
            # wake mode so normal TTS completion opens the follow-up window
            # and eventually returns to Alex standby after silence.
            from .one_click import send_greeting
            try:
                if await send_greeting(profile_id, preserve_wake_mode=True):
                    return True
            except Exception as exc:
                self._event(key, "greeting_error", message=str(exc)[:160])
                state["wake_command_transcript_seen"] = False
        # A local keyword is not a Xiaozhi server turn. Sending abort here on
        # a freshly handshaken socket can cancel the next listen/start (or
        # close a one-shot server session) before the spoken question arrives.
        await self._start_robot_input(key, state, state["ws"], cue=True)
        return True

    async def shutdown(self):
        async with self._lock:
            states = list(self._connections.values())
            tasks = [state["task"] for state in states]
            wake_tasks = [state["wake_rearm_task"] for state in states
                          if state.get("wake_rearm_task")]
            for state in states:
                self._cancel_wake_rearm(state)
            self._connections.clear()
            for task in tasks:
                task.cancel()
        pending = tasks + wake_tasks
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        robot_audio.set_xiaozhi_conversation_active(False)

    async def restore_auto_connections(self):
        """Restore saved Xiaozhi sessions after a backend restart.

        A browser reload is only a view reconnect; the server-owned Xiaozhi
        session must not depend on that page remaining mounted.
        """
        if os.environ.get("G1_XIAOZHI_RESTORE_ON_START", "1").lower() in {"0", "false", "no"}:
            return
        for row in storage.list_profiles():
            if not row.get("auto_reconnect") or not row.get("websocket_url"):
                continue
            try:
                await self.connect(row["id"])
            except Exception as exc:
                self._event(row["id"], "restore_error", message=str(exc)[:200])

    async def _run(self, row):
        key = row["id"]
        state = self._connections[key]
        reconnects = 0
        while True:
            try:
                token = storage.token_for(row)
                headers = {"Protocol-Version": str(row["protocol_version"]),
                           "Device-Id": row["device_id"], "Client-Id": row["client_id"]}
                authorization = authorization_header(token)
                if authorization:
                    headers["Authorization"] = authorization
                async with websockets.connect(
                    row["websocket_url"], additional_headers=headers,
                    open_timeout=20, ping_interval=20, ping_timeout=45,
                    close_timeout=5, max_queue=32,
                ) as ws:
                    state["ws"] = ws
                    self._event(key, "transport_connected")
                    state["status"]["state"] = "WAIT_SERVER_HELLO"
                    hello = json.loads(json.dumps(CLIENT_HELLO))
                    hello["features"]["mcp"] = bool(state["status"].get("mcp_tools"))
                    await self._send_ws(state, ws, json.dumps(hello))
                    self._event(key, "client_hello_sent", device_id=row["device_id"], client_id=row["client_id"])
                    incoming = await asyncio.wait_for(ws.recv(), timeout=10)
                    hello = decode_text(incoming)
                    if not valid_server_hello(hello):
                        raise RuntimeError("invalid Xiaozhi server hello")
                    try:
                        params = negotiated_audio_params(hello)
                    except ValueError as exc:
                        raise RuntimeError(f"invalid Xiaozhi audio negotiation: {exc}") from exc
                    decoder = OpusDecoder(params["sample_rate"], params["channels"])
                    previous_decoder = state.get("decoder")
                    if previous_decoder:
                        previous_decoder.close()
                    state["decoder"] = decoder
                    rate = params["sample_rate"]
                    state["metrics"]["downstream_sample_rate"] = rate
                    state["metrics"]["frame_duration_ms"] = params["frame_duration"]
                    state["status"].update(state="READY", session_id=hello.get("session_id"),
                                           server_audio_params=params, connected_at=_iso(), last_error=None,
                                           audio_state="READY")
                    state["ready_since_mono"] = asyncio.get_running_loop().time()
                    resume_followup = bool(state.get("followup_pending") and
                                           asyncio.get_running_loop().time() <
                                           (state.get("followup_deadline") or 0))
                    if state.get("followup_pending") and not resume_followup:
                        state["followup_pending"] = False
                        state["pending_completion_beep"] = True
                    if state.get("pending_completion_beep") and not resume_followup:
                        state["status"]["audio_state"] = "RETURNING_TO_STANDBY"
                        await self._play_finished_cue(key, state)
                        state["pending_completion_beep"] = False
                        state["status"]["audio_state"] = "READY"
                    state["tts_audio_received"] = False
                    state["tts_cue_played"] = False
                    state["tts_drain_ok"] = True
                    if not resume_followup:
                        state["tts_cue_eligible"] = False
                        state["tts_frames_accepted_start"] = state["metrics"].get(
                            "robot_audio_frames_accepted", 0)
                    state["response_seen_this_connection"] = False
                    state.update(awaiting_wake_word=bool(state.get("wake_word_mode")) and not resume_followup,
                                 wake_command_active=resume_followup,
                                 wake_command_speech_started=False,
                                 wake_command_transcript_seen=False,
                                 wake_input_speech_started=False,
                                 wake_probe_rejected=bool(state.get("wake_word_mode")) and not resume_followup,
                                 wake_probe_in_flight=False,
                                 wake_probe_waiting_stt=False,
                                 wake_probe_deadline=None,
                                 wake_abort_pending=False,
                                 stt_deadline=None,
                                 hallucination_rearm_pending=False,
                                 hallucination_blocked=False,
                                 turn_blocked=False,
                                 followup_turn_active=False,
                                 hallucination_retry_count=(
                                     state.get("hallucination_retry_count", 0)
                                     if resume_followup else 0
                                 ),
                                 wake_word_detected=resume_followup)
                    self._event(key, "protocol_ready", session_id=hello.get("session_id"), audio_params=params)
                    # Keep the robot microphone in a persistent hands-free
                    # session.  Sending a synthetic `listen/detect` greeting
                    # here starts a separate one-shot utterance on the real
                    # server and may close the channel before the operator
                    # speaks.  A greeting can still be initiated explicitly
                    # by the conversation controls.
                    if state.get("wake_word_mode"):
                        from .offline_wake import service as offline_wake
                        if offline_wake.available:
                            if state.get("wake_source") != "local_pocketsphinx":
                                self._event(key, "wake_source_changed",
                                            source="local_pocketsphinx")
                            state["wake_source"] = "local_pocketsphinx"
                            audio_status = robot_audio.get_audio()
                            state["status"]["wake_detector_ready"] = bool(
                                audio_status.get("mic_streaming")
                                and not self._mic_signal_missing(audio_status)
                            )
                        # The wake monitor arms either proven G1 ASR or a
                        # speech-gated server STT probe. Quiet PCM stays local.
                        if key in self._offline_wake_pending:
                            state["status"]["audio_state"] = "WAKE_WORD_ACCEPTED"
                        elif resume_followup:
                            self._event(key, "followup_resumed_after_reconnect")
                            await self._start_robot_input(key, state, ws, cue=False)
                        else:
                            state["status"]["audio_state"] = "WAITING_FOR_WAKE_WORD"
                        # The STT deadline watchdog is also needed after an
                        # offline wake connection or resumed follow-up, not
                        # only while initially waiting for the wake word.
                        self._start_wake_monitor(key, state, ws)
                    else:
                        await self._start_robot_input(key, state, ws, greeting=False)
                    reconnects = 0
                    # Keep server audio and conversation control messages in a
                    # single bounded FIFO.  This preserves the order in which
                    # `tts/start`, sentence events, `tts/stop` and Opus frames
                    # arrived, so playback/capture gates cannot race ahead of
                    # the sentence they belong to.  MCP runs separately below
                    # because a slow robot read must never stall this queue.
                    inbound = asyncio.Queue(maxsize=256)
                    state["downlink_play_queue"] = asyncio.Queue(maxsize=SPEAKER_QUEUE_FRAMES)
                    state["downlink_drain_failed"] = False
                    state["downlink_play_task"] = asyncio.create_task(
                        self._downlink_playback_loop(key, state))
                    reader_error = None

                    async def read_incoming():
                        nonlocal reader_error
                        try:
                            async for incoming in ws:
                                await inbound.put(incoming)
                        except asyncio.CancelledError:
                            raise
                        except Exception as exc:
                            reader_error = exc
                        finally:
                            await inbound.put(None)

                    reader_task = asyncio.create_task(read_incoming())
                    mcp_tasks = set()
                    try:
                        while True:
                            message = await inbound.get()
                            if message is None:
                                break
                            if isinstance(message, bytes):
                                state["metrics"]["packets_received"] += 1
                                if state.get("suppress_tts"):
                                    state["metrics"]["wake_suppressed_packets"] = state["metrics"].get("wake_suppressed_packets", 0) + 1
                                    continue
                                try:
                                    pcm = state["decoder"].decode(message)
                                    state["tts_audio_received"] = True
                                    state["response_seen_this_connection"] = True
                                    state["downlink_buffer"].append((pcm, rate, len(message)))
                                    if state["downlink_first_at"] is None:
                                        state["downlink_first_at"] = asyncio.get_running_loop().time()
                                    elapsed_ms = (asyncio.get_running_loop().time() - state["downlink_first_at"]) * 1000
                                    if not state["downlink_ready"] and elapsed_ms < xiaozhi_cushion_ms():
                                        state["metrics"]["downlink_buffer_ms"] = round(elapsed_ms)
                                        continue
                                    state["downlink_ready"] = True
                                    await self._flush_downlink(key, state)
                                except Exception as exc:
                                    state["metrics"]["audio_errors"] += 1
                                    self._event(key, "audio_error", message=str(exc))
                            else:
                                parsed = decode_text(message)
                                if (parsed and parsed.get("type") == "tts"
                                        and state.get("wake_word_mode")
                                        and state.get("wake_command_active")
                                        and not state.get("awaiting_wake_word")
                                        and not state.get("wake_command_transcript_seen")):
                                    # A new question is being captured (or is
                                    # awaiting STT). Delayed TTS from an aborted
                                    # previous turn cannot finish its mic task,
                                    # reset its deadline or re-arm Alex.
                                    state["suppress_tts"] = True
                                    self._event(key, "stale_tts_ignored_before_transcript",
                                                state=parsed.get("state"))
                                    continue
                                if (parsed and state.get("stt_deadline") is not None
                                        and (parsed.get("type") == "stt"
                                             or (parsed.get("type") == "tts"
                                                 and parsed.get("state") == "start"))):
                                    state["stt_deadline"] = None
                                if (parsed and state.get("wake_word_mode")
                                        and state.get("wake_probe_rejected")):
                                    message_type = parsed.get("type")
                                    mcp_payload = parsed.get("payload") if isinstance(parsed.get("payload"), dict) else {}
                                    mcp_method = mcp_payload.get("method")
                                    if (message_type == "mcp" and mcp_method == "tools/call"
                                            and (state.get("wake_probe_in_flight")
                                                 or state.get("wake_probe_waiting_stt"))):
                                        self._event(key, "wake_probe_mcp_blocked")
                                        continue
                                    if message_type == "llm":
                                        self._event(key, "wake_probe_response_suppressed",
                                                    message_type="llm")
                                        continue
                                if (parsed and parsed.get("type") == "tts"
                                        and (state.get("hallucination_rearm_pending")
                                             or state.get("turn_blocked"))):
                                    self._event(key, "phantom_tts_ignored_during_rearm",
                                                state=parsed.get("state"))
                                    continue
                                hallucination = None
                                if parsed and parsed.get("type") == "stt":
                                    hallucination = hallucination_match(parsed.get("text") or "")
                                event_data = {"message_type": parsed.get("type") if parsed else "invalid"}
                                if parsed:
                                    # Keep diagnostics useful without persisting
                                    # raw server payloads or credentials.
                                    for field in ("state", "text", "emotion", "status"):
                                        if parsed.get(field) is not None:
                                            event_data[field] = str(parsed[field])[:200]
                                    if parsed.get("type") == "mcp":
                                        mcp_payload = parsed.get("payload") if isinstance(parsed.get("payload"), dict) else {}
                                        mcp_params = mcp_payload.get("params") if isinstance(mcp_payload.get("params"), dict) else {}
                                        if mcp_payload.get("method") is not None:
                                            event_data["mcp_method"] = str(mcp_payload["method"])[:80]
                                        if mcp_params.get("name") is not None:
                                            event_data["mcp_tool"] = str(mcp_params["name"])[:120]
                                if hallucination:
                                    # Keep the exact recognized text visible in
                                    # the authenticated diagnostics/conversation
                                    # so an operator can tell a false STT result
                                    # from a microphone or connection failure.
                                    state["hallucination_blocked"] = True
                                    state["suppress_tts"] = True
                                    self._event(key, "server_message", message_type="stt",
                                                text=str(parsed.get("text") or "")[:200],
                                                blocked=True)
                                    self._event(key, "stt_hallucination_blocked",
                                                pattern=hallucination,
                                                text=str(parsed.get("text") or "")[:200])
                                    try:
                                        await self._send_ws(state, ws, json.dumps({
                                            "session_id": state["status"].get("session_id"),
                                            "type": "abort", "reason": "hallucinated_transcript",
                                        }, separators=(",", ":")))
                                        self._event(key, "phantom_turn_aborted")
                                    except Exception as exc:
                                        self._event(key, "phantom_turn_abort_error", message=str(exc)[:160])
                                    if rearm_hallucinated_followup(
                                            state, asyncio.get_running_loop().time()):
                                        # A bad STT during a follow-up is not an
                                        # instruction to end the conversation.
                                        # Give one more short reply window without
                                        # making the user repeat the wake word.
                                        self._event(key, "followup_transcript_retry",
                                                    timeout_s=followup_window_s())
                                        await self._finish_blocked_turn(key, state, ws, cue=True)
                                    elif state.get("wake_word_mode"):
                                        state.update(awaiting_wake_word=True,
                                                     wake_command_active=False,
                                                     wake_command_speech_started=False,
                                                     wake_command_transcript_seen=False,
                                                     wake_probe_rejected=True,
                                                     wake_probe_in_flight=True)
                                        await self._finish_blocked_turn(key, state, ws)
                                    else:
                                        # A blocked transcript is a failed turn,
                                        # not the end of an explicitly connected
                                        # conversation. Mute late phantom TTS,
                                        # then reopen the mic automatically.
                                        state.update(awaiting_wake_word=False,
                                                     wake_command_active=True,
                                                     wake_command_speech_started=False,
                                                     wake_command_transcript_seen=False,
                                                     wake_word_detected=True,
                                                     turn_blocked=True,
                                                     hallucination_rearm_pending=True)
                                        state["status"]["audio_state"] = "PROCESSING"
                                        await self._finish_blocked_turn(key, state, ws)
                                    continue
                                if parsed and parsed.get("type") == "stt" and state.get("turn_blocked"):
                                    self._event(key, "stt_turn_blocked")
                                    continue
                                if parsed and parsed.get("type") == "stt":
                                    stt_text = str(parsed.get("text") or "")
                                    state["followup_turn_active"] = False
                                    state["hallucination_retry_count"] = 0
                                    if state.get("wake_word_mode"):
                                        if (state.get("awaiting_wake_word")
                                                and not state.get("wake_input_speech_started")):
                                            self._event(key, "wake_probe_stale_transcript_ignored")
                                            continue
                                        if state.get("awaiting_wake_word"):
                                            consumed = await self._handle_wake_word_transcript(
                                                key, state, ws, stt_text
                                            )
                                            if consumed:
                                                continue
                                        elif state.get("wake_command_active"):
                                            # Ignore a delayed transcript from the wake probe. The
                                            # command turn is valid only after fresh speech was
                                            # detected following the listening cue.
                                            if not state.get("wake_command_speech_started"):
                                                self._event(key, "wake_probe_stale_transcript_ignored")
                                                continue
                                            state["wake_command_transcript_seen"] = True
                                            state["wake_probe_rejected"] = False
                                            state["suppress_tts"] = False
                                    detected = wake_word_in_text(stt_text, state.get("wake_word"))
                                    if detected:
                                        state["wake_word_detected"] = True
                                    if not state.get("wake_word_mode"):
                                        self._event(
                                            key,
                                            "wake_word_detected" if detected else "wake_word_not_detected",
                                            word=state.get("wake_word"),
                                            text=stt_text[:200],
                                        )
                                suppress_probe_message = bool(
                                    parsed and state.get("wake_word_mode")
                                    and state.get("wake_probe_rejected")
                                    and parsed.get("type") == "tts"
                                )
                                if suppress_probe_message:
                                    self._event(key, "wake_probe_response_suppressed",
                                                message_type="tts",
                                                state=parsed.get("state"))
                                elif parsed and parsed.get("type") == "mcp" and event_data.get("mcp_method") == "tools/list":
                                    state["metrics"]["mcp_list_requests"] = state["metrics"].get("mcp_list_requests", 0) + 1
                                    if state["metrics"]["mcp_list_requests"] == 1 or state["metrics"]["mcp_list_requests"] % 25 == 0:
                                        self._event(key, "mcp_tools_list_requests",
                                                    count=state["metrics"]["mcp_list_requests"])
                                else:
                                    self._event(key, "server_message", **event_data)
                                if parsed:
                                    if parsed.get("type") == "tts":
                                        tts_state = parsed.get("state")
                                        if tts_state == "start":
                                            wake_gate = bool(
                                                state.get("wake_word_mode")
                                                and (state.get("wake_probe_rejected")
                                                     or state.get("awaiting_wake_word")
                                                     or (state.get("wake_command_active")
                                                         and not state.get("wake_command_transcript_seen")))
                                            )
                                            if state.get("wake_word_mode") and (wake_gate or state.get("wake_abort_pending")):
                                                # Normally `tts/stop` rearms immediately. Keep a
                                                # bounded watchdog in case the server omits that
                                                # marker after an aborted probe.
                                                self._schedule_wake_rearm(
                                                    key, state, ws,
                                                    cue=bool(state.get("wake_rearm_cue")
                                                             or state.get("wake_command_active")),
                                                    delay_s=max(
                                                        6.0,
                                                        SPEAKER_DRAIN_TIMEOUT_S
                                                        + xiaozhi_speaker_tail_ms() / 1000
                                                        + 1.0,
                                                    ),
                                                )
                                            suppressed = should_suppress_tts(
                                                hallucination_blocked=state.get("hallucination_blocked"),
                                                require_wake_word=state.get("require_wake_word"),
                                                wake_word_detected=state.get("wake_word_detected"),
                                            ) or wake_gate
                                            if suppressed:
                                                state["suppress_tts"] = True
                                                reason = ("blocked_transcript" if state.get("hallucination_blocked")
                                                          else "wake_word_required" if wake_gate
                                                          else "transcript_wake_word_required")
                                                self._event(key, "tts_suppressed", reason=reason,
                                                            word=state.get("wake_word") if reason == "wake_word_required" else None)
                                            else:
                                                state["suppress_tts"] = False
                                                self._cancel_wake_rearm(state)
                                                state["wake_abort_pending"] = False
                                                state["stt_deadline"] = None
                                                state["tts_in_progress"] = True
                                            state["downlink_buffer"].clear()
                                            state["downlink_first_at"] = None
                                            state["downlink_ready"] = xiaozhi_cushion_ms() == 0
                                            state["metrics"]["downlink_buffer_ms"] = 0
                                            state["tts_audio_received"] = False
                                            state["tts_cue_played"] = False
                                            state["tts_drain_ok"] = True
                                            state["tts_cue_eligible"] = False
                                            state["followup_pending"] = False
                                            state["followup_deadline"] = None
                                            state["tts_frames_accepted_start"] = state["metrics"].get(
                                                "robot_audio_frames_accepted", 0)
                                            robot_audio.set_xiaozhi_playback_active(not suppressed)
                                            # Stop local capture while TTS is playing,
                                            # but do not send a second listen/stop
                                            # command here.  The server already owns
                                            # this utterance and may close the turn
                                            # before streaming its binary TTS if we
                                            # submit another listen transition.
                                            if not suppressed:
                                                await self._stop_robot_input(state)
                                        elif tts_state in {"stop", "finish"}:
                                            await self._flush_downlink(key, state)
                                            # The protocol marker is ordered
                                            # after the binary frames. Wait for
                                            # normal playback completion, but
                                            # recover from a stalled AudioHub
                                            # without closing the Xiaozhi socket.
                                            playback_queue = state.get("downlink_play_queue")
                                            drained = True
                                            if playback_queue is not None:
                                                # Flush the speaker worker's final partial PCM batch before
                                                # opening the microphone for the next turn.
                                                drained = await self._drain_downlink_playback(
                                                    key, state, SPEAKER_DRAIN_TIMEOUT_S
                                                )
                                                if not drained:
                                                    # A slow AudioHub must not tear down the Xiaozhi
                                                    # WebSocket. Discard only the unplayed tail after a
                                                    # bounded wait, then reopen the mic for the next turn.
                                                    dropped = self._discard_queued_speaker_frames(state)
                                                    state["metrics"]["robot_audio_frames_dropped"] += dropped
                                                    self._event(
                                                        key, "robot_audio_backlog_recovered",
                                                        dropped_frames=dropped,
                                                        message="speaker drain timed out; Xiaozhi session kept alive",
                                                    )
                                                # AudioClient acceptance is earlier than audible completion;
                                                # leave room for the robot's speaker buffer before the
                                                # listening cue or next microphone turn starts.
                                                tail_ms = xiaozhi_speaker_tail_ms() if drained else min(300, xiaozhi_speaker_tail_ms())
                                                if tail_ms:
                                                    await asyncio.sleep(tail_ms / 1000)
                                            state["tts_drain_ok"] = drained
                                            state["tts_in_progress"] = False
                                            state["tts_cue_eligible"] = bool(
                                                drained and state.get("tts_audio_received") and
                                                state["metrics"].get("robot_audio_frames_accepted", 0) >
                                                state.get("tts_frames_accepted_start", 0)
                                            )
                                            if drained and state.get("tts_audio_received"):
                                                # Queue drain plus the speaker tail above means
                                                # the answer is audible-complete. Close its
                                                # AudioHub stream before opening the cue stream.
                                                await self._stop_robot_playback(key)
                                            robot_audio.set_xiaozhi_playback_active(False)
                                            if (not state.get("suppress_tts")
                                                    and state.get("tts_cue_eligible")
                                                    and state.get("wake_word_mode_configured")):
                                                # Explicit Connect also returns to Alex standby
                                                # after a normal reply and an idle follow-up wait.
                                                state["wake_word_mode"] = True
                                                state["status"]["wake_word_mode"] = True
                                            offer_followup = bool(
                                                state.get("wake_word_mode") and
                                                state.get("wake_command_active") and
                                                state.get("wake_command_transcript_seen") and
                                                not state.get("suppress_tts") and
                                                state.get("tts_cue_eligible")
                                            )
                                            if offer_followup:
                                                state["followup_pending"] = True
                                                # This answer was already authorized by Alex.
                                                # A reply inside its follow-up window belongs
                                                # to the same conversation, even after a server
                                                # reconnect resets transport state.
                                                state["wake_word_detected"] = True
                                                state["followup_deadline"] = (
                                                    asyncio.get_running_loop().time() + followup_window_s()
                                                )
                                                state["wake_command_transcript_seen"] = False
                                                state["wake_command_speech_started"] = False
                                                state["wake_input_speech_started"] = False
                                                state["wake_probe_rejected"] = False
                                                self._event(key, "followup_listening_window",
                                                            timeout_s=followup_window_s())
                                            elif not state.get("suppress_tts"):
                                                if (reader_task.done()
                                                        or getattr(ws, "close_code", None) is not None):
                                                    state["pending_completion_beep"] = True
                                                    self._event(key, "answer_finished_beep_deferred")
                                                else:
                                                    state["status"]["audio_state"] = "RETURNING_TO_STANDBY"
                                                    await self._play_finished_cue(key, state)
                                            state["wake_ignore_until_mono"] = (
                                                asyncio.get_running_loop().time() + 1.0
                                            )
                                            if state.get("wake_abort_pending"):
                                                cue = state.get("wake_rearm_cue", False)
                                                self._cancel_wake_rearm(state)
                                                state["wake_abort_pending"] = False
                                                state["wake_probe_in_flight"] = False
                                                await self._start_robot_input(key, state, ws, cue=cue)
                                            elif offer_followup:
                                                if (reader_task.done() or
                                                        getattr(ws, "close_code", None) is not None):
                                                    self._event(key, "followup_reconnect_pending")
                                                else:
                                                    await self._start_robot_input(
                                                        key, state, ws, cue=True
                                                    )
                                            elif (state.get("wake_word_mode")
                                                  and state.get("wake_command_active")
                                                  and not state.get("wake_command_transcript_seen")):
                                                # A late response to the wake probe was muted. Keep
                                                # the command window open and give its cue again.
                                                await self._start_robot_input(key, state, ws, cue=True)
                                            else:
                                                if state.get("wake_word_mode"):
                                                    state.update(awaiting_wake_word=True,
                                                                 wake_command_active=False,
                                                                 wake_command_speech_started=False,
                                                                 wake_command_transcript_seen=False,
                                                                 wake_input_speech_started=False,
                                                                 wake_probe_rejected=True,
                                                                 wake_probe_in_flight=False)
                                                state["suppress_tts"] = should_suppress_tts(
                                                    hallucination_blocked=state.get("hallucination_blocked"),
                                                    require_wake_word=state.get("require_wake_word"),
                                                    wake_word_detected=state.get("wake_word_detected"),
                                                ) or bool(state.get("wake_word_mode"))
                                                state["wake_word_detected"] = False
                                                await self._start_robot_input(key, state, ws, cue=False)
                                    self._update_audio_state(state, parsed)
                                    if parsed.get("type") == "mcp" and state["status"].get("mcp_enabled"):
                                        if len(mcp_tasks) >= MCP_MAX_PENDING:
                                            payload = parsed.get("payload")
                                            state["metrics"]["mcp_rejected_overload"] = state["metrics"].get("mcp_rejected_overload", 0) + 1
                                            if state["metrics"]["mcp_rejected_overload"] == 1 or state["metrics"]["mcp_rejected_overload"] % 25 == 0:
                                                self._event(key, "mcp_overloaded",
                                                            count=state["metrics"]["mcp_rejected_overload"])
                                            if isinstance(payload, dict) and "id" in payload:
                                                try:
                                                    await asyncio.wait_for(self._send_ws(state, ws, json.dumps({
                                                        "session_id": state["status"].get("session_id"),
                                                        "type": "mcp", "payload": {
                                                            "jsonrpc": "2.0", "id": payload["id"],
                                                            "error": {"code": -32000, "message": "MCP gateway busy"},
                                                        },
                                                    }, separators=(",", ":"))), timeout=0.05)
                                                except Exception as exc:
                                                    self._event(key, "mcp_busy_response_failed",
                                                                error_type=type(exc).__name__)
                                        else:
                                            task = asyncio.create_task(self._dispatch_mcp(
                                                key, state, ws, parsed.get("payload"),
                                                envelope_session_id=parsed.get("session_id"),
                                            ))
                                            mcp_tasks.add(task)
                                            task.add_done_callback(mcp_tasks.discard)
                                    if not suppress_probe_message:
                                        await self._publish(key, {"kind": "json", "data": parsed})
                    finally:
                        reader_task.cancel()
                        await asyncio.gather(reader_task, return_exceptions=True)
                        # A server may close the finished voice turn without
                        # sending tts/stop. The last frames can still be in
                        # the local cushion; play them before draining the
                        # speaker queue so the sentence is not cut short.
                        if state.get("suppress_tts"):
                            state["downlink_buffer"].clear()
                        elif state["downlink_buffer"]:
                            try:
                                await asyncio.wait_for(self._flush_downlink(key, state), timeout=1.0)
                            except asyncio.TimeoutError:
                                state["downlink_buffer"].clear()
                                state["tts_drain_ok"] = False
                                self._event(key, "robot_audio_tail_flush_timeout")
                        playback_task = state.get("downlink_play_task")
                        state["downlink_play_task"] = None
                        if playback_task:
                            if not state.get("downlink_drain_failed", False):
                                drained_on_close = await self._drain_downlink_playback(
                                    key, state, SPEAKER_DRAIN_TIMEOUT_S
                                )
                                state["tts_drain_ok"] = state.get("tts_drain_ok", True) and drained_on_close
                            else:
                                state["tts_drain_ok"] = False
                            playback_task.cancel()
                            await asyncio.gather(playback_task, return_exceptions=True)
                        state["downlink_play_queue"] = None
                        state["tts_in_progress"] = False
                        if mcp_tasks:
                            for task in mcp_tasks:
                                task.cancel()
                            await asyncio.gather(*mcp_tasks, return_exceptions=True)
                        await self._stop_wake_monitor(state)
                    if reader_error:
                        raise reader_error
                    close_code = getattr(ws, "close_code", None)
                    close_reason = getattr(ws, "close_reason", None)
                    detail = f"code={close_code}"
                    if close_reason:
                        detail += f", reason={close_reason}"
                    raise RuntimeError(f"Xiaozhi server disconnected ({detail})")
            except asyncio.CancelledError:
                self._cancel_wake_rearm(state)
                await self._stop_wake_monitor(state)
                state["ws"] = None
                decoder = state.get("decoder")
                state["decoder"] = None
                if decoder:
                    decoder.close()
                await self._stop_robot_input(state)
                await self._stop_robot_playback(key)
                raise
            except Exception as exc:
                self._cancel_wake_rearm(state)
                await self._stop_wake_monitor(state)
                state["ws"] = None
                decoder = state.get("decoder")
                state["decoder"] = None
                if decoder:
                    decoder.close()
                await self._stop_robot_input(state)
                await self._stop_robot_playback(
                    key, immediate=state.get("downlink_drain_failed", False)
                )
                message = str(exc)
                # The Tenclass endpoint closes an idle/finished voice turn
                # with 1005.  That is not a transport or codec failure; keep
                # the reconnect policy but expose it as a normal session end
                # instead of filling the dashboard with false errors.
                normal_session_close = _is_normal_session_close(exc)
                if not normal_session_close:
                    state["pending_completion_beep"] = False
                finished_turn = bool(normal_session_close and state.get("response_seen_this_connection")
                                     and state.get("tts_drain_ok", True))
                if (finished_turn and state.get("wake_word_mode_configured")
                        and not state.get("suppress_tts")):
                    state["wake_word_mode"] = True
                    state["status"]["wake_word_mode"] = True
                if finished_turn and state.get("tts_audio_received") and not state.get("tts_cue_played"):
                    state["tts_cue_eligible"] = bool(
                        state["metrics"].get("robot_audio_frames_accepted", 0) >
                        state.get("tts_frames_accepted_start", 0)
                    )
                    if (state.get("wake_word_mode") and state.get("wake_command_active")
                            and state.get("wake_command_transcript_seen")
                            and not state.get("suppress_tts") and state["tts_cue_eligible"]):
                        state["followup_pending"] = True
                        state["followup_deadline"] = (
                            asyncio.get_running_loop().time() + followup_window_s()
                        )
                        state["pending_completion_beep"] = False
                        self._event(key, "followup_reconnect_pending")
                    elif not state.get("followup_pending"):
                        state["pending_completion_beep"] = True
                # A one-shot greeting/manual turn temporarily disables the
                # wake gate so its TTS can be heard. When the server closes
                # that session, return to the local Alex standby before either
                # reconnecting or handing the disconnected state to the
                # offline wake service. Keep a valid follow-up window active.
                if normal_session_close:
                    self._restore_wake_standby_after_close(key, state)
                if not state.get("followup_pending"):
                    robot_audio.set_xiaozhi_conversation_active(False)
                # The profile can be edited while this worker is running. Never
                # use the stale snapshot captured by connect() to decide whether
                # to reconnect (or ignore a user turning reconnect off).
                latest_profile = storage.get_profile(key)
                configured_wake = state.get(
                    "wake_word_mode_configured", wake_word_mode_enabled()
                )
                resume_wake_standby = bool(
                    normal_session_close and configured_wake
                    and (finished_turn or state.get("followup_pending"))
                )
                will_reconnect = bool(
                    (latest_profile and latest_profile.get("auto_reconnect"))
                    or resume_wake_standby
                )
                state["status"].update(
                    state="RECONNECTING" if will_reconnect else
                          ("DISCONNECTED" if normal_session_close else "ERROR"),
                    session_id=None,
                    server_audio_params=None,
                    wake_detector_ready=False,
                    last_error=None if normal_session_close else message,
                    audio_state="RECONNECTING" if will_reconnect else "IDLE",
                )
                self._event(key, "session_closed" if normal_session_close else "error", message=message)
                if not will_reconnect:
                    return
                reconnects += 1
                state["status"]["reconnect_count"] = reconnects
                ready_age = (asyncio.get_running_loop().time() - state["ready_since_mono"]
                             if state.get("ready_since_mono") is not None else 0)
                # The server often closes a completed manual voice turn. A
                # healthy finished turn should re-open promptly so the next
                # Alex is not lost in the ordinary 5-second error backoff.
                delay = (max(0.4, 1.0 - ready_age) if finished_turn else
                         min(60.0, 5.0 * (2 ** min(reconnects - 1, 4)))
                         + random.uniform(0, 2.0))
                state["status"].update(state="RECONNECTING", audio_state="RECONNECTING")
                self._event(key, "reconnect", delay_s=round(delay, 2))
                await asyncio.sleep(delay)

    async def _dispatch_mcp(self, key, state, ws, payload, *, envelope_session_id=None):
        session_id = state["status"].get("session_id")
        try:
            response = await dispatcher.handle(
                key, payload,
                session_id=session_id,
                enabled=state["status"].get("mcp_tools") or [],
                envelope_session_id=envelope_session_id,
            )
            if (isinstance(payload, dict) and "id" in payload and
                    state.get("ws") is ws and state["status"].get("session_id") == session_id and
                    getattr(ws, "close_code", None) is None):
                await self._send_ws(state, ws, json.dumps({
                    "session_id": session_id,
                    "type": "mcp", "payload": response,
                }, separators=(",", ":")))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if state.get("ws") is ws and getattr(ws, "close_code", None) is None:
                self._event(key, "mcp_error", message=f"{type(exc).__name__}: {str(exc)[:160]}")

    async def _flush_downlink(self, key, state):
        buffered = state["downlink_buffer"]
        if not buffered:
            return
        queue = state.get("downlink_play_queue")
        if queue is None:
            return
        frames = list(buffered)
        buffered.clear()
        state["downlink_first_at"] = None
        state["metrics"]["downlink_buffer_ms"] = 0
        for pcm, rate, encoded_bytes in frames:
            # Do not call AudioClient.PlayStream from the websocket reader.
            # Queue.put applies bounded backpressure without reordering or
            # silently dropping speech frames.
            await queue.put((pcm, rate, encoded_bytes))
        state["metrics"]["speaker_queue_depth"] = queue.qsize()

    def _discard_queued_speaker_frames(self, state):
        """Discard only queued, not currently-writing, PCM after a drain timeout."""
        queue = state.get("downlink_play_queue")
        if queue is None:
            return 0
        dropped = 0
        flush_marker = False
        while True:
            try:
                item = queue.get_nowait()
            except asyncio.QueueEmpty:
                break
            if item is None:
                flush_marker = True
            else:
                dropped += 1
            queue.task_done()
        if flush_marker:
            try:
                queue.put_nowait(None)
            except asyncio.QueueFull:
                pass
        state["metrics"]["speaker_queue_depth"] = queue.qsize()
        return dropped

    async def _drain_downlink_playback(self, key, state, timeout_s):
        """Flush queued TTS PCM in order, but never let shutdown/reconnect hang."""
        queue = state.get("downlink_play_queue")
        if queue is None:
            return True
        # A paced writer may still own a batch in addition to the bounded
        # queue. Allow its audio duration and one AudioHub RPC deadline before
        # declaring a stalled speaker; a fixed 5 s could discard valid tails.
        queued_seconds = (queue.qsize() + SPEAKER_BATCH_FRAMES) * 0.06
        drain_budget = max(0.1, timeout_s, min(
            12.0, queued_seconds + robot_audio.XIAOZHI_PLAY_RPC_TIMEOUT_S + 0.5))
        deadline = asyncio.get_running_loop().time() + drain_budget
        try:
            await asyncio.wait_for(queue.put(None), timeout=max(0.05, deadline - asyncio.get_running_loop().time()))
            await asyncio.wait_for(queue.join(), timeout=max(0.05, deadline - asyncio.get_running_loop().time()))
            return True
        except asyncio.TimeoutError:
            metrics = state.get("metrics", {})
            metrics["robot_audio_drain_timeouts"] = metrics.get("robot_audio_drain_timeouts", 0) + 1
            self._event(key, "robot_audio_drain_timeout", queue_depth=queue.qsize())
            return False

    async def _downlink_playback_loop(self, key, state):
        """Batch ordered 60 ms Opus decodes into bounded PCM writes to G1."""
        queue = state.get("downlink_play_queue")
        if queue is None:
            return
        pending = []
        playback_until = 0.0

        async def flush_pending():
            nonlocal playback_until
            if not pending:
                return
            frames = list(pending)
            pcm = b"".join(frame[0] for frame in frames)
            rate = frames[0][1]
            audio_duration_s = len(pcm) / (rate * 2)  # negotiated mono PCM16
            try:
                loop = asyncio.get_running_loop()
                # Assemble PCM while AudioHub is playing. A cumulative deadline
                # gives the next RPC a fixed lead without flooding AudioHub or
                # accumulating another lead interval for every small batch.
                delay = playback_until - SPEAKER_LEAD_S - loop.time()
                if delay > 0:
                    await asyncio.sleep(delay)
                started_at = loop.time()
                try:
                    playback = await asyncio.to_thread(
                        robot_audio.xiaozhi_playback_frame, pcm, rate)
                except Exception as exc:
                    playback = {"ok": False, "error": str(exc)}
                write_ms = round((asyncio.get_running_loop().time() - started_at) * 1000, 1)
                metrics = state["metrics"]
                metrics["robot_audio_write_last_ms"] = write_ms
                metrics["robot_audio_write_max_ms"] = max(
                    metrics.get("robot_audio_write_max_ms", 0), write_ms
                )
                metrics["robot_audio_write_slow_count"] = metrics.get("robot_audio_write_slow_count", 0) + int(write_ms > len(frames) * 60)
                metrics["speaker_queue_depth"] = queue.qsize()
                if not playback.get("ok"):
                    playback_until = loop.time()
                    state["metrics"]["audio_errors"] += 1
                    state["metrics"]["robot_audio_frames_failed"] += len(frames)
                    state["metrics"]["robot_audio_last_error"] = playback.get("error") or "speaker rejected PCM batch"
                    state["metrics"]["robot_audio_last_error_at"] = _iso()
                    self._event(key, "robot_audio_error", frames=len(frames),
                                duration_ms=len(frames) * 60,
                                message=playback.get("error"))
                else:
                    state["metrics"]["robot_audio_frames_accepted"] += len(frames)
                    state["metrics"]["robot_audio_bytes_accepted"] += int(playback.get("bytes") or len(pcm))
                    playback_until = max(playback_until, started_at) + audio_duration_s
                # Per-frame events (roughly 17 per second) evict STT, TTS and
                # wake diagnostics from the bounded event history. Packet and
                # byte counts are already available in audio metrics.
            finally:
                for _ in frames:
                    queue.task_done()
                pending.clear()
                state["metrics"]["speaker_queue_depth"] = queue.qsize()

        try:
            pending_since = None
            while True:
                try:
                    if pending:
                        elapsed = asyncio.get_running_loop().time() - pending_since
                        item = await asyncio.wait_for(
                            queue.get(), timeout=max(0.001, SPEAKER_PARTIAL_FLUSH_S - elapsed)
                        )
                    else:
                        item = await queue.get()
                except asyncio.TimeoutError:
                    await flush_pending()
                    pending_since = None
                    continue
                if item is None:
                    try:
                        await flush_pending()
                        pending_since = None
                        # A drain marker means playback, not just RPC writes,
                        # has finished. Keep the final syllables before cues,
                        # mic reopening, or stream cleanup.
                        remaining = playback_until - asyncio.get_running_loop().time()
                        if remaining > 0:
                            await asyncio.sleep(remaining)
                    finally:
                        queue.task_done()
                    continue
                pending.append(item)
                if pending_since is None:
                    pending_since = asyncio.get_running_loop().time()
                if len(pending) >= SPEAKER_BATCH_FRAMES:
                    await flush_pending()
                    pending_since = None
        except asyncio.CancelledError:
            for _ in pending:
                queue.task_done()
            raise

    def _restore_wake_standby_after_close(self, key, state):
        """Re-arm Alex after a completed one-shot session, unless follow-up is active."""
        configured = state.get("wake_word_mode_configured", wake_word_mode_enabled())
        if not configured or state.get("followup_pending"):
            return False
        state.update(
            wake_word_mode=True,
            awaiting_wake_word=True,
            wake_command_active=False,
            wake_command_speech_started=False,
            wake_command_transcript_seen=False,
            wake_input_speech_started=False,
            wake_probe_rejected=True,
            wake_probe_in_flight=False,
            wake_probe_waiting_stt=False,
            wake_probe_deadline=None,
            wake_word_detected=False,
        )
        state["status"]["wake_word_mode"] = True
        robot_audio.set_xiaozhi_conversation_active(False)
        self._event(key, "wake_standby_armed", source="local_pocketsphinx")
        return True

    def _update_audio_state(self, state, message):
        kind = message.get("type")
        if kind == "stt":
            state["status"]["audio_state"] = (
                "PROCESSING_WAKE_WORD"
                if state.get("wake_word_mode") and state.get("awaiting_wake_word")
                else "PROCESSING"
            )
        elif kind == "tts":
            if message.get("state") in {"stop", "finish"}:
                task = state.get("robot_audio_task")
                if state.get("wake_word_mode") and state.get("awaiting_wake_word"):
                    state["status"]["audio_state"] = (
                        "WAITING_FOR_WAKE_WORD"
                        if state.get("status", {}).get("wake_detector_ready")
                        else "WAKE_WORD_UNAVAILABLE"
                    )
                elif task is not None and not task.done():
                    state["status"]["audio_state"] = (
                        "FOLLOWUP_LISTENING" if state.get("followup_pending") else "LISTENING"
                    )
                else:
                    state["status"]["audio_state"] = "READY"
            elif state.get("suppress_tts"):
                # A wake probe may receive a late server answer even after
                # abort. It is neither audible speech nor a reason to block
                # the next microphone probe while waiting for tts/stop.
                state["status"]["audio_state"] = (
                    "PROCESSING_WAKE_WORD" if state.get("wake_probe_waiting_stt")
                    else "DETECTING_WAKE_WORD" if state.get("awaiting_wake_word")
                    else "LISTENING" if state.get("wake_command_active")
                    else "READY"
                )
            else:
                state["status"]["audio_state"] = "SPEAKING"

    async def _start_robot_input(self, key, state, ws, *, greeting=False, cue=False,
                                 probe=False):
        if state.get("tts_in_progress"):
            self._event(key, "mic_start_deferred_during_tts")
            return
        if getattr(ws, "close_code", None) is not None:
            self._event(key, "wake_rearm_deferred", reason="transport_closing")
            return
        if (state.get("wake_word_mode") and not greeting
                and not state.get("wake_command_active") and not probe):
            state["status"]["audio_state"] = (
                "WAITING_FOR_WAKE_WORD"
                if state.get("status", {}).get("wake_detector_ready")
                else "WAKE_WORD_UNAVAILABLE"
            )
            self._start_wake_monitor(key, state, ws)
            return
        lock = state.setdefault("robot_input_lock", asyncio.Lock())
        async with lock:
            if state.get("robot_audio_task") and not state["robot_audio_task"].done():
                return
            old_encoder = state.get("robot_encoder")
            if old_encoder:
                old_encoder.close()
            encoder = OpusEncoder(16000, 1)
            state["robot_encoder"] = encoder
            if not probe:
                robot_audio.set_xiaozhi_conversation_active(True)
            # The local G1 ASR monitor has already accepted the trigger. Give
            # the cue before taking a fresh PCM sequence for the actual query.
            if cue:
                beep = await asyncio.to_thread(robot_audio.play_listening_beep)
                if beep.get("ok"):
                    self._event(key, "listening_beep")
                    # Do not start microphone capture during the cue itself.
                    await asyncio.sleep(min(1.5, max(0.0, float(beep.get("duration_s") or 0))) + 0.12)
                else:
                    self._event(key, "listening_beep_error", message=beep.get("error"))
                # The cue starts a new listening window. If the previous turn
                # ended with a beep, this window still needs its own end cue
                # when the user remains silent.
                state["tts_cue_played"] = False
            # For the follow-up window, wait for real speech before opening a
            # manual turn on the server. Otherwise its idle listen timeout can
            # expire while the user is deciding which option to answer with.
            # A wake probe uses the same speech-gated start path.
            defer_listen_start = bool(probe or state.get("followup_pending")
                                      or state.get("offline_wake_turn"))
            if not defer_listen_start:
                await self._send_ws(state, ws, json.dumps({
                    "session_id": state["status"].get("session_id"),
                    "type": "listen", "state": "start", "mode": "manual",
                }))
            if greeting:
                await self._send_ws(state, ws, json.dumps({
                    "session_id": state["status"].get("session_id"),
                    "type": "listen", "state": "detect", "mode": "manual",
                    "text": "Hello",
                }))
            state["status"]["audio_state"] = (
                "DETECTING_WAKE_WORD" if probe else "WAITING_FOR_WAKE_WORD"
                if state.get("wake_word_mode") and state.get("awaiting_wake_word")
                else "FOLLOWUP_LISTENING" if state.get("followup_pending")
                else "LISTENING"
            )
            state["suppress_tts"] = should_suppress_tts(
                hallucination_blocked=state.get("hallucination_blocked"),
                require_wake_word=state.get("require_wake_word"),
                wake_word_detected=state.get("wake_word_detected"),
            ) or bool(state.get("wake_word_mode") and (
                state.get("awaiting_wake_word")
                or (state.get("wake_command_active")
                    and not state.get("wake_command_transcript_seen"))
            ))
            # Snapshot after any cue so old multicast audio and the beep cannot
            # be replayed as the user's next question.
            start_sequence = robot_audio.latest_mic_frame_sequence()
            previous_sequence = state.get("mic_last_sequence")
            stale_count = max(0, start_sequence - (previous_sequence or 0))
            state["metrics"]["mic_stale_frames_discarded"] += stale_count
            if stale_count:
                self._event(key, "mic_stale_frames_discarded", count=stale_count)
            state["wake_probe_in_flight"] = False
            state["wake_input_speech_started"] = False
            self._event(key, "robot_audio_started", input="g1_multicast_pcm",
                        start_sequence=start_sequence,
                        mode="server_stt_wake_probe" if probe else
                             "wake_word" if state.get("wake_word_mode") else "manual")
            state["robot_audio_task"] = asyncio.create_task(
                self._robot_input_loop(key, state, ws, encoder,
                                       start_sequence=start_sequence, probe=probe,
                                       defer_listen_start=defer_listen_start)
            )

    async def ensure_robot_input(self, profile_id):
        """Ensure the single backend-owned robot mic loop is running.

        The audio gateway is only a browser control/diagnostics attachment;
        it must not create a second multicast reader for the same profile.
        """
        key = str(profile_id)
        state = self._connections.get(key)
        if not state or state["status"].get("state") != "READY" or not state.get("ws"):
            raise RuntimeError("Xiaozhi protocol is not READY")
        await self._start_robot_input(key, state, state["ws"], greeting=False)

    async def _stop_robot_input(self, state):
        lock = state.setdefault("robot_input_lock", asyncio.Lock())
        async with lock:
            task = state.get("robot_audio_task")
            state["robot_audio_task"] = None
            if state.get("metrics") is not None:
                state["metrics"]["mic_gate_open"] = False
            if task:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            encoder = state.get("robot_encoder")
            state["robot_encoder"] = None
            if encoder:
                encoder.close()

    async def _stop_robot_playback(self, key, *, immediate=True):
        """Stop or naturally drain only the Xiaozhi-owned speaker stream."""
        try:
            active = robot_audio.is_xiaozhi_playback_active()
        except Exception:
            active = False
        if not active:
            return
        if not immediate:
            tail_ms = xiaozhi_speaker_tail_ms()
            if tail_ms:
                await asyncio.sleep(tail_ms / 1000)
            # The paced queue and speaker tail have finished. Release the
            # old AudioHub stream so a subsequent local cue can be heard.
            self._event(key, "robot_audio_tail_drained", tail_ms=tail_ms)
        try:
            await asyncio.wait_for(asyncio.to_thread(robot_audio.stop_xiaozhi_playback), timeout=2.0)
        except asyncio.TimeoutError:
            # A driver-side PlayStop must not stall reconnect or shutdown.
            robot_audio.set_xiaozhi_playback_active(False)
            self._event(key, "robot_audio_stop_timeout", message="G1 AudioClient did not acknowledge PlayStop within 2 seconds")

    async def _robot_input_loop(self, key, state, ws, encoder, *, start_sequence=None,
                                probe=False, defer_listen_start=False):
        sequence = (robot_audio.latest_mic_frame_sequence()
                    if start_sequence is None else int(start_sequence))
        loop = asyncio.get_running_loop()
        capture_started_at = loop.time()
        pcm_buffer = bytearray()
        preroll = deque(maxlen=3)
        speech_started = False
        last_voice = None
        utterance_started = None
        # End the utterance quickly once speech falls below the adaptive
        # threshold.  This is the main local contribution to perceived
        # response latency; Opus frame duration remains protocol-compatible.
        # Robot mic RMS varies sharply across syllables. 600 ms truncated
        # short questions after a marginal gate opening; allow a natural pause.
        silence_after_voice_s = 1.0 if probe else 1.0
        noise_floor = None
        high_pass_state = [0.0, 0.0]
        gate_hits = 0
        max_utterance_s = speech_gate_config()

        async def stop_empty_wake_window():
            if state.get("tts_in_progress"):
                return False
            followup = bool(state.get("followup_pending"))
            timed_out = (
                loop.time() >= (state.get("followup_deadline") or 0)
                if followup else loop.time() - capture_started_at >= (
                    max(20.0, wake_listen_timeout_s()) if state.get("offline_wake_turn")
                    else wake_listen_timeout_s())
            )
            if not (state.get("wake_word_mode")
                    and state.get("wake_command_active")
                    and not speech_started
                    and timed_out):
                return False
            if not defer_listen_start:
                await self._send_ws(state, ws, json.dumps({
                    "session_id": state["status"].get("session_id"),
                    "type": "listen", "state": "stop", "mode": "manual",
                }))
            state.update(awaiting_wake_word=True,
                         wake_command_active=False,
                         offline_wake_turn=False,
                         wake_command_speech_started=False,
                         wake_command_transcript_seen=False,
                         wake_input_speech_started=False,
                         wake_probe_rejected=True,
                         suppress_tts=True,
                         followup_pending=False,
                         followup_deadline=None,
                         followup_turn_active=False,
                         hallucination_retry_count=0)
            state["status"]["audio_state"] = "WAITING_FOR_WAKE_WORD"
            if state.get("metrics") is not None:
                state["metrics"]["mic_gate_open"] = False
            if followup:
                self._event(key, "followup_window_closed", reason="no_reply")
                await self._play_finished_cue(key, state, force=True, reason="followup_timeout")
            else:
                self._event(key, "wake_listen_timeout", timeout_s=wake_listen_timeout_s())
                await self._play_finished_cue(key, state, force=True, reason="wake_listen_timeout")
            if getattr(ws, "close_code", None) is None:
                self._start_wake_monitor(key, state, ws)
            robot_audio.set_xiaozhi_conversation_active(False)
            return True

        try:
            while True:
                if await stop_empty_wake_window():
                    return
                frame = await asyncio.to_thread(robot_audio.wait_mic_frame, sequence, 1.0)
                if not frame:
                    continue
                previous_sequence = sequence
                sequence, payload = frame
                state["mic_last_sequence"] = sequence
                if previous_sequence and sequence > previous_sequence + 1:
                    skipped = sequence - previous_sequence - 1
                    state["metrics"]["mic_packets_skipped"] += skipped
                    self._event(key, "mic_packets_skipped", count=skipped,
                                from_seq=previous_sequence + 1, to_seq=sequence - 1)
                if not payload:
                    continue
                # A G1 speaker playback (library/TTS) is acoustically picked
                # up by the head microphone.  Do not feed that playback back
                # into Xiaozhi; keep the session alive and resume capture
                # after the speaker stream stops.
                if robot_audio.get_play_state().get("playing"):
                    if speech_started:
                        # A dashboard sound may start after listen/start. Do
                        # not clear the speech flag and later time out without
                        # listen/stop: Xiaozhi would never finalize this turn.
                        if pcm_buffer:
                            padded = bytes(pcm_buffer) + bytes(1920 - len(pcm_buffer))
                            await self._send_ws(state, ws, encoder.encode(padded[:1920], 960))
                            state["metrics"]["packets_sent"] += 1
                            pcm_buffer.clear()
                        await self._send_ws(state, ws, json.dumps({
                            "session_id": state["status"].get("session_id"),
                            "type": "listen", "state": "stop", "mode": "manual",
                        }))
                        if state.get("wake_word_mode") and state.get("wake_command_active"):
                            state["stt_deadline"] = loop.time() + 20.0
                        if probe:
                            state["wake_probe_waiting_stt"] = True
                            state["wake_probe_deadline"] = loop.time() + 12.0
                        state["status"]["audio_state"] = (
                            "PROCESSING_WAKE_WORD"
                            if state.get("wake_word_mode") and state.get("awaiting_wake_word")
                            else "PROCESSING"
                        )
                        state["metrics"]["mic_gate_open"] = False
                        self._event(key, "robot_audio_stopped", reason="speaker_playback")
                        return
                    pcm_buffer.clear()
                    speech_started = False
                    last_voice = None
                    gate_hits = 0
                    continue
                payload = _high_pass_pcm16(payload, high_pass_state)
                try:
                    rms = audioop.rms(payload[: len(payload) - (len(payload) % 2)], 2)
                except Exception:
                    rms = 0
                now = asyncio.get_running_loop().time()
                if noise_floor is None:
                    noise_floor = float(rms)
                elif not speech_started and rms <= max(800.0, noise_floor * 1.5):
                    # Track the quiet-room level slowly.  The multicast may
                    # contain motor/fan noise. Do not let the user's first
                    # syllables raise the estimated floor before the gate opens.
                    noise_floor = noise_floor * 0.95 + rms * 0.05
                # The robot microphone is physically close to its speaker;
                # use hysteresis so low-level playback bleed does not open a
                # voice turn.  Speech must be substantially above the local
                # noise floor, while quiet frames are encoded as silence.
                # The previous 2.4x gate missed ordinary speech. A 3-second
                # live mic sample also showed motor-noise peaks above 2600,
                # so require sustained energy before starting remote STT.
                # Alex has already been recognized in a command turn. The
                # question that follows can be much quieter than the wake
                # word; use a lower, still noise-relative threshold there.
                wake_command = bool(state.get("wake_command_active") and not probe)
                voice_rms_threshold = (
                    max(2100.0, noise_floor * 1.55) if wake_command
                    else max(3000.0, noise_floor * 1.9)
                )
                required_gate_hits = 2 if wake_command else 3
                # Once speech has opened, use a softer hysteresis threshold;
                # otherwise quieter syllables are treated as silence and the
                # server receives only the first fraction of the question.
                noise_gate_threshold = max(1200.0, noise_floor * 1.25)
                metrics = state.get("metrics")
                if metrics is not None:
                    metrics["mic_rms_last"] = rms
                    metrics["mic_noise_floor"] = round(noise_floor, 1)
                    metrics["mic_voice_threshold"] = round(voice_rms_threshold, 1)
                    metrics["mic_gate_open"] = speech_started
                if not speech_started:
                    gate_hits = gate_hits + 1 if rms >= voice_rms_threshold else 0
                if rms >= voice_rms_threshold and (speech_started or gate_hits >= required_gate_hits):
                    if not speech_started:
                        if probe or defer_listen_start:
                            await self._send_ws(state, ws, json.dumps({
                                "session_id": state["status"].get("session_id"),
                                "type": "listen", "state": "start", "mode": "manual",
                            }))
                            self._event(key, "wake_probe_listen_started" if probe
                                        else "offline_wake_listen_started"
                                        if state.get("offline_wake_turn")
                                        else "followup_listen_started")
                        speech_started = True
                        state["offline_wake_turn"] = False
                        if state.get("followup_pending"):
                            state["followup_pending"] = False
                            state["followup_deadline"] = None
                            state["followup_turn_active"] = True
                            self._event(key, "followup_speech_started")
                        utterance_started = now
                        # Each new spoken turn may have its own end cue. The
                        # previous reply or blocked turn has already ended.
                        state["tts_cue_played"] = False
                        state["turn_blocked"] = False
                        state["hallucination_blocked"] = False
                        state["hallucination_rearm_pending"] = False
                        state["suppress_tts"] = bool(
                            state.get("wake_word_mode") and (
                                state.get("awaiting_wake_word")
                                or (state.get("wake_command_active")
                                    and not state.get("wake_command_transcript_seen"))
                            )
                        )
                        if state.get("wake_command_active"):
                            state["wake_command_speech_started"] = True
                        if state.get("wake_word_mode"):
                            state["wake_input_speech_started"] = True
                        state["status"]["audio_state"] = (
                            "LISTENING"
                            if not state.get("wake_word_mode") or not state.get("awaiting_wake_word")
                            else "DETECTING_WAKE_WORD"
                        )
                        # Preserve a short onset so the first consonants do
                        # not disappear when the gate opens.
                        for previous in preroll:
                            pcm_buffer.extend(previous)
                        preroll.clear()
                        self._event(key, "speech_gate_opened", rms=rms,
                                    threshold=round(voice_rms_threshold, 1),
                                    mic_sequence=sequence)
                    speech_started = True
                    last_voice = now
                elif speech_started and rms >= noise_gate_threshold:
                    # Keep a softer vowel inside the same utterance without
                    # reopening the gate for isolated motor transients.
                    last_voice = now
                if not speech_started:
                    # SpeechGate: do not upload silence or motor hum.  Keep a
                    # tiny pre-roll only for the moment the gate opens.
                    preroll.append(payload)
                    continue
                # Once open, preserve the utterance; a short low-energy gap
                # must not make speech sound chopped.
                if rms < noise_gate_threshold and last_voice is None:
                    payload = b"\x00" * len(payload)
                pcm_buffer.extend(payload)
                while len(pcm_buffer) >= 1920:
                    chunk = bytes(pcm_buffer[:1920])
                    del pcm_buffer[:1920]
                    await self._send_ws(state, ws, encoder.encode(chunk, 960))
                    state["metrics"]["packets_sent"] += 1
                if speech_started and utterance_started is not None and now - utterance_started >= max_utterance_s:
                    if (not probe and state.get("wake_command_active")
                            and not state.get("awaiting_wake_word")):
                        # Alex already authorized this question. Motor hum may
                        # prevent VAD silence, but duration alone does not mean
                        # the spoken content is invalid: finalize it for STT.
                        if pcm_buffer:
                            padded = bytes(pcm_buffer) + bytes(1920 - len(pcm_buffer))
                            await self._send_ws(state, ws, encoder.encode(padded[:1920], 960))
                            state["metrics"]["packets_sent"] += 1
                            pcm_buffer.clear()
                        await self._send_ws(state, ws, json.dumps({
                            "session_id": state["status"].get("session_id"),
                            "type": "listen", "state": "stop", "mode": "manual",
                        }))
                        state["turn_blocked"] = False
                        state["stt_deadline"] = loop.time() + 20.0
                        state["metrics"]["mic_gate_open"] = False
                        state["status"]["audio_state"] = "PROCESSING"
                        self._event(key, "utterance_limit_finalized",
                                    max_seconds=max_utterance_s)
                        return
                    state["turn_blocked"] = True
                    state["suppress_tts"] = True
                    if state.get("wake_word_mode"):
                        state.update(awaiting_wake_word=True,
                                     wake_command_active=False,
                                     wake_command_speech_started=False,
                                     wake_command_transcript_seen=False,
                                     wake_probe_rejected=True,
                                     wake_probe_in_flight=False,
                                     wake_probe_waiting_stt=False,
                                     followup_pending=False,
                                     followup_deadline=None,
                                     followup_turn_active=False,
                                     hallucination_retry_count=0)
                    state["status"]["audio_state"] = (
                        "PROCESSING_WAKE_WORD"
                        if state.get("wake_word_mode") and state.get("awaiting_wake_word")
                        else "PROCESSING"
                    )
                    if state.get("metrics") is not None:
                        state["metrics"]["mic_gate_open"] = False
                    if probe:
                        state["wake_probe_waiting_stt"] = True
                        state["wake_probe_deadline"] = now + 12.0
                    if pcm_buffer:
                        padded = bytes(pcm_buffer) + bytes(1920 - len(pcm_buffer))
                        await self._send_ws(state, ws, encoder.encode(padded[:1920], 960))
                        state["metrics"]["packets_sent"] += 1
                        pcm_buffer.clear()
                    await self._send_ws(state, ws, json.dumps({
                        "session_id": state["status"].get("session_id"),
                        "type": "listen", "state": "stop", "mode": "manual",
                    }))
                    self._event(key, "speech_gate_cutoff", max_seconds=max_utterance_s)
                    if state.get("wake_word_mode"):
                        # Motor hum can hold the RMS gate open until this
                        # cutoff. Cancel the unusable server turn and rearm
                        # Alex locally; otherwise PROCESSING can persist
                        # indefinitely with no mic task left to finish it.
                        try:
                            await self._send_ws(state, ws, json.dumps({
                                "session_id": state["status"].get("session_id"),
                                "type": "abort", "reason": "speech_gate_cutoff",
                            }))
                        except Exception as exc:
                            self._event(key, "speech_gate_abort_error",
                                        message=str(exc)[:160])
                        state["status"]["audio_state"] = "RETURNING_TO_STANDBY"
                        await self._play_finished_cue(
                            key, state, force=True, reason="speech_gate_cutoff")
                        self._schedule_wake_rearm(key, state, ws, cue=False)
                    return
                if speech_started and last_voice is not None and now - last_voice >= silence_after_voice_s:
                    if probe:
                        state["wake_probe_waiting_stt"] = True
                        state["wake_probe_deadline"] = now + 12.0
                    if pcm_buffer:
                        padded = bytes(pcm_buffer) + bytes(1920 - len(pcm_buffer))
                        await self._send_ws(state, ws, encoder.encode(padded[:1920], 960))
                        state["metrics"]["packets_sent"] += 1
                        pcm_buffer.clear()
                    await self._send_ws(state, ws, json.dumps({
                        "session_id": state["status"].get("session_id"),
                        "type": "listen", "state": "stop", "mode": "manual",
                    }))
                    if state.get("wake_word_mode") and state.get("wake_command_active"):
                        state["stt_deadline"] = loop.time() + 20.0
                    state["status"]["audio_state"] = "PROCESSING"
                    if state.get("wake_word_mode") and state.get("awaiting_wake_word"):
                        state["status"]["audio_state"] = "PROCESSING_WAKE_WORD"
                    if state.get("metrics") is not None:
                        state["metrics"]["mic_gate_open"] = False
                    self._event(key, "robot_audio_stopped", reason="vad_silence")
                    return
        except asyncio.CancelledError:
            raise

    async def _publish(self, key, item):
        state = self._connections.get(key)
        if not state:
            return
        for queue in list(state["subscribers"].values()):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
                state["metrics"]["dropped_frames"] += 1
            await queue.put(item)
        state["metrics"]["queue_depth"] = max((q.qsize() for q in state["subscribers"].values()), default=0)

    async def subscribe_audio(self, profile_id, owner):
        state = self._connections.get(str(profile_id))
        if not state or state["status"]["state"] != "READY":
            raise RuntimeError("Xiaozhi protocol is not READY")
        if state["audio_owner"] and state["audio_owner"] != owner:
            raise PermissionError("another browser audio session owns this profile")
        queue = asyncio.Queue(maxsize=8)
        state["audio_owner"] = owner
        state["subscribers"][owner] = queue
        return queue

    async def unsubscribe_audio(self, profile_id, owner):
        state = self._connections.get(str(profile_id))
        if not state:
            return
        state["subscribers"].pop(owner, None)
        if state["audio_owner"] == owner:
            state["audio_owner"] = None
            state["audio_buffer"] = bytearray()
            if state["status"]["state"] == "READY":
                state["status"]["audio_state"] = "READY"

    async def send_json(self, profile_id, message):
        state = self._connections.get(str(profile_id))
        ws = state.get("ws") if state else None
        if not ws:
            raise RuntimeError("Xiaozhi transport is not connected")
        await self._send_ws(state, ws, json.dumps(message, separators=(",", ":")))

    async def send_opus(self, profile_id, packet):
        state = self._connections.get(str(profile_id))
        ws = state.get("ws") if state else None
        if not ws:
            raise RuntimeError("Xiaozhi transport is not connected")
        await self._send_ws(state, ws, packet)
        state["metrics"]["packets_sent"] += 1

    async def _send_ws(self, state, ws, data):
        lock = state.get("ws_send_lock")
        if lock is None:
            await ws.send(data)
            return
        async with lock:
            await ws.send(data)


manager = ConnectionManager()
