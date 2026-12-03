"use client";

import { CircleAlert, Play, RotateCcw, Save, Square, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { useI18n } from "@/core/i18n";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Drawer,
  DrawerContent,
  DrawerDescription,
  DrawerHeader,
  DrawerTitle,
} from "@/components/ui/drawer";
import { Input } from "@/components/ui/input";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import ScriptNode from "./script/ScriptNode";
import { BLOCK_TYPES, PALETTE_GROUPS } from "./script/blockDefs";

const PALETTE_MIME = "application/g1-script-block";
const NODE_MIME = "application/g1-script-node";
const RESPONSE_TOKEN = /(\bDETAIL\b|\[(?:IDLE|RUNNING|ACTIVE|ERROR|FAILED|STOPPED)\])/gi;

function ScriptResponseText({ message }) {
  const { t } = useI18n();
  return String(message).split(RESPONSE_TOKEN).map((part, index) => {
    const token = part.toUpperCase();
    let className = "";
    let label = part;
    if (token === "DETAIL") {
      className = "font-bold tracking-wide text-cyan-300";
      label = t("mapping.script.responseTokens.detail");
    } else if (token === "[IDLE]" || token === "[STOPPED]") {
      className = "mx-0.5 inline-flex rounded border border-emerald-400/50 bg-emerald-400/15 px-1 py-px font-bold text-emerald-200";
      label = `[${t(`mapping.script.responseTokens.${token === "[IDLE]" ? "idle" : "stopped"}`)}]`;
    } else if (token === "[RUNNING]" || token === "[ACTIVE]") {
      className = "mx-0.5 inline-flex rounded border border-sky-400/50 bg-sky-400/15 px-1 py-px font-bold text-sky-200";
      label = `[${t(`mapping.script.responseTokens.${token === "[RUNNING]" ? "running" : "active"}`)}]`;
    } else if (token === "[ERROR]" || token === "[FAILED]") {
      className = "mx-0.5 inline-flex rounded border border-red-400/50 bg-red-400/15 px-1 py-px font-bold text-red-200";
      label = `[${t(`mapping.script.responseTokens.${token === "[ERROR]" ? "error" : "failed"}`)}]`;
    }
    return className
      ? <span key={`${part}-${index}`} className={className}>{label}</span>
      : part;
  });
}

function PaletteItem({ type, onAdd }) {
  const { t } = useI18n();
  const def = BLOCK_TYPES[type];
  return (
    <div role="button" tabIndex={0} draggable onClick={() => onAdd(type)}
      onKeyDown={(event) => {
        if (event.key === "Enter" || event.key === " ") onAdd(type);
      }}
      onDragStart={(event) => {
        event.dataTransfer.setData(PALETTE_MIME, type);
        // text/plain giúp WebKit/Chromium cũ bắt đầu native drag ổn định hơn.
        event.dataTransfer.setData("text/plain", `palette:${type}`);
        event.dataTransfer.effectAllowed = "copy";
      }}
      className="w-full cursor-grab select-none rounded-md border border-white/20 px-2 py-2 text-left text-[10px] font-semibold text-white shadow-sm transition-[filter,box-shadow] hover:brightness-110 hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring active:cursor-grabbing"
      style={{ background: def.color }} title={t("mapping.script.panel.dragTitle")}>
      {t(def.labelKey)}
    </div>
  );
}

function DropZone({ runner, target, index }) {
  const { t } = useI18n();
  const [dragOver, setDragOver] = useState(false);
  const dragDepth = useRef(0);
  return (
    <div
      onDragEnter={(event) => {
        event.preventDefault();
        dragDepth.current += 1;
        setDragOver(true);
      }}
      onDragLeave={(event) => {
        event.preventDefault();
        dragDepth.current = Math.max(0, dragDepth.current - 1);
        if (!dragDepth.current) setDragOver(false);
      }}
      onDragOver={(event) => { event.preventDefault(); event.dataTransfer.dropEffect = "move"; }}
      onDrop={(event) => {
        event.preventDefault();
        event.stopPropagation();
        dragDepth.current = 0;
        setDragOver(false);
        const fallback = event.dataTransfer.getData("text/plain");
        const type = event.dataTransfer.getData(PALETTE_MIME)
          || (fallback.startsWith("palette:") ? fallback.slice(8) : "");
        const id = event.dataTransfer.getData(NODE_MIME)
          || (fallback.startsWith("node:") ? fallback.slice(5) : "");
        if (type) runner.addBlock(type, target, index);
        else if (id) runner.moveNode(id, target, index);
      }}
      className={`group flex h-1 items-center justify-center rounded border border-dashed border-transparent transition-all duration-150 ${dragOver ? "h-10 border-cyan-400/80 bg-cyan-400/10" : "hover:h-7 hover:border-cyan-500/40 hover:bg-cyan-400/5"}`}>
      <span className={`text-[9px] text-muted-foreground transition-opacity ${dragOver ? "opacity-100" : "opacity-0 group-hover:opacity-70"}`}>
        {t("mapping.script.panel.dropHere")}
      </span>
    </div>
  );
}

function BlockSequence({ blocks, runner, target, nested = false }) {
  const renderBranch = (parentId) => function RenderBranch(branch, children) {
    return <BlockSequence blocks={children} runner={runner} target={{ parentId, branch }} nested />;
  };
  return (
    <div className={`${nested ? "rounded-md bg-white/10 p-1" : ""} min-w-0`}>
      <DropZone runner={runner} target={target} index={0} />
      {blocks.map((block, index) => (
        <div key={block.id}>
          <ScriptNode block={block} runner={runner} renderBranch={renderBranch(block.id)} />
          <DropZone runner={runner} target={target} index={index + 1} />
        </div>
      ))}
    </div>
  );
}

export default function ScriptPanel({ runner }) {
  const { t } = useI18n();
  const [loadOpen, setLoadOpen] = useState(false);
  const [saveOpen, setSaveOpen] = useState(false);
  const [saveName, setSaveName] = useState("");
  const [savedScripts, setSavedScripts] = useState([]);
  const [rename, setRename] = useState({});
  const refreshSaved = async () => {
    const r = await fetch(`${resolveApiBase()}/api/script/saved`, { cache: "no-store" });
    const d = await r.json();
    if (d?.ok) setSavedScripts(d.scripts || []);
  };
  const openLoad = async () => { await refreshSaved(); setLoadOpen(true); };
  const rootTarget = { parentId: null, branch: null };
  return (
    <div className="flex h-full min-w-0 flex-col">
      <div className="flex min-h-0 flex-1">
        <aside className="w-36 shrink-0 overflow-y-auto border-r border-border bg-muted/20 p-2 custom-scroll">
          {PALETTE_GROUPS.map((group) => (
            <section key={group.key} className="mb-3">
              <h4 className="mb-1 text-[10px] font-bold uppercase tracking-wide text-muted-foreground">
                {t(`mapping.script.groups.${group.key}`)}
              </h4>
              <div className="space-y-1.5">
                {group.types.map((type) => <PaletteItem key={type} type={type}
                  onAdd={(blockType) => runner.addBlock(blockType, rootTarget, runner.blocks.length)} />)}
              </div>
            </section>
          ))}
        </aside>

        <main
          onDragOver={(event) => {
            event.preventDefault();
            event.dataTransfer.dropEffect = Array.from(event.dataTransfer.types || []).includes(NODE_MIME) ? "move" : "copy";
          }}
          onDrop={(event) => {
            event.preventDefault();
            const fallback = event.dataTransfer.getData("text/plain");
            const type = event.dataTransfer.getData(PALETTE_MIME)
              || (fallback.startsWith("palette:") ? fallback.slice(8) : "");
            const id = event.dataTransfer.getData(NODE_MIME)
              || (fallback.startsWith("node:") ? fallback.slice(5) : "");
            if (type) runner.addBlock(type, rootTarget, runner.blocks.length);
            else if (id) runner.moveNode(id, rootTarget, runner.blocks.length);
          }}
          data-testid="script-canvas"
          className="min-w-0 flex-1 overflow-auto bg-[radial-gradient(circle,#94a3b833_1px,transparent_1px)] bg-[size:18px_18px] p-4 custom-scroll"
        >
          <div className="mx-auto w-full max-w-xl">
            <div
              className="rounded-lg border border-white/20 px-3 py-2 text-[11px] font-bold text-white shadow-md"
              style={{ background: BLOCK_TYPES.start.color }}
            >
              {runner.activeNodeId === "start" ? `● ${t(BLOCK_TYPES.start.labelKey)}` : t(BLOCK_TYPES.start.labelKey)}
            </div>
            <BlockSequence blocks={runner.blocks} runner={runner} target={rootTarget} />
          </div>
        </main>
      </div>

      <div className="shrink-0 border-t border-border">
        <div className="flex flex-wrap items-center gap-2 p-2">
          <Button variant="ghost" type="button" onClick={runner.toggleRun}
            className={`h-auto shrink-0 gap-1.5 whitespace-nowrap rounded-sm px-2.5 py-1.5 text-[11px] font-semibold transition-colors ${runner.running ? "bg-destructive/10 text-destructive hover:bg-destructive/20 hover:text-destructive" : "bg-foreground text-background shadow-sm hover:bg-foreground hover:text-background"}`}>
            {runner.running ? <Square className="size-3 shrink-0" data-icon="inline-start" /> : <Play className="size-3 shrink-0" data-icon="inline-start" />}
            {runner.running ? t("mapping.script.panel.stop") : t("mapping.script.panel.run")}
          </Button>
          <Button variant="ghost" type="button" onClick={() => { setSaveName(""); setSaveOpen(true); }}
            disabled={runner.running || runner.saving}
            className="h-auto shrink-0 gap-1.5 whitespace-nowrap rounded-sm bg-muted/50 px-2.5 py-1.5 text-[11px] font-medium text-muted-foreground transition-colors hover:bg-foreground/10 hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40">
            <Save className="size-3 shrink-0" data-icon="inline-start" />
            {runner.saving ? t("mapping.script.panel.saving") : t("mapping.script.panel.save")}
          </Button>
          <Button variant="ghost" type="button" onClick={openLoad}
            disabled={runner.running || runner.saving || runner.loadingScript}
            className="h-auto shrink-0 gap-1.5 whitespace-nowrap rounded-sm bg-muted/50 px-2.5 py-1.5 text-[11px] font-medium text-muted-foreground transition-colors hover:bg-foreground/10 hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40">
            <RotateCcw className="size-3 shrink-0" data-icon="inline-start" />
            {runner.loadingScript ? t("mapping.script.panel.loading") : t("mapping.script.panel.load")}
          </Button>
          <Tooltip>
            <TooltipTrigger asChild>
              <span tabIndex={0}>
                <Button variant="ghost" type="button" disabled={runner.running} onClick={runner.clearScript}
                  aria-label={t("mapping.script.panel.clearTitle")}
                  className="h-auto shrink-0 rounded-sm bg-muted/50 px-2.5 py-1.5 text-muted-foreground hover:bg-foreground/10 hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40">
                  <Trash2 className="size-3.5" />
                </Button>
              </span>
            </TooltipTrigger>
            <TooltipContent className="text-[11px] leading-snug">{t("mapping.script.panel.clearTitle")}</TooltipContent>
          </Tooltip>
        </div>

        {runner.runMsg && (
          <div
            role="status"
            aria-live="polite"
            className="mx-2 mb-2 flex max-h-28 min-w-0 items-start gap-2 overflow-y-auto rounded-md border border-slate-700 bg-slate-950 px-3 py-2.5 text-[11px] font-medium leading-relaxed text-slate-100 shadow-sm custom-scroll"
          >
            <CircleAlert className="mt-0.5 size-3.5 shrink-0 text-amber-300" aria-hidden />
            <p className="min-w-0 whitespace-pre-wrap break-words [overflow-wrap:anywhere]">
              <ScriptResponseText message={runner.runMsg} />
            </p>
          </div>
        )}
      </div>
      <Dialog open={saveOpen} onOpenChange={setSaveOpen}>
        <DialogContent className="overflow-hidden rounded-lg border-0 sm:max-w-md">
          <DialogHeader className="border-b border-border/60 bg-muted/20 text-left">
            <DialogTitle className="text-base">{t("mapping.script.panel.save")}</DialogTitle>
            <DialogDescription className="text-xs">{t("mapping.script.panel.namePrompt")}</DialogDescription>
          </DialogHeader>
          <div className="px-6 pt-5">
            <Input autoFocus value={saveName} onChange={(event) => setSaveName(event.target.value)} placeholder="Kịch bản mới" />
          </div>
          <div className="flex flex-col-reverse gap-2 px-6 pb-6 pt-5 sm:flex-row sm:justify-end">
            <Button type="button" variant="outline" onClick={() => setSaveOpen(false)}>{t("common.cancel")}</Button>
            <Button type="button" disabled={!saveName.trim() || runner.saving} onClick={async () => { await runner.saveScript(saveName.trim()); setSaveOpen(false); }}>
              {runner.saving ? t("mapping.script.panel.saving") : t("mapping.script.panel.save")}
            </Button>
          </div>
        </DialogContent>
      </Dialog>

      <Drawer open={loadOpen} onOpenChange={setLoadOpen} direction="top">
        <DrawerContent className="mx-auto w-full max-w-2xl px-1 pb-2">
          <DrawerHeader className="px-5 pb-3 pt-4 text-left">
            <DrawerTitle className="text-base">{t("mapping.script.panel.loadTitle")}</DrawerTitle>
            <DrawerDescription>{t("mapping.script.panel.loadDescription")}</DrawerDescription>
          </DrawerHeader>
          <div className="flex max-h-[55vh] flex-col gap-2 overflow-y-auto px-4 pb-3 custom-scroll">
            {!savedScripts.length && <p className="rounded-md bg-muted/30 px-3 py-4 text-sm text-muted-foreground">{t("mapping.script.panel.noSaved")}</p>}
            {savedScripts.map((script) => <div key={script.name} className="flex flex-col gap-2 rounded-md border border-border/70 bg-muted/20 p-3 sm:flex-row sm:items-center">
              <Input value={rename[script.name] ?? script.name} onChange={(e) => setRename((v) => ({ ...v, [script.name]: e.target.value }))} className="h-8 min-w-0 flex-1 bg-background" />
              <div className="flex shrink-0 gap-2">
                <Button size="sm" onClick={async () => { await runner.loadScript(script.name); setLoadOpen(false); }}>{t("mapping.script.panel.load")}</Button>
                <Button size="sm" variant="outline" onClick={async () => { const n = (rename[script.name] || "").trim(); if (n) { await fetch(`${resolveApiBase()}/api/script/saved/${encodeURIComponent(script.name)}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: n, blocks: [] }) }); await refreshSaved(); } }}>{t("mapping.script.panel.rename")}</Button>
                <Button size="sm" variant="destructive" onClick={async () => { await fetch(`${resolveApiBase()}/api/script/saved/${encodeURIComponent(script.name)}`, { method: "DELETE" }); await refreshSaved(); }}>{t("mapping.script.panel.delete")}</Button>
              </div>
            </div>)}
          </div>
        </DrawerContent>
      </Drawer>
      <p className="shrink-0 border-t border-border px-2 py-1.5 text-[10px] leading-snug text-muted-foreground [overflow-wrap:anywhere]">
        {t("mapping.script.panel.help")}
      </p>
    </div>
  );
}
