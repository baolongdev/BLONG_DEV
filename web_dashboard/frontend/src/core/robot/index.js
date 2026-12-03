/**
 * core/robot
 *
 * Barrel exports for the robot domain:
 * - Joint definitions and FK
 * - Central store + SSE hook
 */
export * from './joints';
export * from './jointMeshes';
export * from './kinematics';
export * from './motorValues';
export { useRobotStore, DEFAULT_STREAM_URL } from './robotStore';
export { useSensorStream } from './useSensorStream';
export { useStreamStatus } from './useStreamStatus';
export { default as SensorStreamProvider } from './SensorStreamProvider';
export { resolveStreamUrl, deriveDisplayHost, resolveClientDisplayHost } from './streamConnection';
