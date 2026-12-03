import { promises as fs } from "node:fs";
import { execFile, spawn } from "node:child_process";
import { promisify } from "node:util";
import { Transform } from "node:stream";
import os from "node:os";
import config from "../config.js";

const execFileP = promisify(execFile);

/**
 * Khảo sát phần cứng thiết bị (Jetson Orin NX):
 * - OS / model / mạng
 * - Camera V4L2 (/dev/video*) — phân loại RGB / IR / Depth theo pixel format
 * - Cổng serial (lidar thường qua /dev/ttyUSB* hoặc UDP)
 * - Thiết bị USB
 */

async function readFileSafe(path) {
  try {
    return (await fs.readFile(path, "utf8")).trim().replace(/\0/g, "");
  } catch {
    return null;
  }
}

async function listDirSafe(path) {
  try {
    return await fs.readdir(path);
  } catch {
    return [];
  }
}

const toolCache = {};

async function findTool(name) {
  if (toolCache[name] !== undefined) return toolCache[name];
  try {
    const { stdout } = await execFileP("which", [name]);
    toolCache[name] = stdout.trim() || null;
  } catch {
    toolCache[name] = null;
  }
  return toolCache[name];
}

/* ------------------------------------------------------------------ */
/* Phân loại camera theo pixel format (Z16=depth, GREY=IR, YUYV=RGB)   */
/* ------------------------------------------------------------------ */

const formatCache = new Map();

/** Đọc danh sách fourcc của thiết bị qua v4l2-ctl (cache — không đổi runtime) */
async function probeFormats(device) {
  if (formatCache.has(device)) return formatCache.get(device);
  const v4l2 = await findTool("v4l2-ctl");
  let fourccs = [];
  if (v4l2) {
    try {
      const { stdout } = await execFileP(v4l2, [
        "-d",
        device,
        "--list-formats",
      ]);
      // 'Z16 ' / 'YUYV' → trim để so khớp
      fourccs = [...stdout.matchAll(/\[\d+\]: '([^']*)'/g)].map((m) =>
        m[1].trim()
      );
    } catch {
      /* device busy/gone — không cache rỗng (tránh false "metadata") */
      return [];
    }
  }
  if (fourccs.length) formatCache.set(device, fourccs);
  return fourccs;
}

/** @returns {'rgb'|'ir'|'depth'|null} null = node metadata, không stream được */
function classifyKind(fourccs) {
  if (fourccs.includes("Z16")) return "depth";
  if (fourccs.includes("GREY") || fourccs.includes("Y8I")) return "ir";
  if (fourccs.some((f) => ["YUYV", "UYVY", "MJPG", "NV12", "BYR2"].includes(f)))
    return "rgb";
  return null;
}

/** USB device vật lý chứa node video này (vd "2-3.1"), null nếu không phải USB */
async function usbParentOf(entry) {
  try {
    const link = await fs.readlink(`/sys/class/video4linux/${entry}/device`);
    // ".../2-3.1:1.0" → "2-3.1"
    const base = link.split("/").pop() || "";
    return base.includes(":") ? base.split(":")[0] : null;
  } catch {
    return null;
  }
}

/** Danh sách camera V4L2 kèm tên + loại (rgb/ir/depth) + thiết bị vật lý */
export async function listVideoDevices() {
  const entries = await listDirSafe("/sys/class/video4linux");
  const devices = await Promise.all(
    entries
      .filter((e) => e.startsWith("video"))
      .sort((a, b) => Number(a.slice(5)) - Number(b.slice(5)))
      .map(async (entry) => {
        const device = `/dev/${entry}`;
        // device/interface có tên đầy đủ (name bị cắt 32 ký tự)
        const [name, iface, fourccs, usbParent] = await Promise.all([
          readFileSafe(`/sys/class/video4linux/${entry}/name`),
          readFileSafe(`/sys/class/video4linux/${entry}/device/interface`),
          probeFormats(device),
          usbParentOf(entry),
        ]);
        const kind = classifyKind(fourccs);
        return {
          device,
          name: iface || name || "unknown",
          kind,
          streamable: kind !== null,
          usbParent,
        };
      })
  );
  return devices;
}

const KIND_ORDER = { rgb: 0, depth: 1, ir: 2 };

/**
 * Nhóm các node video theo camera vật lý (cùng USB device).
 * D435i → 1 nhóm với 3 stream (RGB, Depth, IR); webcam thường → 1 nhóm 1 stream.
 */
export async function listCameraGroups() {
  const devices = await listVideoDevices();
  const groups = new Map();

  for (const d of devices.filter((x) => x.streamable)) {
    const key = d.usbParent || d.name;
    if (!groups.has(key)) {
      const product = d.usbParent
        ? await readFileSafe(`/sys/bus/usb/devices/${d.usbParent}/product`)
        : null;
      groups.set(key, {
        id: key,
        product: product || d.name,
        streams: [],
      });
    }
    const g = groups.get(key);
    // Mỗi loại (rgb/depth/ir) lấy node đầu tiên — node sau thường trùng sensor
    if (!g.streams.some((s) => s.kind === d.kind)) {
      g.streams.push({ device: d.device, kind: d.kind, name: d.name });
    }
  }

  return [...groups.values()]
    .map((g) => ({
      ...g,
      streams: g.streams.sort(
        (a, b) => (KIND_ORDER[a.kind] ?? 9) - (KIND_ORDER[b.kind] ?? 9)
      ),
    }))
    .sort((a, b) => b.streams.length - a.streams.length);
}

/** Cảm biến IMU (gyro/accel qua IIO — D435i xuất qua HID) */
export async function listImuSensors() {
  const entries = (await listDirSafe("/sys/bus/iio/devices")).filter((e) =>
    e.startsWith("iio:device")
  );
  const sensors = await Promise.all(
    entries.map((e) => readFileSafe(`/sys/bus/iio/devices/${e}/name`))
  );
  return sensors.filter(Boolean);
}

/** Cổng serial khả dụng (lidar UART/USB, IMU…) */
export async function listSerialPorts() {
  const dev = await listDirSafe("/dev");
  return dev
    .filter((d) => /^(ttyUSB|ttyACM|ttyTHS)\d+$/.test(d))
    .sort()
    .map((d) => `/dev/${d}`);
}

/** Thiết bị USB từ sysfs (không cần lsusb) */
export async function listUsbDevices() {
  const base = "/sys/bus/usb/devices";
  const entries = (await listDirSafe(base)).filter((e) =>
    /^\d+-[\d.]+$/.test(e)
  );
  const devices = await Promise.all(
    entries.map(async (e) => {
      const [vendor, product, manufacturer, productName] = await Promise.all([
        readFileSafe(`${base}/${e}/idVendor`),
        readFileSafe(`${base}/${e}/idProduct`),
        readFileSafe(`${base}/${e}/manufacturer`),
        readFileSafe(`${base}/${e}/product`),
      ]);
      if (!vendor) return null;
      return {
        id: `${vendor}:${product}`,
        manufacturer: manufacturer || "",
        product: productName || "",
      };
    })
  );
  return devices.filter(Boolean);
}

/** Thông tin hệ thống tổng quan */
export async function getSystemInfo() {
  const [model, osRelease, videoDevices, serialPorts, usbDevices, imuSensors] =
    await Promise.all([
      readFileSafe("/proc/device-tree/model"),
      readFileSafe("/etc/os-release"),
      listVideoDevices(),
      listSerialPorts(),
      listUsbDevices(),
      listImuSensors(),
    ]);

  const prettyName =
    osRelease?.match(/PRETTY_NAME="([^"]+)"/)?.[1] || os.release();

  const nets = {};
  for (const [name, addrs] of Object.entries(os.networkInterfaces())) {
    const v4 = (addrs || []).find((a) => a.family === "IPv4" && !a.internal);
    if (v4) nets[name] = v4.address;
  }

  return {
    model: model || "unknown",
    os: prettyName,
    kernel: os.release(),
    arch: os.arch(),
    hostname: os.hostname(),
    uptimeSec: Math.round(os.uptime()),
    memory: {
      totalMb: Math.round(os.totalmem() / 1024 / 1024),
      freeMb: Math.round(os.freemem() / 1024 / 1024),
    },
    network: nets,
    videoDevices,
    serialPorts,
    usbDevices,
    imuSensors,
  };
}

/* ------------------------------------------------------------------ */
/* Stream MJPEG: RGB & IR qua GStreamer; Depth Z16 colorize trong Node */
/* ------------------------------------------------------------------ */

const BOUNDARY = "ipcamviewer";

function assertValidDevice(device) {
  // Chặn path traversal — chỉ cho phép /dev/videoN
  if (!/^\/dev\/video\d+$/.test(device)) {
    const err = new Error("Thiết bị không hợp lệ — chỉ hỗ trợ /dev/videoN");
    err.status = 400;
    throw err;
  }
}

/** Tham số mặc định theo loại camera */
function defaultsFor(kind) {
  if (kind === "depth") return config.local.depth;
  if (kind === "ir") return config.local.aux;
  return config.local.rgb;
}

/**
 * Mỗi thiết bị chỉ 1 stream tại một thời điểm (V4L2 exclusive).
 * Client mới vào → kill stream cũ (last-wins).
 * Dùng token để cleanup không xoá nhầm stream mới hơn.
 * @type {Map<string, { token: symbol, kill: () => void }>}
 */
const activeStreams = new Map();

async function claimDevice(device) {
  const existing = activeStreams.get(device);
  if (existing) {
    existing.kill();
    activeStreams.delete(device);
    // Chờ V4L2 nhả thiết bị (RealSense cần lâu hơn webcam)
    await new Promise((r) => setTimeout(r, 400));
  }
}

function registerStream(device, kill) {
  const token = Symbol(device);
  activeStreams.set(device, { token, kill });
  return token;
}

function unregisterStream(device, token) {
  const cur = activeStreams.get(device);
  if (cur && cur.token === token) activeStreams.delete(device);
}

/**
 * Pipe stdout → res; chỉ gửi header MJPEG khi có byte đầu tiên.
 * Nếu process chết trước khi có data → reject để route trả JSON lỗi (tránh ECONNRESET).
 */
function pipeAfterFirstChunk(stdout, res, { tag, onAbort }) {
  let started = false;
  let settled = false;

  const fail = (err) => {
    if (settled) return;
    settled = true;
    onAbort?.();
    if (!res.headersSent) {
      // Caller/route sẽ bắt nếu throw — ở đây kết thúc an toàn
      if (!res.writableEnded) {
        res.status(502).json({
          ok: false,
          error: err?.message || `${tag} stream failed before first frame`,
        });
      }
    } else if (!res.writableEnded) {
      res.end();
    }
  };

  stdout.once("data", (chunk) => {
    if (settled) return;
    settled = true;
    started = true;
    mjpegHeaders(res);
    res.write(chunk);
    stdout.pipe(res, { end: true });
  });

  stdout.on("error", (e) => {
    console.error(`[${tag}] stdout error:`, e.message);
    fail(e);
  });

  return {
    markClosed(code) {
      if (!started) {
        fail(
          new Error(
            `${tag} exited ${code ?? "?"} before first frame — kiểm tra thiết bị/USB`
          )
        );
      } else if (!res.writableEnded) {
        res.end();
      }
    },
    get started() {
      return started;
    },
  };
}

/**
 * LUT Turbo colormap 256 màu (Google Turbo — dải màu đều, dễ đọc chiều sâu).
 * index 0 = đen (không có dữ liệu depth). Gần = xanh dương/lục, xa = đỏ.
 */
function buildTurboLut() {
  const lut = Buffer.alloc(256 * 3);
  const clamp255 = (x) => (x < 0 ? 0 : x > 255 ? 255 : Math.round(x));
  for (let i = 1; i < 256; i++) {
    const t = i / 255;
    // Xấp xỉ đa thức Turbo (Anton Mikhailov)
    const r =
      34.61 +
      t * (1172.33 + t * (-10793.56 + t * (33300.12 + t * (-38394.49 + t * 14825.05))));
    const g =
      23.31 +
      t * (557.33 + t * (1225.33 + t * (-3574.96 + t * (1073.77 + t * 707.56))));
    const b =
      27.2 +
      t * (3211.1 + t * (-15327.97 + t * (27814 + t * (-22569.18 + t * 6838.66))));
    lut[i * 3] = clamp255(r);
    lut[i * 3 + 1] = clamp255(g);
    lut[i * 3 + 2] = clamp255(b);
  }
  return lut;
}

const TURBO_LUT = buildTurboLut();

/**
 * Transform: raw Z16 (little-endian) → RGB24 Turbo colormap, gom theo frame.
 * Auto-range mỗi frame bằng percentile (bỏ nhiễu gần/xa), làm mượt bằng EMA
 * để dải màu luôn trải đều cảnh gần lẫn xa thay vì clamp hết về một màu.
 */
function createDepthColorizer({ width, height, minMm }) {
  const frameBytes = width * height * 2;
  const px = width * height;
  const hist = new Uint32Array(1024); // bin 64mm, tối đa ~65m
  let acc = Buffer.alloc(0);
  // Range động (mm) — khởi tạo rộng, EMA kéo dần về cảnh thực
  let loMm = 300;
  let hiMm = 4000;
  const ALPHA = 0.15; // hệ số làm mượt EMA

  function colorizeFrame(frame, out) {
    hist.fill(0);
    let count = 0;
    for (let i = 0; i < px; i++) {
      const d = frame[i * 2] | (frame[i * 2 + 1] << 8);
      if (d > 0) {
        const b = d >> 6;
        hist[b < 1024 ? b : 1023]++;
        count++;
      }
    }

    // Percentile 2%–98% trên các pixel có dữ liệu → range frame này
    if (count > 0) {
      const loTarget = count * 0.02;
      const hiTarget = count * 0.98;
      let cum = 0;
      let loBin = 0;
      let hiBin = 1023;
      for (let b = 0; b < 1024; b++) {
        cum += hist[b];
        if (cum >= loTarget) {
          loBin = b;
          break;
        }
      }
      cum = 0;
      for (let b = 0; b < 1024; b++) {
        cum += hist[b];
        if (cum >= hiTarget) {
          hiBin = b;
          break;
        }
      }
      let fLo = Math.max(loBin << 6, minMm);
      let fHi = (hiBin + 1) << 6;
      if (fHi - fLo < 200) fHi = fLo + 200; // tránh range quá hẹp
      loMm += (fLo - loMm) * ALPHA;
      hiMm += (fHi - hiMm) * ALPHA;
    }

    const span = hiMm - loMm || 1;
    const scale = 254 / span;
    for (let i = 0; i < px; i++) {
      const d = frame[i * 2] | (frame[i * 2 + 1] << 8);
      let idx = 0;
      if (d > 0) {
        const v = (d - loMm) * scale + 1;
        idx = v < 1 ? 1 : v > 255 ? 255 : v | 0;
      }
      const o = i * 3;
      const l = idx * 3;
      out[o] = TURBO_LUT[l];
      out[o + 1] = TURBO_LUT[l + 1];
      out[o + 2] = TURBO_LUT[l + 2];
    }
  }

  return new Transform({
    transform(chunk, _enc, cb) {
      acc = acc.length ? Buffer.concat([acc, chunk]) : chunk;
      // Backlog > 2 frame → bỏ frame cũ, chỉ giữ mới nhất (colorize chậm hơn capture)
      if (acc.length >= frameBytes * 3) {
        const drop =
          Math.floor((acc.length - frameBytes) / frameBytes) * frameBytes;
        acc = acc.subarray(drop);
      }
      while (acc.length >= frameBytes) {
        const frame = acc.subarray(0, frameBytes);
        acc = acc.subarray(frameBytes);
        const out = Buffer.allocUnsafe(px * 3);
        colorizeFrame(frame, out);
        this.push(out);
      }
      cb();
    },
  });
}

function mjpegHeaders(res) {
  res.setHeader(
    "Content-Type",
    `multipart/x-mixed-replace; boundary=${BOUNDARY}`
  );
  res.setHeader("Cache-Control", "no-cache, no-store, must-revalidate");
  res.setHeader("Pragma", "no-cache");
  res.setHeader("Connection", "keep-alive");
}

function logProcErrors(proc, tag) {
  let tail = "";
  proc.stderr?.on("data", (c) => {
    tail = (tail + c.toString()).slice(-500);
  });
  proc.on("close", (code) => {
    if (code && code !== 0 && tail) {
      console.error(`[${tag}] exited ${code}: ${tail}`);
    }
  });
}

/** Stream RGB / IR: v4l2src → jpegenc → multipart (1 process GStreamer) */
async function pipeGstStream(res, { device, kind, width, height, fps, quality }) {
  const gst = await findTool("gst-launch-1.0");
  if (!gst) {
    const err = new Error("Cần GStreamer (gst-launch-1.0) để stream camera");
    err.status = 501;
    throw err;
  }

  // IR xuất GRAY8; RGB (YUYV…) để v4l2src tự chọn
  const caps =
    kind === "ir"
      ? `video/x-raw,format=GRAY8,width=${width},height=${height},framerate=${fps}/1`
      : `video/x-raw,width=${width},height=${height},framerate=${fps}/1`;

  const tag = `stream:${device}`;
  const proc = spawn(
    gst,
    [
      "-q",
      "v4l2src",
      `device=${device}`,
      "!",
      caps,
      "!",
      "videoconvert",
      "!",
      "jpegenc",
      `quality=${quality}`,
      "!",
      "multipartmux",
      `boundary=${BOUNDARY}`,
      "!",
      "fdsink",
      "fd=1",
    ],
    { stdio: ["ignore", "pipe", "pipe"] }
  );

  const kill = () => {
    try {
      proc.kill("SIGTERM");
    } catch {
      /* already dead */
    }
  };
  const token = registerStream(device, kill);
  const pipe = pipeAfterFirstChunk(proc.stdout, res, { tag, onAbort: kill });
  logProcErrors(proc, tag);

  proc.on("error", (e) => {
    console.error(`[${tag}] spawn error:`, e.message);
    pipe.markClosed(-1);
    unregisterStream(device, token);
  });
  proc.on("close", (code) => {
    pipe.markClosed(code);
    unregisterStream(device, token);
  });

  res.on("close", () => {
    kill();
    unregisterStream(device, token);
  });
}

/**
 * Stream Depth: v4l2-ctl (raw Z16) → Node colorize (turbo) → GStreamer jpegenc.
 * Z16 không encode JPEG trực tiếp được — colorize để nhìn thấy khoảng cách.
 * RealSense fourcc là 'Z16 ' (có space) — bắt buộc giữ space trong pixelformat.
 */
async function pipeDepthStream(res, { device, width, height, fps, quality }) {
  const [v4l2, gst] = await Promise.all([
    findTool("v4l2-ctl"),
    findTool("gst-launch-1.0"),
  ]);
  if (!v4l2 || !gst) {
    const err = new Error("Cần v4l2-ctl + GStreamer để stream depth camera");
    err.status = 501;
    throw err;
  }

  const tag = `depth:${device}`;
  // pixelformat=Z16␠ — fourcc 4 byte, RealSense dùng space padding
  const capture = spawn(
    v4l2,
    [
      "-d",
      device,
      `--set-fmt-video=width=${width},height=${height},pixelformat=Z16 `,
      `--set-parm=${fps}`,
      // 8 buffer mmap — mặc định 4 gây tearing dữ liệu khi pipe backpressure
      "--stream-mmap=8",
      "--stream-to=-",
    ],
    { stdio: ["ignore", "pipe", "pipe"] }
  );

  const encoder = spawn(
    gst,
    [
      "-q",
      "fdsrc",
      "fd=0",
      "!",
      "rawvideoparse",
      "format=rgb",
      `width=${width}`,
      `height=${height}`,
      `framerate=${fps}/1`,
      "!",
      "videoconvert",
      "!",
      "jpegenc",
      `quality=${quality}`,
      "!",
      "multipartmux",
      `boundary=${BOUNDARY}`,
      "!",
      "fdsink",
      "fd=1",
    ],
    { stdio: ["pipe", "pipe", "pipe"] }
  );

  const colorizer = createDepthColorizer({
    width,
    height,
    minMm: 150,
  });

  const killAll = () => {
    try {
      capture.kill("SIGTERM");
    } catch {
      /* */
    }
    try {
      encoder.kill("SIGTERM");
    } catch {
      /* */
    }
    try {
      colorizer.destroy();
    } catch {
      /* */
    }
  };
  const token = registerStream(device, killAll);

  capture.stdout.pipe(colorizer).pipe(encoder.stdin);
  const pipe = pipeAfterFirstChunk(encoder.stdout, res, {
    tag,
    onAbort: killAll,
  });

  logProcErrors(capture, `depth-capture:${device}`);
  logProcErrors(encoder, `depth-encode:${device}`);

  encoder.stdin.on("error", () => {}); // EPIPE khi encoder chết trước
  capture.on("error", (e) => {
    console.error(`[${tag}] capture spawn error:`, e.message);
    killAll();
    pipe.markClosed(-1);
    unregisterStream(device, token);
  });
  encoder.on("error", (e) => {
    console.error(`[${tag}] encoder spawn error:`, e.message);
    killAll();
    pipe.markClosed(-1);
    unregisterStream(device, token);
  });
  encoder.on("close", (code) => {
    pipe.markClosed(code);
    unregisterStream(device, token);
  });
  capture.on("close", (code) => {
    if (code && code !== 0 && !pipe.started) {
      // capture chết sớm → đóng encoder để markClosed chạy
      try {
        encoder.kill("SIGTERM");
      } catch {
        /* */
      }
    }
  });

  res.on("close", () => {
    killAll();
    unregisterStream(device, token);
  });
}

/**
 * Stream RGB + AprilTag overlay (Python OpenCV): box + trục XYZ + nhãn ID.
 * Dùng cho /dev/video4 (D435i RGB).
 * options.bbox_extents_m: "-X,+X,-Y,+Y,-Z,+Z" mét từ tâm tag
 */
async function pipeAprilTagStream(
  res,
  {
    device,
    width,
    height,
    fps,
    quality,
    bbox_extents_m,
    bbox_m,
    bbox_tag_on,
    bbox_tag_id,
  }
) {
  const script = config.apriltag.script;
  try {
    await fs.access(script);
  } catch {
    const err = new Error(
      `Không tìm thấy script AprilTag: ${script}. Kiểm tra backend/scripts/apriltag_mjpeg.py`
    );
    err.status = 501;
    throw err;
  }

  const py = config.apriltag.python;
  const tag = `apriltag:${device}`;
  const args = [
    script,
    "--device",
    device,
    "--width",
    String(width),
    "--height",
    String(height),
    "--fps",
    String(fps),
    "--quality",
    String(quality),
    "--apriltag-root",
    config.apriltag.root,
    "--axis-m",
    String(config.apriltag.axisM),
  ];
  if (bbox_extents_m) {
    args.push("--bbox-extents-m", String(bbox_extents_m));
  }
  if (bbox_m) {
    args.push("--bbox-m", String(bbox_m));
  }
  if (bbox_tag_on) {
    args.push("--bbox-tag-on", String(bbox_tag_on));
  }
  if (bbox_tag_id !== undefined && bbox_tag_id !== null && String(bbox_tag_id).length) {
    args.push("--bbox-tag-id", String(bbox_tag_id));
  }

  const proc = spawn(py, args, {
    stdio: ["ignore", "pipe", "pipe"],
    env: {
      ...process.env,
      PYTHONUNBUFFERED: "1",
      APRILTAG_ROOT: config.apriltag.root,
    },
  });

  const kill = () => {
    try {
      proc.kill("SIGTERM");
    } catch {
      /* */
    }
  };
  const token = registerStream(device, kill);
  const pipe = pipeAfterFirstChunk(proc.stdout, res, { tag, onAbort: kill });
  logProcErrors(proc, tag);

  proc.on("error", (e) => {
    console.error(`[${tag}] spawn error:`, e.message);
    pipe.markClosed(-1);
    unregisterStream(device, token);
  });
  proc.on("close", (code) => {
    pipe.markClosed(code);
    unregisterStream(device, token);
  });

  res.on("close", () => {
    kill();
    unregisterStream(device, token);
  });
}

function wantAprilTag(options, kind) {
  // Query ?apriltag=0|1|true|false — ưu tiên query; mặc định bật cho RGB
  const raw = options.apriltag;
  if (raw !== undefined && raw !== null && String(raw).length) {
    const s = String(raw).toLowerCase();
    if (["0", "false", "no", "off"].includes(s)) return false;
    if (["1", "true", "yes", "on"].includes(s)) return true;
  }
  return Boolean(config.apriltag.enabled && kind === "rgb");
}

/**
 * Stream MJPEG từ camera local (/dev/videoN) — tự chọn pipeline theo loại.
 * RGB + apriltag=1 (mặc định): vẽ box AprilTag + trục XYZ.
 */
export async function pipeLocalStream(res, options = {}) {
  const device = options.device || config.local.device;
  assertValidDevice(device);

  try {
    await fs.access(device);
  } catch {
    const err = new Error(`Không tìm thấy thiết bị ${device}`);
    err.status = 404;
    throw err;
  }

  const kind = classifyKind(await probeFormats(device));
  if (!kind) {
    const err = new Error(`${device} là node metadata — không stream được`);
    err.status = 400;
    throw err;
  }

  const d = defaultsFor(kind);
  const params = {
    device,
    kind,
    width: Number(options.width) || d.width,
    height: Number(options.height) || d.height,
    fps: Number(options.fps) || d.fps,
    quality: config.local.quality,
    bbox_extents_m: options.bbox_extents_m,
    bbox_m: options.bbox_m,
    bbox_tag_on: options.bbox_tag_on,
    bbox_tag_id: options.bbox_tag_id,
  };

  await claimDevice(device);

  if (kind === "depth") {
    return pipeDepthStream(res, params);
  }
  if (wantAprilTag(options, kind)) {
    console.log(
      `[stream] AprilTag overlay ON ${device} ${params.width}x${params.height}@${params.fps}` +
        (params.bbox_extents_m
          ? ` extents=${params.bbox_extents_m}`
          : params.bbox_m
            ? ` bbox_m=${params.bbox_m}`
            : "")
    );
    return pipeAprilTagStream(res, params);
  }
  return pipeGstStream(res, params);
}

/** Chụp 1 frame JPEG từ camera local (RGB / IR) */
export async function fetchLocalSnapshot(options = {}) {
  const device = options.device || config.local.device;
  assertValidDevice(device);

  const gst = await findTool("gst-launch-1.0");
  if (!gst) {
    const err = new Error("Cần GStreamer (gst-launch-1.0) để chụp frame");
    err.status = 501;
    throw err;
  }

  const kind = classifyKind(await probeFormats(device));
  if (kind === "depth") {
    const err = new Error("Snapshot depth chưa hỗ trợ — dùng /api/local/stream");
    err.status = 400;
    throw err;
  }

  const d = defaultsFor(kind || "rgb");
  const width = Number(options.width) || d.width;
  const height = Number(options.height) || d.height;
  const caps =
    kind === "ir"
      ? `video/x-raw,format=GRAY8,width=${width},height=${height}`
      : `video/x-raw,width=${width},height=${height}`;

  const { stdout } = await execFileP(
    gst,
    [
      "-q",
      "v4l2src", `device=${device}`, "num-buffers=1",
      "!", caps,
      "!", "videoconvert",
      "!", "jpegenc", `quality=${config.local.quality}`,
      "!", "fdsink", "fd=1",
    ],
    {
      encoding: "buffer",
      maxBuffer: 10 * 1024 * 1024,
      timeout: config.timeouts.snapshot,
    }
  );

  return { buffer: stdout, contentType: "image/jpeg" };
}
