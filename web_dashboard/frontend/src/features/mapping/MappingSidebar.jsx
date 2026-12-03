/**
 * MappingSidebar — FSM/Pin/Pose (nhìn liên tục, luôn hiện sẵn) + danh sách
 * nút mở/đóng panel khác.
 *
 * Âm thanh, Map2D, Điều khiển, Camera, Lớp hiển thị, Kịch bản vẫn là panel
 * riêng trong MappingViewer3D — xem AudioPanel.jsx/ScriptPanel.jsx cho nội
 * dung đã dời đi. FSM/Pin/Pose CỐ Ý ở lại đây (không thành panel): cần nhìn
 * liên tục lúc vận hành, mở panel mỗi lần thì chậm hơn accordion luôn mở sẵn.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { notify as toast } from "@/lib/notify";
import { cn } from "@/lib/utils";
import { useI18n } from "@/core/i18n";
import { useRobotStore } from "@/core/robot";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { operatorHeaders } from "@/lib/operatorToken";
import { fetchWithTimeout } from "@/lib/fetchWithTimeout";
import { SIDEBAR_ACCORDION } from "@/features/pose/constants/sidebarAccordion";
import {
  Accordion, AccordionItem, AccordionTrigger, AccordionContent,
} from "@/components/ui/accordion";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import PanelButton from "./PanelButton";
import BatteryPanel from "./BatteryPanel";
import PosePanel from "./PosePanel";

// Preparation (FSM 4) → Walk (FSM 500, key "walk_ready") là bước robot chuyển
// từ đứng yên sang tư thế nhận lệnh vận tốc — làm ở tư thế nghiêng thì bước
// đầu tiên dễ mất thăng bằng. Chặn nút Walk nếu thân đang nghiêng (pitch, IMU)
// quá ngưỡng này, xem blockedReason() và TiltGauge bên dưới.
const WALK_TILT_MAX_DEG = 5;

// Bound FSM requests so the controls cannot remain busy indefinitely.
const FSM_TIMEOUT_MS = 8000;
const WALK_FSM_IDS = new Set([500, 501, 801]);

function numericFsm(value) {
  if (value == null || (typeof value === "string" && value.trim() === "")) return null;
  const normalized = Number(value);
  return Number.isFinite(normalized) ? normalized : null;
}

export function isCurrentFsmButton(button, currentFsm) {
  const normalizedFsm = numericFsm(currentFsm);
  if (normalizedFsm == null) return false;
  if (button.key === "walk_ready") return WALK_FSM_IDS.has(normalizedFsm);
  return normalizedFsm === Number(button.id);
}

export function isPreparationLocked(button, currentFsm) {
  const normalizedFsm = numericFsm(currentFsm);
  return button.key === "stand" && normalizedFsm != null && WALK_FSM_IDS.has(normalizedFsm);
}

export function hasReachedFsm(currentFsm, targetFsm) {
  const current = numericFsm(currentFsm);
  const target = numericFsm(targetFsm);
  return current != null && target != null && current === target;
}

function Row({ label, value, tone }) {
  return (
    <div className="flex justify-between gap-2">
      <span className="truncate text-muted-foreground">{label}</span>
      <span className={cn("shrink-0 font-mono-tabular font-medium", tone || "text-foreground/90")}>
        {value}
      </span>
    </div>
  );
}

// Thước thủy nằm ngang: kim ở giữa = thân thẳng đứng, lệch sang trái/phải
// theo dấu góc pitch (ngả trước/sau). Vùng nền xanh nhạt = trong ngưỡng an
// toàn để bấm Walk (±WALK_TILT_MAX_DEG); kim đỏ khi vượt ngưỡng.
function TiltGauge({ pitchDeg, maxDeg, t }) {
  const RANGE_DEG = 10; // bề rộng thước — đủ thấy rõ ±maxDeg (5°) ở giữa
  const clamped = Math.max(-RANGE_DEG, Math.min(RANGE_DEG, pitchDeg));
  const pct = 50 + (clamped / RANGE_DEG) * 50;
  const safeHalfPct = (maxDeg / RANGE_DEG) * 50;
  const overLimit = Math.abs(pitchDeg) > maxDeg;
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-[10px] text-muted-foreground">
        <span>{t("mapping.sidebar.bodyPitch")}</span>
        <span className={cn("font-mono-tabular font-medium", overLimit ? "text-destructive" : "text-foreground/90")}>
          {pitchDeg >= 0 ? "+" : ""}{pitchDeg.toFixed(1)}°
        </span>
      </div>
      <div className="relative h-2 rounded-full bg-muted">
        <div
          className="absolute inset-y-0 rounded-full bg-success/15"
          style={{ left: `${50 - safeHalfPct}%`, right: `${50 - safeHalfPct}%` }}
        />
        <div className="absolute inset-y-0 left-1/2 w-px -translate-x-1/2 bg-border" />
        <div
          className={cn(
            "absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-background",
            overLimit ? "bg-destructive" : "bg-success",
          )}
          style={{ left: `${pct}%` }}
        />
      </div>
    </div>
  );
}

export default function MappingSidebar({
  showMap2d, setShowMap2d,
  showDrive, setShowDrive,
  showCamera, setShowCamera,
  showLayers, setShowLayers,
  showAudio, setShowAudio,
  showJoints, setShowJoints,
  showHand, setShowHand,
  showVacuumHand, setShowVacuumHand,
  showScript, setShowScript,
}) {
  const { t } = useI18n();

  const [loco, setLoco] = useState(null);
  const [fsmList, setFsmList] = useState([]);
  const [busyFsm, setBusyFsm] = useState(null);
  const [fsmMsg, setFsmMsg] = useState(null);
  // State updates are asynchronous, so keep a synchronous request latch too.
  // It prevents two clicks in the same render frame from sending two FSM RPCs.
  const fsmRequestInFlightRef = useRef(false);
  // Only the latest FSM request may update this sidebar. This also prevents
  // an old 15s poll from surviving a route change or a newer click.
  const fsmPollSeqRef = useRef(0);

  useEffect(() => () => {
    fsmPollSeqRef.current += 1;
  }, []);

  // Sống (không phải poll một lần như loco bên dưới) — cần thấy góc lệch cập
  // nhật liên tục để biết lúc nào robot đã đứng đủ thẳng mà bấm Walk.
  const robotRpy = useRobotStore((s) => s.data?.rpy);
  const pitchDeg = robotRpy ? robotRpy[1] * (180 / Math.PI) : null;

  // Danh sách nút tải MỘT LẦN: cấu hình tĩnh, không phải trạng thái.
  useEffect(() => {
    (async () => {
      try {
        const r = await fetch(`${resolveApiBase()}/api/locomotion/fsm/list`, { cache: "no-store" });
        if (!r.ok) return;
        const d = await r.json();
        setFsmList(d.buttons || []);
      } catch { /* backend chưa lên — không có nút, không sao */ }
    })();
  }, []);

  // (2026-08-22) Trước đây chỉ ĐỌC MỘT LẦN lúc mở trang ("không poll lặp lại
  // nữa", nhịp 700ms cũ đã bỏ) — nhưng blockedReason() bên dưới coi FSM là
  // "chưa rõ" khi fsm_age_s > 3s, mà con số đọc một lần thì tuổi CHỈ LỚN DẦN
  // ⇒ sau 3 giây mở trang, MỌI nút có điều kiện "from" bị khoá vĩnh viễn
  // (đúng lỗi người dùng báo: đang ở damp mà không bấm được Zero Torque/
  // Preparation gì cả, phải reload mới sống lại). Poll CHẬM 3s/lần — vẫn nhẹ
  // hơn hẳn nhịp 700ms cũ — vừa giữ nút đúng trạng thái theo mode thật, vừa
  // không cho dòng Mode/Armed/Vel đứng yên cả phiên. Cờ `busy` chặn request
  // chồng nhịp khi mạng chậm; lỗi một nhịp thì nhịp sau bù.
  useEffect(() => {
    let active = true;
    let busy = false;
    const tick = async () => {
      if (busy) return;
      busy = true;
      try {
        const r = await fetch(`${resolveApiBase()}/api/locomotion/status`, { cache: "no-store" });
        if (active && r.ok) setLoco(await r.json());
      } catch { /* lỡ một nhịp — nhịp sau bù */ }
      finally { busy = false; }
    };
    tick();
    const id = setInterval(tick, 3000);
    return () => { active = false; clearInterval(id); };
  }, []);

  const labelOf = useCallback((id) =>
    fsmList.find((x) => x.id === id)?.label ?? String(id), [fsmList]);

  // Nút nào không hợp lệ từ FSM hiện tại — DISABLE hẳn, không cho bấm. `from`
  // do backend cấp (FSM_BUTTONS trong drivers/locomotion.py). FSM chưa rõ/cũ
  // cũng chặn — đổi tư thế là động tác toàn thân, gửi nhầm hại hơn một cú bấm
  // phải chờ; Damp (from=null) luôn khả dụng.
  const blockedReason = useCallback((b) => {
    // Walk is already an operational locomotion state. Do not let Preparation
    // send FSM 4 backwards from any walk variant, even if an older backend or
    // cached /fsm/list response still advertises 500/501 as allowed sources.
    if (isPreparationLocked(b, loco?.fsm)) {
      return t("mapping.sidebar.requiredFsm", {
        required: labelOf(1),
        current: loco.fsm_label ?? loco.fsm,
      });
    }
    // Preparation → Walk: chặn nếu thân đang nghiêng quá WALK_TILT_MAX_DEG —
    // xem TiltGauge/comment hằng số ở trên. Kiểm tra TRƯỚC check "from" bên
    // dưới vì đây là điều kiện AN TOÀN riêng, không phải "đến từ FSM nào".
    if (b.key === "walk_ready" && pitchDeg != null && Math.abs(pitchDeg) > WALK_TILT_MAX_DEG) {
      return t("mapping.sidebar.tiltBlocked", {
        angle: Math.abs(pitchDeg).toFixed(1),
        max: WALK_TILT_MAX_DEG,
      });
    }
    if (!Array.isArray(b.from)) return null;
    const fsmKnown = loco?.fsm != null && (loco.fsm_age_s ?? 999) <= 3;
    if (!fsmKnown) return t("mapping.sidebar.currentFsmUnknown");
    if (b.from.map(Number).includes(Number(loco.fsm))) return null;
    return t("mapping.sidebar.requiredFsm", {
      required: b.from.map(labelOf).join(", "),
      current: loco.fsm_label ?? loco.fsm,
    });
  }, [loco?.fsm, loco?.fsm_age_s, loco?.fsm_label, labelOf, pitchDeg, t]);

  // Chuyển FSM là RPC bất đồng bộ ở heartbeat thread — backend có thể tự GỬI
  // LẠI tới 3 lần nếu lỡ nhịp RPC HOẶC nhận "NO REPLY"/code=3104 (xem
  // _fsm_retry_watch()/_FSM_RETRY_MAX ở drivers/locomotion.py). Đọc /fsm/result MỘT LẦN ở
  // mốc cố định (1.2s trước đây) dễ bắt trúng kết quả TẠM (rejected) của lần
  // gửi đầu, trước khi backend kịp gửi lại và thành công — người dùng thấy
  // báo lỗi dù cuối cùng vẫn chuyển được. Poll vài lần thay vì một lần —
  // KHÔNG await trong sendFsm (chỉ set busyFsm rất ngắn, không phải giữ khoá
  // nút cả thời gian poll), chỉ cập nhật fsmMsg dần cho tới khi thấy kết quả
  // CUỐI. Cũng đọc lại /status ở đây (không phải chỉ /fsm/result): trang
  // không còn poll liên tục nữa, nên dòng Mode/Armed/Vel chỉ tự cập nhật
  // đúng lúc này — ngay sau một cú bấm FSM, khi có kết quả thật để hiện.
  //
  // fsm/result báo "FSM → X" ngay khi RPC SetFsmId được CHẤP NHẬN, KHÔNG phải
  // lúc robot THẬT SỰ đã ở FSM đó — chuyển tư thế (đứng dậy, vào walk-ready…)
  // là chuyển động vật lý, có thể mất hơn 6s. Poll
  // cũ dừng cứng sau 8×750ms=6s nên có lúc dừng khi fsmMsg đã báo "→ 500" mà
  // loco.fsm đọc được vẫn là giá trị CŨ — Mode hiện sai cho tới khi có nơi
  // khác (panel Tay poll riêng, hoặc bấm D-pad) tình cờ đọc lại. Sửa: dừng
  // SỚM ngay khi loco.fsm khớp đúng fsm_id vừa gửi, còn chưa khớp thì poll
  // dài hơn (tối đa ~15s) thay vì cắt cứng ở 6s.
  const pollFsmResult = useCallback(async (targetFsmId, label, mySeq) => {
    for (let i = 0; i < 20; i++) {
      await new Promise((res) => setTimeout(res, 750));
      if (fsmPollSeqRef.current !== mySeq) return;
      try {
        const rr = await fetchWithTimeout(
          `${resolveApiBase()}/api/locomotion/fsm/result`, { cache: "no-store" }, 3000);
        const dd = await rr.json();
        if (fsmPollSeqRef.current !== mySeq) return;
        setFsmMsg(dd?.result || null);
      } catch { /* nhịp này lỡ (kể cả timeout) — nhịp sau vẫn poll tiếp */ }
      let reached = false;
      try {
        const sr = await fetchWithTimeout(
          `${resolveApiBase()}/api/locomotion/status`, { cache: "no-store" }, 3000);
        if (sr.ok) {
          const dd = await sr.json();
          if (fsmPollSeqRef.current !== mySeq) return;
          setLoco(dd);
          reached = hasReachedFsm(dd?.fsm, targetFsmId);
        }
      } catch { /* nhịp này lỡ (kể cả timeout) — nhịp sau vẫn poll tiếp */ }
      // loco.fsm đã khớp FSM đích: transition THẬT SỰ xong rồi (khác fsmMsg
      // chỉ báo lúc RPC được chấp nhận) — dừng ngay, khỏi poll thêm vô ích.
      if (reached) {
        if (fsmPollSeqRef.current !== mySeq) return;
        setFsmMsg(null);
        toast.success(t("mapping.sidebar.fsmReached", { label }));
        return;
      }
    }
    // Hết 20 lần (~15s) mà robot vẫn không xác nhận đạt FSM đích — PHẢI báo
    // rõ ràng thay vì lặng lẽ bỏ cuộc (đúng vấn đề người vận hành phản ánh:
    // gửi lệnh rồi không biết có chuyện gì xảy ra hay không).
    if (fsmPollSeqRef.current === mySeq) {
      toast.error(t("mapping.sidebar.fsmNoConfirm", { label }));
    }
  }, [t]);

  // Dangerous FSM changes run only from the confirmation action.
  const [pendingDangerFsm, setPendingDangerFsm] = useState(null);
  // Let the operator explicitly take over when another tab owns the lock.
  const [pendingTakeOver, setPendingTakeOver] = useState(null); // { b, idleS } | null

  const doSendFsm = useCallback(async (b) => {
    // The button is disabled for the current FSM, but keep this guard here for
    // stale renders, dialog confirmations, and programmatic handler calls.
    if (isCurrentFsmButton(b, loco?.fsm) || fsmRequestInFlightRef.current) return;
    fsmRequestInFlightRef.current = true;
    const mySeq = ++fsmPollSeqRef.current;
    setBusyFsm(b.id);
    setFsmMsg(null);
    try {
      const r = await fetchWithTimeout(`${resolveApiBase()}/api/locomotion/fsm`, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...operatorHeaders() },
        body: JSON.stringify({ fsm_id: b.id }),
      }, FSM_TIMEOUT_MS);
      const d = await r.json().catch(() => null);
      if (!d?.ok) {
        const msg = d?.error || t("mapping.sidebar.cannotChangeFsm");
        setFsmMsg(msg);
        if (d?.locked) {
          setPendingTakeOver({ b, idleS: d.owner_idle_s ?? 0 });
        } else {
          toast.error(msg);
        }
      } else {
        toast(t("mapping.sidebar.fsmSent", { label: b.label }));
        pollFsmResult(b.id, b.label, mySeq); // không await — chỉ poll lệnh mới nhất
      }
    } catch (e) {
      // AbortError = FSM_TIMEOUT_MS trôi qua mà backend chưa trả lời gì —
      // đây chính là ca "treo UI" người vận hành báo: giờ luôn kết thúc rõ
      // ràng trong FSM_TIMEOUT_MS thay vì đợi fetch() vô thời hạn.
      const msg = e.name === "AbortError"
        ? t("mapping.sidebar.fsmTimeout", { label: b.label, s: FSM_TIMEOUT_MS / 1000 })
        : (e.message || String(e));
      setFsmMsg(msg);
      toast.error(msg);
    } finally {
      fsmRequestInFlightRef.current = false;
      setBusyFsm(null);
    }
  }, [loco?.fsm, pollFsmResult, t]);

  const sendFsm = useCallback((b) => {
    if (isCurrentFsmButton(b, loco?.fsm) || fsmRequestInFlightRef.current) return;
    // Nút bị chặn vẫn bấm được (không disabled) để hiện toast rõ lý do — thay vì
    // im lặng vì disabled không kích onClick.
    const reason = blockedReason(b);
    if (reason) {
      setFsmMsg(t("mapping.sidebar.cannotSend", { reason }));
      toast.error(t("mapping.sidebar.fsmBlocked", { label: b.label, reason }));
      return;
    }
    // Zero Torque xả hết mô-men: robot đang đứng sẽ ĐỔ. Bắt xác nhận qua
    // AlertDialog (pendingDangerFsm) thay vì gửi thẳng.
    if (b.danger) { setPendingDangerFsm(b); return; }
    doSendFsm(b);
  }, [blockedReason, doSendFsm, loco?.fsm, t]);

  const takeControlAndRetry = useCallback(async () => {
    const pending = pendingTakeOver;
    setPendingTakeOver(null);
    if (!pending) return;
    try {
      const r = await fetchWithTimeout(`${resolveApiBase()}/api/locomotion/operator/take_over`, {
        method: "POST", headers: operatorHeaders(),
      }, 5000);
      const d = await r.json().catch(() => null);
      if (!d?.ok) { toast.error(d?.error || t("mapping.sidebar.cannotChangeFsm")); return; }
      toast(t("mapping.sidebar.tookControl"));
      doSendFsm(pending.b);
    } catch (e) {
      toast.error(e.message || String(e));
    }
  }, [pendingTakeOver, doSendFsm, t]);

  return (
    <aside className="w-72 shrink-0 overflow-y-auto border-l border-border bg-background p-3 custom-scroll">
      <Accordion type="multiple" defaultValue={["fsm", "battery", "pose", "layers"]}
        className="w-full space-y-0.5">
      {/* Trạng thái robot: FSM */}
        <AccordionItem value="fsm" className={SIDEBAR_ACCORDION.level1Item}>
          <AccordionTrigger className={SIDEBAR_ACCORDION.level1Trigger}>
            FSM
          </AccordionTrigger>
          <AccordionContent className={SIDEBAR_ACCORDION.level1Content}>
        <div className="space-y-1 text-xs">
          {loco?.ready ? (
            <>
              <Row
                label={t("mapping.sidebar.mode")}
                value={`${loco.fsm ?? "—"} · ${loco.fsm_label ?? "—"}`}
                tone={loco.fsm_ok ? "text-success" : "text-warning"}
              />
              <Row
                label={t("mapping.sidebar.armed")}
                value={loco.armed ? t("common.on") : t("common.off")}
                tone={loco.armed ? "text-warning" : "text-muted-foreground"}
              />
              <Row
                label={t("mapping.sidebar.velocity")}
                value={`${(loco.vx ?? 0).toFixed(2)} m/s · ${(loco.omega ?? 0).toFixed(2)} rad/s`}
              />
            </>
          ) : (
            <Row label={t("mapping.sidebar.mode")} value={loco?.error ? t("mapping.sidebar.error") : "—"} tone="text-muted-foreground" />
          )}

          {pitchDeg != null && (
            <div className="mt-2 border-t border-border/60 pt-2">
              <TiltGauge pitchDeg={pitchDeg} maxDeg={WALK_TILT_MAX_DEG} t={t} />
            </div>
          )}

          {fsmList.length > 0 && (
            <div className="mt-2 space-y-1.5 border-t border-border/60 pt-2">
              <div className="grid grid-cols-2 gap-1.5">
                {fsmList.map((b) => {
                  const active = isCurrentFsmButton(b, loco?.fsm);
                  const blocked = blockedReason(b);
                  const tip = blocked ? `${b.desc} — ${blocked}` : b.desc;
                  return (
                    <Tooltip key={b.id}>
                      <TooltipTrigger asChild>
                        <span tabIndex={0}>
                      <Button
                        variant="ghost"
                        type="button"
                        disabled={active || !!blocked || busyFsm !== null || !loco?.ready}
                        onClick={() => sendFsm(b)}
                        className={cn(
                          "h-auto w-full min-w-0 max-w-full overflow-hidden text-ellipsis rounded-sm px-1.5 py-1 text-[11px] font-medium transition-colors disabled:cursor-not-allowed disabled:bg-transparent disabled:text-muted-foreground/40 disabled:opacity-100 disabled:hover:bg-transparent disabled:hover:text-muted-foreground/40",
                          active
                            ? "bg-foreground font-semibold text-background shadow-sm hover:bg-foreground hover:text-background"
                            : blocked
                              ? "cursor-not-allowed bg-muted/20 text-muted-foreground/50 hover:bg-muted/30 hover:text-muted-foreground/60"
                              : b.danger
                                ? "bg-destructive/10 text-destructive hover:bg-destructive/20 hover:text-destructive"
                                : "bg-muted/40 text-foreground/85 hover:bg-foreground/10 hover:text-foreground",
                        )}
                      >
                        {busyFsm === b.id ? "…" : b.label}
                      </Button>
                        </span>
                      </TooltipTrigger>
                      <TooltipContent className="max-w-[240px] text-[11px] leading-snug">
                        {tip}
                      </TooltipContent>
                    </Tooltip>
                  );
                })}
              </div>
              {fsmMsg && (
                <p className="text-[10px] leading-snug text-foreground/75">{fsmMsg}</p>
              )}
            </div>
          )}
        </div>
          </AccordionContent>
        </AccordionItem>

        {/* Pin — luôn hiện sẵn ngay dưới FSM (cùng lý do: cần nhìn liên tục
            lúc vận hành), xem docstring đầu file. BatteryPanel tự poll, không
            cần props. */}
        <AccordionItem value="battery" className={SIDEBAR_ACCORDION.level1Item}>
          <Tooltip>
            <TooltipTrigger asChild>
              <AccordionTrigger className={SIDEBAR_ACCORDION.level1Trigger}>
                {t("mapping.sidebar.battery")}
              </AccordionTrigger>
            </TooltipTrigger>
            <TooltipContent className="text-[11px] leading-snug">
              {t("mapping.battery.tooltip")}
            </TooltipContent>
          </Tooltip>
          <AccordionContent className={SIDEBAR_ACCORDION.level1Content}>
            <BatteryPanel />
          </AccordionContent>
        </AccordionItem>

        {/* Pose — luôn hiện sẵn ngay dưới FSM, cùng lý do trên. PosePanel tự
            poll (ODOM + IMU qua useRobotStore), không cần props. */}
        <AccordionItem value="pose" className={SIDEBAR_ACCORDION.level1Item}>
          <AccordionTrigger className={SIDEBAR_ACCORDION.level1Trigger}>
            Pose
          </AccordionTrigger>
          <AccordionContent className={SIDEBAR_ACCORDION.level1Content}>
            <PosePanel />
          </AccordionContent>
        </AccordionItem>

        <AccordionItem value="layers" className={SIDEBAR_ACCORDION.level1Item}>
          <AccordionTrigger className={SIDEBAR_ACCORDION.level1Trigger}>
            {t("mapping.layers")}
          </AccordionTrigger>
          <AccordionContent className={SIDEBAR_ACCORDION.level1Content}>
        <div className="space-y-2.5">
          {/* Mọi panel đều nút bấm mở/đóng, không Toggle — "hiện/ẩn cả khung"
              gần với hành động mở panel hơn là bật/tắt một lớp hiển thị. Độc
              lập với nhau: đóng cái này không ảnh hưởng cái khác.
              "Điều khiển" gộp cả đi bộ (DriveControl) và cử chỉ tay
              (ArmControl) — hai driver riêng ở backend nhưng một panel ở đây. */}
          <div className="grid grid-cols-2 gap-1.5">
            <PanelButton label="Map 2D" active={showMap2d} onClick={() => setShowMap2d((v) => !v)} />
            <PanelButton label={t("mapping.controlsPanel")} active={showDrive} onClick={() => setShowDrive((v) => !v)} />
            <PanelButton label={t("mapping.cameraPanel")} active={showCamera} onClick={() => setShowCamera((v) => !v)} />
            <PanelButton label={t("mapping.displayLayers")} active={showLayers} onClick={() => setShowLayers((v) => !v)} />
            <PanelButton label={t("mapping.audioPanel")} active={showAudio} onClick={() => setShowAudio((v) => !v)} />
            <PanelButton label={t("mapping.armJointsPanel")} active={showJoints} onClick={() => setShowJoints((v) => !v)} />
            <PanelButton label={t("mapping.inspireHandPanel")} active={showHand} onClick={() => setShowHand((v) => !v)} />
            <PanelButton label={t("mapping.vacuumHandPanel")} active={showVacuumHand} onClick={() => setShowVacuumHand((v) => !v)} />
            <PanelButton label={t("mapping.scriptsPanel")} active={showScript} onClick={() => setShowScript((v) => !v)} />
          </div>

        </div>
          </AccordionContent>
        </AccordionItem>
      </Accordion>

      {/* Confirm dangerous commands before sending their RPC. */}
      <AlertDialog
        open={pendingDangerFsm !== null}
        onOpenChange={(open) => { if (!open) setPendingDangerFsm(null); }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t("mapping.sidebar.dangerConfirmTitle")}</AlertDialogTitle>
            <AlertDialogDescription className="whitespace-pre-line">
              {pendingDangerFsm && t("mapping.sidebar.dangerConfirm", {
                label: pendingDangerFsm.label, description: pendingDangerFsm.desc,
              })}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t("mapping.sidebar.confirmCancel")}</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => { doSendFsm(pendingDangerFsm); setPendingDangerFsm(null); }}
            >
              {t("mapping.sidebar.confirmContinue")}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      <AlertDialog
        open={pendingTakeOver !== null}
        onOpenChange={(open) => { if (!open) setPendingTakeOver(null); }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t("mapping.sidebar.takeOverTitle")}</AlertDialogTitle>
            <AlertDialogDescription className="whitespace-pre-line">
              {pendingTakeOver && t("mapping.sidebar.takeOverConfirm", {
                label: pendingTakeOver.b.label, idleS: pendingTakeOver.idleS,
              })}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t("mapping.sidebar.confirmCancel")}</AlertDialogCancel>
            <AlertDialogAction onClick={takeControlAndRetry}>
              {t("mapping.sidebar.takeOverAction")}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </aside>
  );
}
