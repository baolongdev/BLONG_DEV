"use client";

import { Switch } from "@/components/ui/switch";
import { useI18n } from "@/core/i18n";
import useVacuumHand from "./hooks/useVacuumHand";

export default function ExtendedVacuumHandPanel() {
  const { t } = useI18n();
  const state = useVacuumHand();
  const color = { connected: "bg-emerald-500", connecting: "bg-muted-foreground", disconnected: "bg-muted-foreground", error: "bg-destructive" }[state.status];
  return (
    <div className="space-y-3 p-3 text-xs">
      <div role="status" aria-live="polite" className="flex items-center gap-2 text-muted-foreground">
        <span aria-hidden="true" className={`size-2 shrink-0 rounded-full ${color}`} />
        {t(`mapping.vacuumHand.${state.status}`)}
      </div>
      <div className="flex items-center justify-between gap-3">
        <label htmlFor="vacuum-hand-system" className="font-medium">{t("mapping.vacuumHand.system")}</label>
        <span className="font-mono">{state.system === "UNKNOWN" ? t("mapping.vacuumHand.unknown") : state.system}</span>
        <Switch id="vacuum-hand-system" checked={state.system === "ON"}
          disabled={state.pending || !state.connected || state.system === "UNKNOWN"}
          onCheckedChange={state.setSystem} />
      </div>
      {state.error && <p role="alert" className="break-words text-[11px] text-destructive">{state.error}</p>}
    </div>
  );
}
