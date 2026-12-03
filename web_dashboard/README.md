# Unitree G1 Web Dashboard

Monitor dashboard for Unitree G1 29-DOF robot: real-time sensor data (motor/IMU), 3D pose viewer (FK skeleton + URDF/STL model), camera stream, and motor charts.

Trang `/arm-ik` cho phép chọn tay trái/phải, đặt target XYZ hoặc pose 6D,
xem nghiệm inverse kinematics trên model 3D và gửi pose đồng bộ tới arm SDK.

- **Frontend**: Next.js 14 (App Router, static export) + React 18 + `@react-three/fiber`/`drei` + Zustand + Tailwind.
- **Backend**: FastAPI with SSE (`/stream`), reads binary C++ DDS sensor data.

## Structure

```
web_dashboard/
├── frontend/              # Next.js app
│   ├── app/              # routes (/, /pose)
│   └── src/
│       ├── components/   # common + ui (shadcn-style)
│       ├── core/         # robot (FK, joints, store, SSE), theme, i18n
│       ├── features/     # dashboard, pose (scene 3D: core/robot/overlays/lib)
│       └── lib/          # utilities
├── backend/              # FastAPI (read-only monitoring, no robot control)
│   ├── server.py         #   app factory + entrypoint
│   ├── config.py         #   paths, iface detection
│   ├── api/              #   routes: pages · sensors_api (SSE + sensor endpoints)
│   ├── drivers/          #   sensors (binary C++) · d435i_depth · perception_sensors
│   └── tests/
├── docs/                 # reports: backend/ + frontend/ (core-robot, pose, visual-model…)
├── .github/workflows/    # CI (lint + test + build)
└── .githooks/            # blocks commit/push to main
```

## Getting Started

```bash
make setup                         # enable git hooks + install deps (once)
```

### Frontend

```bash
cd frontend
npm run dev                        # http://localhost:3001
npm run build                      # export to frontend/out/ (served by FastAPI)
```

### Backend (sensor data)

```bash
python backend/server.py eth0 --port 8080
# binary: ../build/bin/g1_read_sensors_example  (or set G1_SENSOR_BIN)
```

### Control API security

Mutating `/api/*` requests require an authenticated operator session and a
per-tab operator lease. The robot credential remains backend-only. Configure
both secrets outside the repository before exposing the backend:

```bash
export G1_ROBOT_TOKEN='set-a-secret-outside-the-repository'
export G1_OPERATOR_USERNAME='operator'
export G1_OPERATOR_PASSWORD_HASH='argon2id-hash-generated-outside-the-repository'
export G1_COOKIE_SECURE=1

`make start` loads server-only variables from a local, ignored `.env` file when
present. Copy `.env.example` to `.env`, replace all placeholder values, and do
not commit the file. Without these production values the backend intentionally
stops during startup instead of running anonymously.
export G1_ALLOWED_ORIGINS='https://dashboard.example.internal'
```

The browser receives only an HttpOnly session cookie and a CSRF cookie; it must
never receive `G1_ROBOT_TOKEN`. Emergency stop remains available without the
operator lease so it cannot be blocked by a disconnected browser tab, but it is
still an explicitly exposed control endpoint and must be network-restricted.
For local HTTP development, set `G1_COOKIE_SECURE=0`. The authentication
bypass is accepted only when `G1_ENV=development` or `G1_ENV=test`.

For local HTTP development, set `G1_COOKIE_SECURE=0`. If Argon2 is not
available yet, the explicitly opt-in fallback is
`G1_ALLOW_PLAINTEXT_OPERATOR_PASSWORD=1` together with
`G1_OPERATOR_PASSWORD`; never use that fallback in production. Do not set
`G1_AUTH_MODE=disabled` is ignored when `G1_ENV=production` (the default).

## Testing

```bash
cd frontend && npm run lint && npm run test:run && npm run build
pytest backend/tests
```

## Xiaozhi Virtual Device

The `/xiaozhi` page manages server-side Xiaozhi profiles. OTA and WebSocket v1
use the profile's persisted `Device-Id` and stable `Client-Id`. Set
`G1_XIAOZHI_DEVICE_ID` to pin a server-approved identity; otherwise the
configured network interface MAC is used only when creating a new profile.
`G1_XIAOZHI_DEVICE_INTERFACE` selects that interface (the development machine
here uses USB Wi-Fi `wlan0`). `make start-dev` loads `.env` so this identity is
also applied in development. Bearer tokens are encrypted in SQLite and never
returned to the browser. Configure `G1_XIAOZHI_SECRET_KEY` and a persistent
`G1_XIAOZHI_DB` path before saving profiles with tokens.

## Documentation

- [docs/backend/](./docs/backend/README.md) — backend reports: [config](./docs/backend/config.md) · [sensors](./docs/backend/sensors.md) · [server/SSE](./docs/backend/server.md).
- [docs/frontend/](./docs/frontend/README.md) — frontend reports: [core-robot](./docs/frontend/core-robot.md) · [dashboard](./docs/frontend/dashboard.md) · [pose-viewer](./docs/frontend/pose-viewer.md) · [visual-model (URDF/mesh/bone)](./docs/frontend/visual-model.md).
- [CONTRIBUTING.md](./CONTRIBUTING.md) — branch + commit rules + branch protection.

## Contributing

**Do not commit directly to `main`** — use `feature/*` → PR into `develop`. See CONTRIBUTING.md.

## Xiaozhi voice gateway

The `/xiaozhi` page supports a Phase 2 browser voice gateway using an
AudioWorklet and native `libopus`. Install `libopus0 libopus-dev` on the host;
see [XIAOZHI_PHASE2.md](XIAOZHI_PHASE2.md). A real Xiaozhi server profile and
valid credentials are required for live STT/TTS; mock/unit tests do not prove
live connectivity.
