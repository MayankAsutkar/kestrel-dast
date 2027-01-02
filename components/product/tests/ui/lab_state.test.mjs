// Live lab state and presentation logic. Run: node --test tests/ui/
import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  approvalStatus, classificationHistory, deploymentStages, findingTotals, formatDuration, historicalResolutions, overallOutcome, refundExposure, ruleRecord,
  runCases, runEvidence, runFindings, safeHref, selectRun, trafficText,
} from '../../ui/js/logic.js';

const run = (n, status = 'completed', extra = {}) => ({ run_id: `run-${n}`, revision: `lab-rev-${n}`, status,
  detail: { run_id: `run-${n}`, revision: `lab-rev-${n}`, timestamps: { T0: 't0' }, ...extra } });

test('selection follows the latest deployment unless an older run is explicitly requested', () => {
  const runs = [run(3), run(2), run(1)];
  assert.equal(selectRun(runs, null).run.revision, 'lab-rev-3');
  assert.equal(selectRun(runs, null).mode, 'latest');
  const pinned = selectRun(runs, 'run-1');
  assert.equal(pinned.run.revision, 'lab-rev-1');
  assert.equal(pinned.mode, 'historical');
  assert.equal(pinned.latest.revision, 'lab-rev-3');
  assert.equal(selectRun(runs, 'run-3').mode, 'latest');
  assert.equal(selectRun(runs, 'run-9').mode, 'missing');
  assert.equal(selectRun([], null).mode, 'empty');
});

test('a newly received deployment becomes the followed run; V1 stays only when pinned', () => {
  const before = [run(1)];
  const after = [run(2, 'running'), run(1)];
  assert.equal(selectRun(before, null).run.revision, 'lab-rev-1');
  assert.equal(selectRun(after, null).run.revision, 'lab-rev-2');
  assert.equal(selectRun(after, null).run.status, 'running');
  assert.equal(selectRun(after, 'run-1').mode, 'historical');
});

test('V1 to V2 to V3 lifecycle keeps latest, counts and per-run findings consistent', () => {
  const f = (id, status, runId, retest) => ({ finding_id: id, status, run_id: runId, ...(retest ? { retest_run_id: retest } : {}) });
  const v1 = run(1, 'completed', { findings: [], verification: { outcome: 'secure' } });
  const v2 = run(2, 'completed', { findings: [f('a', 'open', 'run-2'), f('b', 'open', 'run-2')], verification: { outcome: 'violation' } });
  const v3 = run(3, 'completed', { findings: [f('a', 'resolved', 'run-2', 'run-3'), f('b', 'resolved', 'run-2', 'run-3')], verification: { outcome: 'secure' } });
  const global = [f('a', 'resolved', 'run-2', 'run-3'), f('b', 'resolved', 'run-2', 'run-3')];
  const sel = selectRun([v3, v2, v1], null);
  assert.equal(sel.run.revision, 'lab-rev-3');
  assert.deepEqual(findingTotals(global), { total: 2, open: 0, resolved: 2 });
  assert.equal(runFindings(v3.detail).resolved.length, 2);
  assert.equal(runFindings(v3.detail).confirmed.length, 0, 'a secure retest confirms no new findings');
  assert.equal(runFindings(v2.detail).confirmed.length, 2);
  assert.equal(runFindings(v1.detail).confirmed.length, 0);
});

test('deployment stages advance only on recorded boundaries', () => {
  const running = run(2, 'running', { timestamps: { T0: 'a', T2: 'b' }, inventory: [{}, {}], tests: [{}, {}, {}], planned_checks: 21 });
  const stages = deploymentStages(running);
  assert.deepEqual(stages.map((s) => s.status), ['done', 'done', 'active', 'pending', 'pending', 'pending']);
  assert.equal(stages[1].detail, '2 endpoints observed');
  assert.equal(stages[3].detail, '3 of 21 checks');
  const complete = deploymentStages(run(2, 'completed', { timestamps: { T0: 'a', T2: 'b', T3: 'c', verification_completed: 'd', completed_at: 'e' }, verification: { outcome: 'violation' } }));
  assert.ok(complete.every((s) => s.status === 'done'));
  assert.equal(complete[4].detail, 'violation');
  const leakyNewPage = run(3, 'completed', { timestamps: { verification_completed: 'd' }, verification: { outcome: 'secure' }, findings: [{ status: 'open', run_id: 'run-3' }] });
  assert.equal(deploymentStages(leakyNewPage)[4].detail, 'violation', 'the progress list agrees with the headline');
  const incomplete = deploymentStages(run(4, 'incomplete', { timestamps: { T0: 'a' } }));
  assert.deepEqual(incomplete.map((s) => s.status), ['done', 'not_reached', 'not_reached', 'not_reached', 'not_reached', 'not_reached']);
});

test('run findings separate confirmations from retest resolutions', () => {
  const v2 = { run_id: 'run-2', findings: [{ status: 'open', run_id: 'run-2' }, { status: 'open', run_id: 'run-2' }] };
  const v3 = { run_id: 'run-3', findings: [{ status: 'resolved', run_id: 'run-2', retest_run_id: 'run-3' }] };
  assert.equal(runFindings(v2).confirmed.length, 2);
  assert.equal(runFindings(v2).resolved.length, 0);
  assert.equal(runFindings(v3).confirmed.length, 0);
  assert.equal(runFindings(v3).resolved.length, 1);
  assert.deepEqual(runFindings({ run_id: 'run-1' }), { confirmed: [], resolved: [] });
  assert.deepEqual(findingTotals([{ status: 'resolved' }, { status: 'open' }, { status: 'resolved' }]), { total: 3, open: 1, resolved: 2 });
});

test('historical retests remain visible after findings reopen', () => {
  const first = { finding_id: 'a', title: 'A', revision: 'lab-rev-2', retest_revision: 'lab-rev-3',
    retest_run_id: 'run-3', status: 'resolved', evidence_refs: ['original'], retest_evidence_refs: ['retest'] };
  const second = { ...first, retest_revision: 'lab-rev-5', retest_run_id: 'run-5', retest_evidence_refs: ['second-retest'] };
  const runs = [run(6, 'completed', { findings: [{ ...first, status: 'open', run_id: 'run-6' }] }),
    run(5, 'completed', { findings: [second] }), run(3, 'completed', { findings: [first] })];
  const history = historicalResolutions(runs, [{ finding_id: 'a', status: 'open' }]);
  assert.deepEqual(history.map((item) => item.retest_revision), ['lab-rev-5', 'lab-rev-3']);
  assert.deepEqual(history.map((item) => item.current_status), ['open', 'open']);
  assert.deepEqual(history.map((item) => item.retest_evidence_refs), [['second-retest'], ['retest']]);
  assert.equal(historicalResolutions(runs, []).length, 2, 'missing current catalogue entries do not erase acquired retests');
});

test('a run that disagrees with its evidence keeps violations and reports no resolution', () => {
  const inventory = [{ method: 'GET', path: '/api/me', classification: 'active' }];
  const saved = () => run(3, 'completed', { state: 'completed', inventory, findings: [
    { finding_id: 'a', status: 'resolved', run_id: 'run-2', retest_run_id: 'run-3' },
    { finding_id: 'b', status: 'open', run_id: 'run-3' }] });
  const ids = (cases) => [cases.confirmed.map((f) => f.finding_id), cases.resolved.map((f) => f.finding_id)];
  assert.deepEqual(ids(runCases(saved())), [['b'], ['a']]);
  assert.equal(historicalResolutions([saved()], []).length, 1);
  for (const change of [
    (item) => { item.run_id = 'run-9'; }, (item) => { item.detail.run_id = 'run-9'; },
    (item) => { item.revision = 'lab-rev-9'; }, (item) => { item.status = 'halted'; },
  ]) {
    const item = saved();
    change(item);
    assert.deepEqual(ids(runCases(item)), [['b'], []]);
    assert.deepEqual(historicalResolutions([item], []), []);
    assert.deepEqual(classificationHistory([item]).revisions, []);
    assert.equal(runEvidence(item), item.run_id === item.detail.run_id ? item.detail : undefined);
  }
  assert.deepEqual(runCases(undefined), { confirmed: [], resolved: [] });
});

test('refund exposure is computed from recorded amounts and never invented', () => {
  assert.deepEqual(refundExposure({ fare_minor: 12000, paid_minor: 12000, refunded_minor: 15000 }),
    { paid: 12000, refunded: 15000, fare: 12000, excess: 3000, refundedPct: 125, excessPct: 25, withinRule: false });
  assert.deepEqual(refundExposure({ fare_minor: 12000, paid_minor: 12000, refunded_minor: 3000 }),
    { paid: 12000, refunded: 3000, fare: 12000, excess: 0, refundedPct: 25, excessPct: 0, withinRule: true });
  assert.equal(refundExposure({}), null);
  assert.equal(refundExposure(undefined), null);
});

test('classification history shows a route changing between revisions', () => {
  const inv = (c) => [{ method: 'GET', path: '/api/me', classification: 'active' }, { method: 'GET', path: '/api/legacy/search', classification: c }];
  const history = classificationHistory([run(2, 'completed', { inventory: inv('zombie') }), run(1, 'completed', { inventory: inv('active') })]);
  assert.deepEqual(history.revisions.map((r) => r.revision), ['lab-rev-1', 'lab-rev-2']);
  const legacy = history.rows.find((r) => r.endpoint.endsWith('legacy/search'));
  assert.deepEqual(legacy.cells, ['active', 'zombie']);
  assert.equal(legacy.changed, true);
  assert.equal(history.rows.find((r) => r.endpoint.endsWith('/me')).changed, false);
});

test('durations render readable seconds and missing values stay missing', () => {
  assert.equal(formatDuration(6538.357), '6.54 s');
  assert.equal(formatDuration(450), '450 ms');
  assert.equal(formatDuration(null), null);
  assert.equal(formatDuration(undefined), null);
});

test('a version is secure only when new-page and AI-suggested tests agree', () => {
  const detail = (extra) => ({ run_id: 'run-1', verification: { outcome: 'secure' }, findings: [], ...extra });
  assert.equal(overallOutcome({}), undefined);
  assert.equal(overallOutcome(detail()), 'secure', 'runs recorded before these checks keep their result');
  assert.equal(overallOutcome(detail({ release_checks: { status: 'completed', rules: [{ outcome: 'secure' }] }, extra_tests: { status: 'none' } })), 'secure');
  assert.equal(overallOutcome(detail({ findings: [{ status: 'open', run_id: 'run-1' }] })), 'violation');
  assert.equal(overallOutcome(detail({ release_checks: { status: 'incomplete' } })), 'inconclusive');
  assert.equal(overallOutcome(detail({ extra_tests: { status: 'completed', rules: [{ outcome: 'inconclusive' }] } })), 'inconclusive');
  assert.equal(overallOutcome(detail({ follow_up_tests: { status: 'incomplete' } })), 'inconclusive');
  assert.equal(overallOutcome({ ...detail(), verification: { outcome: 'violation' }, release_checks: { status: 'incomplete' } }), 'violation');
});

test('proof is found by finding, not by category', () => {
  const detail = { rules: [{ finding_id: 'a', category: 'x' }], release_checks: { rules: [{ finding_id: 'b', category: 'x' }] }, extra_tests: { rules: [{ finding_id: 'c' }] } };
  assert.deepEqual(['a', 'b', 'c'].map((id) => ruleRecord(detail, id)?.finding_id), ['a', 'b', 'c']);
  assert.equal(ruleRecord(detail, 'd'), null);
  assert.equal(ruleRecord(undefined, 'a'), null);
});

test('tickets are offered only after approval, and never for a dismissed finding', () => {
  const at = (status, state = 'open') => approvalStatus({ status: state, review: { status } });
  assert.deepEqual([at('waiting').waiting, at('waiting').ticket], [true, false]);
  assert.equal(at('confirmed').ticket, true);
  assert.equal(at('dismissed').ticket, false);
  assert.equal(at('not_required').ticket, true);
  assert.equal(at('waiting', 'resolved').waiting, false);
  assert.equal(approvalStatus({}).ticket, false);
  assert.equal(safeHref('/api/lab/findings/finding-a/ticket.md'), '/api/lab/findings/finding-a/ticket.md');
  assert.equal(safeHref('/api/lab/findings/../ticket.md'), '#/');
  assert.equal(safeHref('/api/lab/runs/run-1/halt'), '#/');
});

test('traffic text separates unused from unknown', () => {
  assert.equal(trafficText(undefined).last, 'unknown');
  assert.equal(trafficText({ note: 'x' }).use, 'None in 90 days');
  assert.deepEqual(trafficText({ last_seen_days_ago: 41, requests_30d: 0, requests_90d: 1200 }), { last: '41 days ago', use: '0 in 30 days · 1,200 in 90 days' });
});
