import dynamic from "next/dynamic";
import { useMemo } from "react";
import AppShell from "@/components/common/AppShell";
import ErrorBoundary from "@/components/common/ErrorBoundary";
import VisualViewport from "./overlay/VisualViewport";
import { useRobotStore } from "@/core/robot";
import { fk } from "@/core/robot";

/**
 * PosePage
 *
 * PURPOSE:
 *   Main page for the 3D Pose viewer.
 *
 * RESPONSIBILITIES:
 *   - Connects to sensor stream
 *   - Computes FK fallback positions
 *   - Renders PoseViewer3D inside ErrorBoundary
 *   - Shows ConnectionBanner
 */
const PoseViewer3D = dynamic(() => import("@/features/pose/PoseViewer3D"), {
  ssr: false,
  loading: () => null,
});

export default function PosePage() {
  const pos = useRobotStore((s) => s.data.pos);
  const rpy = useRobotStore((s) => s.data.rpy);
  const motorData = useMemo(() => ({ pos, rpy }), [pos, rpy]);

  // ===== FK Fallback Positions =====
  //
  // Pure JS forward kinematics.
  // Used when mesh is not active or not yet loaded.
  // When mesh is active, G1Model's onPose is the primary source.
  const positions = useMemo(() => {
    if (pos) return fk(pos, rpy);
    return fk(null, null);
  }, [pos, rpy]);

  return (
    <AppShell visual title="Pose 3D">
      <VisualViewport className="flex flex-col bg-background">
        {/* Main 3D area */}
        <div className="flex-1 min-h-0 p-1">
          <div className="h-full w-full overflow-hidden bg-background">
            <ErrorBoundary>
              <PoseViewer3D positions={positions} motorData={motorData} />
            </ErrorBoundary>
          </div>
        </div>
      </VisualViewport>
    </AppShell>
  );
}