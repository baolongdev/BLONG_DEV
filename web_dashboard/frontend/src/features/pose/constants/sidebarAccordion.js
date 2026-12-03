/**
 * Shared accordion depth styles for the Pose 3D sidebar.
 *
 * Minimal style matching Dashboard/Control: no left borders,
 * background tints for nesting, tight consistent spacing.
 *
 * L1 — Robot, Perception, Recording …
 * L2 — Display, Lighting, Grid …
 * L3 — (inline within L2 content, no separate accordion level)
 */
export const SIDEBAR_ACCORDION = {
  // L1: section-level accordion items
  level1Item: "border-none",
  level1Trigger: "px-1 py-1.5 text-sm font-semibold text-foreground/85 hover:text-foreground hover:no-underline",
  level1Content: "px-2.5 py-2",

  // L2: sub-sections within L1 — bg tint, no left border
  level2: () => "space-y-1.5",
  level2Trigger: "py-1 text-xs font-medium text-muted-foreground hover:no-underline",
  level2Content: "space-y-1.5 px-2.5 py-2",

  // L3: inline items within L2 — minimal, no border
  level3: () => "space-y-1",
  level3Trigger: "py-0.5 text-xs font-medium text-muted-foreground hover:no-underline",
  level3Content: "space-y-1.5 pb-0.5",
};
