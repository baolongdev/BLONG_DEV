"use client";

import { RotateCcw, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { ColorDot, ColorPicker } from "@/components/ui/color-picker";
import { SliderControl, SwitchControl } from "@/components/ui/sidebar-controls";
import { SIDEBAR_ACCORDION } from "@/features/pose/constants/sidebarAccordion";
import { PART_GROUP_HEX, linkLabel } from "@/features/pose/scene";
import { cn } from "@/lib/utils";
import { useI18n } from "@/core/i18n";

/**
 * RobotSidebarPanel
 *
 * L2: Hiển thị · Bộ phận
 * L3: Mô hình 3D · Khung xương · Hệ trục khớp · (nhóm bộ phận)
 */
export default function RobotSidebarPanel({
  visual,
  updateVisual,
  meshReady,
  modelLoadError,
  groupedParts,
  selectedPart,
  selectPart,
  partColors,
  setPartColor,
  resetPart,
  setGroupColor,
  resetGroup,
  resetAllColors,
  defaultColorFor,
}) {
  const { t } = useI18n();
  return (
    <Accordion
      type="multiple"
      defaultValue={["display", "parts"]}
      className={SIDEBAR_ACCORDION.level2(0)}
    >
      <AccordionItem value="display">
        <AccordionTrigger className={SIDEBAR_ACCORDION.level2Trigger}>
          {t("pose.display")}
        </AccordionTrigger>
        <AccordionContent>
          {!meshReady && (
            <p className="mb-1 text-xs font-medium text-amber-700 dark:text-amber-300">
              {t("pose.meshNotReady")}
            </p>
          )}
          {modelLoadError && (
            <p className="mb-1 text-xs text-destructive">{modelLoadError}</p>
          )}

          <Accordion
            type="multiple"
            defaultValue={["mesh3d", "skeleton"]}
            className={SIDEBAR_ACCORDION.level3(1)}
          >
            <AccordionItem value="mesh3d">
              <AccordionTrigger className={SIDEBAR_ACCORDION.level3Trigger}>
                {t("pose.model3d")}
              </AccordionTrigger>
              <AccordionContent className={SIDEBAR_ACCORDION.level3Content}>
                <SwitchControl
                  label={t("pose.showModel")}
                  checked={visual.robotMesh}
                  onChange={(v) => updateVisual({ robotMesh: v })}
                />
                <SwitchControl
                  label={t("pose.showEdges")}
                  checked={visual.modelEdges}
                  onChange={(v) => updateVisual({ modelEdges: v })}
                />
                <ColorPicker
                  label={t("pose.edgeColor")}
                  value={visual.edgeColor}
                  onChange={(c) => updateVisual({ edgeColor: c })}
                />
              </AccordionContent>
            </AccordionItem>

            <AccordionItem value="skeleton">
              <AccordionTrigger className={SIDEBAR_ACCORDION.level3Trigger}>
                {t("pose.skeleton")}
              </AccordionTrigger>
              <AccordionContent className={SIDEBAR_ACCORDION.level3Content}>
                <SwitchControl
                  label={t("pose.showSkeleton")}
                  checked={visual.showSkeleton}
                  onChange={(v) => updateVisual({ showSkeleton: v })}
                />
                <SwitchControl
                  label={t("pose.showJointLabels")}
                  checked={visual.showJointLabels}
                  onChange={(v) => updateVisual({ showJointLabels: v })}
                  disabled={!visual.showSkeleton}
                />
              </AccordionContent>
            </AccordionItem>

            <AccordionItem value="axes">
              <AccordionTrigger className={SIDEBAR_ACCORDION.level3Trigger}>
                {t("pose.jointAxes")}
              </AccordionTrigger>
              <AccordionContent className={SIDEBAR_ACCORDION.level3Content}>
                <SwitchControl
                  label={t("pose.jointAxes")}
                  checked={visual.showJointAxes}
                  onChange={(v) => updateVisual({ showJointAxes: v })}
                />
                <SliderControl
                  label={t("pose.axisSize")}
                  value={visual.jointAxisScale}
                  min={0.03}
                  max={0.15}
                  step={0.01}
                  onChange={(v) => updateVisual({ jointAxisScale: v })}
                  disabled={!visual.showJointAxes}
                />
              </AccordionContent>
            </AccordionItem>
          </Accordion>
        </AccordionContent>
      </AccordionItem>

      <AccordionItem value="parts">
        <AccordionTrigger className={SIDEBAR_ACCORDION.level2Trigger}>
          {t("pose.parts")}
        </AccordionTrigger>
        <AccordionContent>
          <div className="mb-1 flex items-center justify-between gap-2">
            <span className="text-xs text-muted-foreground truncate">
              {selectedPart
                ? t("pose.selectedPart", { name: linkLabel(selectedPart) })
                : t("pose.clickPart")}
            </span>
            <Button
              size="sm"
              variant="ghost"
              className="h-5 shrink-0 px-1.5 text-xs"
              onClick={resetAllColors}
            >
              {t("pose.resetAll")}
            </Button>
          </div>

          <Accordion
            type="multiple"
            className={SIDEBAR_ACCORDION.level3(1)}
          >
            {groupedParts.map((group) => (
              <AccordionItem key={group.id} value={group.id}>
                <AccordionTrigger className={SIDEBAR_ACCORDION.level3Trigger}>
                  <span className="flex min-w-0 flex-1 items-center gap-2 text-left">
                    <span
                      className="shrink-0"
                      onClick={(e) => e.stopPropagation()}
                      onKeyDown={(e) => e.stopPropagation()}
                      role="presentation"
                    >
                      <ColorDot
                        color={PART_GROUP_HEX[group.id]}
                        onChange={(c) => setGroupColor(group, c)}
                      />
                    </span>
                    <span className="truncate">{group.label}</span>
                    <span className="ml-auto shrink-0 text-xs text-muted-foreground">
                      {group.links.length}
                    </span>
                  </span>
                </AccordionTrigger>
                <AccordionContent className={SIDEBAR_ACCORDION.level3Content}>
                  <div className="mb-1 flex justify-end">
                    <button
                      type="button"
                      className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
                      onClick={() => resetGroup(group)}
                    >
                      <RotateCcw className="h-3 w-3" />
                      {t("pose.resetGroup")}
                    </button>
                  </div>
                  <div className="space-y-0.5">
                    {group.links.map((link) => (
                      <div
                        key={link}
                        className={cn(
                          "flex h-7 items-center gap-2 rounded px-1.5 hover:bg-accent/50",
                          selectedPart === link && "bg-accent",
                        )}
                        onClick={() => selectPart(link)}
                      >
                        <ColorDot
                          color={partColors[link] || defaultColorFor(link)}
                          onChange={(c) => setPartColor(link, c)}
                        />
                        <span className="flex-1 truncate text-xs">{linkLabel(link)}</span>
                        {partColors[link] && (
                          <Tooltip>
                            <TooltipTrigger asChild>
                              <button type="button" aria-label={t("pose.reset")}
                                className="rounded-sm bg-muted/50 p-0.5 text-muted-foreground hover:bg-foreground/10 hover:text-foreground"
                                onClick={(e) => { e.stopPropagation(); resetPart(link); }}>
                                <X className="h-3 w-3" />
                              </button>
                            </TooltipTrigger>
                            <TooltipContent className="text-[11px] leading-snug">{t("pose.reset")}</TooltipContent>
                          </Tooltip>
                        )}
                      </div>
                    ))}
                  </div>
                </AccordionContent>
              </AccordionItem>
            ))}
          </Accordion>
        </AccordionContent>
      </AccordionItem>
    </Accordion>
  );
}
