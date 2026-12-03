# Message Code Registry

The backend registry is the source of truth for semantic metadata:
`backend/api/message_codes.py`.

Each entry has a unique number, display code, semantic code, type, HTTP hint,
frontend `messageKey`, and safe fallback. Legacy driver codes remain the lookup
keys during the migration.

## Number ranges

| Range | Module |
|---:|---|
| 10xxx | Common / HTTP / system |
| 11xxx | Shared state |
| 12xxx | Operator ownership |
| 20xxx | Locomotion / FSM |
| 21xxx | Nav2 / localization |
| 22xxx | Mapping / LiDAR / occupancy |
| 30xxx | Script editor / runner |
| 40xxx | Arm / IK / joints |
| 41xxx | Inspire hand |
| 50xxx | Camera / RealSense |
| 51xxx | FoundationPose |
| 60xxx | Audio / TTS / speech |

Within a module, `xxx01–xxx499` are errors, `xxx500–xxx699` warnings,
`xxx700–xxx799` info, and `xxx800–xxx999` success messages.

Display prefixes are `E`, `W`, `I`, and `S`. `validate_registry()` checks number,
semantic-code and display-code uniqueness at import time.

Current registry size: 95 entries (92 errors, 1 warning, 1 info, 1 success).
Warning/info/success entries are intentionally limited to reusable user-facing
states; telemetry and ordinary loading/empty states remain inline UI.

## API compatibility

The current HTTP normalizer adds structured `error_info` metadata while keeping
the legacy string `error` and `error_code` fields. This is intentional: existing
robot/dashboard clients and tests still consume those fields. New frontend code
should use `normalizeApiError()` and `ApiError` from `frontend/src/lib/apiError.js`.

Binary, image, MJPEG, SSE, WebSocket, telemetry/status and HTTP 204 endpoints
are not wrapped by the JSON command contract.

## Adding a code

1. Confirm the business meaning and originating module.
2. Allocate an unused number in that module's range.
3. Add the legacy lookup and semantic definition to `message_codes.py`.
4. Point `messageKey` to an existing i18n key or add matching `en.js`/`vi.js` keys.
5. Add a registry/contract test.
6. Update the migration table before changing consumers.

Do not use HTTP status as a business code, expose raw technical exceptions, or
reuse a number for a different meaning.
