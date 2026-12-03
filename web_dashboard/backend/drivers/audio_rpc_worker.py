"""Isolated AudioClient process. Only the parent supplies commands and PCM."""
import base64
import contextlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    # Keep SDK diagnostics off the newline JSON protocol channel.
    with contextlib.redirect_stdout(sys.stderr):
        from drivers import dds_fix, dds
        from unitree_sdk2py.g1.audio.g1_audio_client import AudioClient
        ok, error = dds.ensure_factory(sys.argv[1])
        if not ok:
            raise RuntimeError(error)
        client = AudioClient()
        client.Init()
    print(json.dumps({"ready": True}), flush=True)
    allowed = {"GetVolume", "SetVolume", "PlayStream", "PlayStop", "TtsMaker"}
    for line in sys.stdin:
        request = json.loads(line)
        try:
            method = request["method"]
            if method not in allowed:
                raise ValueError("unsupported audio method")
            args = request.get("args", [])
            if method == "PlayStream":
                args[-1] = base64.b64decode(args[-1], validate=True)
            with contextlib.redirect_stdout(sys.stderr):
                client.SetTimeout(request["timeout"])
                result = getattr(client, method)(*args)
            response = {"id": request["id"], "ok": True, "result": result}
        except Exception as exc:
            response = {"id": request["id"], "ok": False,
                        "error": f"{type(exc).__name__}: {exc}"}
        print(json.dumps(response, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
