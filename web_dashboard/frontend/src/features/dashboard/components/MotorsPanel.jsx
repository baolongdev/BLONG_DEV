/**
 * MotorsPanel — chart/table toggle uses text only (labels are clear).
 */
"use client";

import { useState } from "react";
import SectionCard from "@/components/common/SectionCard";
import { cn } from "@/lib/utils";
import { useI18n } from "@/core/i18n";
import MotorTable from "./MotorTable";
import MotorUnifiedChart from "./MotorUnifiedChart";

const VIEWS = [
  { id: "chart", labelKey: "dashboard.viewChart" },
  { id: "table", labelKey: "dashboard.viewTable" },
  { id: "both", labelKey: "dashboard.viewBoth" },
];

export default function MotorsPanel({ data }) {
  const { t } = useI18n();
  const [view, setView] = useState("both");

  return (
    <SectionCard
      title={t("dashboard.motorsTitle")}
      description={t("dashboard.motorsDesc")}
      headerAction={
        <div className="inline-flex items-center gap-1 text-xs">
          {VIEWS.map(({ id, labelKey }) => (
            <button
              key={id}
              type="button"
              onClick={() => setView(id)}
              className={cn(
                "rounded-sm px-2.5 py-1.5 transition-colors",
                view === id
                  ? "bg-muted/70 font-medium text-foreground"
                  : "text-muted-foreground hover:bg-muted/35 hover:text-foreground",
              )}
            >
              {t(labelKey)}
            </button>
          ))}
        </div>
      }
    >
      <div className="space-y-3">
        {(view === "chart" || view === "both") && <MotorUnifiedChart data={data} />}
        {(view === "table" || view === "both") && <MotorTable data={data} />}
      </div>
    </SectionCard>
  );
}
