"use client";

import { useEffect, useState } from "react";
import { ChevronDown, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import { resolveStreamUrl } from "@/core/robot/streamConnection";
import { getActiveStreamUrl } from "@/core/robot/sensorStreamService";
import { useI18n } from "@/core/i18n";

function StatusDot({ color, pulse }) {
  return (
    <span className="relative flex size-2 shrink-0">
      {pulse && (
        <span className={cn("absolute inline-flex h-full w-full animate-ping rounded-full opacity-40", color)} />
      )}
      <span className={cn("relative inline-flex size-2 rounded-full", color)} />
    </span>
  );
}

/**
 * StreamConnectionBar — stream status + URL settings (i18n).
 */
export default function StreamConnectionBar({
  connected,
  error,
  streamLost,
  isConnecting,
  streamHost,
  streamUrl,
  setStreamUrl,
  resetStreamUrl,
  defaultOpen = false,
  className,
}) {
  const { t } = useI18n();
  const [open, setOpen] = useState(defaultOpen);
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
    statusDot = "bg-yellow-500";
    statusLabel = t("status.connectingShort");
    statusPulse = true;
  } else if (streamLost) {
    statusDot = "bg-yellow-500";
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

  const bannerTone =
    isLive
      ? "border-border/60 bg-muted/20 text-foreground"
      : isConnecting || streamLost
        ? "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:border-amber-500/25 dark:text-amber-300"
        : "border-destructive/30 bg-destructive/10 text-destructive";

  return (
    <div className={cn("border-b", bannerTone, className)}>
      <button
        type="button"
        className="flex w-full items-center gap-2.5 px-4 py-2 text-left text-xs"
        onClick={() => setOpen((v) => !v)}
      >
        <StatusDot color={statusDot} pulse={statusPulse} />
        <span className="font-semibold">{statusLabel}</span>
        <span
          className={cn(
            "truncate",
            isLive
              ? "text-muted-foreground"
              : isConnecting || streamLost
                ? "text-amber-700/85 dark:text-amber-300/90"
                : "text-destructive/85",
          )}
          suppressHydrationWarning
        >
          {host}
          {dirty && ` · ${t("connection.pendingUrl")}`}
        </span>
        <ChevronDown
          className={cn(
            "ml-auto h-4 w-4 shrink-0 transition-transform",
            isLive
              ? "text-muted-foreground"
              : isConnecting || streamLost
                ? "text-amber-700/70 dark:text-amber-300/70"
                : "text-destructive/70",
            open && "rotate-180",
          )}
        />
      </button>

      {open && (
        <div className="space-y-2 border-t border-border/40 bg-background/80 px-4 py-3">
          {!isLive && (
            <p className="text-xs leading-snug text-muted-foreground">
              {isConnecting || streamLost
                ? t("connection.connectingTo", { host })
                : error || t("connection.noData", { host })}
            </p>
          )}

          <div className="space-y-1">
            <label className="text-xs font-medium text-muted-foreground">
              {t("connection.urlLabel")}
            </label>
            <div className="flex gap-2">
              <Input
                value={draftUrl}
                onChange={(e) => {
                  setDraftUrl(e.target.value);
                  setDirty(e.target.value.trim() !== (streamUrl || "").trim());
                }}
                onKeyDown={(e) => e.key === "Enter" && applyUrl()}
                className="h-8 font-mono text-xs"
                placeholder="http://localhost:8080/stream"
              />
              <Button
                type="button"
                size="sm"
                className="h-8 shrink-0 px-3 text-xs"
                onClick={applyUrl}
                disabled={!dirty || !draftUrl.trim()}
              >
                {t("connection.apply")}
              </Button>
            </div>
          </div>

          <p className="text-xs text-muted-foreground">
            {t("connection.endpointActive")}{" "}
            <span className="font-mono text-foreground" suppressHydrationWarning>
              {effectiveUrl}
            </span>
          </p>

          <div className="flex gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="h-7 gap-1 text-xs"
              onClick={() => {
                resetStreamUrl();
                setDirty(false);
              }}
            >
              <RefreshCw className="h-3 w-3" />
              {t("connection.default")}
            </Button>
          </div>

          <p className="text-xs leading-snug text-muted-foreground">
            {t("connection.applyHint")}
          </p>
        </div>
      )}
    </div>
  );
}
