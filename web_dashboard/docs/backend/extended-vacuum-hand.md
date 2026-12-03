# Extended Vacuum Hand

The Mapping view's existing Panels grid opens **Vacuum Hand** as a
resizable panel. Its visibility is persisted in `mappingPanels.showVacuumHand`.
The panel reads confirmed Power2 state immediately and every two seconds after
the previous request completes. Opening, closing, reconnecting, and polling do
not change actuator state. Failed communication displays Unknown and disables
the switch until a successful status read. Background polling does not dim or
disable the switch; a manual command waits for any active read and disables
the switch until command confirmation.

## Backend configuration

Set backend environment variables (or add them to the existing `.env` loaded by
`make start`):

```sh
TASMOTA_HOST=172.28.182.34
TASMOTA_TIMEOUT_S=3
# Only if Tasmota authentication is configured:
# TASMOTA_USERNAME=admin
# TASMOTA_PASSWORD=your-device-web-password
```

Direct `python3 backend/server.py ...` launches require these variables exported
in the shell. The host defaults to the supplied device address. It accepts a
hostname/IP with optional port, without a scheme or path. Credentials remain
server-side. No additional dependencies are needed (`httpx` is already used).

- `GET /api/extended-vacuum-hand/status` sends `Power2`.
- `POST /api/extended-vacuum-hand/system` with `{"enabled":true}` or
  `{"enabled":false}` sends `Power2 1` or `Power2 0`.

Successful responses contain `ok: true`, `connected: true`, and `system: ON/OFF`.
Failures return HTTP 502 with `ok: false`, an error message, and Unknown unless
the device explicitly reported a valid but mismatching state. Non-boolean
commands return HTTP 422. Existing application authentication, CSRF, and
operator authorization protect control requests. There is no arbitrary command
endpoint. HTTP redirects and environment proxies are disabled for device calls.

Both routes and scripts share `drivers.extended_vacuum_hand.client`. It
serializes reads and writes. OFF invalidates older queued ON requests; an
already active ON completes before OFF can execute. No command is retried
implicitly. Run the backend as the existing single process: ordering protection
is process-local and does not coordinate multiple backend worker processes or
external Tasmota clients.

## Script integration

`vacuumSystemOn` and `vacuumSystemOff` are normal blocks registered in
`script/blockDefs.js`, grouped under VACUUM HAND. They use the existing
renderer, drag/drop, tree sanitizer, serializer, graph compiler, and backend
save/load endpoints. Their backend `_BLOCK_RUNNERS` entries call the same client
as the manual switch and wait for confirmation. A failed command stops the
script with `vacuum_command_failed`; later actions do not execute.

The panel polls the device itself through the backend, so changes from scripts
or Tasmota's Web UI appear on the next status read. No separate desired state is
persisted or replayed after a connection recovery.

## Hardware validation

A read-only check during implementation returned HTTP 200 from Tasmota 15.6.0
(ESP32-S3), with `{"POWER2":"OFF"}`. No physical ON/OFF commands were issued
during implementation; command, concurrency, and failure tests use mocks.
Physical relay/servo operation still needs an operator-supervised check.

If status requests fail or return an empty reply, verify network access from the
backend to port 80, HTTP command API availability in the device's administrator
configuration (the prior `HTTP_API: 0` indicated restricted access), and any
configured WebPassword credentials. Configure API access for the trusted backend
on the device; do not disable dashboard authentication or expose a command proxy.
Never edit the existing Tasmota rules, Power1, PWM6, ADC thresholds, or timers.

## Files changed

Paths are relative to `web_dashboard/`.

| Change | File |
| --- | --- |
| Modified | `.env.example` |
| Modified | `backend/drivers/script_runner.py` |
| Modified | `backend/server.py` |
| Modified | `backend/state_store.py` |
| Modified | `backend/tests/test_script_runner.py` |
| Modified | `backend/tests/test_security_gate.py` |
| Modified | `frontend/src/core/i18n/messages/en.js` |
| Modified | `frontend/src/core/i18n/messages/vi.js` |
| Modified | `frontend/src/features/mapping/MappingSidebar.jsx` |
| Modified | `frontend/src/features/mapping/MappingViewer3D.jsx` |
| Modified | `frontend/src/features/mapping/ScriptPanel.render.test.jsx` |
| Modified | `frontend/src/features/mapping/mappingPanelsDefaults.js` |
| Modified | `frontend/src/features/mapping/script/blockDefs.js` |
| Modified | `frontend/src/features/mapping/script/scriptTree.test.js` |
| Created | `backend/api/extended_vacuum_hand_api.py` |
| Created | `backend/drivers/extended_vacuum_hand.py` |
| Created | `backend/tests/test_extended_vacuum_hand.py` |
| Created | `docs/backend/extended-vacuum-hand.md` |
| Created | `frontend/src/features/mapping/ExtendedVacuumHandPanel.jsx` |
| Created | `frontend/src/features/mapping/ExtendedVacuumHandPanel.test.jsx` |
| Created | `frontend/src/features/mapping/hooks/useVacuumHand.js` |

## Validation results

- Frontend full suite: 110 passed. After the final validation-state test and
  handling were added, all 22 relevant frontend tests passed again.
- Production frontend build: passed after the final frontend changes.
- `npm run lint`: passed with two existing hook-dependency warnings in
  `Nav2ControllerPanel.jsx` and `Nav2Map2D.jsx`.
- Backend feature tests (including the application auth gate and script
  sequence/failure cases): 18 passed.
- Full backend suite: 571 passed, 16 failed. Failures are in existing app/camera
  proxy, box alignment, FoundationPose, perception, and arm script validation
  tests. All 16 failures were reproduced in an isolated backend snapshot with
  the modified tracked backend files restored from HEAD and the new feature
  files removed (95 passed, the same 16 failed in the affected test modules).
  No unrelated safety behavior was changed.
- `git diff --check`: passed.
