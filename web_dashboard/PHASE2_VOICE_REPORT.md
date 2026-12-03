# Phase 2 implementation report

## Implemented

- Native `libopus` encoder/decoder wrapper using `ctypes`.
- PCM16 mono resampling with input-rate validation.
- 16 kHz, mono, 60 ms upstream framing (960 samples / 1920 PCM bytes).
- Shared Xiaozhi connection manager audio lifecycle; no second Xiaozhi socket
  is created per browser request.
- Bounded browser audio queue, one audio owner per profile, dropped-frame and
  codec metrics.
- `listen/start`, `listen/stop`, `abort`, STT/TTS event forwarding and decoded
  downstream PCM playback.
- Browser AudioWorklet microphone capture and Web Audio scheduled playback.
- `/xiaozhi` voice controls, conversation transcript and real metrics panel.

## Verification performed

```text
PYTHONPATH=backend pytest -q backend/tests/test_xiaozhi.py backend/tests/test_xiaozhi_audio.py
6 passed
python -m compileall -q backend
frontend npm run lint
frontend npm run build
```

The production build includes `/xiaozhi` and the public capture worklet.

## Not verified

No live Xiaozhi endpoint/token was configured in this workspace, so a real
server `READY`, STT, TTS and activation flow is **not claimed**. The existing
camera-worker failure in the broader backend suite is an environment baseline
issue and was not changed by this phase.

## Limitations

- Production authenticated browser WebSocket use must supply the dashboard's
  session/CSRF/operator WebSocket credentials; development `make start` keeps
  the repository's explicit auth-disabled mode.
- The browser playback path is PCM over the authenticated gateway; only the
  gateway-to-Xiaozhi and Xiaozhi-to-gateway transport uses raw Opus.
- Direct Unitree robot microphone routing and MCP tools remain outside Phase 2.
