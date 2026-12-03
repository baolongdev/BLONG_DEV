"use client";

/**
 * SpeechCatalogPage.jsx — trang ẨN (không có link trong menu chính, chỉ vào
 * bằng URL /speech trực tiếp) để chỉnh câu thoại TTS theo từng sự kiện, cả
 * tiếng Việt lẫn tiếng Anh.
 *
 * Nguồn sự thật là backend (drivers/speech_catalog.py's MESSAGES + override
 * lưu trong state.json's speechOverrides) — trang này chỉ đọc/ghi qua
 * /api/speech/catalog, không tự giữ câu mặc định ở frontend.
 */
import { useCallback, useEffect, useState } from "react";
import { Loader2, RotateCcw, Save, Volume2 } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { useI18n } from "@/core/i18n";
import { useRobotStore } from "@/core/robot";
import { updateAudioAlerts } from "@/core/robot/stateApi";
import { ALERT_GROUPS } from "@/features/mapping/audioEventGroups";

const MUTED_VALUE = "__muted__";
const TTS_VALUE = "__tts__";

const LOCALES = [
  { code: "vi", labelKey: "speech.locale.vi" },
  { code: "en", labelKey: "speech.locale.en" },
];

function LocaleEditor({ eventKey, code, labelKey, entry, busy, t, onSave, onPreview }) {
  const [draft, setDraft] = useState(entry?.override || "");
  // Đồng bộ lại draft khi catalog tải mới (ví dụ sau khi lưu xong ở TAB
  // khác) — nhưng không đè draft đang gõ dở nếu người dùng chưa lưu.
  useEffect(() => { setDraft(entry?.override || ""); }, [entry?.override]);

  const isCustom = Boolean(entry?.override);
  const dirty = draft.trim() !== (entry?.override || "");

  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between">
        <span className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
          {t(labelKey)}
        </span>
        {isCustom && (
          <span className="rounded-full bg-foreground/10 px-1.5 py-0.5 text-[10px] font-medium text-foreground/75">
            {t("speech.customBadge")}
          </span>
        )}
      </div>
      <textarea
        rows={2}
        value={draft}
        placeholder={entry?.default}
        onChange={(e) => setDraft(e.target.value)}
        className="w-full resize-y rounded-md border border-border bg-background px-2 py-1.5 text-sm
                   text-foreground placeholder:text-muted-foreground/70 focus:outline-none
                   focus:ring-1 focus:ring-ring/40"
      />
      <div className="flex flex-wrap items-center gap-1.5">
        <Button size="sm" variant="outline" type="button" disabled={busy || !dirty}
          onClick={() => onSave(eventKey, code, draft)}>
          {busy ? <Loader2 className="size-3.5 animate-spin" /> : <Save className="size-3.5" />}
          {t("speech.save")}
        </Button>
        <Button size="sm" variant="ghost" type="button" disabled={busy || !(draft || entry?.default)?.trim()}
          onClick={() => onPreview(code, draft || entry?.default)}>
          <Volume2 className="size-3.5" />
          {t("speech.preview")}
        </Button>
        {isCustom && (
          <Button size="sm" variant="ghost" type="button" disabled={busy}
            onClick={() => onSave(eventKey, code, "")}>
            <RotateCcw className="size-3.5" />
            {t("speech.reset")}
          </Button>
        )}
      </div>
    </div>
  );
}

function EventRow({ eventKey, catalogEntry, source, library, busy, t, onSave, onPreview, onSourceChange }) {
  return (
    <div className="space-y-2 rounded-lg border border-border/60 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-semibold">{t(`mapping.audio.events.${eventKey}`)}</p>
        <Select value={source || MUTED_VALUE}
          onValueChange={(value) => onSourceChange(eventKey, value === MUTED_VALUE ? null : value)}>
          <SelectTrigger size="sm" className="h-7 w-52 max-w-full text-xs" aria-label={t("speech.source")}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent position="popper" className="max-h-64">
            <SelectItem value={MUTED_VALUE}>{t("mapping.audio.muted")}</SelectItem>
            <SelectItem value={TTS_VALUE}>{t("mapping.audio.tts")}</SelectItem>
            {library.map((item) => <SelectItem key={item.name} value={item.name}>{item.name}</SelectItem>)}
          </SelectContent>
        </Select>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        {LOCALES.map(({ code, labelKey }) => (
          <LocaleEditor
            key={code}
            eventKey={eventKey}
            code={code}
            labelKey={labelKey}
            entry={catalogEntry?.[code]}
            busy={busy}
            t={t}
            onSave={onSave}
            onPreview={onPreview}
          />
        ))}
      </div>
    </div>
  );
}

export default function SpeechCatalogPage() {
  const { t } = useI18n();
  const [catalog, setCatalog] = useState(null);
  const [library, setLibrary] = useState([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const audioAlerts = useRobotStore((state) => state.sharedState?.audioAlerts) || {};

  const fetchCatalog = useCallback(async () => {
    try {
      const r = await fetch(`${resolveApiBase()}/api/speech/catalog`, { cache: "no-store" });
      if (r.ok) setCatalog(await r.json());
    } catch { /* giữ dữ liệu cũ nếu đang có, thử lại ở thao tác kế tiếp */ }
  }, []);

  useEffect(() => { fetchCatalog(); }, [fetchCatalog]);

  useEffect(() => {
    fetch(`${resolveApiBase()}/api/sensors/audio/library`, { cache: "no-store" })
      .then((response) => response.ok ? response.json() : null)
      .then((data) => setLibrary(Array.isArray(data?.items) ? data.items : []))
      .catch(() => {});
  }, []);

  const saveOverride = useCallback(async (key, locale, text) => {
    setBusy(true);
    setMessage(null);
    try {
      const r = await fetch(`${resolveApiBase()}/api/speech/catalog`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ key, locale, text }),
      });
      const d = await r.json().catch(() => null);
      if (!d?.ok) {
        setMessage({ ok: false, text: d?.error || t("speech.saveFailed") });
      } else {
        setCatalog((prev) => ({ ...(prev || {}), [key]: d.catalog }));
        setMessage({ ok: true, text: t("speech.saved") });
      }
    } catch (err) {
      setMessage({ ok: false, text: err.message || String(err) });
    } finally {
      setBusy(false);
    }
  }, [t]);

  const previewText = useCallback(async (locale, text) => {
    if (!text?.trim()) return;
    setBusy(true);
    setMessage(null);
    try {
      const r = await fetch(`${resolveApiBase()}/api/speech/preview`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, locale }),
      });
      const d = await r.json().catch(() => null);
      if (!d?.ok) setMessage({ ok: false, text: d?.error || t("speech.previewFailed") });
    } catch (err) {
      setMessage({ ok: false, text: err.message || String(err) });
    } finally {
      setBusy(false);
    }
  }, [t]);

  if (!catalog) {
    return <div className="p-6 text-sm text-muted-foreground">{t("speech.loading")}</div>;
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6 p-6">
      <div>
        <h1 className="text-xl font-bold">{t("speech.title")}</h1>
        <p className="text-sm text-muted-foreground">{t("speech.hint")}</p>
      </div>

      {message && (
        <p className={cn(
          "rounded-md border px-3 py-2 text-sm",
          message.ok
            ? "border-emerald-300/60 bg-emerald-50 text-emerald-700 dark:border-emerald-800/60 dark:bg-emerald-950/40 dark:text-emerald-300"
            : "border-amber-300/60 bg-amber-50 text-amber-700 dark:border-amber-800/60 dark:bg-amber-950/40 dark:text-amber-300",
        )}>
          {message.text}
        </p>
      )}

      {ALERT_GROUPS.map(({ key: groupKey, events }) => (
        <section key={groupKey} className="space-y-2">
          <h2 className="text-sm font-semibold text-foreground/80">
            {t(`mapping.audio.groups.${groupKey}`)}
          </h2>
          <div className="space-y-2">
            {events.map((eventKey) => (
              <EventRow
                key={eventKey}
                eventKey={eventKey}
                catalogEntry={catalog[eventKey]}
                source={audioAlerts[eventKey]}
                library={library}
                busy={busy}
                t={t}
                onSave={saveOverride}
                onPreview={previewText}
                onSourceChange={updateAudioAlerts}
              />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}
