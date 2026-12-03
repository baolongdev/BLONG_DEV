# Phase 4 MCP report

## Implemented

- Explicit read-only MCP registry and JSON-RPC dispatcher.
- `initialize`, `tools/list`, `tools/call`, request IDs, pagination and errors.
- Existing G1 adapters for lowstate, BMS, joint telemetry, camera cache,
  odometry/DDS connectivity, system monitor, alerts and capabilities.
- Bounded adapter execution and result serialization.
- Per-profile MCP enable flag and tool allowlist with SQLite migration.
- MCP requests handled inside the existing Xiaozhi WebSocket; no second MCP
  HTTP server and no second robot SDK connection.
- MCP status/tools/config/test/history APIs and `/xiaozhi` management UI.
- Mock WebSocket test verifying `features.mcp`, tools/list and response ID.

## Verification

```text
Phase 1–4 Xiaozhi tests: 15 passed
Frontend lint: passed
Frontend production build: passed
Frontend Vitest: 103 passed (Phase 1 baseline suite)
Python compileall: passed
git diff --check: passed

Full backend suite after Phase 4: `427 passed, 16 failed`. The pass count
increased by the new Phase 4 tests; the same 16 pre-existing camera/event-loop,
alignment, foundationpose and script-runner failures remain.
```

The running stack was restarted with `make start`; MCP REST smoke test created
and removed a temporary profile, verified the read-only tool list, then left
the profile store empty.

## Live server status

No real Xiaozhi credentials/server profile are configured. Live MCP hello,
tools/call, LLM grounding and TTS are therefore **BLOCKED/NOT VERIFIED**.
Mock success is not live integration success.

## Safety

No motion, locomotion, arm, gripper, navigation, script, reboot, shell,
configuration mutation or emergency-stop reset tool is registered. MCP policy
is fixed to `read-only` and backend validation rejects unknown tool names.
