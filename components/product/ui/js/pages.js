// Mission Control pages. Every value comes from a Controller response proxied
// by the product server; unavailable data is shown as such, never invented.
import { enc, get, post } from './api.js';
import { handleAuthError, isCurrent, link, refreshSession, state } from './app.js';
import { alertBox, badge, h, kv, mount, svg, table } from './dom.js';
import {
  FINDING_GROUPS, approvalState, collectFindingPages, countBy, describeHalt, edgeEvidence, explainError,
  formatConfidence, formatMinor, formatTime, inventoryFields, isSafeId, isTerminal,
  localToUtcIso, measurementNote, mergeEvents, nextDelay, parseRefList, severityClass, show,
  stageTrail, statusClass,
} from './logic.js';

const MAX_POLLS = 600;
const MAX_POLL_FAILURES = 8;

async function lab(root, ctx) {
  let active = true;
  let lastSuccess = null;
  window.addEventListener('hashchange', () => { active = false; }, { once: true });
  async function update() {
    const [health, runs, findings] = await Promise.all([
      get('/api/lab/health'), get('/api/lab/runs'), get('/api/lab/findings'),
    ]);
    if (!active || !isCurrent(ctx.token)) return;
    lastSuccess = new Date().toISOString();
    const all = runs.data;
    const selected = ctx.runId ? all.find(item => item.run_id === ctx.runId) : all[0];
    const d = selected?.detail;
    mount(root,
      h('h1', {}, 'Live lab Command Center'),
      h('p', { class: 'lead' }, 'Actual local application requests through Warden. Production activation remains disabled.'),
      h('p', { class: 'small muted' }, `Last updated ${formatTime(lastSuccess)}`),
      h('section', { class: 'card' }, h('h2', {}, 'Components'),
        table(['Component', 'Status'], Object.entries({ controller: health.data.ready, ...health.data.peers, product: true })
          .map(([name, ok]) => [name, ok ? 'READY' : 'UNAVAILABLE']), 'Live component health')),
      h('section', { class: 'card' }, h('h2', {}, 'Deployment runs'),
        table(['Revision', 'Run', 'Status', 'Verification'], all.map(item => [
          item.revision, h('a', { href: link('lab', { run: item.run_id }) }, item.run_id),
          item.status, item.detail.verification?.outcome || 'pending',
        ]), 'Live deployment runs')),
      d ? h('section', { class: 'card' }, h('h2', {}, `Run ${d.run_id}`),
        h('p', {}, `Revision ${d.revision} · ${d.state} · ${d.verification?.reason || d.error || 'in progress'}`),
        ['queued', 'running'].includes(d.state) ? h('button', { type: 'button', class: 'btn', on: { click: async () => {
          try { await post(`/api/lab/runs/${enc(d.run_id)}/halt`, {}); await update(); }
          catch (err) { mount(root, h('h1', {}, 'Live lab Command Center'), errorPanel(err, 'Emergency halt')); }
        } } }, 'Emergency halt (operator only)') : null,
        h('h3', {}, 'Observed API inventory'),
        table(['Method', 'Path', 'Class', 'Evidence'], d.inventory.map(i => [i.method, i.path, i.classification, i.evidence_ref]), 'Observed endpoints'),
        h('h3', {}, 'Selected checks and Warden receipts'),
        table(['Check', 'Plan', 'Evidence'], d.tests.map(t => [t.name, t.plan_id, t.evidence_ref]), 'Executed checks'),
        table(['Receipt', 'Plan', 'Outcome', 'Started (ms)'], (d.receipts || []).map(r =>
          [r.receipt_id, r.plan_id, r.outcome, String(r.started_ms)]), 'Actual Warden dispatch receipts'),
        h('h3', {}, 'Actual measurements'),
        table(['Metric', 'Value'], [
          ...Object.entries(d.timestamps || {}),
          ...Object.entries(d.metrics || {}),
        ].map(([key, value]) => [key, String(value)]), 'Run timestamps and costs')) : null,
      h('section', { class: 'card' }, h('h2', {}, 'Findings and retests'),
        findings.data.length ? table(['Finding', 'Severity', 'Status', 'First revision', 'Latest revision', 'Evidence', 'Remediation'],
          findings.data.map(f => [f.title, f.severity, f.status, f.revision,
            f.retest_revision || f.revision, (f.evidence_refs || []).join(', '), f.remediation]), 'Actual findings')
          : h('p', {}, 'No confirmed findings.')),
    );
  }
  await update();
  while (active && isCurrent(ctx.token)) {
    await new Promise(resolve => setTimeout(resolve, 2000));
    if (!active || !isCurrent(ctx.token)) break;
    try { await update(); } catch (err) {
      if (!active || !isCurrent(ctx.token)) break;
      if (handleAuthError(err)) break;
      mount(root, h('h1', {}, 'Live lab Command Center'),
        alertBox('error', 'UNAVAILABLE', `Live state could not be refreshed. Last successful update: ${lastSuccess ? formatTime(lastSuccess) : 'none'}. Retrying.`));
    }
  }
}

// ------------------------------------------------------------ helpers

async function load(fn) {
  try {
    return { ok: true, value: await fn() };
  } catch (err) {
    if (handleAuthError(err)) throw err;
    return { ok: false, err };
  }
}

function errorPanel(err, what) {
  const tone = err.code === 'not_found' ? 'info' : 'error';
  const detail = `${explainError(err)} [${show(err.code)}${err.message ? `: ${err.message}` : ''}]`;
  return alertBox(tone, `${what}: unavailable`, detail);
}

function header(title, lead) {
  return [h('h1', {}, title), lead ? h('p', { class: 'lead' }, lead) : null];
}

function needRun(root, ctx, title) {
  if (ctx.runId) return true;
  mount(root, ...header(title),
    alertBox('info', 'No run selected', 'Enter a run ID in the top bar, or register a target and start a run on the Onboarding page.'),
    h('a', { class: 'btn', href: link('onboarding') }, 'Go to Onboarding'));
  return false;
}

async function allFindings(runId) {
  return collectFindingPages(async (cursor) => {
    const q = cursor ? `?cursor=${enc(cursor)}` : '';
    return (await get(`/api/v1/runs/${enc(runId)}/findings${q}`)).data;
  });
}

function bars(counts, unknownKey = 'unknown') {
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  return h('div', { class: 'bars' }, Object.entries(counts).map(([k, v]) => h('div', { class: 'bar' },
    h('span', {}, k),
    h('div', { class: 'barTrack', role: 'img', 'aria-label': `${k}: ${v} of ${total}` },
      h('div', { class: `barFill${k === unknownKey ? ' unknown' : ''}`, width: total ? (100 * v) / total : 0 })),
    h('span', { class: 'mono' }, String(v)))));
}

function sourceBadge(source) { return badge(source, statusClass(source)); }

/** Stage track from stageTrail(): reported stages only, none invented. */
function stageTrailView(steps) {
  if (!steps.length) return h('p', { class: 'small muted' }, 'No stages reported yet.');
  return h('ol', { class: 'trail', 'aria-label': 'Stages reported by the controller' }, steps.map((s) => h('li', {
    class: s.current ? `step current ${statusClass(s.status)}${s.live ? ' live' : ''}` : 'step passed',
    'aria-current': s.current ? 'step' : null,
  }, h('span', { class: 'dot', 'aria-hidden': 'true' }),
  h('span', { class: 'stageName' }, s.stage), h('span', { class: 'stageState' }, s.status))));
}

function runHero(run, events) {
  const result = state.meta?.controller?.health?.mode === 'standalone_fixture' &&
    run.status === 'completed' && events.find(e => e.source === 'fixture' && e.stage === 'REPORT' &&
      ['fixture_retest_fixed', 'fixture_retest_still_present', 'fixture_retest_inconclusive'].includes(e.reason_code));
  return [
    h('div', { class: 'heroTop' },
      h('div', { class: 'heroMain' },
        h('div', { class: 'eyebrow' }, 'Run'),
        h('div', { class: 'heroId' }, run.run_id),
        h('div', { class: 'heroMeta' },
          h('span', {}, 'Target ', h('strong', {}, `${run.target_ref} @ ${run.revision}`)),
          h('span', {}, 'Started ', h('strong', {}, formatTime(run.started_at))),
          h('span', {}, 'Ended ', h('strong', {}, run.ended_at ? formatTime(run.ended_at) : 'not ended')))),
      h('div', { class: 'heroStatus' }, badge(run.status, statusClass(run.status)),
        h('span', { class: 'small muted' }, `stage ${show(run.stage)}`))),
    stageTrailView(stageTrail(events, run)),
    result ? h('section', {},
      h('h2', {}, 'Synthetic retest outcome'),
      h('p', {}, result.summary),
      h('p', {}, 'Synthetic evidence refs: ', refList(result.evidence_refs)),
      h('a', { class: 'btn', href: link('reports', { run: run.run_id }) }, 'Open retest report')) : null,
  ];
}

function refList(refs) {
  if (!refs || !refs.length) return h('span', { class: 'muted' }, 'none');
  return h('span', { class: 'mono' }, refs.join(', '));
}

function busy(button, label) {
  const original = button.textContent;
  button.disabled = true;
  button.textContent = label;
  return () => { button.disabled = false; button.textContent = original; };
}

// ------------------------------------------------------------ overview

async function overview(root, ctx) {
  const meta = state.meta;
  if (!ctx.runId) {
    const controller = meta?.controller;
    const ready = controller?.reachable && controller?.compatible && controller?.health?.ready;
    const fixture = meta?.product_mode === 'standalone';
    let recentRuns = state.session.run_ids || [];
    if (meta?.synthetic_demo && ready) {
      const workspace = await load(() => get('/api/demo/workspace'));
      if (!isCurrent(ctx.token)) return;
      if (workspace.ok) recentRuns = workspace.value.data.run_ids;
    }
    const unsupported = meta?.unsupported ? Object.entries(meta.unsupported) : [];
    mount(root,
      h('div', { class: 'eyebrow overviewEyebrow' }, 'SECURITY WORKSPACE / COMMAND CENTER'),
      ...header('Command Center', 'A focused view of application changes, verified findings, and safety decisions for runs you are authorized to inspect.'),
      h('section', { class: 'overviewWelcome', 'aria-label': 'Workspace status' },
        h('div', { class: 'overviewWelcomeCopy' },
          h('span', { class: `overviewStatus${ready ? '' : ' unavailable'}` }, h('span', { class: 'overviewStatusDot', 'aria-hidden': 'true' }),
            ready ? 'CONTROLLER READY' : 'CONTROLLER UNAVAILABLE'),
          h('h2', {}, meta?.synthetic_demo ? 'Run a synthetic lab.' : 'Start with an authorized run.'),
          h('p', {}, meta?.synthetic_demo
            ? 'Register a lab and start a run. Review the approval in Warden, then inspect the findings and retest the next revision.'
            : 'Enter a run ID in the top bar to inspect its revision, evidence, inventory, and Warden decisions. Access is checked by Controller on every request.'),
          h('div', { class: 'overviewActions' },
            h('a', { class: meta?.synthetic_demo ? 'btn primary' : 'btn', href: link('onboarding') }, 'Targets & runs'),
            h('a', { class: meta?.synthetic_demo ? 'btn' : 'btn primary', href: '/demo.html' }, 'Explore synthetic demo'))),
        h('div', { class: 'overviewDiagram', role: 'img', 'aria-label': 'Illustrative flow: deployment revision, verified evidence, and Warden policy' },
          h('span', { class: 'overviewDiagramLabel' }, 'WORKFLOW / ILLUSTRATIVE'),
          h('div', { class: 'overviewDiagramNodes' },
            h('span', {}, h('small', {}, '01'), 'REVISION'),
            h('span', {}, h('small', {}, '02'), 'EVIDENCE'),
            h('span', {}, h('small', {}, '03'), 'WARDEN')),
          h('span', { class: 'overviewDiagramFoot' }, 'CHANGE AWARE  /  PROOF FIRST  /  SAFETY ENFORCED'))),
      h('div', { class: 'overviewSummary' },
        h('section', { class: 'card overviewSummaryCard' }, h('h2', {}, 'Run context'),
          h('strong', {}, 'No run selected'),
          h('p', {}, meta?.synthetic_demo ? 'Recent runs are available until the console restarts. Export reports to keep a copy.'
            : recentRuns.length ? 'Choose a recent run from the Run field above, or enter another run ID you can access.' : 'No runs are associated with this browser session. Enter an authorized run ID to view Controller records.'),
          recentRuns.length ? h('div', { class: 'overviewRecent' }, recentRuns.slice(0, 3).map(id => h('a', { href: link('overview', { run: id }) }, id))) : null),
        h('section', { class: 'card overviewSummaryCard' }, h('h2', {}, 'Data origin'),
          h('strong', {}, fixture ? 'Standalone synthetic fixture' : 'Integrated Controller'),
          h('p', {}, fixture ? 'All records in this environment are synthetic. The public demo is isolated from operational APIs.' : 'Run data is loaded from the connected Controller when access is authorized.')),
        h('section', { class: 'card overviewSummaryCard' }, h('h2', {}, 'Safety boundary'),
          h('strong', {}, 'Controller-enforced access'),
          h('p', {}, 'Sign-in establishes identity; it does not grant target, run, approval, or execution permissions.'))),
      h('details', { class: 'overviewDetails' }, h('summary', {}, 'Contract capabilities and limitations'),
        h('div', { class: 'overviewDetailsBody' },
          h('p', {}, 'Controller capabilities: ', meta?.controller_capabilities?.length ? meta.controller_capabilities.join(', ') : 'unavailable'),
          unsupported.length ? h('ul', {}, unsupported.map(([key, explanation]) => h('li', {}, h('strong', {}, key), ': ', explanation))) : h('p', {}, 'No additional limitations reported.'))));
    return;
  }
  const id = enc(ctx.runId);
  const [run, findings, inventory, usage, audit, events] = await Promise.all([
    load(async () => (await get(`/api/v1/runs/${id}`)).data),
    load(() => allFindings(ctx.runId)),
    load(async () => (await get(`/api/v1/runs/${id}/inventory`)).data),
    load(async () => (await get(`/api/v1/runs/${id}/usage`)).data),
    load(async () => (await get(`/api/v1/runs/${id}/audit`)).data),
    load(async () => (await get(`/api/v1/runs/${id}/events?after_seq=0`)).data),
  ]);
  if (!isCurrent(ctx.token)) return;

  const runCard = h('section', { class: 'card hero' },
    run.ok ? [
      ...runHero(run.value, events.ok ? events.value.items : []),
      events.ok ? null : h('p', { class: 'small muted' }, `Stage history unavailable (${show(events.err.code)}); showing the run's current stage only.`),
    ] : [h('h2', {}, 'Run'), errorPanel(run.err, 'Run')]);

  let findingCard;
  if (findings.ok) {
    const counts = countBy(findings.value, 'status', FINDING_GROUPS.map((g) => g[0]));
    findingCard = h('section', { class: 'card' }, h('h2', {}, 'Findings'),
      h('div', { class: 'kpi' }, String(counts.confirmed)), h('div', { class: 'kpiLabel' }, 'confirmed (verified evidence)'),
      h('ul', { class: 'small' }, FINDING_GROUPS.filter((g) => g[0] !== 'confirmed').map(([k, label]) => h('li', {}, `${label}: ${counts[k]}`))),
      h('a', { href: link('findings') }, 'Open findings'));
  } else {
    findingCard = h('section', { class: 'card' }, h('h2', {}, 'Findings'), h('div', { class: 'kpi' }, 'unknown'), errorPanel(findings.err, 'Findings'));
  }

  let invCard;
  if (inventory.ok) {
    const eps = inventory.value.endpoints;
    invCard = h('section', { class: 'card' }, h('h2', {}, 'API inventory'),
      h('div', { class: 'kpi' }, String(eps.length)), h('div', { class: 'kpiLabel' }, `endpoints in snapshot ${inventory.value.snapshot_ref}`),
      bars(countBy(eps, 'classification', ['active', 'zombie', 'shadow', 'unknown'])),
      h('a', { href: link('inventory') }, 'Open inventory'));
  } else {
    invCard = h('section', { class: 'card' }, h('h2', {}, 'API inventory'), h('div', { class: 'kpi' }, 'unknown'), errorPanel(inventory.err, 'Inventory'));
  }

  const costCard = h('section', { class: 'card' }, h('h2', {}, 'Cost'),
    usage.ok ? [
      h('div', { class: 'kpi' }, formatMinor(usage.value.actual_minor, usage.value.currency)),
      h('div', { class: 'kpiLabel' }, 'actual (ledger)'),
      kv([
        ['Reserved', formatMinor(usage.value.reserved_minor, usage.value.currency)],
        ['Uncertain', formatMinor(usage.value.uncertain_minor, usage.value.currency)],
        ['Source', sourceBadge(usage.value.measurement_source)],
      ]),
      h('p', { class: 'small muted' }, measurementNote(usage.value.measurement_source)),
    ] : [h('div', { class: 'kpi' }, 'unknown'), errorPanel(usage.err, 'Usage')]);

  const auditCard = h('section', { class: 'card' }, h('h2', {}, 'Warden audit'),
    audit.ok ? kv([
      ['Integrity', badge(audit.value.verification.integrity, statusClass(audit.value.verification.integrity))],
      ['Completeness', badge(audit.value.verification.completeness, statusClass(audit.value.verification.completeness))],
      ['Records', String(audit.value.verification.record_count)],
      ['Checked', formatTime(audit.value.verification.checked_at)],
    ]) : errorPanel(audit.err, 'Audit'));

  mount(root, ...header('Overview', `Run ${ctx.runId}. Each panel loads independently; a failed panel shows "unknown", never zero.`),
    runCard, h('div', { class: 'grid kpis' }, findingCard, invCard, costCard, auditCard));
}

// ---------------------------------------------------------- onboarding

function defaultExpiry() {
  const d = new Date(Date.now() + 24 * 3600 * 1000);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function field(id, label, input, hint) {
  input.setAttribute('id', id);
  return h('div', {}, h('label', { for: id }, label, hint ? h('div', { class: 'hint' }, hint) : null), input);
}

async function onboarding(root, ctx) {
  const hosted = state.meta?.synthetic_demo;
  const revisions = hosted ? (await get('/api/demo/workspace')).data.revisions : {};
  if (!isCurrent(ctx.token)) return;
  const labs = Array.from({ length: 9 }, (_, i) => 'lab-' + (i + 1));
  const available = labs.find(ref => !revisions[ref]);
  const t = {
    target: h('input', { value: 'lab-1', required: true, maxlength: 256 }),
    policy: h('input', { value: 'fixture-policy', required: true, maxlength: 256 }),
    revision: h('input', { value: 'r1', required: true, maxlength: 256 }),
    identities: h('input', { value: 'fixture-identity', maxlength: 2048 }),
    expires: h('input', { type: 'datetime-local', value: defaultExpiry(), required: true }),
    env: h('select', {}, h('option', { value: 'synthetic_lab' }, 'synthetic_lab'), h('option', { value: 'approved_staging' }, 'approved_staging')),
    authorized: h('input', { type: 'checkbox', id: 'authz' }),
  };
  const r = {
    target: h('input', { value: 'lab-1', required: true, maxlength: 256 }),
    revision: h('input', { value: 'r1', required: true, maxlength: 256 }),
    limits: h('input', { value: 'lab-limits', required: true, maxlength: 256 }),
    event: h('input', { placeholder: 'optional deploy event_id', maxlength: 256 }),
  };
  const runStatus = h('div', { 'aria-live': 'polite' });
  const targetStatus = h('div', { 'aria-live': 'polite' });
  if (hosted) {
    for (const input of [t.policy, t.revision, t.identities, t.env, r.event]) input.disabled = true;
    t.target.pattern = r.target.pattern = 'lab-[1-9]';
    r.revision.pattern = 'r[12]';
    t.target.value = r.target.value = available || labs[0];
    r.revision.value = revisions[r.target.value] || 'r1';
    r.target.addEventListener('input', () => { r.revision.value = revisions[r.target.value] || 'r1'; });
  }
  const targetBtn = h('button', { type: 'submit', class: 'primary' }, 'Register target metadata');
  function selectTarget(target, revision) {
    r.target.value = target;
    r.revision.value = revision;
    mount(runStatus);
  }
  const reuseBtn = h('button', { type: 'button', on: { click: () => {
    const target = t.target.value.trim();
    const revision = hosted ? revisions[target] : t.revision.value.trim();
    if (hosted && !revision) {
      mount(targetStatus, alertBox('info', 'Choose a registered lab or register this one first.'));
      return;
    }
    if (!target || !revision) {
      mount(targetStatus, alertBox('error', 'Enter a target ref and revision.'));
      return;
    }
    selectTarget(target, revision);
    mount(runStatus, alertBox('info', `Copied ${target} @ ${revision} to the run form.`,
      'No registration changes were sent. Controller checks the existing registration when you start a run.'));
    r.target.focus();
  } } }, 'Use existing target');
  const targetForm = h('form', {
    class: 'form',
    on: {
      submit: async (e) => {
        e.preventDefault();
        const expires = localToUtcIso(t.expires.value);
        if (!expires) { mount(targetStatus, alertBox('error', 'Invalid expiry', 'Choose a valid date and time.')); return; }
        const revision = t.revision.value.trim();
        const done = busy(targetBtn, 'Submitting…');
        reuseBtn.disabled = true;
        mount(targetStatus, h('p', { class: 'spinner' }, 'Waiting for controller…'));
        try {
          const res = await post('/api/v1/targets', {
            target_ref: t.target.value.trim(), policy_ref: t.policy.value.trim(), revision,
            identity_refs: parseRefList(t.identities.value), expires_at: expires, environment: t.env.value,
            authorized: t.authorized.checked,
          });
          if (hosted) revisions[res.data.target_ref] = revision;
          selectTarget(res.data.target_ref, revision);
          mount(targetStatus, alertBox('ok', `Controller recorded target ${res.data.target_ref} (${res.data.readiness}).`,
            'Registration stores metadata only. It does not grant scope: Warden independently reviews network scope, identities and capabilities.'));
        } catch (err) {
          if (handleAuthError(err)) return;
          mount(targetStatus, errorPanel(err, 'Target registration'));
        } finally { done(); reuseBtn.disabled = false; }
      },
    },
  },
  field('tTarget', 'Target ref', t.target), field('tRevision', hosted ? 'Registration revision' : 'Current revision', t.revision),
  h('div', { class: 'hint' }, hosted ? 'Use an existing lab to copy its current revision to the run form.'
    : 'Already registered? Copy the target and revision into the run form without changing the stored policy, identities or expiry.'),
  reuseBtn,
  field('tPolicy', 'Policy ref', t.policy), field('tIds', 'Identity refs', t.identities, 'Comma-separated references only — never credentials.'),
  field('tExpires', 'Authorization expires (your local time, sent as UTC)', t.expires), field('tEnv', 'Environment', t.env),
  h('label', { class: 'checkbox', for: 'authz' }, t.authorized,
    'This target is on the organizer-approved list. I understand registration alone does not authorize testing.'),
  targetBtn, targetStatus);

  const runBtn = h('button', { type: 'submit', class: 'primary' }, 'Start run');
  const runForm = h('form', {
    class: 'form',
    on: {
      submit: async (e) => {
        e.preventDefault();
        const done = busy(runBtn, 'Starting…');
        mount(runStatus, h('p', { class: 'spinner' }, 'Waiting for controller…'));
        try {
          const body = { target_ref: r.target.value.trim(), revision: r.revision.value.trim(), limits_ref: r.limits.value.trim() };
          if (r.event.value.trim()) body.event_id = r.event.value.trim();
          const res = await post('/api/v1/runs', body);
          await refreshSession();
          mount(runStatus, alertBox('ok', `Controller accepted run ${res.data.run_id} (status ${res.data.status}).`),
            h('a', { class: 'btn', href: link('scan', { run: res.data.run_id }) }, state.meta?.synthetic_demo ? 'Watch synthetic run' : 'Open live scan'));
        } catch (err) {
          if (handleAuthError(err)) return;
          mount(runStatus, errorPanel(err, 'Run start'));
        } finally { done(); }
      },
    },
  },
  field('rTarget', 'Target ref', r.target), field('rRevision', 'Revision', r.revision),
  field('rLimits', 'Limits ref', r.limits, 'Resolved by the controller; the product cannot raise limits.'),
  hosted ? null : field('rEvent', 'Deploy event ID', r.event, 'Deploy events come from the authenticated CI source, not from this UI.'),
  runBtn, runStatus);

  mount(root, ...header('Onboarding', 'Controller checks role and target scope for every change. Sign-in alone does not grant permission; reading a page never starts work.'),
    hosted ? alertBox('info', 'Synthetic labs only', available
      ? 'Register an unused lab from lab-1 through lab-9 at r1, then start the run. Approve it in Warden. Completion advances the lab to r2 for retesting.'
      : 'All nine labs are registered. Reuse an existing lab or restart the demo service for a fresh set. Export any reports before restarting.') : null,
    hosted && Object.keys(revisions).length ? h('p', { class: 'small' }, 'Registered labs · ',
      Object.entries(revisions).map(([ref, revision]) => ref + ' @ ' + revision).join(' · ')) : null,
    h('div', { class: 'grid2' },
      h('section', { class: 'card' }, h('h2', {}, '1. Reuse or register an approved target'), targetForm),
      h('section', { class: 'card' }, h('h2', {}, '2. Start a bounded run'), runForm)));
}

// ------------------------------------------------------------ live scan

async function scan(root, ctx) {
  if (!needRun(root, ctx, 'Live scan')) return;
  const id = enc(ctx.runId);
  const runBox = h('div', {});
  const pollBox = h('div', { 'aria-live': 'polite' });
  const list = h('ol', { class: 'timeline', 'aria-label': 'Run events' });
  mount(root, ...header('Live scan', `Persisted, ordered RunEvents for ${ctx.runId}. Polling is bounded and backs off on failure; there are no client-side timers pretending progress.`),
    h('section', { class: 'card hero' }, runBox,
      h('div', { class: 'row heroActions' }, h('a', { class: 'btn', href: link('warden') }, 'Warden console (approvals / halt)'),
        h('a', { class: 'btn', href: link('findings') }, 'Findings'))),
    pollBox, h('section', { class: 'card' }, h('h2', {}, 'Events'), list));

  let events = [];
  let failures = 0;
  let polls = 0;

  function renderEvents() {
    mount(list, events.length ? events.map((e) => h('li', {},
      h('span', { class: 'seq' }, `#${e.seq}`),
      h('span', { class: 'small' }, formatTime(e.occurred_at)),
      h('div', {},
        h('div', { class: 'row' }, h('strong', {}, e.stage), badge(e.status, statusClass(e.status)), sourceBadge(e.source),
          h('span', { class: 'mono' }, e.reason_code)),
        h('div', {}, e.summary),
        e.evidence_refs.length ? h('div', { class: 'small' }, 'Evidence refs: ', refList(e.evidence_refs)) : null)))
      : h('li', {}, h('span', {}), h('span', {}), h('span', { class: 'muted' }, 'No events recorded yet.')));
  }

  function renderRun(run) {
    mount(runBox, ...runHero(run, events));
  }

  async function fetchEvents() {
    let after = events.length ? events[events.length - 1].seq : 0;
    for (let i = 0; i < 10; i += 1) {
      const page = (await get(`/api/v1/runs/${id}/events?after_seq=${after}`)).data;
      const merged = mergeEvents(events, page.items);
      if (merged.gap) { events = []; return 'gap'; }
      events = merged.events;
      after = merged.lastSeq;
      if (!page.next_cursor || !page.items.length) break;
    }
    return 'ok';
  }

  function resumeButton(label) {
    return h('button', { type: 'button', on: { click: () => { failures = 0; polls = 0; tick(); } } }, label);
  }

  async function tick() {
    if (!isCurrent(ctx.token)) return;
    polls += 1;
    try {
      const run = (await get(`/api/v1/runs/${id}`)).data;
      const outcome = await fetchEvents();
      if (!isCurrent(ctx.token)) return;
      failures = 0;
      renderRun(run);
      renderEvents();
      if (outcome === 'gap') {
        mount(pollBox, alertBox('warn', 'Event sequence gap detected', 'Refetching the full ordered stream.'));
        setTimeout(tick, 0);
        return;
      }
      if (isTerminal(run.status)) {
        mount(pollBox, alertBox(run.status === 'completed' ? 'ok' : 'warn', `Run is ${run.status}; polling stopped.`,
          run.status === 'uncertain' ? 'In-flight work may not have been confirmed as stopped.' : ''));
        return;
      }
      if (polls >= MAX_POLLS) {
        mount(pollBox, alertBox('info', 'Polling paused', `Stopped after ${MAX_POLLS} polls to stay bounded.`), resumeButton('Resume polling'));
        return;
      }
      mount(pollBox, h('p', { class: 'small muted' }, `Polling every ${nextDelay(0) / 1000}s · last update ${formatTime(new Date().toISOString())}`));
      setTimeout(tick, nextDelay(0));
    } catch (err) {
      if (!isCurrent(ctx.token) || handleAuthError(err)) return;
      failures += 1;
      if (failures >= MAX_POLL_FAILURES) {
        mount(pollBox, errorPanel(err, 'Run events'), resumeButton('Retry'));
        return;
      }
      const delay = nextDelay(failures);
      mount(pollBox, errorPanel(err, `Run events (attempt ${failures}, retrying in ${delay / 1000}s)`));
      setTimeout(tick, delay);
    }
  }
  renderEvents();
  await tick();
}

// ------------------------------------------------------- deployment intel

async function deployments(root, ctx) {
  if (!needRun(root, ctx, 'Deployment intelligence')) return;
  const id = enc(ctx.runId);
  const [run, events] = await Promise.all([
    load(async () => (await get(`/api/v1/runs/${id}`)).data),
    load(async () => (await get(`/api/v1/runs/${id}/events?after_seq=0`)).data),
  ]);
  if (!isCurrent(ctx.token)) return;
  if (!run.ok) { mount(root, ...header('Deployment intelligence'), errorPanel(run.err, 'Run revision')); return; }
  if (!events.ok) { mount(root, ...header('Deployment intelligence'), errorPanel(events.err, 'Deployment events')); return; }
  const items = Array.isArray(events.value.items) ? events.value.items : [];
  let selected = items.length - 1;
  const detail = h('section', { class: 'card deployInspector', 'aria-live': 'polite' });
  const rows = items.map((event, index) => [
    h('button', { type: 'button', class: 'textButton', 'aria-label': `Inspect event ${event.seq}: ${event.stage}`, on: { click: () => { selected = index; renderDetail(); } } }, `#${event.seq} ${event.stage}`),
    formatTime(event.occurred_at), badge(event.status, statusClass(event.status)), event.summary,
  ]);
  function renderDetail() {
    const event = items[selected];
    mount(detail, h('h2', {}, event ? `Recorded event #${event.seq}` : 'No deployment event selected'),
      event ? kv([
        ['Stage', event.stage], ['Status', badge(event.status, statusClass(event.status))], ['Recorded at', formatTime(event.occurred_at)],
        ['Source', sourceBadge(event.source)], ['Reason code', h('span', { class: 'mono' }, event.reason_code)],
        ['Evidence references', refList(event.evidence_refs)], ['Recorded summary', event.summary],
      ]) : h('p', { class: 'muted' }, 'No Controller events are available for this run.'));
  }
  renderDetail();
  mount(root, ...header('Deployment intelligence', 'Revision context and recorded events from the selected Controller run. The Product does not infer changed endpoints or historical snapshots.'),
    h('div', { class: 'deploymentPair' },
      h('section', { class: 'card revisionCard' }, h('span', { class: 'eyebrow' }, 'CURRENT RUN REVISION'), h('strong', { class: 'revisionValue mono' }, run.value.revision),
        kv([['Run', h('span', { class: 'mono' }, run.value.run_id)], ['Target', run.value.target_ref], ['Run status', badge(run.value.status, statusClass(run.value.status))], ['Started', formatTime(run.value.started_at)]])),
      h('section', { class: 'card unavailableCard' }, h('span', { class: 'eyebrow' }, 'REVISION COMPARISON'), h('h2', {}, 'Historical snapshot unavailable'),
        h('p', {}, 'Controller V1 returns the selected run revision and its recorded events. It does not expose a prior deployment snapshot or changed-endpoint diff through this Product API, so no comparison is inferred.'))),
    h('section', { class: 'card' }, h('h2', {}, `Recorded run events (${items.length} returned)`),
      items.length ? table(['Event', 'Recorded time', 'Status', 'Recorded summary'], rows, 'Deployment and run event history') : h('p', { class: 'muted' }, 'No events are recorded for this run yet.')),
    detail,
    h('a', { class: 'btn', href: link('replay', { run: ctx.runId }) }, 'Open mission replay'));
}

// ------------------------------------------------------------- mission replay

async function replay(root, ctx) {
  if (!needRun(root, ctx, 'Mission replay')) return;
  const id = enc(ctx.runId);
  const [run, page] = await Promise.all([
    load(async () => (await get(`/api/v1/runs/${id}`)).data),
    load(async () => (await get(`/api/v1/runs/${id}/events?after_seq=0`)).data),
  ]);
  if (!isCurrent(ctx.token)) return;
  if (!run.ok) { mount(root, ...header('Mission replay'), errorPanel(run.err, 'Run')); return; }
  if (!page.ok) { mount(root, ...header('Mission replay'), errorPanel(page.err, 'Recorded events')); return; }
  const events = Array.isArray(page.value.items) ? page.value.items : [];
  const slider = h('input', { type: 'range', min: 0, max: Math.max(0, events.length - 1), step: 1, value: 0, disabled: !events.length, 'aria-label': 'Select recorded event' });
  const speed = h('select', { 'aria-label': 'Replay speed' }, [['0.5', '0.5×'], ['1', '1×'], ['2', '2×']].map(([value, label]) => h('option', { value }, label)));
  const counter = h('span', { class: 'mono replayCounter', 'aria-live': 'polite' });
  const stage = h('section', { class: 'card replayEvent', 'aria-live': 'polite' });
  const play = h('button', { type: 'button', class: 'primary', disabled: events.length < 2 }, 'Play replay');
  const previous = h('button', { type: 'button', disabled: events.length < 2 }, 'Previous event');
  const next = h('button', { type: 'button', disabled: events.length < 2 }, 'Next event');
  let index = 0;
  let timer = null;
  const stop = () => { if (timer !== null) window.clearInterval(timer); timer = null; play.textContent = 'Play replay'; play.setAttribute('aria-pressed', 'false'); };
  function paint() {
    index = Math.max(0, Math.min(events.length - 1, Number(slider.value) || 0));
    slider.value = String(index);
    const event = events[index];
    counter.textContent = events.length ? `${index + 1} / ${events.length} recorded events` : 'No recorded events';
    mount(stage, event ? h('div', { class: 'replayEventHead' }, h('span', { class: 'eyebrow' }, `RECORDED EVENT #${event.seq}`), badge(event.status, statusClass(event.status)), sourceBadge(event.source),
      h('h2', {}, event.stage), h('p', { class: 'replaySummary' }, event.summary),
      kv([['Run', h('span', { class: 'mono' }, event.run_id)], ['Recorded time', formatTime(event.occurred_at)], ['Reason code', h('span', { class: 'mono' }, event.reason_code)], ['Evidence references', refList(event.evidence_refs)]]))
      : h('div', {}, h('h2', {}, 'No replay events'), h('p', { class: 'muted' }, 'The Controller has not recorded events for this run. Nothing is simulated.')));
    previous.disabled = !events.length || index <= 0;
    next.disabled = !events.length || index >= events.length - 1;
    if (index >= events.length - 1) stop();
  }
  slider.addEventListener('input', paint);
  previous.addEventListener('click', () => { slider.value = String(Math.max(0, index - 1)); paint(); });
  next.addEventListener('click', () => { slider.value = String(Math.min(events.length - 1, index + 1)); paint(); });
  play.addEventListener('click', () => {
    if (timer !== null) { stop(); return; }
    if (index >= events.length - 1) { slider.value = '0'; paint(); }
    play.textContent = 'Pause replay'; play.setAttribute('aria-pressed', 'true');
    timer = window.setInterval(() => { slider.value = String(Math.min(events.length - 1, index + 1)); paint(); }, 1200 / Number(speed.value));
  });
  speed.addEventListener('change', () => { if (timer !== null) { stop(); play.click(); } });
  window.addEventListener('hashchange', stop, { once: true });
  paint();
  const sourceLabel = state.meta?.product_mode === 'standalone' ? 'RECORDED SYNTHETIC REPLAY' : 'RECORDED RUN REPLAY';
  mount(root, ...header('Mission replay', 'Step through persisted Controller events. Playback changes only the local view; it cannot start a run, change records, or consume a budget.'),
    alertBox('info', sourceLabel, 'Timestamps, event names, statuses, summaries and references are shown exactly as returned. Missing events are not filled in.'),
    h('section', { class: 'card replayControls' }, h('div', { class: 'row' }, play, previous, next, speed, counter), slider), stage,
    h('a', { class: 'btn', href: link('scan', { run: ctx.runId }) }, 'Return to live run view'));
}

// ---------------------------------------------------------------- graph

export function graphSvg(snapshot, onSelect) {
  const kinds = [...new Set(snapshot.nodes.map((n) => n.kind))];
  const colW = 210;
  const rowH = 46;
  const pos = new Map();
  let maxRows = 1;
  kinds.forEach((kind, ci) => {
    const nodes = snapshot.nodes.filter((n) => n.kind === kind);
    maxRows = Math.max(maxRows, nodes.length);
    nodes.forEach((n, ri) => pos.set(n.id, { x: 20 + ci * colW, y: 40 + ri * rowH }));
  });
  const width = Math.max(400, 40 + kinds.length * colW);
  const height = 60 + maxRows * rowH;
  const lines = snapshot.edges.filter((e) => pos.has(e.source_ref) && pos.has(e.target_ref)).map((e) => {
    const a = pos.get(e.source_ref);
    const b = pos.get(e.target_ref);
    const cls = edgeEvidence(e) === 'observed' ? 'observed' : 'inferred';
    return svg('line', { class: cls, x1: a.x + 90, y1: a.y + 14, x2: b.x + 90, y2: b.y + 14 },
      svg('title', {}, `${e.source_ref} —${e.relation}→ ${e.target_ref} (${edgeEvidence(e)})`));
  });
  const heads = kinds.map((k, ci) => svg('text', { class: 'kind', x: 20 + ci * colW, y: 22 }, k.toUpperCase()));
  const boxes = snapshot.nodes.filter((n) => pos.has(n.id)).map((n) => {
    const p = pos.get(n.id);
    const label = n.id.length > 26 ? `${n.id.slice(0, 25)}…` : n.id;
    const node = svg('g', { role: 'button', tabindex: '0', 'aria-label': `Inspect ${n.id}` }, svg('title', {}, `${n.id} (${n.kind}, confidence ${formatConfidence(n.confidence)})`),
      svg('rect', { x: p.x, y: p.y, width: 180, height: 28, rx: 6 }),
      svg('text', { x: p.x + 8, y: p.y + 18 }, label));
    node.addEventListener('click', () => onSelect(n));
    node.addEventListener('keydown', event => {
      if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onSelect(n); }
    });
    return node;
  });
  return svg('svg', { class: 'graph', viewBox: `0 0 ${width} ${height}`, role: 'img', 'aria-label': `Application graph with ${snapshot.nodes.length} nodes and ${snapshot.edges.length} edges` },
    ...lines, ...heads, ...boxes);
}

async function graph(root, ctx) {
  if (!needRun(root, ctx, 'Application graph')) return;
  const res = await load(async () => (await get(`/api/v1/runs/${enc(ctx.runId)}/inventory`)).data);
  if (!isCurrent(ctx.token)) return;
  if (!res.ok) { mount(root, ...header('Application graph'), errorPanel(res.err, 'Graph snapshot')); return; }
  const s = res.value;
  const kinds = ['all', ...new Set(s.nodes.map(n => n.kind))];
  let currentKind = 'all';
  let search = '';
  let zoom = 1;
  const graphBox = h('div', { class: 'graphView' });
  const inspector = h('div', { class: 'graphNodeInspector', role: 'status' }, 'Select a node to inspect its recorded metadata.');
  const count = h('span', { class: 'small muted' });
  const searchField = h('input', { type: 'search', placeholder: 'Search node IDs', 'aria-label': 'Search graph nodes',
    on: { input: e => { search = e.target.value.toLowerCase(); renderGraph(); } } });
  const kindField = h('select', { 'aria-label': 'Filter graph node type',
    on: { change: e => { currentKind = e.target.value; renderGraph(); } } },
  kinds.map(value => h('option', { value }, value === 'all' ? 'All node types' : value)));
  function renderGraph() {
    const nodes = s.nodes.filter(n => (currentKind === 'all' || n.kind === currentKind) && n.id.toLowerCase().includes(search));
    const ids = new Set(nodes.map(n => n.id));
    const filtered = { ...s, nodes, edges: s.edges.filter(e => ids.has(e.source_ref) && ids.has(e.target_ref)) };
    const graphic = graphSvg(filtered, n => {
      mount(inspector, kv([
        ['Node ID', h('span', { class: 'mono' }, n.id)], ['Kind', n.kind],
        ['Confidence', formatConfidence(n.confidence)], ['Evidence refs', refList(n.evidence_refs)],
      ]));
    });
    graphic.style.width = `${Math.round(zoom * 100)}%`;
    count.textContent = `${nodes.length} nodes · ${filtered.edges.length} displayed edges`;
    mount(graphBox, nodes.length ? graphic : h('p', { class: 'muted' }, 'No matching nodes.'));
  }
  renderGraph();
  mount(root, ...header('Application graph', 'Nodes and edges exactly as returned in the Discovery snapshot (via Controller). Solid edges carry evidence and confidence; dashed edges are inferred or of unknown confidence.'),
    h('section', { class: 'card' }, kv([
      ['Snapshot', h('span', { class: 'mono' }, s.snapshot_ref)], ['Revision', s.revision], ['Created', formatTime(s.created_at)],
      ['Nodes / edges', `${s.nodes.length} / ${s.edges.length}`], ['Observations', String(s.observation_refs.length)],
      ['Capabilities', refList(s.capability_refs)],
    ])),
    h('section', { class: 'card' },
      h('div', { class: 'filterRow' }, searchField, kindField,
        h('button', { type: 'button', on: { click: () => { zoom = Math.max(.75, zoom - .25); renderGraph(); } } }, '− Zoom'),
        h('button', { type: 'button', on: { click: () => { zoom = Math.min(2, zoom + .25); renderGraph(); } } }, '+ Zoom'),
        h('button', { type: 'button', on: { click: () => { zoom = 1; renderGraph(); } } }, 'Fit view')),
      count, graphBox, inspector),
    h('section', { class: 'card' }, h('h2', {}, 'Edges'), table(['Source', 'Relation', 'Target', 'Evidence class', 'Confidence', 'Evidence refs'],
      s.edges.map((e) => [h('span', { class: 'mono' }, e.source_ref), e.relation, h('span', { class: 'mono' }, e.target_ref), edgeEvidence(e), formatConfidence(e.confidence), refList(e.evidence_refs)]), 'Edges')),
    h('section', { class: 'card' }, h('h2', {}, 'Nodes'), table(['ID', 'Kind', 'Confidence', 'Evidence refs'],
      s.nodes.map((n) => [h('span', { class: 'mono' }, n.id), n.kind, formatConfidence(n.confidence), refList(n.evidence_refs)]), 'Nodes')));
}

// ------------------------------------------------------------ inventory

async function inventory(root, ctx) {
  if (!needRun(root, ctx, 'API inventory')) return;
  const res = await load(async () => (await get(`/api/v1/runs/${enc(ctx.runId)}/inventory`)).data);
  if (!isCurrent(ctx.token)) return;
  if (!res.ok) { mount(root, ...header('API inventory'), errorPanel(res.err, 'Inventory')); return; }
  const eps = res.value.endpoints;
  const filters = ['all', 'active', 'zombie', 'shadow', 'unknown'];
  let current = 'all';
  let method = 'all';
  let source = 'all';
  let search = '';
  const methods = ['all', ...new Set(eps.map(e => e.method))];
  const sources = ['all', ...new Set(eps.flatMap(e => e.sources))];
  const tableBox = h('div', {});
  const tabs = h('div', { class: 'tabs', role: 'group', 'aria-label': 'Filter by classification' });
  const queryField = h('input', { type: 'search', placeholder: 'Search endpoint paths', 'aria-label': 'Search endpoint paths',
    on: { input: e => { search = e.target.value.toLowerCase(); renderTable(); } } });
  const methodField = h('select', { 'aria-label': 'Filter by HTTP method',
    on: { change: e => { method = e.target.value; renderTable(); } } },
  methods.map(value => h('option', { value }, value === 'all' ? 'All methods' : value)));
  const sourceField = h('select', { 'aria-label': 'Filter by discovery source',
    on: { change: e => { source = e.target.value; renderTable(); } } },
  sources.map(value => h('option', { value }, value === 'all' ? 'All sources' : value)));
  function renderTable() {
    mount(tabs, filters.map((f) => h('button', {
      type: 'button', 'aria-pressed': String(f === current),
      on: { click: () => { current = f; renderTable(); } },
    }, `${f} (${f === 'all' ? eps.length : eps.filter((e) => e.classification === f).length})`)));
    const rows = eps.filter(e =>
      (current === 'all' || e.classification === current)
      && (method === 'all' || e.method === method)
      && (source === 'all' || e.sources.includes(source))
      && e.route_template.toLowerCase().includes(search)).map((e) => {
      const f = inventoryFields(e);
      return [h('span', { class: 'mono' }, e.method), h('span', { class: 'mono' }, e.route_template),
        badge(e.classification, e.classification === 'active' ? 'b-ok' : e.classification === 'unknown' ? 'b-muted' : 'b-high'),
        f.lastTraffic, f.unauthReachable, f.dataExposure, f.versionWeakness, f.owner, f.recommendation,
        `${e.sources.join(', ') || 'unknown'} · window ${e.traffic_window_days === null ? 'unknown' : `${e.traffic_window_days}d`}`,
        refList(e.evidence_refs)];
    });
    mount(tableBox, table(['Method', 'Route template', 'Class', 'Last traffic', 'Reachable without auth', 'Data exposure', 'Weakness vs current version', 'Owner', 'Recommendation', 'Sources', 'Evidence'], rows, 'Endpoint inventory'));
  }
  renderTable();
  const meta = state.meta;
  mount(root, ...header('API inventory', 'Inventory from the Discovery snapshot. The six requested zombie/shadow fields are shown for every endpoint; missing evidence stays "unknown" or "not assessed".'),
    h('div', { class: 'grid' },
      h('section', { class: 'card' }, h('h3', {}, 'Classification'), bars(countBy(eps, 'classification', ['active', 'zombie', 'shadow', 'unknown']))),
      h('section', { class: 'card' }, h('h3', {}, 'Auth exposure'), bars(countBy(eps, 'auth_exposure', ['required', 'not_required', 'unknown'])))),
    meta ? alertBox('info', 'Inferred OpenAPI export: unsupported via Controller V1', meta.unsupported.inferred_openapi) : null,
    h('section', { class: 'card' }, h('div', { class: 'filterRow' }, queryField, methodField, sourceField), tabs, tableBox));
}

// ------------------------------------------------------------- findings

function findingCard(f, runId) {
  return h('article', { class: `card findingCard s-${f.status}` },
    h('h3', {}, f.title),
    h('div', { class: 'row' }, badge(f.status, statusClass(f.status)), badge(`severity: ${f.severity}`, severityClass(f.severity)),
      h('span', { class: 'small muted' }, `confidence ${formatConfidence(f.confidence)}`)),
    kv([['Invariant', h('span', { class: 'mono' }, f.invariant_ref)], ['Owner', f.owner_ref || 'unknown (not inferred)'],
      ['Revision', f.revision], ['Updated', formatTime(f.updated_at)]]),
    h('a', { href: link('finding', { run: runId, id: f.finding_id }) }, 'Details, ticket and retest'));
}

async function findings(root, ctx) {
  if (!needRun(root, ctx, 'Findings')) return;
  const res = await load(() => allFindings(ctx.runId));
  if (!isCurrent(ctx.token)) return;
  if (!res.ok) { mount(root, ...header('Findings'), errorPanel(res.err, 'Findings')); return; }
  const items = res.value;
  let current = 'all';
  let severity = 'all';
  let search = '';
  const severities = ['all', ...new Set(items.map(f => f.severity))];
  const queryField = h('input', { type: 'search', placeholder: 'Search findings', 'aria-label': 'Search findings',
    on: { input: e => { search = e.target.value.toLowerCase(); renderList(); } } });
  const severityField = h('select', { 'aria-label': 'Filter by severity',
    on: { change: e => { severity = e.target.value; renderList(); } } },
  severities.map(value => h('option', { value }, value === 'all' ? 'All severities' : value)));
  const tabs = h('div', { class: 'tabs', role: 'group', 'aria-label': 'Filter by status' });
  const listBox = h('div', { class: 'findingList' });
  const desc = h('p', { class: 'small muted' });
  function renderList() {
    mount(tabs, [['all', 'All', 'Every status returned by the controller.'], ...FINDING_GROUPS].map(([k, label]) => h('button', {
      type: 'button', 'aria-pressed': String(k === current),
      on: { click: () => { current = k; renderList(); } },
    }, `${label} (${k === 'all' ? items.length : items.filter((f) => f.status === k).length})`)));
    const group = FINDING_GROUPS.find((g) => g[0] === current);
    desc.textContent = group ? group[2] : 'Only "confirmed" entries are verified findings.';
    const shown = items.filter(f => (current === 'all' || f.status === current)
      && (severity === 'all' || f.severity === severity)
      && (f.title.toLowerCase().includes(search) || f.finding_id.toLowerCase().includes(search)));
    mount(listBox, shown.length ? shown.map((f) => findingCard(f, ctx.runId)) : h('p', { class: 'muted' }, 'No findings in this group.'));
  }
  renderList();
  mount(root, ...header('Findings', 'Status comes from Verification via the Controller. Candidate and inconclusive results are never presented as vulnerabilities.'),
    h('div', { class: 'filterRow' }, queryField, severityField), tabs, desc, listBox);
}

async function finding(root, ctx) {
  const fid = ctx.params.get('id');
  if (!isSafeId(fid)) { mount(root, ...header('Finding'), alertBox('error', 'Invalid finding ID', '')); return; }
  const res = await load(async () => (await get(`/api/v1/findings/${enc(fid)}`)).data);
  if (!isCurrent(ctx.token)) return;
  if (!res.ok) { mount(root, ...header('Finding'), errorPanel(res.err, 'Finding')); return; }
  const f = res.value;
  const meta = state.meta;
  mount(root, ...header('Finding detail'),
    f.status !== 'confirmed' ? alertBox('warn', `Status "${f.status}": this is not a confirmed vulnerability.`,
      f.status === 'resolved' ? 'Resolved means fixed for the tested revision only.' : 'Do not escalate without verified evidence.') : null,
    h('article', { class: `card findingCard s-${f.status}` }, h('h2', {}, f.title),
      kv([
        ['Finding ID', h('span', { class: 'mono' }, f.finding_id)], ['Fingerprint', h('span', { class: 'mono' }, f.fingerprint)],
        ['Status', badge(f.status, statusClass(f.status))],
        ['Severity', h('span', {}, badge(f.severity, severityClass(f.severity)), ' as reported by Verification; "unknown" = not assessed')],
        ['Confidence', formatConfidence(f.confidence)], ['Invariant', h('span', { class: 'mono' }, f.invariant_ref)],
        ['Target / revision', `${f.target_ref} @ ${f.revision}`], ['Owner', f.owner_ref || 'unknown (not inferred)'],
        ['Evidence refs', refList(f.evidence_refs)], ['Business impact', f.business_impact],
        ['Suggested fix', h('span', {}, f.suggested_fix, h('div', { class: 'hint' }, 'Suggestion for human review; never applied automatically.'))],
        ['Updated', formatTime(f.updated_at)],
      ])),
    meta ? alertBox('info', 'Evidence body unavailable. Reference recorded.', meta.unsupported.evidence_content) : null,
    h('div', { class: 'row' },
      h('a', { class: 'btn', href: `/api/v1/findings/${enc(f.finding_id)}/ticket.md`, download: `kestrel-ticket-${f.finding_id}.md` }, 'Download ticket (Markdown)'),
      h('a', { class: 'btn', href: link('retest', { finding: f.finding_id }) }, 'Request retest'),
      h('a', { class: 'btn', href: link('findings') }, 'Back to findings')));
}

// --------------------------------------------------------------- retest

async function retest(root, ctx) {
  const fidInput = h('input', { value: ctx.params.get('finding') || '', required: true, maxlength: 256, spellcheck: 'false' });
  const revision = h('input', { required: true, maxlength: 256, placeholder: 'new revision after the fix deploy' });
  if (state.meta?.synthetic_demo) {
    revision.value = 'r2';
    revision.readOnly = true;
  }
  const limits = h('input', { value: 'lab-limits', required: true, maxlength: 256 });
  const status = h('div', { 'aria-live': 'polite' });
  const btn = h('button', { type: 'submit', class: 'primary' }, 'Request retest');
  const form = h('form', {
    class: 'form',
    on: {
      submit: async (e) => {
        e.preventDefault();
        const fid = fidInput.value.trim();
        if (!isSafeId(fid)) { mount(status, alertBox('error', 'Invalid finding ID', '')); return; }
        const done = busy(btn, 'Requesting…');
        mount(status, h('p', { class: 'spinner' }, 'Waiting for controller…'));
        try {
          const res = await post(`/api/v1/findings/${enc(fid)}/retest`, { revision: revision.value.trim(), limits_ref: limits.value.trim() });
          await refreshSession();
          mount(status, alertBox('ok', `Controller accepted retest run ${res.data.run_id} (status ${res.data.status}).`,
            'Completion alone does not establish a fix. Check the retest report for an explicit outcome.'),
          h('a', { class: 'btn', href: link('scan', { run: res.data.run_id }) }, 'Watch retest run'));
        } catch (err) {
          if (handleAuthError(err)) return;
          mount(status, errorPanel(err, 'Retest request'));
        } finally { done(); }
      },
    },
  },
  field('rtFinding', 'Finding ID', fidInput), field('rtRevision', 'New revision', revision, state.meta?.synthetic_demo
    ? 'Use a finding from a completed r1 run.'
    : 'Must differ from the finding\'s revision and match the target\'s current revision (set by an authenticated deploy event).'),
  field('rtLimits', 'Limits ref', limits), btn, status);
  const meta = state.meta;
  mount(root, ...header('Retest', 'An explicit, authorized request for a fresh policy-checked evaluation against a new revision.'),
    meta?.synthetic_demo
      ? alertBox('info', 'Simulated deployment', 'Completing an r1 run automatically advances its lab to r2. The retest report shows a scripted result.')
      : alertBox('info', 'A separate deployment is required', 'A deployer must first register the new revision outside this console. A fixed result applies only to the tested revision.'),
    meta ? alertBox('info', 'Retest result records', meta.unsupported.retest_results) : null,
    h('section', { class: 'card' }, form));
}

// --------------------------------------------------------------- warden

async function warden(root, ctx) {
  if (!needRun(root, ctx, 'Warden console')) return;
  const id = enc(ctx.runId);
  const haltBox = h('section', { class: 'card' });
  const approvalsBox = h('div', {});
  const refreshBtn = h('button', { type: 'button', on: { click: () => refresh() } }, 'Refresh approvals and audit');
  const runStatus = h('div', { class: 'small muted', 'aria-live': 'polite' });
  const decisionResult = h('div', { 'aria-live': 'polite' });
  const auditBox = h('section', { class: 'card' });
  const controller = state.meta?.controller;
  const health = controller?.health;
  const readiness = h('section', { class: 'card wardenReadiness' },
    h('div', { class: 'wardenReadinessIcon', 'aria-hidden': 'true' }, '⬡'),
    h('div', {}, h('p', { class: 'eyebrow' }, 'INDEPENDENT SAFETY BOUNDARY'),
      h('h2', {}, 'Execution readiness'),
      alertBox(health?.ready ? 'info' : 'warn',
        health?.ready ? 'Controller health is ready' : 'Controller execution readiness is unavailable or blocked',
        'Controller health does not establish independent Warden acceptance or authorize active testing.'),
      kv([['Controller mode', show(health?.mode)], ['Controller revision', show(health?.revision)],
        ['Warden acceptance', 'Not exposed by Controller V1'], ['Target scope and policy', 'Evaluated server-side for each operation']])));
  mount(root, ...header('Warden Decision Explorer', 'Recorded approvals, audit integrity, readiness context and emergency halt — all mediated by the Controller. The product never calls Warden directly and cannot override a Warden denial.'),
    readiness, haltBox,
    h('section', { class: 'card' }, h('div', { class: 'row' }, h('h2', {}, 'Approvals'), refreshBtn),
      runStatus, decisionResult, approvalsBox),
    auditBox);

  // ---- halt
  const reason = h('input', { id: 'haltReason', value: 'operator_emergency_stop', maxlength: 128, required: true });
  const ack = h('input', { type: 'checkbox', id: 'haltAck' });
  const haltBtn = h('button', { type: 'button', class: 'danger', disabled: true }, 'Request halt');
  const haltWhy = h('div', { class: 'disabledReason' }, 'Confirm the acknowledgement to enable halt.');
  const haltResult = h('div', { 'aria-live': 'assertive' });
  ack.addEventListener('change', () => {
    haltBtn.disabled = !ack.checked;
    haltWhy.textContent = ack.checked ? '' : 'Confirm the acknowledgement to enable halt.';
  });
  haltBtn.addEventListener('click', async () => {
    const done = busy(haltBtn, 'Requesting halt…');
    mount(haltResult, h('p', { class: 'spinner' }, 'Halt request sent; waiting for controller response…'));
    try {
      const res = await post(`/api/v1/runs/${id}/halt`, { reason_code: reason.value.trim() });
      const d = describeHalt(res.data);
      mount(haltResult, alertBox(d.tone, d.text, d.note), kv([
        ['Status', badge(res.data.status, statusClass(res.data.status))], ['Halt ref', h('span', { class: 'mono' }, res.data.halt_ref)],
        ['In-flight count', d.inFlight],
      ]));
      refresh();
    } catch (err) {
      if (handleAuthError(err)) return;
      mount(haltResult, errorPanel(err, 'Halt'), alertBox('warn', 'Halt state unknown', 'Do not assume the run stopped. Check run status and Warden audit.'));
    } finally { done(); haltBtn.disabled = !ack.checked; }
  });
  mount(haltBox, h('h2', {}, 'Emergency halt'),
    h('div', { class: 'form' }, field('haltReasonF', 'Reason code', reason),
      h('label', { class: 'checkbox', for: 'haltAck' }, ack, 'I understand a halt blocks future dispatch only and cannot reverse effects already completed.'),
      h('div', {}, haltBtn, haltWhy), haltResult));

  // Refresh both panels on entry, a decision, a manual refresh and status changes.
  // Poll only the run between changes so a reviewer can edit a pending decision.
  let generation = 0;
  const active = (version) => isCurrent(ctx.token) && version === generation;
  async function refresh(version = ++generation, polls = 0, previous = null) {
    if (!active(version)) return;
    if (!polls) {
      refreshBtn.disabled = true;
      runStatus.textContent = 'Refreshing approvals and audit…';
    }
    const run = await load(async () => (await get(`/api/v1/runs/${id}`)).data);
    if (!active(version)) return;
    const status = run.ok ? run.value.status : null;
    if (!polls || (status && status !== previous)) {
      await Promise.all([renderApprovals(version), renderAudit(false, version)]);
      if (!active(version)) return;
      refreshBtn.disabled = false;
    }
    if (!run.ok) {
      mount(runStatus, errorPanel(run.err, 'Run status'));
      return;
    }
    runStatus.textContent = `Run status: ${status}`;
    if (isTerminal(status)) return;
    if (polls + 1 >= MAX_POLLS) {
      runStatus.textContent += ' · Automatic refresh paused. Refresh to resume.';
      return;
    }
    setTimeout(() => refresh(version, polls + 1, status), nextDelay(0));
  }

  // ---- approvals
  async function renderApprovals(version) {
    mount(approvalsBox, h('p', { class: 'spinner' }, 'Loading approvals…'));
    const res = await load(async () => (await get(`/api/v1/runs/${id}/approvals`)).data);
    if (!active(version)) return;
    if (!res.ok) { mount(approvalsBox, errorPanel(res.err, 'Approvals')); return; }
    const items = res.value.items;
    mount(approvalsBox,
      h('p', { class: 'small muted' }, 'Your reviewer identity is taken from your controller sign-in; it cannot be chosen here. Approval cannot authorize prohibited work.'),
      items.length ? items.map((a) => approvalCard(a)) : h('p', { class: 'muted' }, 'No approvals pending or recorded for this run.'));
  }
  function approvalCard(a) {
    const st = approvalState(a);
    const reasonInput = h('input', { value: 'reviewed_plan_digest', maxlength: 128, 'aria-label': `Reason code for ${a.approval_id}` });
    const decide = (decision) => async (ev) => {
      const done = busy(ev.target, decision === 'approve' ? 'Approving…' : 'Denying…');
      const other = decision === 'approve' ? deny : approve;
      other.disabled = true;
      mount(decisionResult, h('p', { class: 'spinner' }, 'Waiting for Warden decision via controller…'));
      try {
        const res = await post(`/api/v1/approvals/${enc(a.approval_id)}/decision`, { decision, plan_digest: a.plan_digest, reason_code: reasonInput.value.trim() });
        if (!isCurrent(ctx.token)) return;
        mount(decisionResult, alertBox('ok', `Warden recorded "${res.data.decision}" by reviewer ${res.data.reviewer_ref}.`, `Plan digest ${res.data.plan_digest}`));
        refresh();
      } catch (err) {
        if (!isCurrent(ctx.token) || handleAuthError(err)) return;
        mount(decisionResult, errorPanel(err, 'Decision'));
        other.disabled = false;
        done();
      }
    };
    const approve = h('button', { type: 'button', class: 'primary', disabled: !st.actionable, on: { click: decide('approve') } }, 'Approve this digest');
    const deny = h('button', { type: 'button', disabled: !st.actionable, on: { click: decide('deny') } }, 'Deny');
    return h('article', { class: 'card' },
      kv([
        ['Approval', h('span', { class: 'mono' }, a.approval_id)], ['Status', badge(a.status, statusClass(a.status))],
        ['Exact plan digest', h('span', { class: 'mono' }, a.plan_digest)], ['Target / policy', `${a.target_ref} · ${a.policy_ref}`],
        ['Expires', formatTime(a.expires_at)],
      ]),
      h('div', { class: 'row' }, reasonInput, approve, deny),
      st.actionable ? null : h('div', { class: 'disabledReason' }, st.reason));
  }

  // ---- audit
  let auditItems = [];
  let auditCursor = null;
  async function renderAudit(append, version) {
    const q = append && auditCursor ? `?cursor=${enc(auditCursor)}` : '';
    const res = await load(async () => (await get(`/api/v1/runs/${id}/audit${q}`)).data);
    if (!active(version)) return;
    if (!res.ok) { mount(auditBox, h('h2', {}, 'Audit'), errorPanel(res.err, 'Audit')); return; }
    auditItems = append ? auditItems.concat(res.value.items) : res.value.items;
    auditCursor = res.value.next_cursor;
    const v = res.value.verification;
    const integrityText = {
      valid: 'Hash chain verified by Warden for the returned records.',
      invalid: 'Integrity check FAILED — possible tampering or corruption. Treat the audit as untrusted.',
      unknown: 'Not verified. Do not treat as valid.',
    }[v.integrity];
    mount(auditBox, h('h2', {}, 'Audit'),
      alertBox(v.integrity === 'valid' ? 'ok' : v.integrity === 'invalid' ? 'error' : 'warn', `Integrity: ${v.integrity}`, integrityText),
      alertBox(v.completeness === 'verified' ? 'ok' : 'warn', `Completeness: ${v.completeness}`,
        v.completeness === 'verified' ? 'Independent traffic coverage verified.' : 'Independent traffic coverage not verified; integrity alone does not prove every request was logged.'),
      kv([['Records (Warden count)', String(v.record_count)], ['Checked', formatTime(v.checked_at)], ['Shown', String(auditItems.length)]]),
      table(['#', 'Time', 'Destination (redacted)', 'Decision', 'Reason', 'HTTP', 'Hash'], auditItems.map((r) => [
        String(r.sequence), formatTime(r.occurred_at), h('span', { class: 'mono' }, r.destination_ref),
        badge(r.decision, /deny|denied|block/.test(r.decision) ? 'b-crit' : 'b-muted'), r.reason_code,
        show(r.response_status, '—'), h('span', { class: 'mono', title: r.hash }, r.hash.slice(0, 16)),
      ]), 'Audit records'),
      auditCursor ? h('button', { type: 'button', on: { click: () => renderAudit(true, version) } }, 'Load more') : null);
  }
  await refresh();
}

// ----------------------------------------------------------------- cost

async function cost(root, ctx) {
  if (!needRun(root, ctx, 'Cost console')) return;
  const id = enc(ctx.runId);
  const [usage, run, events] = await Promise.all([
    load(async () => (await get(`/api/v1/runs/${id}/usage`)).data),
    load(async () => (await get(`/api/v1/runs/${id}`)).data),
    load(async () => (await get(`/api/v1/runs/${id}/events?after_seq=0`)).data),
  ]);
  if (!isCurrent(ctx.token)) return;
  let body;
  if (usage.ok) {
    const u = usage.value;
    body = [
      alertBox(u.measurement_source === 'actual' ? 'info' : 'warn', `Measurement source: ${u.measurement_source}`, measurementNote(u.measurement_source)),
      h('div', { class: 'grid' },
        h('section', { class: 'card' }, h('div', { class: 'kpi' }, formatMinor(u.actual_minor, u.currency)), h('div', { class: 'kpiLabel' }, 'actual')),
        h('section', { class: 'card' }, h('div', { class: 'kpi' }, formatMinor(u.reserved_minor, u.currency)), h('div', { class: 'kpiLabel' }, 'reserved (held, not yet reconciled)')),
        h('section', { class: 'card' }, h('div', { class: 'kpi' }, formatMinor(u.uncertain_minor, u.currency)), h('div', { class: 'kpiLabel' }, 'uncertain (charge state unknown; stays reserved)'))),
      h('section', { class: 'card' }, kv([
        ['Model mode', u.mode], ['Model calls', String(u.model_calls)],
        ['Tokens in / out / cached', `${u.input_tokens} / ${u.output_tokens} / ${u.cached_tokens}`],
        ['Pricing ref', show(u.pricing_ref, 'none (no paid pricing applied)')], ['Currency', u.currency],
      ])),
    ];
  } else {
    body = [errorPanel(usage.err, 'Usage')];
  }
  let stop;
  if (run.ok && events.ok) {
    const budgetEvents = events.value.items.filter((e) => /budget/i.test(e.reason_code) || /budget/i.test(e.status));
    stop = h('section', { class: 'card' }, h('h2', {}, 'Budget stop reason'),
      run.value.status === 'budget_exhausted' || budgetEvents.length
        ? table(['#', 'Time', 'Status', 'Reason', 'Summary'], budgetEvents.map((e) => [String(e.seq), formatTime(e.occurred_at), e.status, e.reason_code, e.summary]), 'Budget events')
        : h('p', { class: 'muted' }, `No budget stop recorded in the first page of run events (run status: ${run.value.status}).`));
  } else {
    stop = errorPanel((run.ok ? events : run).err, 'Budget stop reason');
  }
  mount(root, ...header('Cost console', 'Ledger projection from the Controller. Local compute and staff time are tracked separately and are not shown. No hypothetical savings are presented as actual.'),
    ...body, stop);
}

// -------------------------------------------------------------- reports

async function reportsPage(root, ctx) {
  if (!needRun(root, ctx, 'Reports')) return;
  const id = enc(ctx.runId);
  const preview = h('pre', { class: 'mono', tabindex: '0', 'aria-label': 'Report preview' });
  const status = h('div', { 'aria-live': 'polite' });
  const btn = h('button', { type: 'button' }, 'Preview Markdown report');
  btn.addEventListener('click', async () => {
    const done = busy(btn, 'Loading…');
    try {
      const res = await fetch(`/api/v1/runs/${id}/report.md`, { credentials: 'same-origin', cache: 'no-store', redirect: 'error' });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw Object.assign(new Error('report'), { code: body && body.error ? body.error.code : 'failed', message: body && body.error ? body.error.message : '' });
      }
      const text = await res.text();
      preview.textContent = text.length > 200000 ? `${text.slice(0, 200000)}\n…(truncated preview)` : text;
      mount(status);
    } catch (err) {
      if (handleAuthError(err)) return;
      mount(status, errorPanel(err, 'Report'));
    } finally { done(); }
  });
  mount(root, ...header('Reports', 'Sanitized exports (schema kestrel.product.report v1.0). Each section is marked available, unavailable (with reason) or unsupported by Contract V1. Secrets are redacted; no replay commands are included.'),
    h('section', { class: 'card' }, h('div', { class: 'row' },
      h('a', { class: 'btn', href: `/api/v1/runs/${id}/report.json`, download: `kestrel-report-${ctx.runId}.json` }, 'Download JSON'),
      h('a', { class: 'btn', href: `/api/v1/runs/${id}/report.md`, download: `kestrel-report-${ctx.runId}.md` }, 'Download Markdown'),
      btn),
    h('p', { class: 'small muted' }, 'Per-finding tickets are available from each finding\'s detail page.')),
    status, h('section', { class: 'card' }, preview));
}

function renderCandidateEvidence(ev) {
  if (!ev || ev.status === 'unavailable') {
    return h('p', {}, 'Evidence: unavailable. No verified live finding is asserted.');
  }
  const d = ev.data || {};
  const parts = [
    h('article', { class: 'card' },
      h('h2', {}, 'Candidate verification'),
      ev.status === 'unsupported'
        ? alertBox('warn', 'Unsupported candidate verification schema or scope', show(ev.reason_code || d.reason_code))
        : alertBox('info', 'Verified live finding asserted: false', `Candidate verification status "${show(d.status)}" comes from source "${show(d.source)}". Not a confirmed live vulnerability.`),
      kv([
        ['Evidence status', badge(show(d.status || ev.status), statusClass(d.status || ev.status))],
        ['Outcome', show(d.outcome)],
        ['Reason code', h('span', { class: 'mono' }, show(d.reason_code || ev.reason_code))],
        ['Provenance source', sourceBadge(show(d.source))],
        ['Verified live finding', String(d.verified_live_finding === true)],
        ['Evidence grade', show(d.evidence_grade)],
      ])),
  ];
  if (d.proof_explanation) {
    const c = d.proof_explanation.controls_and_corroboration;
    parts.push(h('article', { class: 'card' },
      h('h3', {}, 'Controls and corroboration'),
      kv([
        ['Summary', d.proof_explanation.summary],
        ['Reviewed relationship', d.proof_explanation.reviewed_relationship],
        ['Positive / negative control', `${c.positive_control_passed} / ${c.negative_control_passed}`],
        ['Authentication valid', String(c.authentication_valid)],
        ['Primary source', h('span', { class: 'mono' }, c.primary_source_ref)],
        ['Readback source', h('span', { class: 'mono' }, c.readback_source_ref)],
      ])));
  }
  if (d.finding) {
    const f = d.finding;
    parts.push(h('article', { class: `card findingCard s-${f.status}` },
      h('h3', {}, f.title),
      alertBox('warn', `Candidate status "${f.status}" — verified_live_finding: false`, 'Human review and live target ratification remain required before treating this entry as a confirmed live finding.'),
      kv([
        ['Finding ID', h('span', { class: 'mono' }, f.finding_id)],
        ['Severity', badge(f.severity, severityClass(f.severity))],
        ['Revision', h('span', { class: 'mono' }, f.revision)],
        ['Business impact', f.business_impact],
        ['Suggested fix', f.suggested_fix],
        ['Evidence refs', refList(f.evidence_refs)],
      ])));
  }
  if (d.retest) {
    parts.push(h('article', { class: 'card' },
      h('h3', {}, 'Candidate retest outcome'),
      kv([
        ['Retest outcome', badge(d.retest.outcome, statusClass(d.retest.outcome))],
        ['Reason', h('span', { class: 'mono' }, d.retest.reason_code)],
        ['Tested revision', show(d.retest.revision)],
      ])));
  }
  if (d.provenance) {
    parts.push(h('article', { class: 'card' },
      h('h3', {}, 'Candidate provenance'),
      kv([
        ['Evidence ref', h('span', { class: 'mono' }, show(d.provenance.evidence_ref))],
        ['Policy / revision', `${show(d.provenance.policy_ref)} @ ${show(d.provenance.policy_revision)}`],
        ['Audit refs', refList(d.provenance.audit_refs)],
        ['Sources', refList(d.provenance.provenance_refs)],
      ])));
  }
  return parts;
}

async function candidate(root, ctx) {
  if (!needRun(root, ctx, 'Synthetic candidate')) return;
  const after = ctx.params.get('after');
  let page;
  try {
    page = (await get(`/api/v1/candidate/runs/${enc(ctx.runId)}${after ? `?after=${enc(after)}` : ''}`)).data;
  } catch (err) {
    if (!isCurrent(ctx.token)) return;
    if (state.meta?.product_mode !== 'standalone' || err.status !== 501 || err.code !== 'unsupported_feature') throw err;
    mount(root, ...header('Synthetic candidate', 'SYNTHETIC CANDIDATE — NOT ACQUIRED EVIDENCE OR VERIFIED LIVE FINDINGS'),
      alertBox('warning', 'Candidate projection unavailable',
        'The standalone V1 fixture has no candidate V1.1 inventory, verification evidence or receipts. Its V1 findings remain synthetic fixture records.'));
    return;
  }
  if (!isCurrent(ctx.token)) return;
  if (page.source !== 'synthetic_candidate' || page.verified_live_finding !== false) throw Object.assign(new Error('Invalid candidate provenance'), { code: 'invalid_upstream' });
  const inventoryData = page.inventory.status === 'available' ? page.inventory.data.endpoints : null;
  mount(root, ...header('Synthetic candidate', 'SYNTHETIC CANDIDATE — NOT ACQUIRED EVIDENCE OR VERIFIED LIVE FINDINGS'),
    inventoryData ? table(['Method', 'Route', 'Classification'], inventoryData.map((item) => [item.method, item.route_template, item.classification]), 'Candidate inventory') : alertBox('warning', 'Inventory unavailable', 'No candidate snapshot is available.'),
    renderCandidateEvidence(page.evidence),
    table(['Operation', 'Receipt state'], page.receipts.items.map((item) => [item.operation_id, item.receipt ? item.receipt.outcome : 'unavailable']), 'Candidate receipts'),
    page.receipts.next_cursor ? h('a', { href: link('candidate', { run: ctx.runId, after: page.receipts.next_cursor }) }, 'Next receipts page (more records remain)') : h('p', {}, 'End of receipt page.'));
}

export const PAGES = {
  lab,
  candidate,
  overview, onboarding, deployments, replay, scan, graph, inventory, findings, finding, retest, warden, cost, reports: reportsPage,
};
