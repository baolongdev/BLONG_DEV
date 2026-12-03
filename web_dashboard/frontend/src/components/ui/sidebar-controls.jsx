"use client";

import { Switch } from "./switch";
import { Label } from "./label";
import { ColorDot } from "./color-picker";
import { SliderField } from "./slider-field";

/**
 * Sidebar controls share one dense typography: control labels text-xs regular —
 * section headers (accordion triggers) keep font-medium above them.
 */
const CONTROL_LABEL = "min-w-0 truncate text-xs font-normal";

/** SliderControl — legacy name; delegates to the unified SliderField (dense). */
export function SliderControl(props) {
  return <SliderField dense {...props} />;
}

export function SwitchControl({ label, checked, onChange, disabled }) {
  return (
    <div className="flex items-center justify-between gap-2">
      <Label className={CONTROL_LABEL}>{label}</Label>
      <Switch checked={checked} onCheckedChange={onChange} disabled={disabled} />
    </div>
  );
}

export function ColorDotControl({ label, color, onChange, title, className }) {
  return (
    <div className="flex items-center justify-between gap-2">
      <Label className={CONTROL_LABEL}>{label}</Label>
      <ColorDot className={className} color={color} onChange={onChange} title={title} />
    </div>
  );
}

export function SectionLabel({ children }) {
  return (
    <div className="pt-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">
      {children}
    </div>
  );
}
