/** @typedef {{ t: number, pos: number[], rpy: number[] }} PoseRecordingFrame */
/** @typedef {{ version: number, robot: string, createdAt: string, sampleHz: number, frames: PoseRecordingFrame[] }} PoseRecordingClip */

export const POSE_RECORDING_VERSION = 1;
export const POSE_RECORDING_ROBOT = "G1-29dof";
export const RECORD_SAMPLE_MS = 50;

export function hashPoseFrame(pos, rpy) {
  let h = 0;
  const parts = [...(pos || []), ...(rpy || [])];
  for (let i = 0; i < parts.length; i++) {
    h = ((h << 5) - h + ((parts[i] * 10000) | 0)) | 0;
  }
  return h;
}

/**
 * @param {unknown} raw
 * @returns {PoseRecordingClip}
 */
export function parseRecordingFile(raw) {
  const data = typeof raw === "string" ? JSON.parse(raw) : raw;
  if (!data || typeof data !== "object") {
    throw new Error("Invalid file format");
  }

  const frames = data.frames;
  if (!Array.isArray(frames) || frames.length === 0) {
    throw new Error("Recording file contains no frames");
  }

  const normalized = frames.map((f, i) => {
    if (!Array.isArray(f.pos) || f.pos.length < 29) {
      throw new Error(`Frame ${i + 1}: missing pos (expected 29 joints)`);
    }
    const rpy = Array.isArray(f.rpy) && f.rpy.length >= 3 ? f.rpy.slice(0, 3) : [0, 0, 0];
    const t = typeof f.t === "number" && isFinite(f.t) ? f.t : i * RECORD_SAMPLE_MS;
    return {
      t,
      pos: f.pos.slice(0, 29).map((v) => (typeof v === "number" && isFinite(v) ? v : 0)),
      rpy: rpy.map((v) => (typeof v === "number" && isFinite(v) ? v : 0)),
    };
  });

  return {
    version: data.version ?? POSE_RECORDING_VERSION,
    robot: data.robot ?? POSE_RECORDING_ROBOT,
    createdAt: data.createdAt ?? new Date().toISOString(),
    sampleHz: data.sampleHz ?? Math.round(1000 / RECORD_SAMPLE_MS),
    frames: normalized,
  };
}

/**
 * @param {PoseRecordingFrame[]} frames
 * @returns {PoseRecordingClip}
 */
export function buildRecordingClip(frames) {
  return {
    version: POSE_RECORDING_VERSION,
    robot: POSE_RECORDING_ROBOT,
    createdAt: new Date().toISOString(),
    sampleHz: Math.round(1000 / RECORD_SAMPLE_MS),
    frames,
  };
}

/**
 * @param {PoseRecordingClip} clip
 * @param {string} [filename]
 */
export function downloadRecordingClip(clip, filename) {
  const name =
    filename ||
    `g1-pose-recording-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-")}.json`;
  const blob = new Blob([JSON.stringify(clip, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

export function clipDurationMs(clip) {
  if (!clip?.frames?.length) return 0;
  const last = clip.frames[clip.frames.length - 1];
  return last?.t ?? 0;
}