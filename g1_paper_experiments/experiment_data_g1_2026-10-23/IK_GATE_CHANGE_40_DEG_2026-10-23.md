# Exploratory IK orientation gate change — 2026-10-23

- Backend solver-dispatch orientation gate: `36° → 40°`.
- Frontend IK preview gate: `36° → 40°` (kept in sync with backend).
- After the first 40° trial was rejected at `32 mm` translation residual, the
  operator requested a wider position gate. Backend and frontend position gate
  are now `25 mm → 40 mm` for this exploratory pilot.
- Frozen paper outcome remains unchanged: physical palm rotation error must
  be at most `10°` for approach success; a relaxed solver gate is not evidence
  of success and does not alter the outcome contract.
- Targeted checks: backend `test_box_grip_ik.py` **4 passed**; frontend
  `armIk.test.js` **23 passed**.
- Full dashboard test suite: **440 passed, 16 failed**. Failures were in
  camera-proxy/event-loop, alignment, FoundationPose DDS, and script-runner
  tests; they did not involve the two modified threshold constants.
- The old backend was shut down cleanly and restarted; the restarted runtime
  loaded the `40°` gate. FoundationPose tracking was re-activated, then one
  solver attempt was run from the arm start posture.
- Live result: left palm axis residual `38.8°` passed the new gate; left palm
  position residual `32 mm` failed the unchanged `25 mm` gate. The solver
  rejected before joint targets were dispatched. The arm controller was
  released afterward.
- Trial record: `IK_GATE40_STARTPOSE_TRIAL_001_2026-10-23.md` and `.csv`.
- Second live run with both gates at `40 mm / 40°` dispatched and completed the
  joint target command from start posture. Physical palm-to-box ruler readings
  are still pending; detector confidence was zero with a long miss streak even
  though FoundationPose reported a fresh valid tracked pose. See
  `IK_GATE40MM_STARTPOSE_TRIAL_002_2026-10-23.md` and `.csv`.
- This is only a new exploratory solver result; it does not count as a physical
  approach success and does not revise the paper's physical success metric.
