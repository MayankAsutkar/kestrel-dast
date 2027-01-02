// Read-only view of the evaluator's public challenge projection and acquired lab runs.
// Expected outcomes and operator case mappings are never available to this module.
import { get } from './api.js';
import { handleAuthError, isCurrent, link, updateLabShell } from './app.js';
import { alertBox, badge, h, kv, mount, table } from './dom.js';
import { formatTime, statusClass } from './logic.js';

const shown = value => value === null || value === undefined || value === '' ? 'Not recorded' : String(value);
const measured = (value, unit = '') => value === null || value === undefined ? 'Not measured' : `${value}${unit}`;
const scored = value => value === null || value === undefined ? 'Not scored' : String(value);
const when = value => value ? formatTime(value) : 'Not recorded';
const section = (name, ...body) => h('section', { class: 'card' }, h('h2', {}, name), ...body);
const heading = () => [h('p', { class: 'eyebrow' }, 'LIVE LAB · EVALUATOR PUBLIC VIEW'),
  h('h1', {}, 'Judge-seeded lab challenge'),
  h('p', { class: 'lead' }, 'A developer-run seeded evaluation of approved laboratory cases. The historical 28-case benchmark is separate.')];

function scorecard(score) {
  if (!score) return section('Final scorecard', h('p', { class: 'muted' },
    'Pending. The evaluator publishes a score only after completed run results are recorded and the evaluation is finalized.'));
  return section('Final scorecard',
    h('p', { class: 'small muted' }, 'This score belongs only to the selected randomized evaluation. Historical benchmark results are separate.'),
    table(['Measure', 'Actual result'], [
      ['Selected cases', shown(score.total_selected)], ['Submitted cases', shown(score.submitted_cases)],
      ['True positives', shown(score.tp)], ['False positives', shown(score.fp)],
      ['True negatives', shown(score.tn)], ['False negatives', shown(score.fn)],
      ['Precision', scored(score.precision)], ['Recall', scored(score.recall)], ['F1', scored(score.f1)],
      ['Inconclusive', shown(score.inconclusive)], ['Unsupported', shown(score.unsupported)],
      ['Missing', shown(score.missing)], ['Duplicates', shown(score.duplicates)],
      ['Failed runs', shown(score.failed_runs)], ['Coverage', measured(score.coverage_pct, '%')],
      ['Completion', measured(score.completion_pct, '%')],
      ['Run duration samples', shown(score.latency_ms?.n)],
      ['Median total run duration', measured(score.latency_ms?.median, ' ms')],
      ['P95 total run duration', score.latency_ms?.n < 20 ? 'Insufficient sample' : measured(score.latency_ms?.p95_nearest_rank, ' ms')],
      ['Finding latency samples', shown(score.finding_latency_ms?.n)],
      ['Median verified finding latency', measured(score.finding_latency_ms?.median, ' ms')],
      ['P95 verified finding latency', score.finding_latency_ms?.n < 20 ? 'Insufficient sample' : measured(score.finding_latency_ms?.p95_nearest_rank, ' ms')],
      ['Warden requests', measured(score.request_count)],
      ['External model expenditure', measured(score.external_model_cost_minor, ' minor units')],
    ], 'Finalized randomized challenge scorecard'));
}

function content(challenge, runs) {
  if (challenge.status === 'unavailable') return [...heading(), alertBox('info', 'No challenge selected',
    'Run the separate Python evaluator to select approved cases. No expected answers are available to this Product server.')];
  const byRun = new Map(runs.map(run => [run.run_id, run]));
  const byCase = new Map((challenge.actual_results || []).map(result => [result.case_id, result]));
  const byMeasurement = new Map((challenge.run_measurements || []).map(row => [row.run_id, row]));
  const finalized = challenge.status === 'finalized';
  const runReference = id => byRun.get(id)?.status === 'completed'
    ? h('a', { href: link('scan', { run: id }) }, id)
    : h('span', { class: 'mono' }, id);
  return [...heading(),
    section('Challenge overview', kv([
      ['Challenge ID', challenge.challenge_id], ['Selected seed', challenge.seed],
      ['Selected case count', shown(challenge.selected_cases.length)],
      ['Evaluation mode', 'Randomized developer-run laboratory evaluation'],
      ['Evaluation status', badge(challenge.status.replaceAll('_', ' '), statusClass(challenge.status))],
      ['Historical benchmark', 'Separate 28-case dataset; no historical score is applied here'],
      ['Expected answers', 'Hidden from Kestrel'],
      ['Predictions recorded', when(challenge.predictions_recorded_at)],
    ])),
    section('Selected cases', h('div', { class: 'challengeCases' }, table(['Opaque case ID', 'Selection order', 'Finalized outcome', 'Completed run reference'],
      challenge.selected_cases.map(item => {
        const actual = byCase.get(item.case_id);
        return [h('span', { class: 'mono' }, item.case_id), shown(item.ordinal),
          finalized ? (actual ? actual.observed_result : 'Missing') : 'Pending finalization',
          actual ? runReference(actual.run_id) : 'Pending'];
      }), 'Opaque selected challenge cases'))),
    section('Completed run measurements',
      challenge.run_ids?.length ? null : h('p', { class: 'muted' }, 'Pending. No completed run has been associated with this selection.'),
      h('div', { class: 'challengeRuns' }, table(['Run reference', 'Product availability', 'Revision', 'Total run duration', 'Verified finding latency', 'Warden requests'],
      (challenge.run_ids || []).map(id => {
        const run = byRun.get(id);
        const metrics = byMeasurement.get(id);
        return [runReference(id), run?.status === 'completed' ? 'Acquired by Product' : 'Not in current Product run history',
          shown(run?.revision),
          measured(metrics?.total_run_ms ?? run?.detail?.metrics?.total_run_ms, ' ms'),
          measured(metrics?.change_to_finding_ms ?? run?.detail?.metrics?.change_to_finding_ms, ' ms'),
          measured(run?.detail?.metrics?.request_count)];
      }), 'Recorded challenge runs and measured latency'))),
    scorecard(challenge.scorecard),
    alertBox('info', 'Evaluation boundary',
      'The selected seed applies only to preapproved local cases. The offline Python evaluator holds case mappings and expected answers; this page displays its public projection and acquired Product run records.'),
  ];
}

export async function challengePage(root, ctx) {
  let busy = false;
  let lastSuccess = null;
  const update = async () => {
    if (busy || !isCurrent(ctx.token)) return;
    busy = true;
    try {
      const [{data:challenge}, {data:runs}, {data:health}] = await Promise.all([
        get('/api/challenge'), get('/api/lab/runs'), get('/api/lab/health'),
      ]);
      if (!isCurrent(ctx.token)) return;
      if (!Array.isArray(runs)) throw new Error('Invalid acquired run contract');
      updateLabShell(runs, health);
      lastSuccess = new Date().toISOString();
      mount(root, ...content(challenge, runs), h('p', { class: 'small muted' }, `LIVE LAB · refreshed ${when(lastSuccess)}`));
    } catch (err) {
      if (!isCurrent(ctx.token) || handleAuthError(err)) return;
      updateLabShell([], {ready:false});
      mount(root, ...heading(), alertBox('error', 'Challenge unavailable',
        `Last successful update: ${when(lastSuccess)}. ${err.message || 'Read failed.'}`));
    } finally { busy = false; }
  };
  await update();
  const timer = setInterval(() => {
    if (!isCurrent(ctx.token)) { clearInterval(timer); return; }
    if (!document.hidden) update();
  }, 5000);
}
