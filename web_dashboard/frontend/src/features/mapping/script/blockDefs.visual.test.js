import { describe, expect, it } from "vitest";
import { BLOCK_TYPES } from "./blockDefs";

function relativeLuminance(hex) {
  const channels = [1, 3, 5].map((start) => (
    parseInt(hex.slice(start, start + 2), 16) / 255
  )).map((channel) => (
    channel <= 0.04045
      ? channel / 12.92
      : ((channel + 0.055) / 1.055) ** 2.4
  ));
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
}

function contrastWithWhite(hex) {
  return 1.05 / (relativeLuminance(hex) + 0.05);
}

describe("script block palette", () => {
  it("keeps white labels readable on every block color", () => {
    Object.entries(BLOCK_TYPES).forEach(([type, definition]) => {
      expect(contrastWithWhite(definition.color), `${type}: ${definition.color}`).toBeGreaterThanOrEqual(4.5);
    });
  });

  it("uses the close pickup alignment distance", () => {
    expect(BLOCK_TYPES.alignBox.defaultParams.distance).toBe(0.30);
    expect(BLOCK_TYPES.alignBox.defaultParams.distanceTolerance).toBe(0.03);
    expect(BLOCK_TYPES.alignBox.defaultParams.lateralTolerance).toBe(0.04);
    expect(BLOCK_TYPES.alignBox.defaultParams.yawToleranceDeg).toBe(5);
    expect(BLOCK_TYPES.alignBox.defaultParams.settleTime).toBe(3.0);
  });
});
