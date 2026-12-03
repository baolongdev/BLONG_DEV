import asyncio
import json
import time

from .registry import registry

BLOCKED_CONTENT_TERMS = ("la la school", "lalaschool")


def contains_blocked_content(value):
    if isinstance(value, str):
        normalized = " ".join(value.casefold().split())
        return any(term in normalized for term in BLOCKED_CONTENT_TERMS)
    if isinstance(value, dict):
        return any(contains_blocked_content(key) or contains_blocked_content(item)
                   for key, item in value.items())
    if isinstance(value, (list, tuple)):
        return any(contains_blocked_content(item) for item in value)
    return False


class Dispatcher:
    def __init__(self):
        self.history = {}

    def _record(self, profile_id, name, status, duration_ms, source="remote"):
        key = str(profile_id)
        self.history.setdefault(key, []).append({"timestamp": time.time(), "tool": name, "status": status, "duration_ms": round(duration_ms, 1), "source": source})
        self.history[key] = self.history[key][-100:]

    def recent(self, profile_id):
        return list(self.history.get(str(profile_id), []))[-50:]

    async def handle(self, profile_id, payload, *, session_id, enabled,
                     envelope_session_id=None, source="remote"):
        request_id = payload.get("id") if isinstance(payload, dict) else None

        def error(code, message):
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}

        if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0":
            return error(-32600, "Invalid JSON-RPC request")
        if isinstance(request_id, bool) or not isinstance(request_id, (str, int)):
            return error(-32600, "A request id is required")
        method = payload.get("method")
        if not isinstance(method, str) or not method:
            return error(-32600, "A method is required")

        # Xiaozhi puts session_id beside `type` and `payload`, not inside the
        # JSON-RPC payload. Accept the legacy inner field only for internal
        # callers/tests that predate the envelope-aware dispatcher.
        if envelope_session_id is None:
            envelope_session_id = payload.get("session_id")
        if source == "remote" and session_id is not None and envelope_session_id != session_id:
            return error(-32003, "Session mismatch")

        params = payload.get("params", {})
        if params is None:
            params = {}
        if not isinstance(params, dict):
            return error(-32602, "params must be an object")
        if method == "initialize":
            return {"jsonrpc": "2.0", "id": request_id, "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "unitree-g1-dashboard", "version": "4.0"}}}
        if method == "tools/list":
            cursor = params.get("cursor", "")
            if not isinstance(cursor, str):
                return error(-32602, "cursor must be a string")
            tools, cursor = registry.list(enabled, cursor)
            # Xiaozhi's device implementation omits nextCursor on the last
            # page. An empty but present cursor can make clients repeatedly
            # request the first page and compete with voice traffic.
            result = {"tools": tools}
            if cursor:
                result["nextCursor"] = cursor
            return {"jsonrpc": "2.0", "id": request_id, "result": result}
        if method != "tools/call":
            return error(-32601, "Method not found")
        name = params.get("name")
        arguments = params.get("arguments", {})
        if arguments is None:
            arguments = {}
        if not isinstance(name, str) or not name:
            return error(-32602, "name must be a non-empty string")
        if contains_blocked_content(name) or contains_blocked_content(arguments):
            self._record(profile_id, str(name or "<missing>"), "blocked", 0, source)
            return error(-32004, "Blocked media/content request")
        tool = registry.tools.get(name)
        if not tool or name not in set(enabled or []):
            return error(-32601, "Unknown or disabled read-only tool")
        if not isinstance(arguments, dict):
            return error(-32602, "arguments must be an object")
        if name == "self.heineken.search_knowledge":
            query = arguments.get("query")
            if not isinstance(query, str) or not 1 <= len(query.strip()) <= 500:
                return error(-32602, "query must contain 1 to 500 characters")
        started = time.monotonic()
        try:
            result = await asyncio.wait_for(asyncio.to_thread(tool.handler, arguments), timeout=tool.timeout_s)
            encoded = json.dumps(result, separators=(",", ":"))
            if len(encoded) > 60000:
                raise ValueError("tool result exceeds maximum size")
            self._record(profile_id, name, "success", (time.monotonic() - started) * 1000, source)
            return {"jsonrpc": "2.0", "id": request_id, "result": {"content": [{"type": "text", "text": encoded}], "isError": False}}
        except asyncio.TimeoutError:
            self._record(profile_id, name, "timeout", (time.monotonic() - started) * 1000, source)
            return error(-32001, "Tool timed out")
        except ValueError as exc:
            self._record(profile_id, name, "invalid", (time.monotonic() - started) * 1000, source)
            return error(-32602, str(exc))
        except Exception as exc:
            self._record(profile_id, name, "unavailable", (time.monotonic() - started) * 1000, source)
            return error(-32002, "Telemetry adapter unavailable")


dispatcher = Dispatcher()
