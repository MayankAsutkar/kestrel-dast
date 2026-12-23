# Kestrel demo — verification

Generated 2026-12-23T09:52:38.592Z by `npm run demo:verify` from FFprobe/FFmpeg output and the take report
(`output/Kestrel_Full_Live_Demo.json`). No frames or images were extracted.

## Files

| File | Size | Container | Duration |
|---|---|---|---|
| `D:\TBO\Prem-Workspace-20261204-194823\Kestrel-live-demo-v5\demo-automation\output\Kestrel_Full_Live_Demo.mp4` | 50.1 MiB | mov,mp4,m4a,3gp,3g2,mj2 | 8:13 (493.27 s) |
| `D:\TBO\Prem-Workspace-20261204-194823\Kestrel-live-demo-v5\demo-automation\output\Kestrel_Full_Live_Demo.mkv` | 49.5 MiB | matroska,webm | 8:13 (493.28 s) |

## Video stream (MP4)

| Property | Value |
|---|---|
| Codec | h264 (High), yuv420p |
| Resolution | 1920×1080, SAR 1:1, DAR 16:9 |
| Scan | progressive |
| Frame rate | 60 fps nominal; 29596 frames / 493.27 s = 60 fps measured |
| Bit rate | 0.9 Mb/s overall |
| Audio | aac 48000 Hz 2 ch (Edge application audio only; no microphone) |
| Full decode pass | clean — every frame decoded without error |

## OBS recording statistics (sampled every 5 s during the take)

| Metric | Value |
|---|---|
| Samples | 98 |
| Encoder output frames | 29143 |
| Frames skipped by encoder | 0 (0.00 %) |
| Frames missed by renderer | 0 |
| Average CPU | 1.1 % |
| Take wall-clock | 8:13 |

## Checks

| Check | Result |
|---|---|
| MP4 exists and is decodable | PASS |
| Valid H.264/HEVC video stream | PASS |
| Resolution 1920x1080 | PASS |
| Progressive scan | PASS |
| Frame rate ~60 fps | PASS |
| Sensible duration (4–10 min) | PASS |
| MKV and MP4 durations agree | PASS |
| Recording completed without failure | PASS |
| V1 baseline presented | PASS |
| V2 deployment presented | PASS |
| V3 deployment presented | PASS |

## Revision coverage recorded during the take

- Final call-to-action: 
- Baseline lab-rev-1: completed · secure · 0 findings (verified via API and on screen)
- Live V2 deployment observed: lab-rev-2 · completed · violation · 7 findings (7 open, 0 resolved)
- Findings list (V2): verified findings with severity, status, evidence; live search
- Activity Timeline (V2): run boundaries and Warden dispatch receipts
- Live V3 deployment observed: lab-rev-3 · completed · secure · 7 findings (0 open, 7 resolved)
- Findings after V3: status and latest revision updated by the retest
- Revision comparison for one finding: lab-rev-2 open → lab-rev-3 resolved
- Final verified state: latest lab-rev-3 · completed · secure; runs: lab-rev-3:completed:secure, lab-rev-2:completed:violation, lab-rev-1:completed:secure

## Shot timeline

| Offset | Shot |
|---|---|
| 0:00 | 01 — Premium opening — landing page |
| 1:39 | 02 — Enter the product |
| 1:44 | 03 — Command Center — lab-rev-1 baseline |
| 2:16 | 04 — Core features on the baseline |
| 3:21 | 05 — V2 live deployment |
| 5:00 | 06 — V3 fix and retest |
| 6:41 | 07 — Reporting and product depth |
| 7:55 | 08 — Final overview |

Page errors during take: none
