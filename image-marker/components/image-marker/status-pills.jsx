"use client"

/**
 * Compact monochrome status strip.
 */
export function StatusPills({
  opencvStatus,
  cameraActive,
  markerCount,
  tracking,
}) {
  const items = [
    {
      label: "OpenCV",
      value: opencvStatus,
      ok: opencvStatus === "ready",
      bad: opencvStatus === "error",
    },
    {
      label: "Camera",
      value: cameraActive ? "on" : "off",
      ok: cameraActive,
    },
    {
      label: "Marker",
      value: (markerCount ?? 0) > 0 ? "ready" : "none",
      ok: (markerCount ?? 0) > 0,
    },
    {
      label: "Track",
      value: tracking || "idle",
      ok: Boolean(tracking),
    },
  ]

  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
      {items.map((item) => (
        <div
          key={item.label}
          className="flex items-center gap-2 font-mono text-[11px] tracking-wide"
        >
          <span
            className={`inline-block size-1.5 shrink-0 ${
              item.bad
                ? "bg-foreground"
                : item.ok
                  ? "bg-foreground"
                  : "bg-border"
            }`}
            aria-hidden
          />
          <span className="uppercase text-muted-foreground">{item.label}</span>
          <span className="text-foreground">{item.value}</span>
        </div>
      ))}
    </div>
  )
}
