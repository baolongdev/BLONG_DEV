"use client";

/**
 * PosePanel.jsx — nội dung panel "Pose" trong MappingViewer3D (cùng cấp với
 * Map2D/Điều khiển/Camera/Lớp hiển thị/FSM/Pin/Âm thanh — header/close ở
 * panel bọc ngoài).
 *
 * Chuyển nguyên từ MappingSidebar (mục Pose cũ). Yaw lấy từ ODOM (poll REST),
 * Roll/Pitch từ IMU qua useRobotStore (SSE, cùng nguồn MappingViewer3D dùng
 * cho G1Model) — hai nguồn KHÁC gốc quy chiếu, xem drivers/robot_frame.py.
 */
import { useEffect, useState } from "react";
import { cn } from "@/lib/utils";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { useRobotStore } from "@/core/robot";
import { useI18n } from "@/core/i18n";

const POLL_MS = 150;

function Row({ label, value, tone }) {
  return (
    <div className="flex justify-between gap-2">
      <span className="truncate text-muted-foreground">{label}</span>
      <span className={cn("shrink-0 font-mono-tabular font-medium", tone || "text-foreground/90")}>
        {value}
      </span>
    </div>
  );
}

/** Ô nhãn-trên / số-dưới, để xếp nhiều giá trị trên một hàng. */
function Cell({ label, value, tone }) {
  return (
    <div className="min-w-0 text-center">
      <div className="truncate text-[10px] text-muted-foreground">{label}</div>
      <div className={cn("truncate font-mono-tabular font-medium", tone || "text-foreground/90")}>
        {value}
      </div>
    </div>
  );
}

const deg = (rad) => (((rad ?? 0) * 180) / Math.PI).toFixed(1);
const m = (v) => (v ?? 0).toFixed(3);

export default function PosePanel() {
  const { t } = useI18n();
  const [pose, setPose] = useState(null);
  const robotRpy = useRobotStore((s) => s.data?.rpy);

  useEffect(() => {
    let active = true;
    let timer = null;
    const tick = async () => {
      try {
        const r = await fetch(`${resolveApiBase()}/api/sensors/livox/odom`, { cache: "no-store" });
        if (active && r.ok) {
          const d = await r.json();
          setPose(d?.pose ?? null);
        }
      } catch { /* mất một nhịp — poll tiếp theo sẽ bù */ }
      finally { if (active) timer = setTimeout(tick, POLL_MS); }
    };
    tick();
    return () => { active = false; clearTimeout(timer); };
  }, []);

  return (
    <div className="flex flex-col gap-1 p-3 text-xs">
      {pose?.valid ? (
        <>
          {/* Vị trí một hàng, góc một hàng — gọn hơn 6 dòng Row rời, và nhóm
              đúng theo ý nghĩa: X/Y đi cùng nhau, ba góc đi cùng nhau. */}
          <div className="grid grid-cols-2 gap-x-2">
            <Cell label="X" value={`${m(pose.x)} m`} />
            <Cell label="Y" value={`${m(pose.y)} m`} />
          </div>
          <div className="my-1 border-t border-border/60" />
          <div className="grid grid-cols-3 gap-x-2">
            <Cell label="Yaw" value={`${deg(pose.yaw)}°`} tone="text-foreground/90" />
            <Cell label="Roll" value={robotRpy ? `${deg(robotRpy[0])}°` : "—"}
              tone={robotRpy ? undefined : "text-muted-foreground"} />
            <Cell label="Pitch" value={robotRpy ? `${deg(robotRpy[1])}°` : "—"}
              tone={robotRpy ? undefined : "text-muted-foreground"} />
          </div>
          <div className="my-1 border-t border-border/60" />
          <Row label={t("mapping.posePanel.speed")} value={`${(pose.speed ?? 0).toFixed(3)} m/s`} />
        </>
      ) : (
        <Row label="Odom" value={t("mapping.posePanel.noPose")} tone="text-muted-foreground" />
      )}
    </div>
  );
}
