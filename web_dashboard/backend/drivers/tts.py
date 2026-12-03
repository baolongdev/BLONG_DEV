"""Google TTS cho cảnh báo: tổng hợp theo nhu cầu, cache và thêm cue PCM."""

from __future__ import annotations

import hashlib
import math
import os
import shutil
import struct
import subprocess
import tempfile
import threading
from pathlib import Path

from . import speech_catalog


TTS_CACHE_DIR = Path(__file__).resolve().parent.parent / ".tts_cache"
TTS_TLD = os.environ.get("G1_TTS_TLD", "com.vn")
TTS_SLOW = os.environ.get("G1_TTS_SLOW", "0").lower() in {"1", "true", "yes"}
RATE = 16000
WIDTH = 2
_locks_guard = threading.Lock()
_locks: dict[str, threading.Lock] = {}


def _key_lock(key: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def _tone(freq: float, duration_s: float, volume: float = 0.22) -> bytes:
    count = int(RATE * duration_s)
    fade = max(1, int(RATE * 0.018))
    samples = []
    for i in range(count):
        envelope = min(1.0, i / fade, (count - i - 1) / fade)
        value = int(32767 * volume * max(0.0, envelope) * math.sin(2 * math.pi * freq * i / RATE))
        samples.append(value)
    return struct.pack(f"<{len(samples)}h", *samples)


def cue_pcm(cue: str) -> bytes:
    """Cue ngắn, nhỏ hơn giọng nói; không cần lưu thêm asset WAV."""
    silence = b"\x00\x00" * int(RATE * 0.06)
    gap = b"\x00\x00" * int(RATE * 0.12)
    patterns = {
        "info": [(660, 0.10)],
        "success": [(660, 0.08), (880, 0.12)],
        "warning": [(520, 0.11), (520, 0.11)],
        "critical": [(420, 0.12), (760, 0.12), (420, 0.14)],
    }
    tones = patterns.get(cue, patterns["info"])
    return silence.join(_tone(freq, duration) for freq, duration in tones) + gap


def _synthesize_speech(text: str, locale: str, output_pcm: Path) -> None:
    try:
        from gtts import gTTS
    except ImportError as exc:
        raise RuntimeError("thiếu gTTS; cài bằng: python -m pip install gTTS") from exc
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("không tìm thấy ffmpeg trên PATH")

    with tempfile.TemporaryDirectory(prefix="g1-tts-") as tmp_dir:
        mp3 = Path(tmp_dir) / "speech.mp3"
        gTTS(text=text, lang=locale, tld=TTS_TLD, slow=TTS_SLOW).save(str(mp3))
        subprocess.run([
            ffmpeg, "-y", "-loglevel", "error", "-i", str(mp3),
            "-f", "s16le", "-acodec", "pcm_s16le", "-ar", str(RATE),
            "-ac", "1", str(output_pcm),
        ], check=True)


def synthesize_preview(text: str, locale: str | None = None) -> bytes:
    """PCM thoại thô (không cue) cho một câu bất kỳ — dùng để "nghe thử" khi
    chỉnh text trong trang catalog, KHÔNG cache theo event key vì đây là văn
    bản tạm/chưa lưu (có thể khác câu đã lưu ở lần gọi trước)."""
    lang = speech_catalog.normalize_locale(locale)
    text = (text or "").strip()
    if not text:
        raise ValueError("câu thoại rỗng")
    with tempfile.TemporaryDirectory(prefix="g1-tts-preview-") as tmp_dir:
        pcm_path = Path(tmp_dir) / "preview.pcm"
        _synthesize_speech(text, lang, pcm_path)
        return pcm_path.read_bytes()


def render_event(event: str, cue: str, locale: str | None = None) -> tuple[bytes, dict]:
    """Trả PCM cue+speech. Cache chỉ phần speech để đổi cue không gọi Google lại."""
    lang = speech_catalog.normalize_locale(locale)
    text = speech_catalog.get_message(event, lang)
    digest = hashlib.sha256(f"v1\0{lang}\0{TTS_TLD}\0{TTS_SLOW}\0{text}".encode()).hexdigest()[:24]
    path = TTS_CACHE_DIR / f"{event}-{digest}.pcm"
    cached = path.is_file()
    if not cached:
        with _key_lock(str(path)):
            if not path.is_file():
                TTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(".tmp")
                try:
                    _synthesize_speech(text, lang, tmp)
                    tmp.replace(path)
                finally:
                    tmp.unlink(missing_ok=True)
            cached = False
    speech = path.read_bytes()
    pcm = cue_pcm(cue) + speech
    return pcm, {"event": event, "locale": lang, "text": text, "cached": cached}
