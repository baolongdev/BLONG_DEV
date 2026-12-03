"""Teleimager ZMQ color bridge — drains frames from teleimager-server."""

import os
import select
import subprocess
import threading
import time
from typing import Any, Dict, Optional, Tuple

import numpy as np

try:
    import cv2
except ImportError:
    cv2 = None

from .constants import (
    STALE_SEC,
    STREAM_FPS,
    TELEIMAGER_PYTHON,
    TELEIMAGER_ZMQ_HOST,
    TELEIMAGER_ZMQ_PORT,
)


def probe_zmq_once(timeout_ms: int = 400) -> bool:
    """Kiểm tra nhanh xem teleimager có publish ZMQ không."""
    if not os.path.isfile(TELEIMAGER_PYTHON):
        return False
    script = f"""
import zmq
ctx = zmq.Context.instance()
sock = ctx.socket(zmq.SUB)
sock.connect("tcp://{TELEIMAGER_ZMQ_HOST}:{TELEIMAGER_ZMQ_PORT}")
sock.setsockopt_string(zmq.SUBSCRIBE, "")
sock.setsockopt(zmq.RCVTIMEO, {timeout_ms})
try:
    data = sock.recv()
    print(len(data))
except Exception:
    print(0)
"""
    try:
        out = subprocess.run(
            [TELEIMAGER_PYTHON, "-c", script],
            capture_output=True,
            text=True,
            timeout=max(1.0, timeout_ms / 1000.0 + 0.5),
        )
        return out.stdout.strip().isdigit() and int(out.stdout.strip()) > 0
    except Exception:
        return False


class TeleimagerColorBridge:
    """Drain ZMQ trong subprocess; parent đọc stdout không block."""

    _WORKER = f"""
import time, zmq
ctx = zmq.Context.instance()
sock = ctx.socket(zmq.SUB)
sock.connect("tcp://{TELEIMAGER_ZMQ_HOST}:{TELEIMAGER_ZMQ_PORT}")
sock.setsockopt_string(zmq.SUBSCRIBE, "")
sock.setsockopt(zmq.RCVHWM, 1)
sock.setsockopt(zmq.CONFLATE, 1)
poller = zmq.Poller()
poller.register(sock, zmq.POLLIN)
while True:
    events = dict(poller.poll(80))
    if sock not in events:
        continue
    try:
        data = sock.recv(zmq.NOBLOCK)
    except Exception:
        continue
    if not data:
        continue
    import sys
    sys.stdout.buffer.write(len(data).to_bytes(4, "big"))
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()
"""

    def __init__(self) -> None:
        self._proc: Optional[subprocess.Popen] = None
        self._latest_jpeg: Optional[bytes] = None
        self._latest_ts = 0.0
        self._frame_id = 0
        self._fps = 0.0
        self._last_fps_ts = 0.0
        self._error: Optional[str] = None
        self._running = True
        self._spawn_worker()
        self._pump_thread = threading.Thread(target=self._pump_loop, daemon=True)
        self._pump_thread.start()

    def _spawn_worker(self) -> None:
        if self._proc and self._proc.poll() is None:
            try:
                if self._proc.stdin:
                    self._proc.stdin.close()
                self._proc.kill()
            except Exception:
                pass
        if not os.path.isfile(TELEIMAGER_PYTHON):
            self._error = f"teleimager python not found: {TELEIMAGER_PYTHON}"
            self._proc = None
            return
        try:
            self._proc = subprocess.Popen(
                [TELEIMAGER_PYTHON, "-c", self._WORKER],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
            )
            self._error = None
        except Exception as exc:
            self._error = str(exc)
            self._proc = None

    def _pump_loop(self) -> None:
        while self._running:
            proc = self._proc
            if not proc or proc.poll() is not None:
                time.sleep(0.5)
                self._spawn_worker()
                continue
            stdout = proc.stdout
            if not stdout:
                time.sleep(0.1)
                continue
            try:
                ready, _, _ = select.select([stdout], [], [], 0.12)
                if not ready:
                    continue
                hdr = stdout.read(4)
                if len(hdr) < 4:
                    continue
                size = int.from_bytes(hdr, "big")
                if size <= 0 or size > 5_000_000:
                    continue
                data = stdout.read(size)
                if len(data) != size:
                    continue
                now = time.time()
                self._latest_jpeg = data
                self._latest_ts = now
                self._frame_id += 1
                if self._last_fps_ts > 0:
                    dt = now - self._last_fps_ts
                    if dt > 0.01:
                        self._fps = round(1.0 / dt, 1)
                self._last_fps_ts = now
            except Exception as exc:
                self._error = str(exc)
                time.sleep(0.2)

    def get_latest(self) -> Tuple[Optional[bytes], Dict[str, Any]]:
        jpg = self._latest_jpeg
        meta: Dict[str, Any] = {
            "frame_id": self._frame_id,
            "ts": self._latest_ts,
            "fps": self._fps or float(STREAM_FPS),
        }
        if jpg and cv2 is not None:
            arr = np.frombuffer(jpg, dtype=np.uint8)
            bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if bgr is not None:
                h, w = bgr.shape[:2]
                meta["width"] = w
                meta["height"] = h
        return jpg, meta

    @property
    def error(self) -> Optional[str]:
        return self._error

    @property
    def alive(self) -> bool:
        return self._latest_jpeg is not None and (time.time() - self._latest_ts) < STALE_SEC

    def stop(self, join: bool = True) -> None:
        self._running = False
        proc = self._proc
        if proc is not None:
            try:
                proc.kill()
            except Exception:
                pass
            self._proc = None
        if join and self._pump_thread is not None:
            self._pump_thread.join(timeout=1.0)
