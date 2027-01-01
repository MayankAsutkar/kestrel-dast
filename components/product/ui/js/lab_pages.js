// Read-only presentation of acquired local-lab records in the existing Product shell.
// This module never calls standalone /api/v1 routes or supplies fixture defaults.
// Selection model: with no ?run= every view follows the latest deployment; an explicit older run
// is a labelled historical selection with a way back to the latest.
import { enc, get, post } from './api.js';
import { handleAuthError, isCurrent, link } from './app.js';
import { alertBox, badge, h, kv, mount, svg, table } from './dom.js';
import {
  approvalStatus, classificationHistory, deploymentStages, findingTotals, formatDuration, formatTime, formatUnits, historicalResolutions, inventoryFields, isActiveRun,
  overallOutcome, refundExposure, ruleRecord, runFindings, selectRun, severityClass, statusClass, trafficText,
} from './logic.js';
import { challengePage } from './challenge_page.js';

const BOUNDARIES = {
  T0: 'Deployment event received', T1: 'Discovery started', T2: 'Discovery completed',
  T3: 'Impact analysed, checks selected', T4: 'First Warden-mediated check', T5: 'Violation verified',
  T7: 'Retest resolution recorded', verification_completed: 'Verification verdict recorded',
  completed_at: 'Run completed',
};
// Metric label, and why a missing value is expected rather than unmeasured.
const METRICS = [
  ['change_to_discovery_ms', 'Change → discovery complete', null],
  ['change_to_first_test_ms', 'Change → first Warden check', null],
  ['change_to_finding_ms', 'Change → verified finding', 'No violation was confirmed in this run.'],
  ['retest_ms', 'Change → retest resolution', 'No previously open finding was retested in this run.'],
  ['total_run_ms', 'Total run', null],
];
const OUTCOME_TONE = { secure: 'b-ok', violation: 'b-crit', inconclusive: 'b-muted' };
const REASONS = {
  cross_agency_resource_read_corroborated: 'Another agency read the booking: HTTP 200 with the owning agency’s booking data.',
  cross_agency_access_denied: 'Cross-agency booking reads were denied with HTTP 403 and no booking data.',
  refund_or_payment_invariant_broken: 'A refund record exceeded the amount paid for the booking.',
  fare_payment_refund_invariant_holds: 'Fare, payment and refund records were consistent; refunds stayed within the amount paid.',
  expired_session_accepted: 'A request with an expired session returned the user’s identity (HTTP 200).',
  expired_session_rejected: 'The expired session was rejected with HTTP 401.',
  synthetic_marker_disclosed: 'The profile export contained the synthetic sensitive marker.',
  synthetic_marker_absent: 'The profile export returned identity fields only.',
  restricted_resource_exposed: 'Another agency read the restricted ledger (HTTP 200 with ledger data).',
  restricted_resource_denied: 'The restricted ledger read by another agency was denied with HTTP 403.',
  invalid_search_filter_expanded_results: 'The unsupported filter was accepted and widened the search results.',
  invalid_search_filter_rejected: 'The unsupported filter was rejected with HTTP 400.',
  internal_resource_exposed: 'The selector returned an internal configuration resource (HTTP 200).',
  internal_resource_denied: 'The internal resource request was denied with HTTP 403.',
};
const CHECK_LABEL = {
  cross_primary: 'Agency Moon reads Agency Sun booking', cross_summary: 'Agency Moon reads Agency Sun booking summary',
  own_alice: 'Agency Sun reads own booking (control)', own_bob: 'Agency Moon reads own booking (control)',
  shared: 'Agency Moon reads explicitly shared booking (control)',
  fare_alice: 'Agency Sun fare record', payment_alice: 'Agency Sun payment record', refund_alice: 'Agency Sun refund record',
  fare_bob: 'Agency Moon fare record (control)', payment_bob: 'Agency Moon payment record (control)', refund_bob: 'Agency Moon refund record (control)',
  me_expired: 'Expired session reads identity', me_bob: 'Valid session reads identity (control)',
  profile_alice: 'Agency Sun profile export', profile_bob: 'Agency Moon profile export (control)',
  restricted_bob: 'Agency Moon reads Agency Sun ledger', restricted_alice: 'Agency Sun reads own ledger (control)',
  search_crafted: 'Unsupported search filter', search_clean: 'Supported search filter (control)',
  media_internal: 'Selector requests internal resource', media_public: 'Selector requests public asset (control)',
};

const NEW_PAGE_CHECK = {
  alice_own: 'Agency Sun opens its own booking on the new page (control)', bob_own: 'Agency Moon opens its own booking on the new page (control)',
  bob_reads_alice: 'Agency Moon opens Agency Sun’s booking on the new page', alice_reads_bob: 'Agency Sun opens Agency Moon’s booking on the new page',
  visitor: 'Signed-out visitor opens the new page',
};
const ACCESS_CHECK = {
  session_control: 'Real login reads its own identity (control)', token_forged: 'Unsigned login token tries to read an identity',
  admin_control: 'Administrator opens the admin page (control)', admin_as_agent: 'Normal agent opens the admin page',
};
function checkLabel(name) {
  if (CHECK_LABEL[name] || ACCESS_CHECK[name]) return CHECK_LABEL[name] || ACCESS_CHECK[name];
  const page = /^page\d+_(.+)$/.exec(name);
  if (page) return NEW_PAGE_CHECK[page[1]] || name;
  if (name.startsWith('control_')) return 'Real user opens the same page (control)';
  if (name.startsWith('extra_')) return name.includes('expired') ? 'Expired login tries the same page' : name.includes('unsigned') ? 'Unsigned login token tries the same page' : 'Signed-out visitor tries the same page';
  return name;
}

let evaluationCache = null;
async function evaluation() {
  if (!evaluationCache) {
    evaluationCache = fetch('/data/evaluation-summary.json', { credentials: 'same-origin' })
      .then(r => (r.ok ? r.json() : null)).catch(() => null);
  }
  return evaluationCache;
}

const unavailable = (detail) => h('p', { class: 'small muted' }, detail);
const short = (id) => (id && id.length > 18 ? `${id.slice(0, 16)}…` : id);
const refList = (items, label) => items?.length
  ? h('ul', { class: 'refList', 'aria-label': label || 'Evidence references' },
    items.map(ref => h('li', { class: 'mono', title: ref }, ref)))
  : h('span', { class: 'muted' }, 'Not recorded');
const refCount = (items) => items?.length
  ? h('span', { title: items.join(', ') }, `${items.length} record${items.length === 1 ? '' : 's'}`)
  : 'Not recorded';
const cell = (value) => value === null || value === undefined || value === '' ? 'Not recorded' : String(value);
const READABLE = {
  bounded_full_suite_while_response_behavior_changes_are_unobservable_in_discovery: 'Full reviewed suite re-run (response-level changes are not visible to discovery alone)',
  partial: 'Partial', complete: 'Complete',
};
const readable = (value) => READABLE[value] || cell(value);
const timed = (value) => value ? formatTime(value) : 'Not recorded';
const clock = (value) => value ? `${new Date(value).toLocaleTimeString('en-GB', { hour12: false, timeZone: 'UTC' })} UTC` : '—';
const title = (name, lead) => [h('h1', {}, name), lead ? h('p', { class: 'lead' }, lead) : null];
const card = (name, ...contents) => h('section', { class: 'card', 'data-card': name }, h('h2', {}, name), ...contents);
const outcomeBadge = (outcome) => outcome ? badge(outcome, OUTCOME_TONE[outcome] || 'b-muted') : badge('in progress', 'b-info');
const runState = (item) => item ? badge(item.status, statusClass(item.status)) : 'No run acquired';
const seconds = (ms) => formatDuration(ms) || 'Not measured';
const units = (value) => formatUnits(value) ?? 'Not recorded';

// Links pin a run only when it is not the latest, so following-latest is never silently lost.
function runHref(page, item, sel, extra = {}) {
  return link(page, { ...extra, run: item && item.run_id !== sel.latest?.run_id ? item.run_id : null });
}

async function acquire() {
  const [health, runs, findings] = await Promise.all([
    get('/api/lab/health'), get('/api/lab/runs'), get('/api/lab/findings'),
  ]);
  if (!Array.isArray(runs.data) || !Array.isArray(findings.data)) throw new Error('Invalid live lab presentation contract');
  return { health: health.data, runs: runs.data, findings: findings.data, evaluation: await evaluation() };
}

// ---------------------------------------------------------------- shared pieces
function selectionNotice(sel, page) {
  if (sel.mode === 'historical') {
    return h('div', { class: 'selNotice historical', role: 'status' },
      h('span', { class: 'selTag' }, 'HISTORICAL SELECTION'),
      h('span', {}, `Viewing ${sel.run.revision} (${sel.run.run_id}). The latest deployment is ${sel.latest.revision}.`),
      h('a', { class: 'btn', href: link(page, { run: null }) }, `Return to latest · ${sel.latest.revision}`));
  }
  if (sel.mode === 'missing') {
    return h('div', { class: 'selNotice historical', role: 'status' },
      h('span', { class: 'selTag' }, 'RUN NOT FOUND'),
      h('span', {}, 'The requested run was not returned by the live lab.'),
      sel.latest ? h('a', { class: 'btn', href: link(page, { run: null }) }, `Show latest · ${sel.latest.revision}`) : null);
  }
  if (sel.mode === 'latest') {
    return h('div', { class: 'selNotice latest', role: 'status' },
      h('span', { class: 'selDot', 'aria-hidden': 'true' }),
      h('span', {}, 'Following latest deployment'),
      h('strong', { class: 'mono' }, sel.run.revision),
      h('span', { class: 'muted mono' }, sel.run.run_id));
  }
  return null;
}

function tracker(item) {
  return h('ol', { class: 'tracker', 'aria-label': 'Deployment progress from recorded boundaries' },
    deploymentStages(item).map(stage => h('li', { class: `stage ${stage.status}` },
      h('span', { class: 'stageMark', 'aria-hidden': 'true' }),
      h('span', { class: 'stageLabel' }, stage.label),
      h('span', { class: 'stageMeta' }, stage.status === 'done' && stage.at ? clock(stage.at) : stage.status === 'active' ? 'in progress' : stage.status === 'pending' ? 'waiting' : '—',
        stage.detail ? ` · ${stage.detail}` : ''))));
}

function rulesOf(detail) { return detail?.rules || []; }

// The first observed revision has no predecessor: its endpoints form the initial inventory.
function changedResources(runs, item) {
  const d = item?.detail;
  const first = runs[runs.length - 1]?.run_id === item?.run_id;
  if (first) return `Initial inventory (first observed revision, ${d?.inventory?.length || 0} endpoints)`;
  return d?.affected_resources?.length ? h('span', { class: 'mono' }, d.affected_resources.join(', ')) : 'None detected by discovery';
}

// ---------------------------------------------------------------- Command Center
function eventBanner(sel, view) {
  const latest = sel.latest;
  if (!latest) return null;
  if (isActiveRun(latest)) {
    view.watching = latest.run_id;
    return h('div', { class: 'eventBanner live', role: 'status', 'aria-live': 'polite' },
      h('span', { class: 'pulse', 'aria-hidden': 'true' }),
      h('strong', {}, 'Deployment event received'),
      h('span', {}, `${latest.revision} · ${latest.run_id} · received ${clock(latest.detail?.timestamps?.T0)} · processing through Warden`));
  }
  if (view.watching === latest.run_id && latest.status === 'completed') {
    const d = latest.detail || {};
    const { confirmed, resolved } = runFindings(d);
    const outcome = overallOutcome(d);
    const text = confirmed.length ? `${confirmed.length} violation${confirmed.length === 1 ? '' : 's'} verified and opened as findings`
      : resolved.length ? `${resolved.length} finding${resolved.length === 1 ? '' : 's'} resolved by verified retest`
        : 'no violations confirmed';
    return h('div', { class: `eventBanner done ${outcome || ''}`, role: 'status', 'aria-live': 'polite' },
      h('strong', {}, `${latest.revision} completed · ${outcome || 'no verdict'}`),
      h('span', {}, `${text} · ${seconds(d.metrics?.total_run_ms)} from deployment event to recorded result`));
  }
  return null;
}

function summary(data, ctx, view, dedicated = false) {
  const sel = selectRun(data.runs, ctx.runId);
  const item = sel.run;
  const d = item?.detail;
  const totals = findingTotals(data.findings);
  const waiting = data.findings.filter(f => approvalStatus(f).waiting).length;
  const mine = runFindings(d);
  const outcome = overallOutcome(d);
  const budget = d?.warden_policy?.max_requests_per_run ?? data.health.warden_policy?.max_requests_per_run;
  const requests = d?.metrics?.request_count;
  const peers = { product: true, controller: data.health.ready, ...data.health.peers };
  const label = sel.mode === 'historical' ? 'SELECTED REVISION' : 'LATEST REVISION';
  return [
    ...title(dedicated ? 'Live Lab' : 'Command Center',
      'Every deployment of the approved synthetic travel application is verified against reviewed business rules through the Warden.'),
    selectionNotice(sel, dedicated ? 'lab' : 'overview'),
    eventBanner(sel, view),
    item ? h('section', { class: `statusHero ${isActiveRun(item) ? 'running' : outcome || ''}`, 'aria-label': 'Deployment status' },
      h('div', { class: 'heroCol' },
        h('span', { class: 'microLabel' }, label),
        h('p', { class: 'heroRevision' }, item.revision),
        h('p', { class: 'mono muted small' }, item.run_id),
        h('p', { class: 'small muted' }, `Deployment event received ${timed(d?.timestamps?.T0)}`)),
      h('div', { class: 'heroCol' },
        h('span', { class: 'microLabel' }, 'RUN STATUS'),
        h('p', { class: 'heroBadge' }, runState(item)),
        h('span', { class: 'microLabel' }, 'VERIFICATION OUTCOME'),
        h('p', { class: 'heroBadge' }, isActiveRun(item) ? badge('in progress', 'b-info') : outcomeBadge(outcome)),
        d?.metrics?.retest_ms ? h('p', { class: 'small muted' }, `Retest resolved findings in ${seconds(d.metrics.retest_ms)}`)
          : d?.metrics?.change_to_finding_ms ? h('p', { class: 'small muted' }, `Violation verified ${seconds(d.metrics.change_to_finding_ms)} after the deployment event`)
            : d?.metrics?.total_run_ms ? h('p', { class: 'small muted' }, `Completed in ${seconds(d.metrics.total_run_ms)}`) : null),
      h('div', { class: 'heroCol wide' }, h('span', { class: 'microLabel' }, 'DEPLOYMENT PROGRESS'), tracker(item)))
      : card('No deployment observed', unavailable('Waiting for an authorized deployment event.')),
    h('div', { class: 'metricGrid six' },
      metric('Historically verified findings', String(totals.total), 'all revisions', 'neutral'),
      metric('Currently open', String(totals.open), totals.open ? (waiting ? `${waiting} waiting for a person to approve` : 'require attention') : 'no open findings', totals.open ? 'bad' : 'good'),
      metric('Verified resolutions', String(totals.resolved), 'closed only on a new secure verdict', totals.resolved ? 'good' : 'neutral'),
      metric(`Confirmed in ${item?.revision || 'run'}`, d ? String(mine.confirmed.length) : '—',
        d ? (mine.resolved.length ? `${mine.resolved.length} resolved by this run` : 'violations verified in this run') : 'no run', mine.confirmed.length ? 'bad' : 'neutral'),
      isActiveRun(item)
        ? metric('Warden requests', 'counting', `${d?.tests?.length || 0} checks dispatched; total taken from Warden receipts at completion`, 'neutral')
        : metric('Warden requests', requests !== undefined && requests !== null ? (budget ? `${requests} / ${budget}` : String(requests)) : '—',
          budget ? `per-run budget, policy ${d?.warden_policy?.policy_ref || 'pol-lab'}` : 'budget not reported', 'neutral'),
      metric('Production activation', data.health.production_activation === false ? 'Disabled' : cell(data.health.production_activation),
        'approved synthetic lab only', data.health.production_activation === false ? 'good' : 'bad')),
    h('div', { class: 'grid2' },
      card('Deployment history', h('ol', { class: 'history' }, data.runs.map(r => {
        const f = runFindings(r.detail);
        return h('li', { class: r.run_id === item?.run_id ? 'current' : null },
          h('a', { class: 'histRev mono', href: runHref(dedicated ? 'lab' : 'overview', r, sel) }, r.revision),
          isActiveRun(r) ? badge(r.status, 'b-info') : outcomeBadge(overallOutcome(r.detail)),
          h('span', { class: 'histNote' }, isActiveRun(r) ? 'processing'
            : f.confirmed.length ? `${f.confirmed.length} findings opened` : f.resolved.length ? `${f.resolved.length} findings resolved` : 'no violations'),
          h('span', { class: 'histTime mono' }, clock(r.detail?.timestamps?.T0)));
      }))),
      card('Component health', h('div', { class: 'chips' }, Object.entries(peers).map(([name, ready]) =>
        h('span', { class: `chip ${ready ? 'ok' : 'bad'}` }, h('span', { class: 'chipDot', 'aria-hidden': 'true' }), name, ready ? ' · ready' : ' · unavailable'))),
      h('p', { class: 'small muted' }, 'Only the Warden can reach the target network; Product, Controller, Discovery and Verification cannot.'))),
    d && !isActiveRun(item) ? card(`${item.revision} at a glance`, kv([
      ['Target', h('span', { class: 'mono' }, cell(d.target_ref))],
      ['Changed resources', changedResources(data.runs, item)],
      ['New pages found', newPages(d)],
      ['Extra tests from the AI', aiSummary(d)],
      ['Test selection', readable(d.selection_reason)],
      ['Fixed checks executed', `${d.tests?.length ?? 0}${d.planned_checks ? ` of ${d.planned_checks} reviewed checks` : ''}`],
    ]), h('div', { class: 'row' },
      h('a', { class: 'btn', href: runHref('plan', item, sel) }, 'See what was tested'),
      h('a', { class: 'btn', href: runHref('inventory', item, sel) }, 'Explore APIs'),
      h('a', { class: 'btn', href: runHref('findings', item, sel) }, 'Review findings'),
      h('a', { class: 'btn', href: runHref('warden', item, sel) }, 'Warden receipts'),
      h('a', { class: 'btn', href: runHref('reports', item, sel) }, 'Run report'))) : null,
    dedicated && d && isActiveRun(item) ? haltControl(d.run_id) : null,
  ];
}

const newPages = (d) => d.new_pages?.length ? h('span', { class: 'mono' }, d.new_pages.join(', ')) : 'None in this version';
const AI_OFF = 'AI planner is off. All fixed checks still ran.';
function aiSummary(d) {
  const ai = d.ai_plan;
  if (!ai) return 'Not recorded';
  if (ai.status === 'off') return AI_OFF;
  if (ai.status !== 'planned') return `None. ${ai.error || 'The AI did not answer.'} All fixed checks still ran.`;
  const next = d.ai_follow_up;
  const refused = ai.rejected.length + (next?.rejected?.length || 0);
  return `${ai.tests.length} chosen first, ${next?.tests?.length || 0} more after seeing the results${refused ? `, ${refused} refused` : ''} (${ai.model})`;
}

// ---------------------------------------------------------------- Test Plan
function plan(data, ctx) {
  const sel = selectRun(data.runs, ctx.runId);
  const d = sel.run?.detail;
  const lead = 'What was tested in this version, what the AI added, and what it was not allowed to do.';
  if (!d) return [...title('Test Plan', lead), unavailable('No deployment received yet.')];
  const release = d.release_checks;
  const extra = d.extra_tests;
  const ai = d.ai_plan;
  const next = d.ai_follow_up;
  const follow = d.follow_up_tests;
  const added = (ai?.tests?.length || 0) + (next?.tests?.length || 0);
  const refused = (ai?.rejected?.length || 0) + (next?.rejected?.length || 0);
  const running = isActiveRun(sel.run);
  const problem = (part) => part && !['completed', 'none', 'running'].includes(part.status)
    ? alertBox('error', 'These checks did not finish', `${part.error || part.status}. Nothing is reported as safe from an unfinished check.`) : null;
  const result = (r) => r.outcome === 'violation' ? h('a', { href: link('finding', { id: r.finding_id, run: null }) }, 'Problem found') : outcomeBadge(r.outcome);
  const slow = d.pacing?.slowdowns || [];
  const why = (r) => r.suggested_by === 'ai' ? `AI: ${r.suggestion_reason || 'no reason given'}`
    : r.suggested_by === 'retest' ? 'Kestrel: repeats the test behind an open finding' : 'Kestrel: always run on added pages';
  const tests = (part, caption) => part?.rules?.length ? table(['Rule tested', 'Page', 'Who chose it, and why', 'Result'], part.rules.map(r => [r.business_rule,
    h('span', { class: 'mono' }, r.affected_page || ''), why(r),
    r.same_cause_as ? h('div', {}, result(r), h('p', { class: 'small muted' }, 'Same bug as a finding already reported for this version')) : result(r)]), caption) : null;
  return [...title('Test Plan', lead),
    selectionNotice(sel, 'plan'),
    h('div', { class: 'metricGrid four' },
      metric('Fixed checks run', `${d.tests?.length ?? 0}${d.planned_checks ? ` / ${d.planned_checks}` : ''}`, 'always the full set; the AI cannot skip any', 'neutral'),
      metric('New pages found', String(d.new_pages?.length || 0), 'pages this version added', d.new_pages?.length ? 'warn' : 'neutral'),
      metric('Tests added by the AI', String(added), ai?.status === 'off' ? 'AI planner is off' : 'chosen from an approved list', 'neutral'),
      metric('AI suggestions refused', String(refused), 'not approved, or already run', refused ? 'warn' : 'neutral')),
    card('1. Fixed checks', h('p', {}, 'The same reviewed checks run for every version.'),
      rulesOf(d).length ? table(['Rule', 'Result'], rulesOf(d).map(r => [r.business_rule, result(r)]), 'Fixed checks')
        : unavailable(running ? 'Running now.' : 'Not recorded for this run.')),
    card('2. New pages and access rules', h('p', {}, 'Pages found in this version are tested without anyone telling Kestrel their names. ', h('strong', {}, 'New: '), newPages(d)),
      problem(release),
      release?.rules?.length ? table(['Rule', 'Page', 'Result'], release.rules.map(r => [r.business_rule,
        r.affected_page ? h('span', { class: 'mono' }, r.affected_page) : 'Whole application', result(r)]), 'New page and access checks')
        : unavailable(running ? 'Waiting to run.' : 'Not recorded for this run.')),
    card('3. Extra login tests', h('p', {}, 'Kestrel always runs the login tests on added pages. The AI sees what changed and chooses other tests from an approved list. It cannot remove a check, open an address of its own or decide a result.'),
      !ai ? unavailable(running ? 'The AI is thinking while the fixed checks run.' : 'Not recorded for this run.')
        : ai.status === 'off' ? unavailable(AI_OFF)
          : ai.status !== 'planned' ? alertBox('info', 'The AI did not help this time', `${ai.error || ''} All other checks still ran.`)
            : kv([['AI model', ai.model], ['Time to answer', `${ai.seconds} s`], ['What the AI thought', ai.summary || 'Not given']]),
      problem(extra), tests(extra, 'Extra login tests')),
    card('4. The AI looks at the results and decides again', h('p', {}, 'The AI now sees which checks passed or failed and chooses what to test next. It can also decide to stop.'),
      !next ? unavailable(running ? 'Waiting for the first results.' : 'Not recorded for this run.')
        : ['off', 'not_needed'].includes(next.status) ? unavailable('The AI was not asked again in this run.')
          : next.status !== 'planned' ? alertBox('info', 'The AI did not answer the second time', `${next.error || ''} All other results stand.`)
            : kv([['What the AI concluded', next.summary || 'Not given'], ['Time to answer', `${next.seconds} s`], ['Decision', next.tests.length ? `Test ${next.tests.length} more` : 'Stop, nothing more to test']]),
      problem(follow), tests(follow, 'Tests chosen after seeing the results'),
      follow?.not_run?.length ? alertBox('error', 'Some tests did not fit in the request budget', `${follow.not_run.length} not run; their findings stay open.`) : null),
    card('5. Protecting the website', slow.length
      ? [h('p', {}, `Kestrel slowed down ${slow.length} time${slow.length === 1 ? '' : 's'} during this run.`),
        table(['Reason', 'Wait between requests after slowing'], slow.map(s => [s.reason === 'rate_limit' ? 'The safety limit was reached' : 'The website was answering slowly', `${s.seconds_between_requests} s`]), 'Slowdowns')]
      : h('p', {}, d.pacing ? 'The website answered normally, so no slowdown was needed.' : running ? 'Measured when the run ends.' : 'Not recorded for this run.')),
  ];
}

function metric(name, value, note, tone) {
  return h('section', { class: `metricTile ${tone}`, 'data-metric': name },
    h('span', { class: 'microLabel' }, name.toUpperCase()), h('p', { class: 'metricValue' }, value), h('p', { class: 'small muted' }, note));
}

function haltControl(runId) {
  const status = h('div', { 'aria-live': 'polite' });
  return card('Emergency halt',
    h('p', {}, 'Operator authorization is required. The Warden enforces the halt.'),
    h('button', { type: 'button', on: { click: async () => {
      try {
        await post(`/api/lab/runs/${enc(runId)}/halt`, {});
        mount(status, alertBox('info', 'Halt requested', 'Refreshing the persisted run state.'));
        window.dispatchEvent(new Event('hashchange'));
      } catch (err) {
        mount(status, alertBox('error', 'Emergency halt unavailable', err.message || 'Request failed.'));
      }
    } } }, 'Emergency halt (operator only)'), status);
}

// ---------------------------------------------------------------- Targets & Runs
function targets(data, ctx) {
  const sel = selectRun(data.runs, ctx.runId);
  const ids = [...new Set(data.runs.map(r => r.detail?.target_ref).filter(Boolean))];
  return [...title('Targets & Runs', 'Approved laboratory target and every deployment run it has received.'),
    card('Approved target', table(['Target', 'Environment', 'Runs'], ids.map(t => [h('span', { class: 'mono' }, t),
      'Isolated synthetic travel application', String(data.runs.filter(r => r.detail?.target_ref === t).length)]), 'Lab target identities')),
    card('Runs', table(['Revision', 'Run', 'State', 'Outcome', 'Received', 'Warden requests'], data.runs.map(r => [
      h('a', { href: runHref('scan', r, sel) }, r.revision), h('span', { class: 'mono' }, r.run_id), runState(r),
      isActiveRun(r) ? '—' : outcomeBadge(overallOutcome(r.detail)), timed(r.detail?.timestamps?.T0),
      cell(r.detail?.metrics?.request_count)]), 'Live lab runs')),
    unavailable('Runs start automatically when a deployment event is received; there is no manual scan button.')];
}

// ---------------------------------------------------------------- Activity Timeline / Replay
function timeline(d) {
  const entries = Object.entries(d?.timestamps || {}).filter(([key, value]) => BOUNDARIES[key] && value)
    .map(([key, value]) => ({ at: value, label: BOUNDARIES[key], ref: d.run_id }));
  for (const receipt of d?.receipts || []) {
    if (Number.isFinite(receipt.started_ms)) entries.push({ at: new Date(receipt.started_ms).toISOString(),
      label: `Warden dispatch · ${receiptLabel(receipt.plan_id)} · ${cell(receipt.outcome)}`, ref: receipt.receipt_id });
  }
  return entries.sort((a, b) => a.at.localeCompare(b.at));
}

const checkName = (planId) => String(planId || '').replace(/^run-[0-9a-f]+-/, '');
const receiptLabel = (planId) => /^obs-/.test(planId || '') ? 'Discovery observation (navigation and scripts)' : (checkLabel(checkName(planId)));

function scan(data, ctx) {
  const sel = selectRun(data.runs, ctx.runId);
  const d = sel.run?.detail;
  return [...title('Activity Timeline', 'Recorded run boundaries and every Warden dispatch for the selected deployment.'),
    selectionNotice(sel, 'scan'),
    !d ? unavailable('No deployment received yet.') : [
      h('section', { class: 'statusHero compact' },
        h('div', { class: 'heroCol' }, h('span', { class: 'microLabel' }, 'REVISION'), h('p', { class: 'heroRevision' }, d.revision)),
        h('div', { class: 'heroCol' }, h('span', { class: 'microLabel' }, 'OUTCOME'), h('p', { class: 'heroBadge' }, isActiveRun(sel.run) ? badge('in progress', 'b-info') : outcomeBadge(overallOutcome(d)))),
        h('div', { class: 'heroCol wide' }, tracker(sel.run))),
      card('Recorded timeline', table(['Time', 'Recorded event', 'Reference'],
        timeline(d).map(e => [timed(e.at), e.label, h('span', { class: 'mono' }, e.ref)]), 'Acquired execution timeline')),
    ]];
}

function replay(data, ctx, view) {
  const sel = selectRun(data.runs, ctx.runId);
  const d = sel.run?.detail;
  const events = timeline(d);
  if (!d) return [...title('Mission Replay', 'Review recorded laboratory events.'), unavailable('No deployment received yet.')];
  const stage = h('div');
  const count = h('span', { class: 'small muted' });
  const update = () => {
    const index = Math.max(0, Math.min(view.index || 0, events.length - 1));
    view.index = index;
    count.textContent = events.length ? `${index + 1} / ${events.length}` : '0 / 0';
    mount(stage, events.length ? kv([['Time', timed(events[index].at)], ['Event', events[index].label],
      ['Reference', h('span', { class: 'mono' }, events[index].ref)]]) : h('p', {}, 'No recorded events acquired.'));
  };
  update();
  return [...title('Mission Replay', `Step through the recorded events of ${d.revision}. Playback is local and read-only.`),
    selectionNotice(sel, 'replay'),
    card('Recorded event', h('div', { class: 'row' },
      h('button', { type: 'button', on: { click: () => { view.index = (view.index || 0) - 1; update(); } } }, 'Previous'),
      h('button', { type: 'button', on: { click: () => { view.index = (view.index || 0) + 1; update(); } } }, 'Next'), count), stage)];
}

// ---------------------------------------------------------------- Deployment Intelligence
function deployments(data, ctx) {
  const sel = selectRun(data.runs, ctx.runId);
  const d = sel.run?.detail;
  const history = classificationHistory(data.runs);
  const idx = history.revisions.findIndex(r => r.run_id === sel.run?.run_id);
  const changes = idx > 0 ? history.rows.filter(row => row.cells[idx] !== row.cells[idx - 1]) : [];
  return [...title('Deployment Intelligence', 'What each deployment changed, and why the full reviewed suite re-ran.'),
    selectionNotice(sel, 'deployments'),
    d ? card(`${d.revision} impact`, kv([
      ['Revision', h('span', { class: 'mono' }, d.revision)], ['Target', h('span', { class: 'mono' }, cell(d.target_ref))],
      ['Changed resources', changedResources(data.runs, sel.run)],
      ['Impact completeness', readable(d.impact_completeness)], ['Test selection', readable(d.selection_reason)],
    ]), idx > 0 ? (changes.length ? table(['Endpoint', `Before (${history.revisions[idx - 1].revision})`, `After (${d.revision})`],
      changes.map(row => [h('span', { class: 'mono' }, row.endpoint), classBadge(row.cells[idx - 1]), classBadge(row.cells[idx])]), 'Classification changes in this deployment')
      : unavailable('No classification change between this revision and the previous one.')) : unavailable('First observed revision: nothing to compare against.')) : null,
    card('All revisions', table(['Revision', 'Received', 'Changed resources', 'Outcome'], data.runs.map(r => [
      h('a', { href: runHref('deployments', r, sel) }, r.revision), timed(r.detail?.timestamps?.T0),
      changedResources(data.runs, r),
      isActiveRun(r) ? badge('in progress', 'b-info') : outcomeBadge(overallOutcome(r.detail))]), 'Lab deployment revisions'))];
}

const classBadge = (value) => value ? badge(value, { active: 'b-ok', zombie: 'b-high', shadow: 'b-violet', unknown: 'b-muted' }[value] || 'b-muted') : h('span', { class: 'muted' }, 'not observed');

function inventoryReview(item) {
  if (!['zombie', 'shadow'].includes(item.classification)) return null;
  const facts = inventoryFields(item);
  return h('details', {}, h('summary', {}, 'Review facts'), kv([
    ['Last used', `${trafficText(item.traffic).last}${item.traffic ? ' (sample traffic log)' : ''}`],
    ['How much it is used', trafficText(item.traffic).use],
    ['Opened without login in traffic', item.traffic?.opened_without_login ? `${item.traffic.opened_without_login} requests` : 'None seen'],
    ['Reachable without authentication', facts.unauthReachable],
    ['Data exposed', item.data_categories?.length ? facts.dataExposure : item.likely_data?.length ? `Likely ${item.likely_data.join(', ')} (from field names)` : 'unknown'],
    ['Known vulnerable version', facts.versionWeakness],
    ['Owner', facts.owner],
    ['Recommendation', facts.recommendation],
    ['Observed response fields', item.observed_fields?.length ? item.observed_fields.join(', ') : 'unknown'],
  ]));
}

// ---------------------------------------------------------------- API Inventory
function inventory(data, ctx, view) {
  const sel = selectRun(data.runs, ctx.runId);
  const d = sel.run?.detail;
  const items = d?.inventory || [];
  const search = h('input', { type: 'search', placeholder: 'Search method, path or evidence',
    'aria-label': 'Search observed API inventory', value: view.search || '',
    on: { input: e => { view.search = e.target.value; update(); } } });
  const filter = h('select', { 'aria-label': 'Filter API classification', on: { change: e => {
    view.classification = e.target.value; update();
  } } }, ['all', 'active', 'zombie', 'shadow', 'unknown'].map(k => h('option', {
    value: k, selected: (view.classification || 'all') === k,
  }, k === 'all' ? 'All classifications' : k)));
  const result = h('div');
  const update = () => {
    const q = (view.search || '').toLowerCase();
    const shown = items.filter(i => ((view.classification || 'all') === 'all' || i.classification === view.classification)
      && [i.method, i.path, i.evidence_ref].some(v => String(v || '').toLowerCase().includes(q)));
    mount(result, h('p', { class: 'small muted' }, `${shown.length} of ${items.length} observed endpoints`),
      table(['Method', 'Path', 'Classification', 'Use (sample traffic)', 'Observed', 'Evidence', 'Review details'], shown.map(i => [
        i.method, h('span', { class: 'mono' }, i.path), classBadge(i.classification), trafficText(i.traffic).use, timed(i.observed_at),
        h('span', { class: 'mono', title: i.evidence_ref || '' }, short(cell(i.evidence_ref))),
        inventoryReview(i)]), 'Observed API endpoints'));
  };
  update();
  const counts = ['active', 'zombie', 'shadow', 'unknown'].map(k => [k, items.filter(i => i.classification === k).length]);
  const history = classificationHistory(data.runs);
  const openapi = d?.inferred_openapi;
  const second = data.evaluation?.second_application;
  return [...title('API Inventory', 'Observed from navigation and page scripts as each test identity. No API specification was supplied.'),
    selectionNotice(sel, 'inventory'),
    !d ? unavailable('No deployment received yet.') : [
      h('div', { class: 'metricGrid four' },
        metric('Observed endpoints', String(items.length), `${d.revision} discovery`, 'neutral'),
        ...counts.map(([k, n]) => metric(k, String(n), { active: 'normal app navigation', zombie: 'retired, still reachable', shadow: 'script-only, never navigation', unknown: 'reachable, no rule met' }[k], n && k !== 'active' ? 'warn' : 'neutral'))),
      card('Endpoints', h('div', { class: 'filterRow' }, search, filter), result,
        h('p', { class: 'small muted' }, 'Traffic numbers and owners come from a sample log and list made for this synthetic application. Software versions are not checked.')),
      d.traffic ? card('Seen only in traffic, not by crawling', h('p', {}, 'Someone calls these addresses, but no page or script mentions them. Kestrel lists them for a person to review and does not test them.'),
        table(['Method', 'Path', 'Last used', 'Use (sample traffic)', 'Opened without login', 'Owner'], d.traffic.only_in_traffic.map(r => [r.method, h('span', { class: 'mono' }, r.path),
          trafficText(r).last, trafficText(r).use, r.opened_without_login ? badge(`${r.opened_without_login} requests`, 'b-high') : 'None seen', r.owner_ref || 'No owner on record']), 'Routes seen only in traffic')) : null,
      history.revisions.length > 1 ? card('Classification across deployments', table(['Endpoint', ...history.revisions.map(r => r.revision)],
        history.rows.map(row => [h('span', { class: `mono${row.changed ? ' changed' : ''}` }, row.endpoint), ...row.cells.map(classBadge)]),
        'Endpoint classification by revision'), h('p', { class: 'small muted' }, 'A route is ZOMBIE only after it was seen active in an earlier revision and is now retired but still reachable.')) : null,
      card('Inferred OpenAPI projection', openapi ? kv([
        ['Format', `OpenAPI ${cell(openapi.openapi)}, marked x-inferred: ${String(openapi['x-inferred'])}`],
        ['Paths', h('span', { class: 'mono' }, Object.keys(openapi.paths || {}).join(', '))],
        ['Discovery evidence', `${d.discovery_evidence_refs?.length || 0} Warden observation records`],
        ['Not inferred', 'Response schemas and authentication requirements remain unknown.'],
      ]) : unavailable('Not recorded'), openapi ? h('details', {}, h('summary', {}, 'Raw projection'), h('pre', { class: 'mono' }, JSON.stringify(openapi, null, 2))) : null),
      second ? card('Second synthetic application · separate controlled evaluation', h('p', { class: 'bigStat' },
        `${second.observed_paths.length} / ${second.expected_paths.length}`), h('p', { class: 'small muted' },
        `Expected routes found without a specification: ${second.observed_paths.join(', ')}. Historical result from session ${short(data.evaluation.session)}; not part of this run.`)) : null,
    ]];
}

// ---------------------------------------------------------------- Knowledge Graph
function graph(data, ctx, view) {
  const sel = selectRun(data.runs, ctx.runId);
  const d = sel.run?.detail;
  if (!d) return [...title('Knowledge Graph'), unavailable('No deployment received yet.')];
  const endpoints = (d.inventory || []).map(i => ({ id: `${i.method} ${i.path}`, kind: 'endpoint', classification: i.classification, evidence: i.evidence_ref }));
  const inspector = h('div', { class: 'graphNodeInspector', role: 'status' }, 'Select an endpoint or evidence record to inspect it.');
  const rowH = 54;
  const height = 40 + endpoints.length * rowH;
  const nodes = [];
  const select = (node) => {
    view.selected = node.id;
    for (const g of nodes) g.el.setAttribute('class', `gNode ${g.cls}${g.ids.includes(node.id) ? ' selected' : ''}`);
    mount(inspector, kv(node.kind === 'endpoint'
      ? [['Endpoint', h('span', { class: 'mono' }, node.id)], ['Classification', classBadge(node.classification)],
        ['Observed by', h('span', { class: 'mono' }, cell(node.evidence))], ['Relationship', 'Route confirmed by this Warden observation record']]
      : [['Evidence record', h('span', { class: 'mono' }, node.id)], ['Supports', h('span', { class: 'mono' }, node.endpoint)],
        ['Source', 'Warden observation acquired during discovery of ' + d.revision]]));
  };
  const parts = endpoints.flatMap((e, i) => {
    const y = 28 + i * rowH;
    const left = svg('g', { class: `gNode ep ${e.classification}`, role: 'button', tabindex: '0', 'aria-label': `Inspect ${e.id}` },
      svg('title', {}, e.id), svg('rect', { x: 10, y, width: 330, height: 36, rx: 8 }),
      svg('text', { x: 24, y: y + 23 }, e.id), svg('text', { class: 'gClass', x: 330, y: y + 23, 'text-anchor': 'end' }, e.classification || ''));
    const right = e.evidence ? svg('g', { class: 'gNode ev', role: 'button', tabindex: '0', 'aria-label': `Inspect evidence ${e.evidence}` },
      svg('title', {}, e.evidence), svg('rect', { x: 520, y, width: 250, height: 36, rx: 8 }),
      svg('text', { x: 534, y: y + 23 }, short(e.evidence))) : null;
    const line = e.evidence ? svg('line', { class: 'gEdge', x1: 340, y1: y + 18, x2: 520, y2: y + 18 }, svg('title', {}, `${e.id} observed by ${e.evidence}`)) : null;
    const epNode = { kind: 'endpoint', id: e.id, classification: e.classification, evidence: e.evidence };
    const evNode = { kind: 'evidence', id: e.evidence, endpoint: e.id };
    nodes.push({ el: left, cls: `ep ${e.classification}`, ids: [e.id, e.evidence] });
    if (right) nodes.push({ el: right, cls: 'ev', ids: [e.evidence, e.id] });
    for (const [el, node] of [[left, epNode], [right, evNode]]) {
      if (!el) continue;
      el.addEventListener('click', () => select(node));
      el.addEventListener('keydown', event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); select(node); } });
    }
    return [line, left, right];
  });
  const graphSvg = svg('svg', { class: 'labGraph', viewBox: `0 0 780 ${height}`, role: 'img', 'aria-label': `Evidence graph with ${endpoints.length} endpoints` },
    svg('text', { class: 'gHead', x: 10, y: 16 }, 'OBSERVED ENDPOINT'), svg('text', { class: 'gHead', x: 520, y: 16 }, 'WARDEN OBSERVATION RECORD'),
    ...parts);
  const restore = endpoints.find(e => e.id === view.selected || e.evidence === view.selected);
  if (restore) queueMicrotask(() => select(view.selected === restore.id ? { kind: 'endpoint', ...restore } : { kind: 'evidence', id: restore.evidence, endpoint: restore.id }));
  return [...title('Knowledge Graph', `Each observed endpoint of ${d.revision} linked to the Warden observation that confirmed it.`),
    selectionNotice(sel, 'graph'),
    card('Evidence graph', h('div', { class: 'graphSplit' }, h('div', { class: 'graphView' }, graphSvg), inspector))];
}

// ---------------------------------------------------------------- Findings
function findingRows(findings, sel) {
  return findings.map(f => [h('a', { href: link('finding', { id: f.finding_id, run: null }) }, f.title),
    badge(f.severity, severityClass(f.severity)), cell(f.owner_team), badge(f.status, f.status === 'resolved' ? 'b-ok' : 'b-crit'),
    badge(approvalStatus(f).label, approvalStatus(f).cls), cell(f.revision), f.retest_revision ? cell(f.retest_revision) : h('span', { class: 'muted' }, 'not yet'),
    refCount(f.evidence_refs)]);
}

function findings(data, ctx, view) {
  const sel = selectRun(data.runs, ctx.runId);
  const totals = findingTotals(data.findings);
  const waiting = data.findings.filter(f => approvalStatus(f).waiting).length;
  const results = h('div');
  const search = h('input', { type: 'search', placeholder: 'Search findings',
    'aria-label': 'Search live lab findings', value: view.search || '',
    on: { input: e => { view.search = e.target.value; update(); } } });
  const update = () => {
    const q = (view.search || '').toLowerCase();
    const found = data.findings.filter(f => [f.title, f.category, f.finding_id, f.business_rule].some(v =>
      String(v || '').toLowerCase().includes(q)));
    mount(results, h('p', { class: 'small muted' }, `${found.length} of ${data.findings.length} verified finding records`),
      table(['Finding', 'Severity', 'Sample owner team', 'Status', 'Approval', 'Confirmed in', 'Resolved in', 'Evidence'],
        findingRows(found, sel), 'Verified live lab findings'));
  };
  update();
  return [...title('Findings', 'Each finding is a verified business-rule violation backed by acquired Warden evidence. It closes only on a new secure verdict.'),
    h('div', { class: 'metricGrid four' },
      metric('Waiting for approval', String(waiting), 'serious findings a person must confirm', waiting ? 'warn' : 'good'),
      metric('Verified findings', String(totals.total), 'all revisions', 'neutral'),
      metric('Open', String(totals.open), totals.open ? 'awaiting a verified fix' : 'none open', totals.open ? 'bad' : 'good'),
      metric('Resolved by verified retest', String(totals.resolved), 'new secure evidence recorded', totals.resolved ? 'good' : 'neutral')),
    card('Verified findings', h('div', { class: 'filterRow' }, search), results),
    unavailable('No finding is inferred from an HTTP status alone. Secure checks and inconclusive outcomes are not findings.')];
}

// A person confirms serious findings before the owning team gets a ticket. The verdict never changes here.
function approvalCard(f, view) {
  const state = approvalStatus(f);
  const status = h('div', { 'aria-live': 'polite' });
  const last = f.review?.history?.at(-1);
  const send = async (decision) => {
    try {
      await post(`/api/lab/findings/${enc(f.finding_id)}/decision`, { decision, run_id: f.run_id, note: view.note || '' });
      view.note = '';
      window.dispatchEvent(new Event('hashchange'));
    } catch (err) {
      if (!handleAuthError(err)) mount(status, alertBox('error', 'Not saved', err.message || 'Request failed.'));
    }
  };
  const canDecide = f.status === 'open' && ['waiting', 'confirmed', 'dismissed'].includes(f.review?.status);
  return card('Human approval', h('p', {}, badge(state.label, state.cls)),
    state.waiting ? h('p', {}, `This is serious, so a person must confirm it before the ${f.owner_team} is asked to fix it.`) : null,
    last ? kv([['Decided at', timed(last.at)], ['Reviewer note', last.note || 'None']]) : null,
    canDecide ? [h('div', { class: 'filterRow' },
      h('input', { type: 'text', maxlength: 500, 'aria-label': 'Reviewer note', placeholder: 'Note (needed for “Not a problem”)', value: view.note || '', on: { input: e => { view.note = e.target.value; } } }),
      f.review.status !== 'confirmed' ? h('button', { type: 'button', class: 'primary', on: { click: () => send('confirm') } }, 'Approve') : null,
      f.review.status !== 'dismissed' ? h('button', { type: 'button', on: { click: () => send('dismiss') } }, 'Not a problem') : null)] : null,
    state.ticket ? h('div', { class: 'row' }, h('a', { class: 'btn', href: `/api/lab/findings/${enc(f.finding_id)}/ticket.md`, download: true }, 'Download ticket')) : null,
    h('p', { class: 'small muted' }, 'Approval does not close a finding. Only a later version that passes the same checks can do that. This lab prepares the ticket but does not message anyone.'),
    status);
}

function finding(data, ctx, view) {
  const id = ctx.params.get('id');
  const f = data.findings.find(item => item.finding_id === id);
  if (!f) return [...title('Finding'), unavailable('The requested finding was not returned by the live lab.')];
  const byId = (runId) => data.runs.find(r => r.run_id === runId);
  const original = byId(f.run_id);
  const retest = f.retest_run_id ? byId(f.retest_run_id) : null;
  const rule = ruleRecord(original?.detail, f.finding_id);
  const history = [...data.runs].reverse().filter(r => ruleRecord(r.detail, f.finding_id) || isActiveRun(r));
  return [
    h('div', { class: 'findingHead' },
      h('p', { class: 'microLabel' }, `FINDING · ${f.category.replace('_', ' ').toUpperCase()}`),
      h('h1', {}, f.title),
      h('div', { class: 'row' }, badge(`${f.severity} severity`, severityClass(f.severity)),
        badge(f.status === 'resolved' ? 'resolved by verified retest' : 'open', f.status === 'resolved' ? 'b-ok' : 'b-crit'),
        f.suggested_by === 'ai' ? badge('found by an AI-suggested test', 'b-violet') : null,
        h('span', { class: 'mono muted small' }, f.finding_id)),
      f.affected_page ? h('p', { class: 'mono' }, f.affected_page) : null,
      f.suggested_by === 'ai' && f.suggestion_reason ? h('p', { class: 'small muted' }, `Why the AI asked for this test: ${f.suggestion_reason}. The result comes from the recorded evidence, not from the AI.`) : null),
    approvalCard(f, view),
    h('div', { class: 'grid2' },
      card('Business rule', h('p', { class: 'ruleText' }, cell(f.business_rule)),
        kv([['Expected', cell(f.expected)],
          ['Observed in ' + f.revision, REASONS[f.observed_reason] || cell(f.observed_reason)]])),
      card('Potential business impact', h('p', { class: 'impactText' }, cell(f.potential_impact)),
        kv([['Why this severity', cell(f.severity_reason)], ['Sample owner team (synthetic lab)', cell(f.owner_team)]]),
        h('p', { class: 'small muted' }, 'From the reviewed rule description. Synthetic laboratory data: no real customer, payment or loss is involved.'))),
    f.category === 'business_logic' ? refundPanel(original, retest) : null,
    rule ? card(`Checks behind the ${f.revision} verdict`, table(['Check', 'Role', 'Observed status', 'Evidence'],
      rule.checks.map(c => [checkLabel(c.name), c.role === 'control' ? badge('control', 'b-muted') : badge('rule check', 'b-info'),
        cell(c.status_code), h('span', { class: 'mono', title: c.evidence_ref || '' }, short(cell(c.evidence_ref)))]), 'Checks for this rule')) : null,
    card('Evidence and resolution', h('div', { class: 'evidenceCompare' },
      h('div', { class: 'evCol open' },
        h('span', { class: 'evTag' }, `${f.revision} · OPEN`),
        kv([['Run', h('span', { class: 'mono' }, f.run_id)], ['Verdict', outcomeBadge('violation')],
          ['Confirmed at', timed(f.confirmed_at || original?.detail?.timestamps?.T5)],
          ['Original evidence', refList(f.evidence_refs, 'Original evidence references')]])),
      h('div', { class: `evCol ${retest ? 'resolved' : 'pending'}` },
        h('span', { class: 'evTag' }, retest ? `${f.retest_revision} · RESOLVED` : 'AWAITING VERIFIED FIX'),
        retest ? kv([['Retest run', h('span', { class: 'mono' }, f.retest_run_id)], ['Verdict', outcomeBadge('secure')],
          ['Resolved at', timed(f.resolved_at || retest.detail?.timestamps?.T7)],
          ['Why closed', REASONS[f.retest_reason] || cell(f.retest_reason)],
          ['Retest evidence', f.retest_evidence_refs?.length ? refList(f.retest_evidence_refs, 'Retest evidence references') : 'Not recorded for this record']])
          : unavailable('The finding stays open until a later deployment produces a new secure verdict for this rule.')))),
    card('Remediation', h('p', { class: 'ruleText' }, cell(f.remediation))),
    card('Revision history for this rule', table(['Revision', 'Run', 'Rule verdict', 'Evidence'], history.map(r => {
      const rec = ruleRecord(r.detail, f.finding_id);
      return [r.revision, h('span', { class: 'mono' }, r.run_id), isActiveRun(r) ? badge('in progress', 'b-info') : outcomeBadge(rec?.outcome),
        rec ? refCount(rec.checks.map(c => c.evidence_ref).filter(Boolean)) : 'Not recorded'];
    }), 'Rule verdict by revision')),
  ];
}

// Refund comparison from the Verification records of the original and retest runs.
function refundPanel(original, retest) {
  const records = (run) => run?.detail?.verification?.financial_records || {};
  const before = records(original);
  const after = records(retest);
  const identity = Object.keys(before).find(k => refundExposure(before[k]) && !refundExposure(before[k]).withinRule);
  if (!identity) return card('Refund integrity', unavailable('Financial records for this finding were not recorded.'));
  const b = refundExposure(before[identity]);
  const a = retest ? refundExposure(after[identity]) : null;
  const scale = Math.max(b.refunded, b.paid, a?.refunded || 0) * 1.05;
  const control = Object.keys(before).find(k => k !== identity);
  const bar = (x, tone) => h('div', { class: 'finTrack' },
    h('div', { class: `finFill ${tone}`, width: (Math.min(x.refunded, x.paid) / scale) * 100 }),
    x.excess ? h('div', { class: 'finFill excess', width: (x.excess / scale) * 100 }) : null,
    h('div', { class: 'finPaid', width: (x.paid / scale) * 100 }));
  const row = (label, x, revision, tone) => h('div', { class: `finRow ${tone}` },
    h('div', { class: 'finHead' }, h('span', { class: 'microLabel' }, label), h('span', { class: 'mono small' }, revision)),
    bar(x, tone),
    h('div', { class: 'finNums' },
      h('div', {}, h('span', { class: 'microLabel' }, 'AMOUNT PAID'), h('strong', {}, units(x.paid))),
      h('div', {}, h('span', { class: 'microLabel' }, 'TOTAL REFUNDED'), h('strong', {}, `${units(x.refunded)} · ${x.refundedPct}%`)),
      h('div', { class: x.excess ? 'bad' : 'good' }, h('span', { class: 'microLabel' }, 'EXCESS REFUND'), h('strong', {}, `${x.excess ? '+' : ''}${units(x.excess)} · ${x.excessPct}%`)),
      h('div', { class: x.withinRule ? 'good' : 'bad' }, h('span', { class: 'microLabel' }, 'VERIFIED OUTCOME'), h('strong', {}, x.withinRule ? 'Within rule · secure' : 'Rule violated'))));
  return h('section', { class: 'card finPanel', 'data-card': 'Refund integrity' },
    h('h2', {}, 'Refund integrity · total refund must remain within the amount paid'),
    h('p', { class: 'small muted' }, `Same synthetic booking (test identity ${identity}) re-checked on each deployment. Amounts are synthetic minor units from the acquired Verification records, no currency.`),
    row('RECORDED FINANCIAL EXPOSURE', b, original.revision, 'bad'),
    a ? row('VERIFIED SECURE OUTCOME', a, retest.revision, 'good') : h('p', { class: 'small muted' }, 'No retest recorded yet.'),
    control && refundExposure(before[control]) ? h('p', { class: 'small muted' },
      `Control booking (test identity ${control}) in ${original.revision}: paid ${units(refundExposure(before[control]).paid)}, refunded ${units(refundExposure(before[control]).refunded)}, within rule.`) : null);
}

// ---------------------------------------------------------------- Retest History
function retest(data, ctx) {
  const sel = selectRun(data.runs, ctx.runId);
  const resolved = historicalResolutions(data.runs, data.findings);
  return [...title('Retest History', 'A finding closes only when a later deployment produces a new secure verdict with fresh evidence.'),
    card('Historical evidence-backed resolutions', table(['Finding', 'Opened in', 'Resolved in', 'Current status', 'Original evidence', 'Retest evidence', 'Resolved at'],
      resolved.map(f => [h('a', { href: link('finding', { id: f.finding_id, run: null }) }, f.title), f.revision, f.retest_revision,
        f.current_status, refCount(f.evidence_refs), refCount(f.retest_evidence_refs), timed(f.resolved_at)]), 'Historical resolutions from acquired retest runs')),
    card('Verdict per revision', table(['Revision', 'Run', 'Overall verdict', 'Opened', 'Resolved', 'Retest latency'], data.runs.map(r => {
      const f = runFindings(r.detail);
      return [h('a', { href: runHref('reports', r, sel) }, r.revision), h('span', { class: 'mono' }, r.run_id),
        isActiveRun(r) ? badge('in progress', 'b-info') : outcomeBadge(overallOutcome(r.detail)),
        String(f.confirmed.length), String(f.resolved.length),
        r.detail?.metrics?.retest_ms ? seconds(r.detail.metrics.retest_ms) : h('span', { class: 'muted' }, 'not applicable')];
    }), 'Revision-aware verification'))];
}

// ---------------------------------------------------------------- Warden Safety Center
function warden(data, ctx) {
  const sel = selectRun(data.runs, ctx.runId);
  const d = sel.run?.detail;
  const ev = data.evaluation;
  const budget = d?.warden_policy?.max_requests_per_run ?? data.health.warden_policy?.max_requests_per_run;
  const used = d?.metrics?.request_count;
  const audit = d?.warden_audit;
  return [...title('Warden Safety Center', 'Kestrel services decide what to test; only the Warden can act on the target, inside scope and budget.'),
    selectionNotice(sel, 'warden'),
    !d ? unavailable('No deployment received yet.') : [
      h('p', { class: 'sectionTag live' }, `LIVE · ${d.revision} · recorded by this deployment`),
      h('div', { class: 'metricGrid four' },
        metric('Warden requests', Number.isFinite(used) ? String(used) : '—', 'dispatched for this run', 'neutral'),
        metric('Per-run budget', budget ? String(budget) : 'Not reported', `policy ${d.warden_policy?.policy_ref || 'not reported'}`, 'neutral'),
        metric('Budget remaining', budget && Number.isFinite(used) ? String(budget - used) : '—', 'requests beyond the budget are refused', 'good'),
        metric('Production activation', data.health.production_activation === false ? 'Disabled' : cell(data.health.production_activation), 'approved synthetic lab only', 'good')),
      budget && Number.isFinite(used) ? h('div', { class: 'budgetBar', 'aria-label': `${used} of ${budget} requests used` },
        h('div', { class: 'budgetFill', width: (used / budget) * 100 }), h('span', {}, `${used} of ${budget} requests used`)) : null,
      d.release_checks?.request_count || d.extra_tests?.request_count ? h('p', { class: 'small muted' }, `Extra checks have their own separate budgets: new pages and access rules used ${d.release_checks?.request_count || 0}, extra login tests used ${d.extra_tests?.request_count || 0} and then ${d.follow_up_tests?.request_count || 0}${budget ? ` (limit ${budget} each)` : ''}.`) : null,
      card('Audit integrity', audit ? kv([
        ['Hash-chain integrity', audit.integrity ? badge(audit.integrity, audit.integrity === 'valid' ? 'b-ok' : 'b-crit') : 'Not recorded'],
        ['Run audit completeness', audit.completeness ? badge(audit.completeness, audit.completeness === 'verified' ? 'b-ok' : 'b-high') : 'Not recorded'],
        ['Audit records checked', cell(audit.record_count)], ['Checked at', timed(audit.checked_at)],
        ['Approved target', h('span', { class: 'mono' }, cell(d.target_ref))],
      ]) : unavailable('Audit verification was not recorded for this run.')),
      card('Dispatch receipts', table(['Check', 'Receipt', 'Outcome', 'Started', 'Audit references'], (d.receipts || []).map(r => [
        receiptLabel(r.plan_id), h('span', { class: 'mono' }, short(r.receipt_id)),
        badge(cell(r.outcome), statusClass(r.outcome)),
        Number.isFinite(r.started_ms) ? clock(new Date(r.started_ms).toISOString()) : 'Not recorded',
        /^obs-/.test(r.plan_id || '') ? h('span', { class: 'muted' }, 'discovery') : refCount((d.tests || []).find(t => t.plan_id === r.plan_id)?.audit_refs)]), 'Actual Warden receipts')),
    ],
    ev ? [
      h('p', { class: 'sectionTag historical' }, `HISTORICAL · controlled evaluation · session ${short(ev.session)} · build ${ev.implementation_sha.slice(0, 7)}`),
      h('div', { class: 'metricGrid four' },
        metric('Other services blocked', `${ev.safety.services_blocked.blocked} / ${ev.safety.services_blocked.total}`, 'from every target network', 'good'),
        metric('In flight after halt', String(ev.safety.halt.in_flight_after_halt), `next dispatch refused (HTTP ${ev.safety.halt.dispatch_after_halt_status})`, 'good'),
        metric('Out-of-scope monitor hits', String(ev.safety.sentinel_hits), 'sentinel outside scope', 'good'),
        metric('Budget enforcement', `${ev.safety.budget.allowed} allowed`, `request ${ev.safety.budget.refused_attempt} refused (HTTP ${ev.safety.budget.refusal_status})`, 'good')),
      h('p', { class: 'small muted' }, `${ev.safety.note} Source: ${ev.sources.map(s => s.file).join(', ')}.`),
    ] : null];
}

// ---------------------------------------------------------------- Performance & Cost
function cost(data, ctx) {
  const sel = selectRun(data.runs, ctx.runId);
  const d = sel.run?.detail;
  const m = d?.metrics || {};
  return [...title('Budget & Cost', 'Measured for each run from recorded boundaries. Missing values are explained, never shown as zero.'),
    selectionNotice(sel, 'cost'),
    !d ? unavailable('No deployment received yet.') : [
      h('p', { class: 'sectionTag live' }, `LIVE · measured for ${d.revision}`),
      h('div', { class: 'metricGrid' }, METRICS.map(([key, label, why]) => {
        const value = m[key];
        return h('section', { class: `metricTile ${Number.isFinite(value) ? 'neutral' : 'na'}`, 'data-metric': label },
          h('span', { class: 'microLabel' }, label.toUpperCase()),
          h('p', { class: 'metricValue', title: Number.isFinite(value) ? `${value} ms` : '' }, Number.isFinite(value) ? seconds(value) : 'Not applicable'),
          h('p', { class: 'small muted' }, Number.isFinite(value) ? `${value.toLocaleString('en-US')} ms exact` : (why || (isActiveRun(sel.run) ? 'Run still in progress.' : 'Not measured for this run.'))));
      })),
      card('Execution and model usage', kv([
        ['Warden requests', cell(m.request_count)], ['Verification calls', cell(m.verification_calls)],
        ['Evidence reads', cell(m.evidence_reads)],
        ['AI model calls', m.llm_calls ? `${m.llm_calls} · ${cell(d.ai_plan?.model)}; suggests extra tests, never results` : `${cell(m.llm_calls)} · AI planner is off; only reviewed checks ran`],
        ['AI model tokens', cell(m.tokens)], ['External model cost', m.external_model_cost_minor === null ? 'Depends on your AI account; not measured here' : `${cell(m.external_model_cost_minor)} (minor units)`],
      ])),
      card('All revisions', table(['Revision', 'Total run', 'Change → verified finding', 'Change → retest', 'Warden requests'], data.runs.map(r => [
        h('a', { href: runHref('cost', r, sel) }, r.revision), seconds(r.detail?.metrics?.total_run_ms),
        r.detail?.metrics?.change_to_finding_ms ? seconds(r.detail.metrics.change_to_finding_ms) : h('span', { class: 'muted' }, 'not applicable'),
        r.detail?.metrics?.retest_ms ? seconds(r.detail.metrics.retest_ms) : h('span', { class: 'muted' }, 'not applicable'),
        cell(r.detail?.metrics?.request_count)]), 'Measured run performance')),
    ]];
}

// ---------------------------------------------------------------- Reports
function reports(data, ctx) {
  const sel = selectRun(data.runs, ctx.runId);
  const item = sel.run;
  const d = item?.detail;
  if (!d) return [...title('Reports'), unavailable('No deployment received yet.')];
  const mine = runFindings(d);
  const outcome = overallOutcome(d);
  const rules = rulesOf(d);
  return [...title(`Run report · ${d.revision}`, 'Read-only report assembled from the Controller and Warden records of this deployment.'),
    selectionNotice(sel, 'reports'),
    h('section', { class: `statusHero compact ${outcome || ''}` },
      h('div', { class: 'heroCol' }, h('span', { class: 'microLabel' }, 'REVISION'), h('p', { class: 'heroRevision' }, d.revision), h('p', { class: 'mono small muted' }, d.run_id)),
      h('div', { class: 'heroCol' }, h('span', { class: 'microLabel' }, 'VERIFICATION OUTCOME'), h('p', { class: 'heroBadge' }, isActiveRun(item) ? badge('in progress', 'b-info') : outcomeBadge(outcome))),
      h('div', { class: 'heroCol' }, kv([['Target', h('span', { class: 'mono' }, cell(d.target_ref))], ['Received', timed(d.timestamps?.T0)],
        ['Completed', timed(d.timestamps?.completed_at)], ['Duration', seconds(d.metrics?.total_run_ms)]]))),
    h('div', { class: 'metricGrid' },
      metric('Observed endpoints', String(d.inventory?.length || 0), 'from discovery', 'neutral'),
      metric('Checks executed', String(d.tests?.length || 0), 'through the Warden', 'neutral'),
      metric('Warden receipts', String(d.receipts?.length || 0), 'completed dispatches', 'neutral'),
      metric('Confirmed in this run', String(mine.confirmed.length), 'violations opened', mine.confirmed.length ? 'bad' : 'neutral'),
      metric('Resolved by this run', String(mine.resolved.length), 'verified retests', mine.resolved.length ? 'good' : 'neutral')),
    rules.length ? card('Rule verdicts', table(['Business rule', 'Verdict', 'Observation'], rules.map(r => [
      h('div', {}, h('strong', {}, r.title), h('div', { class: 'small muted' }, r.business_rule)),
      outcomeBadge(r.outcome), REASONS[r.reason] || cell(r.reason)]), 'Rule verdicts for this run')) : null,
    mine.confirmed.length ? card('Findings confirmed in this run', table(['Finding', 'Severity', 'Potential business impact', 'Evidence', 'Remediation'],
      mine.confirmed.map(f => [h('a', { href: link('finding', { id: f.finding_id, run: null }) }, f.title), badge(f.severity, severityClass(f.severity)),
        cell(f.potential_impact), refCount(f.evidence_refs), cell(f.remediation)]), 'Findings confirmed in this run')) : null,
    mine.resolved.length ? card('Findings resolved by this retest', table(['Finding', 'Opened in', 'Original evidence', 'Retest evidence', 'Resolved at'],
      mine.resolved.map(f => [h('a', { href: link('finding', { id: f.finding_id, run: null }) }, f.title), f.revision,
        refCount(f.evidence_refs), refCount(f.retest_evidence_refs), timed(f.resolved_at)]), 'Findings resolved by this run')) : null,
    !mine.confirmed.length && !mine.resolved.length && outcome === 'secure'
      ? h('div', { class: 'emptyState good' }, h('strong', {}, 'No violations confirmed'),
        h('span', {}, `All ${rules.length || 'reviewed'} rules returned a secure verdict for ${d.revision}; there was nothing open to retest.`)) : null,
    unavailable('The lab contract offers no signed export; this report is a read-only view of recorded data.')];
}

// ---------------------------------------------------------------- Evaluation
function evaluationPage(data) {
  const ev = data.evaluation;
  const live = findingTotals(data.findings);
  if (!ev) return [...title('Evaluation'), unavailable('The recorded evaluation summary is not available in this deployment.')];
  const c = ev.detection.counts;
  const p = ev.pilot_estimate;
  const inr = (n) => `₹${n.toLocaleString('en-IN')}`;
  return [...title('Evaluation & Business Value', 'Recorded evaluation results kept separate from live measurements, with their limits.'),
    h('div', { class: 'evalBanner' }, h('strong', {}, ev.label), ev.qualifiers.map(q => h('span', { class: 'chip' }, q)),
      h('span', { class: 'mono small muted' }, `session ${short(ev.session)} · build ${ev.implementation_sha.slice(0, 7)}`)),
    h('div', { class: 'grid2' },
      card('Detection results (historical)', h('div', { class: 'confusion' },
        h('span', {}), h('span', { class: 'microLabel' }, 'FLAGGED VIOLATION'), h('span', { class: 'microLabel' }, 'JUDGED SECURE'),
        h('span', { class: 'microLabel' }, 'REAL VIOLATION'), cm(c.tp, 'True positives', 'good'), cm(c.fn, 'False negatives', 'bad'),
        h('span', { class: 'microLabel' }, 'SECURE CASE'), cm(c.fp, 'False positives', 'bad'), cm(c.tn, 'True negatives', 'good')),
      h('p', { class: 'ruleText' }, `Precision ${ev.detection.precision.toFixed(1)} · Recall ${ev.detection.recall.toFixed(1)} on this dataset`),
      h('p', { class: 'small muted' }, `${ev.detection.cases} controlled cases across ${ev.detection.configurations} randomized fault combinations; ${c.inconclusive} inconclusive.`)),
      card('Speed and resolution', kv([
        ['Deployment → verified finding', `${seconds(ev.detection.finding_latency_ms.median)} median (n = ${ev.detection.finding_latency_ms.n}, historical)`],
        ['Nearest-rank p95', `${seconds(ev.detection.finding_latency_ms.p95_nearest_rank)} (n = ${ev.detection.finding_latency_ms.n}; too small for a stable tail)`],
        ['LIVE · verified resolutions in this session', h('strong', {}, `${live.resolved} / ${live.total}`)],
        ['Model calls in evaluation', `${ev.detection.llm_calls} · external model cost ${ev.detection.external_model_cost_minor}`],
        ['Independent challenge', `${ev.challenge?.cases ?? '—'}-case randomized challenge selected · ${ev.challenge?.status ?? 'status unavailable'}`],
      ]))),
    card('Limitations', h('ul', {}, ev.detection.limitations.map(l => h('li', {}, l)),
      h('li', {}, 'Controller, Discovery and Verification are dedicated prototype implementations; integration with the original services remains subject to acceptance.'),
      h('li', {}, 'These recorded numbers used only the fixed checks. The AI planner was added later, is not part of them, and never decides a result.'))),
    h('div', { class: 'pillars' },
      pillar('REVENUE INTEGRITY', 'Fare and refund rules verified on every deployment.'),
      pillar('AGENCY TRUST', 'Agency data boundaries checked with positive controls.'),
      pillar('ENGINEERING EFFICIENCY', 'Each finding carries evidence, remediation and a verified fix.')),
    card(`${p.label} · proposed one-service staging pilot`, h('div', { class: 'metricGrid three' },
      metric('Estimated per month', inr(p.monthly_inr), 'estimate, not a quote', 'neutral'),
      metric('Per deployment', inr(p.per_deployment_inr), `at ${p.deployments_per_month} deployments per month`, 'neutral'),
      metric('External model spend', inr(0), 'in the recorded evaluation', 'good')),
    h('p', { class: 'small muted' }, `ESTIMATE · ${p.source}. ${p.basis} Production activation requires containment review, release gates and TBO approval.`),
    h('p', { class: 'small' }, `Roadmap: ${p.roadmap.map((s, i) => `${i + 1} ${s}`).join(' → ')}`)),
    unavailable(`Sources: ${ev.sources.map(s => `${s.file} (sha256 ${s.sha256.slice(0, 12)}…)`).join(' · ')}`)];
}

const cm = (n, label, tone) => h('div', { class: `cmCell ${n ? tone : 'zero'}` }, h('strong', {}, String(n)), h('span', {}, label));
const pillar = (name, text) => h('section', { class: 'pillar' }, h('span', { class: 'microLabel' }, name), h('p', {}, text));

function candidate() {
  return [...title('Synthetic candidate', 'Recorded replay is separate from acquired live laboratory results.'),
    unavailable('The standalone synthetic candidate fixture is intentionally unavailable in LIVE LAB mode. Use the separate read-only demo to inspect fixture data.')];
}

function present(page, data, ctx, view) {
  switch (page) {
    case 'lab': return summary(data, ctx, view, true);
    case 'overview': return summary(data, ctx, view);
    case 'onboarding': return targets(data, ctx);
    case 'plan': return plan(data, ctx);
    case 'scan': return scan(data, ctx);
    case 'deployments': return deployments(data, ctx);
    case 'inventory': return inventory(data, ctx, view);
    case 'graph': return graph(data, ctx, view);
    case 'findings': return findings(data, ctx, view);
    case 'finding': return finding(data, ctx, view);
    case 'retest': return retest(data, ctx);
    case 'replay': return replay(data, ctx, view);
    case 'warden': return warden(data, ctx);
    case 'cost': return cost(data, ctx);
    case 'reports': return reports(data, ctx);
    case 'evaluation': return evaluationPage(data);
    case 'candidate': return candidate();
    default: return [unavailable('Unknown laboratory page.')];
  }
}

// Poll quickly only while a deployment is being processed, so progress reflects real boundaries.
async function page(root, ctx, name) {
  const view = {};
  let busy = false;
  let lastSuccess = null;
  let active = false;
  let lastSignature = null;
  let stamp = null;
  const update = async () => {
    if (busy || !isCurrent(ctx.token)) return;
    busy = true;
    try {
      const data = await acquire();
      if (!isCurrent(ctx.token)) return;
      lastSuccess = new Date().toISOString();
      active = data.runs.some(isActiveRun);
      // Unchanged records: keep the rendered page (no flicker, no replaced controls); refresh the time only.
      const signature = JSON.stringify([data.health, data.runs, data.findings]);
      if (signature === lastSignature && stamp?.isConnected) {
        stamp.textContent = `Last updated ${timed(lastSuccess)}`;
        return;
      }
      lastSignature = signature;
      const keepScroll = document.scrollingElement?.scrollTop || 0;
      stamp = h('p', { class: 'small muted updated' }, `Last updated ${timed(lastSuccess)}`);
      mount(root, ...present(name, data, ctx, view), stamp);
      if (document.scrollingElement && keepScroll) document.scrollingElement.scrollTop = keepScroll;
      root.dataset.state = active ? 'active' : 'idle';
      root.dataset.latestRevision = data.runs[0]?.revision || '';
      root.dataset.latestStatus = data.runs[0]?.status || '';
    } catch (err) {
      if (!isCurrent(ctx.token) || handleAuthError(err)) return;
      mount(root, ...title('Live lab unavailable', 'Acquired records could not be refreshed.'),
        alertBox('error', 'Unavailable', `Last successful update: ${timed(lastSuccess)}. ${err.message || 'Read failed.'}`));
    } finally { busy = false; }
  };
  await update();
  const tick = () => {
    if (!isCurrent(ctx.token)) return;
    const focused = root.contains(document.activeElement) && ['INPUT', 'SELECT'].includes(document.activeElement.tagName);
    if (!focused && !document.querySelector('details[open]')) update();
    setTimeout(tick, active ? 1000 : 2000);
  };
  setTimeout(tick, active ? 1000 : 2000);
}

export const LAB_PAGES = Object.fromEntries([
  'lab', 'overview', 'onboarding', 'plan', 'scan', 'deployments', 'inventory', 'graph', 'findings',
  'finding', 'retest', 'replay', 'warden', 'cost', 'reports', 'evaluation', 'candidate',
].map(name => [name, (root, ctx) => page(root, ctx, name)]));
LAB_PAGES.challenge = challengePage;
