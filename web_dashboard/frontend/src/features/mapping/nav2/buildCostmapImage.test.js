// buildCostmapImage.test.js — direct unit test for Nav2Map2D.jsx's costmap
// byte-decode -> pixel path (buildCostmapImage/costToRgba), isolated from
// full component rendering.
//
// Exists specifically to catch a real bug found in code review: the pixel
// loop originally read `data[i]` (the base64 STRING, indexed character by
// character) instead of `bytes[i]` (the actually atob()-decoded
// Uint8Array). Because base64 is ~4/3 longer than the raw byte count,
// `data[i]` was defined (a truthy one-character string) for essentially
// every pixel, so costToRgba() ran numeric math on a STRING and produced
// NaN in every RGBA channel — which Uint8ClampedArray silently clamps to 0
// (fully transparent). Net effect: obstacle/lethal/inscribed cost regions
// vanished for any real (non-all-zero) costmap.
//
// The original test fixture was an all-zero costmap, where the CORRECT
// output (transparent, cost 0 = free) is pixel-identical to the BUGGY
// output (transparent, NaN-clamped) — it could not have caught this. This
// fixture deliberately mixes free (0), lethal (254), unknown (255), and a
// mid-range gradient (128) byte so a regression here fails loudly.
import { describe, expect, it, beforeEach, afterEach, vi } from "vitest";
import { buildCostmapImage, costToRgba } from "./Nav2Map2D";

function b64FromBytes(bytes) {
  return btoa(String.fromCharCode(...bytes));
}

// Minimal fake 2D context — captures whatever ImageData buildCostmapImage
// hands to putImageData so the test can inspect the decoded pixel bytes.
// jsdom's HTMLCanvasElement.prototype.getContext("2d") returns null by
// default (canvas isn't implemented), so without this mock
// buildCostmapImage would bail out before ever reaching the buggy line.
function makeCapturingCtx(sink) {
  return {
    createImageData: (w, h) => ({ width: w, height: h, data: new Uint8ClampedArray(w * h * 4) }),
    putImageData: (imageData) => { sink.imageData = imageData; },
  };
}

describe("buildCostmapImage", () => {
  let sink;
  beforeEach(() => {
    sink = {};
    vi.spyOn(HTMLCanvasElement.prototype, "getContext")
      .mockImplementation(() => makeCapturingCtx(sink));
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("decodes the ACTUAL bytes (not the base64 string) into distinguishable, non-NaN pixels", () => {
    // 2x2 grid, row-major index = y_cell*width + x_cell (ROS convention):
    //   (x=0,y=0)=0 free        (x=1,y=0)=254 lethal
    //   (x=0,y=1)=255 unknown   (x=1,y=1)=128 mid-cost gradient
    const bytes = [0, 254, 255, 128];
    const map = { size_x: 2, size_y: 2, data: b64FromBytes(bytes) };

    const canvas = buildCostmapImage(map);
    expect(canvas).toBeTruthy();
    expect(sink.imageData).toBeTruthy();
    const { data } = sink.imageData;

    // buildCostmapImage flips rows vertically (image row 0 = grid's TOP row,
    // i.e. highest y_cell — see its own comment), so:
    //   image row 1 (bottom) <- grid y=0 -> free(0) at col0, lethal(254) at col1
    //   image row 0 (top)    <- grid y=1 -> unknown(255) at col0, gradient(128) at col1
    const px = (row, col) => {
      const o = (row * 2 + col) * 4;
      return [data[o], data[o + 1], data[o + 2], data[o + 3]];
    };

    // Free (byte 0) -> fully transparent.
    expect(px(1, 0)).toEqual([0, 0, 0, 0]);
    // Unknown (byte 255) -> fully transparent.
    expect(px(0, 0)).toEqual([0, 0, 0, 0]);

    // Lethal (byte 254) -> the ACTUAL regression check: under the
    // data[i]-indexing bug this byte was never read correctly (data[i]
    // reads a base64 character, not the decoded byte), producing NaN in
    // every channel -> clamped to [0,0,0,0], indistinguishable from
    // free/unknown above. Asserting the real opaque-red color here is what
    // an all-zero fixture could never catch.
    expect(px(1, 1)).toEqual(costToRgba(254));
    expect(px(1, 1)[3]).toBeGreaterThan(0); // NOT transparent / NOT NaN-clamped

    // Mid-range gradient (byte 128) -> must match costToRgba(128) exactly
    // (computed from the real decoded byte), and must not be NaN-clamped.
    expect(px(0, 1)).toEqual(costToRgba(128));
    expect(px(0, 1)[3]).toBeGreaterThan(0);
  });

  it("costToRgba returns finite, non-NaN RGBA for every possible byte value", () => {
    for (let c = 0; c <= 255; c++) {
      const [r, g, b, a] = costToRgba(c);
      for (const channel of [r, g, b, a]) {
        expect(Number.isFinite(channel)).toBe(true);
      }
    }
  });
});
