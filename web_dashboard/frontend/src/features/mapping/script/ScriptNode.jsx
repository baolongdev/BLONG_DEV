"use client";

import { GripVertical, Loader2, MapPin, X } from "lucide-react";
import { useI18n } from "@/core/i18n";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import AlignProgressSlide from "./AlignProgressSlide";
import {
  ARM_JOINTS_ACTIONS, AUDIO_MUTE_ACTIONS, BLOCK_TYPES, COMPARE_OPERATORS, CONDITION_TYPES,
  DETECTION_ACTIONS, FOOTPRINT_PROFILES, HAND_SIDES, INSPIRE_HAND_ACTIONS,
  LIVOX_PROCESSING_ACTIONS,
} from "./blockDefs";

function NumberField({ label, value, onChange, step = 0.01 }) {
  return (
    <label className="flex items-center gap-1 text-[10px]">
      <span className="text-white/75">{label}</span>
      <input type="number" step={step} value={value ?? ""}
        onChange={(event) => onChange(event.target.value === "" ? Number.NaN : Number(event.target.value))}
        className="w-16 rounded border border-white/25 bg-black/25 px-1 py-0.5 text-right font-mono-tabular text-white" />
    </label>
  );
}

function SelectField({ value, onChange, options, placeholder }) {
  const selected = value === null || value === undefined || value === "" ? undefined : String(value);
  return (
    <Select value={selected} onValueChange={onChange}>
      <SelectTrigger className="h-auto w-full border-white/25 bg-black/20 py-1 text-[10px] text-white [&_svg]:text-white/70">
        <SelectValue placeholder={placeholder} />
      </SelectTrigger>
      <SelectContent>
        {options.map((option) => (
          <SelectItem key={option.value} value={String(option.value)}>{option.label}</SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

function TextField({ label, value, onChange }) {
  return (
    <label className="flex items-center gap-1 text-[10px]">
      <span className="shrink-0 text-white/75">{label}</span>
      <input type="text" value={value ?? ""} onChange={(event) => onChange(event.target.value)}
        className="min-w-0 flex-1 rounded border border-white/25 bg-black/25 px-1 py-0.5 font-mono text-white" />
    </label>
  );
}

function ConditionParams({ params, onChange, fsmOptions, t }) {
  if (params.conditionType === "fsm_equals") {
    return <SelectField placeholder={t("mapping.script.fields.selectPose")}
      value={params.conditionParams?.fsmId ?? ""}
      onChange={(value) => onChange({ conditionParams: { fsmId: Number(value) } })}
      options={fsmOptions.map((item) => ({
        value: item.id, label: item.key ? t(`mapping.script.fsm.${item.key}`) : item.label,
      }))} />;
  }
  if (params.conditionType === "battery_below") {
    return <NumberField label="%" step={1} value={params.conditionParams?.percent ?? 20}
      onChange={(value) => onChange({ conditionParams: { percent: value } })} />;
  }
  if (params.conditionType === "variable_compare") {
    return (
      <div className="flex items-center gap-1">
        <input type="text" value={params.conditionParams?.name ?? "counter"}
          onChange={(event) => onChange({
            conditionParams: { ...params.conditionParams, name: event.target.value },
          })}
          className="min-w-0 flex-1 rounded border border-white/25 bg-black/25 px-1 py-0.5 font-mono text-[10px] text-white" />
        <div className="w-14">
          <SelectField value={params.conditionParams?.operator ?? "lt"}
            onChange={(operator) => onChange({
              conditionParams: { ...params.conditionParams, operator },
            })}
            options={Object.entries(COMPARE_OPERATORS).map(([value, item]) => ({ value, label: item.label }))} />
        </div>
        <input type="number" value={params.conditionParams?.value ?? 10}
          onChange={(event) => onChange({
            conditionParams: { ...params.conditionParams, value: Number(event.target.value) },
          })}
          className="w-16 rounded border border-white/25 bg-black/25 px-1 py-0.5 text-right font-mono text-[10px] text-white" />
      </div>
    );
  }
  return null;
}

export default function ScriptNode({ block, runner, renderBranch }) {
  const { t } = useI18n();
  const def = BLOCK_TYPES[block.blockType];
  const params = block.params || {};
  const patch = (next) => runner.updateNodeParams(block.id, next);
  const hoverIn = () => block.blockType === "goto" && runner.onHoverPreview?.(params.x, params.y);
  const hoverOut = () => block.blockType === "goto" && runner.onHoverPreview?.(null, null);

  return (
    <div className={`relative rounded-lg border-2 text-white shadow-md ${runner.pickForNodeId === block.id ? "animate-pulse" : ""}`}
      style={{
        background: def.color,
        borderColor: runner.activeNodeId === block.id ? "white" : runner.pickForNodeId === block.id ? "#22d3ee" : "rgba(0,0,0,.22)",
        boxShadow: runner.activeNodeId === block.id ? "0 0 0 3px rgba(255,255,255,.45)" : undefined,
      }} onMouseEnter={hoverIn} onMouseLeave={hoverOut}>
      <div className="flex items-center gap-1.5 px-2 py-1.5">
        <span draggable onDragStart={(event) => {
          event.dataTransfer.setData("application/g1-script-node", block.id);
          event.dataTransfer.setData("text/plain", `node:${block.id}`);
          event.dataTransfer.effectAllowed = "move";
        }} className="cursor-grab rounded p-0.5 hover:bg-black/15 active:cursor-grabbing" title={t("mapping.script.panel.moveBlock")}>
          <GripVertical className="size-3.5" />
        </span>
        <span className="flex min-w-0 flex-1 items-center gap-1 text-[11px] font-bold">
          {runner.activeNodeId === block.id && <Loader2 className="size-3 shrink-0 animate-spin" />}
          <span className="min-w-0 break-words [overflow-wrap:anywhere]">{t(def.labelKey)}</span>
        </span>
        <Tooltip>
          <TooltipTrigger asChild>
            <button type="button" onClick={() => runner.deleteNode(block.id)}
              aria-label={t("mapping.script.panel.deleteBlock")}
              className="rounded-sm bg-muted/50 p-0.5 text-muted-foreground hover:bg-foreground/10 hover:text-foreground">
              <X className="size-3" />
            </button>
          </TooltipTrigger>
          <TooltipContent className="text-[11px] leading-snug">{t("mapping.script.panel.deleteBlock")}</TooltipContent>
        </Tooltip>
      </div>

      <div className="px-2 pb-2">
        {block.blockType === "goto" && <div className="space-y-1">
          <div className="flex flex-wrap gap-2">
            <NumberField label="x" value={params.x} onChange={(x) => patch({ x })} />
            <NumberField label="y" value={params.y} onChange={(y) => patch({ y })} />
          </div>
          <NumberField label={t("mapping.script.fields.stopAngle")} step={5} value={params.yaw ?? 0}
            onChange={(yaw) => patch({ yaw })} />
          <button type="button" onClick={() => runner.onPickOnMap?.(block.id)} disabled={runner.pickForNodeId === block.id}
            className="flex w-full items-center justify-center gap-1 rounded-sm bg-white/10 px-1 py-1 text-[10px] hover:bg-white/20 disabled:opacity-70">
            <MapPin className="size-3" />
            {runner.pickForNodeId === block.id ? t("mapping.script.fields.clickMap") : t("mapping.script.fields.pickMap")}
          </button>
        </div>}

        {block.blockType === "alignBox" && <>
          <div className="flex flex-wrap gap-2">
            <NumberField label={t("mapping.script.fields.distanceMeters")} value={params.distance ?? 0.30}
              onChange={(distance) => patch({ distance })} />
          </div>
          <div className="mt-1.5 flex flex-wrap gap-2">
            <NumberField label={t("mapping.script.fields.distanceTolerance")} step={0.005}
              value={params.distanceTolerance ?? 0.03}
              onChange={(v) => patch({ distanceTolerance: v })} />
            <NumberField label={t("mapping.script.fields.lateralTolerance")} step={0.005}
              value={params.lateralTolerance ?? 0.04}
              onChange={(v) => patch({ lateralTolerance: v })} />
            <NumberField label={t("mapping.script.fields.yawTolerance")} step={0.5}
              value={params.yawToleranceDeg
                ?? (typeof params.yawTolerance === "number"
                  ? params.yawTolerance * 180 / Math.PI : 5)}
              onChange={(v) => patch({ yawToleranceDeg: v })} />
            <NumberField label={t("mapping.script.fields.settleTime")} step={0.1}
              value={params.settleTime ?? 3.0}
              onChange={(v) => patch({ settleTime: v })} />
          </div>
          {runner.activeNodeId === block.id && runner.alignProgress && (
            <AlignProgressSlide progress={runner.alignProgress} t={t} />
          )}
        </>}

        {block.blockType === "footprintProfile" && <div className="space-y-1.5">
          <SelectField
            placeholder={t("mapping.script.fields.footprintProfile")}
            value={params.profile}
            onChange={(profile) => patch({ profile })}
            options={Object.entries(FOOTPRINT_PROFILES).map(([value, item]) => ({
              value, label: t(item.labelKey),
            }))} />
          <NumberField label={t("mapping.script.fields.inflationRadius")} step={0.01}
            value={params.inflationRadius}
            onChange={(inflationRadius) => patch({ inflationRadius })} />
          <NumberField label={t("mapping.script.fields.costScalingFactor")} step={0.5}
            value={params.costScalingFactor}
            onChange={(costScalingFactor) => patch({ costScalingFactor })} />
          <NumberField label={t("mapping.script.fields.costWeight")} step={0.5}
            value={params.costWeight}
            onChange={(costWeight) => patch({ costWeight })} />
          <NumberField label={t("mapping.script.fields.criticalCost")} step={10}
            value={params.criticalCost}
            onChange={(criticalCost) => patch({ criticalCost })} />
        </div>}

        {block.blockType === "wait" && <NumberField label={t("mapping.script.fields.seconds")} step={0.5}
          value={params.seconds} onChange={(seconds) => patch({ seconds })} />}

        {block.blockType === "repeat" && <NumberField label={t("mapping.script.fields.times")} step={1}
          value={params.times ?? 3} onChange={(times) => patch({ times })} />}

        {block.blockType === "while" && <div className="space-y-1.5">
          <SelectField placeholder={t("mapping.script.fields.condition")} value={params.conditionType}
            onChange={(conditionType) => patch({ conditionType, conditionParams: CONDITION_TYPES[conditionType]?.defaultParams || {} })}
            options={Object.entries(CONDITION_TYPES).map(([value, item]) => ({ value, label: t(item.labelKey) }))} />
          <ConditionParams params={params} onChange={patch} fsmOptions={runner.fsmOptions} t={t} />
          <NumberField label={t("mapping.script.fields.maxIterations")} step={1}
            value={params.maxIterations ?? 100} onChange={(maxIterations) => patch({ maxIterations })} />
        </div>}

        {block.blockType === "setVariable" && <div className="space-y-1">
          <TextField label={t("mapping.script.fields.variable")} value={params.name}
            onChange={(name) => patch({ name })} />
          <NumberField label="=" value={params.value ?? 0} onChange={(value) => patch({ value })} />
        </div>}

        {block.blockType === "changeVariable" && <div className="space-y-1">
          <TextField label={t("mapping.script.fields.variable")} value={params.name}
            onChange={(name) => patch({ name })} />
          <NumberField label={t("mapping.script.fields.changeBy")} value={params.delta ?? 1}
            onChange={(delta) => patch({ delta })} />
        </div>}

        {block.blockType === "gesture" && <SelectField placeholder={t("mapping.script.fields.selectGesture")}
          value={params.name} onChange={(name) => patch({ name })}
          options={runner.gestureOptions.map((item) => ({ value: item.name, label: item.name }))} />}

        {block.blockType === "audio" && <SelectField placeholder={t("mapping.script.fields.selectAudio")}
          value={params.name} onChange={(name) => patch({ name })}
          options={runner.audioOptions.map((item) => ({ value: item.name, label: item.name }))} />}

        {block.blockType === "inspireHand" && <div className="space-y-1">
          <SelectField placeholder={t("mapping.script.fields.action")} value={params.action}
            onChange={(action) => patch({ action })}
            options={Object.entries(INSPIRE_HAND_ACTIONS).map(([value, item]) => ({ value, label: t(item.labelKey) }))} />
          {params.action === "preset" && <>
            <SelectField placeholder={t("mapping.script.fields.side")} value={params.side}
              onChange={(side) => patch({ side })}
              options={Object.entries(HAND_SIDES).map(([value, item]) => ({ value, label: t(item.labelKey) }))} />
            <SelectField placeholder={t("mapping.script.fields.selectPreset")} value={params.presetName}
              onChange={(presetName) => patch({ presetName })}
              options={runner.handPresetOptions.map((name) => ({ value: name, label: name }))} />
          </>}
        </div>}

        {block.blockType === "armJoints" && <div className="space-y-1">
          <SelectField placeholder={t("mapping.script.fields.action")} value={params.action}
            onChange={(action) => patch({ action })}
            options={Object.entries(ARM_JOINTS_ACTIONS).map(([value, item]) => ({ value, label: t(item.labelKey) }))} />
          {params.action === "goto_pose" && <SelectField placeholder={t("mapping.script.fields.selectPose")}
            value={params.poseName} onChange={(poseName) => patch({ poseName })}
            options={runner.armPoseOptions.map((name) => ({ value: name, label: name }))} />}
          {["goto_pose", "box_grip_ik"].includes(params.action) && <NumberField
            label={t("mapping.script.fields.settleSeconds")} step={0.5} value={params.settleS ?? 2}
            onChange={(settleS) => patch({ settleS })} />}
        </div>}

        {block.blockType === "detection" && <SelectField placeholder={t("mapping.script.fields.action")}
          value={params.action} onChange={(action) => patch({ action })}
          options={Object.entries(DETECTION_ACTIONS).map(([value, item]) => ({ value, label: t(item.labelKey) }))} />}

        {block.blockType === "audioMute" && <SelectField placeholder={t("mapping.script.fields.action")}
          value={params.action} onChange={(action) => patch({ action })}
          options={Object.entries(AUDIO_MUTE_ACTIONS).map(([value, item]) => ({ value, label: t(item.labelKey) }))} />}

        {block.blockType === "livoxProcessing" && <SelectField placeholder={t("mapping.script.fields.action")}
          value={params.action} onChange={(action) => patch({ action })}
          options={Object.entries(LIVOX_PROCESSING_ACTIONS).map(([value, item]) => ({ value, label: t(item.labelKey) }))} />}

        {block.blockType === "if" && <div className="space-y-1.5">
          <SelectField placeholder={t("mapping.script.fields.condition")} value={params.conditionType}
            onChange={(conditionType) => patch({ conditionType, conditionParams: CONDITION_TYPES[conditionType]?.defaultParams || {} })}
            options={Object.entries(CONDITION_TYPES).map(([value, item]) => ({ value, label: t(item.labelKey) }))} />
          <ConditionParams params={params} onChange={patch} fsmOptions={runner.fsmOptions} t={t} />
        </div>}
      </div>

      {block.blockType === "if" && <div className="space-y-1 rounded-b-md bg-black/12 px-2 pb-2 pt-1">
        <div className="text-[10px] font-bold">{t("mapping.script.fields.trueBranch")}</div>
        {renderBranch("true", block.branches?.true || [])}
        <div className="pt-1 text-[10px] font-bold">{t("mapping.script.fields.falseBranch")}</div>
        {renderBranch("false", block.branches?.false || [])}
      </div>}
      {(block.blockType === "repeat" || block.blockType === "while") && (
        <div className="space-y-1 rounded-b-md bg-black/12 px-2 pb-2 pt-1">
          <div className="text-[10px] font-bold">{t("mapping.script.fields.loopBody")}</div>
          {renderBranch("body", block.branches?.body || [])}
        </div>
      )}
    </div>
  );
}
