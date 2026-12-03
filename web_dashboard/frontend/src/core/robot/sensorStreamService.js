import { createStreamThrottle } from "@/lib/streamThrottle";
import { resolveStreamUrl } from "./streamConnection";

/**
 * Singleton SSE manager — one EventSource for the whole app.
 *
 * Handles typed SSE events:
 *   event: snapshot        — full initial state on connect
 *   event: sensor.updated  — real-time sensor frame
 *   event: state.updated   — shared state changed (revision, patch)
 *   event: device.status   — device online/offline
 *   (default)              — legacy unnamed frames (backward compat)
 */

let es = null;
let retryTimer = null;
let retryCount = 0;
let connecting = false;
let connected = false;
let activeUrl = null;
let pushFrame = null;
let handlers = null;
let lifecycleBound = false;

function teardown() {
  if (retryTimer) {
    clearTimeout(retryTimer);
    retryTimer = null;
  }
  if (es) {
    try { es.close(); } catch {}
    es = null;
  }
  connecting = false;
  connected = false;
}

function forceReconnect() {
  if (!handlers || !activeUrl || connected || connecting) return;
  retryCount = 0;
  connect();
}

function handleOnline() {
  forceReconnect();
}

function handleVisibility() {
  if (typeof document !== "undefined" && document.visibilityState === "visible") {
    forceReconnect();
  }
}

function bindLifecycle() {
  if (lifecycleBound || typeof window === "undefined") return;
  lifecycleBound = true;
  window.addEventListener("online", handleOnline);
  window.addEventListener("focus", handleOnline);
  if (typeof document !== "undefined") {
    document.addEventListener("visibilitychange", handleVisibility);
  }
}

function unbindLifecycle() {
  if (!lifecycleBound || typeof window === "undefined") return;
  lifecycleBound = false;
  window.removeEventListener("online", handleOnline);
  window.removeEventListener("focus", handleOnline);
  if (typeof document !== "undefined") {
    document.removeEventListener("visibilitychange", handleVisibility);
  }
}

function connect() {
  if (!handlers || !activeUrl) return;

  if (retryTimer) {
    clearTimeout(retryTimer);
    retryTimer = null;
  }
  if (es) {
    try { es.close(); } catch {}
    es = null;
  }
  if (connecting) return;
  connecting = true;

  const { setIsConnecting, setStreamLost, setData } = handlers;
  setIsConnecting(true);

  try {
    es = new EventSource(activeUrl, { withCredentials: true });
  } catch (err) {
    connecting = false;
    setStreamLost(true);
    setIsConnecting(false);
    setData({ error: `Bad stream URL: ${activeUrl} — ${err?.message || err}` });
    return;
  }

  es.onopen = () => {
    connecting = false;
    connected = true;
    setStreamLost(false);
    setIsConnecting(false);
    retryCount = 0;
  };

  // ── Typed SSE events ──

  es.addEventListener("snapshot", (event) => {
    try {
      const parsed = JSON.parse(event.data);
      // Full snapshot: has sensor + system + sharedState + revision
      if (parsed.sensor) {
        pushFrame(parsed.sensor);
      }
      if (parsed.system && handlers.setSystem) {
        handlers.setSystem(parsed.system);
      }
      if (parsed.sharedState && handlers.applySnapshot) {
        handlers.applySnapshot(parsed.sharedState, parsed.revision || 0);
      }
      connected = true;
      setStreamLost(false);
      setIsConnecting(false);
    } catch {}
  });

  es.addEventListener("sensor.updated", (event) => {
    try {
      const parsed = JSON.parse(event.data);
      pushFrame(parsed);
      connected = true;
      setStreamLost(false);
      setIsConnecting(false);
    } catch {}
  });

  es.addEventListener("system.updated", (event) => {
    try {
      const parsed = JSON.parse(event.data);
      if (handlers.setSystem) {
        handlers.setSystem(parsed);
      }
    } catch {}
  });

  es.addEventListener("state.updated", (event) => {
    try {
      const parsed = JSON.parse(event.data);
      if (parsed.patch && handlers.applySharedStateUpdate) {
        handlers.applySharedStateUpdate(parsed.patch, parsed.revision || 0);
      }
    } catch {}
  });

  es.addEventListener("device.status", (event) => {
    try {
      const parsed = JSON.parse(event.data);
      // Device online/offline — could trigger toast or status indicator
      console.log("[SSE] device.status:", parsed);
    } catch {}
  });

  // Occupancy grid 2D — dispatch custom event cho mapping page
  es.addEventListener("occupancy2d", (event) => {
    try {
      window.dispatchEvent(new CustomEvent("sse:occupancy2d", { detail: event.data }));
    } catch {}
  });

  // Legacy unnamed frames (backward compat)
  es.onmessage = (event) => {
    try {
      const parsed = JSON.parse(event.data);
      pushFrame(parsed);
      connected = true;
      setStreamLost(false);
      setIsConnecting(false);
    } catch {}
  };

  es.onerror = () => {
    connecting = false;
    connected = false;
    setStreamLost(true);
    setIsConnecting(false);

    const readyState = es?.readyState;
    let errorMsg = `Connection failed to ${activeUrl}`;
    if (readyState === EventSource.CLOSED) {
      errorMsg = `SSE connection closed: ${activeUrl}`;
    } else if (readyState === EventSource.CONNECTING) {
      errorMsg = `SSE reconnecting to ${activeUrl}...`;
    }

    try { es?.close(); } catch {}
    es = null;

    const delay = Math.min(500 * 2 ** retryCount, 5000);
    retryCount = Math.min(retryCount + 1, 5);

    if (retryCount <= 2) {
      setData({ error: errorMsg });
    }

    retryTimer = setTimeout(connect, delay);
  };
}

/**
 * @param {string} streamUrl raw url from store
 * @param {object} h handler functions
 */
export function startSensorStream(streamUrl, h) {
  handlers = h;
  pushFrame = createStreamThrottle((frame) => h.setData(frame), 16);
  bindLifecycle();

  const resolved = resolveStreamUrl(streamUrl);
  if (resolved === activeUrl && es) return;

  activeUrl = resolved;
  retryCount = 0;
  connect();
}

export function stopSensorStream() {
  unbindLifecycle();
  teardown();
  activeUrl = null;
  handlers = null;
  pushFrame = null;
  retryCount = 0;
}

/** @returns {string | null} */
export function getActiveStreamUrl() {
  return activeUrl;
}
