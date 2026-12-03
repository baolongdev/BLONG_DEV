# Xiaozhi Phase 3 — Provisioning and activation

Phase 3 adds manual/OTA profile mode, server-side OTA bootstrap, activation
state, bounded connection verification and operator-facing diagnostics.

OTA uses the configured device network interface's real MAC as `Device-Id`
and the stable profile `Client-Id` in request headers. It accepts validated JSON configuration only. Firmware is
never downloaded or installed. MQTT-only responses are reported unsupported
because this dashboard currently implements WebSocket transport.

Activation challenges are not forged. A challenge requiring an ESP32
eFuse/HMAC proof is shown as `UNSUPPORTED_HARDWARE_ACTIVATION`; a code-based
flow remains `WAITING_FOR_USER` until the server confirms it.

Outbound OTA and WebSocket URLs are validated for scheme, credentials, DNS,
redirects and private/metadata destinations. Local/private destinations are
allowed only in explicit development mode or with:

```bash
export G1_XIAOZHI_ALLOW_PRIVATE_URLS=1
```

By default, `Device-Id` is read from `eth0`. Set
`G1_XIAOZHI_DEVICE_INTERFACE` to another interface (for example `wlan0`) when
that is the G1 development computer's intended identity. The same MAC is
synchronized into the profile before OTA provisioning and each WebSocket
connection. A missing or invalid interface MAC stops the flow rather than
falling back to a generated identity.

For browser voice, use HTTPS/WSS outside localhost. `getUserMedia` permission
is browser-controlled and cannot be enabled by backend code.

New endpoints:

```text
POST /api/xiaozhi/profiles/{id}/provision
GET  /api/xiaozhi/profiles/{id}/provision/status
GET  /api/xiaozhi/profiles/{id}/activation
POST /api/xiaozhi/profiles/{id}/activation/check
POST /api/xiaozhi/profiles/{id}/activation/cancel
POST /api/xiaozhi/profiles/{id}/connection/verify
GET  /api/xiaozhi/profiles/{id}/connection/diagnostics
```
