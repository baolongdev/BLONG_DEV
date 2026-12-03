/**
 * ImuGauges — Roll / Pitch / Yaw tiles.
 */
import SectionCard from "@/components/common/SectionCard";
import MetricTile from "@/components/common/MetricTile";
import { fmt } from "@/lib/format";
import { useI18n } from "@/core/i18n";

export default function ImuGauges({ rpy }) {
  const { t } = useI18n();

  return (
    <SectionCard
      title={t("dashboard.imuTitle")}
      description={t("dashboard.imuDesc")}
    >
      <div className="grid grid-cols-3 gap-2 sm:gap-3">
        <MetricTile label="Roll" value={fmt(rpy?.[0])} unit="rad" />
        <MetricTile label="Pitch" value={fmt(rpy?.[1])} unit="rad" />
        <MetricTile label="Yaw" value={fmt(rpy?.[2])} unit="rad" />
      </div>
    </SectionCard>
  );
}
