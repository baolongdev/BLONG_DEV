"use client";

import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { SliderControl, SwitchControl } from "@/components/ui/sidebar-controls";
import { SIDEBAR_ACCORDION } from "@/features/pose/constants/sidebarAccordion";
import { useI18n } from "@/core/i18n";

/** HelpersSidebarPanel — L2: Trail · Overlays */
export default function HelpersSidebarPanel({ visual, updateVisual }) {
  const { t } = useI18n();
  return (
    <Accordion type="multiple" defaultValue={["trail"]} className={SIDEBAR_ACCORDION.level2(0)}>
      <AccordionItem value="trail">
        <AccordionTrigger className={SIDEBAR_ACCORDION.level2Trigger}>
          {t("pose.trailSection")}
        </AccordionTrigger>
        <AccordionContent className={SIDEBAR_ACCORDION.level2Content}>
          <SwitchControl
            label={t("pose.trailOn")}
            checked={visual.enabled}
            onChange={(v) => updateVisual({ enabled: v })}
          />
          <SliderControl
            label={t("pose.opacity")}
            value={visual.opacity}
            min={0.05}
            max={0.45}
            step={0.01}
            onChange={(v) => updateVisual({ opacity: v })}
            disabled={!visual.enabled}
          />
          <SliderControl
            label={t("pose.durationS")}
            value={visual.duration}
            min={1}
            max={10}
            step={0.5}
            onChange={(v) => updateVisual({ duration: v })}
            disabled={!visual.enabled}
          />
        </AccordionContent>
      </AccordionItem>

      <AccordionItem value="overlays">
        <AccordionTrigger className={SIDEBAR_ACCORDION.level2Trigger}>
          {t("pose.overlays")}
        </AccordionTrigger>
        <AccordionContent className={SIDEBAR_ACCORDION.level2Content}>
          <SwitchControl
            label={t("pose.motionArrow")}
            checked={visual.arrows}
            onChange={(v) => updateVisual({ arrows: v })}
          />
          <SwitchControl
            label={t("pose.captions")}
            checked={visual.legend}
            onChange={(v) => updateVisual({ legend: v })}
          />
        </AccordionContent>
      </AccordionItem>
    </Accordion>
  );
}