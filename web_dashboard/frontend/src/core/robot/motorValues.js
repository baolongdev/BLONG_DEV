/**
 * motorValues.js
 *
 * PURPOSE:
 *   Definitions and helpers for extracting motor metrics (pos, vel, torque, temp, voltage).
 *   Shared between dashboard charts and pose tooltip to avoid cross-feature imports.
 */

export const MOTOR_METRICS = {
  pos: { label: "Góc", unit: "rad", field: "pos" },
  vel: { label: "Vel", unit: "rad/s", field: "vel" },
  tau: { label: "τ", unit: "Nm", field: "tau_est" },
  temp: { label: "Nhiệt", unit: "°C", field: "temp" },
  vol: { label: "Điện", unit: "V", field: "vol" },
};

/**
 * motorTemp
 * Returns the max temperature for a motor from the temperature array.
 */
export function motorTemp(temp, i) {
  const t = temp?.[i] || [];
  return t.length ? Math.max(...t) : 0;
}

// Shared thermal scale for host zones and motor telemetry.
export function thermalTone(tempC) {
  const value = Number(tempC);
  if (!Number.isFinite(value)) return "thermal-temp thermal-temp-unknown";
  if (value >= 55) return "thermal-temp thermal-temp-high";
  if (value >= 50) return "thermal-temp thermal-temp-warm";
  if (value >= 45) return "thermal-temp thermal-temp-elevated";
  return "thermal-temp thermal-temp-normal";
}

/**
 * getMotorValue
 * Extracts a specific metric value for a given motor index.
 */
export function getMotorValue(data, metric, index) {
  switch (metric) {
    case "pos":
      return data.pos?.[index] ?? 0;
    case "vel":
      return data.vel?.[index] ?? 0;
    case "tau":
      return data.tau_est?.[index] ?? 0;
    case "temp":
      return motorTemp(data.temperature, index);
    case "vol":
      return data.vol?.[index] ?? 0;
    default:
      return 0;
  }
}
