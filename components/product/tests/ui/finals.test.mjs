import test from 'node:test';
import assert from 'node:assert/strict';
import { LAB_RULES, ruleSummary, overallVerdict, runFindings, deploymentStages, isSafeId, labReady,
  classificationHistory, paymentSummary, selectRun } from '../../ui/js/logic.js';
import { inventoryRows, offlineSnapshot, projectOpenApi } from '../../ui/js/lab_inventory.js';
import { request } from '../../ui/js/api.js';

function sample(mask = 0) {
  const detail = { run_id: 'id', state: 'completed', verification: {} };
  detail.rules = Object.entries(LAB_RULES).map(([category, key], i) => {
    const outcome = mask & 1 << i ? 'violation' : 'secure';
    detail.verification[key] = outcome;
    return { category, outcome };
  });
  return { status: 'completed', run_id: 'id', detail };
}

test('all 128 seven-rule combinations including every single failure, in either order', () => {
  assert.equal(Object.keys(LAB_RULES).length, 7);
  for (let i = 0; i < 128; i++) {
    const run = sample(i);
    const expected = i ? 'violation' : 'secure';
    assert.equal(overallVerdict(run), expected);
    run.detail.rules.reverse();
    assert.equal(overallVerdict(run), expected);
    assert.equal(deploymentStages(run).find(s => s.key === 'verify').detail, expected);
    assert.equal(ruleSummary(run.detail).violations.length, i.toString(2).split('1').length - 1);
  }
});

test('ambiguous rows, unknown categories, partial records and inconsistent summaries never clear', () => {
  const rows = sample().detail.rules;
  for (const rules of [[], {}, null, [null], rows.slice(1), [...rows, null], [...rows, rows[0]],
    [rows[0], ...rows.slice(0, 6)], [...rows, { category: 'extra', outcome: 'secure' }],
    ...[null, true, {}, 'inconclusive', 'SECURE', 'pending'].map(outcome => [{ ...rows[0], outcome }, ...rows.slice(1)])]) {
    const run = sample();
    run.detail.rules = rules;
    assert.equal(overallVerdict(run), 'inconclusive');
  }
  for (const patch of [{ verification: {} }, { verification: null }, { state: 'failed' },
    { overall_verdict: 'inconclusive' }, { run_id: 'other' }]) {
    const run = sample();
    Object.assign(run.detail, patch);
    assert.equal(overallVerdict(run), 'inconclusive');
  }
  const duplicate = sample();
  duplicate.detail.rules.push({ ...rows[1], outcome: 'violation' });
  assert.equal(overallVerdict(duplicate), 'violation');
  assert.equal(overallVerdict(null), 'inconclusive');
});

test('retained findings, raw positives and review flags have independent precedence', () => {
  for (const patch of [{ accepted: false }, { evidence_complete: false }, { audit_integrity: 'unknown' },
    { receipt_reconciliation: { matched: false } }, { warden_audit: { integrity: 'valid' } }]) {
    const run = sample();
    Object.assign(run.detail, patch);
    assert.equal(overallVerdict(run), 'review required');
    run.detail.verification.business_outcome = 'violation';
    assert.equal(overallVerdict(run), 'violation');
  }
  for (const status of ['queued', 'running', 'stopping', 'incomplete', 'failed', 'halted']) {
    const run = sample();
    run.detail.findings = [{ status: 'open', run_id: run.run_id }];
    assert.equal(overallVerdict(run), 'violation');
    run.status = run.detail.state = status;
    assert.equal(overallVerdict(run), status);
    assert.equal(runFindings(run.detail).confirmed.length, 1);
  }
});

test('historical rows can stand alone, query by ID never falls back, sparse history is not consecutive', () => {
  const latest = sample();
  delete latest.detail.verification;
  assert.equal(overallVerdict(latest), 'secure');
  const old = { run_id: 'old', historical: true, detail: { inventory: [{ method: 'GET', path: '/a' }] } };
  assert.equal(selectRun([latest, old], 'old').mode, 'historical');
  assert.equal(selectRun([latest], 'old').mode, 'missing');
  assert.deepEqual(classificationHistory([latest, old]).revisions, []);
  for (const id of ['.', '..', '../foo', '/abc', '']) assert.equal(isSafeId(id), false);
});

test('all peer booleans and available budget must agree', () => {
  const peers = { discovery: true, verification: true, warden: true };
  const health = { ready: true, peers };
  assert.equal(labReady(health), true);
  for (const bad of [undefined, {}, { ...peers, warden: 'true' }, { ...peers, verification: false }])
    assert.equal(labReady({ ready: true, peers: bad }), false);
  assert.equal(labReady({ ...health, warden_policy: { budget_insufficient: true } }), false);
});

test('payment boundary and cumulative refund each use the right denominator', () => {
  const money = (paid_minor, refunded_minor) => paymentSummary({ fare_minor: 12000, paid_minor, refunded_minor });
  assert.equal(money(9000, 600).kind, 'underpayment');
  assert.match(money(9000, 600).text, /25%/);
  assert.doesNotMatch(money(9000, 600).text, /refund/i);
  assert.match(money(12000, 15000).text, /3,000 minor units \(25%\)/);
  assert.equal(money(8000, 10000).kind, 'underpayment_and_excess_refund');
  assert.equal(money(13000, 0).kind, 'fare_mismatch');
  assert.match(money(0, 1).text, /percentage unavailable/);
  assert.equal(money(12000, 12000).kind, 'within_rule');
  for (const bad of [-1, NaN, null, 2.25, '123', 2 ** 53])
    assert.equal(money(bad, 0).kind, 'insufficient_evidence');
});

const item = { method: 'GET', path: '/items/{id}', observed_at: '2026-01-01T00:00:00Z',
  classification: 'shadow', evidence_ref: 'ev-one' };
test('method plus template identifies endpoints and script references cannot prove legitimate traffic', () => {
  const rows = inventoryRows([{ ...item, last_seen: item.observed_at }, { ...item, method: 'POST' },
    { ...item, observed_at: '2026-02-01T00:00:00Z', evidence_ref: 'ev-two' }]);
  assert.equal(rows.length, 2);
  assert.deepEqual(rows[0].refs, ['ev-one', 'ev-two']);
  assert.equal(rows[0].first, item.observed_at);
  assert.equal(rows[0].last, '2026-02-01T00:00:00Z');
  assert.equal(rows[0].last_seen, null);
  assert.equal(rows[0].legitimate, null);
  assert.equal(rows[0].owner_ref, null);
  assert.equal(rows[0].auth_exposure, 'unknown');
  assert.equal(inventoryRows([item, { ...item, classification: 'active' }])[0].classification, 'unknown');
});

test('offline snapshot supports evidence-backed fields while preserving unknowns', () => {
  const row = { method: 'GET', route_template: '/items', first_seen: item.observed_at,
    last_seen: item.observed_at, classification: 'active', sources: ['traffic'], owner_ref: 'owner1',
    evidence_refs: ['ev-one'], api_version: 'v1', last_legitimate_at: item.observed_at, auth_exposure: 'required' };
  const read = r => offlineSnapshot({ snapshot: { revision: 'v2', endpoints: [r] } }).items[0];
  assert.equal(read(row).legitimate, null);
  assert.equal(read(row).owner_ref, 'owner1');
  assert.equal(read(row).version, 'v1');
  assert.equal(read({ ...row, legitimate_evidence_refs: ['ev-one'] }).legitimate, item.observed_at);
  assert.equal(read({ ...row, sources: ['script'] }).classification, 'unknown');
  assert.throws(() => read({ ...row, route_template: '/items?value=private' }));
  assert.throws(() => offlineSnapshot({ endpoints: [] }));
});

test('only matching inferred operations, parameters and redacted evidence reach OpenAPI', () => {
  const spec = { openapi: '3.1.0', 'x-inferred': true, servers: [{ url: 'PRIVATE' }], paths: {
    [item.path]: { get: { 'x-evidence-refs': ['ev-one', 'PRIVATE'], description: 'PRIVATE' } },
    '/unrelated': { get: {} },
  } };
  const out = projectOpenApi(spec, inventoryRows([item]), 'rev1');
  assert.deepEqual(Object.keys(out.paths), [item.path]);
  assert.equal(out.paths[item.path].get.parameters[0].name, 'id');
  assert.doesNotMatch(JSON.stringify(out), /PRIVATE/);
  assert.equal(projectOpenApi(spec, [], 'rev1'), null);
  assert.equal(projectOpenApi({ ...spec, 'x-inferred': false }, inventoryRows([item]), 'rev1'), null);
});

test('timeout includes a stalled JSON body after headers arrive', async t => {
  t.mock.method(globalThis, 'fetch', async (_path, { signal }) => ({
    status: 200, json: () => new Promise((_, reject) => signal.addEventListener('abort', () => reject(Error('abort')))),
  }));
  await assert.rejects(request('GET', '/local', undefined, { timeoutMs: 20 }), { code: 'network_error' });
});

test('legacy positives and inconsistent acceptance claims cannot clear a run', () => {
  for (const patch of [{ finding: { run_id:'id',status:'open' } }, { accepted:'false' },
    { execution_complete:0 }, { review_required:'true' }, { accepted:true },
    { receipt_reconciliation:{matched:true, expected:29, received:0, attempts:29, results:29} }]) {
    const run = sample();
    Object.assign(run.detail, patch);
    assert.notEqual(overallVerdict(run), 'secure');
  }
});

test('contradictory classification and wrong-revision projections are withheld', () => {
  const row = {...item, sources:['traffic'], last_seen:item.observed_at, classification:'zombie', reachable:false, traffic_window_days:1};
  assert.equal(inventoryRows([row], true)[0].classification, 'unknown');
  assert.equal(projectOpenApi({ info:{version:'v1'}, openapi:'3.1.0', 'x-inferred':true,
    paths:{ [item.path]:{ get:{'x-evidence-refs':['ev-one']} } } }, inventoryRows([item]), 'v2'), null);
});
