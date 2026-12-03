"use client";

import { useCallback, useMemo } from "react";
import AppShell from "@/components/common/AppShell";
import useScrollSpy from "@/components/common/useScrollSpy";
import LineSidebar from "@/components/ui/line-sidebar";
import ImuGauges from "@/features/dashboard/components/ImuGauges";
import MotorsPanel from "@/features/dashboard/components/MotorsPanel";
import StatsStrip from "@/features/dashboard/components/StatsStrip";
import SystemStats from "@/features/dashboard/components/SystemStats";
import { useRobotStore } from "@/core/robot";
import { useI18n } from "@/core/i18n";

const SECTION_IDS = ["tong-quan", "he-thong", "cam-bien", "dong-co"];

const SIDEBAR_THEME = {
  accentColor: "#1a1a1a",
  textColor: "#8c8c8c",
  markerColor: "#b0b0b0",
  showIndex: true,
  showMarker: true,
  falloff: "smooth",
  scaleTick: true,
  smoothing: 90,
};

export default function DashboardPage() {
  const { t } = useI18n();
  const ts = useRobotStore((s) => s.data.ts);
  const rpy = useRobotStore((s) => s.data.rpy);
  const motorData = useRobotStore((s) => s.data);
  const [activeSection, setActiveSection] = useScrollSpy(SECTION_IDS);

  const sectionLabels = useMemo(
    () => [
      t("dashboard.sections.overview"),
      t("dashboard.systemTitle"),
      t("dashboard.sections.sensors"),
      t("dashboard.sections.motors"),
    ],
    [t],
  );

  const handleSectionClick = useCallback(
    (index) => {
      const el = document.getElementById(SECTION_IDS[index]);
      if (!el) return;
      setActiveSection(index);
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    },
    [setActiveSection],
  );

  return (
    <AppShell
      title={t("dashboard.title")}
      subtitle={t("dashboard.subtitle")}
      timestamp={ts}
      className="dashboard-minimal"
    >
      <div className="flex gap-8 lg:gap-12">
        <aside className="hidden w-44 shrink-0 lg:block xl:w-52">
          <div className="sticky top-20">
            <p className="mb-2 text-xs font-medium uppercase tracking-wider text-muted-foreground">
              {t("dashboard.toc")}
            </p>
            <LineSidebar
              {...SIDEBAR_THEME}
              items={sectionLabels}
              activeIndex={activeSection}
              proximityRadius={80}
              maxShift={16}
              markerLength={36}
              markerGap={4}
              tickScale={0.45}
              itemGap={14}
              fontSize={0.875}
              onItemClick={handleSectionClick}
            />
          </div>
        </aside>

        <div className="min-w-0 flex-1 space-y-10">
          <div className="lg:hidden">
            <LineSidebar
              {...SIDEBAR_THEME}
              items={sectionLabels}
              activeIndex={activeSection}
              proximityRadius={70}
              maxShift={12}
              markerLength={28}
              markerGap={2}
              tickScale={0.4}
              itemGap={10}
              fontSize={0.8}
              onItemClick={handleSectionClick}
            />
          </div>

          <section id="tong-quan" className="scroll-mt-20">
            <StatsStrip data={motorData} />
          </section>

          <section id="he-thong" className="scroll-mt-20">
            <SystemStats />
          </section>

          <section id="cam-bien" className="scroll-mt-20">
            <ImuGauges rpy={rpy} />
          </section>

          <section id="dong-co" className="scroll-mt-20">
            <MotorsPanel data={motorData} />
          </section>
        </div>
      </div>
    </AppShell>
  );
}
