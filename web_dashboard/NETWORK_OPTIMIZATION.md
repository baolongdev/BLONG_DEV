# Network Optimization — Phase 3

## Scope

Phase A was implemented on the current working tree without changing robot control, DDS publishing, safety logic, or authentication policy.

## Implemented

### Occupancy SSE opt-in

- `G1_SSE_MAP_HZ` now defaults to `0`.
- Occupancy is emitted only when the stream URL explicitly includes `occupancy=1` (or `true`/`yes`).
- The backend does not read or base64-encode the occupancy grid for ordinary telemetry clients.
- A source scan found no frontend consumer for `sse:occupancy2d`; the stream remains available for an explicit future consumer.

### Version-aware Nav2 costmap

- `GET /api/navigation/map?since=<version>` returns `204` with `X-Map-Version` when unchanged.
- Base64 encoding and JSON construction happen only for a changed map.
- Versions include a backend-start epoch, preventing a false `204` after restart and counter reuse.
- `Nav2Map2D` stores the received version and handles `204` without parsing a response body.

### Sequential display polling

- Added `useSequentialPoll` with one in-flight request, timeout, abort-on-unmount, hidden-tab slowdown, and bounded exponential backoff.
- Applied to Nav2 plan/pose polling and the segmented cloud, Livox, obstacles, and occupancy-grid overlays.
- Existing coordinate-frame fallback behavior for Nav2 pose versus Livox odometry was preserved.

## Compatibility and safety

The costmap endpoint remains backward compatible when `since` is omitted. Display polling changes do not alter robot command paths or safety-critical loops. Occupancy opt-in is intentionally not enabled by the current frontend because no consumer was found.

## Verification

- Targeted Phase A tests: costmap versioning `2 passed`; occupancy opt-in `1 passed`.
- Navigation/security suite now reports `96 passed`; its lifecycle tests explicitly verify that background polling does not auto-start Nav2. The speech-preview assertion was made independent of unrelated queued audio notifications.
- Python compilation passed.
- Frontend lint passed with two existing warnings in `MappingViewer3D.jsx`.
- Frontend tests: `100 passed, 3 failed`; failures are the pre-existing `TooltipProvider` errors in `ScriptPanel.render.test.jsx`.
- `git diff --check` passed.

No production bandwidth or latency improvement percentage is claimed: this workspace has no robot traffic trace or production benchmark fixture.

## Remaining work

Shared request caches, binary costmap transport, point-cloud buffer reuse, obstacle pooling, adaptive rendering, diagnostics, and Nginx camera tuning remain separate Phase 3 work items.
