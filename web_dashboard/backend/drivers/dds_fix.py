"""DDS safety fix for multiple Unitree RPC clients in one backend process.

The G1 backend creates several ``rt/api/*`` clients (sport, audio, arm and
hand).  On the Jetson CycloneDDS build, sharing one participant for multiple
Unitree ``Request_`` writers can lose RPC replies or crash.  Keep one DDS
participant per RPC service, while normal telemetry channels continue using
the shared factory.

This module must be imported before the first Unitree SDK entity is created.
"""

from __future__ import annotations

import ctypes
import os
import re
import threading
from typing import Any, Dict, Optional

try:
    _lib = "/usr/local/lib/libddsc.so.0"
    if os.path.exists(_lib):
        ctypes.CDLL(_lib, mode=ctypes.RTLD_GLOBAL)
except OSError:
    pass

try:
    import unitree_sdk2py.core.channel_config as _channel_config
    _channel_config.ChannelConfigHasInterface = re.sub(
        r"<SharedMemory>.*?</SharedMemory>",
        "",
        _channel_config.ChannelConfigHasInterface,
        flags=re.DOTALL,
    )
except (ImportError, AttributeError):
    pass

try:
    from cyclonedds.domain import DomainParticipant
    from unitree_sdk2py.core.channel import Channel, ChannelFactory
except ImportError:
    DomainParticipant = None
    Channel = None
    ChannelFactory = None

_PATCHED = "__g1_dashboard_dds_fix__"


def _service(topic: str) -> Optional[str]:
    parts = topic.split("/")
    if len(parts) >= 4 and parts[0] == "rt" and parts[1] == "api":
        return parts[2]
    return None


def apply() -> None:
    if ChannelFactory is None or DomainParticipant is None:
        return
    if getattr(ChannelFactory, _PATCHED, False):
        return

    original_create = ChannelFactory.CreateChannel
    original_recv = ChannelFactory.CreateRecvChannel
    original_init = ChannelFactory.Init
    participants: Dict[str, Any] = {}
    lock = threading.Lock()
    state = {"domain_id": 0}

    def patched_init(self, domain_id: int, network_interface: str = None,
                     qos: Any = None):
        result = original_init(self, domain_id, network_interface, qos)
        if result:
            state["domain_id"] = domain_id
        return result

    def participant_for(service):
        with lock:
            participant = participants.get(service)
            if participant is None:
                participant = DomainParticipant(state["domain_id"])
                participants[service] = participant
        return participant

    def patched_create(self, topic: str, type_: Any):
        service = _service(topic)
        if service is None:
            return original_create(self, topic, type_)
        participant = participant_for(service)
        qos = getattr(self, f"_{ChannelFactory.__name__}__qos", None)
        return Channel(participant, topic, type_, qos)

    def patched_recv(self, topic, type_, handler=None, queueLen=0):
        if topic != "rt/api/voice/response" or handler is None:
            return original_recv(self, topic, type_, handler, queueLen)
        # A separate observer saw code=0 replies in milliseconds while the
        # backend's SDK listener timed out. Poll only voice responses; retain
        # the SDK dispatcher so request IDs and real server errors are checked.
        from cyclonedds.sub import DataReader
        from cyclonedds.topic import Topic
        from .rpc_response_reader import PollingResponseChannel
        participant = participant_for("voice")
        qos = getattr(self, f"_{ChannelFactory.__name__}__qos", None)
        dds_topic = Topic(participant, topic, type_, qos)
        return PollingResponseChannel(DataReader(participant, dds_topic, qos), handler)

    ChannelFactory.CreateRecvChannel = patched_recv
    ChannelFactory.Init = patched_init
    ChannelFactory.CreateChannel = patched_create
    setattr(ChannelFactory, _PATCHED, True)


apply()
