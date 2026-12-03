/**
 * SystemStats — Host system monitoring: CPU, RAM, GPU, thermals, power.
 */
import SectionCard from "@/components/common/SectionCard";
import { useRobotStore } from "@/core/robot";
import { useI18n } from "@/core/i18n";
import { thermalTone } from "@/core/robot/motorValues";
import { cn } from "@/lib/utils";

function StatBox({ label, value, unit, children, className }) {
  return (
    <div className={cn("rounded-md bg-muted/35 px-4 py-3", className)}>
      {label != null && (
        <p className="text-xs text-muted-foreground">{label}</p>
      )}
      {children ?? (
        <>
          <p className="mt-1 font-mono-tabular text-lg tracking-tight text-foreground">
            {value}
          </p>
          {unit != null && (
            <p className="text-xs text-muted-foreground">{unit}</p>
          )}
        </>
      )}
    </div>
  );
}

export default function SystemStats() {
  const { t } = useI18n();
  const system = useRobotStore((s) => s.system);

  const cpuCores = system.cpuCores || [];
  const thermalZones = system.thermalZones || [];
  const gpu = system.gpu;
  const powerRails = system.powerRails || [];

  return (
    <SectionCard
      title={t("dashboard.systemTitle")}
      description={t("dashboard.systemDesc")}
    >
      <div className="space-y-4">
        {/* Row 1: CPU avg, RAM, GPU */}
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 sm:gap-3">
          <StatBox
            label={t("dashboard.cpuAvg")}
            value={system.cpuAvg ?? "--"}
            unit={`${system.cpuCount || 0} cores`}
          />
          <StatBox
            label={t("dashboard.ram")}
            value={
              system.ramTotal
                ? `${system.ramUsed} / ${system.ramTotal}`
                : "--"
            }
            unit={system.ramPercent != null ? `${system.ramPercent}%` : "GB"}
          />
          {gpu ? (
            <StatBox
              label={t("dashboard.gpu")}
              value={`${gpu.gpuLoad ?? "--"}%`}
              unit={`temp ${gpu.gpuTemp ?? "--"}°C`}
            />
          ) : (
            <StatBox label={t("dashboard.gpu")} value="--" unit="N/A" />
          )}
        </div>

        {/* Row 2: Per-core CPU — horizontal bars */}
        {cpuCores.length > 0 && (
          <div className="rounded-md bg-muted/35 px-4 py-4">
            <p className="mb-3 text-xs font-medium text-muted-foreground">
              {t("dashboard.perCoreCpu")}
            </p>
            <div className="grid grid-cols-2 gap-x-6 gap-y-2.5 sm:grid-cols-4">
              {cpuCores.map((pct, i) => (
                <div key={i} className="flex items-center gap-3">
                  <span className="w-14 shrink-0 text-right text-[11px] text-muted-foreground">
                    core {i}
                  </span>
                  <div className="relative h-2 flex-1 rounded-full bg-muted/50">
                    <div
                      className={cn(
                        "absolute inset-y-0 left-0 rounded-full transition-all duration-300",
                        pct > 80 ? "bg-red-500" : pct > 60 ? "bg-amber-500" : "bg-green-500",
                      )}
                      style={{ width: `${Math.min(100, Math.max(0, pct))}%` }}
                    />
                  </div>
                  <span className="w-10 shrink-0 font-mono-tabular text-right text-[11px] text-foreground/80">
                    {Math.round(pct)}%
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Row 3: Thermal zones — compact grid */}
        {thermalZones.length > 0 && (
          <div className="rounded-md bg-muted/35 px-4 py-4">
            <p className="mb-3 text-xs font-semibold tracking-tight text-foreground/80">
              {t("dashboard.thermalZones")}
            </p>
            <div className="grid grid-cols-3 gap-2 sm:grid-cols-5">
              {thermalZones.map((z) => (
                <div
                  key={z.name}
                  className={cn(
                    "flex flex-col items-center rounded-md px-2 py-2 transition-colors",
                    thermalTone(z.tempC),
                  )}
                >
                  <span className="font-mono-tabular text-sm font-medium">
                    {z.tempC}°C
                  </span>
                  <span className="mt-0.5 text-[9px] leading-tight">
                    {z.name}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Row 4: Power rails */}
        {powerRails.length > 0 && (
          <div className="rounded-md bg-muted/35 px-4 py-4">
            <p className="mb-3 text-xs font-medium text-muted-foreground">
              {t("dashboard.powerRails")}
            </p>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
              {powerRails.map((rail) => (
                <div
                  key={rail.name}
                  className="flex items-center justify-between rounded bg-background/50 px-3 py-2"
                >
                  <span className="text-xs text-muted-foreground">
                    {rail.name}
                  </span>
                  <span className="font-mono-tabular text-xs text-foreground">
                    {rail.voltage}V · {rail.current}A · {rail.power}W
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </SectionCard>
  );
}
