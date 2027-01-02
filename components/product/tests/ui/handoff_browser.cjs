// Offline browser regression. All HTTP calls are intercepted. The temporary
// Playwright downloads are removed on context close. No scanned target or server.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('@playwright/test');

const ui = path.resolve(__dirname, '../../ui');
const origin = 'https://ui.invalid';
const run_id = 'run-1234567890abcdef';
const revision = 'lab-rev-2';
const finding_id = 'finding-refund-exceeds-payment';
const ticket_id = 'KT-' + 'a'.repeat(32);
const at = '2026-12-20T10:00:00.000123Z';
const endpoint = '/api/lab/tickets/' + finding_id;

async function sample() {
  const { LAB_RULES } = await import('../../ui/js/logic.js');
  const evidence_refs = Array.from({ length: 6 }, (_, i) => 'ev-' + String(i).padStart(32, '0'));
  const financial = {
    kind: 'excess_refund', fare_minor: 12000, paid_minor: 12000, refunded_minor: 15000,
    control: { fare_minor: 9000, paid_minor: 9000, refunded_minor: 0 },
  };
  const finding = {
    finding_id, run_id, revision, status: 'open', category: 'business_logic', lifecycle: 'new', severity: 'critical',
    reviewable: true, review: { status: 'waiting', history: [] },
    title: 'Cumulative refund exceeds payment', business_rule: 'Payment must cover the fare.', financial,
    owner_team: 'Payments team', evidence_refs, original_evidence_refs: evidence_refs, confirmed_at: at,
    first_run_id: run_id, first_revision: revision, first_observed_at: at, history_count: 1,
    occurrences: [{ run_id, revision, lifecycle: 'new', observed_at: at, evidence_refs, outcome: 'violation', accepted: true }],
    potential_impact: 'PRIVATE_FIXTURE alice@example.test', remediation: 'PRIVATE_FIXTURE',
  };
  const verification = { receipt_ids: {} };
  const rules = Object.entries(LAB_RULES).map(([category, field]) => {
    const business = category === 'business_logic';
    const outcome = business ? 'violation' : 'secure';
    verification[field] = outcome;
    const checks = business ? evidence_refs.map((evidence_ref, i) => {
      const name = 'observation-' + i;
      verification.receipt_ids[name] = 'rcp-' + i;
      return { name, status_code: 200, evidence_ref, role: i < 3 ? 'check' : 'control' };
    }) : [];
    return { category, title: category, outcome, checks, financial: business ? financial : undefined };
  });
  const detail = {
    run_id, revision, target_ref: 'tgt-synthetic-lab', state: 'completed', rules, verification, findings: [finding],
    timestamps: { T0: '2026-12-20T09:59:56Z', verification_completed: at, completed_at: at }, metrics: { request_count: 6, total_run_ms: 4000 },
    inventory: [], tests: [], receipts: evidence_refs.map((_, i) => ({ receipt_id: 'rcp-' + i, run_id, state: 'completed', outcome: 'completed', replay_blocked: false })),
    warden_policy: { max_requests_per_run: 30 }, warden_audit: { integrity: 'valid', completeness: 'verified', checked_at: at, record_count: 12 },
    audit_integrity: 'valid', receipt_reconciliation: { matched: true, received: 6, expected: 6, attempts: 6, results: 6 }, evidence_complete: true, accepted: true,
    execution_complete: true, error: 'PRIVATE_FIXTURE', request: 'Bearer PRIVATE_FIXTURE',
  };
  return {
    '/api/meta': { product_mode: 'lab', controller: { compatible: true, reachable: true, ready: true, health: { ready: true } } },
    '/api/session': { authenticated: true, run_ids: [run_id], csrf: 'fixture' },
    '/api/lab/runs': [{ run_id, revision, status: 'completed', detail }],
    '/api/lab/health': { ready: true, production_activation: false, peers: {} },
    '/api/lab/findings': [finding],
  };
}

async function exercise(browser, width, height, action, decision) {
  const context = await browser.newContext({ viewport: { width, height }, serviceWorkers: 'block' });
  const records = await sample();
  const errors = [], writes = [], downloads = [], files = [];
  const resource = '/api/lab/findings/' + finding_id;
  const finding = records['/api/lab/findings'][0];
  const note = action === 'approve' ? 'Checked the evidence' : 'Needs further review';
  const review = action === 'approve' ? 'confirm' : 'dismiss';
  const ticket = { finding_id, run_id, can_review: true, status: 'not_created', ticket_id: null,
    reviewable: true, decisions: [] };
  let live = false, reads = 0;
  await context.route('**/*', route => {
    const req = route.request(), url = new URL(req.url()), p = url.pathname;
    const reply = data => route.fulfill({ json: { schema_version: '1.0', request_id: 'offline', data } });
    if (url.origin !== origin) {
      errors.push('Unexpected origin');
      return route.abort();
    }
    if (p === endpoint && req.method() === 'POST') {
      const body = req.postDataJSON();
      writes.push({ ...body, csrf: req.headers()['x-kestrel-csrf'] });
      if (body.action !== 'draft') return route.fulfill({status:409});
      Object.assign(ticket, { ticket_id, created_at: at, status: 'awaiting_review' });
      return reply(ticket);
    }
    if (p === resource + '/decision' && req.method() === 'POST') {
      const body = req.postDataJSON();
      writes.push({ ...body, csrf: req.headers()['x-kestrel-csrf'] });
      if (!ticket.can_review || body.run_id !== run_id || body.decision !== review || body.note !== note)
        return route.fulfill({status:409});
      Object.assign(ticket, { status: decision, decisions: [{ run_id, decision, reviewer_role: 'lab operator', reviewed_at: at }] });
      finding.review = { status: review === 'confirm' ? 'confirmed' : 'dismissed',
        history: [{ run_id, decision: review, note: body.note, at }] };
      return reply(finding);
    }
    if (p === resource + '/ticket.md' && req.method() === 'GET') {
      downloads.push(url.searchParams.get('run_id'));
      if (downloads.length > 1) return route.fulfill({status:409, json:{error:'stale approval'}});
      if (finding.review.status !== 'confirmed' || ticket.status !== 'approved' || url.searchParams.get('run_id') !== run_id)
        return route.fulfill({status:409});
      return route.fulfill({ headers: { 'Content-Disposition': 'attachment; filename="kestrel-ticket-' + finding_id + '.md"' },
        contentType: 'text/markdown', body: '# Approved local ticket\n' + ticket.ticket_id + '\n' + finding.evidence_refs.join('\n') });
    }
    if (req.method() !== 'GET') {
      errors.push('Unexpected write');
      return route.abort();
    }
    if (p === endpoint) return reply(ticket);
    if (p === '/api/lab/runs' && live) {
      // A run in progress changes on every read, so the page is rebuilt every second.
      const active = { run_id: 'run-' + 'b'.repeat(16), revision: 'lab-rev-3', state: 'running', target_ref: 'tgt-synthetic-lab',
        timestamps: { T0: at }, metrics: { request_count: ++reads }, rules: [], findings: [], inventory: [], tests: [] };
      return reply([{ run_id: active.run_id, revision: active.revision, status: active.state, detail: active }, ...records[p]]);
    }
    if (Object.hasOwn(records, p)) return reply(records[p]);
    if (p === '/' || /^\/(?:js\/[\w.-]+\.js|css\/[\w.-]+\.css|fonts\/[\w.-]+\.woff2|favicon\.svg)$/.test(p)) {
      const file = path.join(ui, p === '/' ? 'index.html' : p.slice(1));
      if (fs.existsSync(file)) return route.fulfill({ path: file });
    }
    return route.fulfill({ status: 404, body: '' });
  });
  const page = await context.newPage();
  page.setDefaultTimeout(8000);
  page.on('pageerror', error => errors.push(error.message));
  page.on('download', file => files.push(file.suggestedFilename()));
  const panel = page.locator('.labHandoff');
  const visit = async (route, sequence) => {
    await page.goto(origin + '/?sample=' + sequence + '#/' + route, { waitUntil: 'domcontentloaded' });
    await panel.waitFor();
    assert.equal(await panel.evaluate(el => el.scrollWidth - el.clientWidth), 0);
  };
  const button = name => panel.getByRole('button', { name, exact: true });
  const download = async (label, filename) => {
    const [file] = await Promise.all([page.waitForEvent('download'), button(label).press('Enter')]);
    assert.equal(file.suggestedFilename(), filename);
    const text = fs.readFileSync(await file.path(), 'utf8');
    assert.doesNotMatch(text, /PRIVATE_FIXTURE|@example|Bearer/);
    assert.match(text, /rcp-5/);
    return text;
  };
  await visit('reports', 1);
  const report = JSON.parse(await download('Download JSON', `kestrel-${run_id}.json`));
  assert.equal(report.verdict, 'violation');
  assert.equal(report.financial.primary.excess, 3000);
  assert.match(await download('Download Markdown', `kestrel-${run_id}.md`), /VIOLATION/);
  const pdf = await download('Download PDF', `kestrel-${run_id}.pdf`);
  assert.match(pdf, /^%PDF-/);
  assert.match(pdf, /VIOLATION/);
  live = true;
  const rebuilt = async () => { for (const seen = reads; reads < seen + 2;) await page.waitForTimeout(100); };
  await visit('finding?id=' + finding_id, 2);
  await button('Open local ticket').press('Enter');
  await button('Create local draft').press('Enter');
  await button('Reject draft').waitFor();
  await button('Approve draft').waitFor();
  assert.equal(await panel.evaluate(el => el.scrollWidth - el.clientWidth), 0);
  const ticketLink = button('Download ticket Markdown');
  assert.equal(await ticketLink.count(), 0);
  if (action === 'reject') {
    await button('Reject draft').press('Enter');
    await panel.getByText(/note is required for rejection/).waitFor();
    assert.equal(writes.length, 1);
  }
  await panel.getByLabel('Reviewer note').fill(note);
  await panel.getByLabel('Reviewer note').press('Home');
  await rebuilt();
  assert.deepEqual(await page.evaluate(() => [document.activeElement.value, document.activeElement.selectionStart]), [note, 0]);
  await button(action === 'approve' ? 'Approve draft' : 'Reject draft').press('Enter');
  await panel.getByText(decision === 'approved' ? 'Approved' : 'Rejected', { exact: true }).waitFor();
  await rebuilt();
  assert.ok((await panel.innerText()).includes('Local record saved.'));
  await panel.getByText('Recent reviewer decisions').click();
  await panel.getByText(/lab operator .* (approved|rejected) /).waitFor();
  await panel.getByText('Reviewer notes').click();
  await panel.getByText(note, {exact:false}).waitFor();
  assert.ok((await panel.innerText()).includes(ticket_id));
  if (action === 'approve') {
    const [file] = await Promise.all([page.waitForEvent('download'), ticketLink.press('Enter')]);
    assert.equal(file.suggestedFilename(), 'kestrel-ticket-' + finding_id + '.md');
    const markdown = fs.readFileSync(await file.path(), 'utf8');
    assert.ok(markdown.includes(ticket_id) && markdown.includes(finding.evidence_refs.at(-1)));
    assert.doesNotMatch(markdown, /PRIVATE_FIXTURE|@example|Bearer/);
    await ticketLink.press('Enter');
    await panel.getByText(/Ticket download unavailable/).waitFor();
    await button('Reload ticket').waitFor();
  } else {
    assert.equal(await ticketLink.count(), 0);
    assert.equal(await panel.getByRole('link', { name:'Download ticket Markdown' }).count(), 0);
  }
  assert.deepEqual(downloads, action === 'approve' ? [run_id, run_id] : []);
  live = false;
  finding.review = { status:'waiting', history:[] };
  Object.assign(ticket, { can_review: false, status: 'awaiting_review', decisions: [] });
  await visit('finding?id=' + finding_id, 3);
  await button('Open local ticket').press('Enter');
  await panel.getByText('Read-only viewer.', { exact: false }).waitFor();
  for (const name of ['Approve draft', 'Reject draft', 'Create local draft']) assert.equal(await button(name).count(), 0);
  assert.equal(await ticketLink.count(), 0);
  assert.deepEqual(writes, [{ action: 'draft', run_id, csrf: 'fixture' }, { decision: review, run_id, note, csrf: 'fixture' }]);
  assert.equal(files.length, action === 'approve' ? 4 : 3);
  assert.deepEqual(errors, []);
  await context.close();
  console.log(`PASS ${width}x${height} report exports, ticket authorization, keyboard, redaction, ${decision} draft and viewer limits`);
}

async function main() {
  const channel = process.env.KESTREL_UI_BROWSER || 'chrome';
  assert.ok(['chrome', 'chromium', 'msedge'].includes(channel));
  const browser = await chromium.launch({ headless: true, ...(channel === 'chromium' ? {} : { channel }) });
  try {
    console.log('Offline handoff smoke test / Chromium ' + browser.version());
    await exercise(browser, 1366, 768, 'approve', 'approved');
    await exercise(browser, 390, 844, 'reject', 'rejected');
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
