import threading
from collections import deque
from types import SimpleNamespace

from drivers.rpc_response_reader import PollingResponseChannel
from unitree_sdk2py.rpc.request_future import RequestFuture, RequestFutureQueue


class Reader:
    def __init__(self):
        self.items = deque()
        self.lock = threading.Lock()

    def add(self, items):
        with self.lock:
            self.items.extend(items)

    def take(self, count):
        with self.lock:
            return [self.items.popleft() for _ in range(min(count, len(self.items)))]


def test_polled_voice_replies_drain_bursts_and_preserve_request_matching():
    reader = Reader()
    futures = RequestFutureQueue()
    expected = {}
    for request_id in range(80):
        future = RequestFuture()
        future.SetRequestId(request_id)
        futures.Set(request_id, future)
        expected[request_id] = future

    def dispatch(response):
        future = futures.Get(response.request_id)
        if future:
            future.Ready(response)

    channel = PollingResponseChannel(reader, dispatch)
    try:
        # More than one DDS batch, reverse order, plus another client's reply.
        # Every pending request must receive its own original acknowledgement.
        replies = [SimpleNamespace(request_id=i, code=123 if i == 7 else 0)
                   for i in reversed(range(80))]
        reader.add([SimpleNamespace(request_id=999, code=0)] + replies)
        for request_id, future in expected.items():
            result = future.GetResult(1.0)
            assert result.code == 0
            assert result.value.request_id == request_id
            assert result.value.code == (123 if request_id == 7 else 0)
        assert reader.take(100) == []
    finally:
        channel.CloseReader()
    assert not channel._thread.is_alive()


def test_polled_voice_reader_handles_idle_and_can_close_without_a_reply():
    reader = Reader()
    channel = PollingResponseChannel(reader, lambda _: None)
    channel.CloseReader()
    assert not channel._thread.is_alive()


def test_dds_patch_routes_only_voice_reply_callbacks_to_polling(monkeypatch):
    from drivers import dds_fix
    import cyclonedds.sub
    import cyclonedds.topic

    calls = []

    class Factory:
        def Init(self, domain_id, network_interface=None, qos=None):
            return True

        def CreateChannel(self, topic, type_):
            return ("original", topic)

        def CreateRecvChannel(self, topic, type_, handler=None, queueLen=0):
            calls.append((topic, handler, queueLen))
            return "original-reader"

    monkeypatch.setattr(dds_fix, "ChannelFactory", Factory)
    monkeypatch.setattr(dds_fix, "DomainParticipant", lambda domain: object())
    monkeypatch.setattr(dds_fix, "Channel", lambda *args: args)
    monkeypatch.setattr(cyclonedds.topic, "Topic", lambda *args: args)
    monkeypatch.setattr(cyclonedds.sub, "DataReader", lambda *args: Reader())
    dds_fix.apply()
    first_recv = Factory.CreateRecvChannel
    dds_fix.apply()
    assert Factory.CreateRecvChannel is first_recv
    factory = Factory()
    callback = lambda _: None
    assert factory.CreateRecvChannel("rt/lowstate", object, callback, 10) == "original-reader"
    assert factory.CreateRecvChannel("rt/api/sport/response", object, callback, 10) == "original-reader"
    assert factory.CreateRecvChannel("rt/api/voice/response", object) == "original-reader"
    channel = factory.CreateRecvChannel("rt/api/voice/response", object, callback, 10)
    try:
        assert isinstance(channel, PollingResponseChannel)
        assert len(calls) == 3
    finally:
        channel.CloseReader()
