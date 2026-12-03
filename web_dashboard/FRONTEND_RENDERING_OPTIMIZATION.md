# Frontend Rendering Optimization — Phase 3

## Current status

This phase began with the network/display polling boundary. The current changes prevent stale display requests from accumulating and reduce needless map payload parsing. They do not yet claim a Three.js or GPU improvement.

## Changes completed

- Sequential polling is shared through `frontend/src/lib/useSequentialPoll.js`.
- Requests are aborted when an overlay unmounts or becomes disabled.
- Hidden tabs slow non-safety visualization polling.
- Point-cloud and obstacle overlays keep latest-result semantics instead of allowing interval callbacks to pile up.
- Nav2 map rendering is not re-decoded or redrawn for an unchanged `204` response.

## Not yet changed

- Point-cloud decoding still needs profiling before moving work to a Worker.
- Three.js geometry/attribute reuse and GPU upload budgets need a browser fixture and WebGL measurement.
- Obstacle mesh pooling and occupancy-grid instancing have not been changed in this pass.
- Adaptive quality profiles and the Performance Monitor panel are not yet connected to live telemetry.

## Verification

Frontend lint completed successfully with two existing warnings. The full frontend suite remains at the baseline result of 100 passing and 3 failing tests; all failures are the existing missing `TooltipProvider` setup in `ScriptPanel.render.test.jsx`.

No FPS, frame-time, CPU, or GPU improvement is reported without a browser performance trace.
