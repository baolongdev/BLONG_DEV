export type CameraKind = "rgb" | "depth" | "ir";

export type VideoDevice = {
  device: string;
  name: string;
  kind: CameraKind | null;
  streamable: boolean;
  usbParent: string | null;
};

export type CameraStream = {
  device: string;
  kind: CameraKind;
  name: string;
};

/** Một camera vật lý (D435i = 1 nhóm với 3 stream: RGB, Depth, IR) */
export type CameraGroup = {
  id: string;
  product: string;
  streams: CameraStream[];
};

export type SystemInfo = {
  model: string;
  os: string;
  kernel: string;
  arch: string;
  hostname: string;
  uptimeSec: number;
  memory: { totalMb: number; freeMb: number };
  network: Record<string, string>;
  videoDevices: VideoDevice[];
  serialPorts: string[];
  usbDevices: { id: string; manufacturer: string; product: string }[];
  imuSensors: string[];
};

async function parseJson<T>(res: Response): Promise<T> {
  const data = await res.json();
  if (!res.ok && data?.error) {
    throw new Error(data.error);
  }
  return data as T;
}

export async function getSystemInfo(): Promise<SystemInfo> {
  const res = await fetch("/api/system", { cache: "no-store" });
  return parseJson(res);
}

export async function getCameras(): Promise<CameraGroup[]> {
  const res = await fetch("/api/cameras", { cache: "no-store" });
  const data = await parseJson<{ cameras: CameraGroup[] }>(res);
  return data.cameras;
}

/**
 * Base URL backend cho stream MJPEG.
 * Tránh Next.js rewrite proxy (dễ ECONNRESET với multipart stream dài).
 * Ảnh <img> cross-port không cần CORS.
 */
export function backendBaseUrl(): string {
  if (typeof window !== "undefined") {
    const env = process.env.NEXT_PUBLIC_BACKEND_URL;
    if (env) return env.replace(/\/$/, "");
    const { protocol, hostname } = window.location;
    return `${protocol}//${hostname}:5050`;
  }
  return (
    process.env.NEXT_PUBLIC_BACKEND_URL?.replace(/\/$/, "") ||
    "http://127.0.0.1:5050"
  );
}

/**
 * Bbox từ tâm AprilTag — 6 hướng (cm).
 * X− trái · X+ phải · Y− lên · Y+ xuống · Z− vào thùng · Z+ về camera
 */
export type CartonBboxCm = {
  xNegCm: number;
  xPosCm: number;
  yNegCm: number;
  yPosCm: number;
  zNegCm: number;
  zPosCm: number;
};

/** Mặc định thùng ID0 (đã calibrate): tổng X=12 · Y=16 · Z=10 cm */
export const DEFAULT_CARTON_BBOX_CM: CartonBboxCm = {
  xNegCm: 6,
  xPosCm: 6,
  yNegCm: 12,
  yPosCm: 4,
  zNegCm: 10,
  zPosCm: 0,
};

export type StreamOpts = {
  /** Bật overlay AprilTag (box + trục XYZ). Mặc định: bật khi kind=rgb */
  apriltag?: boolean;
  kind?: CameraKind;
  /** Override bbox 6 hướng (cm) — chỉ RGB */
  bbox?: CartonBboxCm;
};

/** Stream URL cho camera local trên thiết bị (V4L2) — gọi thẳng backend */
export function localStreamSrc(
  device: string,
  bust = Date.now(),
  opts: StreamOpts = {}
): string {
  const q = new URLSearchParams({ device, t: String(bust) });
  // RGB → AprilTag overlay (box + XYZ). Depth/IR → tắt.
  const isRgb = opts.kind === "rgb";
  const wantTag =
    opts.apriltag !== undefined ? opts.apriltag : isRgb;
  q.set("apriltag", wantTag ? "1" : "0");
  if (isRgb && wantTag && opts.bbox) {
    const b = opts.bbox;
    // mét: -X +X -Y +Y -Z +Z
    const ext = [
      b.xNegCm / 100,
      b.xPosCm / 100,
      b.yNegCm / 100,
      b.yPosCm / 100,
      b.zNegCm / 100,
      b.zPosCm / 100,
    ].join(",");
    q.set("bbox_extents_m", ext);
    q.set("bbox_tag_id", "0");
  }
  return `${backendBaseUrl()}/api/local/stream?${q.toString()}`;
}

/** Nhãn hiển thị theo loại stream */
export const KIND_LABELS: Record<CameraKind, string> = {
  rgb: "RGB · AprilTag",
  depth: "Depth",
  ir: "IR (hồng ngoại)",
};
