import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  RECORD_SAMPLE_MS,
  buildRecordingClip,
  clipDurationMs,
  hashPoseFrame,
  parseRecordingFile,
} from "@/features/pose/constants/poseRecordingFormat";

const FLUSH_INTERVAL_MS = 200;

/**
 * usePoseClip — record joint poses from live stream and replay from file.
 *
 * @param {number[] | null} livePos
 * @param {number[] | null} liveRpy
 */
export default function usePoseClip(livePos, liveRpy) {
  const [isRecording, setIsRecording] = useState(false);
  const [recordingFrameCount, setRecordingFrameCount] = useState(0);

  const [clip, setClip] = useState(null);
  const [frameIndex, setFrameIndex] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [replayEnabled, setReplayEnabled] = useState(false);
  const [loadError, setLoadError] = useState(null);

  const recordStartRef = useRef(0);
  const lastSampleRef = useRef(0);
  const lastHashRef = useRef(null);
  const framesRef = useRef([]);
  const flushTimerRef = useRef(null);

  const isReplayMode = replayEnabled && clip && clip.frames.length > 0;

  const currentFrame = useMemo(() => {
    if (!isReplayMode) return null;
    return clip.frames[Math.max(0, Math.min(frameIndex, clip.frames.length - 1))] ?? null;
  }, [isReplayMode, clip, frameIndex]);

  const displayPos = isReplayMode && currentFrame ? currentFrame.pos : livePos;
  const displayRpy = isReplayMode && currentFrame ? currentFrame.rpy : liveRpy;

  const frameCount = clip?.frames?.length ?? 0;
  const durationMs = clip ? clipDurationMs(clip) : 0;
  const currentTimeMs = currentFrame?.t ?? 0;

  // Cleanup flush timer on unmount
  useEffect(() => {
    return () => {
      if (flushTimerRef.current) {
        clearInterval(flushTimerRef.current);
      }
    };
  }, []);

  const flushFrames = useCallback(() => {
    const count = framesRef.current.length;
    if (count > 0) {
      setRecordingFrameCount((prev) => prev + count);
    }
  }, []);

  const startRecording = useCallback(() => {
    setIsPlaying(false);
    setReplayEnabled(false);
    setLoadError(null);
    framesRef.current = [];
    setRecordingFrameCount(0);
    recordStartRef.current = performance.now();
    lastSampleRef.current = 0;
    lastHashRef.current = null;
    setIsRecording(true);
    flushTimerRef.current = setInterval(flushFrames, FLUSH_INTERVAL_MS);
  }, [flushFrames]);

  const stopRecording = useCallback(() => {
    setIsRecording(false);
    if (flushTimerRef.current) {
      clearInterval(flushTimerRef.current);
      flushTimerRef.current = null;
    }
    flushFrames();
    const allFrames = framesRef.current;
    if (allFrames.length === 0) return null;
    const built = buildRecordingClip(allFrames);
    setClip(built);
    setFrameIndex(0);
    setReplayEnabled(true);
    return built;
  }, [flushFrames]);

  const loadClipFromText = useCallback((text) => {
    try {
      const parsed = parseRecordingFile(text);
      setClip(parsed);
      setFrameIndex(0);
      setReplayEnabled(true);
      setIsPlaying(false);
      setLoadError(null);
      return parsed;
    } catch (err) {
      setLoadError(String(err?.message || err));
      return null;
    }
  }, []);

  // Preview handoff từ Control (ArmLiveTui "Xem trước 3D") — đọc 1 lần rồi xóa,
  // tự phát để thấy ngay chuyển động trên model.
  useEffect(() => {
    try {
      const raw = window.localStorage.getItem("g1-arm-preview-clip");
      if (!raw) return;
      window.localStorage.removeItem("g1-arm-preview-clip");
      if (loadClipFromText(raw)) setIsPlaying(true);
    } catch {
      /* ignore */
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const clearReplay = useCallback(() => {
    setIsPlaying(false);
    setReplayEnabled(false);
    setFrameIndex(0);
    setClip(null);
    framesRef.current = [];
    setRecordingFrameCount(0);
    setLoadError(null);
    if (flushTimerRef.current) {
      clearInterval(flushTimerRef.current);
      flushTimerRef.current = null;
    }
  }, []);

  const play = useCallback(() => {
    if (!clip?.frames?.length) return;
    setReplayEnabled(true);
    setIsPlaying(true);
  }, [clip]);

  const pause = useCallback(() => {
    setIsPlaying(false);
  }, []);

  const stop = useCallback(() => {
    setIsPlaying(false);
    setFrameIndex(0);
  }, []);

  const stepBack = useCallback(() => {
    if (!clip?.frames?.length) return;
    setReplayEnabled(true);
    setIsPlaying(false);
    setFrameIndex((i) => Math.max(0, i - 1));
  }, [clip]);

  const stepForward = useCallback(() => {
    if (!clip?.frames?.length) return;
    setReplayEnabled(true);
    setIsPlaying(false);
    setFrameIndex((i) => Math.min(clip.frames.length - 1, i + 1));
  }, [clip]);

  const seek = useCallback(
    (index) => {
      if (!clip?.frames?.length) return;
      setReplayEnabled(true);
      setFrameIndex(Math.max(0, Math.min(clip.frames.length - 1, index)));
    },
    [clip],
  );

  const followLive = useCallback(() => {
    setIsPlaying(false);
    setReplayEnabled(false);
  }, []);

  // Sample live stream while recording
  useEffect(() => {
    if (!isRecording || !Array.isArray(livePos) || livePos.length < 29) return;

    const now = performance.now();
    const elapsed = now - recordStartRef.current;
    if (elapsed - lastSampleRef.current < RECORD_SAMPLE_MS) return;

    const rpy = Array.isArray(liveRpy) && liveRpy.length >= 3 ? liveRpy : [0, 0, 0];
    const hash = hashPoseFrame(livePos, rpy);
    if (hash === lastHashRef.current) return;

    lastHashRef.current = hash;
    lastSampleRef.current = elapsed;

    framesRef.current.push({
      t: Math.round(elapsed),
      pos: livePos.slice(0, 29),
      rpy: rpy.slice(0, 3),
    });
  }, [isRecording, livePos, liveRpy]);

  // Playback loop — advance by timestamp delta between frames
  useEffect(() => {
    if (!isPlaying || !clip?.frames?.length) return;

    if (frameIndex >= clip.frames.length - 1) {
      setIsPlaying(false);
      return;
    }

    const cur = clip.frames[frameIndex];
    const next = clip.frames[frameIndex + 1];
    const delay = Math.max(16, (next?.t ?? 0) - (cur?.t ?? 0));

    const timer = setTimeout(() => {
      setFrameIndex((i) => i + 1);
    }, delay);

    return () => clearTimeout(timer);
  }, [isPlaying, clip, frameIndex]);

  return {
    isRecording,
    recordingFrameCount,
    startRecording,
    stopRecording,
    clip,
    frameIndex,
    frameCount,
    durationMs,
    currentTimeMs,
    isReplayMode,
    isPlaying,
    loadError,
    displayPos,
    displayRpy,
    play,
    pause,
    stop,
    stepBack,
    stepForward,
    seek,
    followLive,
    loadClipFromText,
    clearReplay,
  };
}