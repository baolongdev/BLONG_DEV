import { describe, expect, it } from "vitest";
import {
  hasReachedFsm,
  isCurrentFsmButton,
  isPreparationLocked,
} from "./MappingSidebar";

const walkButton = { id: 500, key: "walk_ready" };
const preparationButton = { id: 4, key: "stand" };

describe("MappingSidebar FSM guards", () => {
  it.each([500, 501, 801, "500", "501", "801"])(
    "treats walk variant %s as the active Walk button",
    (fsm) => {
      expect(isCurrentFsmButton(walkButton, fsm)).toBe(true);
    },
  );

  it.each([500, 501, 801, "500", "501", "801"])(
    "locks Preparation while FSM %s is a walk state",
    (fsm) => {
      expect(isPreparationLocked(preparationButton, fsm)).toBe(true);
    },
  );

  it("allows Preparation from Damp", () => {
    expect(isPreparationLocked(preparationButton, 1)).toBe(false);
    expect(isCurrentFsmButton(preparationButton, 1)).toBe(false);
  });

  it("matches polled and target FSM IDs regardless of JSON number/string type", () => {
    expect(hasReachedFsm("500", 500)).toBe(true);
    expect(hasReachedFsm(500, "500")).toBe(true);
    expect(hasReachedFsm("501", 500)).toBe(false);
    expect(hasReachedFsm(null, 0)).toBe(false);
  });
});
