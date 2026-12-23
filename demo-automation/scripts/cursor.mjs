// Human-paced operator: real OS cursor on Bézier paths, real clicks, wheel scrolling and typing.
// Element positions come from Playwright (DOM layout); screen mapping is calibrated from genuine
// mousemove events received by the page, so DPI scaling, zoom and window position are measured.
import * as native from './native.mjs';
import { log, sleep } from './config.mjs';

// Injected into every document: observes real pointer events and draws a subtle click ripple.
// It never alters application state (pointer-events: none, no handlers on app elements).
export const PAGE_INSTRUMENTATION = `(() => {
  if (window.__kdemo) return;
  window.__kdemo = { x: -1, y: -1, t: 0, downs: 0 };
  addEventListener('mousemove', e => { Object.assign(window.__kdemo, { x: e.clientX, y: e.clientY, t: performance.now() }); }, { capture: true, passive: true });
  addEventListener('mousedown', e => {
    window.__kdemo.downs += 1;
    const r = document.createElement('div');
    r.setAttribute('aria-hidden', 'true');
    r.style.cssText = 'position:fixed;left:' + (e.clientX - 15) + 'px;top:' + (e.clientY - 15) + 'px;width:30px;height:30px;' +
      'border-radius:50%;border:2px solid rgba(204,255,0,.8);background:rgba(204,255,0,.14);pointer-events:none;' +
      'z-index:2147483647;transform:scale(.35);opacity:1;transition:transform 340ms cubic-bezier(.2,.7,.3,1),opacity 340ms ease-out';
    document.documentElement.appendChild(r);
    requestAnimationFrame(() => { r.style.transform = 'scale(1.25)'; r.style.opacity = '0'; });
    setTimeout(() => r.remove(), 420);
  }, { capture: true, passive: true });
})();`;

const rand = (a, b) => a + Math.random() * (b - a);
const minJerk = (t) => t * t * t * (10 - 15 * t + 6 * t * t);

export class Operator {
  constructor(page, windowHwnd, titleHint) {
    this.page = page;
    this.hwnd = windowHwnd;
    this.titleHint = titleHint;
    this.origin = null;
    this.scale = null;
    this.bend = 1;
  }

  // ---- safety: input only ever goes to the demo Edge window --------------------------------
  async ensureForeground() {
    const ok = () => native.isEdgeTitle(native.foregroundTitle());
    if (ok()) return;
    log('foreground lost; refocusing demo window');
    native.focusWindow(this.hwnd);
    await sleep(250);
    if (!ok()) throw new Error(`Demo window is not in the foreground (found "${native.foregroundTitle().slice(0, 60)}")`);
  }

  // ---- calibration from genuine browser events --------------------------------------------
  async probe(sx, sy) {
    native.moveTo(sx, sy);
    await sleep(30);
    native.moveTo(sx + 1, sy);
    await sleep(30);
    native.moveTo(sx, sy);
    await sleep(120);
    return this.page.evaluate(() => window.__kdemo && { x: window.__kdemo.x, y: window.__kdemo.y });
  }

  async calibrate() {
    await this.ensureForeground();
    await this.page.evaluate(PAGE_INSTRUMENTATION);
    const scr = native.screenSize();
    const a = { x: Math.round(scr.width * 0.30), y: Math.round(scr.height * 0.45) };
    const b = { x: Math.round(scr.width * 0.70), y: Math.round(scr.height * 0.75) };
    const ca = await this.probe(a.x, a.y);
    const cb = await this.probe(b.x, b.y);
    if (!ca || !cb || ca.x < 0 || cb.x === ca.x) throw new Error('Calibration failed: page did not receive mouse movement');
    const sx = (b.x - a.x) / (cb.x - ca.x);
    const sy = (b.y - a.y) / (cb.y - ca.y);
    this.scale = (sx + sy) / 2;
    this.origin = { x: a.x - ca.x * this.scale, y: a.y - ca.y * this.scale };
    const dpr = await this.page.evaluate(() => window.devicePixelRatio);
    log(`calibrated: scale=${this.scale.toFixed(3)} (devicePixelRatio ${dpr}) origin=(${this.origin.x.toFixed(1)},${this.origin.y.toFixed(1)})`);
    // Verify a third point lands within one CSS pixel.
    const target = { x: 400, y: 300 };
    const check = await this.probe(...Object.values(this.toScreen(target.x, target.y)));
    const err = Math.hypot(check.x - target.x, check.y - target.y);
    if (err > 1.5) throw new Error(`Calibration verification off by ${err.toFixed(1)} CSS px`);
    return { scale: this.scale, origin: this.origin, dpr, verifyErrorCss: err };
  }

  toScreen(cx, cy) {
    return { x: this.origin.x + cx * this.scale, y: this.origin.y + cy * this.scale };
  }

  async viewport() {
    return this.page.evaluate(() => ({ w: innerWidth, h: innerHeight }));
  }

  // ---- motion -----------------------------------------------------------------------------
  async glideScreen(tx, ty, { speed = 1 } = {}) {
    const from = native.cursor();
    const dist = Math.hypot(tx - from.x, ty - from.y);
    if (dist < 2) return;
    const base = dist < 300 ? rand(300, 500) : dist < 800 ? rand(500, 850) : rand(850, 1300);
    const duration = base / speed;
    // Gentle arc: control points offset perpendicular to the path, alternating side per move.
    this.bend = -this.bend;
    const nx = -(ty - from.y) / dist, ny = (tx - from.x) / dist;
    const arc = Math.min(dist * 0.12, 70) * this.bend;
    const c1 = { x: from.x + (tx - from.x) * 0.3 + nx * arc, y: from.y + (ty - from.y) * 0.3 + ny * arc };
    const c2 = { x: from.x + (tx - from.x) * 0.75 + nx * arc * 0.5, y: from.y + (ty - from.y) * 0.75 + ny * arc * 0.5 };
    const start = performance.now();
    for (;;) {
      const t = Math.min(1, (performance.now() - start) / duration);
      const e = minJerk(t), u = 1 - e;
      native.moveTo(
        u * u * u * from.x + 3 * u * u * e * c1.x + 3 * u * e * e * c2.x + e * e * e * tx,
        u * u * u * from.y + 3 * u * u * e * c1.y + 3 * u * e * e * c2.y + e * e * e * ty);
      if (t >= 1) break;
      await sleep(6);
    }
    native.moveTo(tx, ty);
  }

  async glideCss(cx, cy, opts) {
    const p = this.toScreen(cx, cy);
    await this.glideScreen(p.x, p.y, opts);
  }

  // ---- element targeting ------------------------------------------------------------------
  // Live pages re-render every 1-2 s, so an element can be replaced between lookup and measurement.
  async box(locator) {
    for (let i = 0; i < 8; i++) {
      await locator.waitFor({ state: 'visible', timeout: 15000 });
      const b = await locator.boundingBox().catch(() => null);
      if (b && b.width >= 1 && b.height >= 1) return b;
      await sleep(120);
    }
    throw new Error(`Element has no rendered box: ${locator}`);
  }

  // Bring an element into a comfortable reading band using real wheel scrolling.
  // Sticky headers (console topbar, landing header) are measured so content never hides under them.
  async headerBottom() {
    return this.page.evaluate(() => Math.max(0, ...[...document.querySelectorAll('.topbar, .siteHeader')]
      .map(el => el.getBoundingClientRect().bottom)));
  }

  async reveal(locator, { band = [0.18, 0.62] } = {}) {
    const vp = await this.viewport();
    const header = await this.headerBottom();
    for (let i = 0; i < 6; i++) {
      const b = await this.box(locator);
      const top = Math.max(vp.h * band[0], header + 12), bottom = Math.max(vp.h * band[1], top + 40);
      const center = b.y + Math.min(b.height, vp.h * 0.5) / 2;
      if (b.y >= header + 8 && center >= top && center <= bottom && b.y + Math.min(b.height, vp.h * 0.7) <= vp.h - 10) return b;
      const delta = center - (top + bottom) / 2;
      if (Math.abs(delta) < 24) return b;
      await this.scrollBy(delta);
    }
    return this.box(locator);
  }

  async alignTop(locator, gap = 18) {
    const header = await this.headerBottom();
    for (let i = 0; i < 4; i++) {
      const b = await this.box(locator);
      const delta = b.y - (header + gap);
      if (Math.abs(delta) < 14) return b;
      await this.scrollBy(delta);
    }
    return this.box(locator);
  }

  async aim(locator, { anchor = 'center' } = {}) {
    const b = await this.reveal(locator);
    const fx = anchor === 'left' ? Math.min(0.25, 40 / b.width + 0.05) : rand(0.42, 0.58);
    const x = b.x + b.width * fx;
    const y = b.y + b.height * rand(0.42, 0.58);
    return { x, y: Math.max(y, 36) };
  }

  async hover(locator, dwell = rand(700, 1100), opts = {}) {
    await this.ensureForeground();
    const p = await this.aim(locator, opts);
    await this.glideCss(p.x, p.y);
    await sleep(dwell);
  }

  async click(locator, opts = {}) {
    await this.ensureForeground();
    const p = await this.aim(locator, opts);
    await this.glideCss(p.x, p.y);
    await sleep(rand(300, 600));
    // Re-check the element under the cursor is still the intended one (page refreshes every 5 s).
    const b = await this.box(locator);
    if (p.x < b.x || p.x > b.x + b.width || p.y < b.y || p.y > b.y + b.height) {
      await this.glideCss(b.x + b.width / 2, b.y + b.height / 2, { speed: 2 });
    }
    native.leftDown();
    await sleep(rand(70, 130));
    native.leftUp();
    await sleep(opts.after ?? rand(350, 600));
  }

  // ---- scrolling: eased stream of small wheel deltas, then measured correction ------------
  async scrollBy(cssDelta, { duration } = {}) {
    await this.ensureForeground();
    const total = cssDelta * 1.2; // wheel units: 120 per 100 CSS px notch
    const ms = duration ?? Math.min(2200, Math.max(550, Math.abs(cssDelta) * 1.5));
    const steps = Math.max(8, Math.round(ms / 16));
    let sent = 0;
    for (let i = 1; i <= steps; i++) {
      const target = total * minJerk(i / steps);
      const chunk = Math.round(target - sent);
      if (chunk) { native.wheel(-chunk); sent += chunk; }
      await sleep(16);
    }
    await sleep(380);
  }

  async scrollToTop() {
    for (let i = 0; i < 12; i++) {
      const y = await this.page.evaluate(() => {
        const s = [document.scrollingElement, ...document.querySelectorAll('.main, main, #content')]
          .filter(Boolean).map(el => el.scrollTop);
        return Math.max(...s, scrollY);
      });
      if (y < 4) return;
      await this.scrollBy(-Math.min(y, 1600));
    }
  }

  // ---- typing -----------------------------------------------------------------------------
  async type(text) {
    await this.ensureForeground();
    for (const ch of text) {
      native.keyChar(ch);
      await sleep(ch === ' ' ? rand(140, 240) : rand(55, 100));
    }
    await sleep(rand(350, 600));
  }

  async clearField(chars) {
    for (let i = 0; i < chars; i++) { native.keyVk(native.VK.BACK); await sleep(rand(35, 60)); }
  }

  async press(vk, modifiers = []) {
    await this.ensureForeground();
    native.keyVk(vk, modifiers);
    await sleep(rand(250, 400));
  }

  // Rest the cursor in a quiet area so it never covers what viewers are reading.
  async park(where = 'right') {
    const vp = await this.viewport();
    const spots = { right: [vp.w * 0.965, vp.h * 0.55], bottomRight: [vp.w * 0.96, vp.h * 0.93], left: [vp.w * 0.06, vp.h * 0.9] };
    const [x, y] = spots[where] || spots.right;
    await this.glideCss(x, y);
  }
}
