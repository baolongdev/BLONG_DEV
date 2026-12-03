import { useRobotStore } from "./robotStore";

/**
 * Read-only connection status (no SSE side effects).
 * Use with SensorStreamProvider mounted at app root.
 */
export function useStreamStatus() {
  const connected = useRobotStore((s) => s.data.connected);
  const error = useRobotStore((s) => s.data.error);
  const streamLost = useRobotStore((s) => s.streamLost);
  const isConnecting = useRobotStore((s) => s.isConnecting);
  const streamUrl = useRobotStore((s) => s.streamUrl);
  const streamHost = useRobotStore((s) => s.streamDisplayHost);
  const setStreamUrl = useRobotStore((s) => s.setStreamUrl);
  const resetStreamUrl = useRobotStore((s) => s.resetStreamUrl);

  return {
    connected,
    error,
    streamLost,
    isConnecting,
    streamUrl,
    streamHost,
    setStreamUrl,
    resetStreamUrl,
  };
}