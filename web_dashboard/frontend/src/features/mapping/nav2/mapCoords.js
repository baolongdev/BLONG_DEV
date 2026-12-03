/**
 * mapCoords.js — origin-aware costmap <-> world coordinate round trip.
 *
 * Verbatim JS port of backend/drivers/nav2_map_coords.py (Task 4, already
 * tested there via backend/tests/test_nav2_map_coords.py) — same formulas,
 * same three round-trip tests re-run here in JS (mapCoords.test.js). Do NOT
 * re-derive the rotation math from prose; this file only translates syntax.
 *
 * Spec: DASHBOARD_NAV2_SYSTEMD_INTEGRATION.md §6. ROS indexing is
 * index = y_cell*width + x_cell; ROW-MAJOR from (0,0) — do not silently
 * redefine this to match a canvas's top-left origin. Any row flip for canvas
 * rendering happens exactly once, in Nav2Map2D.jsx, never here.
 *
 * ONLY for costmap-cell <-> world-frame conversion (positioning the raster
 * image). Plan poses / robot pose / the goal you POST are already
 * world-frame (x, y, yaw) straight from the backend — do not run those
 * through these functions. Screen-pixel <-> world (pan/zoom, click-to-goal)
 * is a separate, simpler affine transform, see worldToCanvas/canvasToWorld
 * in Nav2Map2D.jsx (same pattern as Map2D.jsx's own canvas math).
 */

export function cellToWorld(xCell, yCell, resolution, originX, originY, theta) {
  const lx = (xCell + 0.5) * resolution;
  const ly = (yCell + 0.5) * resolution;
  const c = Math.cos(theta);
  const s = Math.sin(theta);
  const worldX = originX + c * lx - s * ly;
  const worldY = originY + s * lx + c * ly;
  return [worldX, worldY];
}

export function worldToCell(worldX, worldY, resolution, originX, originY, theta) {
  const dx = worldX - originX;
  const dy = worldY - originY;
  const c = Math.cos(-theta);
  const s = Math.sin(-theta);
  const lx = c * dx - s * dy;
  const ly = s * dx + c * dy;
  const xCell = Math.floor(lx / resolution);
  const yCell = Math.floor(ly / resolution);
  return [xCell, yCell];
}
