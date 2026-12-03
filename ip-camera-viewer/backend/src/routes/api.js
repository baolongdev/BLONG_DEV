import { Router } from "express";
import config from "../config.js";
import {
  getSystemInfo,
  listVideoDevices,
  listCameraGroups,
  pipeLocalStream,
  fetchLocalSnapshot,
} from "../services/localDevice.js";

const router = Router();

/* ------------------------- Health & system ------------------------- */

router.get("/health", (_req, res) => {
  res.json({ ok: true, service: "camera-backend", env: config.env });
});

/** Thông tin thiết bị: OS, model, camera, serial, USB, mạng */
router.get("/system", async (_req, res, next) => {
  try {
    res.json(await getSystemInfo());
  } catch (e) {
    next(e);
  }
});

/** Danh sách camera local (/dev/video*) */
router.get("/devices", async (_req, res, next) => {
  try {
    res.json({ devices: await listVideoDevices() });
  } catch (e) {
    next(e);
  }
});

/** Camera nhóm theo thiết bị vật lý — D435i = 1 nhóm 3 stream (RGB/Depth/IR) */
router.get("/cameras", async (_req, res, next) => {
  try {
    res.json({ cameras: await listCameraGroups() });
  } catch (e) {
    next(e);
  }
});

/* ------------------------- Camera thiết bị ------------------------- */

/**
 * Stream MJPEG
 * ?device=/dev/video4&apriltag=1&bbox_extents_m=0.125,0.125,0.075,0.075,0.15,0.15&bbox_tag_id=0
 * extents: -X +X -Y +Y -Z +Z (mét, từ tâm tag)
 */
router.get("/local/stream", async (req, res, next) => {
  try {
    await pipeLocalStream(res, {
      device: req.query.device,
      width: req.query.width,
      height: req.query.height,
      fps: req.query.fps,
      apriltag: req.query.apriltag,
      bbox_extents_m: req.query.bbox_extents_m,
      bbox_m: req.query.bbox_m,
      bbox_tag_on: req.query.bbox_tag_on,
      bbox_tag_id: req.query.bbox_tag_id,
    });
  } catch (e) {
    next(e);
  }
});

/** Chụp 1 frame JPEG từ camera trên thiết bị */
router.get("/local/snapshot", async (req, res, next) => {
  try {
    const { buffer, contentType } = await fetchLocalSnapshot({
      device: req.query.device,
      width: req.query.width,
      height: req.query.height,
    });
    res.setHeader("Content-Type", contentType);
    res.setHeader("Cache-Control", "no-cache, no-store, must-revalidate");
    res.send(buffer);
  } catch (e) {
    next(e);
  }
});

export default router;
