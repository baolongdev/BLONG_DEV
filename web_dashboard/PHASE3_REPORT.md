# Phase 3 verification report

## Implemented

- Manual/OTA provisioning mode in persistent Xiaozhi profiles.
- SQLite migration for OTA, activation and diagnostics fields without losing
  existing profile identity or encrypted token data.
- OTA POST with virtual `Device-Id`/`Client-Id` headers and validated response
  extraction for websocket, activation, server time and firmware metadata.
- Explicit unsupported states for MQTT-only responses and hardware HMAC/eFuse
  challenges.
- SSRF protection for OTA/WebSocket URLs: scheme, embedded credentials, DNS,
  private/link-local/loopback/reserved destinations and redirects.
- Bounded connection verification workflow and diagnostics endpoints.
- Activation code/status UI and manual/OTA profile controls.
- HTTPS Nginx example and Xiaozhi audio WebSocket proxy location.

## Verification

```text
PYTHONPATH=backend pytest -q backend/tests/test_xiaozhi.py backend/tests/test_xiaozhi_audio.py backend/tests/test_xiaozhi_phase3.py
9 passed

python -m compileall -q backend
frontend npm run test:run       103 passed
frontend npm run lint           passed
frontend npm run build          passed
```

The stack was restarted with `make start`; health, `/xiaozhi`, OpenAPI and all
Phase 3 REST routes responded successfully. No profile or real Xiaozhi
credentials exist in the current store, so live OTA, activation, WebSocket
hello, STT and TTS are **not verified**.

## Full-suite comparison

The reproducible current full backend run remains `418 passed, 16 failed`.
The failures are in the existing camera-worker/event-loop, box-alignment,
foundationpose and script-runner areas. The Xiaozhi-focused suite passes; no
Phase 3 test failure was observed. These failures remain unresolved rather
than being silently classified as harmless.

## Deployment limitation

The running `make start` development profile intentionally disables dashboard
authentication. Production must enable authentication, configure stable
`G1_XIAOZHI_SECRET_KEY`, use HTTPS/WSS, and set an explicit outbound URL
policy. Browser microphone access on `http://100.89.134.15:3000` is not
guaranteed because it is not a secure context.
