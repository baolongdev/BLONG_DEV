/**
 * useMotorHistory
 *
 * PURPOSE:
 *   Returns motor history ring buffer from Zustand store.
 *   Snapshots are now added directly in robotStore.setData() for zero-lag.
 */
import { useRobotStore } from "@/core/robot";

export function useMotorHistory() {
  return useRobotStore((state) => state.motorHistory);
}