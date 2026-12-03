"""Poll a DDS RPC response reader without SDK notification callbacks.

Unitree's callback reader takes one sample per notification. This adapter
continually drains available replies, including coalesced notifications, and
passes the original responses to the SDK's request-ID/future dispatcher.
It changes neither request delivery nor acknowledgement/error semantics.
"""

import logging
import threading

from cyclonedds.internal import InvalidSample

_LOG = logging.getLogger(__name__)


class PollingResponseChannel:
    def __init__(self, reader, handler):
        self._reader = reader
        self._handler = handler
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name="voice-rpc-responses", daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stop.is_set():
            try:
                samples = self._reader.take(64)
                for sample in samples:
                    if self._stop.is_set():
                        return
                    if not isinstance(sample, InvalidSample):
                        self._handler(sample)
            except Exception:
                _LOG.exception("Voice RPC response reader failed")
                self._stop.wait(0.1)
                continue
            if not samples:
                self._stop.wait(0.002)

    def CloseReader(self):
        self._stop.set()
        self._thread.join(timeout=1.0)
        if not self._thread.is_alive():
            self._reader = None
