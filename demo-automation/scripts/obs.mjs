// OBS Studio control over the authenticated local obs-websocket (v5) connection.
import { OBSWebSocket } from 'obs-websocket-js';
import { spawn, execFileSync } from 'node:child_process';
import { dirname } from 'node:path';
import { OUTPUT_DIR, loadConfig, log, sleep } from './config.mjs';

const cfg = loadConfig();

export function obsRunning() {
  const out = execFileSync('tasklist', ['/FI', 'IMAGENAME eq obs64.exe', '/NH'], { encoding: 'utf8' });
  return out.toLowerCase().includes('obs64.exe');
}

export async function launchObs() {
  if (obsRunning()) return;
  const child = spawn(cfg.obsPath, ['--profile', cfg.obs.profile, '--collection', cfg.obs.collection,
    '--minimize-to-tray', '--disable-updater', '--disable-shutdown-check', '--disable-missing-files-check'],
  { cwd: dirname(cfg.obsPath), detached: true, stdio: 'ignore' });
  child.unref();
  log('OBS launched (minimized to tray) with the dedicated KestrelDemo profile');
}

export async function connectObs({ retries = 40 } = {}) {
  const { obsPassword } = loadConfig();
  if (!obsPassword) throw new Error('No OBS WebSocket password in config.local.json; run npm run demo:setup');
  const obs = new OBSWebSocket();
  for (let i = 0; i < retries; i++) {
    try {
      await obs.connect(`ws://${cfg.obs.host}:${cfg.obs.port}`, obsPassword, { rpcVersion: 1 });
      return obs;
    } catch (err) {
      if (i === retries - 1) throw new Error(`OBS WebSocket unavailable: ${err.message}`);
      await sleep(500);
    }
  }
}

// OBS window identifiers are "title:class:exe" with ':' escaped as '#3A'.
const windowSpec = (title) => `${title.replace(/#/g, '#22').replace(/:/g, '#3A')}:Chrome_WidgetWin_1:msedge.exe`;

export async function configureObs(obs, windowTitle) {
  const { profiles, currentProfileName } = await obs.call('GetProfileList');
  if (!profiles.includes(cfg.obs.profile)) await obs.call('CreateProfile', { profileName: cfg.obs.profile });
  else if (currentProfileName !== cfg.obs.profile) await obs.call('SetCurrentProfile', { profileName: cfg.obs.profile });

  const { sceneCollections, currentSceneCollectionName } = await obs.call('GetSceneCollectionList');
  if (!sceneCollections.includes(cfg.obs.collection)) {
    await obs.call('CreateSceneCollection', { sceneCollectionName: cfg.obs.collection });
    await sleep(1500);
  } else if (currentSceneCollectionName !== cfg.obs.collection) {
    await obs.call('SetCurrentSceneCollection', { sceneCollectionName: cfg.obs.collection });
    await sleep(1500);
  }

  const { width, height, fps } = cfg.video;
  const video = await obs.call('GetVideoSettings');
  if (video.baseWidth !== width || video.baseHeight !== height || video.outputWidth !== width ||
      video.outputHeight !== height || video.fpsNumerator / video.fpsDenominator !== fps) {
    await obs.call('SetVideoSettings', { baseWidth: width, baseHeight: height, outputWidth: width, outputHeight: height,
      fpsNumerator: fps, fpsDenominator: 1 });
  }
  const params = [
    ['Output', 'Mode', 'Simple'],
    ['Output', 'FilenameFormatting', 'Kestrel_take_%CCYY-%MM-%DD_%hh-%mm-%ss'],
    ['SimpleOutput', 'RecFormat2', 'mkv'],
    ['SimpleOutput', 'RecQuality', 'HQ'],
    ['SimpleOutput', 'RecEncoder', cfg.encoder || 'nvenc'],
    ['SimpleOutput', 'RecAudioEncoder', 'aac'],
    ['SimpleOutput', 'RecTracks', '1'],
  ];
  for (const [parameterCategory, parameterName, parameterValue] of params) {
    await obs.call('SetProfileParameter', { parameterCategory, parameterName, parameterValue });
  }
  await obs.call('SetRecordDirectory', { recordDirectory: OUTPUT_DIR });

  // Scene: one window-capture source of the demo Edge window, plus Edge application audio only.
  const { scenes } = await obs.call('GetSceneList');
  if (!scenes.some(s => s.sceneName === cfg.obs.scene)) await obs.call('CreateScene', { sceneName: cfg.obs.scene });
  await obs.call('SetCurrentProgramScene', { sceneName: cfg.obs.scene });
  for (const s of scenes) if (s.sceneName !== cfg.obs.scene) await obs.call('RemoveScene', { sceneName: s.sceneName }).catch(() => {});

  const { inputs } = await obs.call('GetInputList');
  for (const input of inputs) {
    // No microphone and no whole-desktop audio in this collection.
    if (['wasapi_input_capture', 'wasapi_output_capture'].includes(input.inputKind)) {
      await obs.call('RemoveInput', { inputName: input.inputName });
    }
  }
  const settings = { window: windowSpec(windowTitle), method: 2, priority: 2, cursor: true, client_area: true, compatibility: false };
  if (!inputs.some(i => i.inputName === cfg.obs.source)) {
    await obs.call('CreateInput', { sceneName: cfg.obs.scene, inputName: cfg.obs.source, inputKind: 'window_capture', inputSettings: settings });
  } else {
    await obs.call('SetInputSettings', { inputName: cfg.obs.source, inputSettings: settings, overlay: true });
  }
  const audioName = 'Kestrel Edge Audio';
  const audioSettings = { window: windowSpec(windowTitle), priority: 2 };
  if (!inputs.some(i => i.inputName === audioName)) {
    await obs.call('CreateInput', { sceneName: cfg.obs.scene, inputName: audioName, inputKind: 'wasapi_process_output_capture', inputSettings: audioSettings })
      .catch(err => log(`application audio capture unavailable: ${err.message}`));
  } else {
    await obs.call('SetInputSettings', { inputName: audioName, inputSettings: audioSettings, overlay: true });
  }
  const { sceneItemId } = await obs.call('GetSceneItemId', { sceneName: cfg.obs.scene, sourceName: cfg.obs.source });
  await obs.call('SetSceneItemTransform', { sceneName: cfg.obs.scene, sceneItemId, sceneItemTransform: {
    positionX: 0, positionY: 0, alignment: 5, boundsType: 'OBS_BOUNDS_SCALE_INNER', boundsAlignment: 0,
    boundsWidth: width, boundsHeight: height, cropLeft: 0, cropRight: 0, cropTop: 0, cropBottom: 0 } });
  return describe(obs);
}

export async function describe(obs) {
  const [video, dir, profile, collection, scene] = await Promise.all([
    obs.call('GetVideoSettings'), obs.call('GetRecordDirectory'), obs.call('GetProfileList'),
    obs.call('GetSceneCollectionList'), obs.call('GetCurrentProgramScene')]);
  const p = async (c, n) => (await obs.call('GetProfileParameter', { parameterCategory: c, parameterName: n })).parameterValue;
  return {
    profile: profile.currentProfileName, collection: collection.currentSceneCollectionName, scene: scene.currentProgramSceneName,
    canvas: `${video.baseWidth}x${video.baseHeight}`, output: `${video.outputWidth}x${video.outputHeight}`,
    fps: video.fpsNumerator / video.fpsDenominator, recordDirectory: dir.recordDirectory,
    mode: await p('Output', 'Mode'), format: await p('SimpleOutput', 'RecFormat2'),
    quality: await p('SimpleOutput', 'RecQuality'), encoder: await p('SimpleOutput', 'RecEncoder'),
  };
}

// Is the capture source currently producing frames of the expected size?
export async function sourceSize(obs) {
  const { sceneItemId } = await obs.call('GetSceneItemId', { sceneName: cfg.obs.scene, sourceName: cfg.obs.source });
  const { sceneItemTransform: t } = await obs.call('GetSceneItemTransform', { sceneName: cfg.obs.scene, sceneItemId });
  return { width: t.sourceWidth, height: t.sourceHeight };
}

export async function startRecording(obs) {
  const status = await obs.call('GetRecordStatus');
  if (status.outputActive) throw new Error('OBS is already recording; refusing to start a second take');
  await obs.call('StartRecord');
  for (let i = 0; i < 40; i++) {
    if ((await obs.call('GetRecordStatus')).outputActive) { log('OBS recording started'); return; }
    await sleep(100);
  }
  throw new Error('OBS did not start recording');
}

export async function stopRecording(obs) {
  const status = await obs.call('GetRecordStatus');
  if (!status.outputActive) return null;
  const { outputPath } = await obs.call('StopRecord');
  log(`OBS recording stopped: ${outputPath}`);
  return outputPath;
}

// Periodic health sampling during a take.
export function monitor(obs, samples) {
  const timer = setInterval(async () => {
    try {
      const [stats, rec] = await Promise.all([obs.call('GetStats'), obs.call('GetRecordStatus')]);
      samples.push({ at: Date.now(), active: rec.outputActive, duration: rec.outputDuration, bytes: rec.outputBytes,
        fps: stats.activeFps, cpu: stats.cpuUsage, renderSkipped: stats.renderSkippedFrames, renderTotal: stats.renderTotalFrames,
        outputSkipped: stats.outputSkippedFrames, outputTotal: stats.outputTotalFrames });
    } catch { /* a missed sample is reported by gaps in the log */ }
  }, 5000);
  return () => clearInterval(timer);
}
