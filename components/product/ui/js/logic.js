// Pure, DOM-free UI logic. Unit-tested with `node --test` (tests/ui).
// Nothing here fabricates a value: missing data is rendered as "unknown",
// "not assessed" or "unavailable", never as zero or success.

export const UNKNOWN = 'unknown';

export const TERMINAL_RUN_STATUSES = new Set([
  'completed', 'halted', 'denied', 'failed', 'uncertain', 'budget_exhausted',
  'expired', 'cancelled', 'inconclusive',
]);

export const FINDING_GROUPS = [
  ['confirmed', 'Confirmed', 'Deterministic verified evidence (Verification owns the verdict).'],
  ['review_required', 'Review required', 'High-severity result awaiting human review before escalation.'],
  ['reopened', 'Reopened', 'New verified evidence after a prior resolution.'],
  ['candidate', 'Candidate', 'NOT confirmed. A hypothesis without a deterministic oracle result.'],
  ['inconclusive', 'Inconclusive', 'NOT confirmed and NOT proof of security.'],
  ['resolved', 'Resolved', 'Fixed for the tested revision only — not a global guarantee.'],
];

const SEVERITY_BADGE = { critical: 'b-crit', high: 'b-high', medium: 'b-med', low: 'b-ok', unknown: 'b-muted' };
const STATUS_BADGE = {
  confirmed: 'b-crit', review_required: 'b-high', reopened: 'b-high', candidate: 'b-muted',
  inconclusive: 'b-muted', resolved: 'b-ok', not_observed: 'b-ok', unsupported: 'b-muted',
  eligible_for_review: 'b-info', blocked: 'b-crit',
  completed: 'b-ok', running: 'b-info', pending: 'b-info', awaiting_approval: 'b-violet',
  halted: 'b-crit', halt_requested: 'b-high', uncertain: 'b-high', denied: 'b-crit', failed: 'b-crit',
  budget_exhausted: 'b-high',
  valid: 'b-ok', invalid: 'b-crit', verified: 'b-ok', approve: 'b-ok', approved: 'b-ok', deny: 'b-crit',
  fixture: 'b-fixture', test_fixture: 'b-fixture', synthetic_candidate: 'b-fixture',
  actual_lab: 'b-info', approved_staging: 'b-info',
  actual: 'b-ok', recorded: 'b-info', estimate: 'b-med',
};

export function severityClass(sev) { return SEVERITY_BADGE[sev] || 'b-muted'; }
export function statusClass(status) { return STATUS_BADGE[status] || 'b-muted'; }

export function show(value, fallback = UNKNOWN) {
  if (value === null || value === undefined || value === '') return fallback;
  return String(value);
}

export function formatTime(value) {
  if (value === null || value === undefined) return UNKNOWN;
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return UNKNOWN;
  return d.toISOString().replace('T', ' ').replace(/\.\d{3}Z$/, ' UTC');
}

export function formatConfidence(value) {
  if (value === null || value === undefined) return 'unknown';
  if (typeof value !== 'number' || value < 0 || value > 1) return 'invalid';
  return `${Math.round(value * 100)}%`;
}

const TWO_DECIMAL = new Set(['INR', 'USD', 'EUR', 'GBP']);

/** Money in integer minor units. Never converts unknown currencies. */
export function formatMinor(minor, currency) {
  if (!Number.isInteger(minor) || minor < 0) return UNKNOWN;
  if (currency === 'TST') return `${minor} TST (artificial test units)`;
  if (TWO_DECIMAL.has(currency)) {
    const major = Math.floor(minor / 100);
    const rest = String(minor % 100).padStart(2, '0');
    return `${currency} ${major.toLocaleString('en-US')}.${rest}`;
  }
  return `${minor} minor units ${show(currency, '???')}`;
}

export function measurementNote(source) {
  return {
    actual: 'Measured by the Controller ledger (not a provider invoice).',
    estimate: 'Estimate only — not billed spend.',
    fixture: 'Fixture/test value — synthetic, not billed spend.',
  }[source] || 'Unknown measurement source — treat as unverified.';
}

/** Six PS fields for a zombie/shadow endpoint, with explicit unknowns. */
export function inventoryFields(ep) {
  let unauth;
  if (ep.reachable === null || ep.reachable === undefined) unauth = 'not assessed';
  else if (ep.reachable === false) unauth = 'not reachable';
  else if (ep.auth_exposure === 'not_required') unauth = 'yes — reachable without auth';
  else if (ep.auth_exposure === 'required') unauth = 'no — auth required';
  else unauth = 'reachable; auth requirement unknown';
  return {
    lastTraffic: ep.last_seen ? formatTime(ep.last_seen) : 'unknown',
    unauthReachable: unauth,
    dataExposure: ep.data_categories && ep.data_categories.length ? ep.data_categories.join(', ') : 'none observed / unknown',
    versionWeakness: ep.version_risk === 'known' ? 'known (see evidence refs)' : 'unknown',
    owner: ep.owner_ref || 'unknown (not inferred)',
    recommendation: show(ep.recommendation, 'none provided'),
  };
}

export function countBy(items, key, keys) {
  const out = Object.fromEntries(keys.map((k) => [k, 0]));
  for (const item of items) {
    const v = item[key];
    if (Object.prototype.hasOwnProperty.call(out, v)) out[v] += 1;
  }
  return out;
}

export function edgeEvidence(edge) {
  if (edge.evidence_refs && edge.evidence_refs.length && edge.confidence !== null) return 'observed';
  if (edge.evidence_refs && edge.evidence_refs.length) return 'evidence-linked, confidence unknown';
  return 'inferred — no evidence ref';
}

/**
 * Merge a page of RunEvents into an ordered list.
 * Duplicates (same seq) are dropped, results stay sorted by seq, and a gap in
 * the monotonic sequence is reported so the caller can refetch.
 */
export function mergeEvents(existing, incoming) {
  const bySeq = new Map(existing.map((e) => [e.seq, e]));
  let duplicates = 0;
  let outOfOrder = 0;
  let last = existing.length ? existing[existing.length - 1].seq : 0;
  for (const event of incoming) {
    if (!Number.isInteger(event.seq) || event.seq < 1) continue;
    if (bySeq.has(event.seq)) { duplicates += 1; continue; }
    if (event.seq < last) outOfOrder += 1;
    last = Math.max(last, event.seq);
    bySeq.set(event.seq, event);
  }
  const events = [...bySeq.values()].sort((a, b) => a.seq - b.seq);
  let gap = false;
  events.forEach((e, i) => { if (e.seq !== i + 1) gap = true; });
  return { events, duplicates, outOfOrder, gap, lastSeq: events.length ? events[events.length - 1].seq : 0 };
}

/** Bounded exponential backoff for polling. */
export function nextDelay(failures, base = 2000, max = 30000) {
  if (failures <= 0) return base;
  return Math.min(max, base * 2 ** Math.min(failures, 10));
}

export function isTerminal(status) { return TERMINAL_RUN_STATUSES.has(status); }

/**
 * Stage track built only from what the controller reported: stages appear in
 * the order their first RunEvent arrived, and the run's current stage carries
 * the run's status. Contract V1 defines no stage list, so upcoming stages are
 * never invented and earlier stages are only "reported", not "succeeded".
 */
export function stageTrail(events, run) {
  const order = [];
  const seen = new Set();
  for (const e of events || []) {
    if (!e || typeof e.stage !== 'string' || !e.stage || seen.has(e.stage)) continue;
    seen.add(e.stage);
    order.push(e.stage);
  }
  const current = run && typeof run.stage === 'string' && run.stage ? run.stage : null;
  if (current && !seen.has(current)) order.push(current);
  const last = current || null;
  return order.map((stage) => (stage === last
    ? { stage, current: true, status: show(run.status), live: !isTerminal(run.status) }
    : { stage, current: false, status: 'reported', live: false }));
}

/** Halt result wording: never claims a safe shutdown that was not confirmed. */
export function describeHalt(result) {
  const inFlight = Number.isInteger(result.in_flight_count)
    ? String(result.in_flight_count)
    : 'not exposed by Controller V1 (unknown)';
  const map = {
    halted: ['ok', 'Halt confirmed by Warden for future dispatch.'],
    halt_requested: ['warn', 'Halt requested — NOT yet confirmed by Warden.'],
    uncertain: ['error', 'Halt NOT confirmed: in-flight work may still complete or Warden did not answer.'],
  };
  const [tone, text] = map[result.status] || ['warn', `Unrecognised halt status "${show(result.status)}" — treat as unconfirmed.`];
  return { tone, text, inFlight, note: 'A halt stops future dispatch; it cannot reverse effects already completed.' };
}

export function approvalState(approval, nowMs = Date.now()) {
  const expires = Date.parse(approval.expires_at);
  if (Number.isNaN(expires)) return { actionable: false, reason: 'Expiry unknown — decision disabled.' };
  if (expires <= nowMs) return { actionable: false, reason: 'Approval expired — a fresh plan and approval are required.' };
  if (approval.status !== 'pending') return { actionable: false, reason: `Already decided (${approval.status}).` };
  return { actionable: true, reason: '' };
}

const HREF_ROUTE = /^#\/[A-Za-z0-9/_\-.:?=&%]*$/;
const HREF_API = /^\/api\/(?:v1\/runs\/([^/]+)\/report\.(?:json|md)|(?:v1|lab)\/findings\/([^/]+)\/ticket\.md)$/;
const FIXED_PATHS = new Set(['/auth/google', '/demo.html', '/landing.html']);

/** Only in-app routes, named same-origin pages and report or ticket downloads are linkable. */
export function safeHref(value) {
  const s = String(value);
  if (HREF_ROUTE.test(s) || FIXED_PATHS.has(s)) return s;
  const download = HREF_API.exec(s);
  if (!download) return '#/';
  const id = (download[1] || download[2]).replace(/%3A/gi, ':');
  return isSafeId(id) && id !== '.' && id !== '..' ? s : '#/';
}

const ID_RE = /^[A-Za-z0-9._:-]{1,256}$/;
export function isSafeId(value) { return typeof value === 'string' && ID_RE.test(value); }

/** Validate a product envelope. Throws {status, code, message} on anything unexpected. */
export function parseEnvelope(body, httpStatus) {
  if (!body || typeof body !== 'object' || body.schema_version !== '1.0' || typeof body.request_id !== 'string') {
    throw { status: httpStatus, code: 'invalid_response', message: 'Product server returned an invalid envelope', retryable: false };
  }
  if (body.error) {
    const e = body.error;
    throw {
      status: httpStatus,
      code: typeof e.code === 'string' ? e.code : 'failed',
      message: typeof e.message === 'string' ? e.message : 'Request failed',
      retryable: e.retryable === true,
    };
  }
  if (httpStatus >= 400 || !('data' in body)) {
    throw { status: httpStatus, code: 'invalid_response', message: 'Error status without error body', retryable: false };
  }
  return { data: body.data, meta: body.meta || null, requestId: body.request_id };
}

/** Fetch a bounded complete findings list; a partial list must never produce totals. */
export async function collectFindingPages(fetchPage, maxPages = 10) {
  const items = [];
  const seen = new Set();
  let cursor = null;
  for (let i = 0; i < maxPages; i += 1) {
    const page = await fetchPage(cursor);
    items.push(...page.items);
    cursor = page.next_cursor;
    if (!cursor) return items;
    if (seen.has(cursor)) {
      throw Object.assign(new Error('Controller repeated a findings cursor'), { code: 'pagination_incomplete' });
    }
    seen.add(cursor);
  }
  throw Object.assign(new Error('Findings exceed the page limit'), { code: 'pagination_incomplete' });
}

/** Human explanation of an error code (truthful; no optimistic wording). */
export function explainError(err) {
  const map = {
    unauthenticated: 'Not signed in or the controller rejected the token.',
    denied: 'The controller denied this action for your role or target.',
    csrf_failed: 'Session check failed. Reload the page and sign in again.',
    dependency_unavailable: 'The controller (or one of its peers) is unavailable. No data is shown instead.',
    pagination_incomplete: 'The controller did not return a complete findings list. No totals are shown.',
    controller_mode_mismatch: 'The configured controller is in a different mode. No data is shown.',
    invalid_upstream: 'The controller returned malformed data, so nothing was displayed.',
    version_mismatch: 'The controller speaks an incompatible contract version.',
    network_error: 'The product server is unreachable.',
    not_found: 'Not found (or not yet available for this run).',
    conflict: 'Conflict: stale revision, changed binding or already decided.',
    invalid_schema: 'The request failed validation and was not sent.',
    invalid_request: 'The request was rejected as invalid.',
    expired: 'Authorization or approval expired.',
    budget_exhausted: 'Budget exhausted for this run.',
  };
  return map[err && err.code] || 'The request failed.';
}

/** Convert a <input type="datetime-local"> value (local time) to UTC ISO-8601 Z. */
export function localToUtcIso(value) {
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return null;
  return d.toISOString().replace(/\.\d{3}Z$/, 'Z');
}

export function parseRefList(text) {
  return String(text || '').split(',').map((s) => s.trim()).filter(Boolean);
}

// ---------------------------------------------------------------- live lab state
// Runs arrive newest first (Controller orders by insertion). With no explicit run the views
// follow the latest deployment; an explicit older run is a historical selection.
export function selectRun(runs, requestedId) {
  const latest = runs[0] || null;
  if (!requestedId) return { run: latest, latest, mode: latest ? 'latest' : 'empty' };
  const run = runs.find((item) => item.run_id === requestedId) || null;
  if (!run) return { run: null, latest, mode: 'missing' };
  return { run, latest, mode: run.run_id === latest?.run_id ? 'latest' : 'historical' };
}

export function isActiveRun(item) {
  return ['queued', 'running'].includes(item?.status);
}

// Deployment progress from recorded boundaries only. A stage is "active" only while the run is
// still running and the previous boundary has been recorded; nothing advances on a timer.
const LAB_STAGES = [
  ['received', 'Deployment event received', 'T0'],
  ['discovery', 'Application discovery', 'T2'],
  ['plan', 'Impact analysed, checks selected', 'T3'],
  ['checks', 'Warden-mediated checks', 'verification_completed'],
  ['verify', 'Verification verdict', 'verification_completed'],
  ['complete', 'Results recorded', 'completed_at'],
];

export function deploymentStages(item) {
  const d = item?.detail || {};
  const ts = d.timestamps || {};
  const running = isActiveRun(item);
  let open = true;
  return LAB_STAGES.map(([key, label, boundary]) => {
    let status;
    if (ts[boundary]) status = 'done';
    else if (running && open) { status = 'active'; open = false; }
    else status = running ? 'pending' : 'not_reached';
    const stage = { key, label, status, at: ts[boundary] || null };
    if (key === 'discovery') stage.detail = d.inventory?.length ? `${d.inventory.length} endpoints observed` : null;
    if (key === 'checks') {
      const done = d.tests?.length || 0;
      stage.detail = d.planned_checks ? `${done} of ${d.planned_checks} checks` : (done ? `${done} checks` : null);
    }
    if (key === 'verify' && d.verification) stage.detail = running ? 'fixed checks judged' : overallOutcome(d);
    return stage;
  });
}

// Per-run finding view: what this run confirmed and what this run's retest resolved.
export function runFindings(detail) {
  const items = detail?.findings || [];
  return {
    confirmed: items.filter((f) => f.status === 'open' && f.run_id === detail.run_id),
    resolved: items.filter((f) => f.status === 'resolved' && f.retest_run_id === detail.run_id),
  };
}

/** The seven fixed checks alone cannot call a version secure: new-page and AI-suggested tests count too. */
export function overallOutcome(detail) {
  const fixed = detail?.verification?.outcome;
  if (!fixed) return fixed;
  if (runFindings(detail).confirmed.length) return 'violation';
  const parts = [detail.release_checks, detail.extra_tests, detail.follow_up_tests].filter(Boolean);
  const unclear = parts.some((p) => !['completed', 'none'].includes(p.status) || (p.rules || []).some((r) => r.outcome === 'inconclusive'));
  return fixed === 'secure' && unclear ? 'inconclusive' : fixed;
}

/** The record of one rule in one run, wherever that rule was checked. */
export function ruleRecord(detail, findingId) {
  return [detail?.rules, detail?.release_checks?.rules, detail?.extra_tests?.rules, detail?.follow_up_tests?.rules]
    .flatMap((rules) => rules || []).find((r) => r.finding_id === findingId) || null;
}

export function trafficText(traffic) {
  if (!traffic) return { last: 'unknown', use: 'No traffic data' };
  if (!traffic.requests_90d) return { last: 'Not seen in 90 days', use: 'None in 90 days' };
  const n = (v) => v.toLocaleString('en-US');
  return {
    last: `${traffic.last_seen_days_ago} day${traffic.last_seen_days_ago === 1 ? '' : 's'} ago`,
    use: `${n(traffic.requests_30d)} in 30 days · ${n(traffic.requests_90d)} in 90 days`,
  };
}

/** What a person still has to do about a finding, in words. */
export function approvalStatus(finding) {
  const status = finding?.review?.status;
  if (!status) return { label: 'not recorded', cls: 'b-muted', waiting: false, ticket: false };
  if (status === 'waiting' && finding.status !== 'open') return { label: 'fixed before approval', cls: 'b-muted', waiting: false, ticket: false };
  return {
    waiting: { label: 'waiting for approval', cls: 'b-high', waiting: true, ticket: false },
    confirmed: { label: 'approved', cls: 'b-ok', waiting: false, ticket: true },
    dismissed: { label: 'marked not a problem', cls: 'b-muted', waiting: false, ticket: false },
    not_required: { label: 'not needed', cls: 'b-muted', waiting: false, ticket: true },
  }[status] || { label: status, cls: 'b-muted', waiting: false, ticket: false };
}

export function historicalResolutions(runs, findings) {
  const currentStatus = new Map(findings.map((finding) => [finding.finding_id, finding.status]));
  return runs.flatMap((run) => runFindings(run.detail).resolved.map((finding) => ({
    ...finding,
    current_status: currentStatus.get(finding.finding_id) || 'not in current catalogue',
  })));
}

export function findingTotals(findings) {
  return {
    total: findings.length,
    open: findings.filter((f) => f.status === 'open').length,
    resolved: findings.filter((f) => f.status === 'resolved').length,
  };
}

// Refund integrity from the Verification record of one run: synthetic minor units, no currency.
export function refundExposure(records) {
  if (!records || !Number.isFinite(records.paid_minor) || !Number.isFinite(records.refunded_minor)) return null;
  const paid = records.paid_minor;
  const refunded = records.refunded_minor;
  const excess = Math.max(0, refunded - paid);
  const pct = (value) => (paid > 0 ? Math.round((value / paid) * 1000) / 10 : null);
  return { paid, refunded, fare: records.fare_minor ?? null, excess,
    refundedPct: pct(refunded), excessPct: pct(excess), withinRule: refunded <= paid };
}

// Classification of each observed path across revisions, oldest first.
export function classificationHistory(runs) {
  const ordered = [...runs].filter((r) => r.detail?.inventory?.length).reverse();
  const paths = [...new Set(ordered.flatMap((r) => r.detail.inventory.map((i) => `${i.method} ${i.path}`)))];
  return {
    revisions: ordered.map((r) => ({ revision: r.revision, run_id: r.run_id })),
    rows: paths.map((key) => {
      const cells = ordered.map((r) => r.detail.inventory.find((i) => `${i.method} ${i.path}` === key)?.classification || null);
      return { endpoint: key, cells, changed: new Set(cells.filter(Boolean)).size > 1 };
    }),
  };
}

export function formatDuration(ms) {
  if (!Number.isFinite(ms)) return null;
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(2)} s`;
}

export function formatUnits(value) {
  return Number.isFinite(value) ? value.toLocaleString('en-US') : null;
}
