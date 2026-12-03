#!/usr/bin/env python3
"""Local administrative and session CLI for foundationpose.service."""

import argparse
import json
import socket
import sys
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=("status", "load", "unload", "restart-worker", "start", "stop", "reset"),
    )
    parser.add_argument("--socket", default="/run/foundationpose/control.sock")
    args = parser.parse_args()
    request = {
        "command": args.command,
        "command_id": "cli-{}".format(time.time_ns()),
    }
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(15)
        client.connect(args.socket)
        client.sendall(json.dumps(request).encode("utf-8"))
        response = client.recv(65536)
    result = json.loads(response.decode("utf-8"))
    print(json.dumps(result, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ConnectionError, OSError, ValueError) as exc:
        print("foundationposectl: {}".format(exc), file=sys.stderr)
        raise SystemExit(2)
