/**
 * MappingPage — Live LiDAR scan visualization.
 *
 * Shows the current LiDAR point cloud in 3D (like the Pose page).
 * No map building, no 2D panel, no map library.
 */
import dynamic from "next/dynamic";
import AppShell from "@/components/common/AppShell";
import ErrorBoundary from "@/components/common/ErrorBoundary";
import VisualViewport from "@/features/pose/overlay/VisualViewport";

const MappingViewer3D = dynamic(
  () => import("@/features/mapping/MappingViewer3D"),
  { ssr: false, loading: () => null },
);

export default function MappingPage() {
  return (
    <AppShell visual title="Mapping" className="dashboard-minimal">
      <VisualViewport className="flex flex-col bg-background">
        <div className="flex-1 min-h-0 p-1">
          <div className="h-full w-full overflow-hidden bg-background">
            <ErrorBoundary>
              <MappingViewer3D />
            </ErrorBoundary>
          </div>
        </div>
      </VisualViewport>
    </AppShell>
  );
}
