/**
 * PoseJointTooltip
 * Rich tooltip for selected joints.
 */
import {
  JOINT_GROUPS,
  JOINT_GROUP_STYLE,
  fkJointGroupId,
} from "@/core/theme";
import { fkDisplayLabel, fkMotorIndex } from "@/core/robot";
import { getMotorValue } from "@/core/robot";
import { fmt } from "@/lib";
import { cn } from "@/lib";

export default function PoseJointTooltip({ jointName, motorData, fkPosition }) {
  const data = motorData ?? {};
  const groupId = fkJointGroupId(jointName);
  const group = JOINT_GROUPS.find((g) => g.id === groupId);
  const style = JOINT_GROUP_STYLE[groupId];
  const motorIdx = fkMotorIndex(jointName);
  const hasMotor = motorIdx !== null;

  const temp = data.temperature?.[motorIdx];
  const tempStr = temp?.length ? `${Math.max(...temp)}°C` : null;

  return (
    <div className="w-[200px] border bg-background/95 px-3 py-2 text-xs shadow-md backdrop-blur-sm">
      {group && style && (
        <span
          className={cn(
            "mb-1.5 inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs font-medium",
            style.header,
          )}
        >
          <span className={cn("size-1.5 rounded-full", style.dot)} />
          {group.label}
        </span>
      )}
      <p className="font-medium leading-tight">{fkDisplayLabel(jointName)}</p>
      <p className="mt-0.5 font-mono text-xs text-muted-foreground">{jointName}</p>

      {hasMotor ? (
        <div className="mt-2 space-y-0.5 border-t pt-2 font-mono-tabular text-xs">
          <Row label="Pos" value={`${fmt(getMotorValue(data, "pos", motorIdx), 3)} rad`} />
          <Row label="Vel" value={`${fmt(getMotorValue(data, "vel", motorIdx), 3)} rad/s`} />
          <Row label="τ" value={`${fmt(getMotorValue(data, "tau", motorIdx), 3)} Nm`} />
          {tempStr && <Row label="Temp" value={tempStr} />}
          <Row label="Vol" value={`${fmt(getMotorValue(data, "vol", motorIdx), 1)} V`} />
        </div>
      ) : (
        <p className="mt-2 border-t pt-2 text-xs text-muted-foreground">FK node · no motor</p>
      )}

      {fkPosition && (
        <p className="mt-2 border-t pt-2 font-mono-tabular text-xs text-muted-foreground">
          XYZ {fmt(fkPosition[0], 2)} · {fmt(fkPosition[1], 2)} · {fmt(fkPosition[2], 2)} m
        </p>
      )}
    </div>
  );
}

function Row({ label, value }) {
  return (
    <div className="flex justify-between gap-3">
      <span className="text-muted-foreground">{label}</span>
      <span>{value}</span>
    </div>
  );
}