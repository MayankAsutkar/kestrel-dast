// Read-only presentation of acquired local-lab records in the existing Product shell.
// This module never calls standalone /api/v1 routes or supplies fixture defaults.
import { enc, get, post } from './api.js';
import { handleAuthError, isCurrent, link } from './app.js';
import { alertBox, badge, h, kv, mount, table } from './dom.js';
import { formatTime, severityClass, statusClass } from './logic.js';
import { graphSvg } from './pages.js';
import { challengePage } from './challenge_page.js';

const BOUNDARIES = {
  T0: 'Deployment event received', T1: 'Discovery started', T2: 'Discovery completed',
  T3: 'Plan generated', T4: 'First authorized test', T5: 'Finding verified',
  T6: 'Finding presented', T7: 'Retest completed',
  verification_completed: 'Verification completed', completed_at: 'Run completed',
};
const METRICS = {
  change_to_discovery_ms: 'Change to discovery', change_to_first_test_ms: 'Change to first test',
  change_to_finding_ms: 'Change to verified finding', total_run_ms: 'Total run',
  retest_ms: 'Change to retest completion', request_count: 'Warden requests',
  verification_calls: 'Verification calls', evidence_reads: 'Evidence reads',
  llm_calls: 'LLM calls', tokens: 'Tokens', external_model_cost_minor: 'External model cost (minor units)',
  finding_presented_at: 'Finding presented at',
};
const unavailable = (detail) => alertBox('info', 'Unavailable in live lab', detail);
const refs = (items) => items?.length ? h('span', { class: 'mono' }, items.join(', ')) : 'Not recorded';
const resources = (items) => items?.length ? refs(items) : 'None observed';
const cell = (value) => value === null || value === undefined || value === '' ? 'Not recorded' : String(value);
const timed = (value) => value ? formatTime(value) : 'Not recorded';
const title = (name, lead) => [h('p', { class: 'eyebrow' }, 'LIVE LAB · ACQUIRED EVIDENCE'),
  h('h1', {}, name), h('p', { class: 'lead' }, lead)];
const card = (name, ...contents) => h('section', { class: 'card' }, h('h2', {}, name), ...contents);
const runLink = (page, item) => h('a', { href: link(page, { run: item.run_id }) }, item.run_id);

async function acquire() {
  const [health, runs, findings] = await Promise.all([
    get('/api/lab/health'), get('/api/lab/runs'), get('/api/lab/findings'),
  ]);
  if (!Array.isArray(runs.data) || !Array.isArray(findings.data)) throw new Error('Invalid live lab presentation contract');
  return { health: health.data, runs: runs.data, findings: findings.data };
}

function selectedRun(data, ctx) {
  return ctx.runId ? data.runs.find(item => item.run_id === ctx.runId) : data.runs[0];
}

function runState(item) {
  return item ? badge(item.status, statusClass(item.status)) : 'No run acquired';
}

function summary(data, ctx, dedicated = false) {
  const item = selectedRun(data, ctx);
  const d = item?.detail;
  const peers = { product: true, controller: data.health.ready, ...data.health.peers };
  const open = data.findings.filter(f => f.status === 'open').length;
  return [
    ...title(dedicated ? 'Live Lab' : 'Command Center',
      'Current local security operations from acquired deployment runs and Warden-mediated checks.'),
    h('div', { class: 'grid' },
      card('Current revision', h('p', { class: 'heroId' }, d ? cell(d.revision) : 'No deployment observed'),
        h('p', { class: 'small muted' }, d ? timed(d.timestamps?.T0) : 'Waiting for an authorized deployment event')),
      card('Run state', h('p', {}, runState(item)), h('p', { class: 'small muted' }, item ? item.run_id : 'No run acquired')),
      card('Verified findings', h('p', { class: 'heroId' }, String(data.findings.length)),
        h('p', { class: 'small muted' }, `${open} currently open`)),
      card('Warden requests', h('p', { class: 'heroId' }, cell(d?.metrics?.request_count)),
        h('p', { class: 'small muted' }, d ? `For ${d.run_id}` : 'No run selected'))),
    card('Component health', table(['Component', 'Status'],
      Object.entries(peers).map(([name, ready]) => [name, badge(ready ? 'ready' : 'unavailable', ready ? 'b-good' : 'b-warn')]),
      'Actual lab component health')),
    card('Recent deployment runs', table(['Revision', 'Run', 'State', 'Received', 'Verification'],
      data.runs.map(r => [r.revision, runLink('scan', r), runState(r), timed(r.detail?.timestamps?.T0),
        cell(r.detail?.verification?.outcome)]), 'Acquired deployment runs')),
    d ? card('Recent recorded events', table(['Time', 'Event', 'Reference'],
      timeline(d).slice(-5).reverse().map(e => [timed(e.at), e.label, e.ref]),
      'Latest persisted events for selected run')) : null,
    d ? card('Selected run', kv([
      ['Target', cell(d.target_ref)], ['Affected resources', resources(d.affected_resources)],
      ['Impact completeness', cell(d.impact_completeness)],
      ['Selection reason', cell(d.selection_reason)],
      ['First test latency', metricValue('change_to_first_test_ms', d.metrics?.change_to_first_test_ms)],
      ['Verified finding latency', metricValue('change_to_finding_ms', d.metrics?.change_to_finding_ms)],
    ]), h('div', { class: 'row' },
      h('a', { class: 'btn', href: link('inventory', { run: d.run_id }) }, 'Explore APIs'),
      h('a', { class: 'btn', href: link('findings', { run: d.run_id }) }, 'Review findings'),
      h('a', { class: 'btn', href: link('warden', { run: d.run_id }) }, 'Inspect Warden receipts'))) : null,
    dedicated && d ? card('Executed checks', table(['Check', 'Plan', 'Evidence', 'Audit'],
      (d.tests || []).map(t => [t.name, t.plan_id, cell(t.evidence_ref), refs(t.audit_refs)]),
      'Actual selected checks')) : null,
    dedicated && d && ['queued', 'running'].includes(d.state) ? haltControl(d.run_id) : null,
    unavailable('Production dispatch remains disabled. This view presents the fixed-scope local laboratory only.'),
  ];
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

function targets(data) {
  const targets = [...new Set(data.runs.map(r => r.detail?.target_ref).filter(Boolean))];
  return [...title('Targets & Runs', 'Approved laboratory targets and their actual deployment runs.'),
    card('Observed target identities', table(['Target', 'Runs'], targets.map(target => [target,
      String(data.runs.filter(r => r.detail?.target_ref === target).length)]), 'Lab target identities')),
    card('Runs', table(['Run', 'Revision', 'State', 'Received', 'Requests'], data.runs.map(r => [
      runLink('scan', r), r.revision, runState(r), timed(r.detail?.timestamps?.T0),
      cell(r.detail?.metrics?.request_count)]), 'Live lab runs')),
    unavailable('Target registration and run creation are controlled by the separate lab deployment workflow.')];
}

function timeline(d) {
  const entries = Object.entries(d?.timestamps || {}).filter(([key, value]) => BOUNDARIES[key] && value)
    .map(([key, value]) => ({ at: value, label: BOUNDARIES[key], ref: key }));
  for (const receipt of d?.receipts || []) {
    if (Number.isFinite(receipt.started_ms)) entries.push({ at: new Date(receipt.started_ms).toISOString(),
      label: `Warden dispatch: ${cell(receipt.outcome)}`, ref: receipt.receipt_id });
  }
  return entries.sort((a, b) => a.at.localeCompare(b.at));
}

function scan(data, ctx) {
  const d = selectedRun(data, ctx)?.detail;
  return [...title('Activity Timeline', 'Persisted run boundaries and Warden dispatch timestamps.'),
    !d ? unavailable('No selected run has been acquired.') : [
      card('Run progress', kv([['Run', d.run_id], ['Revision', d.revision], ['State', d.state],
        ['Verification outcome', cell(d.verification?.outcome)], ['Error', cell(d.error)]])),
      card('Observed timeline', table(['Time', 'Recorded event', 'Reference'],
        timeline(d).map(e => [timed(e.at), e.label, e.ref]), 'Acquired execution timeline')),
      card('Selected tests', table(['Check', 'Plan', 'Evidence'], (d.tests || []).map(t =>
        [t.name, t.plan_id, cell(t.evidence_ref)]), 'Actual selected tests')),
      unavailable('Per-step Controller activity events are not exposed by the laboratory contract; only persisted boundaries and receipts are shown.'),
    ]];
}

function deployments(data, ctx) {
  const d = selectedRun(data, ctx)?.detail;
  return [...title('Deployment Intelligence', 'Revision-linked changes actually recorded by the local lab.'),
    card('Recorded deployments', table(['Revision', 'Run', 'Received', 'State', 'Affected resources'], data.runs.map(r => [
      r.revision, runLink('deployments', r), timed(r.detail?.timestamps?.T0), runState(r),
      resources(r.detail?.affected_resources)]), 'Lab deployment revisions')),
    d ? card('Selected revision impact', kv([
      ['Revision', d.revision], ['Target', cell(d.target_ref)],
      ['Affected resources', resources(d.affected_resources)], ['Impact completeness', cell(d.impact_completeness)],
      ['Test selection', cell(d.selection_reason)],
    ])) : null,
    unavailable('The lab records deployment receipt time and revision but does not expose the deployment event ID or a full change graph.')];
}

function inventory(data, ctx, view) {
  const d = selectedRun(data, ctx)?.detail;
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
      table(['Method', 'Path', 'Classification', 'Fields', 'Observed', 'Evidence'], shown.map(i => [
        i.method, i.path, badge(i.classification, statusClass(i.classification)), refs(i.field_names),
        timed(i.observed_at), cell(i.evidence_ref)]), 'Observed API endpoints'));
  };
  update();
  return [...title('API Inventory', 'Endpoints and classifications supported by actual Discovery observations.'),
    !d ? unavailable('No selected run has been acquired.') : [
      card('Inventory snapshot', kv([['Run', d.run_id], ['Revision', d.revision],
        ['Observed endpoints', String(items.length)], ['Discovery evidence', refs(d.discovery_evidence_refs)]])),
      card('Endpoints', h('div', { class: 'filterRow' }, search, filter), result),
      card('Inferred OpenAPI projection', h('p', { class: 'small muted' },
        'Derived from observed endpoints. This is not a supplied application specification.'),
      h('pre', { class: 'mono' }, d.inferred_openapi ? JSON.stringify(d.inferred_openapi, null, 2) : 'Not recorded')),
      unavailable('Ownership, last traffic time, and authentication requirements are shown only where Discovery recorded them; no missing values are inferred.'),
    ]];
}

function graph(data, ctx) {
  const d = selectedRun(data, ctx)?.detail;
  if (!d) return [...title('Knowledge Graph', 'Evidence-linked application observations.'), unavailable('No selected run has been acquired.')];
  const nodes = [];
  const edges = [];
  for (const i of d.inventory || []) {
    const endpoint = `${i.method} ${i.path}`;
    if (!nodes.some(n => n.id === endpoint)) nodes.push({ id: endpoint, kind: 'endpoint', confidence: null,
      evidence_refs: i.evidence_ref ? [i.evidence_ref] : [] });
    if (i.evidence_ref) {
      if (!nodes.some(n => n.id === i.evidence_ref)) nodes.push({ id: i.evidence_ref, kind: 'observation',
        confidence: null, evidence_refs: [i.evidence_ref] });
      edges.push({ source_ref: endpoint, relation: 'observed by', target_ref: i.evidence_ref,
        confidence: null, evidence_refs: [i.evidence_ref] });
    }
  }
  const inspector = h('div', { class: 'graphNodeInspector', role: 'status' }, 'Select a node to inspect its evidence.');
  return [...title('Knowledge Graph', 'Observed endpoint-to-evidence links from the selected Discovery snapshot.'),
    card('Evidence graph', nodes.length ? h('div', { class: 'graphView' }, graphSvg({ nodes, edges }, n => {
      mount(inspector, kv([['Node', n.id], ['Type', n.kind], ['Evidence', refs(n.evidence_refs)]]));
    })) : h('p', {}, 'No graph observations acquired.'), inspector),
    card('Observed relationships', table(['Endpoint', 'Relationship', 'Observation'],
      edges.map(e => [e.source_ref, e.relation, e.target_ref]), 'Evidence-linked endpoint relationships')),
    unavailable('Discovery does not expose an independently observed role/resource relationship graph for this lab run.')];
}

function findingRows(findings) {
  return findings.map(f => [h('a', { href: link('finding', { id: f.finding_id }) }, f.title),
    badge(f.severity, severityClass(f.severity)), badge(f.status, statusClass(f.status)),
    cell(f.revision), cell(f.retest_revision || f.revision), refs(f.evidence_refs)]);
}

function findings(data, view) {
  const results = h('div');
  const search = h('input', { type: 'search', placeholder: 'Search findings',
    'aria-label': 'Search live lab findings', value: view.search || '',
    on: { input: e => { view.search = e.target.value; update(); } } });
  const update = () => {
    const q = (view.search || '').toLowerCase();
    const found = data.findings.filter(f => [f.title, f.category, f.finding_id].some(v =>
      String(v || '').toLowerCase().includes(q)));
    mount(results, h('p', { class: 'small muted' }, `${found.length} of ${data.findings.length} verified finding records`),
      table(['Finding', 'Severity', 'Status', 'First revision', 'Latest revision', 'Evidence'],
        findingRows(found), 'Verified live lab findings'));
  };
  update();
  return [...title('Findings', 'Evidence-backed laboratory findings and their current retest status.'),
    card('Verified findings', h('div', { class: 'filterRow' }, search), results),
    unavailable('No finding is inferred from HTTP status alone. Secure checks and inconclusive outcomes are not findings.')];
}

function finding(data, ctx) {
  const id = ctx.params.get('id');
  const f = data.findings.find(item => item.finding_id === id);
  if (!f) return [...title('Finding', 'Verified laboratory evidence.'), unavailable('The requested finding was not returned by the live lab.')];
  const related = data.runs.filter(r => (r.detail?.findings || []).some(item => item.finding_id === id));
  return [...title(f.title, 'Evidence-backed laboratory finding and revision history.'),
    card('Finding detail', kv([['Finding ID', f.finding_id], ['Category', cell(f.category)],
      ['Severity', badge(f.severity, severityClass(f.severity))], ['Status', badge(f.status, statusClass(f.status))],
      ['First revision', cell(f.revision)], ['Latest revision', cell(f.retest_revision || f.revision)],
      ['Run', cell(f.run_id)], ['Evidence references', refs(f.evidence_refs)],
      ['Business impact', cell(f.business_impact)],
      ['Remediation', cell(f.remediation)]])),
    card('Recorded revision outcomes', table(['Revision', 'Run', 'Status', 'Evidence'], related.map(r => {
      const x = r.detail.findings.find(item => item.finding_id === id);
      return [r.revision, runLink('scan', r), x.status, refs(x.evidence_refs)];
    }), 'Finding and retest history'))];
}

function retest(data) {
  const rows = data.runs.flatMap(r => (r.detail?.findings || []).filter(f => f.status === 'resolved')
    .map(f => [f.title, r.revision, runLink('scan', r), refs(f.evidence_refs), 'Resolved by verified secure outcome']));
  return [...title('Retest History', 'Resolution requires a subsequent secure verification outcome.'),
    card('Evidence-backed resolutions', table(['Finding', 'Fixed revision', 'Retest run', 'Evidence', 'Result'],
      rows, 'Resolved findings from actual retests')),
    card('All revision checks', table(['Revision', 'Run', 'Verification outcome', 'Retest latency'], data.runs.map(r => [
      r.revision, runLink('retest', r), cell(r.detail?.verification?.outcome),
      metricValue('retest_ms', r.detail?.metrics?.retest_ms)]), 'Revision-aware verification'))];
}

function replay(data, ctx, view) {
  const d = selectedRun(data, ctx)?.detail;
  const events = timeline(d);
  if (!d) return [...title('Mission Replay', 'Review persisted laboratory events.'), unavailable('No selected run has been acquired.')];
  const stage = h('div');
  const count = h('span', { class: 'small muted' });
  const update = () => {
    const index = Math.max(0, Math.min(view.index || 0, events.length - 1));
    view.index = index;
    count.textContent = events.length ? `${index + 1} / ${events.length}` : '0 / 0';
    mount(stage, events.length ? kv([['Time', timed(events[index].at)], ['Event', events[index].label],
      ['Reference', events[index].ref]]) : h('p', {}, 'No persisted events acquired.'));
  };
  update();
  return [...title('Mission Replay', 'Step through persisted timestamps and Warden receipts. Playback is local and read-only.'),
    card('Recorded event', h('div', { class: 'row' },
      h('button', { type: 'button', on: { click: () => { view.index = (view.index || 0) - 1; update(); } } }, 'Previous'),
      h('button', { type: 'button', on: { click: () => { view.index = (view.index || 0) + 1; update(); } } }, 'Next'), count), stage),
    card('All recorded events', table(['Time', 'Event', 'Reference'], events.map(e =>
      [timed(e.at), e.label, e.ref]), 'Mission replay events')),
    unavailable('The lab does not expose the original Controller event stream. No intermediate steps are synthesized.')];
}

function warden(data, ctx) {
  const d = selectedRun(data, ctx)?.detail;
  return [...title('Warden Safety Center', 'Actual dispatch receipts and audit references for fixed-scope laboratory checks.'),
    !d ? unavailable('No selected run has been acquired.') : [
      card('Safety posture', kv([['Target', cell(d.target_ref)],
        ['Production activation', data.health.production_activation === false ? 'Disabled' : cell(data.health.production_activation)],
        ['Run state', cell(d.state)], ['Request count', cell(d.metrics?.request_count)]])),
      card('Warden receipts', table(['Receipt', 'Plan', 'Outcome', 'Started', 'Audit'],
        (d.receipts || []).map(r => [cell(r.receipt_id), cell(r.plan_id),
          badge(cell(r.outcome), statusClass(r.outcome)),
          Number.isFinite(r.started_ms) ? timed(new Date(r.started_ms).toISOString()) : 'Not recorded',
          refs((d.tests || []).find(t => t.plan_id === r.plan_id)?.audit_refs)]), 'Actual Warden receipts')),
      unavailable('The Product lab contract does not expose the full Warden decision ledger, policy identity, denial log, or budget balance. Receipt outcomes and audit references are shown where acquired.'),
    ]];
}

function metricValue(key, value) {
  if (value === null || value === undefined) return 'Not measured';
  if (key.endsWith('_ms')) return `${value} ms`;
  if (key === 'finding_presented_at') return timed(value);
  return String(value);
}

function cost(data, ctx) {
  const d = selectedRun(data, ctx)?.detail;
  return [...title('Budget & Cost', 'Measured run-level requests, latency and model expenditure.'),
    !d ? unavailable('No selected run has been acquired.') : [
      card('Measured run metrics', table(['Metric', 'Value'], Object.entries(METRICS).map(([key, label]) => [
        label, metricValue(key, d.metrics?.[key])]), 'Actual lab run measurements')),
      card('Recorded timestamps', table(['Boundary', 'Time'], Object.entries(BOUNDARIES).map(([key, label]) => [
        label, timed(d.timestamps?.[key])]), 'Recorded execution boundaries')),
      unavailable('The lab does not expose remaining Warden budget balances or total operating cost. External model expenditure is measured separately; missing measurements are not shown as zero.'),
    ]];
}

function reports(data, ctx) {
  const d = selectedRun(data, ctx)?.detail;
  return [...title('Reports', 'Read-only report assembled from acquired laboratory records.'),
    !d ? unavailable('No selected run has been acquired.') : [
      card('Run report', kv([['Run', d.run_id], ['Revision', d.revision], ['Target', cell(d.target_ref)],
        ['State', cell(d.state)], ['Discovered endpoints', String((d.inventory || []).length)],
        ['Executed tests', String((d.tests || []).length)], ['Warden receipts', String((d.receipts || []).length)],
        ['Verification outcome', cell(d.verification?.outcome)],
        ['Confirmed or resolved findings in run', String((d.findings || []).length)]])),
      card('Finding and remediation records', table(['Finding', 'Status', 'Evidence', 'Remediation'],
        (d.findings || []).map(f => [f.title, f.status, refs(f.evidence_refs), cell(f.remediation)]),
        'Finding remediation for selected run')),
      unavailable('The original signed report/export contract is not available from the lab backend. This page does not create or claim a signed report.'),
    ]];
}

function candidate() {
  return [...title('Synthetic candidate', 'Recorded replay is separate from acquired live laboratory results.'),
    unavailable('The standalone synthetic candidate fixture is intentionally unavailable in LIVE LAB mode. Use the separate read-only demo to inspect fixture data.')];
}

function present(page, data, ctx, view) {
  switch (page) {
    case 'lab': return summary(data, ctx, true);
    case 'overview': return summary(data, ctx);
    case 'onboarding': return targets(data);
    case 'scan': return scan(data, ctx);
    case 'deployments': return deployments(data, ctx);
    case 'inventory': return inventory(data, ctx, view);
    case 'graph': return graph(data, ctx);
    case 'findings': return findings(data, view);
    case 'finding': return finding(data, ctx);
    case 'retest': return retest(data);
    case 'replay': return replay(data, ctx, view);
    case 'warden': return warden(data, ctx);
    case 'cost': return cost(data, ctx);
    case 'reports': return reports(data, ctx);
    case 'candidate': return candidate();
    default: return [unavailable('Unknown laboratory page.')];
  }
}

async function page(root, ctx, name) {
  const view = {};
  let busy = false;
  let lastSuccess = null;
  const update = async () => {
    if (busy || !isCurrent(ctx.token)) return;
    busy = true;
    try {
      const data = await acquire();
      if (!isCurrent(ctx.token)) return;
      lastSuccess = new Date().toISOString();
      mount(root, ...present(name, data, ctx, view),
        h('p', { class: 'small muted' }, `LIVE LAB · refreshed ${timed(lastSuccess)}`));
    } catch (err) {
      if (!isCurrent(ctx.token) || handleAuthError(err)) return;
      mount(root, ...title('Live lab unavailable', 'Acquired records could not be refreshed.'),
        alertBox('error', 'Unavailable', `Last successful update: ${timed(lastSuccess)}. ${err.message || 'Read failed.'}`));
    } finally { busy = false; }
  };
  await update();
  const timer = setInterval(() => {
    if (!isCurrent(ctx.token)) { clearInterval(timer); return; }
    if (root.contains(document.activeElement) &&
        ['INPUT', 'SELECT'].includes(document.activeElement.tagName)) return;
    update();
  }, 5000);
}

export const LAB_PAGES = Object.fromEntries([
  'lab', 'overview', 'onboarding', 'scan', 'deployments', 'inventory', 'graph', 'findings',
  'finding', 'retest', 'replay', 'warden', 'cost', 'reports', 'candidate',
].map(name => [name, (root, ctx) => page(root, ctx, name)]));
LAB_PAGES.challenge = challengePage;
