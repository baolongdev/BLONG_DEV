/**
 * JointGroupLegend
 * Visual legend for joint groups.
 */
import { JOINT_GROUPS, JOINT_GROUP_STYLE } from "@/core/theme";
import { cn } from "@/lib/utils";

export default function JointGroupLegend({ className, size = "sm" }) {
  const compact = size === "sm";

  return (
    <div className={cn("flex flex-wrap items-center gap-1.5", className)}>
      {JOINT_GROUPS.map((group) => {
        const style = JOINT_GROUP_STYLE[group.id];
        return (
          <span
            key={group.id}
            className={cn(
              "inline-flex items-center gap-1 rounded font-medium",
              style.header,
              compact ? "px-1.5 py-0.5 text-xs" : "px-2 py-1 text-xs",
            )}
          >
            <span className={cn("shrink-0 rounded-full", style.dot, compact ? "size-1.5" : "size-2")} />
            {group.label}
          </span>
        );
      })}
    </div>
  );
}