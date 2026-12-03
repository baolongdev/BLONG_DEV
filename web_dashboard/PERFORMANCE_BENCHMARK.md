# Performance Benchmark — Phase 3

## Measurement status

No robot, production network trace, browser Performance recording, or WebGL hardware fixture was available during this pass. Values below are therefore recorded as `N/A`, not estimated.

| Metric | Baseline | Optimized | Improvement |
|---|---:|---:|---:|
| Network bandwidth | N/A | N/A | N/A |
| HTTP requests/s | N/A | N/A | N/A |
| SSE events/s | N/A | N/A | N/A |
| Average payload size | N/A | N/A | N/A |
| CPU usage | N/A | N/A | N/A |
| RAM usage | N/A | N/A | N/A |
| Frontend FPS | N/A | N/A | N/A |
| Frame time P95 | N/A | N/A | N/A |
| API latency P95 | N/A | N/A | N/A |
| Dropped frames | N/A | N/A | N/A |

## Automated verification

- Backend baseline from the current workspace: `406 passed, 19 failed` before Phase 3 changes.
- Phase A targeted tests: costmap versioning `2 passed`; occupancy opt-in `1 passed`.
- Navigation/security suite after test-contract fixes: `96 passed`.
- Frontend suite: `100 passed, 3 failed`; the failures are known `TooltipProvider` test-fixture failures.
- Frontend lint: passed with two existing warnings.
- Python compileall: passed.
- `git diff --check`: passed.

## Suggested reproducible measurement

Run the same dashboard view for 30 seconds with occupancy, map, LiDAR, and camera toggled independently. Record browser transferred bytes, request count, in-flight requests, API latency, Chrome frame-time P95, long tasks, and host CPU/RAM. Repeat with the previous build and the optimized build under the same robot state. Do not run control commands as part of the benchmark.

## Interpretation

The implemented changes are expected to remove unchanged costmap response bodies, disable unused occupancy SSE by default, and prevent display-request overlap. The magnitude of those effects must be measured on the target robot/network before publishing a percentage improvement.
