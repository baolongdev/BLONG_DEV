"""Local G1 wake-word detector. PCM stays on the robot until Alex is heard.

Uses the distribution's PocketSphinx keyword model; no Xiaozhi connection is
opened for background noise. This optional native dependency is checked at
startup and reported as unavailable if absent.
"""

import asyncio
import audioop
import ctypes
import os
import time
from uuid import UUID

from drivers import audio as robot_audio

from .connection_manager import _high_pass_pcm16, manager
from . import storage

MODEL_ROOT = "/usr/share/pocketsphinx/model/en-us"
DEFAULT_KEYWORD = "alex"


class KeywordDetector:
    def __init__(self, keyword=DEFAULT_KEYWORD):
        model = os.path.join(MODEL_ROOT, "en-us")
        # The robot is addressed in Vietnamese as "A-lếch" as well as the
        # English "Alex". Keep both pronunciations in the local KWS lexicon;
        # the system CMU dictionary only contains the English pronunciation.
        dictionary = os.path.join(os.path.dirname(__file__), "alex.dict")
        if not os.path.isdir(model) or not os.path.isfile(dictionary):
            raise RuntimeError("PocketSphinx English model is unavailable")
        try:
            self._ps = ctypes.CDLL("libpocketsphinx.so.3")
            sphinxbase = ctypes.CDLL("libsphinxbase.so.3")
        except OSError as exc:
            raise RuntimeError("PocketSphinx library is unavailable") from exc

        self._ps.ps_args.restype = ctypes.c_void_p
        sphinxbase.cmd_ln_init.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
        sphinxbase.cmd_ln_init.restype = ctypes.c_void_p
        # 1e-18 missed voiced wake attempts on this G1. 1e-30 produced false
        # hits on motor noise in a quiet-room capture, so use a middle value.
        threshold = os.environ.get("G1_XIAOZHI_LOCAL_WAKE_THRESHOLD", "1e-24")
        config = sphinxbase.cmd_ln_init(
            None, self._ps.ps_args(), 1,
            ctypes.c_char_p(b"-hmm"), ctypes.c_char_p(os.fsencode(model)),
            ctypes.c_char_p(b"-dict"), ctypes.c_char_p(os.fsencode(dictionary)),
            ctypes.c_char_p(b"-keyphrase"), ctypes.c_char_p(keyword.encode("ascii")),
            ctypes.c_char_p(b"-kws_threshold"), ctypes.c_char_p(threshold.encode("ascii")),
            ctypes.c_char_p(b"-logfn"), ctypes.c_char_p(b"/dev/null"), None,
        )
        if not config:
            raise RuntimeError("PocketSphinx configuration failed")
        self._ps.ps_init.argtypes = [ctypes.c_void_p]
        self._ps.ps_init.restype = ctypes.c_void_p
        self._decoder = self._ps.ps_init(config)
        if not self._decoder:
            raise RuntimeError("PocketSphinx decoder failed to initialize")
        self._ps.ps_start_utt.argtypes = [ctypes.c_void_p]
        self._ps.ps_process_raw.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                            ctypes.c_int, ctypes.c_int]
        self._ps.ps_get_hyp.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self._ps.ps_get_hyp.restype = ctypes.c_char_p
        self._ps.ps_end_utt.argtypes = [ctypes.c_void_p]
        self._ps.ps_free.argtypes = [ctypes.c_void_p]
        if self._ps.ps_start_utt(self._decoder) < 0:
            self.close()
            raise RuntimeError("PocketSphinx could not start the utterance")
        self._last_trigger = 0.0

    def feed(self, pcm):
        if not self._decoder or len(pcm) < 2:
            return False
        usable = pcm[:len(pcm) - len(pcm) % 2]
        samples = (ctypes.c_int16 * (len(usable) // 2)).from_buffer_copy(usable)
        if self._ps.ps_process_raw(self._decoder, samples, len(samples), 0, 0) < 0:
            raise RuntimeError("PocketSphinx PCM processing failed")
        match = self._ps.ps_get_hyp(self._decoder, None)
        if not match:
            return False
        # Reset recognizer after each detection; one spoken word must not
        # generate a series of Connect attempts from the trailing packets.
        self.reset()
        now = time.monotonic()
        if now - self._last_trigger < 3.0:
            return False
        self._last_trigger = now
        return match.decode("utf-8", "ignore").casefold().strip() == DEFAULT_KEYWORD

    def reset(self):
        """Discard the previous conversation's acoustic context."""
        if self._decoder:
            self._ps.ps_end_utt(self._decoder)
            if self._ps.ps_start_utt(self._decoder) < 0:
                raise RuntimeError("PocketSphinx could not restart the utterance")

    def close(self):
        if self._decoder:
            self._ps.ps_end_utt(self._decoder)
            self._ps.ps_free(self._decoder)
            self._decoder = None


class OfflineWakeService:
    def __init__(self):
        self._task = None
        self.available = False
        self.error = None
        self.last_wake_at = None
        self._connecting = False
        self.frames_processed = 0
        self.last_frame_at = None
        self.last_rms = None
        self.mic_frames_skipped = 0
        self._last_mic_sequence = None
        self._profile_cache = None
        self._profile_refresh_at = 0.0

    async def _profiles_for_wake(self):
        loop = asyncio.get_running_loop()
        if self._profile_cache is None or loop.time() >= self._profile_refresh_at:
            self._profile_cache = await asyncio.to_thread(storage.list_profiles)
            self._profile_refresh_at = loop.time() + 1.0
        return self._profile_cache

    def _track_mic_sequence(self, sequence):
        if self._last_mic_sequence is not None:
            self.mic_frames_skipped += max(0, sequence - self._last_mic_sequence - 1)
        self._last_mic_sequence = sequence

    async def _detect_frame(self, detector, pcm, high_pass_state):
        clean = _high_pass_pcm16(pcm, high_pass_state)
        self.last_frame_at = time.time()
        self.last_rms = audioop.rms(clean, 2) if len(clean) >= 2 else 0
        self.frames_processed += 1
        # Keyword recognition has delayed output. Quiet trailing frames can
        # complete the word; dropping them used to lose an otherwise valid
        # Alex and retain acoustic context across unrelated calls.
        return await asyncio.to_thread(detector.feed, clean)

    def diagnostics(self):
        return {"frames_processed": self.frames_processed,
                "mic_frames_skipped": self.mic_frames_skipped,
                "last_frame_age_s": (round(time.time() - self.last_frame_at, 2)
                                     if self.last_frame_at is not None else None),
                "last_rms": self.last_rms,
                "error": self.error}

    def start(self):
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name="xiaozhi-offline-wake")

    async def stop(self):
        task, self._task = self._task, None
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self.available = False

    async def _run(self):
        detector = None
        try:
            detector = await asyncio.to_thread(KeywordDetector)
            self.available = True
            self.error = None
            sequence = robot_audio.latest_mic_frame_sequence()
            self._last_mic_sequence = sequence
            high_pass_state = [0.0, 0.0]
            was_connected = False
            ready_standby = False
            while True:
                # Configuration changes need not open SQLite for every 32 ms
                # PCM packet. Refresh off-loop once per second instead.
                profiles = await self._profiles_for_wake()
                if not profiles or not any(row.get("websocket_url") or row.get("ota_url") for row in profiles):
                    await asyncio.sleep(1)
                    sequence = robot_audio.latest_mic_frame_sequence()
                    self._last_mic_sequence = sequence
                    continue
                profile_id = UUID(profiles[0]["id"])
                current = manager.status(profile_id)
                # Keep local keyword spotting active while READY: the native
                # G1 ASR topic is subscribed but does not publish transcripts
                # on this robot, so a remote STT probe is an unreliable wake
                # detector. This consumes the existing PCM ring, no 2nd socket.
                if current["state"] == "READY" and current.get("wake_word_mode"):
                    was_connected = True
                    state = manager._connections.get(str(profile_id))
                    if state and state.get("awaiting_wake_word"):
                        if not ready_standby:
                            # A new standby period must not reuse audio from
                            # the previous answer or an interrupted command.
                            await asyncio.to_thread(detector.reset)
                            high_pass_state = [0.0, 0.0]
                            sequence = robot_audio.latest_mic_frame_sequence()
                            self._last_mic_sequence = sequence
                            ready_standby = True
                        frame = await asyncio.to_thread(robot_audio.wait_mic_frame, sequence, 0.25)
                        if frame:
                            sequence, pcm = frame
                            self._track_mic_sequence(sequence)
                            if (not robot_audio.get_play_state().get("playing")
                                    and not robot_audio.is_xiaozhi_playback_active()):
                                if await self._detect_frame(detector, pcm, high_pass_state):
                                    self.last_wake_at = time.time()
                                    await manager.accept_local_wake(profile_id)
                        continue
                    ready_standby = False
                    sequence = robot_audio.latest_mic_frame_sequence()
                    self._last_mic_sequence = sequence
                    await asyncio.sleep(0.1)
                    continue
                if current["state"] != "DISCONNECTED" or self._connecting:
                    ready_standby = False
                    await asyncio.sleep(0.25)
                    sequence = robot_audio.latest_mic_frame_sequence()
                    self._last_mic_sequence = sequence
                    was_connected = True
                    continue
                if was_connected:
                    await asyncio.to_thread(detector.close)
                    detector = await asyncio.to_thread(KeywordDetector)
                    high_pass_state = [0.0, 0.0]
                    was_connected = False
                    ready_standby = False
                    # Do not interpret the robot's last speaker tail as a
                    # fresh wake phrase after a server-initiated disconnect.
                    await asyncio.sleep(1.5)
                    sequence = robot_audio.latest_mic_frame_sequence()
                    self._last_mic_sequence = sequence
                    # No transport or queued TTS remains in DISCONNECTED.
                    # Clear a leftover software ownership flag so it cannot
                    # suppress local keyword detection forever.
                    robot_audio.set_xiaozhi_playback_active(False)
                frame = await asyncio.to_thread(robot_audio.wait_mic_frame, sequence, 0.3)
                if not frame:
                    continue
                sequence, pcm = frame
                self._track_mic_sequence(sequence)
                if (robot_audio.get_play_state().get("playing")
                        or robot_audio.is_xiaozhi_playback_active()):
                    continue
                if await self._detect_frame(detector, pcm, high_pass_state):
                    self.last_wake_at = time.time()
                    self._connecting = True
                    manager._offline_wake_pending.add(str(profile_id))
                    try:
                        from .one_click import connect
                        manager._event(profile_id, "offline_wake_connect_started",
                                       word=DEFAULT_KEYWORD)
                        result = await connect(profile_id, wake_triggered=True)
                        if (not result.get("ok") or result.get("setup_required")
                                or result.get("workflow") in {
                                    "activation_required", "failed", "provisioning_failed"
                                }):
                            manager._event(profile_id, "offline_wake_connect_failed",
                                           reason=result.get("workflow") or result.get("status"))
                            continue
                        deadline = asyncio.get_running_loop().time() + 15
                        while asyncio.get_running_loop().time() < deadline:
                            if manager.status(profile_id)["state"] == "READY":
                                accepted = await manager.accept_local_wake(profile_id)
                                if not accepted:
                                    manager._event(profile_id, "offline_wake_turn_not_armed",
                                                   reason="wake_standby_not_ready")
                                break
                            await asyncio.sleep(0.1)
                        else:
                            manager._event(profile_id, "offline_wake_connect_timeout")
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        self.error = str(exc)[:160]
                        manager._event(profile_id, "offline_wake_connect_error",
                                       message=self.error)
                    finally:
                        manager._offline_wake_pending.discard(str(profile_id))
                        self._connecting = False
                        sequence = robot_audio.latest_mic_frame_sequence()
                        self._last_mic_sequence = sequence
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.available = False
            self.error = str(exc)[:160]
        finally:
            if detector:
                await asyncio.to_thread(detector.close)


service = OfflineWakeService()
