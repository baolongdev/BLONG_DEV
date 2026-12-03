import dotenv from "dotenv";
import path from "node:path";
import { fileURLToPath } from "node:url";

dotenv.config();

const __dirname = path.dirname(fileURLToPath(import.meta.url));
// backend/src → backend → ip-camera-viewer → BLONG_DEV/apriltag
const defaultAprilTagRoot = path.resolve(__dirname, "../../../apriltag");
const defaultAprilTagScript = path.resolve(
  __dirname,
  "../scripts/apriltag_mjpeg.py"
);

const config = {
  env: process.env.NODE_ENV || "development",
  port: Number(process.env.PORT) || 5050,
  host: process.env.HOST || "0.0.0.0",

  /** Timeouts (ms) */
  timeouts: {
    snapshot: Number(process.env.SNAPSHOT_TIMEOUT_MS) || 8000,
  },

  /** Camera trên thiết bị (V4L2 trên Jetson) */
  local: {
    /** RealSense D435i: video4 = RGB, video2 = IR, video0 = Depth */
    device: process.env.LOCAL_VIDEO_DEVICE || "/dev/video4",
    quality: Number(process.env.LOCAL_JPEG_QUALITY) || 80,
    /** RGB stream */
    rgb: {
      width: Number(process.env.LOCAL_VIDEO_WIDTH) || 1280,
      height: Number(process.env.LOCAL_VIDEO_HEIGHT) || 720,
      fps: Number(process.env.LOCAL_VIDEO_FPS) || 15,
    },
    /** IR stream — nhẹ hơn để chạy song song với RGB */
    aux: {
      width: Number(process.env.LOCAL_AUX_WIDTH) || 640,
      height: Number(process.env.LOCAL_AUX_HEIGHT) || 480,
      fps: Number(process.env.LOCAL_AUX_FPS) || 15,
    },
    /** Depth stream — LƯU Ý: RealSense xuất dữ liệu rác với set-parm=15, dùng 30 */
    depth: {
      width: Number(process.env.LOCAL_DEPTH_WIDTH) || 640,
      height: Number(process.env.LOCAL_DEPTH_HEIGHT) || 480,
      fps: Number(process.env.LOCAL_DEPTH_FPS) || 30,
    },
  },

  /**
   * Overlay AprilTag trên stream RGB (box + trục XYZ).
   * Tắt: APRILTAG_OVERLAY=0
   */
  apriltag: {
    /** Mặc định bật cho kênh RGB */
    enabled: process.env.APRILTAG_OVERLAY !== "0",
    python: process.env.APRILTAG_PYTHON || "python3",
    root: process.env.APRILTAG_ROOT || defaultAprilTagRoot,
    script: process.env.APRILTAG_SCRIPT || defaultAprilTagScript,
    /** Độ dài trục vẽ (mét) */
    axisM: Number(process.env.APRILTAG_AXIS_M) || 0.05,
  },
};

export default config;
