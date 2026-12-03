"""PCM16 mono resampling helpers."""

from __future__ import annotations

import numpy as np


def resample_pcm16(pcm: bytes, source_rate: int, target_rate: int) -> bytes:
    if source_rate <= 0 or target_rate <= 0:
        raise ValueError("sample rates must be positive")
    if len(pcm) % 2:
        raise ValueError("PCM16 payload must be aligned")
    if source_rate == target_rate or not pcm:
        return bytes(pcm)
    samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
    target_length = max(1, round(len(samples) * target_rate / source_rate))
    source_x = np.linspace(0.0, 1.0, len(samples), endpoint=False)
    target_x = np.linspace(0.0, 1.0, target_length, endpoint=False)
    result = np.interp(target_x, source_x, samples)
    return np.clip(np.rint(result), -32768, 32767).astype("<i2").tobytes()
