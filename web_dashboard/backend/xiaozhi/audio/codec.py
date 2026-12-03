"""Small ctypes wrapper around the system libopus.

Keeping the codec in-process avoids spawning ffmpeg for every 60 ms packet and
keeps the browser gateway's transport as raw Opus, as required by Xiaozhi v1.
"""

from __future__ import annotations

import ctypes
import ctypes.util


class OpusError(RuntimeError):
    pass


def _load():
    name = ctypes.util.find_library("opus") or "libopus.so.0"
    try:
        lib = ctypes.CDLL(name)
    except OSError as exc:
        raise OpusError("libopus is not installed; install libopus0/libopus-dev") from exc

    lib.opus_encoder_create.argtypes = [ctypes.c_int32, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
    lib.opus_encoder_create.restype = ctypes.c_void_p
    lib.opus_encoder_destroy.argtypes = [ctypes.c_void_p]
    lib.opus_encode.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int16), ctypes.c_int, ctypes.POINTER(ctypes.c_ubyte), ctypes.c_int32]
    lib.opus_encode.restype = ctypes.c_int
    lib.opus_decoder_create.argtypes = [ctypes.c_int32, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
    lib.opus_decoder_create.restype = ctypes.c_void_p
    lib.opus_decoder_destroy.argtypes = [ctypes.c_void_p]
    lib.opus_decode.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ubyte), ctypes.c_int32, ctypes.POINTER(ctypes.c_int16), ctypes.c_int, ctypes.c_int]
    lib.opus_decode.restype = ctypes.c_int
    return lib


class OpusEncoder:
    def __init__(self, sample_rate: int = 16000, channels: int = 1):
        self.sample_rate = sample_rate
        self.channels = channels
        self._lib = _load()
        error = ctypes.c_int()
        self._handle = self._lib.opus_encoder_create(sample_rate, channels, 2049, ctypes.byref(error))
        if not self._handle or error.value != 0:
            raise OpusError(f"opus encoder init failed: {error.value}")

    def encode(self, pcm: bytes, frame_samples: int) -> bytes:
        if len(pcm) != frame_samples * self.channels * 2:
            raise ValueError("PCM frame has an invalid size")
        source = (ctypes.c_int16 * (len(pcm) // 2)).from_buffer_copy(pcm)
        output = (ctypes.c_ubyte * 4000)()
        size = self._lib.opus_encode(self._handle, source, frame_samples, output, len(output))
        if size < 0:
            raise OpusError(f"opus encode failed: {size}")
        return bytes(output[:size])

    def close(self):
        if self._handle:
            self._lib.opus_encoder_destroy(self._handle)
            self._handle = None

    def __del__(self):
        self.close()


class OpusDecoder:
    def __init__(self, sample_rate: int = 24000, channels: int = 1):
        self.sample_rate = sample_rate
        self.channels = channels
        self._lib = _load()
        error = ctypes.c_int()
        self._handle = self._lib.opus_decoder_create(sample_rate, channels, ctypes.byref(error))
        if not self._handle or error.value != 0:
            raise OpusError(f"opus decoder init failed: {error.value}")

    def decode(self, packet: bytes, max_frame_samples: int = 5760) -> bytes:
        encoded = (ctypes.c_ubyte * len(packet)).from_buffer_copy(packet)
        output = (ctypes.c_int16 * (max_frame_samples * self.channels))()
        size = self._lib.opus_decode(self._handle, encoded, len(packet), output, max_frame_samples, 0)
        if size < 0:
            raise OpusError(f"opus decode failed: {size}")
        return ctypes.string_at(output, size * self.channels * ctypes.sizeof(ctypes.c_int16))

    def close(self):
        if self._handle:
            self._lib.opus_decoder_destroy(self._handle)
            self._handle = None

    def __del__(self):
        self.close()
