"use client";

import { useId } from "react";
import { Slider } from "./slider";
import { Input } from "./input";
import { cn } from "@/lib/utils";

/**
 * SliderField — THE slider layout for the whole app. Do not hand-roll slider
 * rows; compose this instead.
 *
 *   Label                    2.00 m
 *   Description (optional)
 *   [========●--------------]
 *   0.05 m/s          0.40 m/s
 *
 * Spacing contract: label→slider 8px · slider→min/max 6px ·
 * between fields 16px (SliderGroup) · between groups 24px.
 */

function defaultFormat(value, { unit = "", step = 1 }) {
  const n = Number(value);
  if (!Number.isFinite(n)) return "—";
  const decimals = Math.abs(step) >= 1 ? 0 : 2;
  return `${n.toFixed(decimals)}${unit}`;
}

export function SliderField({
  label,
  description,
  value,
  min,
  max,
  step = 1,
  unit = "",
  onChange,
  disabled = false,
  format,
  minLabel,
  maxLabel,
  withInput = false,
  dense = false,
  className,
}) {
  const id = useId();
  const fmt = format ?? ((v) => defaultFormat(v, { unit, step }));
  const ariaLabel = typeof label === "string" ? label : undefined;

  return (
    <div className={cn("min-w-0", disabled && "opacity-60", className)}>
      <div className="flex items-baseline justify-between gap-3">
        <label
          htmlFor={id}
          className={cn(
            "min-w-0 truncate",
            dense ? "text-xs" : "text-sm font-medium",
          )}
        >
          {label}
        </label>
        <span className="shrink-0 text-right font-mono-tabular text-xs">
          {fmt(value)}
        </span>
      </div>
      {description && (
        <p className="mt-0.5 text-xs text-muted-foreground">{description}</p>
      )}
      <div className={cn("flex items-center gap-3", dense ? "mt-1.5" : "mt-2")}>
        <Slider
          id={id}
          aria-label={ariaLabel}
          min={min}
          max={max}
          step={step}
          value={[Number(value) || 0]}
          onValueChange={([v]) => onChange?.(v)}
          disabled={disabled}
          className="min-w-0 flex-1"
        />
        {withInput && (
          <Input
            type="number"
            min={min}
            max={max}
            step={step}
            value={value}
            disabled={disabled}
            aria-label={ariaLabel}
            onChange={(e) => {
              const n = Number(e.target.value);
              if (Number.isFinite(n)) {
                onChange?.(Math.min(max, Math.max(min, n)));
              }
            }}
            className="h-7 w-20 shrink-0 text-right font-mono-tabular text-xs"
          />
        )}
      </div>
      <div
        className={cn(
          "flex justify-between font-mono-tabular text-xs text-muted-foreground",
          dense ? "mt-1" : "mt-1.5",
        )}
      >
        <span>{minLabel ?? fmt(min)}</span>
        <span>{maxLabel ?? fmt(max)}</span>
      </div>
    </div>
  );
}

/** SliderGroup — related fields, 16px apart; optional group label. */
export function SliderGroup({ label, children, className }) {
  return (
    <div className={cn("space-y-4", className)}>
      {label && (
        <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
          {label}
        </p>
      )}
      {children}
    </div>
  );
}

/** SliderCard — a titled card of slider groups (LiDAR, Camera, …). */
export function SliderCard({ title, description, children, className }) {
  return (
    <section className={cn(className)}>
      {(title || description) && (
        <div className="mb-2">
          {title && <h3 className="text-sm font-medium">{title}</h3>}
          {description && (
            <p className="mt-0.5 text-xs text-muted-foreground">{description}</p>
          )}
        </div>
      )}
      <div className="space-y-6 rounded-md bg-muted/25 p-4">{children}</div>
    </section>
  );
}
