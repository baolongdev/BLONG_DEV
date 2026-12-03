"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  ChevronRight,
  History,
  Radio,
  Trash2,
  Wifi,
  X,
  Loader2,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
} from "@/components/ui/dialog";
import { useRobotStore } from "@/core/robot";
import { useStreamStatus } from "@/core/robot";
import { resolveStreamUrl } from "@/core/robot/streamConnection";
import { useI18n } from "@/core/i18n";

const RECENT_KEY = "g1-recent-endpoints";
const MAX_RECENT = 5;

function getRecentEndpoints() {
  if (typeof window === "undefined") return [];
  try {
    return JSON.parse(localStorage.getItem(RECENT_KEY) || "[]");
  } catch {
    return [];
  }
}

function saveRecentEndpoint(url) {
  const list = getRecentEndpoints().filter((e) => e.url !== url);
  list.unshift({ url, ts: Date.now() });
  localStorage.setItem(RECENT_KEY, JSON.stringify(list.slice(0, MAX_RECENT)));
}

function removeRecentEndpoint(url) {
  const list = getRecentEndpoints().filter((e) => e.url !== url);
  localStorage.setItem(RECENT_KEY, JSON.stringify(list));
}

function clearRecentEndpoints() {
  localStorage.removeItem(RECENT_KEY);
}

function normalizeUrl(raw) {
  if (!raw || typeof raw !== "string") return null;
  let url = raw.trim();
  if (!url) return null;
  if (url.startsWith("/")) return url;
  url = url.replace(/\/api\/stream\/?$/, "").replace(/\/stream\/?$/, "");
  if (!url) return null;
  if (!url.match(/^https?:\/\//)) url = `http://${url}`;
  try {
    const u = new URL(url);
    u.pathname = u.pathname.replace(/\/+$/, "") || "";
    return u.origin + u.pathname;
  } catch {
    return null;
  }
}

function StatusDot({ connected, connecting }) {
  return (
    <span
      className={cn(
        "size-2 shrink-0 rounded-full",
        connected
          ? "bg-green-500"
          : connecting
            ? "bg-amber-500 animate-pulse"
            : "bg-muted-foreground/30"
      )}
      aria-hidden="true"
    />
  );
}

/**
 * BackendConnectionDialog — modal dialog for connecting/disconnecting
 * from a G1 backend. Accessible from any page.
 */
export default function BackendConnectionDialog({ open, onOpenChange }) {
  const { t } = useI18n();
  const streamUrl = useRobotStore((s) => s.streamUrl);
  const setStreamUrl = useRobotStore((s) => s.setStreamUrl);
  const connection = useStreamStatus();

  const [inputUrl, setInputUrl] = useState("");
  const [recentEndpoints, setRecentEndpoints] = useState([]);

  useEffect(() => {
    if (open) {
      setRecentEndpoints(getRecentEndpoints());
      if (streamUrl && streamUrl !== "/api/stream") setInputUrl(streamUrl);
    }
  }, [open, streamUrl]);

  const resolvedUrl = useMemo(() => normalizeUrl(inputUrl), [inputUrl]);

  const endpoints = useMemo(() => {
    if (!resolvedUrl)
      return { health: "/api/health", stream: "/api/stream" };
    const streamEndpoint = resolveStreamUrl(resolvedUrl);
    const base = streamEndpoint.replace(/\/api\/stream$/, "");
    return { health: `${base}/api/health`, stream: streamEndpoint };
  }, [resolvedUrl]);

  const isConnected = connection.connected && !connection.streamLost;
  const isConnecting = connection.isConnecting;

  const handleConnect = useCallback(() => {
    const base = resolvedUrl || "/api/stream";
    const url = base.startsWith("/")
      ? base
      : base.replace(/\/api\/stream\/?$/, "");
    setStreamUrl(url);
    saveRecentEndpoint(url);
    setRecentEndpoints(getRecentEndpoints());
  }, [resolvedUrl, setStreamUrl]);

  const handleDisconnect = useCallback(() => {
    setStreamUrl("");
  }, [setStreamUrl]);

  const handleSelectRecent = useCallback((url) => {
    setInputUrl(url);
  }, []);

  const handleRemoveRecent = useCallback((url) => {
    removeRecentEndpoint(url);
    setRecentEndpoints(getRecentEndpoints());
  }, []);

  const handleClearRecent = useCallback(() => {
    clearRecentEndpoints();
    setRecentEndpoints([]);
  }, []);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="rounded-lg border-0 bg-background p-0 shadow-none sm:max-w-lg">
        <DialogHeader className="border-0 px-5 py-4 sm:px-5">
          <DialogTitle className="flex items-center gap-2">
            <Radio className="size-4 text-muted-foreground" />
            {t("connection.dialogTitle")}
          </DialogTitle>
          <DialogDescription>
            {t("connection.dialogDescription")}
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4 px-5 pb-5 pt-0">
          {/* URL Input */}
          <div className="space-y-2.5">
            <label
              htmlFor="backend-url-dialog"
              className="text-sm font-medium text-foreground"
            >
              {t("connection.backendUrl")}
            </label>
            <div className="flex gap-3">
              <input
                id="backend-url-dialog"
                type="text"
                value={inputUrl}
                onChange={(e) => setInputUrl(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && handleConnect()}
                placeholder="http://100.89.134.15:8080"
                className="flex-1 rounded-md bg-muted/30 px-3.5 py-2.5 text-sm font-mono-tabular placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring/30"
              />
              {isConnected ? (
                <Button
                  variant="outline"
                  onClick={handleDisconnect}
                  className="shrink-0 gap-1.5 px-4 py-2.5"
                >
                  <X className="size-3.5" />
                  {t("connection.disconnect")}
                </Button>
              ) : (
                <Button
                  onClick={handleConnect}
                  disabled={isConnecting}
                  className="shrink-0 gap-1.5 px-4 py-2.5"
                >
                  {isConnecting ? (
                    <>
                      <Loader2 className="size-3.5 animate-spin" />
                      {t("status.connecting")}
                    </>
                  ) : (
                    <>
                      <Wifi className="size-3.5" />
                      {t("connection.connectToG1")}
                    </>
                  )}
                </Button>
              )}
            </div>
          </div>

          {/* Derived endpoints */}
          <div className="space-y-1.5 rounded-md bg-muted/50 px-3.5 py-3">
            <div className="flex items-center gap-2 text-xs">
              <span className="w-16 text-muted-foreground">{t("connection.health")}</span>
              <code className="font-mono-tabular text-foreground/80">
                {endpoints.health}
              </code>
            </div>
            <div className="flex items-center gap-2 text-xs">
              <span className="w-16 text-muted-foreground">{t("home.stream")}</span>
              <code className="font-mono-tabular text-foreground/80">
                {endpoints.stream}
              </code>
            </div>
          </div>

          {/* Status */}
          <div className="flex items-center gap-3 rounded-md bg-muted/20 px-3.5 py-3 text-sm">
            <StatusDot connected={isConnected} connecting={isConnecting} />
            <span className="text-muted-foreground">
              {isConnected
                ? t("connection.connectingTo", { host: connection.streamHost || "localhost" })
                : isConnecting
                  ? t("home.trying", { host: connection.streamHost || "localhost" })
                  : t("home.notConnected")}
            </span>
            {isConnected && (
              <Button
                asChild
                variant="link"
                size="sm"
                className="ml-auto h-auto p-0"
              >
                <Link href="/dashboard">
                  {t("connection.openDashboard")}
                  <ChevronRight className="size-3.5" />
                </Link>
              </Button>
            )}
          </div>

          {/* Recent Endpoints */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <h4 className="flex items-center gap-2 text-sm font-medium text-foreground">
                <History className="size-3.5 text-muted-foreground" />
                {t("connection.recentEndpoints")}
              </h4>
              {recentEndpoints.length > 0 && (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={handleClearRecent}
                  className="h-7 gap-1 px-2 text-xs text-muted-foreground"
                >
                  <Trash2 className="size-3" />
                  {t("connection.clearRecent")}
                </Button>
              )}
            </div>

            {recentEndpoints.length === 0 ? (
              <p className="py-3 text-center text-xs text-muted-foreground">
                {t("connection.noRecent")}
              </p>
            ) : (
              <ul className="space-y-1">
                {recentEndpoints.map((ep) => (
                  <li key={ep.url} className="group flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => handleSelectRecent(ep.url)}
                      className={cn(
                        "flex flex-1 items-center gap-2.5 rounded-md px-3 py-2 text-left text-sm transition-colors hover:bg-muted/50",
                        ep.url === resolvedUrl && "bg-muted font-medium"
                      )}
                      title={ep.url}
                    >
                      <Radio
                        className={cn(
                          "size-3 shrink-0",
                          ep.url === resolvedUrl && connection.connected
                            ? "text-green-500"
                            : "text-muted-foreground/50"
                        )}
                      />
                      <span className="truncate font-mono-tabular text-xs">
                        {ep.url}
                      </span>
                    </button>
                    <Tooltip><TooltipTrigger asChild><button type="button"
                      onClick={() => handleRemoveRecent(ep.url)} aria-label={t("connection.removeRecent")}
                      className="hidden shrink-0 rounded-sm bg-muted/50 p-1 text-muted-foreground hover:bg-foreground/10 hover:text-foreground group-hover:block">
                      <X className="size-3" /></button></TooltipTrigger>
                      <TooltipContent className="text-[11px] leading-snug">{t("connection.removeRecent")}</TooltipContent></Tooltip>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
