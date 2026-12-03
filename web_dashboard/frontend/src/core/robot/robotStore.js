import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import { motorTemp } from './motorValues'

/**
 * useRobotStore
 *
 * Central Zustand store with three state categories:
 *   1. Shared state — synced across all frontends via backend (camera, visual, processing, etc.)
 *   2. Sensor data — real-time robot data, not persisted, cleared on disconnect
 *   3. Local UI state — per-device only (sidebar open, streamUrl, connection status)
 *
 * Backend state.json is the single source of truth for shared state.
 * SSE broadcasts keep all frontends in sync.
 */

const DEFAULT_STREAM_URL = '/api/stream';

// Lịch sử motor chỉ dùng để vẽ chart — không cần bám tần số stream (50Hz).
// Giới hạn 10Hz: mỗi lần append tạo mảng mới 80 phần tử × 29 object, kéo theo
// Recharts re-render toàn bộ. 10Hz cho 8 giây lịch sử và không nghẽn main thread.
const HISTORY_MIN_INTERVAL_S = 0.1;
const HISTORY_MAX_LEN = 80;

export const useRobotStore = create(
  persist(
    (set, get) => ({
      // ── Shared state (synced via backend) ──
      // These mirror state.json sections. The backend is authoritative.
      sharedState: {
        locale: 'vi',
        visual: {
          exposure: 1.32,
          envIntensity: 0.72,
        },
        camera: {
          activeId: 'd435i_head',
          power: false,
        },
        processing: {},
        sidebar: { open: true, width: 320 },
        partColors: {},
        // Thư viện map (xem features/mapping): map đang xem + revision thư viện
        maps: {
          activeId: null,
          mode: 'live',
          sessionName: '',
          sessionStartedAt: 0,
          libraryRev: 0,
        },
      },

      // Revision counter — incremented on every backend state change
      sharedRevision: 0,

      /**
       * applySnapshot(fullState, revision)
       * Called on SSE 'snapshot' event — replaces entire shared state.
       */
      applySnapshot: (fullState, revision) =>
        set({
          sharedState: { ...get().sharedState, ...fullState },
          sharedRevision: revision,
        }),

      /**
       * applySharedStateUpdate(patch, revision)
       * Called on SSE 'state.updated' event — merges patch into shared state.
       */
      applySharedStateUpdate: (patch, revision) =>
        set((state) => {
          const next = { ...state.sharedState };
          for (const [key, val] of Object.entries(patch)) {
            if (typeof val === 'object' && val !== null && typeof next[key] === 'object' && next[key] !== null) {
              next[key] = { ...next[key], ...val };
            } else {
              next[key] = val;
            }
          }
          return { sharedState: next, sharedRevision: revision };
        }),

      // ── Sensor data (real-time, volatile) ──
      data: {
        connected: false,
        ts: 0,
        error: null,
        rpy: null,
        pos: null,
        vel: null,
        tau_est: null,
        temperature: null,
        vol: null,
        motorstate: null,
        mode: null,
      },

      // ── System stats (host CPU, RAM, thermal, GPU) ──
      system: {
        ts: 0,
        cpuCount: 0,
        cpuAvg: 0,
        cpuCores: [],
        ramTotal: 0,
        ramUsed: 0,
        ramPercent: 0,
        thermalZones: [],
        gpu: null,
        powerRails: [],
      },

      setData: (newData) =>
        set((state) => {
          if (!newData) return state;

          // Skip no-op frames
          if (
            'ts' in newData &&
            newData.ts === state.data.ts &&
            newData.connected !== false &&
            !('error' in newData)
          ) {
            return state;
          }

          const next = { ...state.data };

          if ('connected' in newData) next.connected = newData.connected;
          if ('ts' in newData) next.ts = newData.ts;
          if ('error' in newData) next.error = newData.error;

          const sensorKeys = [
            'rpy', 'pos', 'vel', 'tau_est', 'temperature',
            'vol', 'motorstate', 'mode',
          ];
          for (const k of sensorKeys) {
            if (k in newData) next[k] = newData[k];
          }

          // Clear volatile fields on hard loss of connection
          if (next.error || next.connected === false) {
            next.rpy = null;
            next.pos = null;
            next.vel = null;
            next.tau_est = null;
            next.temperature = null;
            next.vol = null;
            next.motorstate = null;
            next.mode = null;
          }

          // Directly append motor history snapshot (bypass React re-render).
          // Chỉ append tối đa 10Hz — số liệu live (pose/rpy/table) vẫn đi
          // theo đúng tần số stream qua `data`.
          let newHistory = state.motorHistory;
          const ts = next.ts;
          const lastTs = state.motorHistory.length > 0
            ? state.motorHistory[state.motorHistory.length - 1].t
            : null;
          // abs(): ts nhảy lùi (robot restart / lệch clock) vẫn append được.
          const dueForHistory =
            lastTs === null || Math.abs(ts - lastTs) >= HISTORY_MIN_INTERVAL_S;
          if (ts && dueForHistory && next.connected && !next.error) {
            const snapshot = {
              t: ts,
              label: new Date(ts * 1000).toLocaleTimeString(),
              values: Array.from({ length: 29 }, (_, i) => ({
                pos: next.pos?.[i] ?? 0,
                vel: next.vel?.[i] ?? 0,
                tau: next.tau_est?.[i] ?? 0,
                temp: motorTemp(next.temperature, i),
                vol: next.vol?.[i] ?? 0,
              })),
            };
            newHistory = [...state.motorHistory, snapshot];
            if (newHistory.length > HISTORY_MAX_LEN) newHistory.shift();
          }

          return { data: next, motorHistory: newHistory };
        }),

      setSystem: (sysData) =>
        set((state) => {
          if (!sysData) return state;
          return { system: { ...state.system, ...sysData } };
        }),

      /**
       * applySensorUpdate(sensorData)
       * Called on SSE 'sensor.updated' event.
       */
      applySensorUpdate: (sensorData) => {
        const { setData } = get();
        setData(sensorData);
      },

      // ── Local UI state (per-device, not synced) ──
      motorHistory: [],
      addHistorySnapshot: (snapshot) =>
        set((state) => {
          const newHistory = [...state.motorHistory, snapshot];
          if (newHistory.length > HISTORY_MAX_LEN) newHistory.shift();
          return { motorHistory: newHistory };
        }),
      clearHistory: () => set({ motorHistory: [] }),

      isConnecting: true,
      setIsConnecting: (val) => set({ isConnecting: val }),

      streamLost: false,
      setStreamLost: (val) => set({ streamLost: val }),

      streamDisplayHost: "localhost:8080",
      setStreamDisplayHost: (host) =>
        set({ streamDisplayHost: host || "localhost:8080" }),

      streamUrl: DEFAULT_STREAM_URL,
      setStreamUrl: (url) => set({ streamUrl: url || DEFAULT_STREAM_URL }),
      resetStreamUrl: () => set({ streamUrl: DEFAULT_STREAM_URL }),

      isConnected: () => get().data.connected,
      getTimestamp: () => get().data.ts,
    }),
    {
      name: 'g1-robot-store',
      partialize: (state) => ({
        streamUrl: state.streamUrl,
      }),
    }
  )
)

export { DEFAULT_STREAM_URL }
