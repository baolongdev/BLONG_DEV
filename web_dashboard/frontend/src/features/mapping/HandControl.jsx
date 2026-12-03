"use client";

/**
 * HandControl.jsx — nội dung panel "Tay Inspire" (điều khiển TỪNG ngón tay
 * Inspire RH56DFQ thời gian thực qua backend/drivers/inspire_hand.py,
 * rt/inspire/cmd) trong MappingViewer3D.
 *
 * Điều khiển độc lập qua API dashboard, cùng khuôn UI với JointControl.jsx
 * ("Khớp tay", rt/arm_sdk) nhưng KHÁC HẲN phần cứng: đây là
 * 12 motor NGÓN TAY (Inspire hand gắn ở cổ tay), không phải khớp vai/khuỷu.
 * Không có cổng FSM (khác Khớp tay) — tay ngón không đụng arm_sdk/locomotion.
 *
 * Mỗi ngón = ô số vị trí [0, 1] (không slider) — gõ là gửi luôn, debounce
 * 300ms sau khi ngừng gõ, giống JointField ở JointControl.jsx. Hiện cả hai
 * tay cùng lúc (hai cột Phải/Trái cạnh nhau).
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Lock, LockOpen } from "lucide-react";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

// CHỈ poll trong lúc busy (engage()/release() đang chạy) HOẶC đang engaged
// (để ô số bám vị trí đo được thật) — giữ đúng nguyên tắc JointControl.jsx.
const POLL_MS = 500;

const FINGER_NAMES = ["pinky", "ring", "middle", "index", "thumb_bend", "thumb_rotate"];
const FINGER_LABELS = {
  pinky: "Út", ring: "Áp út", middle: "Giữa",
  index: "Trỏ", thumb_bend: "Cái (gập)", thumb_rotate: "Cái (xoay)",
};
const PRESET_LABELS = {
  open: "Mở 4 ngón", open_full: "Mở hết (2 tay)", close: "Nắm", half: "Nửa", pinch: "Nhón",
  point: "Chỉ", peace: "Chữ V", rock: "Rock", grip: "Cầm nắm", thumbsup: "Like",
};

function clampTo(lo, hi, v) {
  if (!Number.isFinite(v)) return lo;
  return Math.max(lo, Math.min(hi, v));
}

/** Một ngón: nhãn phía trên + ô số vị trí full-width bên dưới — cùng khuôn
 * JointField ở JointControl.jsx. */
function FingerField({ side, finger, info, text, onTextChange, onCommit, disabled }) {
  const handleStepChange = (event) => {
    const value = Number(event.target.value);
    if (Number.isFinite(value)) onTextChange(side, finger, clampTo(0, 1, Math.round(value * 100) / 100).toFixed(2));
  };
  return (
    <div className="space-y-0.5">
      <label className="block truncate text-[10px] text-muted-foreground">
        {FINGER_LABELS[finger] || finger}
      </label>
      <Input
        type="number"
        step="0.01"
        min={0}
        max={1}
        value={text ?? ""}
        disabled={disabled}
        onChange={handleStepChange}
        onBlur={() => onCommit(side, finger)}
        onKeyDown={(e) => {
          if (e.key === "Enter") e.currentTarget.blur();
          if (!["ArrowUp", "ArrowDown", "Tab", "Shift", "Escape"].includes(e.key)) e.preventDefault();
        }}
        onPaste={(e) => e.preventDefault()}
        onDrop={(e) => e.preventDefault()}
        title={typeof info?.measured === "number" ? `đo được: ${info.measured.toFixed(2)}` : undefined}
        className="h-auto w-full rounded-sm bg-muted/40 px-1.5 py-1
                   text-right font-mono-tabular text-xs font-medium text-foreground
                   disabled:cursor-not-allowed disabled:opacity-40"
      />
    </div>
  );
}

export default function HandControl() {
  const [status, setStatus] = useState(null);
  const [msg, setMsg] = useState(null);
  // inputText: "side.finger" -> chuỗi đang gõ
  const [inputText, setInputText] = useState({});
  const pollRef = useRef(null);
  const sendTimers = useRef({});

  const fetchStatus = useCallback(async () => {
    try {
      const r = await fetch(`${resolveApiBase()}/api/hand/status`, { cache: "no-store" });
      if (r.ok) { setStatus(await r.json()); return; }
    } catch { /* mất một nhịp — nhịp poll sau (nếu có) bù, không sao */ }
  }, []);

  useEffect(() => { fetchStatus(); }, [fetchStatus]);

  useEffect(() => {
    if (!status?.busy && !status?.engaged) return undefined;
    let active = true;
    const tick = async () => {
      await fetchStatus();
      if (active) pollRef.current = setTimeout(tick, POLL_MS);
    };
    pollRef.current = setTimeout(tick, POLL_MS);
    return () => { active = false; clearTimeout(pollRef.current); };
  }, [status?.busy, status?.engaged, fetchStatus]);

  // Khởi tạo ô số cho mỗi ngón CHỈ MỘT LẦN khi có dữ liệu thật và ô đó CHƯA có
  // chữ gì — tránh giật số khi đang gõ dở, giống JointControl.jsx.
  useEffect(() => {
    if (!status?.fingers) return;
    setInputText((prev) => {
      let changed = false;
      const next = { ...prev };
      for (const side of ["right", "left"]) {
        for (const finger of FINGER_NAMES) {
          const key = `${side}.${finger}`;
          if (next[key] !== undefined) continue;
          const info = status.fingers[side]?.[finger];
          const v = info?.target ?? info?.measured;
          if (typeof v === "number") { next[key] = v.toFixed(2); changed = true; }
        }
      }
      return changed ? next : prev;
    });
  }, [status?.fingers]);

  useEffect(() => {
    if (!status?.engaged) setInputText({});
  }, [status?.engaged]);

  const engage = useCallback(async () => {
    setMsg(null);
    try {
      const r = await fetch(`${resolveApiBase()}/api/hand/engage`, { method: "POST" });
      const d = await r.json().catch(() => null);
      if (!d?.ok) setMsg(d?.error || "không engage được");
    } catch (e) { setMsg(e.message || String(e)); }
    fetchStatus();
  }, [fetchStatus]);

  const release = useCallback(async () => {
    setMsg(null);
    try {
      const r = await fetch(`${resolveApiBase()}/api/hand/release`, { method: "POST" });
      const d = await r.json().catch(() => null);
      if (!d?.ok) setMsg(d?.error || "không release được");
    } catch (e) { setMsg(e.message || String(e)); }
    fetchStatus();
  }, [fetchStatus]);

  const sendFinger = useCallback(async (side, finger, position) => {
    try {
      const r = await fetch(`${resolveApiBase()}/api/hand/finger`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ side, finger, position }),
      });
      const d = await r.json().catch(() => null);
      setMsg(d?.ok ? null : (d?.error || `không đặt được ngón ${finger}`));
    } catch (e) { setMsg(e.message || String(e)); }
  }, []);

  // Gõ là gửi luôn — debounce 300ms sau khi NGỪNG gõ, giống JointControl.jsx.
  const onTextChange = useCallback((side, finger, text) => {
    const key = `${side}.${finger}`;
    setInputText((prev) => ({ ...prev, [key]: text }));
    clearTimeout(sendTimers.current[key]);
    sendTimers.current[key] = setTimeout(() => {
      const q = parseFloat(text);
      if (!Number.isFinite(q)) return;
      sendFinger(side, finger, clampTo(0, 1, q));
    }, 300);
  }, [sendFinger]);

  const onCommit = useCallback((side, finger) => {
    const key = `${side}.${finger}`;
    clearTimeout(sendTimers.current[key]);
    const q = clampTo(0, 1, parseFloat(inputText[key]));
    setInputText((prev) => ({ ...prev, [key]: q.toFixed(2) }));
    sendFinger(side, finger, q);
  }, [inputText, sendFinger]);

  const applyPreset = useCallback(async (name) => {
    setMsg(null);
    try {
      const r = await fetch(`${resolveApiBase()}/api/hand/preset`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
      const d = await r.json().catch(() => null);
      if (!d?.ok) setMsg(d?.error || "không áp dụng được preset");
    } catch (e) { setMsg(e.message || String(e)); }
    fetchStatus();
  }, [fetchStatus]);

  const engaged = !!status?.engaged;
  const busy = !!status?.busy;
  const engageBlocked = !status?.ready || busy;

  return (
    <div className="flex flex-col gap-3 p-3">
      <div className="flex items-center justify-between text-xs">
        <span className="text-muted-foreground">
          {status?.ready ? "Inspire RH56DFQ" : "chưa sẵn sàng"}
        </span>
        {engaged && <span className="text-primary">đang engage</span>}
      </div>

      {!engaged ? (
        <Button
          variant="ghost"
          type="button"
          disabled={engageBlocked}
          onClick={engage}
          className="h-auto w-full min-w-0 max-w-full flex-nowrap rounded-sm bg-muted/50 px-2 py-1.5 text-center text-[11px] font-medium leading-snug text-muted-foreground transition-colors hover:bg-foreground/10 hover:text-foreground
                     disabled:cursor-not-allowed disabled:opacity-40"
        >
          <LockOpen className="size-3.5 shrink-0" />
          <span className="min-w-0 flex-1 truncate">{busy ? "đang engage…" : "Engage (bật điều khiển tay)"}</span>
        </Button>
      ) : (
        <>
          <Button
            variant="ghost"
            type="button"
            onClick={release}
            disabled={busy}
            className="h-auto w-full min-w-0 max-w-full flex-nowrap rounded-sm bg-destructive/10 px-2 py-1.5 text-center text-[11px] leading-snug
                       font-semibold text-destructive transition-colors hover:bg-destructive/20 hover:text-destructive
                       disabled:cursor-not-allowed disabled:bg-muted disabled:text-muted-foreground disabled:opacity-40"
          >
            <Lock className="size-3.5 shrink-0" />
            <span className="min-w-0 flex-1 truncate">{busy ? "đang release…" : "Release (thả tay)"}</span>
          </Button>

          <div className="space-y-1">
            <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
              Preset (cả hai tay)
            </p>
            <div className="grid grid-cols-3 gap-1.5">
              {(status?.presets || []).map((name) => (
                <Button
                  key={name}
                  variant="ghost"
                  type="button"
                  disabled={busy}
                  onClick={() => applyPreset(name)}
                  className="h-auto rounded-sm bg-muted/50 px-1.5 py-1
                             text-[11px] font-medium text-muted-foreground transition-colors hover:bg-foreground/10 hover:text-foreground
                             disabled:cursor-not-allowed disabled:opacity-40"
                >
                  {PRESET_LABELS[name] || name}
                </Button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 border-t border-border/60 pt-2">
            <div className="space-y-1.5">
              <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                Tay phải
              </p>
              {FINGER_NAMES.map((finger) => (
                <FingerField
                  key={finger} side="right" finger={finger}
                  info={status?.fingers?.right?.[finger]}
                  text={inputText[`right.${finger}`]}
                  onTextChange={onTextChange}
                  onCommit={onCommit}
                  disabled={busy}
                />
              ))}
            </div>
            <div className="space-y-1.5">
              <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                Tay trái
              </p>
              {FINGER_NAMES.map((finger) => (
                <FingerField
                  key={finger} side="left" finger={finger}
                  info={status?.fingers?.left?.[finger]}
                  text={inputText[`left.${finger}`]}
                  onTextChange={onTextChange}
                  onCommit={onCommit}
                  disabled={busy}
                />
              ))}
            </div>
          </div>
        </>
      )}

      {msg && <p className="text-center text-[11px] leading-snug text-warning">{msg}</p>}
    </div>
  );
}
