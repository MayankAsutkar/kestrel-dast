// Readiness checks before any take. Run directly: npm run demo:check
import { execFileSync } from 'node:child_process';
import { statfsSync } from 'node:fs';
import { OUTPUT_DIR, REPO_DIR, loadConfig, log } from './config.mjs';
import { connect, sessionState } from './browser.mjs';
import { connectObs, describe, launchObs } from './obs.mjs';
import * as native from './native.mjs';

const cfg = loadConfig();
const EXPECTED_BRANCH = 'feature/live-demo-v6';

async function json(url) {
  const r = await fetch(url, { signal: AbortSignal.timeout(4000) });
  if (!r.ok) throw new Error(`${url} → HTTP ${r.status}`);
  return r.json();
}

export async function preflight({ requireBaseline = true } = {}) {
  const checks = [];
  const check = async (name, fn) => {
    try { const detail = await fn(); checks.push({ name, ok: true, detail }); }
    catch (err) { checks.push({ name, ok: false, detail: err.message }); }
  };

  await check('workspace', () => {
    const top = execFileSync('git', ['rev-parse', '--show-toplevel'], { cwd: REPO_DIR, encoding: 'utf8' }).trim();
    const branch = execFileSync('git', ['branch', '--show-current'], { cwd: REPO_DIR, encoding: 'utf8' }).trim();
    if (branch !== EXPECTED_BRANCH) throw new Error(`branch is ${branch}, expected ${EXPECTED_BRANCH}`);
    return `${top} @ ${branch}`;
  });
  await check('docker lab containers', () => {
    const out = execFileSync('docker', ['ps', '--filter', 'label=com.docker.compose.project=kestrel-live-v5', '--format', '{{.Names}}|{{.Status}}'], { encoding: 'utf8' }).trim().split('\n').filter(Boolean);
    const up = out.filter(l => l.includes('|Up'));
    if (up.length < 8) throw new Error(`${up.length}/8 lab containers up`);
    return `${up.length} containers up`;
  });
  await check('controller health', async () => {
    const h = await json(cfg.controllerHealthUrl);
    if (h.ready !== true) throw new Error(`ready=${h.ready}`);
    return `ready=true, peers ${Object.entries(h.peers).map(([k, v]) => `${k}:${v}`).join(' ')}`;
  });
  await check('product meta', async () => {
    const m = (await json(`${cfg.productUrl}/api/meta`)).data;
    if (m.product_mode !== 'lab' || !m.controller.ready) throw new Error(`mode=${m.product_mode} controllerReady=${m.controller.ready}`);
    return `mode=lab, google_auth_enabled=${m.google_auth_enabled}`;
  });
  await check('display', () => {
    const s = native.screenSize();
    if (s.width !== cfg.video.width || s.height !== cfg.video.height) throw new Error(`screen ${s.width}x${s.height}, expected ${cfg.video.width}x${cfg.video.height}`);
    return `${s.width}x${s.height} physical`;
  });
  await check('disk space', () => {
    const s = statfsSync(OUTPUT_DIR);
    const gb = (s.bavail * s.bsize) / 1e9;
    if (gb < 10) throw new Error(`${gb.toFixed(1)} GB free`);
    return `${gb.toFixed(0)} GB free at output`;
  });

  let browser = null;
  await check('demo Edge window', async () => {
    const wins = native.edgeWindows();
    if (wins.length !== 1) throw new Error(`${wins.length} visible Edge windows; close other Edge windows so capture cannot pick the wrong one`);
    browser = await connect();
    return '1 window, CDP attached';
  });
  if (browser) {
    await check('authenticated session', async () => {
      const s = await sessionState(browser.page);
      if (!s.authenticated) throw new Error('not signed in — sign in with Google in the demo Edge window');
      return `signed in (${s.method})`;
    });
    await check('lab revision state', async () => {
      const state = await browser.page.evaluate(async () => {
        const runs = (await (await fetch('/api/lab/runs', { credentials: 'same-origin' })).json()).data;
        const findings = (await (await fetch('/api/lab/findings', { credentials: 'same-origin' })).json()).data;
        return { runs: runs.map(r => `${r.revision}:${r.status}:${r.detail?.verification?.outcome}`), findings: findings.length };
      });
      const baseline = state.runs.length === 1 && state.runs[0] === 'lab-rev-1:completed:secure' && state.findings === 0;
      if (requireBaseline && !baseline) throw new Error(`not at baseline: ${state.runs.join(', ')} · ${state.findings} findings`);
      return `${state.runs.join(', ')} · ${state.findings} findings${baseline ? ' (baseline)' : ''}`;
    });
    // CDP connection is left to drop with the process so the demo Edge window is never closed.
  }
  await check('OBS', async () => {
    await launchObs();
    const obs = await connectObs();
    const d = await describe(obs);
    const rec = await obs.call('GetRecordStatus');
    await obs.disconnect();
    if (d.profile !== cfg.obs.profile || d.canvas !== '1920x1080' || d.fps !== 60 || d.format !== 'mkv') throw new Error(JSON.stringify(d));
    if (rec.outputActive) throw new Error('OBS is already recording');
    return `${d.profile}/${d.collection} ${d.output}@${d.fps} ${d.encoder} ${d.quality} ${d.format}`;
  });

  for (const c of checks) log(`${c.ok ? 'PASS' : 'FAIL'}  ${c.name.padEnd(24)} ${c.detail}`);
  return { ok: checks.every(c => c.ok), checks };
}

if (process.argv[1] && process.argv[1].endsWith('preflight.mjs')) {
  const result = await preflight({ requireBaseline: !process.argv.includes('--any-state') });
  process.exit(result.ok ? 0 : 1);
}
