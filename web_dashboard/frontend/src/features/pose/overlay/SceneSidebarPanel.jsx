"use client";

import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { ColorPicker } from "@/components/ui/color-picker";
import { ColorDotControl, SliderControl, SwitchControl } from "@/components/ui/sidebar-controls";
import { SIDEBAR_ACCORDION } from "@/features/pose/constants/sidebarAccordion";
import { useI18n } from "@/core/i18n";

/**
 * SceneSidebarPanel — L2: Nền · Chiếu sáng · Lưới
 * L3 (Lưới): {t("pose.smallCells")} · {t("pose.largeSections")} · {t("pose.fade")}
 */
export default function SceneSidebarPanel({ visual, updateVisual }) {
  const { t } = useI18n();
  return (
    <Accordion
      type="multiple"
      defaultValue={["lighting"]}
      className={SIDEBAR_ACCORDION.level2(0)}
    >
      <AccordionItem value="background">
        <AccordionTrigger className={SIDEBAR_ACCORDION.level2Trigger}>
          {t("pose.background")}
        </AccordionTrigger>
        <AccordionContent className={SIDEBAR_ACCORDION.level2Content}>
          <ColorPicker
            label={t("pose.color")}
            value={visual.bgColor}
            onChange={(c) => updateVisual({ bgColor: c })}
          />
          <SwitchControl
            label={t("pose.sparkles")}
            checked={visual.sparkles}
            onChange={(v) => updateVisual({ sparkles: v })}
          />
          <SliderControl
            label={t("pose.sparkleOpacity")}
            value={visual.sparklesOpacity}
            min={0}
            max={1}
            step={0.05}
            onChange={(v) => updateVisual({ sparklesOpacity: v })}
            disabled={!visual.sparkles}
          />
        </AccordionContent>
      </AccordionItem>

      <AccordionItem value="lighting">
        <AccordionTrigger className={SIDEBAR_ACCORDION.level2Trigger}>
          {t("pose.lighting")}
        </AccordionTrigger>
        <AccordionContent className={SIDEBAR_ACCORDION.level2Content}>
          <SliderControl
            label={t("pose.exposure")}
            value={visual.exposure}
            min={0.6}
            max={2.2}
            step={0.02}
            onChange={(v) => updateVisual({ exposure: v })}
          />
          <SliderControl
            label={t("pose.envIntensity")}
            value={visual.envIntensity}
            min={0}
            max={1.5}
            step={0.05}
            onChange={(v) => updateVisual({ envIntensity: v })}
          />
        </AccordionContent>
      </AccordionItem>

      <AccordionItem value="grid">
        <AccordionTrigger className={SIDEBAR_ACCORDION.level2Trigger}>
          {t("pose.grid")}
        </AccordionTrigger>
        <AccordionContent className={SIDEBAR_ACCORDION.level2Content}>
          <SwitchControl
            label={t("pose.showGrid")}
            checked={visual.showGrid}
            onChange={(v) => updateVisual({ showGrid: v })}
          />

          {visual.showGrid && (
            <Accordion
              type="multiple"
              defaultValue={["cell"]}
              className={SIDEBAR_ACCORDION.level3(1)}
            >
              <AccordionItem value="cell">
                <AccordionTrigger className={SIDEBAR_ACCORDION.level3Trigger}>
                  {t("pose.smallCells")}
                </AccordionTrigger>
                <AccordionContent className={SIDEBAR_ACCORDION.level3Content}>
                  <SliderControl
                    label={t("pose.sizeM")}
                    value={visual.gridCellSize}
                    min={0.1}
                    max={1}
                    step={0.05}
                    onChange={(v) => updateVisual({ gridCellSize: v })}
                  />
                  <SliderControl
                    label={t("pose.thickness")}
                    value={visual.gridCellThickness}
                    min={0}
                    max={3}
                    step={0.1}
                    onChange={(v) => updateVisual({ gridCellThickness: v })}
                  />
                  <ColorDotControl
                    label={t("pose.color")}
                    color={visual.gridCellColor}
                    onChange={(c) => updateVisual({ gridCellColor: c })}
                  />
                </AccordionContent>
              </AccordionItem>

              <AccordionItem value="section">
                <AccordionTrigger className={SIDEBAR_ACCORDION.level3Trigger}>
                  {t("pose.largeSections")}
                </AccordionTrigger>
                <AccordionContent className={SIDEBAR_ACCORDION.level3Content}>
                  <SliderControl
                    label={t("pose.sizeM")}
                    value={visual.gridSectionSize}
                    min={0.5}
                    max={5}
                    step={0.5}
                    onChange={(v) => updateVisual({ gridSectionSize: v })}
                  />
                  <SliderControl
                    label={t("pose.thickness")}
                    value={visual.gridSectionThickness}
                    min={0}
                    max={3}
                    step={0.1}
                    onChange={(v) => updateVisual({ gridSectionThickness: v })}
                  />
                  <ColorDotControl
                    label={t("pose.color")}
                    color={visual.gridSectionColor}
                    onChange={(c) => updateVisual({ gridSectionColor: c })}
                  />
                </AccordionContent>
              </AccordionItem>

              <AccordionItem value="fade">
                <AccordionTrigger className={SIDEBAR_ACCORDION.level3Trigger}>
                  {t("pose.fade")}
                </AccordionTrigger>
                <AccordionContent className={SIDEBAR_ACCORDION.level3Content}>
                  <SliderControl
                    label={t("pose.spacingM")}
                    value={visual.gridFadeDistance}
                    min={2}
                    max={50}
                    step={1}
                    onChange={(v) => updateVisual({ gridFadeDistance: v })}
                  />
                  <SliderControl
                    label={t("pose.intensity")}
                    value={visual.gridFadeStrength}
                    min={0}
                    max={5}
                    step={0.1}
                    onChange={(v) => updateVisual({ gridFadeStrength: v })}
                  />
                  <SwitchControl
                    label={t("pose.infinite")}
                    checked={visual.gridInfinite}
                    onChange={(v) => updateVisual({ gridInfinite: v })}
                  />
                  <SwitchControl
                    label={t("pose.followCamera")}
                    checked={visual.gridFollowCamera}
                    onChange={(v) => updateVisual({ gridFollowCamera: v })}
                  />
                </AccordionContent>
              </AccordionItem>
            </Accordion>
          )}
        </AccordionContent>
      </AccordionItem>
    </Accordion>
  );
}