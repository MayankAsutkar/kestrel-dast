# Local Edge lab measurement

Measured on 2026-12-12 at 06:29 UTC with headless Microsoft Edge, a 1440 × 900 viewport, local Product and standalone synthetic Controller fixture. These are local lab observations, not real-user Web Vitals or production performance claims. The raw capture is in `lab-metrics.json`.

| Measure | Observed | Interpretation |
| --- | ---: | --- |
| Largest Contentful Paint | 300 ms | Local loopback, warm machine; below the 2.5 s target in this lab only. |
| Cumulative Layout Shift | 0.0065 | Below the 0.1 target in this lab. |
| Interaction to Next Paint | Not established | No qualifying Event Timing duration was reported for the sampled click. The 81 ms click-to-assert time includes Playwright automation and is not INP. |
| Animation callback rate | 144 frames/s | Browser `requestAnimationFrame` sampling over two seconds; does not prove stable physical display FPS under load. |
| Click to asserted UI state | 81 ms | One architecture-selection interaction, including automation overhead. |
| JavaScript transfer | 630,944 B | Includes the procedural Three.js visual bundle. |
| 3D bundle on disk | 605,533 B | Procedural geometry; no external GLB or textures. |
| JavaScript heap | 7.72 MB | Chromium `performance.memory` sample after the landing page loaded. |
| Main-thread task duration | 0.515 s | CDP `TaskDuration` delta over the sampled animation and click period; not total machine CPU use. |
| DOM nodes | 1,514 | CDP count after the page loaded. |
| Browser console errors | 0 | Captured during the measurement. |
| Failed requests | 0 | Captured during the measurement. |

Three.js visualizations are lazy mounted, suspended when offscreen, and their WebGL contexts and geometry are released on unmount. The public graph's 3D context is released when switching to 2D. Mobile and reduced-motion users retain static or CSS-based alternatives. The CSS API city is a lightweight isometric visualization without another WebGL context.

The browser sweep covers 1920 × 1080, 1440 × 900, 1024 × 768, 768 × 1024, and 390 × 844. No horizontal page overflow or page errors were observed in those Edge runs. This does not replace testing on physical mobile hardware or under network throttling.
