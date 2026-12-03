// mapCoords.test.js — same three round-trip tests as Task 4's
// backend/tests/test_nav2_map_coords.py, ported to JS. This file is the
// spec for mapCoords.js: written first, watched RED, then made GREEN by
// porting cell_to_world/world_to_cell verbatim (see mapCoords.js docstring).
import { cellToWorld, worldToCell } from "./mapCoords";

test("round trip, no rotation", () => {
  const [wx, wy] = cellToWorld(10, 20, 0.05, -5.0, -3.0, 0.0);
  const [cx, cy] = worldToCell(wx, wy, 0.05, -5.0, -3.0, 0.0);
  expect([cx, cy]).toEqual([10, 20]);
});

test("round trip, with rotation", () => {
  const theta = Math.PI / 4;
  const [wx, wy] = cellToWorld(7, 3, 0.1, 1.0, 2.0, theta);
  const [cx, cy] = worldToCell(wx, wy, 0.1, 1.0, 2.0, theta);
  expect([cx, cy]).toEqual([7, 3]);
});

test("cell (0,0) is half a cell from origin, no rotation", () => {
  const [wx, wy] = cellToWorld(0, 0, 0.1, 0.0, 0.0, 0.0);
  expect(wx).toBeCloseTo(0.05);
  expect(wy).toBeCloseTo(0.05);
});
