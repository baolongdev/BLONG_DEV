import { JOINT_NAMES } from "../robot/joints";

/**
 * jointGroups.js
 *
 * PURPOSE:
 *   Defines logical groups for the 29 joints (legs, arms, waist).
 *   Used for coloring, legends, sidebar controls, and 3D selection.
 */

export const JOINT_GROUPS = [
  { id: "l_leg", label: "Chân trái", indices: [0, 1, 2, 3, 4, 5] },
  { id: "r_leg", label: "Chân phải", indices: [6, 7, 8, 9, 10, 11] },
  { id: "waist", label: "Eo", indices: [12, 13, 14] },
  { id: "l_arm", label: "Cánh tay trái", indices: [15, 16, 17, 18, 19, 20, 21] },
  { id: "r_arm", label: "Cánh tay phải", indices: [22, 23, 24, 25, 26, 27, 28] },
];

export const JOINT_GROUP_STYLE = {
  l_leg: {
    header: "bg-blue-50 text-blue-950",
    stripe: "border-l-0",
    dot: "bg-blue-500",
  },
  r_leg: {
    header: "bg-indigo-50 text-indigo-950",
    stripe: "border-l-0",
    dot: "bg-indigo-500",
  },
  waist: {
    header: "bg-amber-50 text-amber-950",
    stripe: "border-l-0",
    dot: "bg-amber-500",
  },
  l_arm: {
    header: "bg-emerald-50 text-emerald-950",
    stripe: "border-l-0",
    dot: "bg-emerald-500",
  },
  r_arm: {
    header: "bg-teal-50 text-teal-950",
    stripe: "border-l-0",
    dot: "bg-teal-500",
  },
};

/**
 * jointGroupFor(index)
 * Returns the group object for a motor index.
 */
export function jointGroupFor(index) {
  return JOINT_GROUPS.find((g) => g.indices.includes(index));
}

/**
 * JOINT_GROUP_HEX
 * Colors for 3D/FK skeleton, chosen to be readable.
 */
export const JOINT_GROUP_HEX = {
  l_leg: "#2f8af0",
  r_leg: "#5a68f2",
  waist: "#e8940a",
  l_arm: "#18b87a",
  r_arm: "#18a89c",
};

/**
 * fkJointGroupId(name)
 * Maps a link/bone name to a group id (used in 3D).
 */
export function fkJointGroupId(name) {
  if (
    name.startsWith("l_hip") ||
    name === "l_knee" ||
    name.startsWith("l_ankle") ||
    name === "l_foot"
  ) {
    return "l_leg";
  }
  if (
    name.startsWith("r_hip") ||
    name === "r_knee" ||
    name.startsWith("r_ankle") ||
    name === "r_foot"
  ) {
    return "r_leg";
  }
  if (name.startsWith("l_")) return "l_arm";
  if (name.startsWith("r_")) return "r_arm";
  return "waist";
}

export function fkBoneGroupId(a, b) {
  const child = fkJointGroupId(b);
  if (child !== "waist") return child;
  return fkJointGroupId(a);
}

export function fkGroupColor(name) {
  return JOINT_GROUP_HEX[fkJointGroupId(name)];
}

export function fkBoneColor(a, b) {
  return JOINT_GROUP_HEX[fkBoneGroupId(a, b)];
}

export function jointLabel(index) {
  const name = JOINT_NAMES[index] || `joint_${index}`;
  return `${index} · ${name}`;
}

export function shortJointName(index) {
  return (JOINT_NAMES[index] || "").replace(/^(L_|R_)/, "").replace(/_/g, " ");
}