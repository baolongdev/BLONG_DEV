/**
 * stateApi.js — Mutation helper for shared state.
 *
 * Sends patches to the backend. Backend broadcasts to all clients via SSE.
 * Uses optimistic concurrency (expectedRevision) to prevent conflicts.
 */

import { apiRequest } from "@/lib/apiClient";
import { useRobotStore } from "./robotStore";

/**
 * saveSharedState(patch, options)
 *
 * Merge-patches shared state on the backend.
 *
 * @param {object} patch - fields to merge
 * @param {object} [options]
 * @param {number} [options.expectedRevision] - optimistic concurrency check
 * @param {string} [options.clientId] - originating device ID
 * @returns {Promise<{ok: boolean, revision?: number, error?: string}>}
 */
export async function saveSharedState(patch, options = {}) {
  const { expectedRevision, clientId, _retried } = options;
  const body = { patch, clientId: clientId || _getClientId() };
  if (expectedRevision !== undefined) {
    body.expectedRevision = expectedRevision;
  }

  try {
    const result = await apiRequest("/api/state", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (result?.ok === false) return result;
    // API client throws for HTTP failures; this branch retains compatibility
    // with a backend that reports a conflict with HTTP 200.
    if (result?.error_code === "conflict" || result?.error_code === "STATE_REVISION_CONFLICT") {
      // Tab bị lệch revision so với backend (VD: tab khác vừa ghi, hoặc tab
      // này mất kết nối SSE một lúc nên bỏ lỡ broadcast) — thử lại đúng 1
      // lần với revision backend vừa trả về, thay vì âm thầm bỏ patch (trước
      // đây chỉ console.warn nên UI đứng yên như patch chưa hề gửi).
      if (!_retried && typeof result.revision === "number") {
        console.warn("[stateApi] revision conflict, retrying with revision", result.revision);
        return saveSharedState(patch, { ...options, expectedRevision: result.revision, _retried: true });
      }
      console.warn("[stateApi] revision conflict (đã thử lại), bỏ qua patch");
      return { ok: false, error: "revision conflict", revision: result.revision };
    }

    // Áp patch + revision vào store NGAY, không đợi vòng lặp SSE quay lại —
    // tránh trường hợp select/toggle "nhảy về giá trị cũ" một nhịp trước khi
    // state.updated tới (hoặc khi SSE tab này đang chậm/mất kết nối).
    const store = useRobotStore.getState();
    if (typeof result.revision === "number" && store.applySharedStateUpdate) {
      store.applySharedStateUpdate(patch, result.revision);
    }

    return { ok: true, revision: result.revision };
  } catch (err) {
    if (err?.httpStatus === 409) {
      const revision = err.payload?.revision;
      if (!_retried && typeof revision === "number") {
        console.warn("[stateApi] revision conflict, retrying with revision", revision);
        return saveSharedState(patch, { ...options, expectedRevision: revision, _retried: true });
      }
      return { ok: false, error: err.message, error_code: err.code, revision };
    }
    console.error("[stateApi] network error:", err.message);
    return { ok: false, error: err.message, error_code: err.code };
  }
}

/**
 * saveSection(section, data, options)
 * Replace a single section.
 */
export async function saveSection(section, data, options = {}) {
  const { expectedRevision } = options;
  const body = { value: data };
  if (expectedRevision !== undefined) {
    body.expectedRevision = expectedRevision;
  }

  try {
    const result = await apiRequest(`/api/state/${section}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    return { ok: true, revision: result.revision };
  } catch (err) {
    return { ok: false, error: err.message, error_code: err.code, revision: err.payload?.revision };
  }
}

/**
 * Convenience: update a nested key in a section.
 * e.g. updateVisual('exposure', 1.5)
 */
export async function updateVisual(key, value) {
  const { sharedRevision } = useRobotStore.getState();
  return saveSharedState({ visual: { [key]: value } }, {
    expectedRevision: sharedRevision,
  });
}

export async function updateCamera(key, value) {
  const { sharedRevision } = useRobotStore.getState();
  return saveSharedState({ camera: { [key]: value } }, {
    expectedRevision: sharedRevision,
  });
}

export async function updateProcessing(key, value) {
  const { sharedRevision } = useRobotStore.getState();
  return saveSharedState({ processing: { [key]: value } }, {
    expectedRevision: sharedRevision,
  });
}

export async function updateAudioAlerts(key, value) {
  const { sharedRevision } = useRobotStore.getState();
  return saveSharedState({ audioAlerts: { [key]: value } }, {
    expectedRevision: sharedRevision,
  });
}

/**
 * Debounced save — coalesces rapid changes (e.g. slider drag).
 */
let _debounceTimer = null;
let _debounceRevision = undefined;

export function saveSharedStateDebounced(patch, options = {}) {
  if (_debounceTimer) clearTimeout(_debounceTimer);
  _debounceTimer = setTimeout(() => {
    saveSharedState(patch, { ...options, expectedRevision: _debounceRevision });
    _debounceRevision = undefined;
  }, 300);
  // Capture revision on first call in the debounce window
  if (_debounceRevision === undefined) {
    _debounceRevision = options.expectedRevision ?? useRobotStore.getState().sharedRevision;
  }
}

/**
 * Generate a stable client ID for this tab.
 */
function _getClientId() {
  if (typeof window === "undefined") return "unknown";
  let id = sessionStorage.getItem("g1-client-id");
  if (!id) {
    id = `client-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    sessionStorage.setItem("g1-client-id", id);
  }
  return id;
}
