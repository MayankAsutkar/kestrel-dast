// Run: node --test tests/ui/
import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  approvalState, collectFindingPages, countBy, describeHalt, edgeEvidence, explainError, formatConfidence, formatMinor,
  formatTime, inventoryFields, isSafeId, isTerminal, localToUtcIso, measurementNote, mergeEvents,
  nextDelay, parseEnvelope, parseRefList, safeHref, show, stageTrail, statusClass,
} from '../../ui/js/logic.js';

test('findings totals require complete bounded pagination', async () => {
  assert.deepEqual(await collectFindingPages(async (cursor) => cursor
    ? { items: ['second'], next_cursor: null }
    : { items: ['first'], next_cursor: 'next' }), ['first', 'second']);
  await assert.rejects(collectFindingPages(async () => ({ items: [], next_cursor: 'same' })),
    { code: 'pagination_incomplete' });
  await assert.rejects(collectFindingPages(async (cursor) => ({ items: [], next_cursor: cursor ? `${cursor}x` : 'x' }), 2),
    { code: 'pagination_incomplete' });
});

test('missing values render as unknown, never zero or success', () => {
  assert.equal(show(null), 'unknown');
  assert.equal(show(''), 'unknown');
  assert.equal(show(0), '0');
  assert.equal(formatTime(null), 'unknown');
  assert.equal(formatTime('garbage'), 'unknown');
  assert.equal(formatTime('2026-01-02T03:04:05Z'), '2026-01-02 03:04:05 UTC');
  assert.equal(formatConfidence(null), 'unknown');
  assert.equal(formatConfidence(1.7), 'invalid');
  assert.equal(formatConfidence(0.876), '88%');
});

test('money uses integer minor units and never converts unknown currencies', () => {
  assert.equal(formatMinor(123456, 'INR'), 'INR 1,234.56');
  assert.equal(formatMinor(5, 'USD'), 'USD 0.05');
  assert.equal(formatMinor(120, 'TST'), '120 TST (artificial test units)');
  assert.equal(formatMinor(77, 'JPY'), '77 minor units JPY');
  assert.equal(formatMinor(1.5, 'USD'), 'unknown');
  assert.equal(formatMinor(-1, 'USD'), 'unknown');
  assert.equal(formatMinor(null, 'USD'), 'unknown');
  assert.match(measurementNote('fixture'), /not billed/);
  assert.match(measurementNote('estimate'), /not billed/);
  assert.match(measurementNote('???'), /unverified/);
});

test('inventory exposes the six PS fields with explicit unknowns', () => {
  const unknown = inventoryFields({ reachable: null, last_seen: null, data_categories: [], owner_ref: null });
  assert.deepEqual(unknown, {
    lastTraffic: 'unknown',
    unauthReachable: 'not assessed',
    dataExposure: 'none observed / unknown',
    versionWeakness: 'unknown',
    owner: 'unknown (not inferred)',
    recommendation: 'none provided',
  });
  const exposed = inventoryFields({
    reachable: true, auth_exposure: 'not_required', last_seen: '2026-01-01T00:00:00Z',
    data_categories: ['pii'], version_risk: 'known', owner_ref: 'team-a', recommendation: 'Retire',
  });
  assert.equal(exposed.unauthReachable, 'yes — reachable without auth');
  assert.equal(exposed.versionWeakness, 'known (see evidence refs)');
  assert.equal(inventoryFields({ reachable: false }).unauthReachable, 'not reachable');
  assert.equal(inventoryFields({ reachable: true }).unauthReachable, 'reachable; auth requirement unknown');
});

test('countBy ignores unexpected keys', () => {
  assert.deepEqual(
    countBy([{ s: 'a' }, { s: 'a' }, { s: 'zzz' }, { s: '__proto__' }], 's', ['a', 'b']),
    { a: 2, b: 0 },
  );
});

test('edge evidence labels inferred edges honestly', () => {
  assert.equal(edgeEvidence({ evidence_refs: ['e1'], confidence: 0.9 }), 'observed');
  assert.equal(edgeEvidence({ evidence_refs: ['e1'], confidence: null }), 'evidence-linked, confidence unknown');
  assert.equal(edgeEvidence({ evidence_refs: [], confidence: 0.9 }), 'inferred — no evidence ref');
});

test('mergeEvents dedupes, orders and detects gaps', () => {
  const ev = (seq) => ({ seq, id: `e${seq}` });
  let r = mergeEvents([], [ev(1), ev(2), ev(2), ev(4), ev(3)]);
  assert.deepEqual(r.events.map((e) => e.seq), [1, 2, 3, 4]);
  assert.equal(r.duplicates, 1);
  assert.equal(r.outOfOrder, 1);
  assert.equal(r.gap, false);
  assert.equal(r.lastSeq, 4);
  r = mergeEvents(r.events, [ev(6), { seq: 0 }, { seq: 'x' }]);
  assert.equal(r.gap, true);
  assert.equal(r.events.length, 5);
});

test('polling backoff is bounded', () => {
  assert.equal(nextDelay(0), 2000);
  assert.equal(nextDelay(1), 4000);
  assert.equal(nextDelay(3), 16000);
  assert.equal(nextDelay(50), 30000);
  assert.ok(isTerminal('completed') && isTerminal('uncertain') && !isTerminal('running'));
});

test('halt wording never claims an unconfirmed stop', () => {
  assert.equal(describeHalt({ status: 'halted' }).tone, 'ok');
  assert.match(describeHalt({ status: 'halt_requested' }).text, /NOT yet confirmed/);
  assert.match(describeHalt({ status: 'uncertain' }).text, /NOT confirmed/);
  assert.match(describeHalt({ status: 'weird' }).text, /unconfirmed/);
  assert.equal(describeHalt({ status: 'halted' }).inFlight, 'not exposed by Controller V1 (unknown)');
  assert.equal(describeHalt({ status: 'halted', in_flight_count: 0 }).inFlight, '0');
});

test('approvals are actionable only while pending and unexpired', () => {
  const now = Date.parse('2026-01-01T00:00:00Z');
  assert.equal(approvalState({ status: 'pending', expires_at: '2026-01-01T01:00:00Z' }, now).actionable, true);
  assert.equal(approvalState({ status: 'pending', expires_at: '2025-12-31T23:00:00Z' }, now).actionable, false);
  assert.equal(approvalState({ status: 'approved', expires_at: '2026-01-01T01:00:00Z' }, now).actionable, false);
  assert.equal(approvalState({ status: 'pending', expires_at: 'nope' }, now).actionable, false);
});

test('safeHref allows exact public pages, in-app routes and downloads with encoded IDs', () => {
  assert.equal(safeHref('#/findings?run=fx-run-0001'), '#/findings?run=fx-run-0001');
  for (const path of [
    '/auth/google', '/landing.html', '/demo.html', '/api/v1/runs/r1/report.json',
    '/api/v1/runs/lab%3A1/report.md', '/api/v1/findings/f%3A1/ticket.md',
  ]) assert.equal(safeHref(path), path);
  for (const bad of [
    'javascript:alert(1)', 'https://evil.example', '//evil.example', '/api/v1/../x"', 'data:text/html,x', ' #/x',
    '/demo.html?next=elsewhere', '//landing.html', '/other.html', '/api/v1/runs/../report.md',
    '/api/v1/runs/x%2Fy/report.json', '/api/v1/runs/%253A/report.md', '/api/v1/runs/x/ticket.md',
  ]) {
    assert.equal(safeHref(bad), '#/', bad);
  }
  assert.ok(isSafeId('fx-run-0001'));
  assert.ok(!isSafeId('a/b'));
  assert.ok(!isSafeId('<x>'));
  assert.ok(!isSafeId(''));
  assert.ok(!isSafeId(null));
});

test('parseEnvelope accepts only V1 envelopes', () => {
  assert.deepEqual(
    parseEnvelope({ schema_version: '1.0', request_id: 'r', data: { a: 1 } }, 200),
    { data: { a: 1 }, meta: null, requestId: 'r' },
  );
  assert.throws(() => parseEnvelope({ schema_version: '2.0', request_id: 'r', data: {} }, 200), (e) => e.code === 'invalid_response');
  assert.throws(() => parseEnvelope(null, 200), (e) => e.code === 'invalid_response');
  assert.throws(() => parseEnvelope({ schema_version: '1.0', request_id: 'r' }, 500), (e) => e.code === 'invalid_response');
  assert.throws(
    () => parseEnvelope({ schema_version: '1.0', request_id: 'r', error: { code: 'denied', message: 'no', retryable: false } }, 403),
    (e) => e.code === 'denied' && e.status === 403 && e.retryable === false,
  );
  assert.match(explainError({ code: 'dependency_unavailable' }), /No data is shown instead/);
  assert.equal(explainError({ code: 'brand_new' }), 'The request failed.');
});

test('form helpers', () => {
  assert.equal(localToUtcIso('2026-01-02T03:04:05Z'), '2026-01-02T03:04:05Z');
  assert.equal(localToUtcIso('nope'), null);
  assert.deepEqual(parseRefList(' a, ,b ,c'), ['a', 'b', 'c']);
  assert.deepEqual(parseRefList(undefined), []);
});

test('stage track shows only reported stages and never invents upcoming ones', () => {
  const events = [
    { seq: 1, stage: 'DETECT', status: 'pending' }, { seq: 2, stage: 'DISCOVER', status: 'running' },
    { seq: 3, stage: 'DISCOVER', status: 'running' }, { seq: 4, stage: 'PLAN', status: 'running' },
  ];
  const trail = stageTrail(events, { stage: 'PLAN', status: 'running' });
  assert.deepEqual(trail.map((s) => s.stage), ['DETECT', 'DISCOVER', 'PLAN']);
  assert.deepEqual(trail.map((s) => s.status), ['reported', 'reported', 'running']);
  assert.equal(trail[2].current, true);
  assert.equal(trail[2].live, true);
  // earlier stages are never labelled as successful
  assert.ok(trail.slice(0, 2).every((s) => !s.current && !s.live && s.status === 'reported'));
  // terminal run: no live indicator
  assert.equal(stageTrail(events, { stage: 'PLAN', status: 'halted' })[2].live, false);
  // run stage without events is still shown; missing status stays unknown
  assert.deepEqual(stageTrail([], { stage: 'EXECUTE', status: null }),
    [{ stage: 'EXECUTE', current: true, status: 'unknown', live: true }]);
  // nothing reported, nothing shown; malformed events ignored
  assert.deepEqual(stageTrail([null, { stage: '' }, { stage: 7 }], null), []);
});

test('candidate and verification status badges map cleanly without error', () => {
  assert.equal(statusClass('review_required'), 'b-high');
  assert.equal(statusClass('not_observed'), 'b-ok');
  assert.equal(statusClass('unsupported'), 'b-muted');
  assert.equal(statusClass('eligible_for_review'), 'b-info');
  assert.equal(statusClass('synthetic_candidate'), 'b-fixture');
  assert.equal(statusClass('actual_lab'), 'b-info');
});
