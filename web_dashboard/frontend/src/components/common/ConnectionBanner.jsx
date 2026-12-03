"use client";

import { cn } from "@/lib/utils";
import { useI18n } from "@/core/i18n";

function StatusDot({ color }) {
  return (
    <span className="relative flex size-2 shrink-0">
      <span className={cn("absolute inline-flex h-full w-full animate-ping rounded-full opacity-40", color)} />
      <span className={cn("relative inline-flex size-2 rounded-full", color)} />
    </span>
  );
}

/**
 * ConnectionBanner — non-intrusive offline banner (i18n).
 */
export default function ConnectionBanner({ connected, streamLost, error, isConnecting, streamHost }) {
  const { t } = useI18n();
  const host = streamHost || "localhost:8080";

  if (connected) return null;

  const isWarning = isConnecting || streamLost || (!error && !connected);
  const isLost = streamLost && !connected;

  let dotColor;
  let label;
  let message;

  if (isConnecting && !connected) {
    dotColor = "bg-yellow-500";
    label = t("status.connectingShort");
    message = t("connection.connectingHost", { host });
  } else if (isLost) {
    dotColor = "bg-yellow-500";
    label = t("status.reconnecting");
    message = t("connection.reconnectingHost", { host });
  } else if (!connected && !streamLost && !error) {
    dotColor = "bg-muted-foreground";
    label = t("status.lost");
    message = t("connection.noBackend", { host });
  } else {
    dotColor = "bg-destructive";
    label = t("status.error");
    message = error || t("connection.noDataHost", { host });
  }

  return (
    <div
      className={cn(
        "flex items-center gap-2.5 border-b px-4 py-1.5 text-xs",
        isWarning
          ? "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:border-amber-500/25 dark:text-amber-300"
          : "border-destructive/30 bg-destructive/10 text-destructive",
      )}
    >
      <StatusDot color={dotColor} />
      <span className="font-semibold">{label}</span>
      <span
        className={cn(
          isWarning
            ? "text-amber-700/90 dark:text-amber-300/90"
            : "text-destructive/90",
        )}
        suppressHydrationWarning
      >
        {message}
      </span>
    </div>
  );
}
