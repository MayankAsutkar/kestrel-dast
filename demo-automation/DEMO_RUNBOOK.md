# Kestrel live demo — runbook

This automation records a continuous, real-time product demonstration. A visible, full-screen Microsoft
Edge window is driven with native Windows mouse and keyboard input, and OBS Studio records that window
from start to finish. Nothing is screenshotted, mocked or stitched together.

## How it works

| Part | Implementation |
|---|---|
| Browser | Real Edge (`msedge.exe`), full-screen, dedicated profile in `.edge-profile/` (git-ignored) |
| DOM access | `playwright-core` attaches over local CDP (port 9333) only to find elements, read their layout and wait for application state |
| Input | Native Win32 calls through `koffi`: `SetCursorPos` on cubic-Bézier minimum-jerk paths, real left-button down/up, wheel scrolling, per-character key presses |
| Coordinate mapping | Measured, not assumed: the cursor is moved to two screen points, and the page's own `mousemove` events give scale and origin. A third point is then checked to within 1.5 CSS px. This accounts for 125 % Windows scaling, zoom and window position |
| Click feedback | Real `mousedown` events in the page trigger a small 340 ms ripple (pointer-events: none; it changes no application state) |
| Recording | OBS 33, dedicated `KestrelDemo` profile and scene collection. Window capture (Windows Graphics Capture) of the Edge window only, with the cursor. 1920×1080 at 60 fps, NVENC H.264, "Indistinguishable" quality, MKV. Edge application audio only, no microphone |
| Post | FFmpeg stream-copy remux to MP4 (`+faststart`), then FFprobe plus a full decode pass. No frame extraction |
| Safety | Input is sent only while the demo Edge window is in the foreground (otherwise it refocuses that window or aborts). OBS is always stopped on failure or Ctrl+C. Failed takes are kept in `output/failed/` |

## Commands (run from `demo-automation/`)

```powershell
npm run demo:setup     # one-time: verify tools, enable authenticated obs-websocket, create OBS profile/scene
npm run demo:browser   # open the demo Edge window on /#/login — sign in with Google manually
npm run demo:check     # preflight: workspace, Docker, health, auth, baseline, OBS, display, disk
npm run demo:rehearse  # full recorded rehearsal WITHOUT consuming V2/V3 (output/rehearsal/)
npm run demo           # final take, including live V2 and V3 (output/Kestrel_Full_Live_Demo.*)
npm run demo:verify    # FFprobe + decode check, writes DEMO_VERIFICATION.md
```

`npm run demo -- --manual-transitions` stops at each V2/V3 checkpoint, with recording still running, until
you run `.\integration\live_lab\docker-demo.ps1 v2` (or `v3`) yourself.

## Recording procedure

1. The lab must be running: `curl.exe -s http://127.0.0.1:8112/health` should include `"ready":true`.
2. The Product must have Google sign-in enabled (`/api/meta` reports `google_auth_enabled: true`). If it
   doesn't, run `python .live-lab-local\enable-google.py` from the repo root.
3. Run `npm run demo:browser` and sign in with Google in the full-screen Edge window. Sessions last 1 hour
   from sign-in. A rehearsal plus the final take needs about 15 minutes.
4. Close every other Edge window. Preflight refuses to start if more than one is open, so capture can't
   pick the wrong one. Chrome, Brave and other apps are never captured.
5. `npm run demo:check` must report all checks as PASS, with the lab revision state at
   `lab-rev-1:completed:secure · 0 findings (baseline)`.
6. Optionally run `npm run demo:rehearse`. It does not touch V2/V3.
7. Run `npm run demo` and keep your hands off the mouse and keyboard until it prints `Final MP4`.
8. Run `npm run demo:verify`.

## Recovery

| Problem | Action |
|---|---|
| Preflight: not at baseline (V2/V3 already used) | V2/V3 are single-use per lab session. Start a fresh session, which keeps the old session's evidence and audit: `.\integration\live_lab\docker-demo.ps1 stop`, then `.\integration\live_lab\docker-demo.ps1 start`, then `python .live-lab-local\enable-google.py`, then sign in again with `npm run demo:browser` |
| Preflight: not signed in / session expired | `npm run demo:browser` and sign in again |
| Preflight: multiple Edge windows | Close your other Edge windows. The demo window uses its own profile |
| Take failed mid-way | OBS was stopped automatically and the partial file is in `output/failed/` with a `.json` report. Fix the cause, restore the baseline if V2/V3 were already used, then rerun `npm run demo` |
| Cursor misaligned | Calibration aborts the take before recording if the error is more than 1.5 CSS px. Keep Edge full-screen (F11) and at 100 % zoom |
| OBS WebSocket unavailable | `npm run demo:setup` (it closes and reconfigures OBS if needed) |
| Earlier successful take | Never overwritten. A new successful take moves it to `output/previous/` with a timestamp |

## Files

| Path | Content | In Git |
|---|---|---|
| `scripts/` | Automation source | yes |
| `config.example.json` | Optional overrides (copy to `config.local.json`) | yes |
| `config.local.json` | Generated OBS WebSocket password and local overrides | **no** |
| `.edge-profile/` | Demo Edge profile, including the signed-in session cookie | **no** |
| `output/`, `logs/`, `node_modules/` | Recordings, take reports, logs, dependencies | **no** |
