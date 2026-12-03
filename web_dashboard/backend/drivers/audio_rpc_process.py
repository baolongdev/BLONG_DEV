"""AudioClient-compatible proxy with bounded, request-ID checked IPC.

Audio DDS entities live outside the telemetry-heavy dashboard process.
A failed exchange is never resent: a timed-out PCM request may have played.
The worker is discarded on IPC failure so a late reply cannot acknowledge a
subsequent PCM block. SDK/server return codes remain visible to the caller.
"""
import base64
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import threading
import time


class AudioRpcProcess:
    def __init__(self, iface, *, worker_path=None):
        self._iface = iface
        self._worker_path = worker_path or Path(__file__).with_name("audio_rpc_worker.py")
        self._proc = None
        self._buffer = b""
        self._lock = threading.RLock()
        self._timeout = 2.0
        self._sequence = 0

    def SetTimeout(self, seconds):
        self._timeout = float(seconds)

    def _receive(self, deadline):
        while b"\n" not in self._buffer:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self._proc.stdout], [], [], remaining)[0]:
                raise TimeoutError("audio worker response timeout")
            data = os.read(self._proc.stdout.fileno(), 65536)
            if not data:
                raise RuntimeError("audio worker closed response pipe")
            self._buffer += data
        line, self._buffer = self._buffer.split(b"\n", 1)
        return json.loads(line)

    def Init(self):
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return
            self.close()
            self._proc = subprocess.Popen(
                [sys.executable, "-u", str(self._worker_path), self._iface],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=sys.stderr, bufsize=0, start_new_session=True)
            try:
                if self._receive(time.monotonic() + 8.0) != {"ready": True}:
                    raise RuntimeError("invalid audio worker startup reply")
            except Exception:
                self.close()
                raise

    def _call(self, method, *args):
        with self._lock:
            self.Init()
            self._sequence += 1
            request_id = self._sequence
            payload = json.dumps({"id": request_id, "method": method,
                                  "args": args, "timeout": self._timeout},
                                 separators=(",", ":")).encode() + b"\n"
            deadline = time.monotonic() + self._timeout + 1.0
            try:
                offset = 0
                while offset < len(payload):
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not select.select([], [self._proc.stdin], [], remaining)[1]:
                        raise TimeoutError("audio worker write timeout")
                    offset += os.write(self._proc.stdin.fileno(), payload[offset:offset + 4096])
                response = self._receive(deadline)
                if response.get("id") != request_id:
                    raise RuntimeError("audio worker response ID mismatch")
                if not response.get("ok"):
                    raise RuntimeError(response.get("error", "audio worker failed"))
                return response.get("result")
            except Exception:
                self.close()
                raise

    def GetVolume(self):
        return self._call("GetVolume")

    def SetVolume(self, volume):
        return self._call("SetVolume", volume)

    def TtsMaker(self, text, speaker_id):
        return self._call("TtsMaker", text, speaker_id)

    def PlayStream(self, app_name, stream_id, pcm):
        return self._call("PlayStream", app_name, stream_id,
                          base64.b64encode(pcm).decode("ascii"))

    def PlayStop(self, app_name):
        return self._call("PlayStop", app_name)

    def close(self):
        with self._lock:
            proc, self._proc = self._proc, None
            self._buffer = b""
            if proc is None:
                return
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=1.0)
            for pipe in (proc.stdin, proc.stdout):
                if pipe:
                    pipe.close()
