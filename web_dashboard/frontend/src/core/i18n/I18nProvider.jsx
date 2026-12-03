"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import en from "./messages/en";
import vi from "./messages/vi";
import { stateService } from "@/core/state/stateService";

const MESSAGES = { en, vi };

const I18nContext = createContext(null);

function getByPath(obj, path) {
  if (!path) return undefined;
  const parts = path.split(".");
  let cur = obj;
  for (const p of parts) {
    if (cur == null || typeof cur !== "object") return undefined;
    cur = cur[p];
  }
  return cur;
}

function interpolate(str, vars) {
  if (!vars || typeof str !== "string") return str;
  return str.replace(/\{(\w+)\}/g, (_, key) =>
    vars[key] != null ? String(vars[key]) : `{${key}}`,
  );
}

export function I18nProvider({ children, defaultLocale = "vi" }) {
  // Keep the first client render identical to the server render. Reading
  // localStorage during the state initializer can produce a hydration
  // mismatch when the persisted locale differs from defaultLocale.
  const [locale, setLocaleState] = useState(defaultLocale);
  const [ready, setReady] = useState(false);
  const applyingRemoteRef = useRef(false);

  // Load from backend on mount + subscribe realtime (backend is source of truth)
  useEffect(() => {
    let mounted = true;
    const saved = window.localStorage.getItem("g1-locale");
    if (saved === "en" || saved === "vi") setLocaleState(saved);
    (async () => {
      try {
        const state = await stateService.init();
        if (!mounted) return;
        const backendLocale = state?.locale;
        if (backendLocale === "en" || backendLocale === "vi") {
          applyingRemoteRef.current = true;
          setLocaleState(backendLocale);
        }
      } catch {
        // Keep the locally remembered locale when the backend is offline.
      } finally {
        if (mounted) setReady(true);
      }
    })();
    const unsubscribe = stateService.on("locale", (next) => {
      if (!mounted) return;
      if (next === "en" || next === "vi") {
        applyingRemoteRef.current = true;
        setLocaleState(next);
      }
    });
    return () => { mounted = false; unsubscribe(); };
  }, []);

  // Sync locale changes to backend (skip if change came from backend)
  useEffect(() => {
    if (!ready) return;
    if (applyingRemoteRef.current) {
      applyingRemoteRef.current = false;
    } else {
      stateService.save({ locale }).catch(() => {});
    }
    if (typeof document !== "undefined") {
      document.documentElement.lang = locale === "en" ? "en" : "vi";
    }
    if (typeof window !== "undefined") {
      window.localStorage.setItem("g1-locale", locale);
    }
  }, [locale, ready]);

  const setLocale = useCallback((next) => {
    if (next === "en" || next === "vi") {
      setLocaleState(next);
      if (typeof window !== "undefined") window.localStorage.setItem("g1-locale", next);
    }
  }, []);

  const toggleLocale = useCallback(() => {
    setLocaleState((prev) => (prev === "vi" ? "en" : "vi"));
  }, []);

  const t = useCallback(
    (key, vars) => {
      const dict = MESSAGES[locale] || MESSAGES.vi;
      const fallback = MESSAGES.vi;
      const raw = getByPath(dict, key) ?? getByPath(fallback, key) ?? key;
      return interpolate(raw, vars);
    },
    [locale],
  );

  const value = useMemo(
    () => ({
      locale,
      setLocale,
      toggleLocale,
      t,
      ready,
    }),
    [locale, setLocale, toggleLocale, t, ready],
  );

  // The first render uses defaultLocale on both server and client, so the
  // tree can remain visible while the persisted/backend locale is resolved.
  // Hiding the entire app here makes a slow or CORS-blocked state request look
  // like a blank page.
  return (
    <I18nContext.Provider value={value}>
      {children}
    </I18nContext.Provider>
  );
}

export function useI18n() {
  const ctx = useContext(I18nContext);
  if (!ctx) {
    throw new Error("useI18n must be used within I18nProvider");
  }
  return ctx;
}

export default I18nProvider;
