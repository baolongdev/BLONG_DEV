"""
state_bus.py — In-process event bus for broadcasting state changes to SSE clients.

Each SSE subscriber gets its own bounded queue. Slow clients get events dropped
(coalesced) rather than blocking the publisher. Shared state events are never
dropped — a full snapshot on reconnect fixes any missed state.

Usage:
    from state_bus import state_bus
    sub_id = state_bus.subscribe()
    state_bus.unsubscribe(sub_id)
    state_bus.publish_state(patch, revision, full_state, updated_at)
    events = state_bus.drain(sub_id)
"""

import json
import threading
import time
from collections import OrderedDict
from typing import Any, Dict, List, Optional, Tuple

_MAX_QUEUE = 64
_MAX_SUBSCRIBERS = 16


class _Subscriber:
    __slots__ = ("queue", "last_event_id")

    def __init__(self):
        self.queue: OrderedDict = OrderedDict()
        self.last_event_id: int = 0


class StateBus:
    """Thread-safe broadcast bus for state and sensor events."""

    def __init__(self):
        self._lock = threading.Lock()
        # Condition dùng chung lock với self._lock — cho phép drain() chờ
        # publish() đánh thức (notify_all) thay vì tự poll bằng sleep().
        self._cond = threading.Condition(self._lock)
        self._subscribers: Dict[str, _Subscriber] = {}
        self._next_id = 0
        self._event_seq = 0
        self._revision: int = 0
        self._shared_state: Dict[str, Any] = {}

    def subscribe(self) -> Tuple[str, OrderedDict]:
        """Register a new SSE subscriber. Returns (subscriber_id, queue)."""
        with self._lock:
            if len(self._subscribers) >= _MAX_SUBSCRIBERS:
                return "", OrderedDict()
            self._next_id += 1
            sid = f"sub_{self._next_id}"
            sub = _Subscriber()
            self._subscribers[sid] = sub
            return sid, sub.queue

    def unsubscribe(self, subscriber_id: str):
        with self._lock:
            self._subscribers.pop(subscriber_id, None)

    def _next_event_id(self) -> int:
        self._event_seq += 1
        return self._event_seq

    def publish_state(self, patch: Dict[str, Any], revision: int,
                      full_state: Dict[str, Any], updated_at: str = ""):
        """Broadcast a shared state change to all subscribers."""
        self._revision = revision
        self._shared_state = full_state
        event_id = self._next_event_id()
        data = json.dumps({
            "revision": revision,
            "patch": patch,
            "sharedState": full_state,
            "updatedAt": updated_at or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }, ensure_ascii=False)
        frame = f"id: {event_id}\nevent: state.updated\ndata: {data}\n\n"
        self._broadcast(frame, event_id)

    def publish_sensor(self, sensor_snapshot: Dict[str, Any]):
        """Broadcast a sensor data frame to all subscribers."""
        event_id = self._next_event_id()
        data = json.dumps(sensor_snapshot, ensure_ascii=False)
        frame = f"id: {event_id}\nevent: sensor.updated\ndata: {data}\n\n"
        self._broadcast(frame, event_id)

    def build_snapshot_frame(self, revision: int = None, shared_state: Dict[str, Any] = None,
                             sensor_data: Dict[str, Any] = None) -> dict:
        """Build a snapshot dict for initial SSE connection."""
        return {
            "revision": revision or self._revision,
            "sharedState": shared_state or self._shared_state,
            "serverTime": time.time(),
        }

    def get_subscriber_event_id(self, subscriber_id: str) -> int:
        with self._lock:
            sub = self._subscribers.get(subscriber_id)
            if sub is None:
                return 0
            return sub.last_event_id

    def _broadcast(self, frame: str, event_id: int):
        """Send frame to all subscriber queues. Drop oldest if queue full."""
        with self._cond:
            for sub in self._subscribers.values():
                while len(sub.queue) >= _MAX_QUEUE:
                    sub.queue.popitem(last=False)
                sub.queue[event_id] = frame
                sub.last_event_id = event_id
            self._cond.notify_all()

    def drain(self, subscriber_id: str, timeout: float = 0.05) -> List[dict]:
        """Drain all queued events for a subscriber.

        Blocks up to `timeout` seconds (via condition variable — no busy-wait)
        if the queue is empty, waking immediately once _broadcast() publishes.
        Returns list of dicts: [{"event": "state.updated", "data": {...}}, ...]
        """
        frames = []
        with self._cond:
            sub = self._subscribers.get(subscriber_id)
            if sub is None:
                return []
            if sub.queue:
                frames = list(sub.queue.values())
                sub.queue.clear()
            elif timeout > 0:
                self._cond.wait(timeout)
                sub = self._subscribers.get(subscriber_id)
                if sub and sub.queue:
                    frames = list(sub.queue.values())
                    sub.queue.clear()

        # Parse SSE frames into structured events
        events = []
        for frame in frames:
            parsed = self._parse_sse_frame(frame)
            if parsed:
                events.append(parsed)
        return events

    @staticmethod
    def _parse_sse_frame(frame: str) -> Optional[dict]:
        """Parse an SSE frame string into {"event": ..., "data": {...}}."""
        event_type = "message"
        data_lines = []
        for line in frame.split("\n"):
            if line.startswith("event: "):
                event_type = line[7:].strip()
            elif line.startswith("data: "):
                data_lines.append(line[6:])
        if not data_lines:
            return None
        try:
            data = json.loads("".join(data_lines))
        except json.JSONDecodeError:
            return None
        return {"event": event_type, "data": data}


# Module-level singleton
state_bus = StateBus()
