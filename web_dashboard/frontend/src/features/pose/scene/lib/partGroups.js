/**
 * partGroups.js
 *
 * Groups for the 3D part picker and legend.
 */
export const PART_GROUPS = [
  { id: "head", label: "Đầu" },
  { id: "torso", label: "Thân / eo" },
  { id: "l_arm", label: "Cánh tay trái" },
  { id: "r_arm", label: "Cánh tay phải" },
  { id: "l_leg", label: "Chân trái" },
  { id: "r_leg", label: "Chân phải" },
  { id: "other", label: "Khác" },
];

export const PART_GROUP_LABEL = Object.fromEntries(
  PART_GROUPS.map((g) => [g.id, g.label]),
);

// Default tint per group (reused from the skeleton joint-group palette).
export const PART_GROUP_HEX = {
  head: "#e8940a",
  torso: "#a855f7",
  l_arm: "#18b87a",
  r_arm: "#18a89c",
  l_leg: "#2f8af0",
  r_leg: "#5a68f2",
  other: "#94a3b8",
};

const has = (s, ...keys) => keys.some((k) => s.includes(k));

/** Map a URDF link name to one of PART_GROUPS ids. */
export function groupForLink(linkName) {
  const n = (linkName || "").toLowerCase();
  const left = n.startsWith("left_") || n.startsWith("l_");
  const right = n.startsWith("right_") || n.startsWith("r_");
  if (has(n, "head")) return "head";
  if (has(n, "shoulder", "elbow", "wrist", "hand")) {
    return left ? "l_arm" : right ? "r_arm" : "other";
  }
  if (has(n, "hip", "knee", "ankle", "foot")) {
    return left ? "l_leg" : right ? "r_leg" : "other";
  }
  if (has(n, "waist", "pelvis", "torso", "logo", "spine")) return "torso";
  return "other";
}

// Hands + feet render dark/metallic by default; everything else is the body shell.
export const DARK_LINKS = new Set([
  "left_rubber_hand",
  "right_rubber_hand",
  "left_ankle_roll_link",
  "right_ankle_roll_link",
]);

export const isDarkLink = (name) => DARK_LINKS.has(name);

/** Short, human label for a link within its group (side/suffix stripped). */
export function linkLabel(linkName) {
  const s = (linkName || "")
    .replace(/^left_/, "")
    .replace(/^right_/, "")
    .replace(/_link$/, "")
    .replace(/_/g, " ")
    .trim();
  return s || linkName;
}
