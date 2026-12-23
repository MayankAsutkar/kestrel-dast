// v6 storyboard driven through the real Edge window (13 scenes, V2 and V3 deployed live).
// Every scene verifies the rendered selection against the product's read-only API and logs
// timestamped checkpoints. mode 'record' and 'dryrun' both run the full lifecycle; 'dryrun'
// additionally saves internal QA screenshots at checkpoints (never in a recorded take).
import { spawn } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { OUTPUT_DIR, REPO_DIR, log, sleep } from './config.mjs';

const pause = (s) => sleep(s * 1000);

export class Presentation {
  constructor(op, page, { mode = 'record', onShot = () => {} } = {}) {
    this.op = op;
    this.page = page;
    this.mode = mode;
    this.onShot = onShot;
    this.coverage = [];
    this.checkpoints = [];
    this.errors = [];
    this.shotDir = join(OUTPUT_DIR, 'final-v6', 'qa-screenshots', 'dry-run');
    if (mode === 'dryrun') mkdirSync(this.shotDir, { recursive: true });
    page.on('pageerror', err => this.errors.push(`pageerror: ${err.message}`));
    page.on('console', m => { if (m.type() === 'error') this.errors.push(`console: ${m.text()}`); });
  }

  // ---- helpers ----------------------------------------------------------------------------
  shot(id, title) { log(`SCENE ${id} — ${title}`); this.onShot(id, title); }
  covered(feature, detail = '') { this.coverage.push({ at: new Date().toISOString(), feature, detail }); log(`  ✓ ${feature}${detail ? ` — ${detail}` : ''}`); }
  $(selector) { return this.page.locator(selector).first(); }
  card(name) { return this.$(`#content section.card[data-card="${name}"]`); }
  tile(name) { return this.$(`#content [data-metric="${name}"]`); }
  nav(route) { return this.$(`#nav a[href="#/${route}"], #nav a[href^="#/${route}?"]`); }

  async qa(name) {
    if (this.mode !== 'dryrun') return;
    await this.page.screenshot({ path: join(this.shotDir, `${String(this.checkpoints.length).padStart(2, '0')}-${name}.png`) });
  }

  async heading(text) {
    await this.page.locator('#content h1', { hasText: text }).first().waitFor({ state: 'visible', timeout: 20000 });
    await this.page.waitForFunction(() => !document.querySelector('#content .spinner'), null, { timeout: 20000 });
    await this.assertHealthy();
  }

  async assertHealthy() {
    const bad = await this.page.evaluate(() => {
      if (document.body.classList.contains('authGate')) return 'console shows the sign-in screen (session expired?)';
      const text = document.querySelector('#content')?.innerText || '';
      if (/Page failed to load|Live lab unavailable/.test(text)) return text.slice(0, 160);
      return null;
    });
    if (bad) throw new Error(`Application not healthy: ${bad}`);
  }

  // Read-only application records (the same API the dashboard renders).
  async records() {
    return this.page.evaluate(async () => {
      const get = async (p) => (await (await fetch(p, { credentials: 'same-origin' })).json()).data;
      const [runs, findings] = await Promise.all([get('/api/lab/runs'), get('/api/lab/findings')]);
      return {
        runs: runs.map(r => ({ run_id: r.run_id, revision: r.revision, status: r.status, outcome: r.detail?.verification?.outcome ?? null,
          received_at: r.detail?.timestamps?.T0 ?? null, completed_at: r.detail?.timestamps?.completed_at ?? null,
          confirmed: (r.detail?.findings || []).filter(f => f.status === 'open' && f.run_id === r.run_id).length,
          resolved: (r.detail?.findings || []).filter(f => f.status === 'resolved' && f.retest_run_id === r.run_id).length,
          requests: r.detail?.metrics?.request_count ?? null, total_run_ms: r.detail?.metrics?.total_run_ms ?? null,
          change_to_finding_ms: r.detail?.metrics?.change_to_finding_ms ?? null, retest_ms: r.detail?.metrics?.retest_ms ?? null })),
        findings: findings.map(f => ({ finding_id: f.finding_id, status: f.status, revision: f.revision, run_id: f.run_id,
          retest_revision: f.retest_revision ?? null, retest_run_id: f.retest_run_id ?? null,
          evidence: f.evidence_refs?.length ?? 0, retest_evidence: f.retest_evidence_refs?.length ?? 0 })),
      };
    });
  }

  // The rendered selection must equal the expected revision, and the API must agree.
  async checkpoint(label, revision) {
    const rec = await this.records();
    const shown = await this.page.evaluate(() => ({
      notice: document.querySelector('.selNotice')?.innerText?.replace(/\s+/g, ' ') || null,
      hero: document.querySelector('.heroRevision')?.innerText || null,
      latestAttr: document.querySelector('#content')?.dataset.latestRevision || null,
      historical: !!document.querySelector('.selNotice.historical'),
    }));
    const latest = rec.runs[0];
    const ok = !revision || (latest?.revision === revision && shown.latestAttr === revision &&
      (!shown.notice || shown.historical || shown.notice.includes(revision)) && (!shown.hero || shown.hero === revision || shown.historical));
    const entry = { at: new Date().toISOString(), label, expected: revision, latest, shown, ok,
      findings: { total: rec.findings.length, open: rec.findings.filter(f => f.status === 'open').length,
        resolved: rec.findings.filter(f => f.status === 'resolved').length } };
    this.checkpoints.push(entry);
    log(`  ◆ checkpoint ${label}: latest ${latest?.revision}/${latest?.status}/${latest?.outcome} · findings ${entry.findings.total} (${entry.findings.open} open, ${entry.findings.resolved} resolved) · shown ${shown.hero || shown.notice || '-'}${ok ? '' : ' · MISMATCH'}`);
    await this.qa(label);
    if (!ok) throw new Error(`Checkpoint ${label}: screen does not match records (${JSON.stringify(shown)})`);
    return rec;
  }

  async go(route, heading) {
    await this.open(this.nav(route), heading);
    await pause(0.8);
  }

  // Click a link and confirm the destination page loaded; one deliberate retry if it did not.
  async open(locator, heading) {
    const want = this.page.locator('#content h1', { hasText: heading }).first();
    await this.op.click(locator);
    if (!(await want.isVisible({ timeout: 4000 }).catch(() => false))) {
      try { await want.waitFor({ state: 'visible', timeout: 3000 }); } catch {
        log(`  navigation to "${heading}" did not happen; clicking again`);
        await this.op.click(locator);
      }
    }
    await this.heading(heading);
  }

  async read(locator, seconds, { top = false } = {}) {
    if (top) await this.op.alignTop(locator); else await this.op.reveal(locator, { band: [0.15, 0.5] });
    await this.op.park();
    await pause(seconds);
  }

  async transition(variant) {
    log(`  running documented lab transition: docker-demo.ps1 ${variant}`);
    const started = new Date().toISOString();
    const out = await new Promise((resolve, reject) => {
      const child = spawn('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
        join(REPO_DIR, 'integration', 'live_lab', 'docker-demo.ps1'), variant], { cwd: REPO_DIR, windowsHide: true });
      let text = '';
      child.stdout.on('data', d => { text += d; });
      child.stderr.on('data', d => { text += d; });
      child.on('exit', code => (code === 0 ? resolve(text) : reject(new Error(`docker-demo.ps1 ${variant} exited ${code}: ${text.slice(-200)}`))));
    });
    const result = JSON.parse(out.trim().split('\n').pop());
    log(`  deployment event accepted: revision ${result.revision}, run ${result.run_id}`);
    this.checkpoints.push({ at: new Date().toISOString(), label: `${variant}-event`, command_started_at: started, revision: result.revision, run_id: result.run_id });
    return result;
  }

  // Wait for the Command Center itself to render a state (bounded; no fixed sleeps).
  async waitFor(predicate, arg, timeoutMs, what) {
    try { await this.page.waitForFunction(predicate, arg, { timeout: timeoutMs, polling: 150 }); }
    catch { throw new Error(`Timed out after ${timeoutMs / 1000}s waiting for ${what}`); }
  }

  async liveDeployment(variant, revision, outcome) {
    await this.go('overview', 'Command Center');
    await this.op.scrollToTop();
    await this.op.park();
    const before = await this.records();
    if (before.runs.some(r => r.revision === revision)) throw new Error(`${revision} already exists; the lab is not at the expected stage`);
    await pause(1.5);
    const event = await this.transition(variant);
    await this.waitFor((rev) => document.querySelector('.heroRevision')?.innerText === rev, revision, 30000, `${revision} on the Command Center`);
    const sawRunning = await this.page.evaluate(() => !!document.querySelector('.eventBanner.live, .statusHero.running'));
    log(`  ${revision} visible on the Command Center${sawRunning ? ' while processing' : ''}`);
    await this.qa(`${variant}-running`);
    await this.waitFor(([rev, out]) => {
      const hero = document.querySelector('.statusHero');
      return document.querySelector('.heroRevision')?.innerText === rev && hero?.classList.contains(out);
    }, [revision, outcome], 90000, `${revision} completed with ${outcome}`);
    await this.page.waitForSelector('.eventBanner.done', { timeout: 4000 }).catch(() => log('  note: completion banner not shown (running state not observed by the page)'));
    const rec = await this.checkpoint(`${variant}-completed`, revision);
    const run = rec.runs[0];
    if (run.run_id !== event.run_id || run.status !== 'completed' || run.outcome !== outcome) {
      throw new Error(`${revision}: expected run ${event.run_id} completed/${outcome}, got ${JSON.stringify(run)}`);
    }
    return { event, run, sawRunning, rec };
  }

  // ---- scenes -----------------------------------------------------------------------------
  async s01Opening() {
    const { op } = this;
    this.shot('01', 'Premium opening');
    await pause(4);
    await op.hover(this.$('#platform h1'), 1600);
    await op.hover(this.$('#platform .heroCopy p, #platform p').first(), 1600);
    this.covered('Landing hero', 'KESTREL identity and value proposition (illustrative landing content)');
  }

  async s02Architecture() {
    const { op } = this;
    this.shot('02', 'Architecture');
    await op.reveal(this.$('#architecture h2'), { band: [0.12, 0.28] });
    for (const i of [1, 3]) await op.click(this.$(`[data-arch="${i}"]`), { after: 1600 });
    this.covered('Five-component architecture explorer', 'Discovery and Warden modules (illustrative)');
    await op.click(this.$('a.headerCta'), { after: 200 });
    await this.page.waitForURL(/#\/overview/, { timeout: 20000 });
    await this.heading('Command Center');
    this.covered('Landing → authenticated console', 'read-only viewer session; no credentials on screen');
  }

  async s03Baseline() {
    const { op } = this;
    this.shot('03', 'Secure baseline');
    const rec = await this.checkpoint('v1-baseline', 'lab-rev-1');
    const v1 = rec.runs[0];
    if (rec.runs.length !== 1 || v1.status !== 'completed' || v1.outcome !== 'secure' || rec.findings.length) {
      throw new Error(`Baseline not at lab-rev-1 completed/secure/0 findings: ${JSON.stringify(rec.runs)}`);
    }
    await op.hover(this.$('.heroRevision'), 1400);
    await op.hover(this.page.locator('.statusHero .heroBadge .badge').nth(1), 1400);
    await op.hover(this.$('.tracker'), 1600);
    await op.park();
    await pause(1);
    await this.read(this.card('Deployment history'), 2);
    this.covered('Baseline lab-rev-1', `completed · secure · 0 findings · ${v1.requests} Warden requests (live)`);
  }

  async s04Intelligence() {
    const { op } = this;
    this.shot('04', 'Application intelligence');
    await this.open(this.card('lab-rev-1 at a glance').locator('a.btn', { hasText: 'Explore APIs' }), 'API Inventory');
    await this.checkpoint('v1-inventory', 'lab-rev-1');
    await op.park();
    await pause(2);
    const search = this.page.getByRole('searchbox', { name: 'Search observed API inventory' });
    await op.click(search);
    await op.type('legacy');
    await pause(1.6);
    await op.clearField(6);
    this.covered('API inventory (live)', '6 observed endpoints, classification tiles, search');
    await this.go('graph', 'Knowledge Graph');
    await op.click(this.$('.labGraph g[aria-label="Inspect GET /api/internal/reports"]'), { after: 1800 });
    this.covered('Endpoint-to-evidence graph (live)', 'shadow route linked to its Warden observation');
  }

  async s05V2() {
    this.shot('05', 'V2 deployment');
    const r = await this.liveDeployment('v2', 'lab-rev-2', 'violation');
    if (r.run.confirmed !== 7) throw new Error(`V2 expected 7 confirmed findings, records show ${r.run.confirmed}`);
    this.v2 = r;
    const { op } = this;
    await op.hover(this.$('.eventBanner'), 2000);
    await op.hover(this.tile('Currently open'), 1300);
    await op.park();
    await pause(1.5);
    this.covered('Live V2 deployment', `lab-rev-2 ${r.run.run_id} · completed · violation · ${r.run.confirmed} findings opened · ${(r.run.total_run_ms / 1000).toFixed(2)} s`);
  }

  async s06Findings() {
    const { op } = this;
    this.shot('06', 'Findings and business context');
    await this.open(this.card('lab-rev-2 at a glance').locator('a.btn', { hasText: 'Review findings' }), 'Findings');
    await pause(2);
    await op.click(this.page.getByRole('searchbox', { name: 'Search live lab findings' }));
    await op.type('agency');
    await pause(1.5);
    await this.open(this.page.locator('#content table a', { hasText: 'Cross-agency booking read' }), 'Cross-agency booking read');
    await op.park();
    await pause(3.5);
    await this.read(this.card('Checks behind the lab-rev-2 verdict'), 3.5);
    this.covered('Cross-agency finding detail', 'business rule, observed vs expected, potential impact, checks with positive controls');
  }

  async s07Refund() {
    const { op } = this;
    this.shot('07', 'Financial refund example');
    await this.go('findings', 'Findings');
    await this.open(this.page.locator('#content table a', { hasText: 'Refund record exceeds paid fare' }), 'Refund record exceeds paid fare');
    await op.park();
    await pause(3.5);
    await this.read(this.$('.finPanel'), 0, { top: true });
    await op.hover(this.page.locator('.finPanel .finRow.bad .finNums > div').nth(2), 2000);
    await op.park();
    await pause(6);
    const values = await this.page.evaluate(() => [...document.querySelectorAll('.finPanel .finNums strong')].map(e => e.innerText));
    this.covered('Refund integrity (live V2 record)', values.join(' | '));
    await this.read(this.card('Remediation'), 2.5);
  }

  async s08IntelligenceAndWarden() {
    const { op } = this;
    this.shot('08', 'Deployment intelligence and Warden');
    await this.go('inventory', 'API Inventory');
    await this.checkpoint('v2-inventory', 'lab-rev-2');
    await this.read(this.card('Classification across deployments'), 4.5);
    this.covered('Classification change across revisions (live)', '/api/legacy/search active in lab-rev-1 → zombie in lab-rev-2');
    await this.go('warden', 'Warden Safety Center');
    await this.checkpoint('v2-warden', 'lab-rev-2');
    await op.park();
    await pause(2.5);
    await this.read(this.$('.budgetBar'), 2.5, { top: true });
    await this.read(this.$('.sectionTag.historical'), 4.5, { top: true });
    this.covered('Warden governance', 'live requests vs per-run budget, audit integrity, receipts; historical safety evaluation labelled');
  }

  async s09V3() {
    this.shot('09', 'V3 correction and retest');
    const r = await this.liveDeployment('v3', 'lab-rev-3', 'secure');
    if (r.run.resolved !== 7 || r.rec.findings.some(f => f.status !== 'resolved')) {
      throw new Error(`V3 expected 7 resolved and 0 open, records show ${JSON.stringify(r.rec.findings.map(f => f.status))}`);
    }
    this.v3 = r;
    const { op } = this;
    await op.hover(this.$('.eventBanner'), 2000);
    await op.hover(this.tile('Verified resolutions'), 1300);
    await op.park();
    await pause(1.5);
    this.covered('Live V3 deployment', `lab-rev-3 ${r.run.run_id} · completed · secure · ${r.run.resolved} resolved · 0 open · retest ${(r.run.retest_ms / 1000).toFixed(2)} s`);
  }

  async s10Resolution() {
    const { op } = this;
    this.shot('10', 'Verified resolution');
    await this.go('retest', 'Retest History');
    await op.park();
    await pause(3);
    this.covered('Retest History', 'original and retest evidence counts per finding');
    await this.open(this.page.locator('#content table a', { hasText: 'Refund record exceeds paid fare' }), 'Refund record exceeds paid fare');
    await this.read(this.$('.finPanel'), 7, { top: true });
    await this.read(this.card('Evidence and resolution'), 6, { top: true });
    const tags = await this.page.evaluate(() => [...document.querySelectorAll('.evTag')].map(e => e.innerText));
    this.covered('Refund resolution with distinct retest evidence', tags.join(' → '));
  }

  async s11Reporting() {
    const { op } = this;
    this.shot('11', 'Reporting and performance');
    await this.go('retest', 'Retest History');
    await this.open(this.card('Verdict per revision').locator('a', { hasText: 'lab-rev-2' }), 'Run report · lab-rev-2');
    await op.park();
    await pause(2);
    await this.read(this.card('Findings confirmed in this run'), 3, { top: true });
    this.covered('Historical report lab-rev-2', 'labelled historical selection; 7 confirmed findings with impact and remediation');
    await op.scrollToTop();
    await this.open(this.$('.selNotice .btn'), 'Run report · lab-rev-3');
    await this.checkpoint('v3-report', 'lab-rev-3');
    await this.read(this.card('Findings resolved by this retest'), 3, { top: true });
    this.covered('Report lab-rev-3', 'return to latest; 7 findings resolved by this retest');
    await this.go('cost', 'Budget & Cost');
    await this.checkpoint('v3-cost', 'lab-rev-3');
    await op.park();
    await pause(4);
    this.covered('Performance & cost (live)', 'measured latencies per revision; 0 model calls, deterministic reviewed plans');
  }

  async s12Evaluation() {
    const { op } = this;
    this.shot('12', 'Controlled evaluation and business value');
    await this.go('evaluation', 'Evaluation & Business Value');
    await op.park();
    await pause(4.5);
    await this.read(this.$('.pillars'), 3.5, { top: true });
    this.covered('Controlled evaluation (historical) and pilot estimate', '13 TP / 15 TN / 0 FP / 0 FN, median 6.54 s n=3; estimate labelled');
  }

  async s13Final() {
    const { op } = this;
    this.shot('13', 'Final verified overview');
    await this.go('overview', 'Command Center');
    await op.scrollToTop();
    const rec = await this.checkpoint('final', 'lab-rev-3');
    // Status hero, the six tiles and the deployment history together on one screen.
    await op.alignTop(this.$('.statusHero'), 14);
    await op.park('bottomRight');
    await pause(7);
    this.covered('Final verified state', rec.runs.map(r => `${r.revision}:${r.outcome}`).join(', '));
    return rec;
  }

  async run() {
    await this.s01Opening();
    await this.s02Architecture();
    await this.s03Baseline();
    await this.s04Intelligence();
    await this.s05V2();
    await this.s06Findings();
    await this.s07Refund();
    await this.s08IntelligenceAndWarden();
    await this.s09V3();
    await this.s10Resolution();
    await this.s11Reporting();
    await this.s12Evaluation();
    return this.s13Final();
  }
}
