"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Languages, Moon, Radio, Sun } from "lucide-react";
import { cn } from "@/lib/utils";
import StatusPill from "./StatusPill";
import BackendConnectionDialog from "./BackendConnectionDialog";
import { useStreamStatus } from "@/core/robot";
import { useI18n } from "@/core/i18n";
import { Button } from "@/components/ui/button";

const NAV = [
  { href: "/", labelKey: "nav.home" },
  { href: "/dashboard", labelKey: "nav.dashboard" },
  { href: "/mapping", labelKey: "nav.mapping" },
  { href: "/arm-ik", labelKey: "nav.armIk" },
  { href: "/xiaozhi", labelKey: "nav.xiaozhi" },
];

/**
 * AppShell — text nav; icons only for status + language (meaningful actions).
 */
export default function AppShell({
  children,
  title,
  subtitle,
  timestamp,
  showStatus = true,
  visual = false,
  className,
}) {
  const pathname = usePathname();
  const connection = useStreamStatus();
  const { t, locale, setLocale } = useI18n();
  const [connDialogOpen, setConnDialogOpen] = useState(false);
  const [darkMode, setDarkMode] = useState(false);

  useEffect(() => {
    const saved = window.localStorage.getItem("g1-theme");
    const enabled = saved ? saved === "dark" : window.matchMedia?.("(prefers-color-scheme: dark)").matches;
    setDarkMode(Boolean(enabled));
    document.documentElement.classList.toggle("dark", Boolean(enabled));
    document.documentElement.style.colorScheme = enabled ? "dark" : "light";
  }, []);

  const toggleTheme = () => {
    const next = !darkMode;
    setDarkMode(next);
    window.localStorage.setItem("g1-theme", next ? "dark" : "light");
    const apply = () => {
      // Prevent button `transition-colors` from interpolating during the
      // palette swap. The theme change itself must be atomic.
      document.documentElement.classList.add("theme-switching");
      document.documentElement.classList.toggle("dark", next);
      document.documentElement.style.colorScheme = next ? "dark" : "light";
      window.requestAnimationFrame(() => {
        document.documentElement.classList.remove("theme-switching");
      });
    };
    apply();
  };

  useEffect(() => {
    if (!visual) return undefined;
    const prev = document.documentElement.style.overflow;
    document.documentElement.style.overflow = "hidden";
    return () => {
      document.documentElement.style.overflow = prev;
    };
  }, [visual]);

  const topBar = (
    <header className={cn("bg-background", visual && "shrink-0 border-b border-border/40")}>
      <div
        className={cn(
          "flex h-12 items-center gap-5 px-3 sm:gap-6 sm:px-4",
          !visual && "mx-auto h-14 max-w-7xl px-4 sm:px-6",
        )}
      >
        <Link href="/" className="text-sm font-semibold tracking-tight">
          G1
        </Link>

        <nav className="flex items-center gap-5">
          {NAV.map(({ href, labelKey }) => {
            const active =
              href === "/"
                ? pathname === "/"
                : pathname === href || pathname?.startsWith(`${href}/`);
            return (
              <Link
                key={href}
                href={href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "rounded-md px-2.5 py-1.5 text-sm transition-colors",
                  active
                    ? "bg-muted font-medium text-foreground"
                    : "text-muted-foreground hover:bg-muted/60 hover:text-foreground",
                )}
              >
                {t(labelKey)}
              </Link>
            );
          })}
        </nav>

        <div className="ml-auto flex items-center gap-2 sm:gap-3">
          {timestamp != null && (
            <span className="hidden font-mono-tabular text-xs text-muted-foreground sm:inline">
              {timestamp
                ? new Date(timestamp * 1000).toLocaleTimeString(
                    locale === "en" ? "en-US" : "vi-VN",
                  )
                : "--:--:--"}
            </span>
          )}
          {showStatus && (
            <>
              <StatusPill
                connected={connection.connected}
                streamLost={connection.streamLost}
                isConnecting={connection.isConnecting}
              />
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setConnDialogOpen(true)}
                className="h-8 gap-1.5 px-2.5 text-xs"
                title={t("connection.settings")}
              >
                <Radio className="size-3.5 shrink-0" strokeWidth={1.75} />
                <span className="hidden sm:inline">
                  {connection.connected ? t("common.connected") : t("common.connect")}
                </span>
              </Button>
            </>
          )}

          <div
            className="flex h-8 items-center overflow-hidden rounded-md border border-input bg-background text-xs"
            role="group"
            aria-label="Language / Ngôn ngữ"
          >
            <Languages className="ml-2 size-3.5 shrink-0 text-muted-foreground" strokeWidth={1.75} aria-hidden />
            <button
              type="button"
              onClick={() => setLocale("en")}
              className={cn(
                "ml-1 h-full px-2 font-mono-tabular font-medium transition-colors hover:bg-accent",
                locale === "en" && "bg-accent text-accent-foreground",
              )}
              aria-label="English"
              aria-pressed={locale === "en"}
            >
              EN
            </button>
            <button
              type="button"
              onClick={() => setLocale("vi")}
              className={cn(
                "h-full px-2 font-mono-tabular font-medium transition-colors hover:bg-accent",
                locale === "vi" && "bg-accent text-accent-foreground",
              )}
              aria-label="Tiếng Việt"
              aria-pressed={locale === "vi"}
            >
              VI
            </button>
          </div>

          <Button
            type="button"
            variant="outline"
            size="icon"
            onClick={toggleTheme}
            className="size-8"
            title={darkMode ? "Chuyển sang giao diện sáng" : "Chuyển sang giao diện tối"}
            aria-label={darkMode ? "Chuyển sang giao diện sáng" : "Chuyển sang giao diện tối"}
          >
            {darkMode ? <Sun className="size-3.5" /> : <Moon className="size-3.5" />}
          </Button>
        </div>
      </div>
    </header>
  );

  const pageHeading = !visual && (title || subtitle) && (
    <div className="bg-background">
      <div className="mx-auto max-w-7xl px-4 pb-2 pt-8 sm:px-6">
        {title && <h1 className="text-xl font-medium tracking-tight">{title}</h1>}
        {subtitle && (
          <p className="mt-1 text-sm text-muted-foreground">{subtitle}</p>
        )}
      </div>
    </div>
  );

  return (
    <div
      className={cn(
        visual ? "flex h-dvh max-h-dvh flex-col overflow-hidden" : "min-h-screen",
        className,
      )}
    >
      {visual ? (
        topBar
      ) : (
        <>
          <div className="sticky top-0 z-50 bg-background">{topBar}</div>
          {pageHeading}
        </>
      )}

      <main className={cn("flex-1", visual && "min-h-0 overflow-hidden")}>
        {visual ? children : (
          <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">{children}</div>
        )}
      </main>

      <BackendConnectionDialog
        open={connDialogOpen}
        onOpenChange={setConnDialogOpen}
      />
    </div>
  );
}
