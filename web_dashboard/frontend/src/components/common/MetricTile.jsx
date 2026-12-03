/**
 * MetricTile — label · mono value · unit (no decorative icons).
 */
import { cn } from "@/lib/utils";

export default function MetricTile({
  label,
  value,
  unit,
  className,
  valueClassName,
  children,
}) {
  return (
    <div className={cn("rounded-md bg-muted/35 px-4 py-3", className)}>
      {label != null && label !== "" && (
        <p className="text-xs text-muted-foreground">{label}</p>
      )}
      {children ?? (
        <>
          <p
            className={cn(
              "mt-1 font-mono-tabular text-lg tracking-tight text-foreground",
              valueClassName,
            )}
          >
            {value}
          </p>
          {unit != null && unit !== "" && (
            <p className="text-xs text-muted-foreground">{unit}</p>
          )}
        </>
      )}
    </div>
  );
}
