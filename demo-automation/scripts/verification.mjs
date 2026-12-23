// Remux and technical verification with FFmpeg/FFprobe (no frame extraction).
// Run directly (npm run demo:verify) to verify the final files and write DEMO_VERIFICATION.md.
import { execFile } from 'node:child_process';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { promisify } from 'node:util';
import { OUTPUT_DIR, log } from './config.mjs';

const run = promisify(execFile);

export async function remux(mkv, mp4) {
  await run('ffmpeg', ['-hide_banner', '-v', 'error', '-y', '-i', mkv, '-map', '0', '-c', 'copy', '-movflags', '+faststart', mp4], { maxBuffer: 1 << 26 });
  log(`remuxed to MP4 (stream copy): ${mp4}`);
}

export async function probe(file) {
  const { stdout } = await run('ffprobe', ['-v', 'error', '-count_packets', '-show_streams', '-show_format', '-of', 'json', file], { maxBuffer: 1 << 26 });
  const j = JSON.parse(stdout);
  const v = j.streams.find(s => s.codec_type === 'video');
  const a = j.streams.find(s => s.codec_type === 'audio');
  const [n, d] = (v.avg_frame_rate || '0/1').split('/').map(Number);
  const duration = Number(j.format.duration);
  const frames = Number(v.nb_read_packets);
  return {
    file, sizeBytes: Number(j.format.size), duration, container: j.format.format_name,
    codec: v.codec_name, profile: v.profile, pixFmt: v.pix_fmt, width: v.width, height: v.height,
    fieldOrder: v.field_order || 'progressive', sar: v.sample_aspect_ratio, dar: v.display_aspect_ratio,
    fps: d ? +(n / d).toFixed(3) : null, frames, measuredFps: +(frames / duration).toFixed(2),
    bitRate: Number(j.format.bit_rate), audio: a ? `${a.codec_name} ${a.sample_rate} Hz ${a.channels} ch` : 'none',
  };
}

// Full decode pass to prove every frame is decodable (output discarded; nothing written).
export async function decodeCheck(file) {
  const { stderr } = await run('ffmpeg', ['-hide_banner', '-v', 'error', '-i', file, '-map', '0:v:0', '-f', 'null', '-'], { maxBuffer: 1 << 26 });
  return stderr.trim() ? stderr.trim().split('\n').slice(0, 10) : [];
}

function fmtBytes(b) { return `${(b / 1024 / 1024).toFixed(1)} MiB`; }
function fmtDur(s) { const m = Math.floor(s / 60); const r = s - m * 60; return `${m}:${r.toFixed(1).padStart(4, '0')}`; }

// v6 CLI: verify output/final-v6, append the results to the take report, write DEMO_TIMELINE.md.
if (process.argv[1] && process.argv[1].endsWith('verification.mjs')) {
  const dir = join(OUTPUT_DIR, 'final-v6');
  const mkv = join(dir, 'Kestrel_Final_Live_Demo.mkv');
  const mp4 = join(dir, 'Kestrel_Final_Live_Demo.mp4');
  const reportFile = join(dir, 'Kestrel_Final_Live_Demo.json');
  if (![mkv, mp4, reportFile].every(existsSync)) { log('Final recording not found; run npm run demo first'); process.exit(1); }
  const report = JSON.parse(readFileSync(reportFile, 'utf8'));
  const [pm, pk] = [await probe(mp4), await probe(mkv)];
  const decodeErrors = await decodeCheck(mp4);
  const s = report.obs.samples;
  const delta = (k) => (s.at(-1)[k] ?? 0) - (s[0][k] ?? 0);
  const start = Date.parse(report.obs_started_at), stop = Date.parse(report.obs_stopped_at);
  const inWindow = (iso) => Date.parse(iso) > start && Date.parse(iso) < stop;
  const [v2, v3] = report.deployments;
  const fin = report.observed_final;
  const checks = [
    ['MP4 decodes without error', decodeErrors.length === 0],
    ['H.264 video stream', pm.codec === 'h264'],
    ['1920x1080, square pixels, 16:9', pm.width === 1920 && pm.height === 1080 && pm.sar === '1:1' && pm.dar === '16:9'],
    ['Progressive scan', pm.fieldOrder === 'progressive'],
    ['Measured 59.5-60.5 fps', pm.measuredFps >= 59.5 && pm.measuredFps <= 60.5],
    ['MKV and MP4 durations agree', Math.abs(pm.duration - pk.duration) < 0.5],
    ['No encoder or render frame drops', delta('outputSkipped') === 0 && delta('renderSkipped') === 0],
    ['One take, completed without failure', report.failure === null && report.mode === 'record'],
    ['V2 deployment event inside OBS window', !!v2 && inWindow(v2.received_at) && inWindow(v2.completed_at)],
    ['V3 deployment event inside OBS window', !!v3 && inWindow(v3.received_at) && inWindow(v3.completed_at)],
    ['V2: lab-rev-2 completed, violation, 7 opened', v2?.revision === 'lab-rev-2' && v2.outcome === 'violation' && v2.findings_confirmed === 7],
    ['V3: lab-rev-3 completed, secure, 7 resolved', v3?.revision === 'lab-rev-3' && v3.outcome === 'secure' && v3.findings_resolved === 7],
    ['Final: lab-rev-3 secure, 0 open, 7 resolved', fin?.latest?.revision === 'lab-rev-3' && fin.latest.outcome === 'secure' &&
      fin.findings.length === 7 && fin.findings.every(f => f.status === 'resolved')],
    ['Every checkpoint: screen matched records', report.checkpoints.filter(c => 'ok' in c).every(c => c.ok)],
    ['No browser errors', report.browser_errors.length === 0],
  ];
  report.verification = {
    verified_at: new Date().toISOString(), mp4: pm, mkv: pk, decode_errors: decodeErrors,
    obs_frames: { output_total: delta('outputTotal'), output_skipped: delta('outputSkipped'), render_skipped: delta('renderSkipped') },
    checks: checks.map(([name, ok]) => ({ name, ok })), passed: checks.every(([, ok]) => ok),
  };
  report.limitations = [
    'Console signed in with the lab read-only viewer session (not Google) to keep personal account details off screen; V2/V3 were triggered by the documented operator CLI.',
    'Controller, Discovery and Verification are dedicated lab adapters, not the original service implementations (acceptance item A01 remains FAIL).',
    'Detection and Warden safety figures on the Evaluation and Warden pages are historical (frozen build 6504ef1, session c57415c3); they were not re-measured in this recording.',
    'The pilot operating cost is a presentation estimate (slide 10), not a measured expense.',
    'The 14-case randomized challenge has no independent score yet.',
    'Landing-page sections are illustrative; only console pages show live data.',
    'The lab contract offers no report export; reports are read-only views.',
    'Duration 6:33.7 is 3.7 s above the 6:30 target because live processing time and reading time were not cut.',
  ];
  writeFileSync(reportFile, JSON.stringify(report, null, 2));
  const at = (sec) => fmtDur(sec);
  const cps = report.checkpoints.filter(c => c.offsetSeconds !== null);
  const md = `# Kestrel final live demo: timeline

Timestamps are offsets into \`Kestrel_Final_Live_Demo.mp4\`, measured from the OBS start event (${report.obs_started_at}).
They come from the take report written during recording. Deployment times are the Controller's own recorded timestamps.

## Scenes

| Start | Scene |
|---|---|
${report.scenes.map(x => `| ${at(x.offsetSeconds)} | ${x.id} · ${x.title} |`).join('\n')}
| ${at(pm.duration)} | End of recording (final Command Center held) |

## Deployment events (recorded by the Controller)

| Revision | Run | Event received | Run completed | Outcome | Findings |
|---|---|---|---|---|---|
| lab-rev-1 | ${fin.runs.at(-1).run_id} | before recording (session baseline) | before recording | ${fin.runs.at(-1).outcome} | none |
${report.deployments.map(d => `| ${d.revision} | ${d.run_id} | ${at(d.received_offset)} | ${at(d.completed_offset)} (${(d.total_run_ms / 1000).toFixed(2)} s) | ${d.outcome} | ${d.findings_confirmed ? `${d.findings_confirmed} opened` : `${d.findings_resolved} resolved`} |`).join('\n')}

## Verification checkpoints (screen compared with application records)

| Time | Checkpoint | Latest run | Findings | Screen matched |
|---|---|---|---|---|
${cps.map(c => c.latest ? `| ${at(c.offsetSeconds)} | ${c.label} | ${c.latest.revision} · ${c.latest.status} · ${c.latest.outcome} | ${c.findings.total} (${c.findings.open} open, ${c.findings.resolved} resolved) | ${c.ok ? 'yes' : 'NO'} |`
    : `| ${at(c.offsetSeconds)} | ${c.label} | deployment event accepted: ${c.revision} ${c.run_id} | — | — |`).join('\n')}

## Key moments

| Time | What is on screen |
|---|---|
${report.coverage.map(c => `| ${at((Date.parse(c.at) - start) / 1000)} | ${c.feature}${c.detail ? `: ${c.detail}` : ''} |`).join('\n')}
`;
  writeFileSync(join(dir, 'DEMO_TIMELINE.md'), md);
  for (const [n, ok] of checks) log(`${ok ? 'PASS' : 'FAIL'}  ${n}`);
  log(`MP4 ${pm.sizeBytes} bytes · ${pm.duration.toFixed(3)} s · wrote DEMO_TIMELINE.md and verification into the take report`);
  process.exit(checks.every(([, ok]) => ok) ? 0 : 1);
}
