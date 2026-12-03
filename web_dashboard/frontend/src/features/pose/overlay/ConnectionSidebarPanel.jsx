"use client";

import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useStreamStatus } from "@/core/robot";
import { resolveStreamUrl } from "@/core/robot/streamConnection";
import { getActiveStreamUrl } from "@/core/robot/sensorStreamService";
import { SIDEBAR_ACCORDION } from "@/features/pose/constants/sidebarAccordion";
import { cn } from "@/lib/utils";
import { useI18n } from "@/core/i18n";

function StatusDot({ color, pulse }) {
  return (
    <span className="relative flex size-2 shrink-0">
      {pulse && (
        <span
          className={cn(
            "absolute inline-flex h-full w-full animate-ping rounded-full opacity-40",
            color,
          )}
        />
      )}
      <span className={cn("relative inline-flex size-2 rounded-full", color)} />
    </span>
  );
}

/**
 * ConnectionSidebarPanel — cài đặt SSE stream (sidebar Pose hoặc card Dashboard).
 * @param {"sidebar" | "inline"} [variant]
 */
export default function ConnectionSidebarPanel({ variant = "sidebar" }) {
  const { t } = useI18n();
  const {
    connected,
    error,
    streamLost,
    isConnecting,
    streamHost,
    streamUrl,
    setStreamUrl,
    resetStreamUrl,
  } = useStreamStatus();

  const [draftUrl, setDraftUrl] = useState(streamUrl || "");
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    setDraftUrl(streamUrl || "");
    setDirty(false);
  }, [streamUrl]);

  const effectiveUrl =
    typeof window !== "undefined"
      ? getActiveStreamUrl() || resolveStreamUrl(streamUrl)
      : resolveStreamUrl(streamUrl);

  const host = streamHost || "localhost:8080";
  const isLive = connected && !streamLost;

  let statusDot = "bg-muted-foreground";
  let statusLabel = t("status.offline");
  let statusPulse = false;

  if (isConnecting && !connected) {
    statusDot = "bg-amber-500";
    statusLabel = t("status.connectingShort");
    statusPulse = true;
  } else if (streamLost) {
    statusDot = "bg-amber-500";
    statusLabel = t("status.reconnecting");
    statusPulse = true;
  } else if (isLive) {
    statusDot = "bg-foreground";
    statusLabel = t("status.live");
  } else if (error) {
    statusDot = "bg-destructive";
    statusLabel = t("status.error");
  }

  const applyUrl = () => {
    const next = draftUrl.trim();
    if (!next) return;
    setStreamUrl(next);
    setDirty(false);
  };

  const statusTone = isLive
    ? "bg-muted/35"
    : isConnecting || streamLost
      ? "border border-amber-500/30 bg-amber-500/10 text-amber-700 dark:border-amber-500/25 dark:text-amber-300"
      : "bg-destructive/10";

  const formBlock = (
    <>
      <div className="space-y-1">
        <label className="text-xs font-medium text-muted-foreground">
          {t("connection.urlLabel")}
        </label>
        <div className="flex gap-1.5">
          <Input
            value={draftUrl}
            onChange={(e) => {
              setDraftUrl(e.target.value);
              setDirty(e.target.value.trim() !== (streamUrl || "").trim());
            }}
            onKeyDown={(e) => e.key === "Enter" && applyUrl()}
            className="h-7 font-mono text-xs"
            placeholder="http://localhost:8080/stream"
          />
          <Button
            type="button"
            size="sm"
            className="h-7 shrink-0 px-2 text-xs"
            onClick={applyUrl}
            disabled={!dirty || !draftUrl.trim()}
          >
            {t("connection.apply")}
          </Button>
        </div>
      </div>

      <div className="rounded-md bg-muted/35 px-3 py-2">
        <p className="text-[10px] text-muted-foreground">{t("connection.endpoint")}</p>
        <p
          className="mt-0.5 break-all font-mono-tabular text-[10px] leading-relaxed text-foreground"
          suppressHydrationWarning
        >
          {effectiveUrl}
        </p>
      </div>

          <Button
            type="button"
            size="sm"
            variant="outline"
            className="h-7 w-full gap-1 text-xs"
            onClick={() => {
              resetStreamUrl();
              setDirty(false);
            }}
          >
            <RefreshCw className="h-3 w-3" />
            {t("connection.default")}
          </Button>

          <p className="text-xs text-muted-foreground">
            {t("connection.applyHint")}
          </p>
    </>
  );

  // Dashboard inline: MetricTile-style status grid
  if (variant === "inline") {
    return (
      <div className="space-y-3">
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 sm:gap-3">
          <div className={cn("rounded-md px-4 py-3", statusTone)}>
            <p className="text-xs text-muted-foreground">{t("connection.status")}</p>
            <p className="mt-1 flex items-center gap-2 font-mono-tabular text-lg tracking-tight">
              <StatusDot color={statusDot} pulse={statusPulse} />
              {statusLabel}
            </p>
            <p className="text-xs text-muted-foreground">
              {dirty ? t("connection.pendingUrl") : t("connection.stream")}
            </p>
          </div>
          <div className="rounded-md bg-muted/35 px-4 py-3">
            <p className="text-xs text-muted-foreground">{t("connection.host")}</p>
            <p className="mt-1 truncate font-mono-tabular text-lg tracking-tight text-foreground" suppressHydrationWarning>
              {host}
            </p>
            <p className="text-xs text-muted-foreground">{t("connection.backend")}</p>
          </div>
        </div>

        {!isLive && (
          <p className="text-xs leading-snug text-muted-foreground">
            {isConnecting || streamLost
              ? t("connection.connectingTo", { host })
              : error || t("connection.noData", { host })}
          </p>
        )}

        {formBlock}
      </div>
    );
  }

  // Pose sidebar compact layout
  return (
    <div className={cn(SIDEBAR_ACCORDION.level2(0), SIDEBAR_ACCORDION.level2Content)}>
      <div
        className={cn(
          "flex items-center gap-2 rounded-md px-2.5 py-1.5 text-xs",
          statusTone,
        )}
      >
        <StatusDot color={statusDot} pulse={statusPulse} />
        <span className="font-medium">{statusLabel}</span>
        <span className="truncate text-muted-foreground" suppressHydrationWarning>
          {host}
          {dirty && ` · ${t("connection.pendingUrl")}`}
        </span>
      </div>

      {!isLive && (
        <p className="text-xs text-muted-foreground">
          {isConnecting || streamLost
            ? t("connection.connectingTo", { host })
            : error || t("connection.noData", { host })}
        </p>
      )}

      {formBlock}
    </div>
  );
}