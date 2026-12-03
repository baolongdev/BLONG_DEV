import base64
import json
from pathlib import Path

import pytest

from drivers.audio_rpc_process import AudioRpcProcess


@pytest.fixture
def proxy(tmp_path):
    worker = tmp_path / "worker.py"
    calls = tmp_path / "calls.jsonl"
    worker.write_text('''
import base64,json,sys,time
print(json.dumps({"ready":True}),flush=True)
for line in sys.stdin:
    r=json.loads(line)
    with open(sys.argv[1],"a") as log: log.write(json.dumps(r)+"\\n")
    method=r["method"]
    result=0
    if method=="GetVolume": result=[0,{"volume":62}]
    if method=="PlayStream":
        app,stream,data=r["args"]
        if app=="slow": time.sleep(2)
        if app=="wrong-id": r["id"]+=1
        result=[3104 if app=="sdk-timeout" else 0,{"bytes":len(base64.b64decode(data))}]
    print(json.dumps({"id":r["id"],"ok":True,"result":result}),flush=True)
''')
    client = AudioRpcProcess(str(calls), worker_path=worker)
    try:
        yield client, calls
    finally:
        client.close()


def test_audio_worker_preserves_pcm_and_sdk_error_codes(proxy):
    client, calls = proxy
    client.Init()
    assert client.GetVolume() == [0, {"volume": 62}]
    pcm = bytes(range(256)) * 375  # 96 KB: three seconds at 16 kHz mono.
    assert client.PlayStream("xiaozhi", "s", pcm) == [0, {"bytes": len(pcm)}]
    assert client.PlayStream("sdk-timeout", "s", pcm)[0] == 3104
    rows = [json.loads(line) for line in calls.read_text().splitlines()]
    assert len(rows) == 3  # SDK timeout must not resend a potentially played block.
    assert base64.b64decode(rows[1]["args"][-1]) == pcm
    child = client._proc
    client.close()
    assert child.poll() is not None


def test_ipc_timeout_discards_worker_and_late_reply_instead_of_resending(proxy):
    client, calls = proxy
    client.SetTimeout(0.01)
    with pytest.raises(TimeoutError):
        client.PlayStream("slow", "s", bytes(23040))
    assert client._proc is None
    client.SetTimeout(1.0)
    assert client.GetVolume() == [0, {"volume": 62}]
    rows = [json.loads(line) for line in calls.read_text().splitlines()]
    assert [row["method"] for row in rows] == ["PlayStream", "GetVolume"]


def test_wrong_request_id_cannot_acknowledge_an_audio_block(proxy):
    client, _ = proxy
    with pytest.raises(RuntimeError, match="ID mismatch"):
        client.PlayStream("wrong-id", "s", bytes(23040))
    assert client._proc is None
