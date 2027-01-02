import assert from 'node:assert/strict';
import { test } from 'node:test';
import { LAB_RULES, overallVerdict } from '../../ui/js/logic.js';
import { handoffMarkdown, labReport, ticketDraft } from '../../ui/js/lab_report.js';
import { labPdf } from '../../ui/js/lab_pdf.js';

function run(mask = 0, n = 2) {
  const run_id = `run-${n}`, revision = `lab-rev-${n}`;
  const detail = {
    run_id, revision, state: 'completed', target_ref: 'tgt-synthetic-lab',
    accepted: true, execution_complete: true, evidence_complete: true, audit_integrity: 'valid',
    timestamps: { T0: `2026-12-20T12:00:0${n}Z` }, metrics: { request_count: 1 },
    warden_policy: { max_requests_per_run: 5 },
    receipts: [{ receipt_id: 'rcp-1', run_id, state: 'completed', outcome: 'completed', replay_blocked: false }],
    receipt_reconciliation: { matched: true, received: 1, expected: 1, attempts: 1, results: 1 }, warden_audit: { integrity: 'valid', completeness: 'verified' },
    rules: [], findings: [], verification: {
      receipt_ids: { demo: 'rcp-1' },
      financial_records: {
        alice: { fare_minor: 12000, paid_minor: 12000, refunded_minor: mask & 2 ? 15000 : 3000 },
        bob: { fare_minor: 9000, paid_minor: 9000, refunded_minor: 0 },
      },
    },
  };
  detail.timestamps.verification_completed = detail.timestamps.completed_at = detail.timestamps.T0;
  Object.assign(detail.warden_audit, { checked_at: detail.timestamps.T0, record_count: 2 });
  for (const [i, [category, field]] of Object.entries(LAB_RULES).entries()) {
    const outcome = (mask & (1 << i)) ? 'violation' : 'secure';
    const evidence_ref = `ev-${n}-${i}`;
    const finding_id = 'ui-' + i;
    detail.verification[field] = outcome;
    detail.rules.push({ category, outcome, finding_id, checks: [{ name: 'demo', role: 'check', status_code: 200, evidence_ref }] });
    if (outcome === 'violation') detail.findings.push({
      category, status: 'open', lifecycle: 'new', severity: i === 1 ? 'critical' : 'high',
      owner_team: i === 1 ? 'Payments team' : undefined,
      finding_id, run_id, revision, evidence_refs: [evidence_ref],
      first_run_id: run_id, first_revision: revision, original_evidence_refs: [evidence_ref],
    });
  }
  return { run_id, revision, status: 'completed', detail };
}

test('all 128 combinations have the same headline in JSON, Markdown and PDF', () => {
  for (let mask = 0; mask < 128; mask++) {
    const item = run(mask);
    const report = labReport(item, { runs: [item] });
    assert.equal(report.verdict, mask === 0 ? 'secure' : 'violation');
    assert.equal(report.verdict, overallVerdict(item));
    assert.equal(report.accepted, true);
    assert.equal(report.rules.length, 7);
    assert.ok(handoffMarkdown(report).includes(report.summary));
    assert.ok(labPdf(report).includes(report.verdict.toUpperCase()));
  }
});

for (const [reason, change] of [
  ['Revision mismatch', item => { item.detail.revision = 'lab-rev-3'; }],
  ['Run ID mismatch', item => { item.run_id = 'run-3'; }],
  ['Run status mismatch', item => { item.detail.state = 'incomplete'; }],
]) {
  test(reason + ' withholds sign-off while preserving a recorded violation', () => {
    for (const mask of [0, 2]) {
      const item = run(mask);
      change(item);
      const result = labReport(item, { runs: [item] });
      assert.equal(overallVerdict(item), mask ? 'violation' : 'inconclusive');
      assert.equal(result.verdict, overallVerdict(item));
      assert.equal(result.accepted, false);
      assert.equal(result.review_required, true);
      assert.equal(result.record_conflict, reason);
      assert.ok(handoffMarkdown(result).includes(reason));
      assert.ok(labPdf(result).includes(reason));
      if (mask) assert.equal(result.findings.length, 1);
    }
  });
}

test('a conflicting run exports no resolution and lends no receipts to another run', () => {
  const opened = run(2, 1), retest = run(0, 3), data = { runs: [retest, opened] };
  const [finding] = opened.detail.findings;
  retest.detail.findings = [{ ...finding, status: 'resolved', lifecycle: 'resolved',
    retest_run_id: 'run-3', retest_revision: 'lab-rev-3', retest_evidence_refs: ['ev-3-1'] }];
  assert.deepEqual(labReport(retest, data).resolved.map(f => f.receipt_refs), [['rcp-1']]);
  retest.detail.revision = 'lab-rev-2';
  const held = labReport(retest, data);
  assert.equal(held.verdict, 'inconclusive');
  assert.deepEqual(held.resolved, []);
  assert.match(held.summary, /Resolved 0$/);
  for (const text of [handoffMarkdown(held), labPdf(held)]) {
    assert.ok(text.includes('Acceptance and resolutions withheld.'));
    assert.ok(!text.includes('Retest /'));
  }
  retest.detail.revision = 'lab-rev-3';
  opened.detail.run_id = 'run-9';
  assert.deepEqual(labReport(retest, data).resolved.map(f => f.receipt_refs), [[]]);
  const ticket = { ticket_id: 'KT-' + '0'.repeat(32), finding_id: finding.finding_id, run_id: 'run-1' };
  assert.deepEqual(ticketDraft(finding, data, ticket).finding.receipt_refs, []);
  assert.equal(labReport(opened, data).findings.length, 1);
});

test('financial results and the selected revision are kept separate from historical results', () => {
  const item = run(2), prior = run(0, 1), later = run(127, 3);
  const report = labReport(item, { runs: [later, item, prior] });
  assert.equal(report.commit, null);
  assert.equal(report.previous_loaded_run.run_id, prior.run_id);
  assert.equal(report.previous_loaded_run.verdict, 'secure');
  assert.equal(report.financial.primary.excess, 3000);
  assert.equal(report.financial.primary.excess_percent_of_paid, 25);
  assert.equal(report.financial.control.refunded, 0);
  assert.equal(report.severity_distribution.critical, 1);
  assert.equal(report.findings[0].owner, 'Payments team');
  assert.deepEqual(report.findings[0].receipt_refs, ['rcp-1']);
  assert.match(handoffMarkdown(report), /paid 12000, refunded 15000.*3000.*25%/);
  const participant = item.detail.verification.financial_records.alice;
  Object.assign(participant, { paid_minor: 10000, refunded_minor: 3000 });
  const changed = labReport(item, {});
  assert.equal(changed.findings[0].title, 'Underpayment');
  assert.match(changed.findings[0].remediation, /before fulfillment/);
  assert.doesNotMatch(changed.findings[0].potential_impact, /refund/);
  assert.match(report.findings[0].remediation, /cumulative refund cap/);
  assert.equal(changed.financial.primary.shortfall, 2000);
  assert.equal(changed.financial.primary.excess, 0);
  delete item.detail.verification.financial_records.bob;
  assert.equal(labReport(item, {}).financial.explanation, 'Insufficient financial evidence');
});

test('reports never invent evidence or bless stopped and incomplete runs', () => {
  for (const status of ['halted', 'incomplete', 'failed', 'queued', 'running']) {
    const item = { status, run_id: 'run-1', detail: { state: status } };
    const report = labReport(item, {});
    assert.equal(report.verdict, status);
    assert.equal(report.review_required, true);
    assert.equal(report.audit.requests, null);
    assert.equal(report.accepted, null);
    assert.equal(report.rules.every(rule => rule.outcome === 'inconclusive'), true);
  }
  const item = run();
  item.detail.rules.push(null, item.detail.rules[1]);
  assert.equal(labReport(item, {}).verdict, 'inconclusive');
  const blocked = run();
  blocked.detail.audit_integrity = 'invalid';
  assert.equal(labReport(blocked, {}).review_required, true);
});

test('image and source provenance belongs to this deployment only', () => {
  const item = run();
  const prior = run(0, 1);
  prior.detail.build_id = 'image-123abc123abc';
  assert.equal(labReport(item, { runs: [prior] }).build, null);
  Object.assign(item.detail, { build_id: 'image-abc123abc123-dirty', implementation_dirty: true,
    image_digest: 'sha256:' + '0'.repeat(64), implementation_sha: 'f'.repeat(40) });
  const report = labReport(item, {});
  assert.equal(report.image_digest, item.detail.image_digest);
  assert.equal(report.commit, item.detail.implementation_sha);
  assert.match(handoffMarkdown(report), /Local changes\*\*  true/);
  assert.match(labPdf(report), /image-abc123abc123-dirty/);
});

test('ticket records keep review history, fresh closure references and occurrence identity', () => {
  const opening = run(2), retest = run(0, 3);
  const f = { ...opening.detail.findings[0], status: 'resolved', lifecycle: 'resolved',
    retest_run_id: retest.run_id, retest_revision: retest.revision, retest_evidence_refs: ['ev-fresh'],
    history_count: 1, occurrences: [{ run_id: retest.run_id, outcome: 'secure', evidence_refs: ['ev-fresh'] }],
  };
  const draft = { ticket_id: 'KT-' + '0'.repeat(32), status: 'approved', run_id: f.run_id, finding_id: f.finding_id,
    decisions: [{ run_id: f.run_id, decision: 'approved', reviewer_role: 'lab operator' }] };
  const ticket = ticketDraft(f, { runs: [retest, opening] }, draft);
  assert.equal(ticket.status, 'approved');
  assert.match(ticket.finding.description, /Cumulative refund above payment/);
  assert.deepEqual(ticket.finding.original_evidence_refs, f.evidence_refs);
  assert.match(handoffMarkdown(ticket), /ev-fresh/);
  assert.match(handoffMarkdown(ticket), /lab operator/);
  assert.match(handoffMarkdown(ticket), /Acceptance criteria/);
  assert.throws(() => ticketDraft(f, {}, { ...draft, run_id: 'run-unrelated' }));
  retest.detail.findings = [f];
  const report = labReport(retest, { runs: [retest, opening] });
  assert.equal(report.resolved[0].financial.primary.excess, 3000);
  assert.equal(report.financial.primary.excess, 0);
  assert.equal(report.findings.length, 0);
});

test('finding-only monetary evidence stays consistent and missing denominators are explicit', () => {
  const item = run(2);
  const amounts = item.detail.verification.financial_records;
  delete item.detail.verification.financial_records;
  item.detail.findings[0].financial = { ...amounts.alice, control: amounts.bob, paid_minor: 0 };
  const report = labReport(item, {});
  assert.equal(report.financial.explanation, 'Cumulative refund above payment and Underpayment');
  assert.deepEqual(report.financial, report.findings[0].financial);
  assert.equal(report.financial.primary.excess_percent_of_paid, null);
  assert.doesNotMatch(handoffMarkdown(report), /undefined|NaN|Infinity|Insufficient financial evidence/);
  assert.match(handoffMarkdown(report), /percentage unavailable/);
  const entry = run(1);
  entry.detail.rules[0].reason = 'cross_agency_resource_read_corroborated';
  assert.match(labReport(entry, {}).findings[0].observed, /booking data across agencies/);
  assert.equal(labReport({ run_id: 'run-1' }, {}).verdict, 'inconclusive');
});

test('free text, raw bodies, credentials, contact details and malformed references are excluded', () => {
  const item = run(127);
  const unsafe = 'TOPSECRET alice@example.test Bearer sensitive /JS /OpenAction [unsafe](https://host)';
  Object.assign(item.detail.findings[0], {
    owner_team: unsafe, title: unsafe, expected: unsafe, remediation: unsafe,
    evidence_refs: [unsafe, 'ev-password-TOPSECRET'], finding_id: unsafe,
  });
  Object.assign(item.detail, { error: unsafe, request: unsafe, target_ref: unsafe, build_id: unsafe });
  item.detail.rules[0].checks[0].evidence_ref = unsafe;
  item.detail.rules[0].title = unsafe;
  const report = labReport(item, {});
  for (const content of [JSON.stringify(report), handoffMarkdown(report), labPdf(report)]) {
    assert.doesNotMatch(content, /TOPSECRET|@example|Bearer|sensitive \/JS|\/OpenAction|https:|unsafe/);
  }
});

test('multi-page PDF has accurate byte offsets, page tree, labels and reading order tags', () => {
  const pdf = labPdf(labReport(run(127), {}));
  assert.ok(pdf.startsWith('%PDF-1.7'));
  assert.equal(Buffer.byteLength(pdf), pdf.length);
  const pages = pdf.match(/\/Type \/Page /g).length;
  assert.ok(pages >= 2);
  assert.ok(pdf.includes(`Page ${pages} of ${pages}`));
  assert.match(pdf, /\/StructTreeRoot/);
  assert.match(pdf, /\/Lang \(en\)/);
  assert.match(pdf, /\/Marked true/);
  const offset = Number(pdf.match(/startxref\n(\d+)\n/)[1]);
  assert.equal(pdf.slice(offset, offset + 4), 'xref');
  for (const [index, match] of [...pdf.matchAll(/^(\d{10}) 00000 n /gm)].entries()) {
    assert.ok(pdf.slice(Number(match[1])).startsWith(`${index + 1} 0 obj\n`));
  }
});

test('additional groups affect every export while free text and unrelated proof stay out', () => {
  const item = run();
  const d = item.detail;
  const finding_id = 'finding-extra-login';
  const check = { name: 'demo', role: 'check', evidence_ref: 'ev-extra', status_code: 200 };
  d.extra_tests = { run_id: 'run-extra', status: 'completed', rules: [
    { category: 'authentication', outcome: 'violation', finding_id, title: 'PRIVATE_NOTE', checks: [check] },
  ], verification: { receipt_ids: { demo: 'rcp-21' } } };
  d.follow_up_tests = { status: 'completed', rules: [{ outcome: 'inconclusive', title: 'PRIVATE_NOTE' }] };
  d.findings.push({ run_id: d.run_id, evidence_run_id: d.extra_tests.run_id, finding_id, category: 'authentication',
    status: 'open', severity: 'high', evidence_refs: ['ev-extra'], review: { note: 'PRIVATE_NOTE' } });
  const report = labReport(item, { runs: [item] });
  assert.equal(report.verdict, 'violation');
  assert.equal(report.accepted, false);
  assert.equal(report.review_required, true);
  assert.deepEqual(report.findings[0].receipt_refs, ['rcp-21']);
  assert.equal(report.findings[0].title, 'Additional tests');
  assert.equal(report.additional[0].rules[0].checks[0].evidence_ref, 'ev-extra');
  assert.equal(report.additional[1].uncertain, true);
  for (const text of [JSON.stringify(report), handoffMarkdown(report), labPdf(report)]) {
    assert.match(text, /VIOLATION/);
    assert.match(text, /Follow-up tests/);
    assert.match(text, /rcp-21/);
    assert.doesNotMatch(text, /PRIVATE_NOTE/);
  }
});

test('every check name the lab can produce is exported and other credential words stay hidden', () => {
  const exported = (finding_id) => {
    const item = run(), d = item.detail;
    d.release_checks = { status: 'completed', rules: [{ category: 'authentication', outcome: 'violation', finding_id }] };
    d.findings.push({ finding_id, run_id: d.run_id, category: 'authentication', status: 'open', severity: 'high' });
    const report = labReport(item, { runs: [item] });
    const ids = [report.additional[0].rules[0].finding_id, report.findings[0].finding_id];
    return [...ids, handoffMarkdown(report), labPdf(report)];
  };
  const places = ['profile', 'booking', 'summary', 'fare', 'payment', 'refund', 'page-itinerary', 'page-v2-summary'];
  const names = ['finding-unsigned-token-accepted', 'finding-agent-opens-admin',
    'finding-page-itinerary-cross-agency', 'finding-page-v2-summary-cross-agency', 'finding-page-v2-summary-no-login',
    ...places.flatMap((place) => [`finding-${place}-expired-login`, `finding-${place}-unsigned-token`])];
  for (const name of names) {
    const [listed, confirmed, markdown, pdf] = exported(name);
    assert.deepEqual([listed, confirmed], [name, name]);
    assert.ok(markdown.includes(name) && pdf.includes(name), name);
  }
  for (const name of ['finding-token-value', 'finding-unsigned-token-secret', 'finding-page-token-list-no-login',
    'finding-page-v2-summary', 'finding-a1b2c3d4', 'finding-page-itinerary-password-login', 'unsigned-token']) {
    const [listed, confirmed, markdown, pdf] = exported(name);
    assert.deepEqual([listed, confirmed], ['Withheld', 'Withheld']);
    assert.ok(!markdown.includes(name) && !pdf.includes(name), name);
  }
});

test('a linked group with a claimed acceptance requires its own proof', () => {
  const item = run(), d = item.detail;
  const proof = run(0, 3).detail;
  proof.rules = [{ finding_id: 'finding-additional', outcome: 'secure' }];
  proof.status = 'completed';
  proof.revision = item.revision;
  d.extra_tests = proof;
  assert.equal(labReport(item, {}).accepted, true);
  proof.receipts[0].run_id = d.run_id;
  assert.equal(labReport(item, {}).accepted, false);
  assert.notEqual(labReport(item, {}).verdict, 'secure');
  delete d.extra_tests;
  assert.equal(labReport(item, {}).accepted, true);
  assert.deepEqual(labReport(item, {}).additional, []);
});
