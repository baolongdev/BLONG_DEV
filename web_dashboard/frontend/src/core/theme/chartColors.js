/**
 * chartColors.js
 *
 * PURPOSE:
 *   Consistent colors for dashboard metrics and 3D joint visualization.
 */

export const METRIC_COLORS = {
  pos: "#2563eb",
  vel: "#059669",
  tau: "#d97706",
  temp: "#dc2626",
  vol: "#7c3aed",
};

/**
 * jointColor(index)
 * Generates a distinct HSL color for each of the 29 joints.
 */
export function jointColor(index) {
  const hue = (index * 360) / 29;
  return `hsl(${hue} 55% 42%)`;
}