"use client";

/**
 * BatteryPanel.jsx — nội dung panel "Pin" trong MappingViewer3D (cùng cấp với
 * Map2D/Điều khiển/Camera/Lớp hiển thị/FSM — header/close ở panel bọc ngoài).
 *
 * Chuyển nguyên từ MappingSidebar (mục Pin cũ) — tự poll, không cần props.
 */
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { cn } from "@/lib/utils";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { useI18n } from "@/core/i18n";

// Pin đổi chậm — 1.5s là dư, không cần nhịp 700ms như FSM/Pose.
const POLL_MS = 1500;

// Ngưỡng cảnh báo pin thấp — khớp màu thanh SOC trong BatteryPanel (xem render).
const WARN_PCT = 40;
const CRIT_PCT = 20;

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

export default function BatteryPanel() {
  const { t } = useI18n();
  const [batt, setBatt] = useState(null);
  // Mức đã có toast cảnh báo (0 = chưa). Ngăn toast lặp lại mỗi nhịp poll 1.5s.
  const notifiedRef = useRef(0);

  useEffect(() => {
    let active = true;
    let timer = null;
    const tick = async () => {
      try {
        const r = await fetch(`${resolveApiBase()}/api/sensors/battery`, { cache: "no-store" });
        if (active && r.ok) {
          const d = await r.json();
          setBatt(d);
          // Toast cảnh báo theo ngưỡng, chỉ một lần cho mỗi mức giảm xuống.
          const soc = d?.soc;
          if (d?.connected && typeof soc === "number") {
            let level = 0;
            if (soc < CRIT_PCT) level = 2;
            else if (soc < WARN_PCT) level = 1;
            if (level > notifiedRef.current) {
              notifiedRef.current = level;
              if (level === 2) toast.error(t("mapping.battery.warnCritical", { soc: Math.round(soc) }));
              else toast(t("mapping.battery.warnLow", { soc: Math.round(soc) }), {
                className: "!border-0 !bg-muted !text-foreground shadow-none",
              });
            }
          }
        }
      } catch { /* mất một nhịp — poll tiếp theo sẽ bù */ }
      finally { if (active) timer = setTimeout(tick, POLL_MS); }
    };
    tick();
    return () => { active = false; clearTimeout(timer); };
  }, [t]);

  return (
    <div className="flex flex-col gap-1 p-3 text-xs">
      {batt?.connected ? (
        <>
          {/* Thanh SOC. Đỏ dưới 20%, vàng dưới 40% — mức pin phải thấy được
              bằng liếc mắt, không phải đọc số. */}
          <div className="mb-1.5 flex items-center gap-2">
            <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted">
              <div
                className={cn(
                  "h-full rounded-full transition-all",
                  batt.soc < 20 ? "bg-destructive"
                    : batt.soc < 40 ? "bg-warning" : "bg-success",
                )}
                style={{ width: `${Math.max(0, Math.min(100, batt.soc))}%` }}
              />
            </div>
            <span className={cn(
              "font-mono-tabular shrink-0",
              batt.soc < 20 ? "text-destructive"
                : batt.soc < 40 ? "text-warning" : "text-success",
            )}>
              {batt.soc}%
            </span>
          </div>
          <Row
            label={batt.charging ? t("mapping.battery.charging") : t("mapping.battery.discharging")}
            value={`${batt.power_w} W`}
            tone={batt.charging ? "text-success" : undefined}
          />
          <Row label={t("mapping.battery.voltage")} value={`${batt.voltage_v} V`} />
          <Row label={t("mapping.battery.current")} value={`${batt.current_a} A`} />
          <div className="my-1 border-t border-border/60" />
          <Row label={t("mapping.battery.temperature")} value={`${batt.temp_min_c}–${batt.temp_max_c} °C`}
            tone={batt.temp_max_c >= 55 ? "text-warning" : undefined} />
          {/* Lệch cell lớn = một cell đang yếu đi. Vài mV là bình thường. */}
          <Row label={t("mapping.battery.cellDelta")} value={`${batt.cell_delta_mv} mV`}
            tone={batt.cell_delta_mv >= 50 ? "text-warning" : undefined} />
          <Row label={t("mapping.battery.health")} value={`${batt.soh}% · ${batt.cycle} ${t("mapping.battery.cycles")}`} />
        </>
      ) : (
        // Mất tin BMS KHÁC pin cạn — không hiện 0% ở đây.
        <Row label="BMS" value={t("mapping.battery.noSignal")} tone="text-muted-foreground" />
      )}
    </div>
  );
}
