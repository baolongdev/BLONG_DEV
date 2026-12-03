# Commit 2 Security Test Report

## Scope

This report covers the server-side session boundary, CSRF validation, CORS
allowlist, sensitive stream protection, microphone WebSocket authentication,
frontend token removal, and Nginx proxy compatibility.

## Verified changes

- `G1_ROBOT_TOKEN` is not referenced by frontend source or build output.
- Browser controls use session cookie + CSRF + operator lease.
- Invalid or revoked sessions do not reach control handlers.
- Login requires server-side credentials; production uses an Argon2id hash.
- Session storage is SQLite and shared across backend workers using the same DB.
- Sensitive SSE/MJPEG GET endpoints require authentication.
- WebSocket checks session, CSRF, operator lease and Origin before `accept()`.
- CORS uses exact configured origins and credentialed requests.
- Nginx has dedicated MJPEG and WebSocket proxy settings.

## Test results

Targeted security tests: **7 passed**.

The prior security/operator tests remain passing: **16 passed** when combined
with the operator-lock suite.

Full backend suite: **406 passed, 19 failed**. The 19 failures match the
previous unrelated baseline categories; the additional passing tests are the
security regression tests. Frontend Vitest: **100 passed, 3 failed**, the same
TooltipProvider failures as baseline. Frontend lint and production build pass
with the two existing lint warnings. Python compilation and `git diff --check`
pass. Nginx syntax validation was not available because `nginx` is not
installed in this environment. No robot was connected or commanded.

## Deployment configuration

```bash
export G1_ROBOT_TOKEN='server-only-secret'
export G1_OPERATOR_USERNAME='operator'
export G1_OPERATOR_PASSWORD_HASH='argon2id-hash'
export G1_SESSION_DB='/var/lib/g1-dashboard/sessions.sqlite3'
export G1_ALLOWED_ORIGINS='https://dashboard.example.internal'
export G1_COOKIE_SECURE=1
```

Do not commit these values. The Argon2 package must be installed from
`backend/requirements.txt` before password-hash authentication is enabled.
