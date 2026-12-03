/**
 * JointSelector
 * Component for selecting joints in the Pose view.
 */
"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import { JOINT_GROUPS, jointLabel, shortJointName } from "@/core/theme";
import { JOINT_NAMES } from "@/core/robot";
import { jointColor } from "@/core/theme";
import { cn } from "@/lib/utils";
import { useI18n } from "@/core/i18n";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

function JointButton({
  index,
  selected,
  active,
  multi,
  onClick,
  color,
}) {
  const name = shortJointName(index);

  return (
    <button
      type="button"
      title={jointLabel(index)}
      onClick={() => onClick(index)}
      className={cn(
        "relative flex min-w-0 flex-col items-center justify-center border px-1 py-1.5 transition-colors",
        "text-xs leading-tight",
        selected && !multi && "border-foreground bg-foreground text-background",
        !selected && !multi && "border-border text-muted-foreground hover:border-foreground/40 hover:text-foreground",
        multi && active && "border-foreground/50 bg-muted/60 text-foreground",
        multi && !active && "border-border/60 text-muted-foreground/70 line-through opacity-60",
      )}
    >
      {multi && (
        <span
          className="absolute left-1 top-1 size-1.5 rounded-full"
          style={{ background: active ? color : "transparent" }}
        />
      )}
      <span className="font-mono-tabular font-medium">{index}</span>
      <span className="mt-0.5 hidden max-w-full truncate text-xs opacity-70 sm:block">
        {name}
      </span>
    </button>
  );
}

export default function JointSelector({
  selectedJoint,
  onSelectJoint,
  count = 29,
  multi = false,
  visibleJoints,
  onToggleJoint,
  onShowAll,
  onShowSelectedOnly,
  onHideAll,
  className,
}) {
  const { t } = useI18n();
  const n = Math.min(count, JOINT_NAMES.length);

  function handleClick(index) {
    if (multi && onToggleJoint) {
      onToggleJoint(index);
    }
    onSelectJoint(index);
  }

  function step(delta) {
    const next = Math.max(0, Math.min(n - 1, selectedJoint + delta));
    onSelectJoint(next);
  }

  return (
    <div className={cn("border bg-muted/20", className)}>
      <div className="flex items-stretch gap-2 border-b px-3 py-2">
        <Tooltip><TooltipTrigger asChild><span tabIndex={0}><button
          type="button" onClick={() => step(-1)} disabled={selectedJoint <= 0}
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-sm bg-muted/50 text-muted-foreground transition-colors hover:bg-foreground/10 hover:text-foreground disabled:opacity-30"
          aria-label={t("dashboard.prevJoint")}><ChevronLeft className="size-4" /></button></span></TooltipTrigger>
          <TooltipContent className="text-[11px] leading-snug">{t("dashboard.prevJoint")}</TooltipContent></Tooltip>

        <div className="min-w-0 flex-1">
          <Select
            value={String(selectedJoint)}
            onValueChange={(v) => onSelectJoint(Number(v))}
          >
            <SelectTrigger size="sm" className="h-8 w-full min-w-0 overflow-hidden text-xs">
              <SelectValue placeholder={t("dashboard.selectJoint")} />
            </SelectTrigger>
            <SelectContent position="popper" className="max-h-72">
              {JOINT_GROUPS.map((group) => {
                const indices = group.indices.filter((i) => i < n);
                if (!indices.length) return null;
                return (
                  <SelectGroup key={group.id}>
                    <SelectLabel>{t(`joints.${group.id}`)}</SelectLabel>
                    {indices.map((i) => (
                      <SelectItem key={i} value={String(i)} className="text-xs">
                        {jointLabel(i)}
                      </SelectItem>
                    ))}
                  </SelectGroup>
                );
              })}
            </SelectContent>
          </Select>
        </div>

        <Tooltip><TooltipTrigger asChild><span tabIndex={0}><button
          type="button" onClick={() => step(1)} disabled={selectedJoint >= n - 1}
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-sm bg-muted/50 text-muted-foreground transition-colors hover:bg-foreground/10 hover:text-foreground disabled:opacity-30"
          aria-label={t("dashboard.nextJoint")}><ChevronRight className="size-4" /></button></span></TooltipTrigger>
          <TooltipContent className="text-[11px] leading-snug">{t("dashboard.nextJoint")}</TooltipContent></Tooltip>
      </div>

      {multi && (onShowAll || onShowSelectedOnly || onHideAll) && (
        <div className="flex gap-3 border-b px-3 py-1.5 text-xs text-muted-foreground">
          {onShowAll && (
            <button type="button" onClick={onShowAll} className="hover:text-foreground">
              Show all
            </button>
          )}
          {onShowSelectedOnly && (
            <button type="button" onClick={onShowSelectedOnly} className="hover:text-foreground">
              Selected only
            </button>
          )}
          {onHideAll && (
            <button type="button" onClick={onHideAll} className="hover:text-foreground">
              Hide all
            </button>
          )}
          {visibleJoints && (
            <span className="ml-auto font-mono-tabular">
              {visibleJoints.size}/{n} visible
            </span>
          )}
        </div>
      )}

      <div className="grid gap-px bg-border p-px sm:grid-cols-2 lg:grid-cols-3">
        {JOINT_GROUPS.map((group) => {
          const indices = group.indices.filter((i) => i < n);
          if (!indices.length) return null;

          return (
            <div key={group.id} className="bg-background p-2">
              <p className="mb-1.5 text-xs font-medium uppercase tracking-wider text-muted-foreground">
                {group.label}
              </p>
              <div
                className="grid gap-1"
                style={{
                  gridTemplateColumns: `repeat(${Math.min(indices.length, 7)}, minmax(0, 1fr))`,
                }}
              >
                {indices.map((i) => (
                  <JointButton
                    key={i}
                    index={i}
                    selected={selectedJoint === i}
                    active={!multi || visibleJoints?.has(i)}
                    multi={multi}
                    color={jointColor(i)}
                    onClick={handleClick}
                  />
                ))}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
