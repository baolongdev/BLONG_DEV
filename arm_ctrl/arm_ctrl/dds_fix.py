"""Fix for CycloneDDS on aarch64 (Unitree G1).

Two bugs when running arm_ctrl on the G1 robot (aarch64 / Jetson):

1. **Segfault with multiple RPC clients** — CycloneDDS 0.10.2 crashes
   (SIGSEGV) when creating more than one DataWriter for the same IDL type
   in a single process.  All Unitree RPC clients use ``Request_`` type, so
   only one can exist at a time.  Fix: ``ChannelFactory.CreateChannel`` is
   patched to create a **separate DomainParticipant per RPC service**.

2. **iceoryx assertion on RPC write** — The ROS2 Humble CycloneDDS library
   (``/opt/ros/humble/lib/.../libddsc.so.0.10.5``) has iceoryx compiled in.
   Even with ``<SharedMemory><Enable>false</Enable></SharedMemory>`` in the
   XML config, the iceoryx write path triggers an assertion.
   Fix: force-load the system ``libddsc.so.0`` (no iceoryx) via ctypes
   before any DDS code, and strip ``<SharedMemory>`` from the XML config
   (the system library doesn't recognise that element).

Usage — import before any SDK code::

    import arm_ctrl.dds_fix  # noqa: F401
"""

from __future__ import annotations

import ctypes
import os
import re
import sys
import threading
from pathlib import Path
from typing import Any, Dict, Optional

# ---------------------------------------------------------------------------
# Fix 2a: Force-load the system libddsc.so.0 (no iceoryx) BEFORE any DDS
# code can load the ROS2 version via the dynamic linker.
# ---------------------------------------------------------------------------
_SYSTEM_LIBDDSC = Path("/usr/local/lib/libddsc.so.0")
if _SYSTEM_LIBDDSC.exists():
    try:
        ctypes.CDLL(str(_SYSTEM_LIBDDSC), mode=ctypes.RTLD_GLOBAL)
    except OSError:
        pass  # fall through to ROS2 version (will still hit iceoryx bug)

# Also set LD_LIBRARY_PATH so child processes (subprocess RPC helpers) pick
# up the system library too.
if _SYSTEM_LIBDDSC.parent.is_dir():
    _current = os.environ.get("LD_LIBRARY_PATH", "")
    _entries = [e for e in _current.split(":") if e]
    if str(_SYSTEM_LIBDDSC.parent) not in _entries:
        _entries.insert(0, str(_SYSTEM_LIBDDSC.parent))
        os.environ["LD_LIBRARY_PATH"] = ":".join(_entries)

# ---------------------------------------------------------------------------
# Fix 2b: Strip <SharedMemory> from SDK XML config (system libddsc doesn't
# recognise the element and refuses to create the Domain).
# ---------------------------------------------------------------------------
_SHARED_MEM_RE = re.compile(r"<SharedMemory>.*?</SharedMemory>", re.DOTALL)

try:
    import unitree_sdk2py.core.channel_config as _cc  # noqa: E402
    _cc.ChannelConfigHasInterface = _SHARED_MEM_RE.sub(
        "", _cc.ChannelConfigHasInterface
    )
except ImportError:
    pass

# ---------------------------------------------------------------------------
# SDK path
# ---------------------------------------------------------------------------
_SDK = Path.home() / "projects" / "unitree_sdk2_python"
if _SDK.is_dir() and str(_SDK) not in sys.path:
    sys.path.insert(0, str(_SDK))

from cyclonedds.domain import DomainParticipant  # noqa: E402
from cyclonedds.qos import Qos  # noqa: E402

from unitree_sdk2py.core.channel import (  # noqa: E402
    Channel,
    ChannelFactory,
)

_APPLY_ONCE = "__dds_fix_applied__"


def _extract_service(topic: str) -> Optional[str]:
    """Return the RPC service name from a Unitree DDS topic, or *None*."""
    parts = topic.split("/")
    if len(parts) >= 4 and parts[0] == "rt" and parts[1] == "api":
        return parts[2]
    return None


def apply_patch() -> None:
    """Patch ``ChannelFactory.CreateChannel`` to create a **separate
    ``DomainParticipant`` per RPC service**, avoiding the CycloneDDS
    segfault when multiple ``Request_`` DataWriters exist on the same
    participant.
    """
    if getattr(ChannelFactory, _APPLY_ONCE, False):
        return

    _orig_create_channel = ChannelFactory.CreateChannel

    _svc_participants: Dict[str, DomainParticipant] = {}
    _svc_lock = threading.Lock()
    _state: Dict[str, Any] = {"domain_id": 0}

    # Capture domain_id from Init
    _orig_init = ChannelFactory.Init

    def _patched_init(self, id: int, networkInterface: str = None,
                      qos: Qos = None) -> bool:
        result = _orig_init(self, id, networkInterface, qos)
        if result:
            _state["domain_id"] = id
        return result

    def _patched_create_channel(self, name: str, type: Any) -> Channel:
        service = _extract_service(name)
        if service is None:
            return _orig_create_channel(self, name, type)

        with _svc_lock:
            if service not in _svc_participants:
                _svc_participants[service] = DomainParticipant(
                    _state["domain_id"]
                )
            participant = _svc_participants[service]

        qos = getattr(self, f"_{ChannelFactory.__name__}__qos", None)
        return Channel(participant, name, type, qos)

    ChannelFactory.Init = _patched_init  # type: ignore[assignment]
    ChannelFactory.CreateChannel = _patched_create_channel  # type: ignore[assignment]
    setattr(ChannelFactory, _APPLY_ONCE, True)


# Auto-apply on import
apply_patch()
