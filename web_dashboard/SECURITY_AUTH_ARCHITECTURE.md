# Security Authentication Architecture

## Flow

The static Next.js export never receives `G1_ROBOT_TOKEN`. The browser logs in
to FastAPI and receives a random `g1_session` HttpOnly cookie plus a CSRF cookie.
State-changing requests send the CSRF value in `X-CSRF-Token`; control requests
also send the tab-scoped `X-Operator-Token` lease. FastAPI validates the session,
CSRF token, Origin and operator lease before invoking a control handler.

Machine clients may use `X-Robot-Token` for server-to-server calls. This path is
not emitted by the frontend and still requires the operator policy for control
commands.

## Session lifecycle

Session IDs and CSRF hashes are stored in SQLite (`G1_SESSION_DB`) rather than
process memory, so multiple FastAPI workers can share sessions. Sessions expire
after eight hours and logout deletes the server-side record. Login failures are
limited to five attempts per client in a rolling 60-second window.

Production must provide `G1_OPERATOR_PASSWORD_HASH` generated with Argon2id,
`G1_COOKIE_SECURE=1`, HTTPS, and an exact `G1_ALLOWED_ORIGINS` list. The
plaintext password fallback is explicitly opt-in for local development only.

## Stream compatibility

- Same-origin SSE and MJPEG requests automatically include the session cookie.
- Cross-origin development uses credentialed CORS and `EventSource` with
  `withCredentials`; the origin must be explicitly allowlisted.
- Microphone WebSocket authentication uses the session cookie, exact Origin
  validation, CSRF token and operator lease. The robot token is never placed in
  a URL or subprotocol.
- Nginx has dedicated no-buffer MJPEG and WebSocket proxy locations.

Emergency stop remains the sole control endpoint exempt from the operator lease,
and must still be network-restricted. This web endpoint does not replace the
robot's hardware safety mechanisms.

## Known limitations

The current deployment still requires an external HTTPS certificate and should
run SQLite on reliable local storage. A shared PostgreSQL/Redis session store
and an external identity provider are recommended for multi-host deployments.

## Rollback

Keep the backend and frontend from the same working tree. To temporarily use
the isolated development bypass, set `G1_ENV=development` and
`G1_AUTH_MODE=disabled` only on a local machine and restart the backend. The
bypass is ignored when `G1_ENV=production` (the default). Do not use it on a
network-facing robot.
