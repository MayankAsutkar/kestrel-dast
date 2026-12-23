// One continuous OBS take of the v6 storyboard, with safe stop on any failure or Ctrl+C.
// mode 'record': final take → output/final-v6/Kestrel_Final_Live_Demo.{mkv,mp4,json}
// mode 'dryrun': same lifecycle, QA screenshots at checkpoints → output/final-v6/dry-run/
import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { basename, join } from 'node:path';
import { OUTPUT_DIR, LOG_FILE, REPO_DIR, loadConfig, log, sleep } from './config.mjs';
import { preflight } from './preflight.mjs';
import { launchEdge, connect, demoWindow, sessionState } from './browser.mjs';
import { connectObs, configureObs, describe, sourceSize, startRecording, stopRecording, monitor } from './obs.mjs';
import { Operator } from './cursor.mjs';
import { Presentation } from './presentation.mjs';
import { remux, probe } from './verification.mjs';

const cfg = loadConfig();
const FINAL_DIR = join(OUTPUT_DIR, 'final-v6');
const stamp = () => new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);

// OBS finalises the MKV for a moment after StopRecord returns; retry while the file is locked.
async function renameWhenReleased(from, to) {
  for (let i = 0; ; i++) {
    try { renameSync(from, to); return to; } catch (err) {
      if ((err.code !== 'EBUSY' && err.code !== 'EPERM') || i > 60) throw err;
      await sleep(500);
    }
  }
}

async function moveAside(file, folder, suffix = '') {
  mkdirSync(folder, { recursive: true });
  return renameWhenReleased(file, join(folder, basename(file).replace(/\.mkv$/, `${suffix}.mkv`)));
}

// Read-only viewer session from the private lab session file; never printed or shown on screen.
async function signInViewer(page) {
  if ((await sessionState(page)).authenticated) return 'existing';
  const docker = join(REPO_DIR, '.live-lab-local', 'docker');
  const active = JSON.parse(readFileSync(join(docker, 'active.json'), 'utf8')).session;
  const { viewer } = JSON.parse(readFileSync(join(docker, 'sessions', active, 'operator.json'), 'utf8'));
  const status = await page.evaluate(async (token) => (await fetch('/api/session', { method: 'POST', credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token }) })).status, viewer);
  if (status !== 200) throw new Error(`viewer sign-in failed: HTTP ${status}`);
  return 'viewer';
}

export async function runTake(mode) {
  log(`=== Kestrel v6 live demo — ${mode.toUpperCase()} — log ${LOG_FILE}`);
  mkdirSync(FINAL_DIR, { recursive: true });
  await launchEdge(`${cfg.productUrl}/landing.html`);
  const { page, context } = await connect();
  await page.goto(`${cfg.productUrl}/landing.html`, { waitUntil: 'load' });
  const cdp = await context.newCDPSession(page);
  await cdp.send('Network.clearBrowserCache');
  log(`console session: ${await signInViewer(page)}`);

  const pf = await preflight({ requireBaseline: true });
  if (!pf.ok) throw new Error('Preflight failed; nothing was recorded');

  await page.goto(`${cfg.productUrl}/landing.html`, { waitUntil: 'load' });
  await page.evaluate(() => document.fonts.ready);
  await sleep(2000);
  const win = await demoWindow(page);
  const op = new Operator(page, win.hwnd, await page.title());
  await op.ensureForeground().catch(() => {});
  await op.calibrate();
  await page.evaluate(() => scrollTo({ top: 0, behavior: 'instant' }));
  await op.park();

  const obs = await connectObs();
  await configureObs(obs, win.title);
  const obsConfig = await describe(obs);
  await sleep(1500);
  const size = await sourceSize(obs);
  if (size.width !== cfg.video.width || size.height !== cfg.video.height) {
    throw new Error(`OBS window capture is ${size.width}x${size.height}; expected the full-screen Edge window at ${cfg.video.width}x${cfg.video.height}`);
  }
  log(`OBS capturing Edge window at ${size.width}x${size.height} (${obsConfig.encoder} ${obsConfig.quality} ${obsConfig.format} @ ${obsConfig.fps} fps)`);

  const samples = [];
  let recordingPath = null;
  let stopping = false;
  let stoppedAt = null;
  const stopSafely = async () => {
    if (stopping) return recordingPath;
    stopping = true;
    try { recordingPath = await stopRecording(obs); stoppedAt = new Date().toISOString(); } catch (err) { log(`could not stop OBS: ${err.message}`); }
    return recordingPath;
  };
  const onSignal = async () => { log('Interrupted — stopping OBS safely'); const p = await stopSafely(); if (p) await moveAside(p, join(FINAL_DIR, 'failed'), '_INTERRUPTED'); process.exit(130); };
  process.once('SIGINT', onSignal);
  process.once('SIGTERM', onSignal);

  const shots = [];
  const show = new Presentation(op, page, { mode, onShot: (id, title) => shots.push({ id, title, at: Date.now() }) });
  await startRecording(obs);
  const startedAt = Date.now();
  const stopMonitor = monitor(obs, samples);
  let finalState = null;
  let failure = null;
  try {
    finalState = await show.run();
  } catch (err) {
    failure = err;
    log(`TAKE FAILED: ${err.stack || err.message}`);
  } finally {
    stopMonitor();
    await stopSafely();
    process.removeListener('SIGINT', onSignal);
    process.removeListener('SIGTERM', onSignal);
  }
  const offset = (iso) => (iso ? (Date.parse(iso) - startedAt) / 1000 : null);
  const report = {
    mode, obs_started_at: new Date(startedAt).toISOString(), obs_stopped_at: stoppedAt,
    wallSeconds: stoppedAt ? (Date.parse(stoppedAt) - startedAt) / 1000 : null,
    scenes: shots.map(s => ({ id: s.id, title: s.title, at: new Date(s.at).toISOString(), offsetSeconds: (s.at - startedAt) / 1000 })),
    checkpoints: show.checkpoints.map(c => ({ ...c, offsetSeconds: offset(c.at) })),
    deployments: [show.v2, show.v3].filter(Boolean).map(r => ({
      revision: r.run.revision, run_id: r.run.run_id, received_at: r.run.received_at, received_offset: offset(r.run.received_at),
      completed_at: r.run.completed_at, completed_offset: offset(r.run.completed_at), status: r.run.status, outcome: r.run.outcome,
      findings_confirmed: r.run.confirmed, findings_resolved: r.run.resolved, total_run_ms: r.run.total_run_ms,
      change_to_finding_ms: r.run.change_to_finding_ms, retest_ms: r.run.retest_ms, warden_requests: r.run.requests,
      running_state_observed_on_screen: r.sawRunning })),
    expected_final: { revision: 'lab-rev-3', status: 'completed', outcome: 'secure', findings: 7, open: 0, resolved: 7 },
    observed_final: finalState && { latest: finalState.runs[0], runs: finalState.runs, findings: finalState.findings },
    coverage: show.coverage, browser_errors: show.errors, failure: failure ? String(failure.message) : null,
    obs: { config: obsConfig, samples }, recording: recordingPath, preflight: pf.checks,
  };
  if (!recordingPath) throw failure || new Error('OBS produced no recording');

  if (failure) {
    report.recording = await moveAside(recordingPath, join(FINAL_DIR, 'failed'), `_${mode.toUpperCase()}_FAILED`);
    writeFileSync(report.recording.replace(/\.mkv$/, '.json'), JSON.stringify(report, null, 2));
    log(`Failed take preserved at ${report.recording}`);
    throw failure;
  }

  let mkv;
  if (mode === 'dryrun') {
    mkv = await moveAside(recordingPath, join(FINAL_DIR, 'dry-run'));
  } else {
    const finalMkv = join(FINAL_DIR, 'Kestrel_Final_Live_Demo.mkv');
    for (const ext of ['mkv', 'mp4', 'json']) {
      const f = join(FINAL_DIR, `Kestrel_Final_Live_Demo.${ext}`);
      if (existsSync(f)) { mkdirSync(join(FINAL_DIR, 'previous'), { recursive: true }); await renameWhenReleased(f, join(FINAL_DIR, 'previous', `Kestrel_Final_Live_Demo_${stamp()}.${ext}`)); }
    }
    mkv = await renameWhenReleased(recordingPath, finalMkv);
  }
  report.recording = mkv;
  const mp4 = mkv.replace(/\.mkv$/, '.mp4');
  await remux(mkv, mp4);
  report.mp4 = mp4;
  report.probe = await probe(mp4);
  writeFileSync(mkv.replace(/\.mkv$/, '.json'), JSON.stringify(report, null, 2));
  log(`Take complete: ${mp4} (${report.probe.width}x${report.probe.height} @ ${report.probe.measuredFps} fps, ${report.probe.duration.toFixed(1)} s)`);
  return report;
}
