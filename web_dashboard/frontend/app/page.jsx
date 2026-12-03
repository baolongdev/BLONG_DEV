/**
 * / route — Landing page for Unitree G1 Dashboard.
 *
 * Client-only: PixelBlast is dynamically imported with SSR disabled.
 */
"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import dynamic from "next/dynamic";
import {
  ArrowRight,
  ChevronRight,
  Cpu,
  Gauge,
  History,
  Move3d,
  Radio,
  Radar,
  Trash2,
  Wifi,
  X,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from "@/components/ui/card";
import AppShell from "@/components/common/AppShell";
import LogoLoop from "@/components/common/LogoLoop";
import { useRobotStore } from "@/core/robot";
import { useStreamStatus } from "@/core/robot";
import { resolveStreamUrl } from "@/core/robot/streamConnection";
import { useI18n } from "@/core/i18n";

const PixelBlast = dynamic(() => import("@/components/visual/PixelBlast"), {
  ssr: false,
  loading: () => null,
});

const RECENT_KEY = "g1-recent-endpoints";
const MAX_RECENT = 5;
const ACTIVITY_KEY = "g1-connection-activity";
const MAX_ACTIVITY = 10;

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

function getActivity() {
  if (typeof window === "undefined") return [];
  try {
    return JSON.parse(localStorage.getItem(ACTIVITY_KEY) || "[]");
  } catch {
    return [];
  }
}

function addActivity(event) {
  const list = getActivity();
  list.unshift({ event, ts: Date.now() });
  localStorage.setItem(ACTIVITY_KEY, JSON.stringify(list.slice(0, MAX_ACTIVITY)));
}

function normalizeUrl(raw) {
  if (!raw || typeof raw !== "string") return null;
  let url = raw.trim();
  if (!url) return null;
  if (url.startsWith("/")) return url;
  // Strip trailing /api/stream or /stream so deriveEndpoints can append correctly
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

function formatTime(ts, t, locale) {
  if (!ts) return "";
  const d = new Date(ts);
  const now = new Date();
  const diffMin = Math.floor((now - d) / 60000);
  if (diffMin < 1) return t("home.justNow");
  if (diffMin < 60) return t("home.minutesAgo", { n: diffMin });
  const diffH = Math.floor(diffMin / 60);
  if (diffH < 24) return t("home.hoursAgo", { n: diffH });
  return d.toLocaleDateString(locale === "en" ? "en-US" : "vi-VN");
}

// ─── Hero ───────────────────────────────────────────────────────────────────

function HeroSection() {
  const { t } = useI18n();
  return (
    <section className="relative overflow-hidden border-b border-border/40">
      {/* PixelBlast background — pointer-events-none on wrapper, auto on canvas */}
      <div className="pointer-events-none absolute inset-0 opacity-25">
        <PixelBlast
          variant="square"
          pixelSize={6}
          color="#3B82F6"
          patternScale={3}
          patternDensity={0.72}
          pixelSizeJitter={0.15}
          enableRipples
          rippleSpeed={0.25}
          rippleThickness={0.09}
          rippleIntensityScale={0.8}
          liquid={false}
          speed={0.22}
          edgeFade={0.32}
          transparent
        />
      </div>

      {/* Static CSS grid fallback */}
      <div
        className="absolute inset-0 opacity-[0.04]"
        style={{
          backgroundImage:
            "linear-gradient(var(--border) 1px, transparent 1px), linear-gradient(90deg, var(--border) 1px, transparent 1px)",
          backgroundSize: "48px 48px",
        }}
        aria-hidden="true"
      />

      <div className="relative mx-auto max-w-7xl px-4 py-24 text-center sm:px-6 sm:py-32">
        <Badge variant="secondary" className="mb-6 font-mono-tabular text-xs">
          {t("home.heroBadge")}
        </Badge>

        <h1 className="mx-auto max-w-3xl text-4xl font-semibold tracking-tight sm:text-5xl lg:text-6xl">
          {t("home.heroTitle")}
        </h1>

        <p className="mx-auto mt-5 max-w-2xl text-base text-muted-foreground sm:mt-6 sm:text-lg">
          {t("home.heroDescription")}
        </p>

        <div className="mt-8 flex items-center justify-center gap-4">
          <Button asChild size="lg" className="gap-2 px-6 py-3 text-base">
            <a href="#connect">
              <Radio className="size-4" />
              {t("home.getStarted")}
            </a>
          </Button>
          <Button asChild variant="outline" size="lg" className="gap-2 px-6 py-3 text-base">
            <Link href="/dashboard">
              {t("home.openDashboard")}
              <ArrowRight className="size-4" />
            </Link>
          </Button>
        </div>

        {/* Logo loop */}
        <div className="mt-12 h-10 w-full max-w-2xl mx-auto overflow-hidden">
          <LogoLoop
            logos={[
              {
                src: "https://aclab-hcmut.github.io/vi/img/logo.svg",
                alt: "ACLAB logo",
                title: "ACLAB — HCMUT",
                href: "https://aclab-hcmut.github.io/",
              },
              {
                src: "https://hcmut.edu.vn/img/nhanDienThuongHieu/01_logobachkhoasang.png",
                alt: "Bach Khoa HCMUT logo",
                title: "Đại học Bách Khoa TP.HCM",
                href: "https://hcmut.edu.vn",
              },
              {
                src: "https://heineken-vietnam.com.vn/images/logo-hnk.png",
                alt: "Heineken Vietnam logo",
                title: "Heineken Vietnam",
                href: "https://heineken-vietnam.com.vn",
              },
            ]}
            speed={60}
            direction="left"
            logoHeight={34}
            gap={48}
            hoverSpeed={0}
            fadeOut
            fadeOutColor="var(--background)"
            scaleOnHover
            ariaLabel={t("home.partners")}
          />
        </div>
      </div>
    </section>
  );
}

// ─── Connection Area ────────────────────────────────────────────────────────

function ConnectionArea() {
  const { t } = useI18n();
  const streamUrl = useRobotStore((s) => s.streamUrl);
  const setStreamUrl = useRobotStore((s) => s.setStreamUrl);
  const connection = useStreamStatus();

  const [inputUrl, setInputUrl] = useState("");
  const [recentEndpoints, setRecentEndpoints] = useState([]);

  // Load from localStorage on mount
  useEffect(() => {
    setRecentEndpoints(getRecentEndpoints());
    if (streamUrl && streamUrl !== "/api/stream") setInputUrl(streamUrl);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const resolvedUrl = useMemo(() => normalizeUrl(inputUrl), [inputUrl]);
  const endpoints = useMemo(() => {
    if (!resolvedUrl) return { health: "/api/health", stream: "/api/stream" };
    // Use resolveStreamUrl to get the actual stream endpoint
    const streamEndpoint = resolveStreamUrl(resolvedUrl);
    const base = streamEndpoint.replace(/\/api\/stream$/, "");
    return { health: `${base}/api/health`, stream: streamEndpoint };
  }, [resolvedUrl]);

  const isConnected = connection.connected && !connection.streamLost;
  const isConnecting = connection.isConnecting;

  const handleConnect = useCallback(() => {
    const base = resolvedUrl || "/api/stream";
    const streamUrl = base.startsWith("/") ? base : base.replace(/\/api\/stream\/?$/, "");
    setStreamUrl(streamUrl);
    saveRecentEndpoint(streamUrl);
    setRecentEndpoints(getRecentEndpoints());
    addActivity({ type: "connected", host: streamUrl });
  }, [resolvedUrl, setStreamUrl]);

  const handleDisconnect = useCallback(() => {
    setStreamUrl("");
    addActivity({ type: "disconnected" });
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
    <section id="connect" className="scroll-mt-20">
      <div className="mx-auto max-w-7xl px-4 py-16 sm:px-6 sm:py-20">
        <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
          {/* Connection Card */}
          <Card className="border-0 bg-muted/20 shadow-none">
            <CardHeader className="p-6 pb-3">
              <CardTitle className="flex items-center gap-2">
                <Radio className="size-4 text-muted-foreground" />
                {t("home.connectTitle")}
              </CardTitle>
              <CardDescription>
                {t("home.connectDescription")}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-5 p-6">
              <div className="space-y-2.5">
                <label
                  htmlFor="backend-url"
                  className="text-sm font-medium text-foreground"
                >
                  {t("home.backendUrl")}
                </label>
                <div className="flex gap-3">
                  <input
                    id="backend-url"
                    type="text"
                    value={inputUrl}
                    onChange={(e) => setInputUrl(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && handleConnect()}
                    placeholder="http://100.89.134.15:8080"
                    className="flex-1 rounded-md border border-border bg-background px-3.5 py-2.5 text-sm font-mono-tabular placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-ring"
                  />
                  {isConnected ? (
                    <Button
                      variant="outline"
                      onClick={handleDisconnect}
                      className="shrink-0 gap-1.5 px-4 py-2.5"
                    >
                      <X className="size-3.5" />
                      {t("common.disconnect")}
                    </Button>
                  ) : (
                    <Button
                      onClick={handleConnect}
                      disabled={isConnecting}
                      className="shrink-0 gap-1.5 px-4 py-2.5"
                    >
                      {isConnecting ? (
                        <>
                          <Wifi className="size-3.5 animate-pulse" />
                          {t("status.connecting")}
                        </>
                      ) : (
                        <>
                          <Wifi className="size-3.5" />
                          {t("home.connectToG1")}
                        </>
                      )}
                    </Button>
                  )}
                </div>
              </div>

              {/* Derived endpoints */}
              <div className="space-y-1.5 rounded-md bg-muted/50 px-3.5 py-3">
                <div className="flex items-center gap-2 text-xs">
                  <span className="w-16 text-muted-foreground">{t("home.health")}</span>
                  <code className="font-mono-tabular text-foreground/80">
                    {endpoints.health || "/api/health"}
                  </code>
                </div>
                <div className="flex items-center gap-2 text-xs">
                  <span className="w-16 text-muted-foreground">{t("home.stream")}</span>
                  <code className="font-mono-tabular text-foreground/80">
                    {endpoints.stream || "/api/stream"}
                  </code>
                </div>
              </div>

              {/* Status */}
              <div className="flex items-center gap-3 rounded-md bg-muted/50 px-3.5 py-3 text-sm">
                <StatusDot connected={isConnected} connecting={isConnecting} />
                <span className="text-muted-foreground">
                  {isConnected
                    ? t("home.connectedTo", { host: connection.streamHost || "localhost" })
                    : isConnecting
                      ? t("home.trying", { host: connection.streamHost || "localhost" })
                      : t("home.notConnected")}
                </span>
                {isConnected && (
                  <Button asChild variant="link" size="sm" className="ml-auto h-auto p-0">
                    <Link href="/dashboard">
                      {t("home.openDashboard")}
                      <ChevronRight className="size-3.5" />
                    </Link>
                  </Button>
                )}
              </div>
            </CardContent>
          </Card>

          {/* Recent Endpoints */}
          <Card className="border-0 bg-muted/20 shadow-none">
            <CardHeader className="p-6 pb-3">
              <div className="flex items-center justify-between">
                <CardTitle className="flex items-center gap-2">
                  <History className="size-4 text-muted-foreground" />
                  {t("home.recentEndpoints")}
                </CardTitle>
                {recentEndpoints.length > 0 && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={handleClearRecent}
                    className="h-7 gap-1 px-2 text-xs text-muted-foreground"
                  >
                    <Trash2 className="size-3" />
                    {t("common.clear")}
                  </Button>
                )}
              </div>
              <CardDescription>{t("home.recentDescription")}</CardDescription>
            </CardHeader>
            <CardContent className="p-6 pt-0">
              {recentEndpoints.length === 0 ? (
                <p className="py-4 text-center text-sm text-muted-foreground">
                  {t("home.noRecent")}
                </p>
              ) : (
                <ul className="space-y-1.5">
                  {recentEndpoints.map((ep) => (
                    <li key={ep.url} className="group flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => handleSelectRecent(ep.url)}
                        className={cn(
                          "flex flex-1 items-center gap-2.5 rounded-md px-3 py-2 text-left text-sm transition-colors hover:bg-muted/50",
                          ep.url === resolvedUrl && "bg-muted font-medium",
                        )}
                        title={ep.url}
                      >
                        <Radio
                          className={cn(
                            "size-3 shrink-0",
                            ep.url === resolvedUrl && connection.connected
                              ? "text-green-500"
                              : "text-muted-foreground/50",
                          )}
                        />
                        <span className="truncate font-mono-tabular text-xs">{ep.url}</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => handleRemoveRecent(ep.url)}
                        className="hidden shrink-0 rounded p-1 text-muted-foreground/50 hover:text-destructive group-hover:block"
                        title={t("common.remove")}
                      >
                        <X className="size-3" />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </section>
  );
}

function StatusDot({ connected, connecting }) {
  return (
    <span
      className={cn(
        "size-2 shrink-0 rounded-full",
        connected ? "bg-green-500" : connecting ? "bg-amber-500 animate-pulse" : "bg-muted-foreground/30",
      )}
      aria-hidden="true"
    />
  );
}

// ─── Activity ───────────────────────────────────────────────────────────────

function ActivitySection() {
  const { t, locale } = useI18n();
  const [activity, setActivity] = useState([]);

  useEffect(() => {
    setActivity(getActivity());
    const onStorage = (e) => {
      if (e.key === ACTIVITY_KEY) setActivity(getActivity());
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  if (activity.length === 0) return null;

  return (
    <section className="border-t border-border/40">
      <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
        <h2 className="mb-4 text-sm font-medium text-muted-foreground">{t("home.connectionActivity")}</h2>
        <ul className="space-y-1">
          {activity.slice(0, 5).map((a, i) => (
            <li key={`${a.ts}-${i}`} className="flex items-center gap-3 text-xs">
              <span className="font-mono-tabular text-muted-foreground/60">
                {formatTime(a.ts, t, locale)}
              </span>
              <span className="text-foreground/80">
                {a.event?.type === "connected"
                  ? t("home.activityConnected", { host: a.event.host })
                  : a.event?.type === "disconnected"
                    ? t("home.activityDisconnected")
                    : a.event === "Disconnected"
                      ? t("home.activityDisconnected")
                      : typeof a.event === "string" && a.event.startsWith("Connected to ")
                        ? t("home.activityConnected", { host: a.event.slice(13) })
                        : a.event}
              </span>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

// ─── Explore ────────────────────────────────────────────────────────────────

const FEATURES = [
  {
    icon: Gauge,
    titleKey: "home.features.dashboardTitle",
    descriptionKey: "home.features.dashboardDescription",
    href: "/dashboard",
    linkKey: "home.features.dashboardLink",
  },
  {
    icon: Radar,
    titleKey: "home.features.lidarTitle",
    descriptionKey: "home.features.lidarDescription",
    href: "/dashboard#cam-bien",
    linkKey: "home.features.lidarLink",
  },
  {
    icon: Cpu,
    titleKey: "home.features.camerasTitle",
    descriptionKey: "home.features.camerasDescription",
    // Dời sang Mapping (panel Camera) — trang Pose ẩn rồi, không còn ở đó.
    href: "/mapping",
    linkKey: "home.features.camerasLink",
  },
  {
    icon: Move3d,
    titleKey: "home.features.armTitle",
    descriptionKey: "home.features.armDescription",
    href: "/arm-ik",
    linkKey: "home.features.armLink",
  },
];

function ExploreSection() {
  const { t } = useI18n();
  return (
    <section className="border-t border-border/40">
      <div className="mx-auto max-w-7xl px-4 py-16 sm:px-6 sm:py-20">
        <h2 className="mb-2 text-lg font-medium tracking-tight">{t("home.exploreTitle")}</h2>
        <p className="mb-10 text-sm text-muted-foreground">
          {t("home.exploreDescription")}
        </p>

        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {FEATURES.map((f) => (
            <Link key={f.href + f.titleKey} href={f.href} className="group block">
              <Card className="h-full border-0 bg-muted/20 shadow-none transition-colors hover:bg-muted/40">
                <CardHeader className="p-5 pb-3">
                  <f.icon className="mb-1 size-5 text-muted-foreground" strokeWidth={1.5} />
                  <CardTitle className="text-sm">{t(f.titleKey)}</CardTitle>
                  <CardDescription className="text-xs leading-relaxed">
                    {t(f.descriptionKey)}
                  </CardDescription>
                </CardHeader>
                <CardContent className="p-5 pt-0">
                  <span className="inline-flex items-center gap-1 text-xs font-medium text-foreground/70 group-hover:text-foreground">
                    {t(f.linkKey)}
                    <ChevronRight className="size-3 transition-transform group-hover:translate-x-0.5" />
                  </span>
                </CardContent>
              </Card>
            </Link>
          ))}
        </div>
      </div>
    </section>
  );
}

// ─── Footer ─────────────────────────────────────────────────────────────────

function Footer() {
  return (
    <footer className="border-t border-border/40">
      <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-6 sm:px-6">
        <span className="text-xs text-muted-foreground">Unitree G1 EDU Dashboard</span>
        <span className="font-mono-tabular text-xs text-muted-foreground/60">v1.0.0</span>
      </div>
    </footer>
  );
}

// ─── Page ───────────────────────────────────────────────────────────────────

export default function LandingPage() {
  return (
    <AppShell showStatus={false}>
      <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6">
        <HeroSection />
        <ConnectionArea />
        <ActivitySection />
        <ExploreSection />
        <Footer />
      </div>
    </AppShell>
  );
}
