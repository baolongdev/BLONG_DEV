"use client";

/**
 * MapLibraryPanel — khối "Thư viện bản đồ" trong sidebar trang Mapping.
 *
 * Hiển thị phiên quét / map đang xem, 3 map gần nhất, và mở
 * MapManagerDialog cho các thao tác đầy đủ.
 */
import { useState } from "react";
import { Eye, FolderOpen, Loader2, Radio, Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { useI18n } from "@/core/i18n";
import { mapService } from "@/core/maps/mapService";
import MapManagerDialog from "./MapManagerDialog";
import { formatBytes, formatPoints } from "./mapFormat";

const RECENT_COUNT = 3;

export default function MapLibraryPanel({ library }) {
  const { t } = useI18n();
  const { maps, storage, active, activeMap, refresh } = library;
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  const isArchive = Boolean(active?.activeId);

  const quickSave = async () => {
    setSaving(true);
    setError(null);
    try {
      await mapService.save({ name: active?.sessionName || "" });
      await refresh();
    } catch (e) {
      setError(e.message || String(e));
    } finally {
      setSaving(false);
    }
  };

  const view = async (id) => {
    setError(null);
    try {
      await mapService.setActive(id);
    } catch (e) {
      setError(e.message || String(e));
    }
  };

  return (
    <section>
      <h3 className="mb-2 text-xs font-medium uppercase tracking-wider text-muted-foreground">
        {t("mapping.library")}
      </h3>

      {/* Đang xem gì */}
      <div className="mb-2 rounded-md bg-muted/35 px-3 py-2.5">
        <div className="flex items-center gap-2 text-sm">
          {isArchive ? (
            <Eye className="size-3.5 shrink-0 text-warning" />
          ) : (
            <Radio className="size-3.5 shrink-0 text-success" />
          )}
          <span className="truncate font-medium">
            {isArchive
              ? activeMap?.name || active.activeId
              : active?.sessionName || t("mapping.liveMap")}
          </span>
        </div>
        <p className="mt-1 text-xs text-muted-foreground">
          {isArchive
            ? `${formatPoints(activeMap?.points)} ${t("mapping.points")} · ${formatBytes(activeMap?.sizeBytes)}`
            : t("mapping.liveHint")}
        </p>
        {isArchive && (
          <button
            type="button"
            onClick={() => view(null)}
            className="mt-1.5 text-xs text-foreground underline-offset-2 hover:underline"
          >
            {t("mapping.exitView")}
          </button>
        )}
      </div>

      {/* Map gần đây */}
      {maps.length > 0 && (
        <ul className="mb-2 space-y-0.5">
          {maps.slice(0, RECENT_COUNT).map((m) => (
            <li key={m.id}>
              <button
                type="button"
                onClick={() => view(m.id)}
                className={cn(
                  "flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left text-xs transition-colors hover:bg-muted",
                  active?.activeId === m.id && "bg-muted",
                )}
              >
                <span className="min-w-0 flex-1 truncate">{m.name}</span>
                <span className="shrink-0 font-mono-tabular text-[10px] text-muted-foreground">
                  {formatPoints(m.points)}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}

      <div className="space-y-2">
        <Button
          size="sm"
          className="w-full gap-1.5"
          onClick={quickSave}
          disabled={saving || isArchive}
          title={isArchive ? t("mapping.saveDisabledArchive") : undefined}
        >
          {saving ? <Loader2 className="size-3.5 animate-spin" /> : <Save className="size-3.5" />}
          {t("mapping.saveCurrent")}
        </Button>
        <Button
          size="sm"
          variant="outline"
          className="w-full gap-1.5"
          onClick={() => setOpen(true)}
        >
          <FolderOpen className="size-3.5" />
          {t("mapping.manage")}
          {maps.length > 0 && (
            <span className="font-mono-tabular text-muted-foreground">({maps.length})</span>
          )}
        </Button>
        {error && <p className="text-[10px] leading-snug text-destructive">{error}</p>}
        {storage?.bytes > 0 && (
          <p className="text-[10px] text-muted-foreground">
            {t("mapping.savedMaps", { n: maps.length })} · {formatBytes(storage.bytes)}
          </p>
        )}
      </div>

      <MapManagerDialog open={open} onOpenChange={setOpen} library={library} />
    </section>
  );
}
