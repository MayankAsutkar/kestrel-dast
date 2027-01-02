// Local laboratory records. Halt and ticket decisions use the authorized Product endpoints.
// This module never calls standalone /api/v1 routes or supplies fixture defaults.
// Selection model: with no ?run= every view follows the latest deployment; an explicit older run
// is a labelled historical selection with a way back to the latest.
import { enc, get, post } from './api.js';
import { handleAuthError, isCurrent, link, updateLabShell } from './app.js';
import { alertBox, badge, h, kv, mount, svg, table } from './dom.js';
import {
  approvalStatus, classificationHistory, deploymentStages, findingTotals, formatDuration, formatTime, formatUnits,
  historicalResolutions, inventoryFields, isActiveRun, paymentSummary, runCases, runEvidence, selectRun, overallVerdict, runRecordConflict,
  ruleSummary, linkedResults, needsReview, receiptMatch, labReady, isSafeId, severityClass, statusClass, ruleRecord, trafficText,
} from './logic.js';
import { reportDownloads, ticketPanel } from './lab_handoff.js';
import { inventoryRows, offlineSnapshot, projectOpenApi } from './lab_inventory.js';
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
  refund_or_payment_invariant_broken: 'The payment or refund check failed. See the recorded amounts.',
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
    evaluationCache = fetch('/data/evaluation-summary.json', { credentials: 'same-origin', signal: AbortSignal.timeout(2500) })
      .then(r => (r.ok ? r.json() : null)).catch(() => { evaluationCache = null; return null; });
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
const clock = (value) => value && Number.isFinite(Date.parse(value)) ? `${new Date(value).toLocaleTimeString('en-GB', { hour12: false, timeZone: 'UTC' })} UTC` : '—';
const title = (name, lead) => [h('h1', {}, name), lead ? h('p', { class: 'lead' }, lead) : null];
const card = (name, ...contents) => h('section', { class: 'card', 'data-card': name }, h('h2', {}, name), ...contents);
const outcomeBadge = (outcome) => badge(outcome || 'inconclusive', OUTCOME_TONE[outcome] || statusClass(outcome));
const runState = (item) => item ? badge(item.status, item.status === 'completed' ? 'b-info' : statusClass(item.status)) : 'No run acquired';
const seconds = (ms) => formatDuration(ms) || 'Not measured';
const units = (value) => formatUnits(value) ?? 'Not recorded';

// Links pin a run only when it is not the latest, so following-latest is never silently lost.
function runHref(page, item, sel, extra = {}) {
  return link(page, { ...extra, run: item && item.run_id !== sel.latest?.run_id ? item.run_id : null });
}

async function acquire(ctx, page) {
  const [health, runs, findings, recorded] = await Promise.all([
    get('/api/lab/health'), get('/api/lab/runs'), get('/api/lab/findings'),
    ['evaluation', 'inventory', 'cost', 'warden'].includes(page) ? evaluation() : null,
  ]);
  if (!health.data || !Array.isArray(runs.data) || !Array.isArray(findings.data))
    throw new Error('Invalid laboratory records');
  const recent = runs.data;
  // Mismatched run IDs stay visible: the verdict withholds acceptance without hiding a violation.
  if (recent.some(r => !isSafeId(r?.run_id) || !isSafeId(r.detail?.run_id))
      || findings.data.some(f => !isSafeId(f?.finding_id))) throw new Error('Invalid record references');
  const catalogue = findings.data.map(f => financialFinding(f, runEvidence(recent.find(r => r.run_id === f.run_id))));
  const extra = new Map();
  const selected = page === 'finding' && catalogue.find(f => f.finding_id === ctx.params.get('id'));
  const ids = new Set([ctx.runId, selected?.run_id, selected?.first_run_id, selected?.retest_run_id]);
  // Preserve the recent window and its ordering. Never turn a missing historical run into the latest.
  const pending = [...ids].filter(id => isSafeId(id) && !recent.some(r => r.run_id === id));
  const role = recent.some(isActiveRun) ? get('/api/lab/role').catch(() => null) : null;
  await Promise.all(pending.map(async id => {
    try {
      const detail = (await get('/api/lab/runs/' + enc(id), {timeoutMs:3000})).data;
      if (detail?.run_id === id) extra.set(id, {
        run_id: id, revision: detail.revision, status: detail.state, detail, historical: true,
      });
    } catch (err) {
      if (err.status === 401) throw err;
      // Keep the rest of the record accessible with an explicit missing-history notice.
    }
  }));
  return { health: health.data, runs: [...recent, ...pending.map(id => extra.get(id)).filter(Boolean)],
    findings: catalogue, evaluation: recorded, role: (await role)?.data?.role };
}

// ---------------------------------------------------------------- shared pieces
// Pages without the evidence status panel still have to show that a record conflicts.
function conflictNotice(item) {
  const conflict = runRecordConflict(item);
  return conflict ? alertBox('warn', conflict, 'The run and its evidence disagree. Review the record before using this page.') : null;
}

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

function rulesOf(detail) {
  return Array.isArray(detail?.rules) ? detail.rules.filter(r => r && typeof r === 'object') : [];
}

function integrityPanel(item) {
  const d = item?.detail;
  if (!d) return null;
  const { uncertain, violations, outcome, malformed } = ruleSummary(d);
  const conflict = runRecordConflict(item);
  const review = !isActiveRun(item) && (conflict || needsReview(d) || item.status !== 'completed'
    || malformed || uncertain.length || overallVerdict(item) === 'inconclusive');
  const audit = d.warden_audit;
  const stop = d.stop;
  const receipts = d.receipt_reconciliation;
  const reviewMessage = {
    operator_halt_unconfirmed: 'Warden did not confirm the stop. Check remaining dispatches.',
    warden_audit_unavailable: 'Audit evidence is unavailable.',
    audit_verification_incomplete: 'Audit verification is incomplete.',
    independent_request_count_unverified: 'An independent request count is missing.',
    receipt_evidence_or_audit_mismatch: 'The receipt and evidence records did not reconcile.',
    evidence_reference_reused: 'A previously accepted reference was reused.',
    acceptance_transaction_failed: 'The acceptance write did not complete.',
    financial_observation_inconsistent: 'The financial amounts and rule decision did not agree.',
    rule_verdicts_inconclusive: 'One or more checks were inconclusive.',
  }[d.error];
  const reason = {
    incomplete: 'The run ended before all checks were accepted.',
    failed: 'Processing failed. Inspect the available observations before retrying.',
    halted: 'The run was halted. Only recorded checks are shown.',
    stopping: 'The operator requested a halt. Waiting for the final receipt count.',
    queued: 'Waiting for a worker.', running: 'Verification is in progress.',
  }[item.status];
  return h('section', { class: 'integrity card', 'aria-label': 'Evidence status' },
    h('div', { class: 'row' }, runState(item),
      badge(isActiveRun(item) ? 'Pending' : review ? 'Review required' :
        d.accepted === true ? 'Accepted' : 'Acceptance not recorded', review ? 'b-high' : 'b-muted'),
      h('span', { class: 'small' }, 'Integrity · ' + cell(d.audit_integrity ?? audit?.integrity)),
      h('span', { class: 'small' }, 'Evidence · ' + (isActiveRun(item) ? 'pending' : d.evidence_complete === true ? 'complete' :
        d.evidence_complete === false ? 'incomplete' : cell(audit?.completeness)))),
    reason ? h('p', {}, reason) : null,
    conflict ? h('p', { class: 'bad' }, conflict + '. The run and its evidence disagree, so its resolutions are withheld.') : null,
    typeof reviewMessage === 'string' ? h('p', {}, reviewMessage) : null,
    review ? h('p', { class: 'small' }, 'Sign-off withheld. Review evidence and Warden receipts before accepting a resolution.') : null,
    outcome === 'violation' ? h('p', { class: 'bad' }, 'Violation observed · ',
      violations.length ? violations.join(', ').replaceAll('_', ' ') : 'See the recorded findings') : null,
    !isActiveRun(item) && (uncertain.length || malformed) ? h('p', { class: 'small' },
      'Missing, inconsistent or inconclusive rules · ', uncertain.join(', ').replaceAll('_', ' ') || 'unknown record',
      malformed ? ' · unrecognized records present' : '') : null,
    receipts ? h('p', { class: 'small' }, 'Request reconciliation · ', cell(receipts.received), ' / ', cell(receipts.expected),
      receiptMatch(d) ? ' matched' : ' · review required') : null,
    stop ? kv([['Stop requested', timed(stop.requested_at)], ['Acknowledged', timed(stop.acknowledged_at)],
      ['In flight', cell(stop.in_flight)], ['Final fixed-run receipts', cell(stop.final_receipt_count)],
      ['Unfinished fixed checks', cell(stop.unfinished_checks)]]) : null);
}

// The first observed revision has no predecessor: its endpoints form the initial inventory.
function changedResources(runs, item) {
  const d = item?.detail;
  if (item?.historical) return 'Earlier comparison outside the recent window';
  const first = runs.length < 30 && !runs.some(r => r.historical) && runs[runs.length - 1]?.run_id === item?.run_id;
  if (first) return `Initial inventory (first observed revision, ${d?.inventory?.length || 0} endpoint${d?.inventory?.length === 1 ? '' : 's'})`;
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
      h('span', {}, `${latest.revision} · ${latest.run_id} · received ${clock(latest.detail?.timestamps?.T0)} · ${latest.status} · deployment busy`));
  }
  if (view.watching === latest.run_id && latest.status === 'completed') {
    const d = latest.detail || {};
    const { confirmed, resolved } = runCases(latest);
    const outcome = overallVerdict(latest);
    const text = confirmed.length ? `${confirmed.length} violation${confirmed.length === 1 ? '' : 's'} verified and opened as findings`
      : resolved.length ? `${resolved.length} finding${resolved.length === 1 ? '' : 's'} resolved by verified retest`
        : outcome === 'secure' ? 'all recorded rules secure' : 'inspect the rule results and evidence';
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
  const mine = runCases(item);
  const outcome = overallVerdict(item);
  const budget = d?.warden_policy?.max_requests_per_run ?? (sel.mode === 'latest' ? data.health.warden_policy?.max_requests_per_run : null);
  const requests = d?.metrics?.request_count;
  const peers = { warden: false, discovery: false, verification: false, ...data.health.peers, product: true, controller: labReady(data.health) };
  const label = sel.mode === 'historical' ? 'SELECTED REVISION' : 'LATEST REVISION';
  return [
    ...title(dedicated ? 'Live Lab' : 'Command Center',
      'Review recorded deployment events, rule results and Warden evidence for the approved synthetic travel application.'),
    selectionNotice(sel, dedicated ? 'lab' : 'overview'),
    eventBanner(sel, view),
    data.health.warden_policy?.budget_insufficient === true ? alertBox('warn', 'Insufficient request budget', 'The configured cap cannot cover this full suite. Partial results require review.') : null,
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
        h('p', { class: 'heroBadge' }, outcomeBadge(outcome)),
        mine.resolved.length && d.metrics?.retest_ms ? h('p', { class: 'small muted' }, `Retest resolved findings in ${seconds(d.metrics.retest_ms)}`)
          : d?.metrics?.change_to_finding_ms ? h('p', { class: 'small muted' }, `Violation verified ${seconds(d.metrics.change_to_finding_ms)} after the deployment event`)
            : d?.metrics?.total_run_ms ? h('p', { class: 'small muted' }, `Recorded duration ${seconds(d.metrics.total_run_ms)}`) : null),
      h('div', { class: 'heroCol wide' }, h('span', { class: 'microLabel' }, 'DEPLOYMENT PROGRESS'), tracker(item)))
      : card('No deployment observed', unavailable('Waiting for an authorized deployment event.')),
    integrityPanel(item),
    h('div', { class: 'metricGrid six' },
      metric('Historically verified findings', String(totals.total), 'all revisions', 'neutral'),
      metric('Currently open', String(totals.open), totals.open ? (waiting ? `${waiting} waiting for a person to approve` : 'require attention') : 'no open findings', totals.open ? 'bad' : 'neutral'),
      metric('Verified resolutions', String(totals.resolved), 'closed only on a new secure verdict', totals.resolved ? 'good' : 'neutral'),
      metric(`Confirmed in ${item?.revision || 'run'}`, d ? String(mine.confirmed.length) : '—',
        d ? (mine.resolved.length ? `${mine.resolved.length} resolved by this run` : 'violations verified in this run') : 'no run', mine.confirmed.length ? 'bad' : 'neutral'),
      isActiveRun(item)
        ? metric('Fixed-run Warden requests', 'counting', `${d?.tests?.length || 0} checks dispatched; total taken from Warden receipts at completion`, 'neutral')
        : metric('Fixed-run Warden requests', requests !== undefined && requests !== null ? (budget ? `${requests} / ${budget}` : String(requests)) : '—',
          budget ? `per-run budget, policy ${d?.warden_policy?.policy_ref || 'pol-lab'}` : 'budget not reported', 'neutral'),
      metric('Production activation', data.health.production_activation === false ? 'Disabled' : cell(data.health.production_activation),
        'approved synthetic lab only', data.health.production_activation === false ? 'good' : 'bad')),
    h('div', { class: 'grid2' },
      card('Deployment history', h('ol', { class: 'history' }, data.runs.map(r => {
        const f = runCases(r);
        return h('li', { class: r.run_id === item?.run_id ? 'current' : null },
          h('a', { class: 'histRev mono', href: runHref(dedicated ? 'lab' : 'overview', r, sel) }, r.revision),
          outcomeBadge(overallVerdict(r)),
          h('span', { class: 'histNote' }, isActiveRun(r) ? 'processing'
            : f.confirmed.length ? `${f.confirmed.length} finding${f.confirmed.length === 1 ? '' : 's'} observed` : f.resolved.length ? `${f.resolved.length} finding${f.resolved.length === 1 ? '' : 's'} resolved` : overallVerdict(r) === 'secure' ? 'all rules secure' : 'review run details'),
          h('span', { class: 'histTime mono' }, clock(r.detail?.timestamps?.T0)));
      }))),
      card('Component health', h('div', { class: 'chips' }, Object.entries(peers).map(([name, ready]) =>
        h('span', { class: `chip ${ready === true ? 'ok' : 'bad'}` }, h('span', { class: 'chipDot', 'aria-hidden': 'true' }), name, ready === true ? ' · ready' : ' · unavailable'))),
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

  ];
}

const newPages = (d) => d.new_pages?.length ? h('span', { class: 'mono' }, d.new_pages.join(', ')) : 'None in this version';
const AI_OFF = 'AI planner is off. See the recorded fixed checks.';
function aiSummary(d) {
  const ai = d.ai_plan;
  if (!ai) return 'Not recorded';
  if (ai.status === 'off') return AI_OFF;
  if (ai.status !== 'planned') return `None. ${ai.error || 'The AI did not answer.'} See fixed check records.`;
  const next = d.ai_follow_up;
  const refused = (ai.rejected?.length || 0) + (next?.rejected?.length || 0);
  return `${ai.tests?.length ?? 0} chosen first, ${next?.tests?.length || 0} more after seeing the results${refused ? `, ${refused} refused` : ''} (${ai.model})`;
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
  const result = (r) => {
    const id = r.same_cause_as || r.finding_id;
    return r.outcome === 'violation' && data.findings.some(f => f.finding_id === id)
      ? h('a', { href: link('finding', { id, run: null }) }, 'Problem found') : outcomeBadge(r.outcome);
  };
  const slow = Array.isArray(d.pacing?.slowdowns) ? d.pacing.slowdowns.filter(Boolean) : [];
  const why = (r) => r.suggested_by === 'ai' ? `AI: ${r.suggestion_reason || 'no reason given'}`
    : r.suggested_by === 'retest' ? 'Kestrel: repeats the test behind an open finding' : 'Kestrel: always run on added pages';
  const tests = (part, caption) => rulesOf(part).length ? table(['Rule tested', 'Page', 'Who chose it, and why', 'Result'], rulesOf(part).map(r => [r.business_rule,
    h('span', { class: 'mono' }, r.affected_page || ''), why(r),
    r.same_cause_as ? h('div', {}, result(r), h('p', { class: 'small muted' }, 'Same bug as a finding already reported for this version')) : result(r)]), caption) : null;
  return [...title('Test Plan', lead),
    selectionNotice(sel, 'plan'), integrityPanel(sel.run),
    h('div', { class: 'metricGrid four' },
      metric('Fixed checks run', `${d.tests?.length ?? 0}${d.planned_checks ? ` / ${d.planned_checks}` : ''}`, 'always the full set; the AI cannot skip any', 'neutral'),
      metric('New pages found', String(d.new_pages?.length || 0), 'pages this version added', d.new_pages?.length ? 'warn' : 'neutral'),
      metric('Tests added by the AI', String(added), ai?.status === 'off' ? 'AI planner is off' : 'chosen from an approved list', 'neutral'),
      metric('AI suggestions refused', String(refused), 'not approved, or already run', refused ? 'warn' : 'neutral')),
    card('1. Fixed checks', h('p', {}, 'The same reviewed checks are required for every version.'),
      rulesOf(d).length ? table(['Rule', 'Result'], rulesOf(d).map(r => [r.business_rule, result(r)]), 'Fixed checks')
        : unavailable(running ? 'Running now.' : 'Not recorded for this run.')),
    card('2. New pages and access rules', h('p', {}, 'Pages found in this version are tested without anyone telling Kestrel their names. ', h('strong', {}, 'New: '), newPages(d)),
      problem(release),
      rulesOf(release).length ? table(['Rule', 'Page', 'Result'], rulesOf(release).map(r => [r.business_rule,
        r.affected_page ? h('span', { class: 'mono' }, r.affected_page) : 'Whole application', result(r)]), 'New page and access checks')
        : unavailable(running ? 'Waiting to run.' : 'Not recorded for this run.')),
    card('3. Extra login tests', h('p', {}, 'Kestrel always runs the login tests on added pages. The AI sees what changed and chooses other tests from an approved list. It cannot remove a check, open an address of its own or decide a result.'),
      !ai ? unavailable(running ? 'The AI is thinking while the fixed checks run.' : 'Not recorded for this run.')
        : ai.status === 'off' ? unavailable(AI_OFF)
          : ai.status !== 'planned' ? alertBox('info', 'The AI did not help this time', `${ai.error || ''} Check the recorded results.`)
            : kv([['AI model', ai.model], ['Time to answer', `${ai.seconds} s`], ['What the AI thought', ai.summary || 'Not given']]),
      problem(extra), tests(extra, 'Extra login tests')),
    card('4. The AI looks at the results and decides again', h('p', {}, 'The AI now sees which checks passed or failed and chooses what to test next. It can also decide to stop.'),
      !next ? unavailable(running ? 'Waiting for the first results.' : 'Not recorded for this run.')
        : ['off', 'not_needed'].includes(next.status) ? unavailable('The AI was not asked again in this run.')
          : next.status !== 'planned' ? alertBox('info', 'The AI did not answer the second time', `${next.error || ''} All other results stand.`)
            : kv([['What the AI concluded', next.summary || 'Not given'], ['Time to answer', `${next.seconds} s`], ['Decision', next.tests?.length ? `Test ${next.tests.length} more` : 'Stop, nothing more to test']]),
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

// The latest stop request per run. It outlives the control, which every refresh replaces.
const stopRequests = new Map();
function haltControl(data) {
  const current = data.runs.find(isActiveRun);
  if (!current) return null;
  const id = current.run_id;
  const asked = stopRequests.get(id);
  const pending = current.status === 'stopping' || Boolean(asked?.waiting);
  const status = h('span', { role: 'status', class: 'small' }, asked ? asked.text : pending ? 'Stopping · awaiting final receipts' :
    data.role === 'viewer' ? 'Read only · an operator can halt this run.' :
    data.role === 'operator' ? 'Only the approved lab is in scope.' : 'Role unavailable · halt permission unverified.');
  const show = (text, waiting) => {
    stopRequests.set(id, { text, waiting });
    status.textContent = text;
    stop.disabled = waiting;
  };
  const stop = h('button', { type: 'button', disabled: pending, on: { click: async () => {
    if (stopRequests.get(id)?.waiting || pending || data.role !== 'operator') return;
    show('Stopping · confirming the Warden decision…', true);
    try {
      await post('/api/lab/runs/' + enc(id) + '/halt', {});
      show('Halt requested. Waiting for persisted state.', true);
    } catch (err) {
      show(err.status === 403 ? 'Operator permission required.'
        : err.status === 409 ? 'This run is already stopping or has ended. Check its recorded state.'
          : 'Halt not confirmed. Check Warden status before retrying.', false);
    }
  } } }, 'Emergency halt (operator only)');
  return h('section', { class: 'haltBar row', 'aria-label': 'Active laboratory run' },
    h('strong', {}, current.status + ' · ' + current.revision), h('span', { class: 'mono' }, id),
    data.role === 'operator' ? stop : null, status);
}

// ---------------------------------------------------------------- Targets & Runs
function targets(data, ctx) {
  const sel = selectRun(data.runs, ctx.runId);
  const ids = [...new Set(data.runs.map(r => r.detail?.target_ref).filter(Boolean))];
  return [...title('Targets & Runs', 'Approved laboratory target and its recent deployment runs.'),
    card('Approved target', table(['Target', 'Environment', 'Runs'], ids.map(t => [h('span', { class: 'mono' }, t),
      'Isolated synthetic travel application', String(data.runs.filter(r => r.detail?.target_ref === t).length)]), 'Lab target identities')),
    card('Runs', table(['Revision', 'Run', 'State', 'Outcome', 'Received', 'Fixed-run requests'], data.runs.map(r => [
      h('a', { href: runHref('scan', r, sel) }, r.revision), h('span', { class: 'mono' }, r.run_id), runState(r),
      outcomeBadge(overallVerdict(r)), timed(r.detail?.timestamps?.T0),
      cell(r.detail?.metrics?.request_count)]), 'Live lab runs')),
    unavailable('Runs start automatically when a deployment event is received; there is no manual scan button.')];
}

// ---------------------------------------------------------------- Activity Timeline / Replay
const validMillis = ms => Number.isFinite(ms) && Number.isFinite(new Date(ms).getTime());
function timeline(d) {
  const entries = Object.entries(d?.timestamps || {}).filter(([key, value]) => BOUNDARIES[key] && value)
    .map(([key, value]) => ({ at: value, label: BOUNDARIES[key], ref: d.run_id }));
  const groups = [['Fixed checks', d], ...linkedResults(d).map(group => [group.label, d[group.key]])];
  for (const [group, part] of groups) {
    for (const receipt of Array.isArray(part?.receipts) ? part.receipts : []) {
      if (validMillis(receipt?.started_ms)) entries.push({ at: new Date(receipt.started_ms).toISOString(),
        label: [group, 'Warden dispatch', receiptLabel(receipt.plan_id), cell(receipt.outcome)].join(' · '), ref: receipt.receipt_id });
    }
  }
  for (const [field, label] of [['requested_at', 'Stop requested'], ['acknowledged_at', 'Stop acknowledged']]) {
    if (d?.stop?.[field]) entries.push({ at: d.stop[field], label, ref: d.stop.halt_ref || d.run_id });
  }
  return entries.filter(event => Number.isFinite(Date.parse(event.at))).sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
}

const checkName = (planId) => String(planId || '').replace(/^run-[0-9a-f]+-/, '');
const receiptLabel = (planId) => /^obs-/.test(planId || '') ? 'Discovery observation (navigation and scripts)' : (checkLabel(checkName(planId)));

function scan(data, ctx) {
  const sel = selectRun(data.runs, ctx.runId);
  const d = sel.run?.detail;
  return [...title('Activity Timeline', 'Recorded run boundaries and time-stamped Warden receipts for the selected deployment.'),
    selectionNotice(sel, 'scan'), integrityPanel(sel.run),
    !d ? unavailable('No deployment received yet.') : [
      h('section', { class: 'statusHero compact' },
        h('div', { class: 'heroCol' }, h('span', { class: 'microLabel' }, 'REVISION'), h('p', { class: 'heroRevision' }, d.revision)),
        h('div', { class: 'heroCol' }, h('span', { class: 'microLabel' }, 'OUTCOME'), h('p', { class: 'heroBadge' }, outcomeBadge(overallVerdict(sel.run)))),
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
    selectionNotice(sel, 'replay'), integrityPanel(sel.run),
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
    selectionNotice(sel, 'deployments'), integrityPanel(sel.run),
    d ? card(`${d.revision} impact`, kv([
      ['Revision', h('span', { class: 'mono' }, d.revision)], ['Target', h('span', { class: 'mono' }, cell(d.target_ref))],
      ['Changed resources', changedResources(data.runs, sel.run)],
      ['Impact completeness', readable(d.impact_completeness)], ['Test selection', readable(d.selection_reason)],
    ]), idx > 0 ? (changes.length ? table(['Endpoint', `Before (${history.revisions[idx - 1].revision})`, `After (${d.revision})`],
      changes.map(row => [h('span', { class: 'mono' }, row.endpoint), classBadge(row.cells[idx - 1]), classBadge(row.cells[idx])]), 'Classification changes in this deployment')
      : unavailable('No classification change between this revision and the previous one.')) : unavailable('No earlier comparable inventory in this window.')) : null,
    card('Recent revisions and selected history', table(['Revision', 'Received', 'Changed resources', 'Outcome'], data.runs.map(r => [
      h('a', { href: runHref('deployments', r, sel) }, r.revision), timed(r.detail?.timestamps?.T0),
      changedResources(data.runs, r),
      outcomeBadge(overallVerdict(r))]), 'Lab deployment revisions'))];
}

const classBadge = (value) => value ? badge(value, { active: 'b-ok', zombie: 'b-high', shadow: 'b-violet', unknown: 'b-muted' }[value] || 'b-muted') : h('span', { class: 'muted' }, 'not observed');

function inventoryReview(item, opened) {
  const facts = inventoryFields(item);
  const id = item.method + ' ' + item.path;
  return h('details', { open: opened.has(id), on: { toggle: e => opened[e.target.open ? 'add' : 'delete'](id) } },
    h('summary', {}, 'Review evidence and ownership'), kv([
    ['Observation source', item.observation_source],
    ['First observed', timed(item.first)], ['Last observed', timed(item.last)],
    ['Last traffic', facts.lastTraffic], ['Last evidenced legitimate activity', timed(item.legitimate)],
    ['Last use in sample', trafficText(item.traffic).last],
    ['Use (sample traffic)', trafficText(item.traffic).use],
    ['Opened without login in sample', cell(item.traffic?.opened_without_login)],
    ['API version', item.version], ['Authentication', item.auth_exposure],
    ['Reachable without authentication', facts.unauthReachable], ['Data sensitivity', facts.dataExposure],
    ['Inferred from field names', item.likely_data.join(', ') || 'unknown'],
    ['Known vulnerable version', facts.versionWeakness], ['Owner', facts.owner],
    ['Sample owner', item.sample_owner || 'unknown'],
    ['Classification basis', item.reason], ['Confidence', item.confidence],
    ['Recommendation', facts.recommendation], ['Evidence', refList(item.refs)],
    ['Observed response fields', item.observed_fields.join(', ') || 'unknown'],
  ]));
}

function inventoryList(items, view) {
  const opened = view.opened ||= new Set();
  const result = h('div');
  const search = h('input', { type: 'search', placeholder: 'Search path, owner or evidence',
    'aria-label': 'Search API inventory', value: view.search || '',
    on: { input: e => { view.search = e.target.value; update(); } } });
  function choice(key, label, choices) {
    return h('select', { 'aria-label': label, on: { change: e => { view[key] = e.target.value; update(); } } },
      choices.map(([value, text]) => h('option', { value, selected: view[key] === value }, text)));
  }
  const filter = choice('classification', 'Filter API classification', [['all', 'All classifications'],
    ...['active', 'zombie', 'shadow', 'unknown'].map(k => [k, k])]);
  const order = choice('sort', 'Sort inventory', [['path', 'Path A–Z'], ['classification', 'Classification'], ['last', 'Latest observation']]);
  function update() {
    const q = (view.search || '').trim().toLowerCase();
    const shown = items.filter(i => (!view.classification || view.classification === 'all' || i.classification === view.classification)
      && [i.method, i.path, i.owner_ref, i.sample_owner, ...i.refs].some(v => String(v || '').toLowerCase().includes(q)));
    shown.sort((a, b) => (view.sort === 'last' ? (Date.parse(b.last) || 0) - (Date.parse(a.last) || 0)
      : view.sort === 'classification' ? a.classification.localeCompare(b.classification) : 0)
      || a.path.localeCompare(b.path) || a.method.localeCompare(b.method));
    mount(result, h('p', { class: 'small muted', role: 'status' }, shown.length + ' of ' + items.length + ' observed endpoints'),
      shown.length ? table(['Method', 'Path', 'Inferred class', 'Last observed', 'Use (sample traffic)', 'Evidence', 'Review details'], shown.map(i => [
        i.method, h('span', { class: 'mono' }, i.path), classBadge(i.classification), timed(i.last), trafficText(i.traffic).use,
        refList(i.refs), inventoryReview(i, opened)]), 'Observed API endpoints') :
        unavailable(items.length ? 'No matches. Clear the search or change the filter.' : 'No endpoints recorded for this revision.'));
  }
  update();
  return [h('div', { class: 'filterRow' }, search, filter, order), result];
}

function offlineReview(view) {
  const body = h('div');
  const sample = h('div');
  const compare = h('button', { type: 'button', class: 'btn', on: { click: async () => {
    compare.disabled = true;
    try {
      const response = await fetch('/data/inventory-review.json', { signal: AbortSignal.timeout(3000) });
      if (!response.ok) throw Error('Unavailable');
      const {window, samples} = await response.json();
      mount(sample, h('h3', {}, 'Recorded Discovery fixture · synthetic comparison'),
        h('p', {}, 'The same traffic observation under two registry assumptions. Neither observation is part of the lab run. Legitimate use and ownership remain unknown.'),
        kv([['Window start', timed(window.starts_at)], ['Window end', timed(window.ends_at)],
          ['Coverage', window.complete === true ? 'Complete fixture window' : 'Incomplete'], ['Window evidence', window.evidence_ref]]),
        table(['Endpoint', 'Registry', 'Last traffic', 'Inferred class', 'Action', 'Evidence'],
          samples.map(({registry, endpoint}) => {
            const [row] = inventoryRows([endpoint], true);
            return [row.method + ' ' + row.path, registry, timed(row.last_seen), classBadge(row.classification), row.recommendation, refList(row.refs)];
          }), 'Recorded synthetic registry comparison'));
      compare.hidden = true;
    } catch {
      mount(sample, unavailable('The historical comparison is unavailable.'));
      compare.disabled = false;
    }
  } } }, 'Compare synthetic registry records');
  const show = () => mount(body, view.snapshot ? [
    h('h3', {}, 'Historical offline snapshot · ' + view.snapshot.revision),
    ...inventoryList(view.snapshot.items, view.offline),
  ] : null);
  show();
  const input = h('input', { type: 'file', 'aria-label': 'Load approved offline Discovery JSON', on: { change: async () => {
    const file = input.files[0];
    if (!file) return;
    input.disabled = true;
    view.snapshot = null;
    view.offline = {};
    try {
      if (file.size > 1024 * 1024) throw Error('Too large');
      view.snapshot = offlineSnapshot(JSON.parse(await file.text()));
      show();
    } catch {
      mount(body, alertBox('error', 'Snapshot unavailable', 'Use an approved Discovery snapshot with a revision and up to 1,000 endpoints in a JSON file under 1 MiB.'));
    } finally { input.disabled = false; input.value = ''; }
  } } });
  return card('Offline inventory review', compare, sample,
    h('p', { class: 'small muted' }, 'Open a reviewed synthetic Discovery snapshot on this device. Local file claims are unverified and separate from the selected deployment. No upload or persistence.'),
    input, body);
}

function exportProjection(spec) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(spec, null, 2)], { type: 'application/json' }));
  try {
    const link = document.createElement('a');
    link.href = url;
    link.download = 'kestrel-inferred-openapi.json';
    link.click();
  } finally { setTimeout(() => URL.revokeObjectURL(url), 1000); }
}

function inventory(data, ctx, view) {
  const sel = selectRun(data.runs, ctx.runId);
  const d = sel.run?.detail;
  const sample = d?.traffic?.source === 'sample' && d.traffic.window_days === 90;
  const items = inventoryRows(d?.inventory || [], false, sample);
  const sampleOnly = sample && Array.isArray(d.traffic.only_in_traffic) ? d.traffic.only_in_traffic : [];
  const counts = ['active', 'zombie', 'shadow', 'unknown'].map(k => [k, items.filter(i => i.classification === k).length]);
  const history = classificationHistory(data.runs);
  const openapi = projectOpenApi(d?.inferred_openapi, items, d?.revision);
  const second = data.evaluation?.second_application;
  return [...title('API Inventory', 'Observed from navigation and page scripts as each test identity. No API specification was supplied.'),
    selectionNotice(sel, 'inventory'), conflictNotice(sel.run),
    !d ? unavailable('No deployment received yet.') : [
      h('div', { class: 'metricGrid four' },
        metric('Observed endpoints', String(items.length), `${d.revision} discovery`, 'neutral'),
        ...counts.map(([k, n]) => metric(k, String(n), { active: 'normal app navigation', zombie: 'retired, still reachable', shadow: 'script-only, never navigation', unknown: 'reachable, no rule met' }[k], n && k !== 'active' ? 'warn' : 'neutral'))),
      card('Endpoints', ...inventoryList(items, view),
        h('p', { class: 'small muted' }, 'Classification is inferred for review. Script references do not establish legitimate use. Sample traffic and sample owners are synthetic and separate from observed records.')),
      sampleOnly.length ? card('Seen only in sample traffic',
        h('p', {}, 'These routes appear only in the synthetic 90-day log. They are excluded from observed paths and the inferred API download.'),
        table(['Method', 'Path', 'Last used', 'Use (sample traffic)', 'Opened without login', 'Sample owner'],
          sampleOnly.filter(r => r && typeof r === 'object').map(r => [cell(r.method), h('span', { class: 'mono' }, cell(r.path)),
            trafficText(r).last, trafficText(r).use, cell(r.opened_without_login), r.owner_ref || 'unknown']), 'Routes seen only in sample traffic')) : null,
      history.revisions.length > 1 ? card('Classification across deployments', table(['Endpoint', ...history.revisions.map(r => r.revision)],
        history.rows.map(row => [h('span', { class: `mono${row.changed ? ' changed' : ''}` }, row.endpoint), ...row.cells.map(classBadge)]),
        'Endpoint classification by revision'), h('p', { class: 'small muted' }, 'A route is ZOMBIE only after it was seen active in an earlier revision and is now retired but still reachable.')) : null,
      card('Inferred OpenAPI projection', openapi ? kv([
        ['Format', `OpenAPI ${cell(openapi.openapi)}, marked x-inferred: ${String(openapi['x-inferred'])}`],
        ['Paths', h('span', { class: 'mono' }, Object.keys(openapi.paths || {}).join(', '))],
        ['Discovery evidence', `${d.discovery_evidence_refs?.length || 0} Warden observation records`],
        ['Not inferred', 'Response schemas and authentication requirements remain unknown.'],
      ]) : unavailable('Not recorded'), openapi ? h('button', { type: 'button', class: 'btn', on: { click: () => exportProjection(openapi) } }, 'Download inferred OpenAPI JSON') : null),
      second ? card('Second synthetic application · separate controlled evaluation', h('p', { class: 'bigStat' },
        `${second.observed_paths.length} / ${second.expected_paths.length}`), h('p', { class: 'small muted' },
        `Expected routes found without a specification: ${second.observed_paths.join(', ')}. Historical result from session ${short(data.evaluation.session)}; not part of this run.`)) : null,
    ], keepPart(view, 'comparison', null, () => offlineReview(view))];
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
      svg('text', { x: 24, y: y + 23 }, e.id.length > 28 ? e.id.slice(0, 27) + '…' : e.id), svg('text', { class: 'gClass', x: 330, y: y + 23, 'text-anchor': 'end' }, e.classification || ''));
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
  const graphSvg = svg('svg', { class: 'labGraph', viewBox: `0 0 780 ${height}`, role: 'group', 'aria-label': `Evidence graph with ${endpoints.length} endpoints` },
    svg('text', { class: 'gHead', x: 10, y: 16 }, 'OBSERVED ENDPOINT'), svg('text', { class: 'gHead', x: 520, y: 16 }, 'WARDEN OBSERVATION RECORD'),
    ...parts);
  const restore = endpoints.find(e => e.id === view.selected || e.evidence === view.selected);
  if (restore) queueMicrotask(() => select(view.selected === restore.id ? { kind: 'endpoint', ...restore } : { kind: 'evidence', id: restore.evidence, endpoint: restore.id }));
  return [...title('Knowledge Graph', `Each observed endpoint of ${d.revision} linked to the Warden observation that confirmed it.`),
    selectionNotice(sel, 'graph'), conflictNotice(sel.run),
    card('Evidence graph', h('div', { class: 'graphSplit' }, h('div', { class: 'graphView' }, graphSvg), inspector))];
}

// ---------------------------------------------------------------- Findings
function findingRows(findings) {
  return findings.map(f => [h('a', { href: link('finding', { id: f.finding_id, run: null }) }, f.title),
    badge(f.severity, severityClass(f.severity)), cell(f.owner_team), h('div', {}, badge(f.status, f.status === 'resolved' ? 'b-ok' : 'b-crit'),
      f.lifecycle !== f.status && f.lifecycle ? h('div', {class:'small'}, cell(f.lifecycle)) : null,
      f.occurrences?.[0]?.accepted === false ? badge('Review pending', 'b-high') : null),
    badge(approvalStatus(f).label, approvalStatus(f).cls), cell(f.revision),
    f.retest_revision ? cell(f.retest_revision) : h('span', { class: 'muted' }, 'not yet'),
    refCount(f.evidence_refs)]);
}

function findings(data, ctx, view) {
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
        findingRows(found), 'Verified live lab findings'));
  };
  update();
  return [...title('Findings', 'Each finding is a verified business-rule violation backed by acquired Warden evidence. It closes only on a new secure verdict.'),
    h('div', { class: 'metricGrid four' },
      metric('Waiting for approval', String(waiting), 'serious findings a person must confirm', waiting ? 'warn' : 'good'),
      metric('Verified findings', String(totals.total), 'all revisions', 'neutral'),
      metric('Open', String(totals.open), totals.open ? 'awaiting a verified fix' : 'none open', totals.open ? 'bad' : 'neutral'),
      metric('Resolved by verified retest', String(totals.resolved), 'new secure evidence recorded', totals.resolved ? 'good' : 'neutral')),
    card('Latest recorded event per case',
      h('div', {class:'chips'}, ['new', 'repeated', 'resolved', 'reopened', 'under_review', 'inconclusive'].map(label =>
        h('span', {class:'chip'}, label.replace('_',' ') + ' · ' + data.findings.filter(f =>
          (f.occurrences?.[0]?.lifecycle || f.lifecycle) === label).length))),
      unavailable('Older records can lack event history. A pending review cannot change an accepted case.')),
    card('Verified findings', h('div', { class: 'filterRow' }, search), results),
    unavailable('No finding is inferred from an HTTP status alone. Secure checks and inconclusive outcomes are not findings.')];
}

function occurrencePanel(f, ctx) {
  const rows = h('div');
  const state = h('p', { class: 'small muted', role: 'status' });
  const loaded = new Map();
  const more = h('button', { type: 'button', on: { click: async () => {
    more.disabled = true;
    const suffix = cursor ? '?before=' + enc(cursor) : '';
    try {
      const { data } = await get('/api/lab/findings/' + enc(f.finding_id) + '/history' + suffix);
      if (!isCurrent(ctx.token)) return;
      if (!Array.isArray(data?.items) || (data.next_before != null &&
        (!Number.isSafeInteger(data.next_before) || data.next_before <= 0 || (cursor && data.next_before >= cursor)))) {
        throw new Error('Invalid history');
      }
      append(data.items);
      cursor = data.next_before;
      more.hidden = !cursor;
    } catch (err) {
      if (!handleAuthError(err)) state.textContent = 'Older observations are unavailable. The visible history is incomplete.';
    } finally { more.disabled = false; }
  } } }, 'Load older observations');
  let cursor = null;
  const append = items => {
    for (const event of items) if (event?.id && isSafeId(event.run_id)) loaded.set(event.id, event);
    const list = [...loaded.values()];
    state.textContent = `${list.length} of ${cell(f.history_count)} recorded observations displayed`;
    mount(rows, list.length ? table(['Revision', 'Decision', 'Observed', 'Rule', 'Evidence'], list.map(e => [
      h('a', { href: link('reports', { run: e.run_id }), title: e.run_id }, e.revision || e.run_id),
      cell(e.lifecycle), timed(e.observed_at), outcomeBadge(e.outcome), refList(e.evidence_refs),
    ]), 'Recorded observations for this case') : unavailable('No occurrence log was supplied with this record.'));
  };
  append(Array.isArray(f.occurrences) ? f.occurrences : []);
  more.hidden = !(f.history_count > loaded.size);
  return card('Case history', kv([['Lifecycle', cell(f.lifecycle || f.status)],
    ['First run', f.first_run_id ? h('a', { href: link('reports', { run: f.first_run_id }) }, f.first_run_id) : 'Not recorded'],
    ['First observed', timed(f.first_observed_at)], ['Last observed', timed(f.last_observed_at)],
    ['Opening evidence', refList(f.original_evidence_refs)]]), rows, state, more);
}

function finding(data, ctx, view) {
  const id = ctx.params.get('id');
  let f = data.findings.find(item => item.finding_id === id);
  if (!f) return [...title('Finding'), unavailable('The requested finding was not returned by the live lab.')];
  const byId = (runId) => data.runs.find(r => r.run_id === runId);
  const original = byId(f.run_id);
  const retest = f.retest_run_id ? byId(f.retest_run_id) : null;
  const closed = f.status === 'resolved';
  const recordFor = run => ruleRecord(runEvidence(run), f.finding_id, f.category);
  const outcomeIn = run => {
    const outcome = recordFor(run)?.outcome;
    return outcome === 'secure' && runRecordConflict(run) ? 'inconclusive' : outcome;
  };
  const own = run => run && { ...run, detail: runEvidence(run) };
  const rule = recordFor(original);
  f = financialFinding(f, runEvidence(original));
  if (!view.ticket?.matches(f)) view.ticket = ticketPanel(f, data);
  const history = data.runs.filter(r => recordFor(r) || isActiveRun(r) || r === original || r === retest)
    .sort((a,b) => Date.parse(a.detail.timestamps?.T0) - Date.parse(b.detail.timestamps?.T0));
  return [
    h('div', { class: 'findingHead' },
      h('p', { class: 'microLabel' }, `FINDING · ${cell(f.category).replaceAll('_', ' ').toUpperCase()}`),
      h('h1', {}, f.title),
      h('div', { class: 'row' }, badge(`${f.severity} severity`, severityClass(f.severity)),
        badge(closed ? 'resolved by recorded retest' : cell(f.lifecycle || f.status), closed ? 'b-ok' : 'b-crit'),
        f.suggested_by === 'ai' ? badge('found by an AI-suggested test', 'b-violet') : null,
        h('span', { class: 'mono muted small' }, f.finding_id)),
      f.affected_page ? h('p', { class: 'mono' }, f.affected_page) : null,
      f.suggested_by === 'ai' && f.suggestion_reason ? h('p', { class: 'small muted' }, 'Why this test was suggested · ', f.suggestion_reason) : null),
    view.ticket.node,
    h('div', { class: 'grid2' },
      card('Business rule', h('p', { class: 'ruleText' }, cell(f.business_rule)),
        kv([['Expected', cell(f.expected)],
          ['Observed in ' + f.revision, REASONS[f.observed_reason] || cell(f.observed_reason)]])),
      card('Potential business impact', h('p', { class: 'impactText' }, cell(f.potential_impact)),
        kv([['Why this severity', cell(f.severity_reason)], ['Sample owner team (synthetic lab)', cell(f.owner_team)]]),
        h('p', { class: 'small muted' }, 'From the reviewed rule description. Synthetic laboratory data: no real customer, payment or loss is involved.'))),
    f.category === 'business_logic' ? refundPanel(own(original), own(retest)) : null,
    rule ? card(`Checks behind the ${f.revision} verdict`, table(['Check', 'Role', 'Observed status', 'Evidence'],
      (Array.isArray(rule.checks) ? rule.checks : []).filter(Boolean).map(c => [checkLabel(cell(c.name)), c.role === 'control' ? badge('control', 'b-muted') : badge('rule check', 'b-info'),
        cell(c.status_code), h('span', { class: 'mono', title: c.evidence_ref || '' }, short(cell(c.evidence_ref)))]), 'Checks for this rule')) : null,
    card('Evidence and resolution', h('div', { class: 'evidenceCompare' },
      h('div', { class: 'evCol open' },
        h('span', { class: 'evTag' }, `${f.revision} · OPEN`),
        kv([['Run', h('span', { class: 'mono' }, f.run_id)], ['Verdict', outcomeBadge('violation')],
          ['Confirmed at', timed(f.confirmed_at || runEvidence(original)?.timestamps?.T5)],
          ['Violation evidence', refList(f.evidence_refs, 'Violation evidence references')]])),
      h('div', { class: `evCol ${closed ? 'resolved' : 'pending'}` },
        h('span', { class: 'evTag' }, closed ? `${f.retest_revision} · RESOLVED` : 'AWAITING VERIFIED FIX'),
        closed ? kv([['Retest run', h('span', { class: 'mono' }, f.retest_run_id)], ['Retest evidence status', retest ? h('span', {}, outcomeBadge(outcomeIn(retest)),
          runRecordConflict(retest) ? ' · ' + runRecordConflict(retest) : null) : 'Recorded resolution · run details unavailable'],
          ['Resolved at', timed(f.resolved_at || runEvidence(retest)?.timestamps?.T7)],
          ['Why closed', REASONS[f.retest_reason] || cell(f.retest_reason)],
          ['Retest evidence', f.retest_evidence_refs?.length ? refList(f.retest_evidence_refs, 'Retest evidence references') : 'Not recorded for this record']])
          : unavailable('The finding stays open until a later deployment produces a new secure verdict for this rule.')))),
    card('Remediation', h('p', { class: 'ruleText' }, cell(f.remediation))),
    keepPart(view, 'history', f, () => occurrencePanel(f, ctx)),
    original ? card('Overall result for the recorded revision', h('p', {}, outcomeBadge(overallVerdict(original))), integrityPanel(original))
      : unavailable('The original run could not be loaded. See the preserved evidence references.'),
    card('Revision history for this rule', table(['Revision', 'Run', 'Rule verdict', 'Evidence'], history.map(r => {
      const rec = recordFor(r);
      return [r.revision, h('span', { class: 'mono' }, r.run_id), isActiveRun(r) ? runState(r) : outcomeBadge(outcomeIn(r)),
        rec ? refCount((Array.isArray(rec.checks) ? rec.checks : []).map(c => c?.evidence_ref).filter(Boolean)) : 'Not recorded'];
    }), 'Rule verdict by revision')),
  ];
}

function financialFinding(f, detail) {
  if (f.category !== 'business_logic' || f.financial) return f;
  // Older snapshots use a single reason for distinct conditions.
  const amounts = paymentSummary(detail?.verification?.financial_records?.alice);
  const short = amounts.shortfall > 0;
  const over = amounts.excess > 0;
  return { ...f, observed_reason: amounts.text,
    title: short || over ? amounts.text : 'Payment and refund integrity · review evidence',
    business_rule: 'Payment must cover fare. Cumulative refunds cannot exceed payment.',
    expected: 'Check both boundaries on the same booking and compare against a control.',
    severity_reason: 'This rule protects payment integrity. The recorded severity is a laboratory classification.',
    potential_impact: [short && 'A booking could be fulfilled before full payment.',
      over && 'A refund could exceed the amount collected.', 'No actual financial loss was measured.'].filter(Boolean).join(' '),
    remediation: [short && 'Check full payment before fulfillment.', over && 'Enforce cumulative limits atomically.',
      'Reconcile the booking and ledger before closing the case.'].filter(Boolean).join(' ') };
}

function refundPanel(original, retest) {
  const row = (label, run, control = false) => {
    const rule = rulesOf(run?.detail).find(row => row.category === 'business_logic');
    const record = run?.detail?.verification?.financial_records?.[control ? 'bob' : 'alice']
      || (control ? rule?.financial?.control : rule?.financial);
    const result = paymentSummary(record);
    if (result.kind === 'insufficient_evidence') return unavailable(label + ' · ' + result.text);
    const scale = Math.max(1, result.fare, result.paid, result.refunded);
    return h('div', { class: 'finRow ' + (result.shortfall || result.excess ? 'bad' : 'neutral') },
      h('div', { class: 'finHead' }, h('span', { class: 'microLabel' }, label),
        h('span', { class: 'mono small' }, run.revision)),
      h('div', { class: 'finTrack', 'aria-hidden': 'true' },
        h('div', { class: 'finFill', width: Math.min(result.refunded, result.paid) / scale * 100 }),
        result.excess ? h('div', { class: 'finFill excess', width: result.excess / scale * 100 }) : null,
        h('div', { class: 'finPaid', width: result.paid / scale * 100 })),
      h('div', { class: 'finNums' }, [['Expected fare', result.fare], ['Paid', result.paid],
        ['Cumulative refund', result.refunded], ['Excess refund', result.excess]].map(([key, n]) =>
        h('div', {}, h('span', { class: 'microLabel' }, key), h('strong', {}, units(n))))),
      h('p', {}, result.text),
      h('p', { class: 'small muted' }, 'Currency · ', cell(record.currency || rule?.financial?.currency)));
  };
  return h('section', { class: 'card finPanel', 'data-card': 'Refund integrity' },
    h('h2', {}, 'Payment and refund integrity'),
    h('p', { class: 'small muted' }, 'Synthetic minor units. Payment must cover fare and total refunds must stay within payment. No actual loss was measured.'),
    row('Recorded amounts', original), row('Control booking', original, true),
    retest ? row('Retest amounts', retest) : null);
}

function retest(data, ctx) {
  const sel = selectRun(data.runs, ctx.runId);
  const resolved = historicalResolutions(data.runs, data.findings);
  return [...title('Retest History', 'A finding closes only when a later deployment produces a new secure verdict with fresh evidence.'),
    integrityPanel(sel.run),
    card('Historical evidence-backed resolutions', table(['Finding', 'Opened in', 'Resolved in', 'Current status', 'Original evidence', 'Retest evidence', 'Resolved at'],
      resolved.map(f => [h('a', { href: link('finding', { id: f.finding_id, run: null }) }, f.title), f.revision, f.retest_revision,
        f.current_status, refCount(f.original_evidence_refs || f.evidence_refs), refCount(f.retest_evidence_refs), timed(f.resolved_at)]), 'Historical resolutions from acquired retest runs')),
    card('Verdict per revision', table(['Revision', 'Run', 'Overall verdict', 'Confirmed', 'Resolved', 'Retest latency'], data.runs.map(r => {
      const f = runCases(r);
      return [h('a', { href: runHref('reports', r, sel) }, r.revision), h('span', { class: 'mono' }, r.run_id),
        outcomeBadge(overallVerdict(r)),
        String(f.confirmed.length), String(f.resolved.length),
        r.detail?.metrics?.retest_ms ? seconds(r.detail.metrics.retest_ms) : h('span', { class: 'muted' }, 'not applicable')];
    }), 'Revision-aware verification'))];
}

// ---------------------------------------------------------------- Warden Safety Center
function warden(data, ctx) {
  const sel = selectRun(data.runs, ctx.runId);
  const d = sel.run?.detail;
  const ev = data.evaluation;
  const budget = d?.warden_policy?.max_requests_per_run ?? (sel.mode === 'latest' ? data.health.warden_policy?.max_requests_per_run : null);
  const used = d?.metrics?.request_count;
  const audit = d?.warden_audit;
  return [...title('Warden Safety Center', 'Kestrel services decide what to test; only the Warden can act on the target, inside scope and budget.'),
    selectionNotice(sel, 'warden'), integrityPanel(sel.run),
    !d ? unavailable('No deployment received yet.') : [
      h('p', { class: 'sectionTag live' }, `RECORDED LAB RUN · ${d.revision}`),
      h('div', { class: 'metricGrid four' },
        metric('Fixed-run Warden requests', Number.isFinite(used) ? String(used) : '—', 'dispatched for this run', 'neutral'),
        metric('Per-run budget', budget ? String(budget) : 'Not reported', `policy ${d.warden_policy?.policy_ref || 'not reported'}`, 'neutral'),
        metric('Budget remaining', budget && Number.isFinite(used) ? String(budget - used) : '—', 'requests beyond the budget are refused', budget && Number.isFinite(used) ? used <= budget ? 'good' : 'bad' : 'neutral'),
        metric('Production activation', data.health.production_activation === false ? 'Disabled' : cell(data.health.production_activation), 'approved synthetic lab only', data.health.production_activation === false ? 'good' : 'bad')),
      budget && Number.isFinite(used) ? h('div', { class: 'budgetBar', 'aria-label': `${used} of ${budget} requests used` },
        h('div', { class: 'budgetFill', width: (used / budget) * 100 }), h('span', {}, `${used} of ${budget} requests used`)) : null,
      linkedResults(d).length ? card('Separate Warden records', table(['Group', 'State', 'Requests', 'Limit', 'Audit'], linkedResults(d).map(group => {
        const part = d[group.key];
        return [group.label, cell(group.status), cell(part?.request_count), cell(part?.warden_policy?.max_requests_per_run),
          cell(part?.audit_integrity ?? part?.warden_audit?.integrity)];
      }), 'Additional recorded checks')) : null,
      card('Audit integrity', audit ? kv([
        ['Hash-chain integrity', audit.integrity ? badge(audit.integrity, audit.integrity === 'valid' ? 'b-ok' : 'b-crit') : 'Not recorded'],
        ['Run audit completeness', audit.completeness ? badge(audit.completeness, audit.completeness === 'verified' ? 'b-ok' : 'b-high') : 'Not recorded'],
        ['Audit records checked', cell(audit.record_count)], ['Checked at', timed(audit.checked_at)],
        ['Approved target', h('span', { class: 'mono' }, cell(d.target_ref))],
      ]) : unavailable('Audit verification was not recorded for this run.')),
      card('Dispatch receipts', table(['Check', 'Receipt', 'Outcome', 'Started', 'Audit references'], (Array.isArray(d.receipts) ? d.receipts.filter(Boolean) : []).map(r => [
        receiptLabel(r.plan_id), h('span', { class: 'mono' }, cell(r.receipt_id)),
        badge(cell(r.outcome), statusClass(r.outcome)),
        validMillis(r.started_ms) ? clock(new Date(r.started_ms).toISOString()) : 'Not recorded',
        /^obs-/.test(r.plan_id || '') ? h('span', { class: 'muted' }, 'discovery') : refCount((d.tests || []).find(t => t.plan_id === r.plan_id)?.audit_refs)]), 'Actual Warden receipts')),
    ],
    ev ? [
      h('p', { class: 'sectionTag historical' }, `HISTORICAL · controlled evaluation · session ${short(ev.session)} · build ${ev.implementation_sha.slice(0, 7)}`),
      h('div', { class: 'metricGrid four' },
        metric('Other services blocked', `${ev.safety.services_blocked.blocked} / ${ev.safety.services_blocked.total}`, 'from every target network', 'neutral'),
        metric('In flight after halt', String(ev.safety.halt.in_flight_after_halt), `next dispatch refused (HTTP ${ev.safety.halt.dispatch_after_halt_status})`, 'neutral'),
        metric('Out-of-scope monitor hits', String(ev.safety.sentinel_hits), 'sentinel outside scope', 'neutral'),
        metric('Budget enforcement', `${ev.safety.budget.allowed} allowed`, `request ${ev.safety.budget.refused_attempt} refused (HTTP ${ev.safety.budget.refusal_status})`, 'neutral')),
      h('p', { class: 'small muted' }, `${ev.safety.note} Source: ${ev.sources.map(s => s.file).join(', ')}.`),
    ] : null];
}

// ---------------------------------------------------------------- Performance & Cost
function cost(data, ctx) {
  const sel = selectRun(data.runs, ctx.runId);
  const d = sel.run?.detail;
  const m = d?.metrics || {};
  return [...title('Budget & Cost', 'Measured for each run from recorded boundaries. Missing values are explained, never shown as zero.'),
    selectionNotice(sel, 'cost'), conflictNotice(sel.run),
    !d ? unavailable('No deployment received yet.') : [
      h('p', { class: 'sectionTag live' }, `RECORDED · measured for ${d.revision}`),
      h('div', { class: 'metricGrid' }, METRICS.map(([key, label, why]) => {
        const value = m[key];
        return h('section', { class: `metricTile ${Number.isFinite(value) ? 'neutral' : 'na'}`, 'data-metric': label },
          h('span', { class: 'microLabel' }, label.toUpperCase()),
          h('p', { class: 'metricValue', title: Number.isFinite(value) ? `${value} ms` : '' }, Number.isFinite(value) ? seconds(value) : 'Not applicable'),
          h('p', { class: 'small muted' }, Number.isFinite(value) ? `${value.toLocaleString('en-US')} ms exact` : (why || (isActiveRun(sel.run) ? 'Run still in progress.' : 'Not measured for this run.'))));
      })),
      card('Execution and model usage', kv([
        ['Fixed-run Warden requests', cell(m.request_count)], ['Fixed verification calls', cell(m.verification_calls)],
        ...linkedResults(d).map(group => [group.label + ' · Warden requests', cell(d[group.key]?.request_count)]),
        ['Evidence reads', cell(m.evidence_reads)],
        ['AI model calls', m.llm_calls ? cell(m.llm_calls) + ' · ' + cell(d.ai_plan?.model) + ' · suggestions only' :
          d.ai_plan?.status === 'off' ? 'AI planner is off' : cell(m.llm_calls)],
        ['AI model tokens', cell(m.tokens)], ['External model cost', m.external_model_cost_minor === null ? 'Depends on your AI account; not measured here' : `${cell(m.external_model_cost_minor)} (minor units)`],
      ])),
      card('Recent revisions and selected history', table(['Revision', 'Total run', 'Change → verified finding', 'Change → retest', 'Fixed-run requests'], data.runs.map(r => [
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
  if (!d) return [...title('Reports'), selectionNotice(sel, 'reports'), unavailable('No matching deployment available.')];
  const mine = runCases(item);
  const outcome = overallVerdict(item);
  const additional = linkedResults(d).flatMap(group => group.rules.map(row => ({ ...row, group: group.label })));
  const rules = [...rulesOf(d), ...additional];
  mine.confirmed = mine.confirmed.map(f => financialFinding(f, d));
  return [...title(`Run report · ${item.revision}`, 'Recorded Controller and Warden evidence for this synthetic deployment.'),
    selectionNotice(sel, 'reports'),
    h('section', { class: `statusHero compact ${outcome || ''}` },
      h('div', { class: 'heroCol' }, h('span', { class: 'microLabel' }, 'REVISION'), h('p', { class: 'heroRevision' }, item.revision), h('p', { class: 'mono small muted' }, item.run_id)),
      h('div', { class: 'heroCol' }, h('span', { class: 'microLabel' }, 'VERIFICATION OUTCOME'), h('p', { class: 'heroBadge' }, outcomeBadge(outcome))),
      h('div', { class: 'heroCol' }, kv([['Target', h('span', { class: 'mono' }, cell(d.target_ref))], ['Received', timed(d.timestamps?.T0)],
        ['Completed', timed(d.timestamps?.completed_at)], ['Duration', seconds(d.metrics?.total_run_ms)]]))),
    integrityPanel(item), reportDownloads(item, data, ctx),
    h('div', { class: 'metricGrid' },
      metric('Observed endpoints', Array.isArray(d.inventory) ? String(d.inventory.length) : '—', 'from discovery', 'neutral'),
      metric('Checks executed', Array.isArray(d.tests) ? String(d.tests.length) : '—', 'fixed run through Warden', 'neutral'),
      metric('Warden receipts', Array.isArray(d.receipts) ? String(d.receipts.length) : '—', 'fixed run only', 'neutral'),
      metric('Confirmed in this run', String(mine.confirmed.length), 'violation records', mine.confirmed.length ? 'bad' : 'neutral'),
      metric('Resolved by this run', String(mine.resolved.length), 'verified retests', mine.resolved.length ? 'good' : 'neutral')),
    rules.length ? card('Rule verdicts', table(['Business rule', 'Verdict', 'Observation'], rules.map(r => [
      h('div', {}, h('strong', {}, r.group ? r.group + ' · ' : '', r.title), h('div', { class: 'small muted' }, r.business_rule)),
      outcomeBadge(r.outcome), r.category === 'business_logic'
        ? paymentSummary(r.financial || d.verification?.financial_records?.alice).text : REASONS[r.reason] || cell(r.reason)]), 'Rule verdicts for this run')) : null,
    d.verification?.financial_records?.alice ? refundPanel(item, null) : null,
    mine.confirmed.length ? card('Findings confirmed in this run', table(['Finding', 'Severity', 'Potential business impact', 'Evidence', 'Remediation'],
      mine.confirmed.map(f => [h('a', { href: link('finding', { id: f.finding_id, run: null }) }, f.title), badge(f.severity, severityClass(f.severity)),
        cell(f.potential_impact), refCount(f.evidence_refs), cell(f.remediation)]), 'Findings confirmed in this run')) : null,
    mine.resolved.length ? card('Findings resolved by this retest', table(['Finding', 'Opened in', 'Original evidence', 'Retest evidence', 'Resolved at'],
      mine.resolved.map(f => [h('a', { href: link('finding', { id: f.finding_id, run: null }) }, f.title), f.revision,
        refCount(f.original_evidence_refs || f.evidence_refs), refCount(f.retest_evidence_refs), timed(f.resolved_at)]), 'Findings resolved by this run')) : null,
    !mine.confirmed.length && !mine.resolved.length && outcome === 'secure'
      ? h('div', { class: 'emptyState good' }, h('strong', {}, 'No violations confirmed'),
        h('span', {}, `All ${rules.length || 'reviewed'} rules returned a secure verdict for ${d.revision}. This applies only to the recorded scope.`)) : null,
    unavailable('Local exports are redacted, unsigned snapshots. Confirm the record against the source before sign-off.')];
}

// ---------------------------------------------------------------- Evaluation
function evaluationPage(data) {
  const ev = data.evaluation;
  const live = findingTotals(data.findings);
  if (!ev) return [...title('Evaluation'), unavailable('The recorded evaluation summary is not available in this deployment.')];
  const ratio = n => Number.isFinite(n) ? n.toFixed(3) : 'undefined';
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
      h('p', { class: 'ruleText' }, `Precision ${ratio(ev.detection.precision)} · Recall ${ratio(ev.detection.recall)} on this dataset`),
      h('p', { class: 'small muted' }, `Developer-controlled synthetic dataset · ${ev.detection.cases} cases across ${ev.detection.configurations} randomized fault combinations; ${c.inconclusive} inconclusive.`)),
      card('Speed and resolution', kv([
        ['Deployment → verified finding', `${seconds(ev.detection.finding_latency_ms.median)} median (n = ${ev.detection.finding_latency_ms.n}, historical)`],
        ['Nearest-rank p95', `${seconds(ev.detection.finding_latency_ms.p95_nearest_rank)} (n = ${ev.detection.finding_latency_ms.n}; too small for a stable tail)`],
        ['LIVE · verified resolutions in this session', h('strong', {}, `${live.resolved} / ${live.total}`)],
        ['Model calls in evaluation', `${ev.detection.llm_calls} · external model cost ${ev.detection.external_model_cost_minor}`],
        ['Historical seeded challenge', `${ev.challenge?.cases ?? '—'}-case randomized challenge selected · ${ev.challenge?.status ?? 'status unavailable'}`],
      ]))),
    card('Current laboratory session', kv([['Latest run', cell(data.runs[0]?.run_id)], ['Latest outcome', data.runs.length ? outcomeBadge(overallVerdict(data.runs[0])) : 'Unavailable']]), h('a', { href: link('challenge') }, 'View the separate judge-seeded lab challenge →')),
    card('Limitations', h('ul', {}, ev.detection.limitations.map(l => h('li', {}, l)),
      h('li', {}, 'Controller, Discovery and Verification are dedicated prototype implementations; integration with the original services remains subject to acceptance.'),
      h('li', {}, 'These recorded numbers used only the fixed checks. The AI planner was added later, is not part of them, and never decides a result.'))),
    h('div', { class: 'pillars' },
      pillar('REVENUE INTEGRITY', 'Check recorded fare and refund decisions for each completed run.'),
      pillar('AGENCY TRUST', 'Agency data boundaries checked with positive controls.'),
      pillar('ENGINEERING EFFICIENCY', 'Review evidence, assign a local draft and verify remediation before closure.')),
    card(`${p.label} · proposed one-service staging pilot`, h('div', { class: 'metricGrid three' },
      metric('Estimated per month', inr(p.monthly_inr), 'estimate, not a quote', 'neutral'),
      metric('Per deployment', inr(p.per_deployment_inr), `at ${p.deployments_per_month} deployments per month`, 'neutral'),
      metric('External model spend', ev.detection.external_model_cost_minor === 0 ? inr(0) : cell(ev.detection.external_model_cost_minor), 'historical evaluation · minor units', 'neutral')),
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

// A refresh replaces the controls. Return the keyboard and the text selection to the same one.
function keepFocus(root, rebuild) {
  const before = document.activeElement || document.body;
  const name = el => el.getAttribute('aria-label') || el.textContent;
  const alike = () => [...root.querySelectorAll(before.localName)].filter(el => name(el) === name(before));
  const place = alike().indexOf(before);
  const { selectionStart: from, selectionEnd: to } = before;
  rebuild();
  const control = before.isConnected ? before : alike()[place];
  if (!control || control === document.activeElement) return;
  control.focus({ preventScroll: true });
  if (typeof from === 'number') control.setSelectionRange(from, to);
}

// A part with its own state stays on the page until the record it shows changes.
function keepPart(view, part, record, build) {
  const key = JSON.stringify(record);
  if (view[part]?.key !== key) view[part] = { key, node: build() };
  return view[part].node;
}

// Poll quickly only while a deployment is being processed, so progress reflects real boundaries.
async function page(root, ctx, name) {
  const view = {};
  let busy = false;
  let lastSuccess = null;
  let active = false;
  let held = 0;
  let lastSignature = null;
  let stamp = null;
  const update = async () => {
    if (busy || !isCurrent(ctx.token)) return;
    busy = true;
    try {
      const data = await acquire(ctx, name);
      if (!isCurrent(ctx.token)) return;
      lastSuccess = new Date().toISOString();
      active = data.runs.some(isActiveRun);
      for (const id of stopRequests.keys()) {
        if (!data.runs.some(r => r.run_id === id && isActiveRun(r))) stopRequests.delete(id);
      }
      updateLabShell(data.runs, data.health);
      // Unchanged records: keep the rendered page (no flicker, no replaced controls); refresh the time only.
      const signature = JSON.stringify([data.health, data.runs, data.findings, data.role, Boolean(data.evaluation), [...stopRequests]]);
      if (signature === lastSignature && stamp?.isConnected) {
        stamp.textContent = `Last updated ${timed(lastSuccess)}`;
        return;
      }
      // Replacing a control while it is pressed would lose the click. Wait for the press, but not for long.
      if (root.querySelector(':active') && held < 3) { held += 1; return; }
      held = 0;
      lastSignature = signature;
      const keepScroll = document.scrollingElement?.scrollTop || 0;
      stamp = h('p', { class: 'small muted updated' }, `Last updated ${timed(lastSuccess)}`);
      keepFocus(root, () => mount(root, haltControl(data), ...present(name, data, ctx, view), stamp));
      if (document.scrollingElement && keepScroll) document.scrollingElement.scrollTop = keepScroll;
      root.dataset.state = active ? 'active' : 'idle';
      root.dataset.latestRevision = data.runs[0]?.revision || '';
      root.dataset.latestStatus = data.runs[0]?.status || '';
    } catch (err) {
      if (!isCurrent(ctx.token) || handleAuthError(err)) return;
      updateLabShell([], { ready: false });
      root.dataset.state = 'unavailable';
      mount(root, ...title('Live lab unavailable', 'Acquired records could not be refreshed.'),
        alertBox('error', 'Unavailable', `Last successful update: ${timed(lastSuccess)}. ${err.message || 'Read failed.'}`));
    } finally { busy = false; }
  };
  await update();
  const tick = () => {
    if (!isCurrent(ctx.token)) return;
    if (!document.hidden) update();
    setTimeout(tick, document.hidden ? 5000 : active ? 1000 : 4000);
  };
  setTimeout(tick, active ? 1000 : 4000);
}

export const LAB_PAGES = Object.fromEntries([
  'lab', 'overview', 'onboarding', 'plan', 'scan', 'deployments', 'inventory', 'graph', 'findings',
  'finding', 'retest', 'replay', 'warden', 'cost', 'reports', 'evaluation', 'candidate',
].map(name => [name, (root, ctx) => page(root, ctx, name)]));
LAB_PAGES.challenge = challengePage;
