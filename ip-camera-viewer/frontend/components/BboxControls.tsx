"use client";

import { useCallback, useEffect, useState } from "react";
import { Box, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import type { CartonBboxCm } from "@/lib/api";
import { DEFAULT_CARTON_BBOX_CM } from "@/lib/api";

type Props = {
  value: CartonBboxCm;
  onChange: (next: CartonBboxCm) => void;
  disabled?: boolean;
};

type Key = keyof CartonBboxCm;

const FIELDS: {
  key: Key;
  label: string;
  axis: string;
  hint: string;
}[] = [
  { key: "xNegCm", label: "X− Trái", axis: "−X", hint: "Từ tâm sang trái" },
  { key: "xPosCm", label: "X+ Phải", axis: "+X", hint: "Từ tâm sang phải" },
  { key: "yNegCm", label: "Y− Lên", axis: "−Y", hint: "Từ tâm lên trên" },
  { key: "yPosCm", label: "Y+ Xuống", axis: "+Y", hint: "Từ tâm xuống dưới" },
  {
    key: "zNegCm",
    label: "Z− Vào thùng",
    axis: "−Z",
    hint: "Sau tag (vào vật thể)",
  },
  {
    key: "zPosCm",
    label: "Z+ Ra camera",
    axis: "+Z",
    hint: "Trước tag (về camera)",
  },
];

function Field({
  id,
  label,
  hint,
  axis,
  value,
  onChange,
  disabled,
}: {
  id: string;
  label: string;
  hint: string;
  axis: string;
  value: number;
  onChange: (n: number) => void;
  disabled?: boolean;
}) {
  return (
    <div className="flex flex-col gap-1.5 rounded-lg border border-border/60 bg-muted/20 p-2.5">
      <div className="flex items-center justify-between gap-1">
        <Label htmlFor={id} className="text-xs font-medium">
          {label}
        </Label>
        <Badge variant="secondary" className="font-mono text-[10px]">
          {axis}
        </Badge>
      </div>
      <div className="relative">
        <Input
          id={id}
          type="number"
          min={0}
          max={200}
          step={0.5}
          value={Number.isFinite(value) ? value : ""}
          disabled={disabled}
          className="pr-9 font-mono"
          onChange={(e) => {
            const n = Number(e.target.value);
            if (Number.isFinite(n)) onChange(n);
          }}
        />
        <span className="text-muted-foreground pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 text-xs">
          cm
        </span>
      </div>
      <p className="text-muted-foreground text-[11px] leading-snug">{hint}</p>
    </div>
  );
}

/**
 * 6 hướng từ tâm AprilTag: ±X ±Y ±Z (cm).
 */
export default function BboxControls({ value, onChange, disabled }: Props) {
  const [draft, setDraft] = useState<CartonBboxCm>(value);

  useEffect(() => {
    setDraft(value);
  }, [value]);

  const dirty = FIELDS.some((f) => draft[f.key] !== value[f.key]);

  const totalX = draft.xNegCm + draft.xPosCm;
  const totalY = draft.yNegCm + draft.yPosCm;
  const totalZ = draft.zNegCm + draft.zPosCm;

  const apply = useCallback(() => {
    const clamp = (n: number) =>
      Math.min(200, Math.max(0, Math.round(n * 10) / 10));
    onChange({
      xNegCm: clamp(draft.xNegCm),
      xPosCm: clamp(draft.xPosCm),
      yNegCm: clamp(draft.yNegCm),
      yPosCm: clamp(draft.yPosCm),
      zNegCm: clamp(draft.zNegCm),
      zPosCm: clamp(draft.zPosCm),
    });
  }, [draft, onChange]);

  const reset = useCallback(() => {
    setDraft(DEFAULT_CARTON_BBOX_CM);
    onChange(DEFAULT_CARTON_BBOX_CM);
  }, [onChange]);

  const setKey = (key: Key, n: number) =>
    setDraft((d) => ({ ...d, [key]: n }));

  return (
    <div className="bg-card rounded-xl border p-4 shadow-sm">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            <Box className="text-muted-foreground size-4" />
            <h2 className="text-sm font-semibold">Bbox từ tâm AprilTag</h2>
            <Badge variant="secondary" className="font-mono text-[10px]">
              ID 0 · 6 hướng
            </Badge>
          </div>
          <p className="text-muted-foreground mt-1 text-[11px]">
            Gốc = tâm tag. Mỗi trục 2 phía (cm) — tổng 6 ô input.
          </p>
        </div>
        <div className="text-muted-foreground font-mono text-[11px] leading-relaxed">
          tổng X={totalX} · Y={totalY} · Z={totalZ} cm
        </div>
      </div>

      <div className="mb-2 grid grid-cols-2 gap-2 sm:grid-cols-3">
        {FIELDS.map((f) => (
          <Field
            key={f.key}
            id={`bbox-${f.key}`}
            label={f.label}
            axis={f.axis}
            hint={f.hint}
            value={draft[f.key]}
            disabled={disabled}
            onChange={(n) => setKey(f.key, n)}
          />
        ))}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button size="sm" onClick={apply} disabled={disabled || !dirty}>
          Áp dụng bbox
        </Button>
        <Button
          size="sm"
          variant="outline"
          onClick={reset}
          disabled={disabled}
        >
          <RotateCcw className="size-3.5" />
          Mặc định thùng ID0
        </Button>
        <span className="text-muted-foreground font-mono text-[11px]">
          dùng: −X{value.xNegCm}/+X{value.xPosCm} −Y{value.yNegCm}/+Y
          {value.yPosCm} −Z{value.zNegCm}/+Z{value.zPosCm} cm
        </span>
      </div>

      <p className="text-muted-foreground mt-2 text-[11px] leading-relaxed">
        Hệ tag OpenCV: <strong>X</strong> phải · <strong>Y</strong> xuống ·{" "}
        <strong>Z</strong> ra khỏi mặt tag (về camera). Ví dụ thùng chỉ nằm sau
        tag: Z− = sâu thùng, Z+ = 0.
      </p>
    </div>
  );
}
