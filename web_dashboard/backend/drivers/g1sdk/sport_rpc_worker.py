"""Small isolated Unitree sport RPC worker.

The dashboard has many DDS subscribers and RPC clients.  The sport client is
kept in a clean process so its request/response queue cannot be starved by
unrelated dashboard traffic.  Communication with the parent is newline JSON;
robot commands never come from the browser directly.
"""

from __future__ import annotations

import json
import sys

from unitree_sdk2py.core.channel import ChannelFactoryInitialize
from unitree_sdk2py.g1.loco.g1_loco_client import LocoClient


def main() -> int:
    iface = sys.argv[1] if len(sys.argv) > 1 else None
    if iface:
        ChannelFactoryInitialize(0, iface)
    else:
        ChannelFactoryInitialize(0)
    client = LocoClient()
    client.SetTimeout(3.0)
    client.Init()

    for line in sys.stdin:
        try:
            request = json.loads(line)
            method = request["method"]
            args = request.get("args", [])
            result = getattr(client, method)(*args)
            payload = {"ok": True, "result": result}
        except Exception as exc:  # return errors without killing the worker
            payload = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        sys.stdout.write(json.dumps(payload, separators=(",", ":")) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
