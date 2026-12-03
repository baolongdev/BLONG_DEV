/**
 * stateService.js — Singleton service that syncs app state with backend.
 *
 * Replaces frontend localStorage as the source of truth.
 * Backend state.json is the single source of truth — realtime, no local cache.
 *
 * Usage:
 *   import { stateService } from '@/core/state/stateService';
 *   const state = await stateService.load();       // fetch from backend
 *   await stateService.save({ locale: 'en' });     // merge-patch
 *   await stateService.setSection('visual', {...}); // replace section
 *   stateService.on('locale', (val) => ...);        // subscribe to changes
 */

import { apiRequest } from '@/lib/apiClient';

let _state = null;
let _listeners = {};
let _initialized = false;
let _initPromise = null;

function _notify(section, value) {
  const cbs = _listeners[section] || [];
  for (const cb of cbs) {
    try { cb(value); } catch {}
  }
  // Wildcard listeners
  const wild = _listeners['*'] || [];
  for (const cb of wild) {
    try { cb(section, value); } catch {}
  }
}

async function _fetch(method, path, body) {
  const opts = { method, headers: { 'Content-Type': 'application/json' } };
  if (method === 'GET') opts.cache = 'no-store';
  if (body !== undefined) opts.body = JSON.stringify(body);
  return apiRequest(path, opts);
}

export const stateService = {
  /**
   * Load full state from backend. NO local cache — always realtime.
   */
  async load() {
    // GET /api/state trả về envelope {revision, sharedState, updatedAt} —
    // unwrap lấy raw sections để get(section)/on() hoạt động đúng.
    const snapshot = await _fetch('GET', '/api/state');
    _state = snapshot?.sharedState ?? {};
    return _state;
  },

  /**
   * Merge-patch full state. Sends to backend.
   */
  async save(patch) {
    if (!_state) await this.load();
    try {
      const result = await _fetch('PUT', '/api/state', patch);
      // PUT /api/state returns envelope {ok, revision, sharedState, updatedAt} — unwrap.
      _state = result?.sharedState ?? _state;
      for (const key of Object.keys(patch)) {
        _notify(key, _state[key]);
      }
      return _state;
    } catch (err) {
      console.error('[stateService] save failed:', err.message);
      // Apply locally even if backend fails
      for (const [key, val] of Object.entries(patch)) {
        if (_state && typeof val === 'object' && typeof _state[key] === 'object') {
          _state[key] = { ..._state[key], ...val };
        } else {
          _state[key] = val;
        }
        _notify(key, _state[key]);
      }
      return _state;
    }
  },

  /**
   * Replace a single section.
   */
  async setSection(section, data) {
    if (!_state) await this.load();
    try {
      const result = await _fetch('PUT', `/api/state/${section}`, data);
      // PUT /api/state/{section} returns {ok, revision, value, updatedAt} — unwrap.
      const value = result && "value" in result ? result.value : result;
      _state[section] = value;
      _notify(section, value);
      return value;
    } catch (err) {
      console.error(`[stateService] setSection(${section}) failed:`, err.message);
      _state[section] = data;
      _notify(section, data);
      return data;
    }
  },

  /**
   * Get a section value. Returns from cache or default.
   */
  get(section, defaultVal) {
    if (!_state) return defaultVal;
    return _state[section] ?? defaultVal;
  },

  /**
   * Get full state (synchronous, from cache).
   */
  getAll() {
    return _state || {};
  },

  /**
   * Subscribe to section changes.
   * @returns unsubscribe function
   */
  on(section, callback) {
    if (!_listeners[section]) _listeners[section] = [];
    _listeners[section].push(callback);
    return () => {
      _listeners[section] = _listeners[section].filter(cb => cb !== callback);
    };
  },

  /**
   * Initialize: load state from backend on app mount.
   */
  async init() {
    if (_initPromise) return _initPromise;
    if (_initialized) return _state;
    _initPromise = this.load().finally(() => {
      _initialized = true;
    });
    return _initPromise;
  },
};
