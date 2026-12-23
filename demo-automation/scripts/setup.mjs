// One-time setup: verify tools, enable authenticated obs-websocket, create the dedicated
// KestrelDemo OBS profile and scene collection. Existing OBS profiles/collections are untouched.
import { execFileSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { existsSync, readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { loadConfig, saveLocalConfig, log, sleep } from './config.mjs';
import { obsRunning, launchObs, connectObs, configureObs, describe } from './obs.mjs';

const cfg = loadConfig();
const WS_CONFIG = join(process.env.APPDATA, 'obs-studio', 'plugin_config', 'obs-websocket', 'config.json');

function version(cmd, args) {
  try { return execFileSync(cmd, args, { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }).split('\n')[0].trim(); }
  catch { return null; }
}

const tools = {
  node: process.version,
  ffmpeg: version('ffmpeg', ['-hide_banner', '-version']),
  ffprobe: version('ffprobe', ['-hide_banner', '-version']),
  docker: version('docker', ['version', '--format', '{{.Server.Version}}']),
  compose: version('docker', ['compose', 'version', '--short']),
  edge: existsSync(cfg.edgePath) ? cfg.edgePath : null,
  obs: existsSync(cfg.obsPath) ? cfg.obsPath : null,
};
for (const [k, v] of Object.entries(tools)) log(`${k.padEnd(8)} ${v || 'MISSING'}`);
const missing = Object.entries(tools).filter(([, v]) => !v).map(([k]) => k);
if (missing.length) {
  log(`Install missing tools first: ${missing.join(', ')} (winget: OBSProject.OBSStudio, Gyan.FFmpeg, Docker.DockerDesktop)`);
  process.exit(1);
}

// obs-websocket: enable with authentication; the password is generated here and kept only in
// the git-ignored config.local.json. OBS rewrites this file on exit, so OBS must be closed.
const ws = existsSync(WS_CONFIG) ? JSON.parse(readFileSync(WS_CONFIG, 'utf8')) : {};
const needsWs = !ws.server_enabled || !ws.auth_required || !cfg.obsPassword || ws.server_password !== cfg.obsPassword;
if (needsWs) {
  if (obsRunning()) {
    log('Closing OBS so its WebSocket settings can be updated…');
    try { execFileSync('taskkill', ['/IM', 'obs64.exe'], { stdio: 'ignore' }); } catch { /* checked below */ }
    for (let i = 0; i < 40 && obsRunning(); i++) await sleep(250);
    if (obsRunning()) { log('OBS is still open. Close OBS manually, then rerun npm run demo:setup.'); process.exit(1); }
  }
  const password = cfg.obsPassword || randomBytes(18).toString('base64url');
  mkdirSync(dirname(WS_CONFIG), { recursive: true });
  writeFileSync(WS_CONFIG, JSON.stringify({ ...ws, alerts_enabled: false, auth_required: true, first_load: false,
    server_enabled: true, server_password: password, server_port: cfg.obs.port }, null, 2));
  saveLocalConfig({ obsPassword: password });
  log('obs-websocket enabled with authentication (password stored in config.local.json, not printed)');
}

await launchObs();
const obs = await connectObs();
await configureObs(obs, 'KESTREL');
// Reload the profile once so the new recording parameters are applied to the output pipeline.
const { profiles } = await obs.call('GetProfileList');
const other = profiles.find(p => p !== cfg.obs.profile);
if (other) {
  await obs.call('SetCurrentProfile', { profileName: other });
  await sleep(800);
  await obs.call('SetCurrentProfile', { profileName: cfg.obs.profile });
  await sleep(800);
}
log(`OBS configured: ${JSON.stringify(await describe(obs))}`);
await obs.disconnect();
log('Setup complete. Next: npm run demo:browser (sign in), then npm run demo:check');
