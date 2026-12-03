"""
camera_supervisor.py — Spawn + giám sát tiến trình camera_process.py (tách
capture camera D435i ra khỏi process chính — xem docstring camera_process.py
cho lý do: tranh CPU/GIL với FSM heartbeat của locomotion.py khi chạy chung
process, đo được FSM refresh rơi 0-17/59 lần/60s tuỳ mức giảm tải camera).

Mô phỏng đúng pattern drivers/sensors.py's _reader_loop (spawn subprocess, tự
respawn nếu chết ngoài ý muốn) nhưng đơn giản hơn: camera_process.py tự log ra
file riêng (không cần parse stdout như sensors.py phải parse block dữ liệu),
supervisor ở đây chỉ Popen + wait() + respawn có backoff.
"""

import os
import socket
import subprocess
import sys
import threading
import time
from typing import Optional

CAMERA_PROC_PORT = int(os.environ.get("CAMERA_PROC_PORT", "8091"))
_LOG_PATH = os.environ.get("CAMERA_PROC_LOG", "/tmp/g1-dashboard-camera.log")
_BACKOFF_S = 2.0

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # backend/
_SCRIPT_PATH = os.path.join(_BACKEND_DIR, "camera_process.py")

_lock = threading.Lock()
_proc: Optional[subprocess.Popen] = None
_thread: Optional[threading.Thread] = None
_shutting_down = False


def _spawn(iface: str) -> subprocess.Popen:
    log = open(_LOG_PATH, "a", buffering=1)
    try:
        proc = subprocess.Popen(
            [sys.executable, "-u", _SCRIPT_PATH, "--iface", iface, "--port", str(CAMERA_PROC_PORT)],
            stdout=log, stderr=subprocess.STDOUT,
        )
    finally:
        # Con đã dup fd qua exec — đóng bản của cha ngay, không giữ mở tới
        # khi process bị GC (fd leak nếu respawn nhiều lần).
        log.close()
    return proc


def _supervise_loop(iface: str):
    global _proc
    port_busy_reported = False
    while True:
        # A previous backend's camera child may still be shutting down. Wait
        # for its port instead of repeatedly starting duplicate DDS readers.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(0.2)
            port_busy = probe.connect_ex(("127.0.0.1", CAMERA_PROC_PORT)) == 0
        if port_busy:
            with _lock:
                if _shutting_down:
                    return
            if not port_busy_reported:
                print(f"[camera-supervisor] port {CAMERA_PROC_PORT} is occupied; waiting before spawn")
                port_busy_reported = True
            time.sleep(_BACKOFF_S)
            continue
        port_busy_reported = False
        with _lock:
            if _shutting_down:
                return
            proc = _spawn(iface)
            _proc = proc
        print(f"[camera-supervisor] camera_process.py PID {proc.pid} "
              f"(iface={iface}, port={CAMERA_PROC_PORT}, log={_LOG_PATH})")
        proc.wait()
        with _lock:
            if _shutting_down:
                return
            print(f"[camera-supervisor] camera_process.py thoát (code={proc.returncode}) "
                  f"— respawn sau {_BACKOFF_S}s")
        time.sleep(_BACKOFF_S)


def start(iface: str) -> None:
    """NON-BLOCKING — spawn thread giám sát, tự respawn nếu camera_process.py
    chết ngoài ý muốn. Gọi lại lần 2 là no-op (đã có thread chạy)."""
    global _thread, _shutting_down
    with _lock:
        if _thread is not None:
            return
        _shutting_down = False
        _thread = threading.Thread(target=_supervise_loop, args=(iface,), daemon=True)
        _thread.start()


def stop() -> None:
    """Dừng hẳn — đặt cờ ngừng respawn rồi SIGTERM/SIGKILL tiến trình con,
    CHỜ XONG luôn (giống joint_control.stop()/locomotion.stop() — đường tắt
    máy phải chắc chắn dọn sạch trước khi trả về)."""
    global _proc, _thread, _shutting_down
    with _lock:
        _shutting_down = True
        proc = _proc
    if proc is not None:
        try:
            proc.terminate()
            proc.wait(timeout=3.0)
        except Exception:
            try:
                proc.kill()
                proc.wait(timeout=1.0)
            except Exception:
                pass
    _thread = None
