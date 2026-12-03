"""
system_monitor.py — Lightweight host system stats reader.

Sampling chạy trong THREAD NỀN riêng (~2 Hz); `get_system_stats()` chỉ đọc
snapshot đã cache nên KHÔNG BAO GIỜ block. Điều này quan trọng vì hàm này
được gọi ngay trong vòng lặp SSE: trước đây tegrastats/nvidia-smi có thể
chặn tới ~1-2 giây → luồng sensor (pose/rpy) bị đứng theo.
"""

from __future__ import annotations

import atexit
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

import psutil

# ---------------------------------------------------------------------------
# CPU
# ---------------------------------------------------------------------------


def _read_cpu() -> dict[str, Any]:
    """Return CPU avg + per-core usage percentages (delta từ lần gọi trước)."""
    avg = psutil.cpu_percent(interval=0)
    cores = psutil.cpu_percent(interval=0, percpu=True)

    return {
        "cpuCount": psutil.cpu_count() or 0,
        "cpuAvg": round(avg, 1),
        "cpuCores": [round(c, 1) for c in cores],
    }


# ---------------------------------------------------------------------------
# RAM
# ---------------------------------------------------------------------------


def _read_ram() -> dict[str, Any]:
    m = psutil.virtual_memory()
    return {
        "ramTotal": round(m.total / (1024**3), 1),          # GB
        "ramUsed": round(m.used / (1024**3), 1),            # GB
        "ramPercent": round(m.percent, 1),
    }


# ---------------------------------------------------------------------------
# Thermal zones (Linux /sys/class/thermal/)
# ---------------------------------------------------------------------------

_THERMAL_DIR = Path("/sys/class/thermal")


def _read_thermals() -> list[dict[str, Any]]:
    zones: list[dict[str, Any]] = []
    if not _THERMAL_DIR.is_dir():
        return zones
    for zone_dir in sorted(_THERMAL_DIR.iterdir()):
        if not zone_dir.name.startswith("thermal_zone"):
            continue
        type_file = zone_dir / "type"
        temp_file = zone_dir / "temp"
        if not temp_file.exists():
            continue
        try:
            raw = int(temp_file.read_text().strip())
            temp_c = round(raw / 1000.0, 1)
        except (ValueError, OSError):
            continue
        zone_name = type_file.read_text().strip() if type_file.exists() else zone_dir.name
        zones.append({"name": zone_name, "tempC": temp_c})
    return zones


# ---------------------------------------------------------------------------
# GPU (tegrastats / nvidia-smi, best-effort — luôn chạy ngoài luồng SSE)
# ---------------------------------------------------------------------------

_gpu_lock = threading.Lock()
_gpu: dict[str, Any] | None = None
_gpu_started = False
_tegrastats_alive = False
_tegrastats_proc: subprocess.Popen | None = None
_nvidia_available: bool | None = None
_nvidia_last_ts: float = 0.0
_NVIDIA_INTERVAL = 5.0


def _parse_tegrastats_line(line: str) -> dict[str, Any] | None:
    """Parse một dòng tegrastats lấy GPU load + temp."""
    result: dict[str, Any] = {}

    # GPU load: "GR3D_FREQ 45%" or "GR3D_FREQ 0%@306000000"
    gpu_match = re.search(r"GR3D_FREQ\s+(\d+)%", line)
    if gpu_match:
        result["gpuLoad"] = float(gpu_match.group(1))

    # GPU temp: "GPU@65.187C"
    gpu_temp = re.search(r"GPU@([\d.]+)C", line)
    if gpu_temp:
        result["gpuTemp"] = round(float(gpu_temp.group(1)), 1)

    return result or None


def _tegrastats_loop() -> None:
    """Chạy tegrastats MỘT LẦN, đọc liên tục stdout → cache _gpu.

    Trước đây mỗi lần đọc là một fork + chờ dòng đầu (tới 1.5s) ngay trong
    vòng lặp SSE. Giờ tiến trình sống suốt vòng đời server, thread này chỉ
    ngồi chờ dòng mới.
    """
    global _gpu, _tegrastats_alive, _tegrastats_proc  # noqa: PLW0603

    try:
        _tegrastats_proc = subprocess.Popen(
            ["tegrastats", "--interval", "1000"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
    except (FileNotFoundError, OSError, ValueError):
        _tegrastats_alive = False
        return

    try:
        for line in _tegrastats_proc.stdout:
            if "GR3D_FREQ" not in line:
                continue
            parsed = _parse_tegrastats_line(line)
            if parsed:
                _tegrastats_alive = True
                with _gpu_lock:
                    _gpu = parsed
    except Exception:
        pass
    finally:
        _tegrastats_alive = False
        _stop_tegrastats()


def _stop_tegrastats() -> None:
    global _tegrastats_proc  # noqa: PLW0603
    proc, _tegrastats_proc = _tegrastats_proc, None
    if proc is None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=1.0)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _read_nvidia_smi() -> dict[str, Any] | None:
    """Fallback desktop. Chỉ gọi từ thread sampler (được phép block)."""
    global _nvidia_available, _nvidia_last_ts  # noqa: PLW0603

    if _nvidia_available is False:
        return None

    now = time.monotonic()
    if _nvidia_last_ts and (now - _nvidia_last_ts) < _NVIDIA_INTERVAL:
        with _gpu_lock:
            return _gpu
    _nvidia_last_ts = now

    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=utilization.gpu,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            timeout=2,
            stderr=subprocess.DEVNULL,
        )
        line = out.decode().strip()
        if not line:
            _nvidia_available = False
            return None
        parts = line.split(", ")
        _nvidia_available = True
        return {
            "gpuLoad": round(float(parts[0]), 1),
            "gpuTemp": round(float(parts[1]), 1),
        }
    except Exception:
        _nvidia_available = False
        return None


def _read_gpu() -> dict[str, Any] | None:
    """Đọc GPU — gọi từ thread sampler, không bao giờ từ luồng SSE."""
    global _gpu, _gpu_started  # noqa: PLW0603

    if not _gpu_started:
        _gpu_started = True
        threading.Thread(target=_tegrastats_loop, daemon=True,
                         name="tegrastats-reader").start()
        atexit.register(_stop_tegrastats)

    with _gpu_lock:
        cached = _gpu
    if cached and _tegrastats_alive:
        return cached

    result = _read_nvidia_smi()
    if result:
        with _gpu_lock:
            _gpu = result
        return result
    return cached


# ---------------------------------------------------------------------------
# Power rails (hwmon ina3221, best-effort)
# ---------------------------------------------------------------------------

_INA3221_DIR: Path | None = None


def _find_ina3221() -> Path | None:
    hwmon_base = Path("/sys/class/hwmon")
    if not hwmon_base.is_dir():
        return None
    for hwmon in hwmon_base.iterdir():
        name_file = hwmon / "name"
        if name_file.exists() and name_file.read_text().strip() == "ina3221":
            return hwmon
    return None


def _read_power_rails() -> list[dict[str, Any]]:
    global _INA3221_DIR  # noqa: PLW0603

    if _INA3221_DIR is None:
        _INA3221_DIR = _find_ina3221()

    if _INA3221_DIR is None:
        return []

    rails: list[dict[str, Any]] = []
    for i in range(1, 4):  # ina3221 has 3 channels
        try:
            raw_v = (_INA3221_DIR / f"in{i}_input").read_text().strip()
            raw_c = (_INA3221_DIR / f"curr{i}_input").read_text().strip()
            label_file = _INA3221_DIR / f"in{i}_label"
            label = label_file.read_text().strip() if label_file.exists() else f"rail{i}"

            # ina3221 voltage in mV, current in mA
            voltage_v = round(int(raw_v) / 1000.0, 2) if raw_v else 0.0
            current_a = round(int(raw_c) / 1000.0, 2) if raw_c else 0.0
            power_w = round(voltage_v * current_a, 1)

            rails.append({
                "name": label,
                "voltage": voltage_v,
                "current": current_a,
                "power": power_w,
            })
        except (ValueError, OSError):
            continue

    return rails


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

_state_lock = threading.Lock()
_last_system: dict[str, Any] | None = None
_sampler_started = False
_SYSTEM_HZ = 2.0  # tần số sampling của thread nền


def _collect(include_gpu: bool = True) -> dict[str, Any]:
    """Đọc toàn bộ stats một lượt (có thể block — chỉ gọi từ thread sampler)."""
    stats: dict[str, Any] = {
        "ts": time.time(),
        **_read_cpu(),
        **_read_ram(),
    }

    thermals = _read_thermals()
    if thermals:
        stats["thermalZones"] = thermals

    if include_gpu:
        gpu = _read_gpu()
        if gpu:
            stats["gpu"] = gpu

    power = _read_power_rails()
    if power:
        stats["powerRails"] = power

    return stats


def _sampler_loop() -> None:
    global _last_system  # noqa: PLW0603
    interval = 1.0 / _SYSTEM_HZ
    while True:
        try:
            stats = _collect()
            with _state_lock:
                _last_system = stats
        except Exception as e:
            print(f"[system_monitor] sampler error: {e}")
        time.sleep(interval)


def _ensure_sampler() -> None:
    global _sampler_started  # noqa: PLW0603
    with _state_lock:
        if _sampler_started:
            return
        _sampler_started = True
    threading.Thread(target=_sampler_loop, daemon=True,
                     name="system-monitor-sampler").start()


def get_system_stats() -> dict[str, Any]:
    """Snapshot stats của host — KHÔNG BLOCK (đọc cache do thread nền cập nhật).

    Lần gọi đầu tiên đọc nhanh CPU/RAM/thermal (bỏ GPU vì cần subprocess) để
    client không nhận dict rỗng, sau đó thread nền tự làm mới ~2 Hz.
    """
    global _last_system  # noqa: PLW0603

    _ensure_sampler()

    with _state_lock:
        if _last_system is not None:
            return _last_system

    stats = _collect(include_gpu=False)
    with _state_lock:
        if _last_system is None:
            _last_system = stats
        return _last_system
