# Web Dashboard — Error / API / Notification Audit

> Audit based on the current source tree. No source code or business logic was changed for this audit.

## A. Tech Stack

- Frontend: Next.js 14 App Router, React 18, JavaScript/JSX.
- Backend: Python FastAPI/Uvicorn.
- Robot integration: Unitree SDK/DDS, ROS/Nav2, RealSense and Livox.
- HTTP: native `fetch`; realtime: SSE `EventSource` and WebSocket.
- State: Zustand for robot/UI state; backend `state.json` + SSE for shared state.
- UI: Radix UI, shadcn-style local components, Tailwind CSS, Lucide React.
- Toast: Sonner (`frontend/src/components/ui/sonner.jsx`).
- Forms/validation libraries: Not found in current codebase.
- i18n: custom `I18nProvider`, `messages/en.js`, `messages/vi.js`.
- Authentication: Not found. `X-Operator-Token` is tab ownership, not authentication.

## B. Project Architecture

```text
frontend/app       Next.js routes
frontend/src/core  i18n, robot state, shared state, maps, theme
frontend/src/features dashboard, mapping, pose, arm-ik, speech
frontend/src/components common, ui, visual
frontend/src/lib   network, token and formatting helpers
backend/server.py  FastAPI lifecycle, middleware and router mounting
backend/api        REST/WebSocket routes
backend/drivers    SDK/DDS/ROS/device/business logic
backend/state_*    persistent state and SSE bus
backend/tests      pytest tests
```

Main flow: `React → fetch/EventSource/WebSocket → FastAPI → driver → SDK/DDS/ROS/process`.

## C. API Architecture

There is no shared Axios client or interceptor. About 41 frontend files call `fetch()` directly. Existing helpers are:

- `frontend/src/lib/resolveApiBase.js` — dev/production backend URL.
- `frontend/src/lib/fetchWithTimeout.js` — per-call AbortController timeout.
- `frontend/src/core/maps/mapService.js` — map API wrapper.
- `frontend/src/core/robot/stateApi.js` and `core/state/stateService.js` — state wrappers.
- `frontend/src/lib/apiError.js` — compatibility reader for `error_code`, `message`, `error`.

Not found: Axios interceptors, global fetch interceptor, JWT, refresh token, automatic auth redirect, common retry policy.

`sensorStreamService.js` owns one SSE connection and reconnects with backoff. Audio microphone uses `/api/sensors/audio/mic/ws`.

## D. Current API Response Formats

The project currently uses all of these formats:

1. `{"ok": false, "error": "..."}` for many commands.
2. `{"ok": false, "error_code": "...", "error": "..."}` for script/motion drivers.
3. State snapshot: `{"revision", "sharedState", "updatedAt"}`.
4. State mutation: `{"ok", "revision", "sharedState", "updatedAt"}`; conflicts use HTTP 409.
5. Navigation goal: `{"ok": true, "queued": true, "goal": {...}}`.
6. Status/telemetry objects often have no `ok` field.
7. Binary/image/MJPEG endpoints use raw data or HTTP 204.
8. FoundationPose can return HTTP 202, 404 or 503.
9. `backend/api/errors.py` + server middleware add `error_code` and `message` to JSON failures at the HTTP boundary, but do not form a business registry.

## E. Current Error Handling

Backend drivers return dictionaries; API routes commonly forward them with `JSONResponse`. `server.py` handles `RequestValidationError`, `HTTPException` and normalizes JSON errors under `/api/*`.

Frontend repeats these patterns:

```js
if (!d?.ok) setMsg(d?.error || fallback)
try { ... } catch (e) { setError(e.message || String(e)) }
if (!res.ok) throw new Error(`HTTP ${res.status}`)
toast.error(...)
```

There is no single frontend error pipeline.

## F. Existing Error Codes

Codes are strings, normally snake_case. No centralized registry and no numeric business error number were found. Static/runtime codes include:

```text
empty_script, blocks_after_stop, arm_release_required,
arm_engage_without_release, arm_release_without_engage,
arm_release_before_motion, invalid_block_params,
invalid_footprint_profile, invalid_variable_name, invalid_condition,
invalid_loop_limit, loop_limit_exceeded, script_step_limit,
variable_not_found, duplicate_node, unreachable_node, graph_cycle,
unsupported_block, invalid_edge, no_start, start_not_connected,
missing_node, invalid_graph, already_running, step_exception,
step_failed, script_exception, stopped, alignment_failed,
invalid_distance, motion_busy, motion_launch_failed, motion_timeout,
motion_failed, motion_not_stopped, plan_failed, follow_start_failed,
blocked_retries, invalid_inflation_radius, inflation_update_failed,
footprint_update_failed, gesture_required, gesture_failed,
gesture_timeout, audio_required, audio_failed, audio_timeout,
inspire_engage_failed, inspire_engage_timeout, inspire_release_failed,
inspire_release_timeout, hand_preset_required, hand_preset_failed,
hand_preset_timeout, invalid_inspire_action, arm_engage_failed,
arm_engage_timeout, arm_release_failed, arm_release_timeout,
pose_required, goto_pose_failed, goto_pose_timeout, arm_engage_required,
box_ik_failed, box_ik_timeout, send_ik_failed, invalid_arm_action,
invalid_detection_action, detection_failed, detection_worker_unavailable,
invalid_mute_action, invalid_camera_action, camera_failed,
camera_process_unreachable, invalid_livox_processing_action,
camera_control_unsupported
```

Generic normalizer codes: `not_found`, `conflict`, `validation_error`, `timeout`, `service_unavailable`, `internal_error`, `request_failed`.

ROS numeric `error_code` fields are parsed service output, not a frontend business-code contract.

## G. Existing Error Messages

Messages are distributed among backend literals, driver literals, i18n runtime messages, component fallbacks and raw technical exceptions. Main groups:

- State: revision conflict, unknown section, invalid body/patch.
- Navigation: Nav2 inactive, robot/bridge not ready, active goal, costmap/pose/plan unavailable, missing `map→odom`.
- Locomotion: invalid FSM, body tilt, ownership conflict, stop latch, blocked path.
- Script: graph/loop/variable errors, missing Release, motion/arm/hand/audio/camera/detection failure.
- Arm/hand: not ready, busy, not engaged, invalid side/pose/finger values.
- Camera: process/stream/frame unavailable, power failure.
- Audio: invalid/large/duplicate file, busy mic/player, TTS/ffmpeg/gTTS failure.
- Mapping: invalid z/tuning/inflation values, no map/pose/path.

## H. Warning Messages

`toast.warning` is not used. Warnings are represented by inline text, banners, confirmations or `toast.error`, including low/critical battery, dangerous FSM/body tilt, Nav2 not ready, stale streams, missing `map→odom`, stop latch, operator ownership, camera loss, IK warnings, archived map and obstacle/replanning state.

## I. Info Messages

`toast.info` is not used. Info/loading/empty messages are inline or panel content: `Loading…`, `Waiting for navigation state…`, `Waiting for the first live update`, `Calculating a route`, `Measuring the box`, `Solving arm position`, `No active plan`, `No saved scripts`, `No maps yet`, and `No data from {host}`.

## J. Success Messages

`toast.success` is used for FSM confirmation, Arm IK slot/motion/release, slot save/delete, localization restart, map publish/reset. Inline success exists for script save/load, speech save and map save/import/delete/load/session start.

## K. Form Validation

Backend uses Pydantic/FastAPI types, required fields, query ranges, finite-float checks, regex/name checks and manual `ValueError`. Frontend has no schema library; validation is custom `Number.isFinite`, `Number.isInteger`, `min/max`, `.trim()`, regex, disabled buttons and `scriptTree.js` graph validation. Messages are split between i18n, hard-coded JSX and backend text.

## L. Authentication Errors

Login, JWT, cookies, refresh token, session timeout, 401/403 handling and login redirects: **Not found in current codebase.** Operator lock only reports missing token or another tab in control, usually as HTTP 200 + `ok:false`.

## M. Business Errors by Module

| Module | Main business errors |
|---|---|
| State | revision conflict, unknown section, invalid patch |
| Locomotion/FSM | invalid FSM, not ready, body tilt, stop latch, owner conflict, blocked/no path |
| Nav2/localization | lifecycle inactive, stale data, missing map→odom, costmap/pose/plan unavailable, goal rejected |
| Script | graph/parameter/loop errors, Engage/Release rules, motion and device failures |
| Arm IK/joints | invalid IK/orientation, busy/not ready, engage/release/pose failures |
| Inspire hand | not engaged, busy, invalid side/count, preset failure |
| Camera/RealSense | unavailable process/device/frame, stream/power failure, 503 proxy |
| LiDAR/occupancy | no map/pose/path, invalid tuning/z/inflation, binary 204 |
| FoundationPose | invalid command, publisher unavailable, timeout, no overlay, no acknowledgement |
| Audio/Speech | invalid/large/duplicate file, mic/player busy, TTS/catalog failure |

## N. Notification System

The global Sonner host is mounted once in `frontend/app/layout.jsx`. It is configured top-center, 3200 ms, rich colors and icons. Approximate calls: `toast.error` 30, `toast.success` 8, `toast.warning` 0, `toast.info` 0. There is no notification wrapper. Inline messages, banners, alerts and dialogs are also used.

## O. Existing Constants / Message Files

- i18n: `frontend/src/core/i18n/I18nProvider.jsx`, `messages/en.js`, `messages/vi.js`.
- Constants: `backend/constants.py`, device/SDK constants, pose constants, theme/mapping defaults.
- Central `errorCodes`, `responseCodes`, `notificationMessages`, `validationMessages`: **Not found.**

## P. Duplicate Messages

Exact/semantic duplicates include `Error`, `Offline`, `Connected`, `Ready`, `Not ready`, `Apply`, `Reset`, `Close`, `Cancel`, `Save`, `Stop`, `Delete`, `Rename`, `Loading…`, `Waiting for navigation state…`, `The Start block is missing`, `Connected to {host}`, `Import file`, and `No data from {host}`. Generic variants include `Could not ...`, `Unknown error`, `HTTP ${status}`, `không engage được`, `không release được`, `không lưu được` and `không kết nối được`.

## Q. Duplicate Error Handling

Repeated patterns are direct `d.error` fallbacks, `catch → e.message`, `HTTP ${status}` exceptions, direct `toast.error`, and backend `return {ok: False, error: ...}`. These occur across Navigation, Mapping, Camera, Audio, Arm, Hand, Script, State and Pose.

## R. Hard-coded Messages

Most concentrated files are `JointControl.jsx`, `HandControl.jsx`, `AudioPanel.jsx`, `DriveControl.jsx`, `CameraPanel.jsx`, `Nav2Map2D.jsx`, `ArmIkPage.jsx`, mapping hooks, state/map services, and backend navigation/script/locomotion/audio/hand/occupancy/localization/FoundationPose/operator-lock drivers. Raw HTTP, Python, DDS/ROS and subprocess details can reach the UI.

## S. Current Problems

| Area | Rating | Finding |
|---|---|---|
| Central error handling | Critical | drivers/API/frontend still use multiple contracts |
| API response consistency | Critical | `{ok,error}`, `{ok,error_code,error}`, status objects, binary, 202/204/503 coexist |
| Error naming | High | no namespace registry, numeric number or consistent casing |
| Notification | High | warning/info often shown as error; no wrapper |
| Localization | High | i18n, Vietnamese/English hard-code and backend text are mixed |
| Validation | High | no shared frontend schema/message contract |
| HTTP/auth handling | High | no auth flow or common 401/403/429/502/504 policy |
| Logging | Medium | console logging, no structured logger/correlation ID |
| Tests | Medium | no complete API error-contract test suite |

## T. Module List

Home/connection; dashboard telemetry; pose/3D; mapping/SLAM/LiDAR; Nav2/localization; locomotion/FSM; script editor/runner; camera/RealSense; FoundationPose; Arm IK; arm joints; Inspire hand; audio/TTS/speech; shared state/SSE; map library. User/auth module: **Not found.**

## U. Recommended Direction

For the next phase: define one API response contract; create namespaced Error Code Registry; separate HTTP status/string code/numeric number; keep technical details separate from translated user messages; add a frontend API client; add notification severity service; define shared validation output; separate authentication from operator ownership; add structured logging and API contract tests.

## V. Files Likely to Need Refactoring Later

Backend candidates: `server.py`, `api/errors.py`, all `backend/api/*` command routes, `script_runner.py`, `locomotion.py`, `managed_motion.py`, `audio.py`, `inspire_hand.py`, `nav2_localization.py`, `operator_lock.py`.

Frontend candidates: `apiError.js`, `stateApi.js`, `stateService.js`, `mapService.js`, `useScriptRunner.js`, Nav2 components, `MappingSidebar.jsx`, `DriveControl.jsx`, `ScriptPanel.jsx`, `JointControl.jsx`, `HandControl.jsx`, `AudioPanel.jsx`, `CameraPanel.jsx`, `ArmIkPage.jsx`, and both locale files.

## Final Assessment

The project has useful foundations—i18n, script/driver error codes, HTTP normalization, state conflict handling, operator lock, ErrorBoundary and SSE reconnect—but no complete centralized Error/Warning/Info/Success registry or numeric error-number system. The current behavior is distributed across drivers, APIs, HTTP status, frontend fallbacks, hard-coded text, i18n and several notification mechanisms.
