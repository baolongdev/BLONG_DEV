/**
 * mapFormat — định dạng số liệu bản đồ cho UI.
 */

/** 1536 → "1.5 KB"; 0 → "0 B". */
export function formatBytes(bytes) {
  const n = Number(bytes) || 0;
  if (n < 1024) return `${n} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let value = n / 1024;
  let i = 0;
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024;
    i += 1;
  }
  return `${value.toFixed(value >= 100 ? 0 : 1)} ${units[i]}`;
}

/** 1234567 → "1.23M"; 45678 → "45.7K". */
export function formatPoints(points) {
  const n = Number(points) || 0;
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
  if (n >= 10_000) return `${(n / 1000).toFixed(1)}K`;
  return n.toLocaleString();
}

/** bounds {min:[x,y,z], max:[x,y,z]} → "12.4 × 8.1 × 2.6 m". */
export function formatExtent(bounds) {
  if (!bounds?.min || !bounds?.max) return "—";
  const dims = [0, 1, 2].map((i) => Math.abs((bounds.max[i] ?? 0) - (bounds.min[i] ?? 0)));
  if (dims.every((d) => !isFinite(d) || d === 0)) return "—";
  return `${dims.map((d) => d.toFixed(1)).join(" × ")} m`;
}

/** Epoch giây → "05/08 14:12". */
export function formatMapDate(epochSeconds) {
  const ts = Number(epochSeconds) || 0;
  if (!ts) return "—";
  const d = new Date(ts * 1000);
  const pad = (v) => String(v).padStart(2, "0");
  return `${pad(d.getDate())}/${pad(d.getMonth() + 1)} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
