"use client";

import { useEffect } from "react";
import { useRobotStore } from "./robotStore";
import { resolveClientDisplayHost, resolveStreamUrl } from "./streamConnection";
import { startSensorStream, stopSensorStream } from "./sensorStreamService";

/**
 * Mount once at app root — owns the single SSE connection.
 *
 * Handles all typed SSE events and dispatches to the store.
 */
export default function SensorStreamProvider({ children }) {
  const streamUrl = useRobotStore((s) => s.streamUrl);
  const setData = useRobotStore((s) => s.setData);
  const setSystem = useRobotStore((s) => s.setSystem);
  const setIsConnecting = useRobotStore((s) => s.setIsConnecting);
  const setStreamLost = useRobotStore((s) => s.setStreamLost);
  const setStreamDisplayHost = useRobotStore((s) => s.setStreamDisplayHost);
  const applySnapshot = useRobotStore((s) => s.applySnapshot);
  const applySharedStateUpdate = useRobotStore((s) => s.applySharedStateUpdate);

  useEffect(() => {
    startSensorStream(streamUrl, {
      setData,
      setSystem,
      setIsConnecting,
      setStreamLost,
      applySnapshot,
      applySharedStateUpdate,
    });
    return () => stopSensorStream();
  }, [streamUrl, setData, setSystem, setIsConnecting, setStreamLost, applySnapshot, applySharedStateUpdate]);

  useEffect(() => {
    const resolved = resolveStreamUrl(streamUrl);
    setStreamDisplayHost(resolveClientDisplayHost(resolved));
  }, [streamUrl, setStreamDisplayHost]);

  return children;
}
