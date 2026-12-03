/**
 * poseVisualDefaults.js
 *
 * Default visual settings for the Pose 3D viewer.
 */
export const POSE_VISUAL_DEFAULTS = {
  autoRotate: false,
  rotateSpeed: 0.25,
  fov: 40,
  robotMesh: true,
  modelEdges: true,
  bodyColor: "#5c6b7f",
  darkColor: "#2a3444",
  edgeColor: "#1a2436",
  bgColor: "#f7f7f8",  // clean near-white — bright, professional
  exposure: 1.2,
  envIntensity: 1.0,
  sparkles: false,
  sparklesOpacity: 0.1,
  gridCellSize: 0.5,
  gridCellThickness: 0.5,
  gridCellColor: "#333333",   // dark minor lines (~30-40% visual weight on white)
  gridSectionSize: 1,
  gridSectionThickness: 0.8,
  gridSectionColor: "#000000", // black major lines (~60% visual weight)
  gridFadeDistance: 6,
  gridFadeStrength: 1.5,
  gridInfinite: true,
  gridFollowCamera: false,
  showGrid: true,
  showSkeleton: true,
  showJointLabels: false,
  showJointAxes: false,
  jointAxisScale: 0.08,
  enabled: false,
  opacity: 0.22,
  duration: 3.0,
  arrows: false,
  legend: false,
  showMid360Fov: false,
  showD435iFov: true,
  showD435iColorFov: false,
  showFovFaces: false,
  showFovLabels: false,
  showMergedFov: false,
  showPerceptionFloorRings: false,
  showD435iDepthHud: true,
  showDepthPoints: true,
  showLivoxPoints: true,
  showOccupancyGrid: false,
  showObstacles: false,
  showObstacleBBox: false,
  showSegmentation: false,
  showMap: false,
  perceptionRange: 2,
  perceptionOpacity: 0.7,
};

export const BG_SWATCHES = ["#f7f7f8", "#ffffff", "#f0f4f8", "#e2e8f0", "#0a1018", "#1e293b", "#000000", "#0693E3"];
export const BODY_SWATCHES = ["#eceff4", "#f0f4f8", "#cdd4de", "#9aa3b2", "#23272e", "#0693E3", "#FF6900", "#00D084"];

/** Left-border accent per accordion depth (L2 sky · L3 emerald · …). */
export const LEVEL_GUIDE = [
  "border-sky-400/60",
  "border-emerald-400/60",
  "border-amber-400/60",
  "border-fuchsia-400/60",
];