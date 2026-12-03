/**
 * StatsStrip — aggregates as plain MetricTiles (no per-tile icons).
 */
import SectionCard from "@/components/common/SectionCard";
import MetricTile from "@/components/common/MetricTile";
import { fmt } from "@/lib";
import { motorTemp } from "@/core/robot";
import { useI18n } from "@/core/i18n";

export default function StatsStrip({ data }) {
  const { t } = useI18n();
  const pos = data.pos || [];
  const tau = data.tau_est || [];
  const vol = data.vol || [];
  const temp = data.temperature || [];
  const mode = data.mode || [];
  const n = Math.max(pos.length, mode.length);

  let tmaxAll = 0;
  let tauMax = 0;
  for (let i = 0; i < n; i++) {
    const tm = motorTemp(temp, i);
    if (tm > tmaxAll) tmaxAll = tm;
    if (Math.abs(tau[i] || 0) > tauMax) tauMax = Math.abs(tau[i]);
  }

  return (
    <SectionCard
      title={t("dashboard.overviewTitle")}
      description={t("dashboard.overviewDesc")}
    >
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 sm:gap-3">
        <MetricTile label={t("dashboard.motorsCount")} value={n || "--"} unit="/ 29" />
        <MetricTile label={t("dashboard.tempMax")} value={tmaxAll || "--"} unit="°C" />
        <MetricTile label={t("dashboard.busVoltage")} value={fmt(vol[0], 1)} unit="V" />
        <MetricTile label={t("dashboard.torqueMax")} value={fmt(tauMax, 1)} unit="Nm" />
      </div>
    </SectionCard>
  );
}
