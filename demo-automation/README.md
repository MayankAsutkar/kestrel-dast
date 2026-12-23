# Kestrel live demo automation

Records a continuous, real-time demonstration of the Kestrel live lab. Real Edge, native mouse and
keyboard input, and OBS window capture; no screenshots and no mocked data. See
[DEMO_RUNBOOK.md](DEMO_RUNBOOK.md) for setup, procedure and recovery,
[DEMO_COVERAGE.md](DEMO_COVERAGE.md) for what the latest take shows, and
[DEMO_VERIFICATION.md](DEMO_VERIFICATION.md) for its measured properties.

```powershell
npm install
npm run demo:setup; npm run demo:browser   # then sign in with Google
npm run demo:check; npm run demo:rehearse; npm run demo; npm run demo:verify
```

| Script | Role |
|---|---|
| `scripts/setup.mjs` | Tool check, authenticated obs-websocket, dedicated OBS profile and scene collection |
| `scripts/preflight.mjs` | Readiness checks (workspace, Docker, health, auth, baseline, OBS, display, disk) |
| `scripts/browser.mjs` | Full-screen Edge with a dedicated profile, plus a CDP attach for DOM inspection |
| `scripts/native.mjs` | Win32 cursor, click, wheel and key input (DPI-aware) |
| `scripts/cursor.mjs` | Bézier motion, calibration from real page events, reveal/hover/click/type/scroll |
| `scripts/obs.mjs` | OBS configuration, record start/stop, live statistics |
| `scripts/presentation.mjs` | The shot list (01–08), including the live V2/V3 checkpoints |
| `scripts/take.mjs` | One take: preflight, calibrate, record, present, stop safely, remux, report |
| `scripts/rehearsal.mjs` / `recording.mjs` | Entry points for rehearsal and the final take |
| `scripts/verification.mjs` | FFmpeg remux, FFprobe and decode check, `DEMO_VERIFICATION.md` |
