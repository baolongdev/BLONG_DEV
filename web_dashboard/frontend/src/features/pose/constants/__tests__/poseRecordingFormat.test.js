import { describe, expect, it } from "vitest";
import { buildRecordingClip, parseRecordingFile } from "../poseRecordingFormat";

describe("poseRecordingFormat", () => {
  it("parses valid recording file", () => {
    const clip = buildRecordingClip([
      { t: 0, pos: Array(29).fill(0), rpy: [0, 0, 0] },
      { t: 50, pos: Array(29).fill(0.1), rpy: [0, 0, 0.1] },
    ]);
    const parsed = parseRecordingFile(JSON.stringify(clip));
    expect(parsed.frames).toHaveLength(2);
    expect(parsed.frames[1].pos[0]).toBe(0.1);
  });

  it("rejects empty frames", () => {
    expect(() => parseRecordingFile({ frames: [] })).toThrow();
  });
});