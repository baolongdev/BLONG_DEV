"use client";

/** Nav2 costmap, plan, robot pose and click-to-goal canvas. */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Crosshair, Maximize2, LocateFixed, Minus, Plus, Power, RefreshCw, Send, Square, TriangleAlert, X } from "lucide-react";
import { notify as toast } from "@/lib/notify";
import { useI18n } from "@/core/i18n";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { apiErrorMessage } from "@/lib/apiError";
import { fetchWithTimeout } from "@/lib/fetchWithTimeout";
import { cn } from "@/lib/utils";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { Button } from "@/components/ui/button";
import { useNav2State } from "./useNav2State";
import { canRun, notReadyReason } from "./Nav2ControllerPanel";
import { useSequentialPoll } from "@/lib/useSequentialPoll";

// Costmaps are heavier to decode, so they poll slower than plan and pose data.
const POLL_MS = 1500;
const PLAN_POLL_MS = 400;
const POSE_POLL_MS = 150;
const GOAL_SEND_TIMEOUT_MS = 10000;

const MIN_SCALE = 4;
const MAX_SCALE = 240;
const CLICK_SLOP_PX = 4; // cùng ngưỡng bấm-vs-kéo với Map2D.jsx

// Neutral map, yellow navigation data, blue robot and red target.
const NAV2_COLORS = {
  bg: "#080b11",
  robot: "#38bdf8",
  plan: "#facc15",
  planGlow: "rgba(250,204,21,0.18)",
  planNode: "rgba(253,224,71,0.9)",
  pending: "#ef4444",
  pendingPreview: "rgba(239,68,68,0.55)",
  scaleBar: "rgba(226,232,240,0.45)",
  text: "rgba(226,232,240,0.65)",
};

function drawHeadingArrow(ctx, cx, cy, yaw, length, color, dash) {
  const dx = Math.cos(yaw) * length;
  const dy = -Math.sin(yaw) * length; // canvas y hướng xuống, xem Map2D.jsx
  ctx.setLineDash(dash || []);
  ctx.strokeStyle = color;
  ctx.lineWidth = 2.5;
  ctx.beginPath();
  ctx.moveTo(cx, cy);
  ctx.lineTo(cx + dx, cy + dy);
  ctx.stroke();
  const angle = Math.atan2(dy, dx);
  ctx.beginPath();
  ctx.moveTo(cx + dx, cy + dy);
  ctx.lineTo(cx + dx - 8 * Math.cos(angle - 0.45), cy + dy - 8 * Math.sin(angle - 0.45));
  ctx.moveTo(cx + dx, cy + dy);
  ctx.lineTo(cx + dx - 8 * Math.cos(angle + 0.45), cy + dy - 8 * Math.sin(angle + 0.45));
  ctx.stroke();
  ctx.setLineDash([]);
}

// Nav2 costmap values: 255 unknown, 0 free, 253 inscribed, 254 lethal.
export function costToRgba(c) {
  if (c === 255) return [0, 0, 0, 0]; // unknown: trong suốt
  if (c === 0) return [0, 0, 0, 0]; // free: để lộ nền
  if (c === 254) return [150, 150, 156, 240]; // lethal — xám sáng rõ trên nền tối
  if (c === 253) return [110, 110, 116, 200]; // inscribed — xám trung
  // Ramp vùng chi phí thấp→cao: xám mờ → vàng (vùng nguy hiểm tiến gần = vàng).
  const t = c / 252;
  return [Math.round(90 + t * 150), Math.round(90 + t * 114), Math.round(95 - t * 75),
    Math.round(30 + t * 170)];
}

// Dựng ImageData một lần rồi drawImage — KHÔNG fillRect từng ô (bản đồ thật
// cỡ vài chục nghìn ô), cùng lý do Map2D.jsx's costmapImg.
export function buildCostmapImage(map) {
  if (!map || map.ok === false) return null;
  const { size_x: width, size_y: height, data } = map;
  if (!width || !height || !data) return null;
  let bytes;
  try {
    const bin = atob(data);
    bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  } catch {
    return null; // base64 hỏng — không crash, chỉ không vẽ costmap
  }
  if (bytes.length < width * height) return null;

  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const g = canvas.getContext("2d");
  const img = g.createImageData(width, height);
  const px = img.data;

  for (let i = 0; i < width * height; i++) {
    const sx = i % width;
    // Lật dọc: data hàng 0 = y_cell 0 (đáy grid theo quy ước ROS), canvas
    // hàng 0 phải là hàng TRÊN CÙNG (y_cell lớn nhất) — cùng lý do Map2D.jsx
    // lật khi dựng floor/costmapImg.
    const sy = height - 1 - Math.floor(i / width);
    const o = (sy * width + sx) * 4;
    // Cost values come from decoded bytes, not characters in the base64 text.
    const [r, gCh, b, a] = costToRgba(bytes[i]);
    px[o] = r; px[o + 1] = gCh; px[o + 2] = b; px[o + 3] = a;
  }
  g.putImageData(img, 0, 0);
  return canvas;
}

export default function Nav2Map2D({
  className = "", scriptPickMode = false, onScriptPick = null,
  scriptRouteMode = false, onScriptRoutePick = null, scriptRoute = [],
  scriptHoverPoint = null, alignmentGoal = null,
}) {
  const { t } = useI18n();
  const canvasRef = useRef(null);
  const wrapRef = useRef(null);
  const animRef = useRef(null);
  const sizeRef = useRef({ w: 0, h: 0 });
  const dragRef = useRef({ dragging: false, moved: false, startX: 0, startY: 0, startCx: 0, startCy: 0 });

  const [view, setView] = useState({ cx: 0, cy: 0, scale: 34 });
  const [follow, setFollow] = useState(false);
  const didCenterRef = useRef(false);

  const [mapData, setMapData] = useState(null); // {ok:false,error} hoặc payload thật
  const mapVersionRef = useRef(null);
  const [planData, setPlanData] = useState(null);
  const [poseData, setPoseData] = useState(null);

  const [pickMode, setPickMode] = useState(false);
  const [previewHeading, setPreviewHeading] = useState(null);
  // Đích ĐANG CHỜ xác nhận — bấm/rê CHỈ đặt cái này, KHÔNG gửi API. Phải bấm
  // nút "Đi" (spec §7.2: một lần xác nhận = một lần gửi) mới POST thật.
  const [pendingGoal, setPendingGoal] = useState(null); // {x,y,yaw}
  const [sending, setSending] = useState(false);
  // The ref closes the same-tick double-submit window before React rerenders.
  const sendingRef = useRef(false);

  const { state: nav2State } = useNav2State();
  const map = mapData && mapData.ok !== false ? mapData : null;

  // Nền tự động thử "Xoá chốt dừng" mỗi ~3s khi bridge_state=stop_latched ở
  // FSM 500 (backend's _poll_once()) — không ai bấm gì, nên nếu robot bị
  // PrepareLocomotion từ chối (chưa thật sự ở Locomotion — đang mềm/nằm) thì
  // lý do đó phải chủ động đẩy lên đây, không chờ người dùng tự bấm nút mới
  // thấy. Ref chặn toast lặp lại mỗi tick 2s khi message chưa đổi.
  const prevStopLatchNoticeRef = useRef(null);
  useEffect(() => {
    const notice = nav2State?.stop_latch_notice ?? null;
    if (notice && notice !== prevStopLatchNoticeRef.current) {
      toast.error(notice);
    }
    prevStopLatchNoticeRef.current = notice;
  }, [nav2State?.stop_latch_notice]);

  const runOk = canRun(nav2State);
  // The map is a navigation source only when it came from Nav2.  The
  // independent legacy occupancy map must never be used to pick a goal.
  const nav2MapReady = map?.map_source === "nav2_costmap" && !map?.stale;
  const [stoppingGoal, setStoppingGoal] = useState(false);
  // Read-only explanation for a disabled goal action.
  const blockReason = runOk ? null : notReadyReason(nav2State);

  const stopNavigation = useCallback(async () => {
    if (stoppingGoal) return;
    setStoppingGoal(true);
    try {
      const r = await fetch(`${resolveApiBase()}/api/navigation/stop`, { method: "POST" });
      const d = await r.json().catch(() => null);
      if (!d?.ok) toast.error(apiErrorMessage(d, t("mapping.nav2.actionFailed")));
    } catch (e) {
      toast.error(e?.message || String(e));
    } finally {
      setStoppingGoal(false);
    }
  }, [stoppingGoal, t]);

  // Arm/Ready status and ownership control live directly on the map.
  const [armBusy, setArmBusy] = useState(false);
  const toggleArm = useCallback(async () => {
    if (!nav2State || armBusy) return;
    // "Not ready" is status, not a hidden Disarm action. The operator must
    // first resolve the displayed blocker; only Ready can be explicitly
    // clicked again to stop/disarm.
    // Disarm is always allowed when Nav2 owns the command path, even if its
    // costmap/localization is currently not ready. Disarming is the safe way
    // to hand velocity control back to the manual panel; it also stops motion
    // and leaves Nav2 DDS data publishers untouched.
    setArmBusy(true);
    try {
      const r = await fetch(
        `${resolveApiBase()}/api/navigation/${nav2State.nav2_mode_active ? "disarm" : "arm"}`,
        { method: "POST" },
      );
      const d = await r.json().catch(() => null);
      if (!d?.ok) toast.error(apiErrorMessage(d, t("mapping.nav2.actionFailed")));
    } catch (e) {
      toast.error(e?.message || String(e));
    } finally {
      setArmBusy(false);
    }
  }, [nav2State, armBusy, runOk, t]);

  // Mapping and localization recovery are operator-owned. The backend never
  // starts a new mapping session or restarts Nav2 from a transient pose gap.

  // The backend only clears stop_latched when FSM is already 500.
  const stopLatched = nav2State?.control_state?.bridge_state === "stop_latched";
  const [clearLatchBusy, setClearLatchBusy] = useState(false);  const clearStopLatch = useCallback(async () => {
    if (clearLatchBusy) return;
    setClearLatchBusy(true);
    try {
      const r = await fetch(`${resolveApiBase()}/api/navigation/clear_stop_latch`, { method: "POST" });
      const d = await r.json().catch(() => null);
      if (!d?.ok) toast.error(apiErrorMessage(d, t("mapping.nav2.actionFailed")));
    } catch (e) {
      toast.error(e?.message || String(e));
    } finally {
      setClearLatchBusy(false);
    }
  }, [clearLatchBusy, t]);

  // ── Khôi phục localization (g1_localization_adapter bị kẹt, mất map→odom) ──
  // `localization.adapter_stuck` is served by the backend from a background
  // g1_nav_doctor probe (nav2_localization.py) — it is the ONLY signal that
  // catches a lost map→odom TF, since the SLAM odom/costmap streams (which
  // localization_fresh measures) stay healthy while the adapter is wedged.
  // Two-step manual action (never automatic): the operator clicks, a confirm
  // box reminds them the robot should be still, then we POST the restart.
  const locStuck = nav2State?.localization?.adapter_stuck === true
    && nav2State?.nav2_mode_active;
  const [locConfirm, setLocConfirm] = useState(false);
  const [locBusy, setLocBusy] = useState(false);
  const restartLocalization = useCallback(async () => {
    if (locBusy) return;
    setLocBusy(true);
    try {
      const r = await fetch(`${resolveApiBase()}/api/navigation/restart_localization`, { method: "POST" });
      const d = await r.json().catch(() => null);
      setLocConfirm(false);
      if (d?.ok) {
        toast.success(t("mapping.nav2.map.locRecovery.restart"));
      } else if (d?.permission_required) {
        toast.error(t("mapping.nav2.map.locRecovery.needPermission"));
      } else {
        toast.error(t("mapping.nav2.map.locRecovery.failed", { error: d?.error || "unknown error" }));
      }
    } catch (e) {
      setLocConfirm(false);
      toast.error(t("mapping.nav2.map.locRecovery.failed", { error: e?.message || String(e) }));
    } finally {
      setLocBusy(false);
    }
  }, [locBusy, t]);

  const [resetTfBusy, setResetTfBusy] = useState(false);
  const resetPublishTf = useCallback(async () => {
    if (resetTfBusy) return;
    setResetTfBusy(true);
    try {
      const r = await fetch(`${resolveApiBase()}/api/navigation/localization/reset`, { method: "POST" });
      const d = await r.json().catch(() => null);
      if (d?.ok) toast.success(t("mapping.nav2.map.publishTf.resetDone"));
      else toast.error(t("mapping.nav2.map.publishTf.failed", { error: d?.error || "unknown error" }));
    } catch (e) {
      toast.error(t("mapping.nav2.map.publishTf.failed", { error: e?.message || String(e) }));
    } finally {
      setResetTfBusy(false);
    }
  }, [resetTfBusy, t]);

  // ── Tự poll costmap RIÊNG, chậm (nặng — giải mã base64→ảnh) ──
  useEffect(() => {
    let active = true;
    let timer = null;
    let controller = null;
    const base = resolveApiBase();
    const tick = async () => {
      if (!active) return;
      controller = new AbortController();
      const timeout = setTimeout(() => controller?.abort(), 5000);
      try {
        const previous = mapVersionRef.current;
        const query = previous ? `?since=${encodeURIComponent(previous)}` : "";
        const mapR = await fetch(`${base}/api/navigation/map${query}`, {
          cache: "no-store", signal: controller.signal,
        });
        if (!active) return;
        if (mapR.status === 204) return;
        const mapJ = mapR.ok ? await mapR.json().catch(() => null) : null;
        if (!active) return;
        if (mapJ?.version !== undefined) mapVersionRef.current = mapJ.version;
        // Bản đồ chưa đổi (nav2_dds.py chỉ tăng "version" khi nội dung costmap
        // thực sự khác) → giữ nguyên object cũ thay vì set object mới giống hệt,
        // để buildCostmapImage() (useMemo phụ thuộc `map`) khỏi giải mã
        // base64 + rasterize lại hàng chục nghìn ô mỗi 1.5s dù không có gì đổi.
        setMapData((prev) => {
          if (prev && mapJ && prev.ok !== false && mapJ.ok !== false
              && mapJ.version !== undefined && mapJ.version === prev.version) {
            return prev;
          }
          return mapJ;
        });
      } catch {
        // Mất mạng thoáng qua — giữ dữ liệu cũ, không xoá về null (đỡ nháy).
      } finally {
        clearTimeout(timeout);
        controller = null;
        if (active) timer = setTimeout(tick, POLL_MS);
      }
    };
    tick();
    return () => {
      active = false;
      if (timer) clearTimeout(timer);
      controller?.abort();
    };
  }, []);

  // ── Tự poll plan RIÊNG, nhanh (thấy Nav2 replan né vật cản kịp thời) ──
  useSequentialPoll(async (signal) => {
    const base = resolveApiBase();
    const planR = await fetch(`${base}/api/navigation/plan`, { cache: "no-store", signal });
    if (!planR.ok) return;
    setPlanData(await planR.json().catch(() => null));
  }, PLAN_POLL_MS);

  // ── Tự poll pose RIÊNG, nhanh (mượt mũi tên robot) — xem POSE_POLL_MS ──
  useSequentialPoll(async (signal) => {
    const base = resolveApiBase();
    const poseR = await fetch(`${base}/api/navigation/pose`, { cache: "no-store", signal });
    setPoseData(await poseR.json().catch(() => null));
  }, POSE_POLL_MS);

  // poseData phải ở cùng map frame với costmap/plan/goal. Không dùng odom
  // Livox làm fallback vì đó là frame khác và gây nhảy/lệch hướng goal.
  const plan = planData && planData.ok !== false ? planData : null;
  // The independent LiDAR occupancy map is in the dashboard odom frame. Do
  // not pair it with Nav2's map-frame pose, otherwise the robot marker can be
  // displaced when Nav2 lifecycle is inactive. Nav2 costmaps keep the
  // map-frame pose as the source of truth.
  // A Nav2 goal is expressed in the map frame.  The dashboard/Livox odom
  // stream is a different frame and must never be used as a visual or goal
  // fallback: doing so makes a click on the left of the robot appear on the
  // right after a map/odom drift or lifecycle restart.
  const pose = (poseData && poseData.ok !== false) ? poseData : null;

  // nav2_dds.py tags every /map, /plan and /pose payload with "stale": true
  // once it is older than STALE_S (its publisher may have died mid-run). The
  // component used to check only `ok !== false` and throw the flag away, so 30
  // second old geometry rendered pixel-identical to live geometry — the
  // operator had no way to tell "this is what the robot is doing NOW" from
  // "this is where it was a while ago". Never blocks rendering: stale data is
  // still the best available, it just has to SAY that it is stale.
  const staleStreams = useMemo(() => {
    const out = [];
    if (map?.stale) out.push(t("mapping.nav2.map.staleCostmap"));
    if (plan?.stale) out.push(t("mapping.nav2.map.stalePlan"));
    if (pose?.stale) out.push(t("mapping.nav2.map.stalePose"));
    return out;
  }, [map, plan, pose, t]);

  // ── Căn khung nhìn vào robot một lần khi có pose đầu tiên (giống Map2D.jsx) ──
  useEffect(() => {
    if (didCenterRef.current || !pose) return;
    didCenterRef.current = true;
    setView((v) => ({ ...v, cx: pose.x, cy: pose.y }));
  }, [pose]);

  useEffect(() => {
    if (!follow || !pose) return;
    setView((v) => (Math.abs(v.cx - pose.x) < 0.02 && Math.abs(v.cy - pose.y) < 0.02
      ? v
      : { ...v, cx: pose.x, cy: pose.y }));
  }, [follow, pose]);

  const worldToCanvas = useCallback((wx, wy, cw, ch) => [
    cw / 2 + (wx - view.cx) * view.scale,
    ch / 2 - (wy - view.cy) * view.scale,
  ], [view]);

  const canvasToWorld = useCallback((clientX, clientY) => {
    const canvas = canvasRef.current;
    const { w, h } = sizeRef.current;
    if (!canvas || !w || !h) return null;
    const rect = canvas.getBoundingClientRect();
    const px = clientX - rect.left;
    const py = clientY - rect.top;
    return [
      view.cx + (px - w / 2) / view.scale,
      view.cy - (py - h / 2) / view.scale,
    ];
  }, [view]);

  const costmapImg = useMemo(() => buildCostmapImage(map), [map]);

  const drawGrid = useCallback((ctx, w, h) => {
    const step = view.scale >= 30 ? 1 : view.scale >= 15 ? 2 : 5;
    const left = view.cx - w / (2 * view.scale);
    const right = view.cx + w / (2 * view.scale);
    const bottom = view.cy - h / (2 * view.scale);
    const top = view.cy + h / (2 * view.scale);
    ctx.lineWidth = 1;
    for (let x = Math.floor(left / step) * step; x <= right; x += step) {
      const [px] = worldToCanvas(x, 0, w, h);
      const r = Math.round(x);
      ctx.strokeStyle = r === 0 ? "rgba(148,163,184,0.2)" : r % 5 === 0 ? "rgba(148,163,184,0.11)" : "rgba(148,163,184,0.055)";
      ctx.beginPath(); ctx.moveTo(px + 0.5, 0); ctx.lineTo(px + 0.5, h); ctx.stroke();
    }
    for (let y = Math.floor(bottom / step) * step; y <= top; y += step) {
      const [, py] = worldToCanvas(0, y, w, h);
      const r = Math.round(y);
      ctx.strokeStyle = r === 0 ? "rgba(148,163,184,0.2)" : r % 5 === 0 ? "rgba(148,163,184,0.11)" : "rgba(148,163,184,0.055)";
      ctx.beginPath(); ctx.moveTo(0, py + 0.5); ctx.lineTo(w, py + 0.5); ctx.stroke();
    }
  }, [view, worldToCanvas]);

  // Costmap origin includes a yaw.  Draw the raster in the map frame instead
  // of assuming origin yaw=0; the old assumption produced a systematic
  // lateral error on rotated maps.
  const drawCostmap = useCallback((ctx, w, h) => {
    if (!costmapImg || !map) return;
    const { resolution, size_x: sizeX, size_y: sizeY, origin } = map;
    const theta = Number(origin?.yaw ?? 0);
    const [px, py] = worldToCanvas(origin?.x ?? 0, origin?.y ?? 0, w, h);
    const drawW = sizeX * resolution * view.scale;
    const drawH = sizeY * resolution * view.scale;
    ctx.save();
    ctx.translate(px, py);
    ctx.rotate(-theta);
    // Cost classes are discrete. Interpolation creates a visual halo beyond
    // occupied cells and makes low-cost inflation look wider than its grid.
    ctx.imageSmoothingEnabled = false;
    // Image row 0 was flipped in buildCostmapImage, so its top edge is the
    // positive-local-y edge.  The map origin is the bottom-left edge.
    ctx.drawImage(costmapImg, 0, -drawH, drawW, drawH);
    ctx.restore();
  }, [costmapImg, map, view.scale, worldToCanvas]);

  // Draw the planner's actual polyline. Screen-space thinning and Bezier
  // smoothing can erase a reverse cusp or cut across an obstacle corner.
  const drawPlan = useCallback((ctx, w, h) => {
    const raw = plan?.poses;
    if (!raw || raw.length < 2) return;
    if (!map?.frame_id || plan.frame_id !== map.frame_id) return;
    if (raw.some((p) => !Number.isFinite(p.x) || !Number.isFinite(p.y))) return;
    const points = raw.map((p) => worldToCanvas(p.x, p.y, w, h));

    ctx.save();
    ctx.globalAlpha = plan.stale ? 0.45 : 1;
    ctx.beginPath();
    ctx.moveTo(points[0][0], points[0][1]);
    for (const [x, y] of points.slice(1)) ctx.lineTo(x, y);
    ctx.lineJoin = "round"; ctx.lineCap = "round";
    ctx.setLineDash(plan.stale ? [5, 4] : []);
    ctx.strokeStyle = NAV2_COLORS.planGlow; ctx.lineWidth = 9; ctx.stroke();
    ctx.strokeStyle = NAV2_COLORS.plan; ctx.lineWidth = 2.5; ctx.stroke();
    ctx.fillStyle = NAV2_COLORS.planNode;
    // Thin only the decorative dots; preserve every vertex of the path.
    let lastDot = points[0];
    for (const [x, y] of points.slice(1, -1)) {
      if ((x - lastDot[0]) ** 2 + (y - lastDot[1]) ** 2 < 49) continue;
      ctx.beginPath(); ctx.arc(x, y, 2, 0, Math.PI * 2); ctx.fill();
      lastDot = [x, y];
    }
    ctx.restore();
  }, [plan, map?.frame_id, worldToCanvas]);

  const drawRobot = useCallback((ctx, w, h) => {
    if (!pose) return;
    const [px, py] = worldToCanvas(pose.x, pose.y, w, h);
    ctx.save();
    ctx.translate(px, py);
    ctx.rotate(-(pose.yaw ?? 0));
    const size = 11;
    ctx.fillStyle = NAV2_COLORS.robot;
    ctx.strokeStyle = "rgba(8,11,17,0.9)";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(size, 0);
    ctx.lineTo(-size * 0.62, -size * 0.62);
    ctx.lineTo(-size * 0.3, 0);
    ctx.lineTo(-size * 0.62, size * 0.62);
    ctx.closePath();
    ctx.fill(); ctx.stroke();
    ctx.restore();
    ctx.fillStyle = "rgba(241,245,249,0.95)";
    ctx.font = "10px ui-monospace, monospace";
    ctx.fillText(`${pose.x.toFixed(2)}, ${pose.y.toFixed(2)} m`, px + 14, py - 6);
  }, [pose, worldToCanvas]);

  // Keep the target visible while it is pending, actively executing, or is
  // the internal Nav2 correction currently selected by box alignment.
  const activeGoalTarget = nav2State?.goal?.active ? nav2State.goal.target : null;
  const displayGoal = pendingGoal || alignmentGoal || activeGoalTarget;

  const drawPendingGoal = useCallback((ctx, w, h) => {
    if (!displayGoal) return;
    const [gx, gy] = worldToCanvas(displayGoal.x, displayGoal.y, w, h);
    ctx.strokeStyle = NAV2_COLORS.pending;
    ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(gx, gy, 7, 0, Math.PI * 2); ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(gx - 11, gy); ctx.lineTo(gx - 4, gy);
    ctx.moveTo(gx + 4, gy); ctx.lineTo(gx + 11, gy);
    ctx.moveTo(gx, gy - 11); ctx.lineTo(gx, gy - 4);
    ctx.moveTo(gx, gy + 4); ctx.lineTo(gx, gy + 11);
    ctx.stroke();
    drawHeadingArrow(ctx, gx, gy, displayGoal.yaw, 22, NAV2_COLORS.pending);
  }, [displayGoal, worldToCanvas]);

  const drawScriptPoints = useCallback((ctx, w, h) => {
    const points = [...scriptRoute];
    if (scriptHoverPoint) points.push({ ...scriptHoverPoint, label: "·", hover: true });
    for (const point of points) {
      const [x, y] = worldToCanvas(point.x, point.y, w, h);
      ctx.beginPath(); ctx.arc(x, y, point.hover ? 5 : 8, 0, Math.PI * 2);
      ctx.fillStyle = point.hover ? "rgba(34,197,94,.5)" : "#16a34a"; ctx.fill();
      ctx.strokeStyle = "#dcfce7"; ctx.lineWidth = 1.5; ctx.stroke();
      if (point.label) {
        ctx.fillStyle = "white"; ctx.font = "bold 10px sans-serif";
        ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText(point.label, x, y);
      }
      if (point.yaw != null) drawHeadingArrow(ctx, x, y, point.yaw, 22, "#22c55e");
    }
    ctx.textAlign = "start"; ctx.textBaseline = "alphabetic";
  }, [scriptRoute, scriptHoverPoint, worldToCanvas]);

  const drawHeadingPreview = useCallback((ctx, w, h) => {
    if (!previewHeading) return;
    const [px, py] = worldToCanvas(previewHeading.x, previewHeading.y, w, h);
    drawHeadingArrow(ctx, px, py, previewHeading.yaw, 26, NAV2_COLORS.pendingPreview, [4, 3]);
  }, [previewHeading, worldToCanvas]);

  const drawScale = useCallback((ctx, w, h) => {
    const meters = view.scale >= 60 ? 1 : view.scale >= 25 ? 2 : view.scale >= 12 ? 5 : 10;
    const barPx = meters * view.scale;
    const x = 14; const y = h - 18;
    ctx.strokeStyle = NAV2_COLORS.scaleBar; ctx.lineWidth = 1.5; ctx.lineCap = "butt";
    ctx.beginPath();
    ctx.moveTo(x, y); ctx.lineTo(x + barPx, y);
    ctx.moveTo(x, y - 4); ctx.lineTo(x, y + 4);
    ctx.moveTo(x + barPx, y - 4); ctx.lineTo(x + barPx, y + 4);
    ctx.stroke();
    ctx.fillStyle = NAV2_COLORS.scaleBar;
    ctx.font = "10px ui-monospace, monospace";
    ctx.fillText(`${meters} m`, x + barPx + 6, y + 3);
  }, [view.scale]);

  const render = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const { w, h } = sizeRef.current;
    if (!w || !h) return;
    const dpr = window.devicePixelRatio || 1;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = NAV2_COLORS.bg;
    ctx.fillRect(0, 0, w, h);
    drawGrid(ctx, w, h);
    drawCostmap(ctx, w, h);
    drawPlan(ctx, w, h);
    drawScriptPoints(ctx, w, h);
    drawPendingGoal(ctx, w, h);
    drawHeadingPreview(ctx, w, h);
    drawRobot(ctx, w, h);
    drawScale(ctx, w, h);
  }, [drawGrid, drawCostmap, drawPlan, drawScriptPoints, drawPendingGoal, drawHeadingPreview, drawRobot, drawScale]);

  // Đo khung bọc, không đo canvas — cùng lý do Map2D.jsx (xem comment ở đó).
  useEffect(() => {
    const wrap = wrapRef.current;
    const canvas = canvasRef.current;
    if (!wrap || !canvas) return undefined;
    const applySize = (width, height) => {
      if (width <= 0 || height <= 0) return;
      const dpr = window.devicePixelRatio || 1;
      const bw = Math.round(width * dpr);
      const bh = Math.round(height * dpr);
      sizeRef.current = { w: width, h: height };
      if (canvas.width !== bw) canvas.width = bw;
      if (canvas.height !== bh) canvas.height = bh;
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      render();
    };
    const ro = new ResizeObserver((entries) => {
      const entry = entries[entries.length - 1];
      const { width, height } = entry.contentRect;
      applySize(width, height);
    });
    ro.observe(wrap);
    const r = wrap.getBoundingClientRect();
    applySize(r.width, r.height);
    const onResize = () => {
      const rr = wrap.getBoundingClientRect();
      applySize(rr.width, rr.height);
    };
    window.addEventListener("resize", onResize);
    return () => { ro.disconnect(); window.removeEventListener("resize", onResize); };
  }, [render]);

  useEffect(() => {
    animRef.current = requestAnimationFrame(render);
    return () => cancelAnimationFrame(animRef.current);
  }, [render]);

  // ── Tương tác: pan/zoom + chọn đích (bấm = vị trí, giữ-rê = + hướng) ──
  // Y HỆT cử chỉ pickMode của Map2D.jsx (đọc docstring đầu file đó) — CHỈ
  // khác ở chỗ kết quả không gọi API ngay mà set pendingGoal, chờ bấm "Đi".
  const handleMouseDown = useCallback((e) => {
    dragRef.current = {
      dragging: true,
      moved: false,
      startX: e.clientX,
      startY: e.clientY,
      startCx: view.cx,
      startCy: view.cy,
      pickAnchorWorld: (pickMode || scriptPickMode || scriptRouteMode) ? canvasToWorld(e.clientX, e.clientY) : null,
    };
  }, [view, pickMode, scriptPickMode, scriptRouteMode, canvasToWorld]);

  const handleMouseMove = useCallback((e) => {
    const d = dragRef.current;
    if (!d.dragging) return;
    if (!d.moved
      && Math.abs(e.clientX - d.startX) <= CLICK_SLOP_PX
      && Math.abs(e.clientY - d.startY) <= CLICK_SLOP_PX) return;
    d.moved = true;
    if (d.pickAnchorWorld) {
      const world = canvasToWorld(e.clientX, e.clientY);
      if (world) {
        const [ax, ay] = d.pickAnchorWorld;
        setPreviewHeading({ x: ax, y: ay, yaw: Math.atan2(world[1] - ay, world[0] - ax) });
      }
      return;
    }
    setFollow(false);
    const dx = (e.clientX - d.startX) / view.scale;
    const dy = -(e.clientY - d.startY) / view.scale;
    setView((v) => ({ ...v, cx: d.startCx - dx, cy: d.startCy - dy }));
  }, [view.scale, canvasToWorld]);

  const handleMouseUp = useCallback((e) => {
    const d = dragRef.current;
    const wasDragging = d.dragging;
    d.dragging = false;
    if (!wasDragging) return;

    if (scriptPickMode && onScriptPick && d.pickAnchorWorld && d.moved) {
      const world = canvasToWorld(e.clientX, e.clientY);
      const [ax, ay] = d.pickAnchorWorld;
      setPreviewHeading(null);
      if (world) onScriptPick(ax, ay, (Math.atan2(world[1] - ay, world[0] - ax) * 180) / Math.PI);
      return;
    }
    if (pickMode && nav2MapReady && d.pickAnchorWorld && d.moved && !scriptRouteMode) {
      const world = canvasToWorld(e.clientX, e.clientY);
      const [ax, ay] = d.pickAnchorWorld;
      const yaw = world ? Math.atan2(world[1] - ay, world[0] - ax) : 0;
      setPreviewHeading(null);
      setPendingGoal({ x: ax, y: ay, yaw });
      return;
    }
    setPreviewHeading(null);
    if (d.moved) return;
    if (scriptPickMode && onScriptPick) {
      const world = canvasToWorld(e.clientX, e.clientY);
      if (world) onScriptPick(world[0], world[1]);
      return;
    }
    if (scriptRouteMode && onScriptRoutePick) {
      const world = canvasToWorld(e.clientX, e.clientY);
      if (world) onScriptRoutePick(world[0], world[1]);
      return;
    }
    if (!pickMode || !nav2MapReady) return;
    const world = canvasToWorld(e.clientX, e.clientY);
    if (world) {
      setPendingGoal({ x: world[0], y: world[1], yaw: 0 });
    }
  }, [pickMode, nav2MapReady, scriptPickMode, onScriptPick, scriptRouteMode, onScriptRoutePick, canvasToWorld]);

  const handleMouseLeave = useCallback(() => {
    dragRef.current.dragging = false;
    setPreviewHeading(null);
  }, []);

  const zoomBy = useCallback((factor) => {
    setView((v) => ({ ...v, scale: Math.max(MIN_SCALE, Math.min(MAX_SCALE, v.scale * factor)) }));
  }, []);

  const fitToCostmap = useCallback(() => {
    if (!map) return;
    const { resolution, size_x: sizeX, size_y: sizeY, origin } = map;
    const { w, h } = sizeRef.current;
    if (!w || !h) return;
    const spanX = Math.max(sizeX * resolution, 1);
    const spanY = Math.max(sizeY * resolution, 1);
    const scale = Math.min(MAX_SCALE, Math.max(MIN_SCALE, Math.min((w * 0.9) / spanX, (h * 0.9) / spanY)));
    setFollow(false);
    setView({ cx: (origin?.x ?? 0) + spanX / 2, cy: (origin?.y ?? 0) + spanY / 2, scale });
  }, [map]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;
    const onWheel = (e) => { e.preventDefault(); zoomBy(e.deltaY > 0 ? 0.88 : 1.14); };
    canvas.addEventListener("wheel", onWheel, { passive: false });
    return () => canvas.removeEventListener("wheel", onWheel);
  }, [zoomBy]);

  // Xác nhận đích: ĐÚNG MỘT LẦN POST mỗi cú bấm (spec §7.2). sendingRef là cơ
  // chế chặn THẬT (xem comment ở khai báo nó) — kiểm tra + gán NGAY dòng đầu,
  // trước bất kỳ `await` nào, nên hai lời gọi rơi vào cùng nhịp đồng bộ vẫn
  // chỉ một cái lọt qua. disabled attribute (JSX bên dưới, theo `sending`
  // state) là hàng phòng thủ thứ hai/UX, không phải cơ chế chính.
  const confirmGoal = useCallback(async () => {
    if (!pendingGoal || !nav2MapReady || sendingRef.current || !runOk) return;
    sendingRef.current = true;
    setSending(true);
    try {
      const r = await fetchWithTimeout(`${resolveApiBase()}/api/navigation/goal`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          x: pendingGoal.x,
          y: pendingGoal.y,
          yaw: pendingGoal.yaw,
          frame_id: "map",
          auto_prepare: true,
        }),
      }, GOAL_SEND_TIMEOUT_MS);
      const d = await r.json().catch(() => null);
      if (d?.ok) {
        setPendingGoal(null);
      } else {
        toast.error(t("mapping.nav2.map.sendFailed", { error: apiErrorMessage(d, "unknown error") }));
      }
    } catch (e) {
      // AbortError = GOAL_SEND_TIMEOUT_MS trôi qua mà backend chưa trả lời gì
      // — đây chính là ca "Sending… kẹt mãi" người vận hành báo: giờ luôn kết
      // thúc rõ ràng trong GOAL_SEND_TIMEOUT_MS thay vì đợi fetch() vô thời hạn.
      const msg = e.name === "AbortError"
        ? t("mapping.nav2.map.sendTimeout", { s: GOAL_SEND_TIMEOUT_MS / 1000 })
        : (e.message || String(e));
      toast.error(t("mapping.nav2.map.sendFailed", { error: msg }));
    } finally {
      sendingRef.current = false;
      setSending(false);
    }
  }, [pendingGoal, nav2MapReady, runOk, t]);

  const cancelGoal = useCallback(() => {
    setPendingGoal(null);
  }, []);

  const togglePickMode = useCallback(() => {
    if (!nav2MapReady) return;
    setPickMode((p) => !p);
  }, [nav2MapReady]);

  const btn = "flex size-7 items-center justify-center rounded-sm bg-muted/50 "
    + "text-muted-foreground shadow-sm backdrop-blur-sm transition-colors hover:bg-muted hover:text-foreground "
    + "disabled:cursor-not-allowed disabled:bg-background/50 disabled:text-muted-foreground disabled:opacity-100";

  const confirmTitle = !nav2State
    ? t("mapping.nav2.map.stateUnavailable")
    : !runOk
      ? t(`mapping.nav2.map.notReadyReasons.${blockReason}`)
      : t("mapping.nav2.map.confirmGoal");

  return (
    <div ref={wrapRef} className={`relative h-full w-full overflow-hidden ${className}`}>
      <canvas
        ref={canvasRef}
        className={`absolute inset-0 ${(pickMode || scriptPickMode || scriptRouteMode) ? "cursor-crosshair" : "cursor-grab active:cursor-grabbing"}`}
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={handleMouseUp}
        onMouseLeave={handleMouseLeave}
      />

      {/* Localization-adapter recovery banner — the only signal that catches a
          lost map→odom TF (backend nav2_localization.py). Shown only when the
          adapter is genuinely stuck AND Nav2 is active. Manual two-step action:
          the operator confirms, then we restart the Nav2 systemd unit. */}
      {locStuck && !locConfirm && (
        <div className="absolute left-1/2 top-2 w-[min(420px,calc(100%-1rem))] -translate-x-1/2 rounded-md border border-red-400/50 bg-red-950/90 p-2 text-[10px] text-red-100 shadow-lg backdrop-blur-sm"
          data-testid="nav2-loc-recovery-banner">
          <div className="flex items-center gap-1.5 font-semibold">
            <AlertTriangle className="size-3 shrink-0" />
            {t("mapping.nav2.map.locRecovery.banner")}
          </div>
          <p className="mt-1 leading-snug text-red-200/80">
            {t("mapping.nav2.map.locRecovery.bannerDetail")}
          </p>
          <Button variant="ghost" type="button" onClick={() => setLocConfirm(true)}
            disabled={locBusy}
            className="mt-1.5 h-auto justify-start gap-1 rounded-sm bg-destructive/20 px-2 py-1 font-semibold text-red-100 hover:bg-destructive/30 hover:text-white disabled:opacity-40">
            <RefreshCw className="size-3 shrink-0" />
            {locBusy ? t("mapping.nav2.map.locRecovery.restarting") : t("mapping.nav2.map.locRecovery.restart")}
          </Button>
        </div>
      )}

      {locStuck && locConfirm && (
        <div className="absolute left-1/2 top-2 w-[min(420px,calc(100%-1rem))] -translate-x-1/2 rounded-md border border-red-400/60 bg-red-950/95 p-2.5 text-[10px] text-red-100 shadow-lg backdrop-blur-sm"
          data-testid="nav2-loc-recovery-confirm">
          <div className="font-semibold">{t("mapping.nav2.map.locRecovery.confirmTitle")}</div>
          <p className="mt-1 leading-snug text-red-200/80">
            {t("mapping.nav2.map.locRecovery.confirmBody")}
          </p>
          <div className="mt-2 flex items-center gap-1.5">
            <Button variant="ghost" type="button"
              onClick={restartLocalization} disabled={locBusy}
              className="h-auto gap-1 rounded-sm bg-destructive px-2 py-1 font-semibold text-white hover:bg-destructive/85 hover:text-white disabled:opacity-40"
              data-testid="nav2-loc-recovery-go">
              <RefreshCw className="size-3 shrink-0" />
              {locBusy ? t("mapping.nav2.map.locRecovery.restarting") : t("mapping.nav2.map.locRecovery.confirm")}
            </Button>
            <Button variant="ghost" type="button"
              onClick={() => setLocConfirm(false)} disabled={locBusy}
              className="h-auto gap-1 rounded-sm bg-white/10 px-2 py-1 text-red-100 hover:bg-white/15 hover:text-white disabled:opacity-40">
              {t("mapping.nav2.map.locRecovery.cancel")}
            </Button>
          </div>
        </div>
      )}

      <div className="absolute left-2 top-2 flex flex-col gap-1">
        {nav2State?.goal?.active && (
          <div className="flex items-center gap-1.5">
            {nav2State?.goal?.distance_remaining != null && (
              <div className="rounded-md border border-slate-600 bg-slate-950/95 px-2 py-1 text-[10px] font-medium text-sky-300 shadow-lg backdrop-blur-sm">
                {t("mapping.nav2.status.distanceRemaining", { distance: Number(nav2State.goal.distance_remaining).toFixed(2) })}
              </div>
            )}
            <Tooltip>
              <TooltipTrigger asChild>
                <span tabIndex={0}>
                  <Button variant="ghost" size="icon" type="button" onClick={stopNavigation} disabled={stoppingGoal}
                    aria-label={t("mapping.nav2.status.stopNavigation")}
                    className="size-7 shrink-0 rounded-sm bg-destructive/20 text-red-200 backdrop-blur-sm hover:bg-destructive/30 hover:text-white disabled:opacity-40">
                    {stoppingGoal ? "…" : <Square className="size-3.5 fill-current" />}
                  </Button>
                </span>
              </TooltipTrigger>
              <TooltipContent>{t("mapping.nav2.status.stopNavigation")}</TooltipContent>
            </Tooltip>
          </div>
        )}

        {/* The wrapper keeps the tooltip focusable while the button is disabled. */}
        <Tooltip>
          <TooltipTrigger asChild>
            <span tabIndex={0}>
              <Button
                variant="ghost"
                size="icon"
                type="button"
                data-testid="nav2-arm-button"
                onClick={toggleArm}
                disabled={armBusy || !nav2State}
                aria-label={
                  !nav2State
                    ? t("mapping.nav2.stateUnavailable")
                    : nav2State.nav2_mode_active
                      ? runOk ? t("mapping.nav2.ready") : t("mapping.nav2.notReady")
                      : t("mapping.nav2.arm")
                }
                className={cn(
                  "size-7 rounded-sm shadow-sm backdrop-blur-sm transition-colors disabled:cursor-wait disabled:bg-background/50 disabled:text-muted-foreground disabled:opacity-100",
                  !nav2State && "bg-background/50 text-muted-foreground",
                  nav2State && !nav2State.nav2_mode_active
                    && "bg-muted/50 text-muted-foreground hover:bg-muted hover:text-foreground",
                  nav2State?.nav2_mode_active && runOk
                    && "bg-yellow-400 text-yellow-950 hover:bg-yellow-300 hover:text-yellow-950",
                  nav2State?.nav2_mode_active && !runOk
                    && "bg-amber-500/15 text-amber-800 hover:bg-amber-500/25 hover:text-amber-900 dark:text-amber-300 dark:hover:text-amber-200",
                )}
              >
                {!nav2State
                  ? "…"
                  : nav2State.nav2_mode_active
                    ? runOk ? <CheckCircle2 className="size-3.5" /> : <TriangleAlert className="size-3.5" />
                    : <Power className="size-3.5" />}
              </Button>
            </span>
          </TooltipTrigger>
          <TooltipContent>
            {!nav2State
              ? t("mapping.nav2.stateUnavailable")
              : nav2State.nav2_mode_active
                ? runOk ? t("mapping.nav2.ready") : t("mapping.nav2.notReady")
                : t("mapping.nav2.arm")}
            {" — "}
            {!nav2State
              ? ""
              : nav2State.nav2_mode_active
                ? t("mapping.nav2.disarmHint")
                : t("mapping.nav2.armHint")}
          </TooltipContent>
        </Tooltip>

        {/* Chỉ hiện khi bridge_state thật sự là stop_latched — backend tự
            kiểm tra fsm_id==500 trước khi gọi PrepareLocomotion, ở đây chỉ
            khoá nút cho rõ ràng UX, không phải cơ chế an toàn (an toàn thật
            nằm ở backend). */}
        {stopLatched && (
          <Tooltip>
            <TooltipTrigger asChild>
              <span tabIndex={0}>
                <Button
                  variant="ghost"
                  type="button"
                  data-testid="nav2-clear-latch-button"
                  onClick={clearStopLatch}
                  disabled={clearLatchBusy || nav2State?.control_state?.fsm_id !== 500}
                  className="h-auto w-full justify-start gap-1 rounded-sm bg-amber-500/15 px-2 py-1 text-[11px] font-semibold text-amber-700 backdrop-blur-sm transition-colors hover:bg-amber-500/25 hover:text-amber-800 disabled:cursor-not-allowed disabled:opacity-40 dark:text-amber-300 dark:hover:text-amber-200"
                >
                  {t("mapping.nav2.clearStopLatch")}
                </Button>
              </span>
            </TooltipTrigger>
            <TooltipContent>
              {nav2State?.control_state?.fsm_id === 500
                ? t("mapping.nav2.clearStopLatchHint")
                : t("mapping.nav2.clearStopLatchNeedsFsm500")}
            </TooltipContent>
          </Tooltip>
        )}

        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              variant="ghost"
              size="icon"
              type="button"
              data-testid="nav2-reset-tf-button"
              onClick={resetPublishTf}
              disabled={resetTfBusy}
              aria-label={t("mapping.nav2.map.publishTf.reset")}
              className="size-7 rounded-sm bg-muted/50 text-muted-foreground shadow-sm backdrop-blur-sm transition-colors hover:bg-muted hover:text-foreground disabled:cursor-wait disabled:opacity-100"
            >
              <RefreshCw className={cn("size-3.5", resetTfBusy && "animate-spin")} />
            </Button>
          </TooltipTrigger>
          <TooltipContent>{t("mapping.nav2.map.publishTf.reset")}</TooltipContent>
        </Tooltip>

        <Tooltip>
          <TooltipTrigger asChild>
            <Button variant="ghost" size="icon" type="button" className={btn} onClick={() => zoomBy(1.25)} aria-label="Zoom in">
              <Plus className="size-3.5" />
            </Button>
          </TooltipTrigger>
          <TooltipContent>Zoom in</TooltipContent>
        </Tooltip>
        <Tooltip>
          <TooltipTrigger asChild>
            <Button variant="ghost" size="icon" type="button" className={btn} onClick={() => zoomBy(0.8)} aria-label="Zoom out">
              <Minus className="size-3.5" />
            </Button>
          </TooltipTrigger>
          <TooltipContent>Zoom out</TooltipContent>
        </Tooltip>
        <Tooltip>
          <TooltipTrigger asChild>
            <span tabIndex={0}>
              <Button variant="ghost" size="icon" type="button" className={btn} onClick={fitToCostmap} disabled={!map} aria-label="Fit to costmap">
                <Maximize2 className="size-3.5" />
              </Button>
            </span>
          </TooltipTrigger>
          <TooltipContent>Fit to costmap</TooltipContent>
        </Tooltip>
        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              variant="ghost"
              size="icon"
              type="button"
              onClick={() => setFollow((f) => !f)}
              className={`${btn} ${follow ? "!bg-sky-400/20 !font-semibold !text-sky-300 hover:!bg-sky-400/30 hover:!text-sky-200" : ""}`}
              aria-label="Follow robot"
              aria-pressed={follow}
            >
              <LocateFixed className="size-3.5" />
            </Button>
          </TooltipTrigger>
          <TooltipContent>Follow robot</TooltipContent>
        </Tooltip>
        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              variant="ghost"
              size="icon"
              type="button"
              data-testid="nav2-pick-goal-button"
              onClick={togglePickMode}
              disabled={!nav2MapReady}
              aria-label={pickMode ? t("mapping.nav2.map.pickOn") : t("mapping.nav2.map.pickOff")}
              className={`${btn} ${pickMode ? "!bg-sky-400/20 !font-semibold !text-sky-300 hover:!bg-sky-400/30 hover:!text-sky-200" : ""}`}
            >
              <Crosshair className="size-3.5" />
            </Button>
          </TooltipTrigger>
          <TooltipContent>
            {pickMode ? t("mapping.nav2.map.pickOn") : t("mapping.nav2.map.pickOff")}
          </TooltipContent>
        </Tooltip>
      </div>

      {/* Bảng xác nhận đích — chỉ hiện khi đã bấm chọn một điểm. Nút "Đi"
          KHOÁ THẬT (disabled), không chỉ tô mờ, trừ khi canRun(nav2State)
          đúng — spec §4.1/Task 8's canRun(), y hệt cách Nav2ControllerPanel
          khoá Arm/Disarm. */}
      {pendingGoal && (
        <div className="absolute bottom-2 left-2 right-2 flex flex-col items-center gap-1 sm:left-1/2 sm:right-auto sm:-translate-x-1/2">
          <div className="flex w-full min-w-0 max-w-md flex-wrap items-center justify-center gap-2 rounded-md border border-white/10 bg-black/70 px-2.5 py-1.5 text-[10px] backdrop-blur-sm sm:w-auto sm:max-w-none">
            <span className="min-w-0 basis-full whitespace-normal break-words text-center font-mono-tabular leading-snug text-slate-200 [overflow-wrap:anywhere] sm:flex-1 sm:basis-auto">
              {t("mapping.nav2.map.pendingGoal", {
                x: pendingGoal.x.toFixed(2),
                y: pendingGoal.y.toFixed(2),
                deg: Math.round((pendingGoal.yaw * 180) / Math.PI),
              })}
            </span>
            <Tooltip>
              <TooltipTrigger asChild>
                <span tabIndex={0}>
                  <Button
                    variant="ghost"
                    type="button"
                    onClick={confirmGoal}
                    disabled={sending || !runOk || !nav2MapReady}
                    className="h-auto shrink-0 gap-1 rounded-sm bg-foreground px-2 py-1 font-semibold text-background transition-colors hover:bg-foreground hover:text-background disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <Send className="size-3" />
                    {sending ? t("mapping.nav2.map.sending") : t("mapping.nav2.map.confirmGoal")}
                  </Button>
                </span>
              </TooltipTrigger>
              <TooltipContent>{confirmTitle}</TooltipContent>
            </Tooltip>
            <Tooltip>
              <TooltipTrigger asChild>
                <span tabIndex={0}>
                  <Button
                    variant="ghost"
                    type="button"
                    onClick={cancelGoal}
                    disabled={sending}
                    aria-label={t("mapping.nav2.map.cancelGoal")}
                    className="h-auto shrink-0 gap-1 rounded-sm bg-white/10 px-2 py-1 text-slate-300 transition-colors hover:bg-white/15 hover:text-white disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <X className="size-3" />
                  </Button>
                </span>
              </TooltipTrigger>
              <TooltipContent>{t("mapping.nav2.map.cancelGoal")}</TooltipContent>
            </Tooltip>
          </div>
          {/* Read-only reason that goal submission is unavailable. */}
          {blockReason && (
            <div
              data-testid="nav2-goal-blocked-reason"
              className="max-w-[280px] rounded border border-red-400/40 bg-red-950/85 px-2 py-1 text-center text-[10px] leading-tight text-red-200"
            >
              {t(`mapping.nav2.map.notReadyReasons.${blockReason}`)}
            </div>
          )}
        </div>
      )}

      {!pendingGoal && (pickMode || (!map && !plan) || !pose) && (
        <div className="pointer-events-none absolute left-1/2 top-2 -translate-x-1/2 rounded-md border px-2.5 py-1 text-[10px] backdrop-blur-sm"
          style={{ borderColor: "rgba(250,204,21,0.3)", background: "rgba(12,20,8,0.7)", color: "#fde68a" }}
        >
          {pickMode ? t("mapping.nav2.map.pickHint")
            : !map ? t("mapping.nav2.map.mapUnavailable")
              : !pose ? t("mapping.nav2.map.poseUnavailable")
                : t("mapping.nav2.map.planUnavailable")}
        </div>
      )}

      {/* Stale-data indicator — amber dot + the affected stream names, same
          minimal "colored token + label" language Nav2ControllerPanel.jsx uses
          for its own amber warning rows. Deliberately does NOT hide or dim the
          canvas: the data is still the best we have, it just must not look
          live when it isn't. */}
      {staleStreams.length > 0 && (
        <Tooltip>
          <TooltipTrigger asChild>
            <div
              data-testid="nav2-stale-indicator"
              tabIndex={0}
              className="absolute right-2 top-2 flex items-center gap-1.5 rounded-md border border-amber-400/40 bg-amber-400/10 px-2 py-1 text-[10px] text-amber-300/90 backdrop-blur-sm"
            >
              <span className="size-2 shrink-0 rounded-full bg-amber-400" />
              <span>{t("mapping.nav2.map.staleData", { streams: staleStreams.join(", ") })}</span>
            </div>
          </TooltipTrigger>
          <TooltipContent>{t("mapping.nav2.map.staleHint")}</TooltipContent>
        </Tooltip>
      )}

      <div className="pointer-events-none absolute bottom-2 right-2 space-y-1 rounded-md border border-white/10 bg-black/45 p-2 text-[9px] text-slate-300 backdrop-blur-sm">
        {[
          ["Costmap", "rgba(250,204,21,0.85)"],
          ["Nav2 plan", NAV2_COLORS.plan],
          ["Robot", NAV2_COLORS.robot],
          ["Goal", NAV2_COLORS.pending],
        ].map(([label, color]) => (
          <div key={label} className="flex items-center gap-1.5">
            <span className="size-2 rounded-sm" style={{ background: color }} />
            <span>{label}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
