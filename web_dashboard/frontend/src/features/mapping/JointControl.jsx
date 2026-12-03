"use client";

/**
 * JointControl.jsx — nội dung panel "Khớp tay" (điều khiển TỪNG khớp tay
 * thời gian thực qua backend/drivers/joint_control.py, rt/arm_sdk) trong
 * MappingViewer3D.
 *
 * Mỗi khớp = giá trị góc chỉ đọc + hai nút −/+ (bước 0.01 rad). Không cho
 * nhập trực tiếp để tránh gửi nhầm một giá trị lớn trong lúc sửa số. Hiện CẢ
 * HAI tay cùng lúc (hai cột Trái/Phải cạnh nhau) — không tab, theo yêu cầu
 * khỏi phải bấm chuyển qua lại.
 *
 * KHÁC ArmControl.jsx (cử chỉ dựng sẵn — một lệnh chạy xong tự thả tay):
 * Engage() ở đây khoá cứng tay vào đúng tư thế hiện tại rồi GIỮ NGUYÊN tới
 * khi Release() — gõ số trong lúc đó đổi target ngay (gửi sau khi ngừng gõ
 * ~300ms, không cần Enter), backend tự làm mượt tốc độ đi tới.
 *
 * CẢNH BÁO ĐO ĐƯỢC TRỰC TIẾP (không phải suy đoán): trong lúc đang Engage,
 * FSM hiển thị ở nơi khác (sidebar, D-pad đi bộ) có thể đứng/cũ — subscriber
 * tốc độ cao (~1000Hz) của tính năng này chiếm tải, đo được RPC đọc FSM của
 * phần đi bộ mất hẳn khả năng cập nhật trong suốt lúc engaged (15s liền
 * không đọc được lần nào, phục hồi ngay sau Release). KHÔNG Engage trong
 * lúc đang đi bộ hoặc cần FSM đáng tin cậy cho việc khác.
 *
 * EO (waist, 12-14): LUÔN ở chế độ GIỮ (hold tại góc đo được lúc Engage) —
 * không có ô nhập góc/target. Chỉnh được kp/kd (độ cứng/giảm chấn) của việc
 * giữ đó qua /api/joints/waist_gains — tăng kp nếu eo cảm giác lỏng, tăng kd
 * cùng lúc để khỏi rung/lắc (xem comment ArmJointController.set_waist_gains()
 * trong backend/drivers/g1sdk/joint_controller.py).
 *
 * TƯ THẾ ĐÃ LƯU: lưu góc cả 14 khớp tay vào tên bất kỳ — DÙNG CHUNG file
 * poses.json với arm_ctrl (~/.config/arm_ctrl/poses.json, xem P5 trong
 * joint_control.py), không mất khi tải lại trang, thấy chung với TUI của
 * arm_ctrl. "Đi tới" nội suy mượt cả bộ cùng lúc (khác gõ tay từng ô, dùng
 * go_pose() ở backend). Chỉ lưu/đi tới được lúc đang Engage.
 *
 * (Đã BỎ tính năng "Bám thùng" — không dùng tới, xem lịch sử nếu cần khôi phục.)
 *
 * (2026-08-19) "Giải IK theo thùng detect" (solveIkFromDetectedBox) — lấy
 * pose FoundationPose đang track, đổi sang hệ world qua
 * resolveFoundationPoseWorld() (@/features/pose/scene/lib/foundationPoseWorld.js
 * — CÙNG hàm FoundationPoseObject3D.jsx dùng để vẽ thùng trên scene Mapping,
 * nên điểm gắp tính ra luôn khớp vị trí thùng thật hiện trên màn hình), giải
 * IK y hệt armIk.js (cùng logic ArmIkPage.jsx dùng), rồi CHỈ HIỂN THỊ góc
 * từng khớp + sai số — bấm nút "Giải IK theo thùng detect" KHÔNG tự Engage,
 * KHÔNG tự gửi lệnh xuống tay. Áp dụng thật thì bấm nút "Áp dụng nghiệm IK
 * xuống tay thật" RIÊNG (applyIkPreview, chỉ bấm được lúc đang Engage) — vẫn
 * cần người dùng TỰ bấm, không có đường tắt tự động nào gửi lệnh thay.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Crosshair, Lock, LockOpen, Minus, Navigation2, Plus, Save, Trash2 } from "lucide-react";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { Input } from "@/components/ui/input";
import usePerceptionSensors from "@/features/pose/hooks/usePerceptionSensors";
import { useSharedBoxTargetSizeInputs } from "@/core/robot/boxTargetSize";
import { resolveFoundationPoseWorld, quaternionToRotationMatrix } from "@/features/pose/scene/lib/foundationPoseWorld";
import { useIkPreviewStore } from "@/core/robot/ikPreviewStore";
import {
  ARM_IK_JOINTS,
  ARM_IK_LABELS,
  armTargetsOutsideReach,
  rpyFromRotation,
  solveBoxGripIk,
} from "@/features/arm-ik/armIk";

// CHỈ poll trong lúc busy (engage()/release() đang ramp weight ở backend)
// HOẶC đang engaged (để ô số bám vị trí đo được thật) — đứng yên/chưa mở
// panel thì không poll gì cả, giữ đúng nguyên tắc đã chốt cho cả trang này.
const POLL_MS = 500;

const LEFT_IDS = [15, 16, 17, 18, 19, 20, 21];
const RIGHT_IDS = [22, 23, 24, 25, 26, 27, 28];
const WAIST_IDS = [12, 13, 14];
const DEFAULT_LIMITS = [-3.14, 3.14];
const RAD_TO_DEG = 180 / Math.PI;

// Chỉ để giới hạn ô nhập trên UI — backend (g1sdk/constants.py's
// WAIST_GAIN_KP_MAX/KD_MAX) mới là nơi kẹp thật, giữ 2 số này khớp nhau.
const WAIST_GAIN_KP_MAX = 300;
const WAIST_GAIN_KD_MAX = 30;

function clampTo(lo, hi, v) {
  if (!Number.isFinite(v)) return lo;
  return Math.max(lo, Math.min(hi, v));
}

/** Thanh hiển thị MỘT khớp eo — CHỈ XEM (eo không nhận target, xem đầu file).
 * Chấm cyan = góc đo được thật (measured); vạch hổ phách = vị trí đang bị
 * backend ép giữ (hold, joint_controller.py ghi đè mỗi tick). Hai dấu lệch xa
 * nhau là dấu hiệu firmware không giữ đúng góc đã khoá — tăng kp/kd bên dưới
 * nếu vậy. */
function WaistBar({ label, measured, hold, limits }) {
  const [lo, hi] = limits || [-3.14, 3.14];
  const toPct = (v) => (typeof v === "number" ? Math.max(0, Math.min(100, ((v - lo) / (hi - lo)) * 100)) : null);
  const mPct = toPct(measured);
  const hPct = toPct(hold);
  return (
    <div className="space-y-0.5">
      <div className="flex items-center justify-between text-[10px] font-medium text-muted-foreground">
        <span>{label}</span>
        <span className="font-mono-tabular font-semibold text-foreground">
          {typeof measured === "number" ? `${measured.toFixed(2)} rad` : "—"}
        </span>
      </div>
      <div className="relative h-2 rounded-full bg-muted/40">
        <div className="absolute inset-y-0 left-1/2 w-px -translate-x-1/2 bg-border" />
        {hPct != null && (
          <div
            title={`Vị trí giữ (hold): ${hold.toFixed(2)} rad`}
            className="absolute top-1/2 h-2.5 w-0.5 -translate-x-1/2 -translate-y-1/2 bg-warning/70"
            style={{ left: `${hPct}%` }}
          />
        )}
        {mPct != null && (
          <div
            title={`Đo được: ${measured.toFixed(2)} rad`}
            className="absolute top-1/2 size-2 -translate-x-1/2 -translate-y-1/2 rounded-full bg-primary"
            style={{ left: `${mPct}%` }}
          />
        )}
      </div>
    </div>
  );
}

/** Hai ô Kp/Kd (áp dụng cho CẢ 3 khớp eo cùng lúc, backend dùng một cặp gain
 * chung — không phải per-joint) + nút Đặt. KHÔNG auto-gửi lúc gõ (khác
 * JointField) — đổi độ cứng khớp đang chịu tải cả thân trên nên chốt bằng nút
 * bấm rõ ràng, tránh gửi nửa số lúc đang gõ dở (vd "1" của "150"). */
function WaistGainControl({ gains, disabled, onApply }) {
  const [kp, setKp] = useState("");
  const [kd, setKd] = useState("");
  useEffect(() => {
    if (kp === "" && typeof gains?.kp === "number") setKp(gains.kp.toFixed(1));
    if (kd === "" && typeof gains?.kd === "number") setKd(gains.kd.toFixed(1));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gains?.kp, gains?.kd]);
  const applied = typeof gains?.kp === "number" && typeof gains?.kd === "number"
    ? `${gains.kp.toFixed(1)} / ${gains.kd.toFixed(1)}`
    : "—";
  return (
    <div className="space-y-1">
      <p className="text-[10px] text-muted-foreground">Kp / Kd giữ eo (đang áp dụng: {applied})</p>
      <div className="flex items-center gap-1.5">
        <Input
          type="number" step="1" min={0} max={WAIST_GAIN_KP_MAX}
          value={kp} disabled={disabled}
          onChange={(e) => setKp(e.target.value)}
          placeholder="Kp"
          className="h-auto w-full rounded border border-warning bg-warning/10 px-1.5 py-1
                     text-right font-mono-tabular text-xs font-semibold text-foreground
                     disabled:cursor-not-allowed disabled:border-input disabled:bg-muted disabled:text-muted-foreground disabled:opacity-100"
        />
        <Input
          type="number" step="0.5" min={0} max={WAIST_GAIN_KD_MAX}
          value={kd} disabled={disabled}
          onChange={(e) => setKd(e.target.value)}
          placeholder="Kd"
          className="h-auto w-full rounded border border-warning bg-warning/10 px-1.5 py-1
                     text-right font-mono-tabular text-xs font-semibold text-foreground
                     disabled:cursor-not-allowed disabled:border-input disabled:bg-muted disabled:text-muted-foreground disabled:opacity-100"
        />
        <Button
          variant="ghost"
          type="button"
          disabled={disabled}
          onClick={() => onApply(
            clampTo(0, WAIST_GAIN_KP_MAX, parseFloat(kp)),
            clampTo(0, WAIST_GAIN_KD_MAX, parseFloat(kd)),
          )}
          className="h-auto shrink-0 rounded-sm bg-foreground px-2 py-1
                     text-[11px] font-semibold text-background
                     transition-colors hover:bg-foreground hover:text-background
                     disabled:cursor-not-allowed disabled:bg-muted disabled:text-muted-foreground disabled:opacity-40"
        >
          Đặt
        </Button>
      </div>
    </div>
  );
}

/** Một khớp: nhãn + giá trị chỉ đọc, chỉ thay đổi bằng nút −/+ 0.01 rad. */
function JointField({ id, info, text, onStep, disabled }) {
  const [lo, hi] = info?.limits || DEFAULT_LIMITS;
  const value = Number.parseFloat(text);
  const current = Number.isFinite(value)
    ? value
    : (info?.target ?? info?.measured ?? 0);
  const step = (delta) => {
    const next = clampTo(lo, hi, Math.round((current + delta) * 100) / 100);
    onStep(id, next);
  };
  return (
    <div className="flex flex-col gap-0.5">
      <label className="block truncate text-[10px] text-muted-foreground">
        {info?.label || id}
      </label>
      <div className="flex items-stretch gap-1">
        <Button
          type="button"
          variant="outline"
          disabled={disabled || current <= lo}
          onClick={() => step(-0.01)}
          aria-label={`Giảm ${info?.label || id} 0.01 rad`}
          className="h-auto shrink-0 px-2 py-1"
        >
          <Minus />
        </Button>
        <Input
          value={Number.isFinite(value) ? value.toFixed(2) : "—"}
          disabled
          aria-label={`${info?.label || id}, không cho nhập trực tiếp`}
          className="h-auto min-w-0 flex-1 cursor-default px-1 py-1 text-center
                     font-mono-tabular text-xs font-semibold disabled:opacity-100"
        />
        <Button
          type="button"
          variant="outline"
          disabled={disabled || current >= hi}
          onClick={() => step(0.01)}
          aria-label={`Tăng ${info?.label || id} 0.01 rad`}
          className="h-auto shrink-0 px-2 py-1"
        >
          <Plus />
        </Button>
      </div>
    </div>
  );
}

/** Xem trước nghiệm IK một bên tay — CHỈ HIỂN THỊ (không ghi vào ô nào, không
 * gửi lệnh gì) — sai số vị trí + góc từng khớp (độ), để đối chiếu tay trước
 * khi tự gõ áp dụng nếu muốn. */
function IkPreviewSide({ label, jointIds, solution }) {
  if (!solution) return null;
  return (
    <div className="min-w-0 space-y-0.5">
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-x-2 gap-y-0.5 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
        <span className="shrink-0">{label}</span>
        <span className="shrink-0 font-mono-tabular normal-case text-foreground/85">
          {(solution.positionErrorM * 1000).toFixed(1)} mm
          {!solution.success && " · chưa hội tụ"}
        </span>
      </div>
      <div className="grid grid-cols-1 gap-x-2 gap-y-0.5 text-[10px] min-[420px]:grid-cols-2">
        {jointIds.map((id, i) => (
          <div key={id} className="flex min-w-0 justify-between gap-1">
            <span className="min-w-0 truncate font-medium text-muted-foreground">{ARM_IK_LABELS[i]}</span>
            <span className="shrink-0 font-mono-tabular font-semibold text-foreground/85">
              {(solution.q[i] * RAD_TO_DEG).toFixed(1)}°
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

export default function JointControl({ bodyJoints }) {
  const [status, setStatus] = useState(null);
  const [unloadBusy, setUnloadBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [inputText, setInputText] = useState({}); // id -> chuỗi đang gõ
  const [poses, setPoses] = useState({});         // tên -> {id: góc}
  const [newPoseName, setNewPoseName] = useState("");
  const pollRef = useRef(null);

  // "Giải IK theo thùng detect" — CHỈ TÍNH VÀ XEM TRƯỚC (không tự Engage,
  // không tự gửi lệnh xuống tay) — lấy pose FoundationPose đang track, đổi
  // sang hệ world CÙNG hệ robot mesh/thùng detect đang vẽ trên scene Mapping
  // (resolveFoundationPoseWorld(), DÙNG CHUNG với FoundationPoseObject3D.jsx —
  // xem docstring foundationPoseWorld.js: TRƯỚC ĐÂY dùng foundationPoseToTorso()
  // là phép tính RIÊNG cho mô phỏng tĩnh của ArmIkPage, lệch với thùng vẽ thật
  // trên Mapping), rồi giải IK y hệt cách ArmIkPage.jsx làm. Muốn áp dụng thật
  // thì tự gõ lại góc vào ô bên dưới (Engage trước) — không có đường tắt tự động.
  const { data: perception } = usePerceptionSensors();
  const [sizeInputs] = useSharedBoxTargetSizeInputs();
  const [ikPreview, setIkPreview] = useState(null); // {left, right, outOfReach} | {error} | null
  const [ikPreviewBusy, setIkPreviewBusy] = useState(false);
  const setPreview = useIkPreviewStore((s) => s.setPreview);
  const clearPreview = useIkPreviewStore((s) => s.clear);

  // Rời panel (đóng "Khớp tay") thì tự tắt hình preview trên robot mesh —
  // khỏi để lại hình tay "đóng băng" theo nghiệm cũ sau khi không còn ai
  // xem/chỉnh ở đây nữa.
  useEffect(() => clearPreview, [clearPreview]);

  const solveIkFromDetectedBox = useCallback(async () => {
    setIkPreviewBusy(true);
    setIkPreview(null);
    try {
      const r = await fetch(`${resolveApiBase()}/api/perception/foundationpose/pose`, { cache: "no-store" });
      const pose = await r.json();
      const world = resolveFoundationPoseWorld(pose, bodyJoints, perception?.d435i?.mount);
      if (!world) {
        setIkPreview({
          error: pose?.running ? "Thiếu dữ liệu mount camera (perception chưa tải xong)" : "FoundationPose chưa track vật thể nào (running=false)",
        });
        clearPreview();
        return;
      }
      const boxSize = sizeInputs.map(Number);
      const boxRpy = rpyFromRotation(quaternionToRotationMatrix(world.quaternion));
      // armMode:"open" — giống ArmIkPage.jsx's chế độ mặc định (giữ khoảng hở
      // OPEN_GRIP_CLEARANCE_M quanh thùng). Không seed initialRobotAngles vì
      // đây là nút bấm 1 lần, không phải giải liên tục như bên Arm IK.
      const { gripTargets, solutions } = solveBoxGripIk({
        boxPosition: world.position, boxRpy, boxSize, armMode: "open",
      });
      const outOfReach = armTargetsOutsideReach(gripTargets);
      const { left, right } = solutions;
      setIkPreview({ left, right, outOfReach });
      // Vẽ đè lên robot mesh + điểm gắp/xương tay ở scene 3D chính
      // (MappingViewer3D.jsx qua IkPreviewOverlay3D.jsx) — CHỈ hình vẽ, không
      // đụng gì tới tay thật.
      const armAngles = {};
      ARM_IK_JOINTS.left.forEach((id, i) => { armAngles[id] = left.q[i]; });
      ARM_IK_JOINTS.right.forEach((id, i) => { armAngles[id] = right.q[i]; });
      setPreview({ armAngles, gripTargets, solutions });
    } catch (e) {
      setIkPreview({ error: String(e?.message || e) });
      clearPreview();
    } finally {
      setIkPreviewBusy(false);
    }
  }, [perception, bodyJoints, sizeInputs, setPreview, clearPreview]);

  const fetchStatus = useCallback(async () => {
    try {
      const r = await fetch(`${resolveApiBase()}/api/joints/status`, { cache: "no-store" });
      if (r.ok) { setStatus(await r.json()); return; }
    } catch { /* mất một nhịp — nhịp poll sau (nếu có) bù, không sao */ }
  }, []);

  // Danh sách tư thế đã lưu — chỉ đọc file JSON ở backend, không liên quan
  // engage/DDS, nên tải MỘT LẦN lúc mở panel là đủ (tự tải lại sau mỗi lần
  // lưu/xoá/đi tới, không cần poll nền).
  const fetchPoses = useCallback(async () => {
    try {
      const r = await fetch(`${resolveApiBase()}/api/joints/poses`, { cache: "no-store" });
      if (r.ok) { const d = await r.json(); setPoses(d.poses || {}); }
    } catch { /* backend chưa lên — danh sách trống, không sao */ }
  }, []);

  useEffect(() => { fetchStatus(); fetchPoses(); }, [fetchStatus, fetchPoses]);

  useEffect(() => {
    if (!status?.busy && !status?.engaged && !unloadBusy) return undefined;
    let active = true;
    const tick = async () => {
      await fetchStatus();
      if (active) pollRef.current = setTimeout(tick, POLL_MS);
    };
    pollRef.current = setTimeout(tick, POLL_MS);
    return () => { active = false; clearTimeout(pollRef.current); };
  }, [status?.busy, status?.engaged, unloadBusy, fetchStatus]);

  const confirmUnloaded = useCallback(async () => {
    setUnloadBusy(true);
    setMsg(null);
    try {
      const response = await fetch(`${resolveApiBase()}/api/joints/payload/unloaded`, { method: "POST" });
      const result = await response.json();
      if (!result?.ok) setMsg(result?.error || "Chưa đổi được sang chế độ không thùng");
    } catch (error) {
      setMsg(error.message || String(error));
    } finally {
      setUnloadBusy(false);
      fetchStatus();
    }
  }, [fetchStatus]);

  // Đồng bộ target/measured mới từ backend vào các ô sau Engage, goto pose,
  // pose-target và ramp từng khớp. Giá trị chỉ đọc nên luôn phản ánh target
  // mới nhất từ backend, không còn trạng thái nhập dở cần bảo vệ khỏi polling.
  useEffect(() => {
    if (!status?.joints) return;
    setInputText((prev) => {
      let changed = false;
      const next = { ...prev };
      for (const id of [...LEFT_IDS, ...RIGHT_IDS]) {
        const info = status.joints[String(id)];
        const v = info?.target ?? info?.measured;
        if (typeof v === "number") {
          const formatted = v.toFixed(2);
          if (next[id] !== formatted) { next[id] = formatted; changed = true; }
        }
      }
      return changed ? next : prev;
    });
  }, [status?.joints]);

  useEffect(() => {
    if (!status?.engaged) setInputText({});
  }, [status?.engaged]);

  const engage = useCallback(async () => {
    setMsg(null);
    try {
      const r = await fetch(`${resolveApiBase()}/api/joints/engage`, { method: "POST" });
      const d = await r.json().catch(() => null);
      if (!d?.ok) setMsg(d?.error || "không engage được");
    } catch (e) { setMsg(e.message || String(e)); }
    fetchStatus();
  }, [fetchStatus]);

  const release = useCallback(async () => {
    setMsg(null);
    try {
      const r = await fetch(`${resolveApiBase()}/api/joints/release`, { method: "POST" });
      const d = await r.json().catch(() => null);
      if (!d?.ok) setMsg(d?.error || "không release được");
    } catch (e) { setMsg(e.message || String(e)); }
    fetchStatus();
  }, [fetchStatus]);

  const savePose = useCallback(async () => {
    const name = newPoseName.trim();
    if (!name) return;
    setMsg(null);
    try {
      const r = await fetch(`${resolveApiBase()}/api/joints/poses`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
      const d = await r.json().catch(() => null);
      if (!d?.ok) setMsg(d?.error || "không lưu được tư thế");
      else setNewPoseName("");
    } catch (e) { setMsg(e.message || String(e)); }
    fetchPoses();
  }, [newPoseName, fetchPoses]);

  const deletePose = useCallback(async (name) => {
    try {
      await fetch(`${resolveApiBase()}/api/joints/poses/${encodeURIComponent(name)}`, { method: "DELETE" });
    } catch { /* danh sách tự tải lại ngay dưới, không có gì để chờ thêm */ }
    fetchPoses();
  }, [fetchPoses]);

  const gotoPose = useCallback(async (name) => {
    setMsg(null);
    try {
      const r = await fetch(`${resolveApiBase()}/api/joints/poses/goto`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
      const d = await r.json().catch(() => null);
      if (!d?.ok) setMsg(d?.error || "không đi tới được tư thế");
      else {
        // Phản hồi tức thì theo pose đã chọn; các nhịp status tiếp theo sẽ
        // thay bằng target thực trong lúc ramp và giá trị cuối từ backend.
        const selected = poses[name] || {};
        setInputText((prev) => {
          const next = { ...prev };
          for (const id of [...LEFT_IDS, ...RIGHT_IDS]) {
            const value = selected[String(id)] ?? selected[id];
            if (typeof value === "number") next[id] = value.toFixed(2);
          }
          return next;
        });
      }
    } catch (e) { setMsg(e.message || String(e)); }
    fetchStatus();
  }, [fetchStatus, poses]);

  const sendTarget = useCallback(async (id, q) => {
    try {
      const r = await fetch(`${resolveApiBase()}/api/joints/target`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ joint_id: id, q }),
      });
      const d = await r.json().catch(() => null);
      setMsg(d?.ok ? null : (d?.error || `không đặt được khớp ${id}`));
    } catch (e) { setMsg(e.message || String(e)); }
  }, []);

  const stepJoint = useCallback((id, nextValue) => {
    const info = status?.joints?.[String(id)];
    const [lo, hi] = info?.limits || DEFAULT_LIMITS;
    const q = clampTo(lo, hi, nextValue);
    setInputText((prev) => ({ ...prev, [id]: q.toFixed(2) }));
    sendTarget(id, q);
  }, [status?.joints, sendTarget]);

  const applyWaistGains = useCallback(async (kp, kd) => {
    if (!Number.isFinite(kp) || !Number.isFinite(kd)) { setMsg("kp/kd không hợp lệ"); return; }
    setMsg(null);
    try {
      const r = await fetch(`${resolveApiBase()}/api/joints/waist_gains`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kp, kd }),
      });
      const d = await r.json().catch(() => null);
      if (!d?.ok) setMsg(d?.error || "không đặt được kp/kd eo");
    } catch (e) { setMsg(e.message || String(e)); }
    fetchStatus();
  }, [fetchStatus]);

  const engaged = !!status?.engaged;
  const busy = !!status?.busy;
  const engageBlocked = !status?.ready || busy || status?.fsm_ok !== true;

  // "Áp dụng nghiệm IK" — CHỈ bấm được khi đang Engage. (2026-08-20) ĐÃ SỬA:
  // trước đây gọi sendTarget() 14 lần rời rạc (mỗi khớp tự ramp riêng, tới
  // đích LỆCH NHỊP nhau — không phải "đi tới" mượt) — giờ gọi ĐÚNG MỘT
  // /api/joints/pose-target (goto_targets() ở backend, dùng chung
  // ArmJointController.go_pose() với "Đi tới" tư thế đã lưu VÀ với ArmIkPage.jsx's
  // startMotion()) để cả các khớp ĐANG GIẢI (controlledJointIds) bắt đầu/kết
  // thúc CÙNG một nhịp S-curve — khớp không giải (vd wrist pitch) giữ nguyên,
  // không gửi. Vẫn KHÔNG tự Engage giúp, người dùng tự bấm nút này.
  const [applyBusy, setApplyBusy] = useState(false);
  const applyIkPreview = useCallback(async () => {
    if (!engaged || !ikPreview?.left?.q || !ikPreview?.right?.q) return;
    setMsg(null);
    setApplyBusy(true);
    const targets = {};
    for (const side of ["left", "right"]) {
      const solution = ikPreview[side];
      solution.controlledJointIds.forEach((jointId, i) => {
        targets[jointId] = solution.q[solution.controlledJointIndices[i]];
      });
    }
    try {
      const r = await fetch(`${resolveApiBase()}/api/joints/pose-target`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ targets, duration_s: 2.0 }),
      });
      const d = await r.json().catch(() => null);
      if (!d?.ok) setMsg(d?.error || "Không gửi được nghiệm IK xuống tay");
    } catch (e) {
      setMsg(e.message || String(e));
    } finally {
      setApplyBusy(false);
      fetchStatus();
    }
  }, [engaged, ikPreview, fetchStatus]);

  return (
    <div className="flex flex-col gap-3 p-3">
      <div className="flex items-center justify-between text-xs">
        <span className={status?.fsm_ok ? "text-success" : "text-muted-foreground"}>
          {status?.ready ? `FSM ${status.fsm ?? "—"}` : "chưa sẵn sàng"}
        </span>
        {engaged && <span className="text-primary">đang engage</span>}
      </div>
      {status?.payload_navigation?.state === "pending" && (
        <p role="status" className="text-[11px] text-muted-foreground">
          Đang chuẩn bị vùng di chuyển khi ôm thùng…
        </p>
      )}
      {status?.payload_navigation?.state === "failed" && (
        <p role="alert" className="text-[11px] text-warning">
          {status.payload_navigation.error || "Chưa cập nhật được vùng thùng; chưa thể di chuyển."}
        </p>
      )}
      {status?.payload_navigation?.state === "ready" && status.payload_navigation.profile === "carrying" && (
        <p role="status" className="text-[11px] text-success">
          Vùng di chuyển đã bao gồm thùng phía trước.
        </p>
      )}
      {status?.payload_navigation?.state === "ready" && status.payload_navigation.profile === "robot" && (
        <p role="status" className="text-[11px] text-success">Đang dùng vùng robot không thùng.</p>
      )}
      <Button type="button" variant="outline" onClick={confirmUnloaded}
        disabled={!!status?.busy || unloadBusy || status?.payload_navigation?.state === "pending"}
        className="h-auto px-2 py-1.5 text-[11px]">
        {unloadBusy ? "Đang cập nhật…" : "Đã bỏ thùng · Đi không thùng"}
      </Button>

      {/* "Giải IK theo thùng detect" — CHỈ TÍNH/XEM TRƯỚC (xem docstring
          solveIkFromDetectedBox ở trên) — không phụ thuộc Engage, bấm được
          bất cứ lúc nào để đối chiếu góc trước khi tự gõ áp dụng. */}
      <div className="space-y-1.5 border-b border-border/60 pb-3">
        <Button
          variant="ghost"
          type="button"
          onClick={solveIkFromDetectedBox}
          disabled={ikPreviewBusy}
          className="h-auto rounded-sm bg-muted/50 px-2 py-1.5 text-[11px] font-medium text-muted-foreground transition-colors hover:bg-foreground/10 hover:text-foreground
                     disabled:cursor-not-allowed disabled:opacity-40"
        >
          <Crosshair className="size-3.5" />
          {ikPreviewBusy ? "đang tính…" : "Giải IK theo thùng detect"}
        </Button>
        {ikPreview?.error && (
          <p className="text-[11px] leading-snug text-warning">{ikPreview.error}</p>
        )}
        {ikPreview?.left && (
          <div className="min-w-0 space-y-1.5 rounded-sm bg-muted/20 p-2">
            <p className="break-words text-[10px] leading-snug text-muted-foreground [overflow-wrap:anywhere]">
              Nghiệm IK xem trước — ĐÃ vẽ lên robot mesh ở khung 3D chính (CHƯA
              gửi xuống tay thật). Bấm "Áp dụng" bên dưới (sau khi Engage) để
              gửi thật, hoặc tự gõ lại vào ô Khớp.
              {ikPreview.outOfReach && (
                <span className="text-warning"> Ngoài tầm với hai tay.</span>
              )}
            </p>
            <div className="grid min-w-0 grid-cols-1 gap-3 min-[420px]:grid-cols-2">
              <IkPreviewSide label="Trái" jointIds={LEFT_IDS} solution={ikPreview.left} />
              <IkPreviewSide label="Phải" jointIds={RIGHT_IDS} solution={ikPreview.right} />
            </div>
            {/* Người dùng TỰ bấm — không tự gửi ngay sau khi giải xong. Chỉ
                bấm được lúc đang Engage (giữ đúng nguyên tắc "gõ ô Khớp sau
                khi Engage" mà panel vẫn ghi từ trước). */}
            <Button
              variant="ghost"
              type="button"
              onClick={applyIkPreview}
              disabled={!engaged || applyBusy || busy}
              title={engaged ? undefined : "Cần Engage trước"}
              className="h-auto w-full min-w-0 whitespace-normal rounded-sm bg-foreground px-2 py-1.5 text-center leading-snug
                         text-[11px] font-semibold text-background shadow-sm
                         transition-colors hover:bg-foreground hover:text-background
                         disabled:cursor-not-allowed disabled:bg-muted disabled:text-muted-foreground disabled:opacity-40"
            >
              {applyBusy ? "đang gửi…" : "Áp dụng nghiệm IK xuống tay thật"}
            </Button>
            <Button
              variant="ghost"
              type="button"
              onClick={() => { setIkPreview(null); clearPreview(); }}
              className="h-auto w-full min-w-0 whitespace-normal rounded-sm bg-muted/50 px-2 py-1 text-center leading-snug
                         text-[11px] text-muted-foreground transition-colors hover:bg-foreground/10 hover:text-foreground"
            >
              Tắt xem trước trên robot
            </Button>
          </div>
        )}
      </div>

      {status?.ready && !engaged && status?.fsm_ok !== true && !busy && (
        <p className="text-[11px] leading-snug text-warning">
          Cần FSM Walk (500/501/801) mới Engage được — bấm Walk trong mục FSM trước.
        </p>
      )}

      {!engaged && !busy ? (
        <Button
          variant="ghost"
          type="button"
          disabled={engageBlocked}
          onClick={engage}
          className="h-auto rounded-sm bg-muted/50 px-2 py-1.5 text-[11px] font-medium text-muted-foreground transition-colors hover:bg-foreground/10 hover:text-foreground
                     disabled:cursor-not-allowed disabled:opacity-40"
        >
          <LockOpen className="size-3.5" />
          {busy ? "đang engage…" : "Engage (khoá tay để chỉnh khớp)"}
        </Button>
      ) : (
        <>
          <Button
            variant="ghost"
            type="button"
            onClick={release}
            disabled={false}
            className="h-auto rounded-sm bg-destructive/10 px-2 py-1.5 text-[11px]
                       font-semibold text-destructive
                       transition-colors hover:bg-destructive/20 hover:text-destructive
                       disabled:cursor-not-allowed disabled:bg-muted disabled:text-muted-foreground disabled:opacity-40"
          >
            <Lock className="size-3.5" />
            {busy ? "đang release…" : "Release (thả tay)"}
          </Button>

          <p className="text-[11px] leading-snug text-warning">
            Đang Engage: FSM ở Điều khiển/FSM sidebar có thể đứng/cũ (đo được —
            không phải lỗi hiển thị). Không đi bộ trong lúc này.
          </p>

          <div className="grid grid-cols-2 gap-3 border-t border-border/60 pt-2">
            <div className="space-y-1.5">
              <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                Tay trái
              </p>
              {LEFT_IDS.map((id) => (
                <JointField
                  key={id} id={id}
                  info={status?.joints?.[String(id)]}
                  text={inputText[id]}
                  onStep={stepJoint}
                  disabled={busy}
                />
              ))}
            </div>
            <div className="space-y-1.5">
              <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                Tay phải
              </p>
              {RIGHT_IDS.map((id) => (
                <JointField
                  key={id} id={id}
                  info={status?.joints?.[String(id)]}
                  text={inputText[id]}
                  onStep={stepJoint}
                  disabled={busy}
                />
              ))}
            </div>
          </div>

          <div className="space-y-1.5 border-t border-border/60 pt-2">
            <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
              Tư thế đã lưu
            </p>
            <div className="flex gap-1.5">
              <Input
                type="text"
                value={newPoseName}
                onChange={(e) => setNewPoseName(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter") savePose(); }}
                placeholder="Tên tư thế…"
                disabled={busy}
                className="h-auto w-full min-w-0 flex-1 rounded border border-border
                           px-1.5 py-1 text-xs text-foreground disabled:cursor-not-allowed
                           disabled:opacity-50"
              />
              <Button
                variant="ghost"
                type="button"
                onClick={savePose}
                disabled={busy || !newPoseName.trim()}
                title="Lưu góc hiện tại thành tư thế mới"
                className="h-auto shrink-0 gap-1 rounded-sm bg-muted/50 px-2 py-1 text-[11px] transition-colors hover:bg-foreground/10 hover:text-foreground
                           disabled:cursor-not-allowed disabled:opacity-40"
              >
                <Save className="size-3.5" /> Lưu
              </Button>
            </div>
            {Object.keys(poses).length === 0 ? (
              <p className="text-[11px] text-muted-foreground">chưa có tư thế nào được lưu</p>
            ) : (
              <div className="space-y-1">
                {Object.keys(poses).map((name) => (
                  <div key={name} className="flex items-center justify-between gap-2 text-xs">
                    <span className="min-w-0 flex-1 truncate">{name}</span>
                    <Button
                      variant="ghost"
                      type="button"
                      onClick={() => gotoPose(name)}
                      disabled={busy}
                      title="Di chuyển tới tư thế này"
                      className="h-auto shrink-0 gap-1 rounded-sm bg-muted/50 px-2 py-1 text-[11px] transition-colors hover:bg-foreground/10 hover:text-foreground
                                 disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      <Navigation2 className="size-3" /> Đi tới
                    </Button>
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <span tabIndex={0}>
                          <Button variant="ghost" type="button" onClick={() => deletePose(name)}
                            disabled={busy} aria-label="Xoá tư thế này"
                            className="h-auto shrink-0 rounded-sm bg-muted/50 p-1 text-muted-foreground transition-colors hover:bg-foreground/10 hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40">
                            <Trash2 className="size-3" />
                          </Button>
                        </span>
                      </TooltipTrigger>
                      <TooltipContent className="text-[11px] leading-snug">Xoá tư thế này</TooltipContent>
                    </Tooltip>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="space-y-1.5 border-t border-border/60 pt-2">
            <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
              Eo (giữ nguyên — chỉnh được kp/kd)
            </p>
            {WAIST_IDS.map((id) => {
              const w = status?.waist?.[String(id)];
              return (
                <WaistBar
                  key={id}
                  label={w?.label || id}
                  measured={w?.measured}
                  hold={w?.hold}
                  limits={w?.limits}
                />
              );
            })}
            <WaistGainControl gains={status?.waist_gains} disabled={busy} onApply={applyWaistGains} />
          </div>
        </>
      )}

      {msg && <p className="text-center text-[11px] leading-snug text-warning">{msg}</p>}
    </div>
  );
}
