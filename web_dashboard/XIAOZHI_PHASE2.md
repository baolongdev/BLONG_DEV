# Xiaozhi Phase 2 — Voice Gateway

Phase 2 adds a real browser-to-FastAPI-to-Xiaozhi audio path. The browser uses
an `AudioWorklet` and sends PCM16 frames to the backend. The backend resamples
to 16 kHz mono, groups 60 ms frames, encodes them with the system `libopus`,
and sends raw Opus binary frames on the existing Xiaozhi protocol connection.
Server Opus frames are decoded in-process and returned to the browser as PCM16
for scheduled Web Audio playback.

## Runtime requirements

Install the native codec on the deployment host:

```bash
sudo apt-get install libopus0 libopus-dev
```

The Python dependencies already include NumPy and `websockets`. The Opus
codec is intentionally not a fake/base64 implementation and does not start a
new subprocess per frame.

## Browser flow

1. Create or select a saved Xiaozhi profile.
2. Connect and wait for protocol `READY`.
3. Click `Start microphone` and grant browser permission.
4. The audio WebSocket sends `configure`, then `start`, followed by binary
   PCM16 data. `stop` and `abort` are text control messages.
5. The backend owns the single audio session for a profile and drops old
   output frames when its bounded queue is full.

Audio endpoints are under `/api/xiaozhi/profiles/{id}/audio/*`; the browser
audio stream is `/api/xiaozhi/profiles/{id}/audio/stream`. No Xiaozhi token is
sent to the browser.

## Verification

The native codec tests verify a non-silent PCM → Opus → PCM roundtrip and the
16 kHz/60 ms frame size. Live Xiaozhi connectivity remains environment
dependent: a configured reachable server and valid token/activation are
required before claiming a live `READY` voice session.

## Secure browser access

Microphone capture requires a secure browser context. Use HTTPS, such as
Tailscale Serve or an Nginx TLS reverse proxy, for non-localhost access. The
HTTP development URL is useful for UI checks but is not evidence that browser
microphone permission will work.
