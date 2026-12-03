"use client";

import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Button } from "@/components/ui/button";
import { SectionLabel, SliderControl, SwitchControl } from "@/components/ui/sidebar-controls";
import { Switch } from "@/components/ui/switch";
import { SIDEBAR_ACCORDION } from "@/features/pose/constants/sidebarAccordion";
import { useI18n } from "@/core/i18n";
import {
  PERCEPTION_COLORS,
} from "@/features/pose/constants/perceptionSensorsDefaults";
import { resolveApiBase } from "@/lib/resolveApiBase";

/** Switch nguồn FOV — chấm màu trùng màu vẽ trên scene (khỏi cần legend rời). */
function SourceSwitch({ color, label, checked, onChange }) {
  return (
    <div className="flex items-center justify-between gap-2">
      <span className="flex min-w-0 items-center gap-1.5 text-xs">
        <span className="size-2 shrink-0 rounded-full" style={{ background: color }} />
        <span className="truncate">{label}</span>
      </span>
      <Switch checked={checked} onCheckedChange={onChange} />
    </div>
  );
}

const HW_KIND_COLOR = {
  ir_camera: "#a855f7",
  color_camera: "#3b82f6",
  emitter: "#ef4444",
  imu: "#22c55e",
};

export default function PerceptionSidebarPanel({
  visual,
  updateVisual,
  data,
  loading = false,
  error = null,
}) {
  const { t } = useI18n();
  const mid = data?.livox_mid360;
  const cam = data?.d435i;
  const merged = data?.merged_fov;

  return (
    <Accordion
      type="multiple"
      defaultValue={["fov", "spec"]}
      className={SIDEBAR_ACCORDION.level2(0)}
    >
      <AccordionItem value="fov">
        <AccordionTrigger className={SIDEBAR_ACCORDION.level2Trigger}>
          {t("pose.fovDisplay")}
        </AccordionTrigger>
        <AccordionContent className={SIDEBAR_ACCORDION.level2Content}>
          <SectionLabel>{t("pose.fovSources")}</SectionLabel>
          <SourceSwitch
            color={PERCEPTION_COLORS.mid360}
            label="LIVOX-MID360 (360°)"
            checked={visual.showMid360Fov}
            onChange={(v) => updateVisual({ showMid360Fov: v })}
          />
          <SourceSwitch
            color={PERCEPTION_COLORS.d435i}
            label="D435i Depth FOV 3D (87×58)"
            checked={visual.showD435iFov}
            onChange={(v) => updateVisual({ showD435iFov: v })}
          />
          <SourceSwitch
            color={PERCEPTION_COLORS.d435i}
            label="D435i RGB FOV 3D (69×42)"
            checked={visual.showD435iColorFov}
            onChange={(v) => updateVisual({ showD435iColorFov: v })}
          />
          <SourceSwitch
            color={PERCEPTION_COLORS.merged}
            label="Merged FOV"
            checked={visual.showMergedFov}
            onChange={(v) => updateVisual({ showMergedFov: v })}
          />

          <SectionLabel>{t("pose.display")}</SectionLabel>
          <SwitchControl
            label={t("pose.fovCone")}
            checked={visual.showFovFaces}
            onChange={(v) => updateVisual({ showFovFaces: v })}
          />
          <SwitchControl
            label={t("pose.fovLabels")}
            checked={visual.showFovLabels}
            onChange={(v) => updateVisual({ showFovLabels: v })}
          />
          {/* "Camera HUD" (showD435iDepthHud) — ĐÃ BỎ, D435iDepthHud đã tắt
              (RGB + Depth D435i đều tắt hẳn ở backend, xem PoseViewer3D.jsx). */}
          {/* "Điểm 3D Depth" (showDepthPoints) — ĐÃ BỎ cùng Depth camera,
              DepthPointCloud3D đã tắt (xem PoseViewer3D.jsx). */}
          <SwitchControl
            label="LIVOX Point Cloud"
            checked={visual.showLivoxPoints}
            onChange={(v) => updateVisual({ showLivoxPoints: v })}
          />
          <SwitchControl
            label="3D Map (SLAM)"
            checked={visual.showMap}
            onChange={(v) => updateVisual({ showMap: v })}
          />
          {visual.showMap && (
            <Button
              type="button"
              size="sm"
              variant="destructive"
              className="h-6 text-xs"
              onClick={async () => {
                try {
                  const r = await fetch(`${resolveApiBase()}/api/sensors/livox/occupancy2d/reset`, { method: "POST" });
                  if (!r.ok) throw new Error(`HTTP ${r.status}`);
                } catch (e) {
                  console.error("[PerceptionSidebarPanel] reset map failed:", e);
                }
              }}
            >
              Reset Map
            </Button>
          )}
          <SwitchControl
            label="Obstacle BBox"
            checked={visual.showObstacleBBox}
            onChange={(v) => updateVisual({ showObstacleBBox: v })}
          />
          <SwitchControl
            label={t("pose.floorRings")}
            checked={visual.showPerceptionFloorRings}
            onChange={(v) => updateVisual({ showPerceptionFloorRings: v })}
          />

          <SectionLabel>{t("pose.rangeSection")}</SectionLabel>
          <div className="flex gap-1 pt-0.5">
            <Button
              type="button"
              size="sm"
              variant={visual.perceptionRange === 1 ? "default" : "outline"}
              className="h-6 flex-1 text-xs"
              onClick={() => updateVisual({ perceptionRange: 1 })}
            >
              1m
            </Button>
            <Button
              type="button"
              size="sm"
              variant={visual.perceptionRange === 2 ? "default" : "outline"}
              className="h-6 flex-1 text-xs"
              onClick={() => updateVisual({ perceptionRange: 2 })}
            >
              2m
            </Button>
          </div>
          <SliderControl
            label={t("pose.lidarRadius")}
            value={visual.perceptionRange}
            min={0.8}
            max={4}
            step={0.1}
            onChange={(v) => updateVisual({ perceptionRange: v })}
          />
          <SliderControl
            label={t("pose.opacity")}
            value={visual.perceptionOpacity}
            min={0.15}
            max={0.9}
            step={0.05}
            onChange={(v) => updateVisual({ perceptionOpacity: v })}
          />
        </AccordionContent>
      </AccordionItem>

      <AccordionItem value="spec">
        <AccordionTrigger className={SIDEBAR_ACCORDION.level2Trigger}>
          {t("pose.specs")}
        </AccordionTrigger>
        <AccordionContent className={SIDEBAR_ACCORDION.level2Content}>
          {loading && (
            <p className="text-xs text-muted-foreground">...</p>
          )}
          {error && (
            <p className="text-xs text-destructive">{error}</p>
          )}
          {mid && (
            <div className="space-y-1 text-xs">
              <p className="font-medium">{mid.name}</p>
              <p className="text-muted-foreground">
                H {mid.fov?.horizontal_fov_deg}° · V {mid.fov?.vertical_fov_deg}° ·{" "}
                {mid.point_cloud?.max_range_m}m
              </p>
              <p className="font-mono text-muted-foreground break-all text-[10px]">
                {resolveApiBase()}/api/sensors/livox-mid360
              </p>
            </div>
          )}
          {cam && (
            <div className="mt-1.5 space-y-1 text-xs">
              <p className="font-medium">{cam.name}</p>
              <p className="text-muted-foreground">
                H {cam.fov?.horizontal_fov_deg}° · V {cam.fov?.vertical_fov_deg}°
                {cam.depth_stream
                  ? ` · ${cam.depth_stream.width}×${cam.depth_stream.height}`
                  : ""}
              </p>
              {cam.depth_stream?.preview_endpoint && (
                <p className="font-mono text-muted-foreground break-all text-[10px]">
                  {resolveApiBase()}{cam.depth_stream.preview_endpoint}
                </p>
              )}
            </div>
          )}
          {cam?.hardware?.components?.length > 0 && (
            <Accordion className={SIDEBAR_ACCORDION.level3(1)}>
              <AccordionItem value="hw">
                <AccordionTrigger className={SIDEBAR_ACCORDION.level3Trigger}>
                  {cam.hardware.camera_count} Camera
                  {cam.hardware.imu ? " + IMU" : ""}
                </AccordionTrigger>
                <AccordionContent className={SIDEBAR_ACCORDION.level3Content}>
                  <ul className="space-y-0.5 text-xs">
                    {cam.hardware.components.map((c) => (
                      <li key={c.key} className="flex gap-1.5">
                        <span
                          className="size-2 shrink-0 translate-y-1 rounded-full"
                          style={{ background: HW_KIND_COLOR[c.kind] || "#94a3b8" }}
                        />
                        <span>
                          <span className="font-medium">{c.label}</span>
                          {c.shutter ? (
                            <span className="text-muted-foreground"> · {c.shutter} shutter</span>
                          ) : null}
                          <span className="block text-muted-foreground">{c.role}</span>
                        </span>
                      </li>
                    ))}
                  </ul>
                </AccordionContent>
              </AccordionItem>
            </Accordion>
          )}

          {merged && (
            <p className="text-xs text-muted-foreground">
              {merged.description}
            </p>
          )}
          {mid?.visualization_angles?.length > 0 && (
            <Accordion className={SIDEBAR_ACCORDION.level3(1)}>
              <AccordionItem value="angles">
                <AccordionTrigger className={SIDEBAR_ACCORDION.level3Trigger}>
                  Angles
                </AccordionTrigger>
                <AccordionContent className={SIDEBAR_ACCORDION.level3Content}>
                  <ul className="space-y-0.5 text-xs text-muted-foreground">
                    {mid.visualization_angles.map((a) => (
                      <li key={a.label}>
                        <span className="font-mono tabular-nums">{a.deg}°</span> — {a.label}
                      </li>
                    ))}
                  </ul>
                </AccordionContent>
              </AccordionItem>
            </Accordion>
          )}
        </AccordionContent>
      </AccordionItem>
    </Accordion>
  );
}