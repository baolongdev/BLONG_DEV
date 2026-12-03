/**
 * StatusPill — connection state only (icon = state, not decoration).
 */
import { LoaderCircle, Radio, WifiOff } from "lucide-react";
import { cn } from "@/lib/utils";
import { useI18n } from "@/core/i18n";

export default function StatusPill({ connected, streamLost, isConnecting, className }) {
  const { t } = useI18n();

  let label = t("status.offline");
  let Icon = WifiOff;
  let iconClass = "text-destructive";

  if (isConnecting && !connected) {
    label = t("status.connectingShort");
    Icon = LoaderCircle;
    iconClass = "animate-spin text-amber-500";
  } else if (streamLost) {
    label = t("status.lost");
    Icon = LoaderCircle;
    iconClass = "animate-spin text-amber-500";
  } else if (connected) {
    label = t("status.live");
    Icon = Radio;
    iconClass = "text-foreground";
  }

  return (
    <span className={cn("flex items-center gap-1.5 text-xs text-muted-foreground", className)}>
      <Icon className={cn("size-3.5 shrink-0", iconClass)} strokeWidth={1.75} aria-hidden />
      <span className="hidden sm:inline">{label}</span>
    </span>
  );
}
