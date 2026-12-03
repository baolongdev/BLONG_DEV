"use client";

/**
 * CameraPanel.jsx — nội dung panel "Camera" trong MappingViewer3D (cùng cấp
 * với panel Map2D/Điều khiển — header/close nằm ở panel bọc ngoài).
 *
 * Hiện cả RGB lẫn Depth (D435i, qua realsense_rgbd_service/DDS — xem
 * backend/drivers/d435i_depth/__init__.py). Nút bật/tắt camera đã bỏ —
 * camera coi như luôn bật.
 *
 * Dùng lại hook metadata của HUD camera ở trang Pose (useCameraList,
 * useD435iStream); ảnh hiển thị lấy từ endpoint JPEG latest-frame để client
 * chậm tự bỏ frame trung gian thay vì tồn đọng như multipart MJPEG.
 *
 * Trạng thái camera đang chọn đồng bộ qua backend state (section "camera",
 * xem @/core/state/stateService.js) — CHUNG với D435iDepthHud, realtime giữa
 * mọi trang/tab, không còn qua localStorage.
 *
 * (Đã BỎ tính năng "Bám thùng" (box detect/overlay) — không dùng tới, xem
 * lịch sử nếu cần khôi phục.)
 *
 * (2026-08-19) FoundationPose KHÔNG còn hiện như panel/stream overlay RIÊNG
 * (bỏ FoundationPoseFeed's <img src=".../foundationpose/mjpeg">) — thay vào
 * đó, vẽ TRỰC TIẾP trục toạ độ pose (canvas, PoseOverlayImage bên dưới) chồng
 * lên chính RGB/Depth đang hiện, dùng position_m/quaternion_xyzw từ
 * useFoundationPosePose() + fx/fy/cx/cy giờ có sẵn trong metadata frame (xem
 * aligned_rgbd_subscriber.py's get_color_payload()/get_depth_payload()). 1 nút
 * "Reset" ở header (handleFpResetOrStart) — gộp Start+Reset: publish "start"
 * hoặc "reset" tuỳ pose.running (POST /api/perception/foundationpose/
 * {start,reset}, qua rt/foundationpose/control — xem backend/drivers/
 * foundationpose_dds.py's send_command()). Không thể luôn gửi "start" vì
 * reset_pose() và start_tracking() chấp nhận điều kiện khác nhau ở service
 * (unitreeg1_ws/scripts/foundationpose_service.py) — xem docstring
 * handleFpResetOrStart. KHÔNG có nút Stop — đúng phạm vi hẹp
 * (foundationposectl.py trên robot lo việc đó, chưa có nhu cầu Stop từ
 * dashboard).
 *
 * (2026-08-21) Thử đè ẢNH chẩn đoán foundationpose_service (mặt nạ YOLO/
 * YOLOE, rt/foundationpose/overlay/compressed) trực tiếp lên RGB/Depth —
 * BỎ LẠI (dù chỉ blend "screen" + opacity, đè cả một ảnh JPEG RIÊNG lên vẫn
 * là ghi đè hình gốc, không phải hiển thị thông tin sạch). Giờ CHỈ hiện
 * thông tin (yolo_confidence/detector/tracking_state, đã có trong "diagnostic"
 * của CHÍNH pose message rt/foundationpose/pose — xem drivers/
 * foundationpose_dds.py's get_pose()) dưới dạng CHỮ ở FieldSet "Toạ độ
 * FoundationPose" bên dưới — không vẽ/đè gì thêm lên RGB/Depth.
 *
 * (2026-08-19) Thêm ô "Kích thước" (X/Y/Z, m — style giống "Tâm thùng"/"Kích
 * thước hộp" ở ArmIkPage.jsx, dùng lại nguyên FieldSet/FieldLegend/Input) —
 * vẽ THÊM khung wireframe 8 đỉnh/12 cạnh quanh pose đang track (không chỉ 3
 * trục như trước) qua drawPoseOverlay(). (2026-08-19, sau) Giá trị này giờ
 * DÙNG CHUNG với "Kích thước hộp" ở ArmIkPage.jsx — xem
 * @/core/robot/boxTargetSize.js's useSharedBoxTargetSizeInputs() — chỉnh ở
 * trang nào cũng thấy ngay ở trang kia (đồng bộ qua backend state, mọi
 * trang/tab, không cần tải lại trang).
 *
 * (2026-08-20) Nút "Quay" (RGB/Depth, cả bản thu nhỏ lẫn xem toàn màn hình) —
 * quay THẲNG từ canvas đang vẽ (useCanvasRecorder.js, canvas.captureStream()
 * + MediaRecorder) rồi tự tải file .webm xuống MÁY ĐANG XEM TRANG, KHÔNG qua
 * backend — không tốn dung lượng/băng thông robot, robot không biết gì về
 * việc này. Ảnh được fetch bằng CORS rồi decode vào canvas, nên chức năng
 * quay vẫn đọc được pixel khi dashboard chạy khác port với backend.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Power, Maximize2, RotateCcw, X, Circle, Square } from "lucide-react";
import { cn } from "@/lib/utils";
import { fmt } from "@/lib/format";
import { resolveApiBase } from "@/lib/resolveApiBase";
import {
  DEFAULT_POSE_CAMERA_ID,
} from "@/features/pose/constants/cameraDefaults";
import { meshLocalSize, useSharedBoxTargetSizeInputs } from "@/core/robot/boxTargetSize";
import useCameraList from "@/features/pose/hooks/useCameraList";
import useD435iStream from "@/features/pose/hooks/useD435iStream";
import useFoundationPosePose from "@/features/pose/hooks/useFoundationPosePose";
import useCanvasRecorder from "./hooks/useCanvasRecorder";
import {
  Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Field, FieldGroup, FieldLabel, FieldLegend, FieldSet } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

// readStoredPower()/postCameraPower() — ĐÃ BỎ cùng nút bật/tắt camera, xem
// docstring đầu file. Camera giờ coi như luôn bật (power = true cố định).

// ─────────────────────────────────────────────────────────────── pose overlay
// Vẽ trục toạ độ FoundationPose (camera_T_object) LÊN TRÊN canvas thay vì xin
// một stream overlay riêng từ service — position_m/quaternion_xyzw là hệ
// OPTICAL của camera (+X phải, +Y xuống, +Z tới trước, xem docstring
// backend/drivers/foundationpose_dds.py + FoundationPoseObject3D.jsx), ĐÚNG
// hệ quy chiếu pinhole projection cần (không phải đổi trục như bản vẽ 3D
// world). fx/fy/cx/cy tới từ metadata frame (RGB/Depth cùng nguồn
// camera_info, xem aligned_rgbd_subscriber.py).
const AXIS_LEN_M = 0.06;
const AXES = [
  { dir: [AXIS_LEN_M, 0, 0], color: "#ef4444" }, // X — đỏ
  { dir: [0, AXIS_LEN_M, 0], color: "#22c55e" }, // Y — lục
  { dir: [0, 0, AXIS_LEN_M], color: "#3b82f6" }, // Z — lam
];

// Xoay vector v bởi quaternion (qx,qy,qz,qw): v' = v + 2w(q×v) + 2(q×(q×v)).
function rotateByQuat([qx, qy, qz, qw], [x, y, z]) {
  const cx1 = qy * z - qz * y, cy1 = qz * x - qx * z, cz1 = qx * y - qy * x;
  const cx2 = qy * cz1 - qz * cy1, cy2 = qz * cx1 - qx * cz1, cz2 = qx * cy1 - qy * cx1;
  return [x + 2 * qw * cx1 + 2 * cx2, y + 2 * qw * cy1 + 2 * cy2, z + 2 * qw * cz1 + 2 * cz2];
}

// q1 ⊗ q2 (Hamilton, khớp quy ước THREE.Quaternion.multiply: a.multiply(b) = a*b).
function quatMultiply([x1, y1, z1, w1], [x2, y2, z2, w2]) {
  return [
    w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
    w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
    w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
    w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
  ];
}

// -90° quanh trục Z CỦA VẬT THỂ (mesh-local, TRƯỚC pose.quaternion_xyzw) —
// CÙNG hiệu chỉnh với _objZCorrectionQuat ở foundationPoseWorld.js (dùng
// chung cho scene 3D + IK), để khung RGB 2D này và scene 3D luôn khớp nhau.
// 2026-08-29: bỏ correction này đi làm box quay lệch 90° trở lại trên
// camera thật — khôi phục lại -90° (giá trị đã xác nhận đúng sống trước đó).
const OBJECT_Z_CORRECTION_QUAT = [0, 0, -Math.SQRT1_2, Math.SQRT1_2];

function project([x, y, z], fx, fy, cx, cy) {
  if (z <= 0.02) return null; // tại/sau tâm camera — không chiếu được
  return [fx * (x / z) + cx, fy * (y / z) + cy];
}

// 8 đỉnh hộp (hệ LOCAL vật thể, tâm ở gốc) theo (±sx/2, ±sy/2, ±sz/2) — cùng
// quy ước kích thước "X/Y/Z đầy đủ" như "Kích thước hộp" ở ArmIkPage.jsx.
function boxCorners([sx, sy, sz]) {
  const hx = sx / 2, hy = sy / 2, hz = sz / 2;
  const corners = [];
  for (const zs of [-1, 1]) {
    for (const ys of [-1, 1]) {
      for (const xs of [-1, 1]) corners.push([xs * hx, ys * hy, zs * hz]);
    }
  }
  return corners;
}

// 12 cạnh nối các đỉnh liền kề (khác đúng 1 trục) — thứ tự đỉnh khớp 3 vòng
// lặp zs/ys/xs ở boxCorners(): index = zs*4 + ys*2 + xs (0/1 hoá từ -1/1).
const BOX_EDGES = [
  [0, 1], [1, 3], [3, 2], [2, 0], // mặt đáy (z=-1)
  [4, 5], [5, 7], [7, 6], [6, 4], // mặt trên (z=+1)
  [0, 4], [1, 5], [2, 6], [3, 7], // 4 cạnh đứng
];

function drawPoseOverlay(ctx, pose, frame, boxSize) {
  if (!pose?.running) return;

  // Vùng YOLO/YOLOE THẬT detect được — CHUẨN HOÁ 0-1 theo kích thước ảnh RGB,
  // xem docstring get_pose() ở backend/drivers/foundationpose_dds.py, tính ở
  // unitreeg1_ws/scripts/foundationpose_dds.py's mask_contour_norm()/
  // mask_bbox_norm() — KHÁC khung hộp theo pose vẽ dưới đây (đó là ước lượng
  // theo boxSize người dùng nhập + pose 6D, khung này là VÙNG ẢNH YOLO thật
  // sự nhận diện, hình dạng segmentation thật — ưu tiên vẽ contour (đường
  // viền thật), chỉ dùng bbox (hộp chữ nhật) làm dự phòng nếu contour rỗng.
  // Vẽ vector trực tiếp bằng toạ độ (không đè ảnh JPEG khác lên) — nhân theo
  // canvas.width/height vì canvas luôn đúng bằng kích thước ảnh RGB thật
  // (xem PoseOverlayImage's draw()).
  const contour = pose.yolo_contour_norm;
  const w = ctx.canvas.width, h = ctx.canvas.height;
  if (Array.isArray(contour) && contour.length >= 3) {
    ctx.strokeStyle = "#3b82f6"; // blue-500 — khác màu khung hộp (amber) bên dưới
    ctx.lineWidth = 2;
    ctx.beginPath();
    contour.forEach(([x, y], i) => {
      if (i === 0) ctx.moveTo(x * w, y * h);
      else ctx.lineTo(x * w, y * h);
    });
    ctx.closePath();
    ctx.stroke();
  } else {
    const bbox = pose.yolo_bbox_norm;
    if (Array.isArray(bbox) && bbox.length === 4) {
      const [x0, y0, x1, y1] = bbox;
      ctx.strokeStyle = "#3b82f6";
      ctx.lineWidth = 2;
      ctx.strokeRect(x0 * w, y0 * h, (x1 - x0) * w, (y1 - y0) * h);
    }
  }

  if (!pose.position_m || !pose.quaternion_xyzw) return;
  const { fx, fy, cx, cy } = frame || {};
  if (!fx || !fy || cx == null || cy == null) return;

  const objQuat = quatMultiply(pose.quaternion_xyzw, OBJECT_Z_CORRECTION_QUAT);
  const toWorld = (local) => {
    const rotated = rotateByQuat(objQuat, local);
    return [0, 1, 2].map((i) => rotated[i] + pose.position_m[i]);
  };

  // Khung hộp (wireframe, kích thước chỉnh ở panel "Kích thước") — vẽ TRƯỚC,
  // 3 trục toạ độ đè lên trên cho dễ phân biệt hướng.
  if (boxSize?.every((v) => Number.isFinite(v) && v > 0)) {
    const corners2d = boxCorners(boxSize).map((c) => project(toWorld(c), fx, fy, cx, cy));
    ctx.strokeStyle = "rgba(253, 230, 138, 0.9)"; // amber-200, khớp màu edgesGeometry ở FoundationPoseObject3D.jsx
    ctx.lineWidth = 1.5;
    for (const [a, b] of BOX_EDGES) {
      const pa = corners2d[a], pb = corners2d[b];
      if (!pa || !pb) continue;
      ctx.beginPath();
      ctx.moveTo(pa[0], pa[1]);
      ctx.lineTo(pb[0], pb[1]);
      ctx.stroke();
    }
  }

  const origin = project(pose.position_m, fx, fy, cx, cy);
  if (!origin) return;
  ctx.lineWidth = 2;
  for (const { dir, color } of AXES) {
    const tip = project(toWorld(dir), fx, fy, cx, cy);
    if (!tip) continue;
    ctx.strokeStyle = color;
    ctx.beginPath();
    ctx.moveTo(origin[0], origin[1]);
    ctx.lineTo(tip[0], tip[1]);
    ctx.stroke();
  }
  ctx.fillStyle = "#fde68a";
  ctx.beginPath();
  ctx.arc(origin[0], origin[1], 3, 0, Math.PI * 2);
  ctx.fill();
}

function formatElapsed(totalSeconds) {
  const m = Math.floor(totalSeconds / 60);
  const s = totalSeconds % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

/**
 * PoseOverlayImage — kéo từng JPEG MỚI NHẤT rồi vẽ thẳng lên canvas.
 *
 * Không dùng <img src=".../mjpeg">: multipart MJPEG là push stream, nên khi
 * browser/network chậm các frame cũ nằm lại trong TCP/decode buffer và hình
 * có thể trễ nhiều giây. Vòng fetch tuần tự bên dưới luôn chỉ có MỘT request
 * đang chạy; xử lý chậm thì tự bỏ qua các frame trung gian ở cache backend,
 * tuyệt đối không tạo hàng đợi frame phía client.
 *
 * pose/frame/boxSize đọc qua ref để thay đổi overlay không làm khởi động lại
 * vòng fetch. JPEG được decode bằng createImageBitmap rồi close ngay sau khi
 * vẽ, tránh giữ bitmap cũ trong bộ nhớ. Canvas vẫn là nguồn cho chức năng quay.
 */
const LATEST_FRAME_FPS = 15;
const LATEST_FRAME_INTERVAL_MS = 1000 / LATEST_FRAME_FPS;
const FRAME_RETRY_MS = 250;

async function decodeJpegBlob(blob) {
  if (typeof createImageBitmap === "function") return createImageBitmap(blob);
  return new Promise((resolve, reject) => {
    const objectUrl = URL.createObjectURL(blob);
    const image = new Image();
    image.onload = () => {
      URL.revokeObjectURL(objectUrl);
      resolve(image);
    };
    image.onerror = () => {
      URL.revokeObjectURL(objectUrl);
      reject(new Error("Không decode được JPEG camera"));
    };
    image.src = objectUrl;
  });
}

function PoseOverlayImage({
  frameUrl, enabled = true, pose, frame, boxSize, className,
  wrapperClassName = "relative inline-block", onClick, recordLabel,
}) {
  const canvasRef = useRef(null);
  const poseRef = useRef(pose);
  const frameRef = useRef(frame);
  const boxSizeRef = useRef(boxSize);
  const { recording, elapsedS, start, stop } = useCanvasRecorder(canvasRef, recordLabel || "camera");

  useEffect(() => { poseRef.current = pose; }, [pose]);
  useEffect(() => { frameRef.current = frame; }, [frame]);
  useEffect(() => { boxSizeRef.current = boxSize; }, [boxSize]);

  useEffect(() => {
    if (!enabled || !frameUrl) return undefined;
    let cancelled = false;
    let controller = null;
    let lastFrameId = null;

    const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
    const run = async () => {
      while (!cancelled) {
        const startedAt = performance.now();
        controller = new AbortController();
        try {
          const response = await fetch(frameUrl, {
            cache: "no-store",
            signal: controller.signal,
          });
          if (response.status === 204) {
            await sleep(FRAME_RETRY_MS);
            continue;
          }
          if (!response.ok) throw new Error(`HTTP ${response.status}`);

          const frameId = response.headers.get("X-Frame-Id");
          const blob = await response.blob();
          if (cancelled) break;
          if (frameId && frameId === lastFrameId) {
            const delay = LATEST_FRAME_INTERVAL_MS - (performance.now() - startedAt);
            if (delay > 0) await sleep(delay);
            continue;
          }

          const image = await decodeJpegBlob(blob);
          if (cancelled) {
            image.close?.();
            break;
          }
          const canvas = canvasRef.current;
          const width = image.width || image.naturalWidth;
          const height = image.height || image.naturalHeight;
          if (canvas && width && height) {
            if (canvas.width !== width) canvas.width = width;
            if (canvas.height !== height) canvas.height = height;
            const ctx = canvas.getContext("2d");
            ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
            drawPoseOverlay(ctx, poseRef.current, frameRef.current, boxSizeRef.current);
            lastFrameId = frameId;
          }
          image.close?.();
        } catch (error) {
          if (!cancelled && error?.name !== "AbortError") await sleep(FRAME_RETRY_MS);
          continue;
        }

        const delay = LATEST_FRAME_INTERVAL_MS - (performance.now() - startedAt);
        if (delay > 0) await sleep(delay);
      }
    };
    run();

    return () => {
      cancelled = true;
      controller?.abort();
    };
  }, [enabled, frameUrl]);

  return (
    <div className={wrapperClassName} onClick={onClick}>
      <canvas ref={canvasRef} className={className} />
      {recordLabel && (
        <Tooltip>
          <TooltipTrigger asChild>
            <button type="button"
              onClick={(e) => { e.stopPropagation(); recording ? stop() : start(); }}
              aria-label={recording ? "Dừng quay và tải video .webm xuống máy" : "Quay video — lưu file .webm xuống máy đang xem trang"}
              className={cn(
                "absolute left-1 top-1 flex items-center gap-1 rounded-sm px-1.5 py-0.5",
                "text-[11px] font-medium text-white transition-colors",
                recording ? "bg-destructive/85 hover:bg-destructive" : "bg-black/55 hover:bg-black/70",
              )}>
              {recording ? <><Square className="size-3 fill-current" />{formatElapsed(elapsedS)}</>
                : <><Circle className="size-3 fill-destructive text-destructive" />Quay</>}
            </button>
          </TooltipTrigger>
          <TooltipContent className="text-[11px] leading-snug">
            {recording ? "Dừng quay và tải video .webm xuống máy" : "Quay video — lưu file .webm xuống máy đang xem trang"}
          </TooltipContent>
        </Tooltip>
      )}
    </div>
  );
}

function CameraFeed({
  label, frameUrl, streamEnabled = true, frame, pose, boxSize,
  loading, error, power, isDepth, onFullscreen, recordLabel,
}) {
  return (
    <div className="min-w-0 space-y-1">
      <span className="block truncate text-xs font-medium text-muted-foreground">{label}</span>
      <Tooltip>
        <TooltipTrigger asChild>
          <div
            className={cn(
              "group relative block aspect-video w-full max-w-full overflow-hidden rounded-md bg-black/90",
              power && "cursor-zoom-in",
            )}
            onClick={() => power && onFullscreen()}
            role="button"
            tabIndex={0}
            aria-label={power ? "Xem camera toàn màn hình" : "Camera đang tắt"}
          >
        {power ? (
          <>
            {/* Không scale — hiện đúng kích thước gốc của stream (chỉ co lại
                bằng max-w-full nếu panel hẹp hơn, không phóng to). */}
              <PoseOverlayImage
              frameUrl={frameUrl} enabled={streamEnabled} pose={pose} frame={frame} boxSize={boxSize}
              className="block h-full w-full max-w-full object-contain" recordLabel={recordLabel}
              wrapperClassName="relative block h-full w-full"
            />
            {loading && !frame && (
              <div className="absolute inset-0 flex min-h-[80px] items-center justify-center text-xs text-muted-foreground">
                {error || "Đang tải…"}
              </div>
            )}
            <Maximize2 className="absolute right-1 top-1 size-3.5 text-white/70 opacity-0 transition-opacity group-hover:opacity-100" />
            {frame && (
              <div className="absolute bottom-1 right-1 rounded bg-black/55 px-1 py-0.5 font-mono text-[10px] text-white/90">
                {frame.width}×{frame.height}
              </div>
            )}
          </>
        ) : (
          <div className="flex h-full min-h-[80px] w-full items-center justify-center text-muted-foreground">
            <Power className="size-4 opacity-60" />
          </div>
        )}
          </div>
        </TooltipTrigger>
        <TooltipContent className="text-[11px] leading-snug">
          {power ? "Bấm để xem toàn màn hình" : "Camera đang tắt"}
        </TooltipContent>
      </Tooltip>
      {frame && (
        <div className="grid grid-cols-2 gap-x-2 gap-y-0.5 text-[11px]">
          <span className="text-muted-foreground">FPS</span>
          <span className="font-mono tabular-nums text-right">{fmt(frame.fps, 1)}</span>
          {isDepth && (
            <>
              <span className="text-muted-foreground">Tâm</span>
              <span className="font-mono tabular-nums text-right">
                {fmt(frame.center_depth_m, 2)} m
              </span>
            </>
          )}
        </div>
      )}
      {error && !frame && (
        <p className="text-[11px] font-medium text-warning">{error}</p>
      )}
    </div>
  );
}

export default function CameraPanel() {
  const [cameraId, setCameraId] = useState(DEFAULT_POSE_CAMERA_ID);
  // power: cố định true — nút bật/tắt đã bỏ, xem docstring đầu file.
  const power = true;
  const [fullscreen, setFullscreen] = useState(null); // null | "color" | "depth"

  const { cameras, loading: camerasLoading } = useCameraList(power);
  // Ảnh đi qua endpoint latest-frame (dưới); hook này chỉ poll metadata
  // (fps/dims/khoảng cách) ~2Hz.
  const color = useD435iStream("color", power, cameraId, { metaOnly: true, pollMs: 500 });
  const depth = useD435iStream("depth", power, null, { metaOnly: true, pollMs: 500 });
  // touch()-lười subscriber FoundationPose ở camera_process.py (xem
  // drivers/foundationpose_dds.py's IDLE_STOP_S) — chỉ poll khi panel này
  // đang mount, tự ngắt bên backend sau vài giây rời trang.
  const [pose, refetchPose] = useFoundationPosePose(power);
  // command đang chạy ("start" | "reset" | null) — dùng chung 1 chỗ hiện kết
  // quả cho nút Reset (gộp Start/Reset, xem handleFpResetOrStart) bên dưới.
  const [fpBusyCommand, setFpBusyCommand] = useState(null);
  const [fpMsg, setFpMsg] = useState(null); // {ok, text} | null — tự ẩn sau vài giây

  // Kích thước hộp — DÙNG CHUNG với "Kích thước hộp" ở ArmIkPage.jsx, xem
  // @/core/robot/boxTargetSize.js.
  const [boxSizeInputs, updateBoxSize] = useSharedBoxTargetSizeInputs();
  // meshLocalSize(): hệ trục ArmIkPage (X/Y/Z ô nhập bên dưới) KHÁC hệ trục
  // local của mesh CAD FoundationPose track pose theo (lệch 90° quanh Z, xem
  // docstring hàm) — phải đổi trục trước khi vẽ, nếu không box hiện lệch
  // hướng so với thùng thật.
  const boxSize = useMemo(() => meshLocalSize(boxSizeInputs.map(Number)), [boxSizeInputs]);

  const handleFpCommand = useCallback(async (command, successText) => {
    setFpBusyCommand(command);
    setFpMsg(null);
    try {
      const r = await fetch(`${resolveApiBase()}/api/perception/foundationpose/${command}`, { method: "POST" });
      const json = await r.json();
      setFpMsg(json.ok ? { ok: true, text: successText } : { ok: false, text: json.error || `HTTP ${r.status}` });
      // Đo trực tiếp qua curl: service hội tụ running=true trong <1s sau
      // "start" — không cần reload trang để thấy, CHỈ cần không chờ hết nhịp
      // poll 300ms hiện tại (đang ở giữa nhịp là mất gần 300ms "chết"). Bắn
      // lại vài lần trong ~2s đầu để bắt kịp transition càng sớm càng tốt.
      if (json.ok) {
        refetchPose();
        [400, 900, 1800].forEach((ms) => setTimeout(refetchPose, ms));
      }
    } catch (e) {
      setFpMsg({ ok: false, text: String(e?.message || e) });
    } finally {
      setFpBusyCommand(null);
    }
  }, [refetchPose]);

  // Gộp Start + Reset thành 1 nút — 2 lệnh có điều kiện chấp nhận KHÁC nhau ở
  // service (reset_pose() raise "no active tracking session to reset" nếu
  // chưa có session; start_tracking() thì AN TOÀN gọi lại lúc đã tracking,
  // chỉ tự no-op, KHÔNG ép đăng ký lại — xem unitreeg1_ws/scripts/
  // foundationpose_service.py), nên không thể chỉ luôn gửi "start". Dùng
  // pose.running (đã có sẵn từ poll) làm tín hiệu: đang track thật (có pose
  // hợp lệ) → "reset" (đăng ký lại, vd thùng vừa đổi/di chuyển); chưa/không
  // track → "start" (an toàn dù service đang ở trạng thái nào).
  const handleFpResetOrStart = useCallback(() => {
    if (pose?.running) handleFpCommand("reset", "Đã gửi lệnh đăng ký lại");
    else handleFpCommand("start", "Đã gửi lệnh bắt đầu track");
  }, [pose?.running, handleFpCommand]);

  useEffect(() => {
    if (!fpMsg) return undefined;
    const t = setTimeout(() => setFpMsg(null), 3000);
    return () => clearTimeout(t);
  }, [fpMsg]);

  // Backend state là nguồn sự thật duy nhất cho camera đang chọn — nạp lúc
  // mount rồi realtime qua stateService.on("camera") (đồng bộ với
  // D435iDepthHud ở trang Pose, mọi tab/trang).
  useEffect(() => {
    let alive = true;
    let unsubscribe = null;
    import("@/core/state/stateService").then(({ stateService }) => {
      stateService.init().then((state) => {
        if (!alive) return;
        if (state?.camera?.activeId) setCameraId(state.camera.activeId);
        unsubscribe = stateService.on("camera", (camera) => {
          if (!alive || !camera?.activeId) return;
          setCameraId(camera.activeId);
        });
      }).catch(() => {});
    }).catch(() => {});
    return () => {
      alive = false;
      if (unsubscribe) unsubscribe();
    };
  }, []);

  useEffect(() => {
    if (!cameras.length) return;
    const known = cameras.some((c) => c.id === cameraId);
    if (!known) {
      const fallback = cameras.find((c) => c.id === DEFAULT_POSE_CAMERA_ID)?.id || cameras[0].id;
      setCameraId(fallback);
    }
  }, [cameras, cameraId]);

  useEffect(() => {
    if (!fullscreen) return undefined;
    const onKey = (e) => e.key === "Escape" && setFullscreen(null);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [fullscreen]);

  const handleCameraChange = useCallback(async (nextId) => {
    setCameraId(nextId);
    try {
      await fetch(`${resolveApiBase()}/api/sensors/cameras/active`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ camera_id: nextId }),
      });
    } catch { /* stream hook vẫn gửi ?camera= */ }
    import("@/core/state/stateService").then(({ stateService }) => {
      stateService.save({ camera: { activeId: nextId } }).catch(() => {});
    }).catch(() => {});
  }, []);

  const colorFrameUrl = `${resolveApiBase()}/api/sensors/d435i/color/frame.jpg`
    + (cameraId ? `?camera=${encodeURIComponent(cameraId)}` : "");
  const depthFrameUrl = `${resolveApiBase()}/api/sensors/d435i/depth/frame.jpg`;
  const fsFrameUrl = fullscreen === "color"
    ? colorFrameUrl
    : fullscreen === "depth" ? depthFrameUrl : null;
  const fsFrame = fullscreen === "color" ? color.frame : fullscreen === "depth" ? depth.frame : null;

  return (
    <div className="flex h-full min-w-0 flex-col gap-3 p-3">
      {/* 2 hàng riêng (thay vì 1 hàng justify-between) — nhãn camera dài
          ("D435i Head (realsense_rgbd_service)") + nút Reset chung 1 hàng bị
          bóp/tràn ở panel hẹp (sidebar). Hàng nhãn tự truncate (min-w-0 +
          truncate); hàng nút tự xuống dòng (flex-wrap) nếu vẫn không đủ chỗ. */}
      <div className="min-w-0">
        {cameras.length > 1 ? (
          <Select value={cameraId} disabled={camerasLoading} onValueChange={handleCameraChange}>
            <SelectTrigger size="sm" className="h-7 w-full text-xs">
              <SelectValue placeholder="Chọn camera" />
            </SelectTrigger>
            <SelectContent position="popper">
              <SelectGroup>
                {cameras.map((cam) => (
                  <SelectItem key={cam.id} value={cam.id} className="text-xs">
                    {cam.label}{cam.device_path ? ` (${cam.device_path})` : ""}
                  </SelectItem>
                ))}
              </SelectGroup>
            </SelectContent>
          </Select>
        ) : (
          <Tooltip>
            <TooltipTrigger asChild>
              <span
                tabIndex={0}
                className="block truncate text-xs text-muted-foreground outline-none"
                title={color.frame?.camera_label || "Camera"}
              >
                {color.frame?.camera_label || "Camera"}
              </span>
            </TooltipTrigger>
            <TooltipContent className="max-w-72 text-[11px] leading-snug">
              {color.frame?.camera_label || "Camera"}
            </TooltipContent>
          </Tooltip>
        )}
      </div>
      {/* Nút bật/tắt camera — ĐÃ BỎ, xem docstring đầu file. */}
      <div className="flex flex-wrap items-center gap-2">
        <Tooltip>
          <TooltipTrigger asChild>
            <span tabIndex={0}>
              <button type="button" onClick={handleFpResetOrStart}
                disabled={fpBusyCommand != null}
                aria-label={pose?.running ? "Đăng ký lại vật thể FoundationPose đang bám" : "Bắt đầu FoundationPose track vật thể"}
                className="flex shrink-0 items-center gap-1 rounded-sm bg-muted/50 px-2 py-1 text-xs text-muted-foreground transition-colors hover:bg-foreground/10 hover:text-foreground disabled:opacity-50">
                <RotateCcw className={cn("size-3.5", fpBusyCommand != null && "animate-spin")} />
                {pose?.running ? "Reset" : "Start"}
              </button>
            </span>
          </TooltipTrigger>
          <TooltipContent className="max-w-72 text-[11px] leading-snug">
            {pose?.running
              ? "Đăng ký lại vật thể FoundationPose đang bám (reset pose)"
              : "Bắt đầu FoundationPose track vật thể (model cold sẽ tự load trước)"}
          </TooltipContent>
        </Tooltip>
      </div>
      {fpMsg && (
        <p className={cn(
          "text-[11px] font-medium",
          fpMsg.ok ? "text-success" : "text-warning",
        )}>
          {fpMsg.text}
        </p>
      )}

      {/* Toạ độ FoundationPose THÔ, hệ camera OPTICAL (+X phải, +Y xuống, +Z
          tới trước — xem docstring backend/drivers/foundationpose_dds.py) —
          CHƯA qua phép đổi trục/ghép world mà resolveFoundationPoseWorld()
          làm (xem @/features/pose/scene/lib/foundationPoseWorld.js — dùng
          chung cho cả thùng vẽ trên scene 3D và "Giải IK theo thùng detect"
          ở panel Khớp tay). Hiện ở đây để đối chiếu/debug: nếu thùng vẽ
          trên scene hoặc điểm gắp IK có vẻ sai, so với số thô này (cùng 1
          endpoint /api/perception/foundationpose/pose) để biết lỗi nằm ở
          bước đổi trục/FK hay ở chính pose service trả về. */}
      <FieldSet>
        <FieldLegend variant="label">Toạ độ FoundationPose (hệ camera)</FieldLegend>
        {pose?.running && pose.position_m ? (
          <FieldGroup className="grid min-w-0 grid-cols-1 gap-2 sm:grid-cols-3">
            {["X", "Y", "Z"].map((label, index) => (
              <Field key={label} className="min-w-0">
                <FieldLabel className="text-[11px]">
                  {label} <span className="text-muted-foreground">(m)</span>
                </FieldLabel>
                <div className="flex h-7 items-center rounded-md border border-input bg-muted/30 px-2 font-mono text-xs tabular-nums">
                  {fmt(pose.position_m[index], 3)}
                </div>
              </Field>
            ))}
          </FieldGroup>
        ) : (
          <p className="text-[11px] text-muted-foreground">Chưa track được vật thể nào (running=false).</p>
        )}
        {/* Trạng thái YOLO/YOLOE — hiện KỂ CẢ khi FoundationPose không track
            (running=false): nguồn là status json của worker qua _yolo_fields()
            (backend/drivers/foundationpose_dds.py's get_pose()), để người dùng
            CHECK được "camera có thấy thùng không" độc lập với việc track tốt
            hay mất. yolo_detected=false + miss tăng = thùng ra khỏi khung hình
            hoặc YOLO không nhận diện — khác hẳn "worker chết". */}
        {pose?.worker_alive && (
          <p className="text-[11px] text-muted-foreground">
            {pose.yolo_detected ? (
              <>YOLO: <span className="font-medium text-success">thấy thùng</span>
                {pose.yolo_confidence != null && ` · tin cậy ${Math.round(pose.yolo_confidence * 100)}%`}
              </>
            ) : (
              <>YOLO: <span className="font-medium text-destructive">KHÔNG thấy thùng</span></>
            )}
            {pose.tracking_state ? ` · FP: ${pose.tracking_state}` : ""}
            {pose.yolo_age_ms != null && ` · lần cuối ${(pose.yolo_age_ms / 1000).toFixed(1)}s trước`}
            {(pose.yolo_miss_count ?? 0) > 0 && ` · miss ×${pose.yolo_miss_count}`}
            {/* Watchdog auto-reset ở backend (drivers/foundationpose_dds.py):
                YOLO lệch pose quá 12% bề rộng ảnh trong ~1.8s → tự gửi reset
                (đăng ký lại) — đúng việc nút Reset làm, nhưng không cần bấm. */}
            {pose.auto_reset_count > 0 && (
              <> · tự reset ×{pose.auto_reset_count}
                {pose.auto_reset_divergence != null
                  ? ` (lệch ${Math.round(pose.auto_reset_divergence * 100)}%)`
                  : ""}
              </>
            )}
          </p>
        )}
      </FieldSet>

      {/* Kích thước hộp đang track — vẽ khung wireframe (cùng màu edgesGeometry
          bên scene 3D) đè lên RGB/Depth theo đúng kích thước này, style giống
          "Tâm thùng"/"Kích thước hộp" ở ArmIkPage.jsx. */}
      <FieldSet>
        <FieldLegend variant="label">Kích thước</FieldLegend>
        <FieldGroup className="grid min-w-0 grid-cols-1 gap-2 sm:grid-cols-3">
          {["X", "Y", "Z"].map((label, index) => (
            <Field key={label} className="min-w-0">
              <FieldLabel htmlFor={`fp-box-size-${label.toLowerCase()}`} className="text-[11px]">
                {label} <span className="text-muted-foreground">(m)</span>
              </FieldLabel>
              <Input
                id={`fp-box-size-${label.toLowerCase()}`}
                type="number"
                step="0.01"
                min="0.01"
                className="h-7 text-xs"
                value={boxSizeInputs[index]}
                onChange={(e) => updateBoxSize(index, e.target.value)}
              />
            </Field>
          ))}
        </FieldGroup>
      </FieldSet>

      <CameraFeed
        label="RGB"
        frameUrl={colorFrameUrl}
        streamEnabled={fullscreen !== "color"}
        frame={color.frame}
        pose={pose}
        boxSize={boxSize}
        loading={color.loading}
        error={color.error}
        power={power}
        onFullscreen={() => setFullscreen("color")}
        recordLabel="rgb"
      />
      <CameraFeed
        label="Depth"
        frameUrl={depthFrameUrl}
        streamEnabled={fullscreen !== "depth"}
        frame={depth.frame}
        pose={pose}
        boxSize={boxSize}
        loading={depth.loading}
        error={depth.error}
        power={power}
        isDepth
        onFullscreen={() => setFullscreen("depth")}
        recordLabel="depth"
      />

      {fullscreen && (
        <div
          className="pointer-events-auto fixed inset-0 z-50 flex items-center justify-center bg-black/90 p-6"
          onClick={() => setFullscreen(null)}
          role="button"
          tabIndex={0}
        >
          <PoseOverlayImage
            frameUrl={fsFrameUrl}
            pose={pose}
            frame={fsFrame}
            boxSize={boxSize}
            wrapperClassName="relative h-full w-full"
            className="h-full w-full object-contain"
            onClick={(e) => e.stopPropagation()}
            recordLabel={fullscreen}
          />
          <Tooltip>
            <TooltipTrigger asChild>
              <button type="button" onClick={() => setFullscreen(null)} aria-label="Đóng toàn màn hình"
                className="absolute right-4 top-4 flex items-center gap-1 rounded-sm bg-white/10 px-3 py-1 text-sm text-white hover:bg-white/20">
                <X className="size-4" /> Đóng
              </button>
            </TooltipTrigger>
            <TooltipContent className="text-[11px] leading-snug">Đóng toàn màn hình</TooltipContent>
          </Tooltip>
        </div>
      )}
    </div>
  );
}
