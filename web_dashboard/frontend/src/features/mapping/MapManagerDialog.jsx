"use client";

/**
 * MapManagerDialog — trung tâm quản lý thư viện bản đồ SLAM.
 *
 * Tạo · Lưu · Xem · Nạp để quét tiếp · Đổi tên · Tải về (.g1map/.pcd/.ply) ·
 * Nhập file (kéo thả) · Xóa. Mọi thao tác đi qua backend nên các tab khác
 * đồng bộ ngay qua SSE (xem useMapLibrary).
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Check,
  Download,
  Eye,
  FolderInput,
  HardDrive,
  Layers,
  Loader2,
  Pencil,
  Plus,
  Radio,
  Save,
  Search,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { useI18n } from "@/core/i18n";
import { mapService } from "@/core/maps/mapService";
import { formatBytes, formatExtent, formatMapDate, formatPoints } from "./mapFormat";

const SORTS = ["newest", "oldest", "name", "points", "size"];
const DOWNLOAD_FORMATS = ["g1map", "pcd", "ply"];

/* ── Nút hai bước: bấm lần đầu hỏi lại, lần hai mới chạy ───────────────── */
function ConfirmButton({ icon: Icon, label, confirmLabel, onConfirm, busy, danger }) {
  const [armed, setArmed] = useState(false);
  const timerRef = useRef(null);

  useEffect(() => () => clearTimeout(timerRef.current), []);

  const arm = () => {
    setArmed(true);
    clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => setArmed(false), 4000);
  };

  if (armed) {
    return (
      <button
        type="button"
        onClick={() => { clearTimeout(timerRef.current); setArmed(false); onConfirm(); }}
        className={cn(
          "inline-flex h-7 items-center gap-1 whitespace-nowrap rounded-sm px-2 text-xs font-medium",
          danger ? "bg-destructive text-destructive-foreground" : "bg-foreground text-background",
        )}
      >
        <Check className="size-3.5" /> {confirmLabel}
      </button>
    );
  }

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span tabIndex={0}>
          <button type="button" aria-label={label} disabled={busy} onClick={arm}
            className={cn(
              "inline-flex size-7 items-center justify-center rounded-sm bg-muted/50 text-muted-foreground transition-colors hover:bg-foreground/10 hover:text-foreground disabled:opacity-40",
              danger && "hover:bg-destructive/10 hover:text-destructive",
            )}>
            {busy ? <Loader2 className="size-3.5 animate-spin" /> : <Icon className="size-3.5" />}
          </button>
        </span>
      </TooltipTrigger>
      <TooltipContent className="text-[11px] leading-snug">{label}</TooltipContent>
    </Tooltip>
  );
}

/* ── Menu tải về: g1map / pcd / ply ────────────────────────────────────── */
function DownloadMenu({ mapId, label }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => {
      if (ref.current && !ref.current.contains(e.target)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  return (
    <div className="relative" ref={ref}>
      <Tooltip>
        <TooltipTrigger asChild>
          <button type="button" aria-label={label} onClick={() => setOpen((v) => !v)}
            className="inline-flex size-7 items-center justify-center rounded-sm bg-muted/50 text-muted-foreground transition-colors hover:bg-foreground/10 hover:text-foreground">
            <Download className="size-3.5" />
          </button>
        </TooltipTrigger>
        <TooltipContent className="text-[11px] leading-snug">{label}</TooltipContent>
      </Tooltip>
      {open && (
        <div className="absolute right-0 top-8 z-50 min-w-28 overflow-hidden rounded-md border border-border bg-background py-1 shadow-md">
          {DOWNLOAD_FORMATS.map((fmt) => (
            <a
              key={fmt}
              href={mapService.downloadUrl(mapId, fmt)}
              download
              onClick={() => setOpen(false)}
              className="block px-3 py-1.5 text-xs text-muted-foreground hover:bg-foreground/10 hover:text-foreground"
            >
              .{fmt}
            </a>
          ))}
        </div>
      )}
    </div>
  );
}

/* ── Một dòng map ──────────────────────────────────────────────────────── */
function MapRow({ map, isActive, busyId, onView, onExitView, onLoad, onRename, onDelete, t }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(map.name || "");
  const busy = busyId === map.id;

  const commit = () => {
    setEditing(false);
    const next = draft.trim();
    if (next && next !== map.name) onRename(map, next);
    else setDraft(map.name || "");
  };

  return (
    <tr className={cn("border-b border-border/50 last:border-0", isActive && "bg-muted/40")}>
      <td className="max-w-[22rem] px-4 py-2.5 align-top">
        {editing ? (
          <Input
            autoFocus
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onBlur={commit}
            onKeyDown={(e) => {
              if (e.key === "Enter") commit();
              if (e.key === "Escape") { setDraft(map.name || ""); setEditing(false); }
            }}
            className="h-7 text-sm"
          />
        ) : (
          <div className="flex items-center gap-2">
            <span className="truncate font-medium">{map.name}</span>
            {isActive && (
              <span className="inline-flex shrink-0 items-center gap-1 rounded-sm bg-foreground px-1.5 py-0.5 text-[10px] font-medium text-background">
                <Eye className="size-2.5" /> {t("mapping.viewing")}
              </span>
            )}
            {map.source === "import" && (
              <span className="shrink-0 rounded-sm bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                {t("mapping.imported")}
              </span>
            )}
          </div>
        )}
        {map.note && !editing && (
          <p className="mt-0.5 truncate text-xs text-muted-foreground">{map.note}</p>
        )}
      </td>

      <td className="whitespace-nowrap px-3 py-2.5 text-right align-top font-mono-tabular text-xs">
        {formatPoints(map.points)}
        <span className="mt-0.5 block text-[10px] text-muted-foreground">
          {formatPoints(map.groundPoints)} {t("mapping.ground")} ·{" "}
          {formatPoints(map.obstaclePoints)} {t("mapping.obstacle")}
        </span>
      </td>

      <td className="whitespace-nowrap px-3 py-2.5 text-right align-top font-mono-tabular text-xs">
        {formatBytes(map.sizeBytes)}
      </td>

      <td className="whitespace-nowrap px-3 py-2.5 text-right align-top font-mono-tabular text-xs text-muted-foreground">
        {formatExtent(map.bounds)}
      </td>

      <td className="whitespace-nowrap px-3 py-2.5 text-right align-top font-mono-tabular text-xs text-muted-foreground">
        {map.scan?.frames ? t("mapping.frames", { n: map.scan.frames }) : "—"}
        {map.scan?.durationS ? (
          <span className="mt-0.5 block text-[10px]">{Math.round(map.scan.durationS)}s</span>
        ) : null}
      </td>

      <td className="whitespace-nowrap px-3 py-2.5 text-right align-top font-mono-tabular text-xs text-muted-foreground">
        {formatMapDate(map.createdAt)}
      </td>

      <td className="px-3 py-2.5 align-top">
        <div className="flex items-center justify-end gap-0.5">
          <Tooltip><TooltipTrigger asChild><button type="button"
            aria-label={isActive ? t("mapping.exitView") : t("mapping.view")}
            onClick={() => (isActive ? onExitView() : onView(map))}
            className={cn("inline-flex size-7 items-center justify-center rounded-sm bg-muted/50 transition-colors hover:bg-foreground/10 hover:text-foreground",
              isActive ? "text-foreground" : "text-muted-foreground")}>
            {busy ? <Loader2 className="size-3.5 animate-spin" /> : <Eye className="size-3.5" />}
          </button></TooltipTrigger><TooltipContent className="text-[11px] leading-snug">
            {isActive ? t("mapping.exitView") : t("mapping.view")}
          </TooltipContent></Tooltip>

          <ConfirmButton
            icon={Layers}
            label={t("mapping.loadIntoSlam")}
            confirmLabel={t("mapping.loadConfirm")}
            onConfirm={() => onLoad(map)}
            busy={busy}
          />

          <Tooltip><TooltipTrigger asChild><button type="button" aria-label={t("mapping.rename")}
            onClick={() => { setDraft(map.name || ""); setEditing(true); }}
            className="inline-flex size-7 items-center justify-center rounded-sm bg-muted/50 text-muted-foreground transition-colors hover:bg-foreground/10 hover:text-foreground">
            <Pencil className="size-3.5" />
          </button></TooltipTrigger><TooltipContent className="text-[11px] leading-snug">
            {t("mapping.rename")}
          </TooltipContent></Tooltip>

          <DownloadMenu mapId={map.id} label={t("mapping.download")} />

          <ConfirmButton
            danger
            icon={Trash2}
            label={t("mapping.delete")}
            confirmLabel={t("mapping.deleteConfirm")}
            onConfirm={() => onDelete(map)}
            busy={busy}
          />
        </div>
      </td>
    </tr>
  );
}

/* ── Dialog ────────────────────────────────────────────────────────────── */
export default function MapManagerDialog({ open, onOpenChange, library }) {
  const { t } = useI18n();
  const { maps, storage, loading, error, refresh, active } = library;

  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("newest");
  const [form, setForm] = useState(null); // "save" | "session"
  const [formName, setFormName] = useState("");
  const [formNote, setFormNote] = useState("");
  const [busyId, setBusyId] = useState(null);
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState(null); // {kind, text}
  const [dragging, setDragging] = useState(false);
  const fileRef = useRef(null);

  const say = useCallback((kind, text) => setNotice({ kind, text }), []);

  useEffect(() => {
    if (!notice) return undefined;
    const id = setTimeout(() => setNotice(null), 4000);
    return () => clearTimeout(id);
  }, [notice]);

  const run = useCallback(async (fn, { id = null } = {}) => {
    setBusyId(id);
    setPending(true);
    try {
      return await fn();
    } catch (e) {
      say("error", e.message || String(e));
      return null;
    } finally {
      setBusyId(null);
      setPending(false);
    }
  }, [say]);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = q
      ? maps.filter((m) =>
          `${m.name || ""} ${m.note || ""}`.toLowerCase().includes(q))
      : [...maps];

    const by = {
      newest: (a, b) => (b.createdAt || 0) - (a.createdAt || 0),
      oldest: (a, b) => (a.createdAt || 0) - (b.createdAt || 0),
      name: (a, b) => (a.name || "").localeCompare(b.name || ""),
      points: (a, b) => (b.points || 0) - (a.points || 0),
      size: (a, b) => (b.sizeBytes || 0) - (a.sizeBytes || 0),
    };
    return list.sort(by[sort] || by.newest);
  }, [maps, query, sort]);

  /* ── Thao tác ── */
  const submitForm = () =>
    run(async () => {
      if (form === "session") {
        const res = await mapService.newSession(formName);
        say("ok", t("mapping.sessionStarted", { name: res.active?.sessionName || formName }));
      } else {
        const res = await mapService.save({ name: formName, note: formNote });
        say("ok", t("mapping.saved", { name: res.map?.name || formName }));
      }
      setForm(null);
      setFormName("");
      setFormNote("");
      await refresh();
    });

  const importFiles = (files) => {
    const file = files?.[0];
    if (!file) return;
    run(async () => {
      const res = await mapService.importFile(file);
      say("ok", t("mapping.importedName", { name: res.map?.name || file.name }));
      await refresh();
    });
  };

  const onView = (map) =>
    run(() => mapService.setActive(map.id), { id: map.id });
  const onExitView = () => run(() => mapService.setActive(null));
  const onLoad = (map) =>
    run(async () => {
      const res = await mapService.load(map.id);
      say("ok", t("mapping.loaded", { n: formatPoints(res.loaded) }));
    }, { id: map.id });
  const onRename = (map, name) =>
    run(async () => {
      await mapService.update(map.id, { name });
      await refresh();
    }, { id: map.id });
  const onDelete = (map) =>
    run(async () => {
      await mapService.remove(map.id);
      say("ok", t("mapping.deleted", { name: map.name }));
      await refresh();
    }, { id: map.id });

  const headerDesc = t("mapping.managerDesc", {
    count: maps.length,
    size: formatBytes(storage?.bytes || 0),
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        className="h-[min(46rem,88vh)] max-w-[min(72rem,95vw)] gap-0 p-0 sm:max-w-[min(72rem,95vw)]"
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          importFiles(e.dataTransfer?.files);
        }}
      >
        <DialogHeader>
          <DialogTitle>{t("mapping.managerTitle")}</DialogTitle>
          <DialogDescription>{headerDesc}</DialogDescription>
        </DialogHeader>

        {/* Thanh công cụ */}
        <div className="flex flex-wrap items-center gap-2 border-b border-border px-6 py-3">
          <div className="relative min-w-48 flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t("mapping.search")}
              className="h-8 pl-8 text-xs"
            />
          </div>

          <Select value={sort} onValueChange={setSort}>
            <SelectTrigger size="sm" className="h-8 w-40 bg-muted/40 text-xs" aria-label={t("mapping.sortBy")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent position="popper">
              {SORTS.map((s) => (
                <SelectItem key={s} value={s} className="text-xs">
                  {t(`mapping.sort_${s}`)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <div className="ml-auto flex items-center gap-1.5">
            <Button
              size="sm"
              variant="outline"
              className="h-8 gap-1.5 text-xs"
              onClick={() => { setForm("session"); setFormName(""); }}
            >
              <Plus className="size-3.5" /> {t("mapping.newScan")}
            </Button>
            <Button
              size="sm"
              variant="outline"
              className="h-8 gap-1.5 text-xs"
              onClick={() => fileRef.current?.click()}
            >
              <Upload className="size-3.5" /> {t("mapping.importFile")}
            </Button>
            <Button
              size="sm"
              className="h-8 gap-1.5 text-xs"
              onClick={() => { setForm("save"); setFormName(active?.sessionName || ""); }}
            >
              <Save className="size-3.5" /> {t("mapping.saveCurrent")}
            </Button>
            <input
              ref={fileRef}
              type="file"
              accept=".g1map,.pcd,.ply"
              className="hidden"
              onChange={(e) => { importFiles(e.target.files); e.target.value = ""; }}
            />
          </div>
        </div>

        {/* Form tạo / lưu */}
        {form && (
          <div className="flex flex-wrap items-end gap-2 border-b border-border bg-muted/25 px-6 py-3">
            <label className="flex-1 min-w-56 text-xs">
              <span className="mb-1 block text-muted-foreground">{t("mapping.nameLabel")}</span>
              <Input
                autoFocus
                value={formName}
                onChange={(e) => setFormName(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && submitForm()}
                placeholder={t("mapping.namePlaceholder")}
                className="h-8 text-xs"
              />
            </label>
            {form === "save" && (
              <label className="flex-1 min-w-56 text-xs">
                <span className="mb-1 block text-muted-foreground">{t("mapping.noteLabel")}</span>
                <Input
                  value={formNote}
                  onChange={(e) => setFormNote(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && submitForm()}
                  placeholder={t("mapping.notePlaceholder")}
                  className="h-8 text-xs"
                />
              </label>
            )}
            <div className="flex gap-1.5">
              <Button size="sm" className="h-8 gap-1.5 text-xs" disabled={pending} onClick={submitForm}>
                {pending ? <Loader2 className="size-3.5 animate-spin" /> : <Check className="size-3.5" />}
                {form === "session" ? t("mapping.startScan") : t("common.save")}
              </Button>
              <Button
                size="sm"
                variant="ghost"
                className="h-8 text-xs"
                onClick={() => setForm(null)}
              >
                {t("mapping.cancel")}
              </Button>
            </div>
            <p className="w-full text-[11px] leading-snug text-muted-foreground">
              {form === "session" ? t("mapping.newScanHint") : t("mapping.saveHint")}
            </p>
          </div>
        )}

        {/* Thông báo */}
        {(notice || error) && (
          <div
            className={cn(
              "flex items-center gap-2 border-b border-border px-6 py-2 text-xs",
              notice?.kind === "ok"
                ? "bg-success/10 text-success"
                : "bg-destructive/10 text-destructive",
            )}
          >
            {notice?.kind === "ok" ? <Check className="size-3.5 shrink-0" /> : <X className="size-3.5 shrink-0" />}
            <span className="truncate">{notice?.text || error}</span>
          </div>
        )}

        {/* Bảng */}
        <div className="custom-scroll relative flex-1 overflow-auto">
          {dragging && (
            <div className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center bg-background/85">
              <div className="flex items-center gap-2 rounded-md border-2 border-dashed border-foreground/30 px-6 py-4 text-sm text-muted-foreground">
                <FolderInput className="size-4" /> {t("mapping.dropHere")}
              </div>
            </div>
          )}

          {loading ? (
            <div className="flex h-40 items-center justify-center gap-2 text-xs text-muted-foreground">
              <Loader2 className="size-4 animate-spin" /> {t("common.loading")}
            </div>
          ) : visible.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center gap-2 px-8 text-center">
              <FolderInput className="size-6 text-muted-foreground/60" />
              <p className="text-sm font-medium">{t("mapping.empty")}</p>
              <p className="max-w-md text-xs leading-relaxed text-muted-foreground">
                {t("mapping.emptyHint")}
              </p>
            </div>
          ) : (
            <table className="w-full min-w-[64rem] border-collapse text-sm">
              <thead className="sticky top-0 z-10 bg-background">
                <tr className="border-b border-border text-[11px] uppercase tracking-wider text-muted-foreground">
                  <th className="px-4 py-2 text-left font-medium">{t("mapping.colName")}</th>
                  <th className="px-3 py-2 text-right font-medium">{t("mapping.colPoints")}</th>
                  <th className="px-3 py-2 text-right font-medium">{t("mapping.colSize")}</th>
                  <th className="px-3 py-2 text-right font-medium">{t("mapping.colExtent")}</th>
                  <th className="px-3 py-2 text-right font-medium">{t("mapping.colScan")}</th>
                  <th className="px-3 py-2 text-right font-medium">{t("mapping.colCreated")}</th>
                  <th className="px-3 py-2 text-right font-medium">{t("mapping.colActions")}</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((map) => (
                  <MapRow
                    key={map.id}
                    map={map}
                    isActive={active?.activeId === map.id}
                    busyId={busyId}
                    onView={onView}
                    onExitView={onExitView}
                    onLoad={onLoad}
                    onRename={onRename}
                    onDelete={onDelete}
                    t={t}
                  />
                ))}
              </tbody>
            </table>
          )}
        </div>

        {/* Chân trang */}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-border px-6 py-2.5 text-[11px] text-muted-foreground">
          <span className="inline-flex items-center gap-1.5">
            <HardDrive className="size-3.5" />
            {t("mapping.savedMaps", { n: maps.length })} · {formatBytes(storage?.bytes || 0)}
          </span>
          {active?.activeId ? (
            <button
              type="button"
              onClick={onExitView}
              className="inline-flex items-center gap-1.5 text-foreground hover:underline"
            >
              <Radio className="size-3.5" /> {t("mapping.exitView")}
            </button>
          ) : (
            <span className="inline-flex items-center gap-1.5">
              <Radio className="size-3.5" /> {t("mapping.liveMap")}
            </span>
          )}
          {storage?.dir && (
            <span className="ml-auto truncate font-mono-tabular">{storage.dir}</span>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
