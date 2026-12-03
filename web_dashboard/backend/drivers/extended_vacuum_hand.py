"""Shared Power2-only Tasmota client. Hardware automation stays on the device.

One instance is shared by HTTP handlers and the script runner in this process.
No initialization writes, retries, redirects, or recovery writes are performed.
"""
import os
import threading

import httpx


class VacuumHandClient:
    def __init__(self):
        self._io_lock = threading.Lock()
        self._order_lock = threading.Lock()
        self._off_epoch = 0

    @staticmethod
    def _failure(message, code="vacuum_unreachable"):
        return {"ok": False, "connected": False, "system": "UNKNOWN",
                "error": message, "error_code": code}

    def _request(self, enabled=None):
        host = os.environ.get("TASMOTA_HOST", "172.28.182.34").strip()
        # Configuration is backend-only, never a user-supplied URL or command.
        if not host or any(c in host for c in "/?#@"):
            return self._failure("Invalid TASMOTA_HOST configuration", "vacuum_configuration")
        try:
            timeout = float(os.environ.get("TASMOTA_TIMEOUT_S", "3"))
            if not 0 < timeout <= 30:
                raise ValueError()
        except ValueError:
            return self._failure("TASMOTA_TIMEOUT_S must be between 0 and 30 seconds", "vacuum_configuration")
        command = "Power2" if enabled is None else f"Power2 {1 if enabled else 0}"
        params = {"cmnd": command}
        username = os.environ.get("TASMOTA_USERNAME")
        password = os.environ.get("TASMOTA_PASSWORD")
        if username:
            params["user"] = username
        if password:
            params["password"] = password
        try:
            # Do not forward credentials to redirects or an environment HTTP proxy.
            with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False) as client:
                response = client.get(f"http://{host}/cm", params=params)
                if response.status_code != 200:
                    return self._failure(
                        f"Tasmota HTTP API returned {response.status_code}; check HTTP API access and backend credentials",
                        "vacuum_http_error")
                try:
                    payload = response.json()
                except ValueError:
                    return self._failure("Invalid Tasmota JSON response", "vacuum_invalid_response")
        except httpx.InvalidURL:
            return self._failure("Invalid TASMOTA_HOST configuration", "vacuum_configuration")
        except httpx.TimeoutException:
            return self._failure("Tasmota request timed out; state is unknown")
        except httpx.HTTPError:
            return self._failure("Tasmota unreachable; check network and HTTP API access")
        state = payload.get("POWER2") if isinstance(payload, dict) else None
        if state not in ("ON", "OFF"):
            return self._failure("Tasmota response is missing a valid POWER2 state; check HTTP API access", "vacuum_invalid_response")
        if enabled is not None and state != ("ON" if enabled else "OFF"):
            return {"ok": False, "connected": True, "system": state,
                    "error": "Tasmota did not confirm the requested Power2 state",
                    "error_code": "vacuum_state_mismatch"}
        return {"ok": True, "connected": True, "system": state}

    def status(self):
        with self._io_lock:
            return self._request()

    def set_system(self, enabled):
        if type(enabled) is not bool:
            return self._failure("enabled must be a boolean", "vacuum_invalid_command")
        # Register OFF before waiting for I/O, invalidating all older queued ONs.
        # An ON already in flight finishes before OFF; it cannot finish after it.
        with self._order_lock:
            if not enabled:
                self._off_epoch += 1
            epoch = self._off_epoch
        with self._io_lock:
            with self._order_lock:
                obsolete = enabled and epoch != self._off_epoch
            if obsolete:
                return self._failure("Vacuum ON cancelled by a newer OFF request", "vacuum_superseded")
            return self._request(enabled)


client = VacuumHandClient()
