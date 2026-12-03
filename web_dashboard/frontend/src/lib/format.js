/**
 * format.js
 *
 * Small formatting helpers for numbers and UI bars.
 */

export function fmt(x, d = 2) {
  if (x === undefined || x === null || Number.isNaN(x)) return "--";
  const n = Number(x);
  if (!Number.isFinite(n)) return "--";
  return n.toFixed(d);
}

export function clampBar(v) {
  return Math.max(0, Math.min(100, 50 + (v / Math.PI) * 50));
}