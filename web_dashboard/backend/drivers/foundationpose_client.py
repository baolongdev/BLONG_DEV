"""Main-backend client for the FoundationPose cache in camera_process.

FoundationPose DDS is intentionally owned by ``camera_process.py``.  Opening a
second subscriber in the busy main backend caused multi-second gaps in status
and pose delivery, while the camera-process copy remained fresh.  Motion code
must read this small loopback JSON endpoint instead of subscribing to DDS a
second time.
"""

from __future__ import annotations

import os
from typing import Any

import httpx


CAMERA_PROC_PORT = int(os.environ.get("CAMERA_PROC_PORT", "8091"))
POSE_URL = f"http://127.0.0.1:{CAMERA_PROC_PORT}/api/perception/foundationpose/pose"
_REQUEST_TIMEOUT_S = float(os.environ.get("FOUNDATIONPOSE_PROXY_TIMEOUT_S", "0.75"))

# One alignment worker calls this synchronously.  Keeping the client alive
# avoids reconnecting TCP for every pose sample (FoundationPose is ~10 Hz).
_client = httpx.Client(
    timeout=httpx.Timeout(_REQUEST_TIMEOUT_S, connect=min(0.3, _REQUEST_TIMEOUT_S)),
)


def get_pose() -> dict[str, Any]:
    """Return the camera-process pose, or ``running=False`` on a bounded error.

    The caller owns retry/timeout policy.  No exception from loopback IPC is
    allowed to bypass box-alignment's mandatory zero-velocity cleanup.
    """
    try:
        response = _client.get(POSE_URL)
        response.raise_for_status()
        pose = response.json()
    except (httpx.HTTPError, ValueError) as error:
        return {
            "running": False,
            "source_error": f"camera process FoundationPose unavailable: {error}",
        }
    if not isinstance(pose, dict):
        return {
            "running": False,
            "source_error": "camera process returned a malformed FoundationPose pose",
        }
    return pose
