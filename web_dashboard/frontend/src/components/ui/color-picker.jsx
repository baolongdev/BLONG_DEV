"use client";

export function Swatches({ colors, value, onChange }) {
  return (
    <div className="mt-1 flex flex-wrap gap-1.5">
      {colors.map((c) => {
        const active = (value || "").toLowerCase() === c.toLowerCase();
        return (
          <button
            key={c}
            type="button"
            title={c}
            onClick={() => onChange(c)}
            className={`h-5 w-5 rounded border transition ${active ? "ring-2 ring-primary ring-offset-1" : "border-border hover:scale-110"}`}
            style={{ background: c }}
          />
        );
      })}
    </div>
  );
}

export function ColorDot({ color, onChange, title, className = "" }) {
  return (
    <label
      className={`relative inline-block h-3.5 w-3.5 shrink-0 cursor-pointer rounded-full border border-border ${className}`}
      style={{ background: color }}
      title={title}
      onClick={(e) => e.stopPropagation()}
    >
      <input
        type="color"
        value={color}
        onChange={(e) => onChange(e.target.value)}
        className="absolute inset-0 h-full w-full cursor-pointer opacity-0"
      />
    </label>
  );
}

const SWATCHES = [
  "#FF6900", "#FCB900", "#7BDCB5", "#00D084",
  "#8ED1FC", "#0693E3", "#ABB8C3", "#EB144C",
  "#F78DA7", "#9900EF", "#FFFFFF", "#000000",
];

export function ColorPicker({ label, value, onChange }) {
  return (
    <div>
      {label && <div className="mb-1 text-xs text-muted-foreground">{label}</div>}
      <div className="mb-2 rounded border border-[#e5e5e5] bg-white p-2.5">
        <div className="mb-2 flex flex-wrap gap-1.5">
          {SWATCHES.map((c) => (
            <button
              key={c}
              type="button"
              className="h-7 w-7 cursor-pointer rounded border border-[#e0e0e0] transition hover:scale-110"
              style={{ background: c }}
              title={c}
              tabIndex={0}
              onClick={() => onChange(c)}
            />
          ))}
        </div>
        <div className="flex items-center">
          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-l bg-[#F0F0F0] text-[#98A1A4] text-sm">
            #
          </div>
          <input
            className="h-7 w-24 rounded-r border-0 bg-transparent pl-2 text-sm text-[#666] outline-none"
            style={{ boxShadow: "inset 0 0 0 1px #F0F0F0" }}
            spellCheck={false}
            value={value}
            onChange={(e) => onChange(e.target.value)}
          />
        </div>
      </div>
    </div>
  );
}
