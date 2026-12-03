/**
 * MotorUnifiedChart
 * Recharts based motor history visualization.
 */
"use client";

import { Fragment, memo, useMemo, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  JOINT_GROUPS,
  JOINT_GROUP_STYLE,
  jointGroupFor,
  jointLabel,
  shortJointName,
} from "@/core/theme";
import { JOINT_NAMES, JOINT_SDK_NAMES, formatJointLimit, getJointLimit, jointLimitSpan } from "@/core/robot";
import { useMotorHistory } from "../hooks/useMotorHistory";
import { getMotorValue, MOTOR_METRICS } from "@/core/robot";
import { METRIC_COLORS } from "@/core/theme";
import { cn, fmt, sameSensorFrame } from "@/lib";
import { ChevronLeft, ChevronRight } from "lucide-react";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useI18n } from "@/core/i18n";
import { Tooltip as UiTooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

const METRIC_LABEL_KEYS = {
  pos: "dashboard.metricPos",
  vel: "dashboard.metricVel",
  tau: "dashboard.metricTau",
  temp: "dashboard.metricTemp",
  vol: "dashboard.metricVol",
};

const METRIC_KEYS = Object.keys(MOTOR_METRICS);

function metricRange(data, key, count) {
  const vals = Array.from({ length: count }, (_, i) => getMotorValue(data, key, i));
  const min = Math.min(...vals);
  const max = Math.max(...vals);
  return { min, max, span: max - min || 1 };
}

function heatColor(value, min, span, metricKey) {
  const t = Math.max(0, Math.min(1, (value - min) / span));
  const hue = { pos: 250, vel: 160, tau: 45, temp: 25, vol: 290 }[metricKey] ?? 0;
  const light = 0.97 - t * 0.55;
  const chroma = 0.03 + t * 0.12;
  return `oklch(${light} ${chroma} ${hue})`;
}

function buildHistoryRows(history, jointIndex) {
  return history.map((snap) => {
    const row = { label: snap.label };
    for (const key of METRIC_KEYS) {
      row[`${key}_raw`] = snap.values[jointIndex]?.[key] ?? 0;
    }
    return row;
  });
}

function metricHistoryDomain(rows, key, jointIndex) {
  if (key === "pos") {
    const limit = getJointLimit(jointIndex);
    if (limit) return [limit.min, limit.max];
  }

  const vals = rows.map((r) => r[`${key}_raw`] ?? 0);
  if (!vals.length) return [0, 1];

  const min = Math.min(...vals);
  const max = Math.max(...vals);
  if (min === max) {
    const pad = fixedAxisPadding(key, min);
    return [min - pad, max + pad];
  }

  // Keep visual headroom around stable sensor values. This prevents a range
  // such as 37–40 °C from filling the entire frame; it becomes 35–42 °C.
  const pad = Math.max((max - min) * 0.08, fixedAxisPadding(key, max));
  return [min - pad, max + pad];
}

function fixedAxisPadding(key, value) {
  if (key === "temp") return 2;
  if (key === "vol") return 0.5;
  if (key === "vel" || key === "tau") return Math.max(Math.abs(value) * 0.08, 0.02);
  return 0.05;
}

function formatAxisTick(key, value) {
  if (key === "temp") return fmt(value, 0);
  if (key === "vol") return fmt(value, 1);
  return fmt(value, 2);
}

function HistoryTip({ active, payload, visible, metricLabel }) {
  if (!active || !payload?.length) return null;
  const row = payload[0]?.payload;
  if (!row) return null;

  return (
    <div className="rounded-md bg-background px-3 py-2 text-xs shadow-md ring-1 ring-foreground/5">
      <p className="mb-1.5 text-muted-foreground">{row.label}</p>
      {METRIC_KEYS.filter((k) => visible[k]).map((key) => (
        <div key={key} className="flex justify-between gap-6">
          <span className="flex items-center gap-1.5">
            <span className="size-1.5 rounded-full" style={{ background: METRIC_COLORS[key] }} />
            {metricLabel(key)}
          </span>
          <span className="font-mono-tabular">
            {fmt(row[`${key}_raw`], key === "temp" ? 0 : 2)} {MOTOR_METRICS[key].unit}
          </span>
        </div>
      ))}
    </div>
  );
}

function MotorUnifiedChart({ data }) {
  const { t } = useI18n();
  const metricLabel = (key) => t(METRIC_LABEL_KEYS[key] || MOTOR_METRICS[key].label);
  const groupLabel = (id) => t(`joints.${id}`);

  const [selectedJoint, setSelectedJoint] = useState(0);
  const [visibleMetrics, setVisibleMetrics] = useState(() =>
    Object.fromEntries(METRIC_KEYS.map((k) => [k, true])),
  );
  const history = useMotorHistory();
  const n = Math.max(data.pos?.length ?? 0, data.mode?.length ?? 0, 29);

  const ranges = useMemo(
    () => Object.fromEntries(METRIC_KEYS.map((k) => [k, metricRange(data, k, n)])),
    [data, n],
  );

  const historyRows = useMemo(
    () => buildHistoryRows(history, selectedJoint),
    [history, selectedJoint],
  );

  function step(delta) {
    setSelectedJoint((j) => Math.max(0, Math.min(n - 1, j + delta)));
  }

  function toggleMetric(key) {
    setVisibleMetrics((v) => ({ ...v, [key]: !v[key] }));
  }

  const activeMetrics = METRIC_KEYS.filter((k) => visibleMetrics[k]);
  const selectedGroup = jointGroupFor(selectedJoint);
  const selectedGroupStyle = selectedGroup ? JOINT_GROUP_STYLE[selectedGroup.id] : null;

  return (
    <div className="overflow-hidden rounded-md bg-muted/30">
      <div className="flex flex-wrap items-center gap-3 px-3 py-2.5">
        <p className="text-xs text-muted-foreground">
          {t("dashboard.chartHint", { n })}
        </p>
        <div className="ml-auto flex h-8 items-stretch gap-1">
          <UiTooltip><TooltipTrigger asChild><button type="button" onClick={() => step(-1)}
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-sm bg-muted/50 text-muted-foreground hover:bg-muted hover:text-foreground"
            aria-label={t("dashboard.prevJoint")}><ChevronLeft className="size-4" /></button></TooltipTrigger>
            <TooltipContent className="text-[11px] leading-snug">{t("dashboard.prevJoint")}</TooltipContent></UiTooltip>
          <Select
            value={String(selectedJoint)}
            onValueChange={(v) => setSelectedJoint(Number(v))}
          >
            <SelectTrigger
              size="sm"
              className="h-8 w-48 min-w-48 max-w-48 shrink-0 overflow-hidden bg-muted/40 text-xs"
            >
              <SelectValue placeholder={t("dashboard.selectJoint")} className="truncate" />
            </SelectTrigger>
            <SelectContent position="popper" className="max-h-72">
              {JOINT_GROUPS.map((group) => {
                const indices = group.indices.filter((i) => i < n);
                if (!indices.length) return null;
                return (
                  <SelectGroup key={group.id}>
                    <SelectLabel>{groupLabel(group.id)}</SelectLabel>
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
          <UiTooltip><TooltipTrigger asChild><button type="button" onClick={() => step(1)}
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-sm bg-muted/50 text-muted-foreground hover:bg-muted hover:text-foreground"
            aria-label={t("dashboard.nextJoint")}><ChevronRight className="size-4" /></button></TooltipTrigger>
            <TooltipContent className="text-[11px] leading-snug">{t("dashboard.nextJoint")}</TooltipContent></UiTooltip>
        </div>
      </div>

      <div className="custom-scroll overflow-x-auto">
        <table className="w-full min-w-[480px] border-collapse text-xs">
          <thead>
            <tr className="bg-muted/40">
              <th className="sticky left-0 z-10 bg-muted/40 px-2 py-1.5 text-left font-medium text-muted-foreground">
                {t("dashboard.colJoint")}
              </th>
              {METRIC_KEYS.map((key) => (
                <th key={key} className="px-2 py-1.5 text-center font-medium text-muted-foreground">
                  {metricLabel(key)}
                  <span className="block text-xs font-normal opacity-60">
                    {MOTOR_METRICS[key].unit}
                  </span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {JOINT_GROUPS.map((group) => {
              const indices = group.indices.filter((i) => i < n);
              if (!indices.length) return null;
              const style = JOINT_GROUP_STYLE[group.id];

              return (
                <Fragment key={group.id}>
                  <tr className={style.header}>
                    <td
                      className={cn(
                        "sticky left-0 z-10 px-3 py-1.5 text-xs font-semibold",
                        style.header,
                        style.stripe,
                      )}
                    >
                      <span className="inline-flex items-center gap-2">
                        <span className={cn("size-2 shrink-0 rounded-full", style.dot)} />
                        {groupLabel(group.id)}
                        <span className="text-xs font-normal opacity-70">
                          {indices[0]}–{indices[indices.length - 1]}
                        </span>
                      </span>
                    </td>
                    {METRIC_KEYS.map((key) => (
                      <td
                        key={key}
                        className={cn("px-2 py-1.5", style.header)}
                      />
                    ))}
                  </tr>
                  {indices.map((i) => (
                    <tr
                      key={i}
                      onClick={() => setSelectedJoint(i)}
                      className={cn(
                        "cursor-pointer transition-colors hover:bg-muted/30",
                        selectedJoint === i && "bg-muted/60",
                      )}
                    >
                      <td
                        className={cn(
                          "sticky left-0 z-10 bg-background py-1 pl-4 pr-2",
                          style.stripe,
                          selectedJoint === i && "bg-muted/60",
                        )}
                      >
                        <span className="font-mono-tabular font-medium">{i}</span>
                        <span className="ml-1 text-muted-foreground">{shortJointName(i)}</span>
                      </td>
                      {METRIC_KEYS.map((key) => {
                        const val = getMotorValue(data, key, i);
                        const { min, span } = key === "pos" ? jointLimitSpan(i) : ranges[key];
                        const limitHint = key === "pos" ? ` · ${formatJointLimit(i, 2)}` : "";
                        return (
                          <td
                            key={key}
                            className="px-1 py-1 text-center font-mono-tabular"
                            style={{ background: heatColor(val, min, span, key) }}
                            title={`${JOINT_SDK_NAMES[i] || JOINT_NAMES[i]} · ${metricLabel(key)}: ${fmt(val, 3)}${limitHint}`}
                          >
                            {fmt(val, key === "temp" ? 0 : 2)}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="bg-background/80 px-3 py-3">
        <div className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-1">
          <p className="flex flex-wrap items-center gap-x-1.5 text-xs text-muted-foreground">
            <span>{t("dashboard.history")}</span>
            {selectedGroup && selectedGroupStyle && (
              <>
                <span>·</span>
                <span
                  className={cn(
                    "inline-flex items-center gap-1 px-1.5 py-0.5 font-medium",
                    selectedGroupStyle.header,
                  )}
                >
                  <span className={cn("size-1.5 rounded-full", selectedGroupStyle.dot)} />
                  {groupLabel(selectedGroup.id)}
                </span>
              </>
            )}
            <span>·</span>
            <span className="text-foreground">{JOINT_SDK_NAMES[selectedJoint] || jointLabel(selectedJoint)}</span>
            <span>·</span>
            <span>{formatJointLimit(selectedJoint, 2)}</span>
            <span>·</span>
            <span>{t("dashboard.samples", { n: history.length })}</span>
          </p>
          <div className="flex flex-wrap gap-1">
            {METRIC_KEYS.map((key) => (
              <button
                key={key}
                type="button"
                onClick={() => toggleMetric(key)}
                className={cn(
                  "inline-flex items-center gap-1 rounded-sm px-2 py-0.5 text-xs transition-colors",
                  visibleMetrics[key]
                    ? "bg-muted/60 text-foreground"
                    : "bg-transparent text-muted-foreground hover:bg-muted/30 hover:text-foreground",
                )}
              >
                <span className="size-1.5 rounded-full" style={{ background: METRIC_COLORS[key] }} />
                {metricLabel(key)}
              </button>
            ))}
          </div>
        </div>

        {activeMetrics.length === 0 ? (
          <p className="py-8 text-center text-xs text-muted-foreground">
            {t("dashboard.enableMetric")}
          </p>
        ) : (
          <div className="space-y-3">
            {activeMetrics.map((key, index) => {
              const isLast = index === activeMetrics.length - 1;
              const [yMin, yMax] = metricHistoryDomain(historyRows, key, selectedJoint);

              return (
                <div key={key} className="w-full">
                  <div className="mb-1 flex items-center gap-2 text-xs">
                    <span
                      className="inline-flex items-center gap-1 font-medium text-foreground"
                    >
                      <span
                        className="size-1.5 rounded-full"
                        style={{ background: METRIC_COLORS[key] }}
                      />
                      {metricLabel(key)}
                    </span>
                    <span className="text-muted-foreground">
                      {MOTOR_METRICS[key].unit}
                      {key === "pos" ? (
                        <> · {t("dashboard.limit")} {formatJointLimit(selectedJoint, 2)}</>
                      ) : (
                        <>
                          {" · "}
                          {formatAxisTick(key, yMin)}
                          {" – "}
                          {formatAxisTick(key, yMax)}
                        </>
                      )}
                    </span>
                  </div>
                  <div className="h-[140px] w-full rounded-md bg-background/50 px-1 py-1 sm:h-[160px]">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart
                        data={historyRows}
                        margin={{ top: 8, right: 14, left: 2, bottom: isLast ? 4 : 0 }}
                      >
                        <CartesianGrid strokeDasharray="3 3" stroke="oklch(0.92 0 0)" vertical={false} />
                        <XAxis
                          dataKey="label"
                          tick={{ fontSize: 10, fill: "oklch(0.55 0 0)" }}
                          interval="preserveStartEnd"
                          minTickGap={56}
                          axisLine={false}
                          tickLine={false}
                          hide={!isLast}
                        />
                        <YAxis
                          domain={[yMin, yMax]}
                          tickFormatter={(value) => formatAxisTick(key, value)}
                          tick={{ fontSize: 10, fill: "oklch(0.55 0 0)" }}
                          width={44}
                          axisLine={false}
                          tickLine={false}
                        />
                        <Tooltip content={<HistoryTip visible={visibleMetrics} metricLabel={metricLabel} />} />
                        <Line
                          type="monotone"
                          dataKey={`${key}_raw`}
                          stroke={METRIC_COLORS[key]}
                          strokeWidth={2.25}
                          dot={false}
                          isAnimationActive={false}
                        />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

// Bảng 29×5 + 5 chart Recharts: render tối đa 10Hz thay vì theo tần số stream.
export default memo(MotorUnifiedChart, sameSensorFrame());
