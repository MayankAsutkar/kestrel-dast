// Offline projections only. Drop free text, bodies, actor identity and credentials by construction.
// Labels are reviewed explanations, not observations. Only recorded fields supply results or amounts.
import { LAB_RULES, receiptMatch, needsReview, overallVerdict, runCases, runEvidence, runRecordConflict, refundExposure, ruleSummary, ruleRecord, linkedResults } from './logic.js';

const catalogue = {
  access_control: ['Booking ownership', 'Bookings API team',
    'Only the owner or an explicitly authorized agency may read a booking.',
    'An unauthorized agency could see another agency’s bookings.',
    'Apply agency ownership checks to both the detail and summary views.'],
  business_logic: ['Fare, payment and refund integrity', 'Payments team',
    'Payment must cover the recorded fare. Cumulative refunds must not exceed payment.',
    'An incorrect charge or refund could affect the payment ledger.',
    'Reconcile fare and payment amounts and enforce the cumulative refund cap in the ledger.'],
  authentication: ['Session validity', 'Identity team',
    'An expired session must be rejected before any identity data is returned.',
    'Expired sessions could retain access to account information.',
    'Check session expiry on every protected read.'],
  data_exposure: ['Profile data minimization', 'Customer Data team',
    'Exports must omit the synthetic sensitive marker.',
    'Profile exports could disclose sensitive fields.',
    'Use a minimal allowlist of export fields.'],
  api_hygiene: ['Restricted ledger access', 'Finance API team',
    'Only an authorized agency may read its own ledger.',
    'Financial records could be disclosed across agencies.',
    'Verify agency authorization before a ledger read.'],
  injection: ['Search validation', 'Search team',
    'An unsupported filter must be rejected without broadening the result set.',
    'Broader results could expose restricted records. Database injection was not established.',
    'Validate the supported filter grammar and reject unrecognized expressions.'],
  server_side: ['Resource policy', 'Platform team',
    'A selector must return only approved public assets.',
    'Internal configuration could be disclosed. Code execution was not established.',
    'Restrict resource selection to the approved public catalogue.'],
};
const unknown = 'Not recorded';
const redacted = 'Withheld';
const list = value => Array.isArray(value) ? value : [];
const count = value => Number.isSafeInteger(value) && value >= 0 ? value : null;
const flag = value => typeof value === 'boolean' ? value : null;
const one = (value, choices, fallback = unknown) => choices.includes(value) ? value : fallback;
const state = value => one(value, ['completed', 'failed', 'queued', 'running', 'stopping', 'halted', 'incomplete', 'cancelled']);
const decision = value => one(value, ['secure', 'violation', 'inconclusive'], 'invalid');
const lifecycle = value => one(value, ['new', 'open', 'repeated', 'reopened', 'under_review', 'resolved', 'inconclusive']);
const when = value => typeof value === 'string' && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(value)
  && Number.isFinite(Date.parse(value)) ? value : null;
const ref = (value, pattern) => !value ? null : typeof value === 'string' && pattern.test(value)
  && !/(?:token|password|secret|cookie|bearer|private|api[_-]?key|session[_-]?id)/i.test(value) ? value : redacted;
const runId = value => ref(value, /^run-[a-z0-9_-]{1,64}$/i);
const revision = value => ref(value, /^(?:lab-(?:rev|bench)-[1-9]\d{0,8}|v\d{1,6})$/i);
// "unsigned-token" is the name of a test login in the lab's own check list. It never holds a credential.
const findingId = value => {
  const name = typeof value === 'string' ? value.replace('unsigned-token', 'unsigned-login') : value;
  const shown = ref(name, /^(?:finding-[a-z][a-z-]{1,68}|finding-page-[a-z][a-z0-9-]{1,30}-(?:cross-agency|no-login|expired-login|unsigned-login)|ui-\d{1,2})$/);
  return shown === name ? value : shown;
};
const commit = value => ref(value, /^[0-9a-f]{7,64}$/i);
const refs = values => [...new Set(list(values).map(value => ref(value, /^(?:ev-[a-z0-9-]{1,72}|ui-only-\d{1,2})$/i)).filter(Boolean))];
const receipt = value => ref(value, /^rcp-\d{1,10}$/);
const severity = value => one(value, ['critical', 'high', 'medium', 'low'], 'unknown');
const approvedTitle = category => Object.hasOwn(catalogue, category) ? catalogue[category] : Array(5).fill(unknown);
const scope = 'Isolated synthetic travel lab. Seven mandatory rules plus recorded additional results. No customer data or actual loss measured.';
const limitations = 'Unsigned local projection. Only the selected revision is assessed. Missing evidence and review states prevent final sign-off. Owners are sample assignments.';
const acceptance = 'Record a fresh, accepted secure result for this rule and its controls, with distinct evidence and a reconciled Warden audit.';
const observations = {
  access_control: ['cross_agency_resource_read_corroborated', 'The lab returned booking data across agencies.'],
  authentication: ['expired_session_accepted', 'An expired session returned a synthetic identity.'],
  data_exposure: ['synthetic_marker_disclosed', 'The profile export included the synthetic sensitive marker.'],
  api_hygiene: ['restricted_resource_exposed', 'Another agency could read the restricted ledger.'],
  injection: ['invalid_search_filter_expanded_results', 'An unsupported filter expanded the search results.'],
  server_side: ['internal_resource_exposed', 'A public selector returned an internal resource.'],
};

function amounts(source) {
  const x = refundExposure(source);
  if (!x) return null;
  return {
    fare: x.fare, paid: x.paid, refunded: x.refunded, excess: x.excess,
    excess_percent_of_paid: x.paid > 0 ? Math.round(10000 * x.excess / x.paid) / 100 : null,
    shortfall: Math.max(0, x.fare - x.paid),
    fare_difference_percent: x.fare > 0 ? Math.round(10000 * Math.abs(x.fare - x.paid) / x.fare) / 100 : null,
  };
}

function finance(record, detail) {
  const source = record?.financial;
  const records = detail?.verification?.financial_records;
  const primary = amounts(source) || amounts(records?.alice);
  const control = amounts(source?.control) || amounts(records?.bob);
  const issues = [];
  if (primary?.excess) issues.push('Cumulative refund above payment');
  if (primary?.shortfall) issues.push('Underpayment');
  if (primary && primary.paid > primary.fare) issues.push('Payment above fare. Overcharging was not assessed');
  const insufficient = !primary || !control || control.shortfall > 0 || control.excess > 0 || source?.kind === 'insufficient_evidence';
  return {
    sufficient: !insufficient,
    explanation: insufficient ? 'Insufficient financial evidence' : issues.join(' and ') || 'Amounts within limits',
    currency: one(source?.currency ?? records?.alice?.currency, ['USD', 'INR', 'EUR', 'GBP', 'TST'], null),
    unit: 'synthetic minor units', primary, control,
  };
}

function financialAdvice(facts) {
  if (!facts.sufficient) return {
    potential_impact: 'The extent of potential financial exposure cannot be established from the available evidence.',
    remediation: 'Reconcile the fare, payment and refund records and confirm the unaffected control.',
  };
  const impact = [], fixes = [];
  if (facts.primary.shortfall) {
    impact.push('The booking could be fulfilled before full payment.');
    fixes.push('Confirm payment covers the fare before fulfillment.');
  }
  if (facts.primary.excess) {
    impact.push('The cumulative refund could return more money than the agency paid.');
    fixes.push('Enforce the cumulative refund cap atomically in the ledger.');
  }
  return fixes.length ? { potential_impact: impact.join(' '), remediation: fixes.join(' ') } : {};
}

function detailsFor(f, original) {
  const rule = ruleRecord(original, f.finding_id, f.category);
  const group = rule && linkedResults(original).find(part => part.rules.includes(rule));
  const additional = group || (f.evidence_run_id && f.evidence_run_id !== f.run_id);
  const [name, team, expected, impact, remediation] = additional
    ? [group?.label || 'Additional test', unknown, unknown, unknown, unknown] : approvedTitle(f.category);
  const financial = !additional && f.category === 'business_logic' ? finance(f, original) : null;
  const owner = f.owner_team === team && team !== unknown ? team : null;
  const match = !additional && Object.hasOwn(observations, f.category) && observations[f.category];
  const observed = financial?.explanation || (match && (f.observed_reason || rule?.reason) === match[0]
    ? match[1] : `${name} rule violation recorded. Detailed observation unavailable.`);
  const description = `${name}. ${observed}`;
  const ids = (group ? original[group.key] : original)?.verification?.receipt_ids;
  return {
    finding_id: findingId(f.finding_id), title: financial?.explanation || name, description,
    category: Object.hasOwn(catalogue, f.category) ? f.category : 'unknown', severity: severity(f.severity),
    owner, owner_source: owner ? 'Synthetic rule catalogue' : unknown, owner_confidence: owner ? 'Illustrative' : 'Unknown',
    expected, observed, potential_impact: impact,
    remediation, ...(financial ? financialAdvice(financial) : {}),
    acceptance_criteria: acceptance, financial, lifecycle: lifecycle(f.lifecycle || f.status),
    first_run_id: runId(f.first_run_id), first_revision: revision(f.first_revision),
    first_observed_at: when(f.first_observed_at), original_evidence_refs: refs(f.original_evidence_refs),
    run_id: runId(f.run_id), revision: revision(f.revision), evidence_refs: refs(f.evidence_refs),
    evidence_run_id: runId(f.evidence_run_id), observed_at: when(f.confirmed_at), last_observed_at: when(f.last_observed_at),
    receipt_refs: list(rule?.checks).map(check => receipt(ids?.[check?.name])).filter(Boolean),
    retest_run_id: runId(f.retest_run_id), retest_revision: revision(f.retest_revision),
    retest_evidence_refs: refs(f.retest_evidence_refs), resolved_at: when(f.resolved_at),
  };
}

export function labReport(item, data) {
  const d = item.detail || {};
  const rawRules = list(d.rules);
  const summary = ruleSummary(d);
  const matches = runCases(item);
  const audit = d.warden_audit;
  const candidates = list(data.runs).filter(run => run?.run_id !== item.run_id
    && when(run?.detail?.timestamps?.T0) && Date.parse(run.detail.timestamps.T0) < Date.parse(d.timestamps?.T0));
  const previous = candidates.sort((a, b) => Date.parse(b.detail.timestamps.T0) - Date.parse(a.detail.timestamps.T0))[0];
  const rules = Object.entries(LAB_RULES).map(([category, key]) => {
    const rows = rawRules.filter(rule => rule?.category === category);
    return {
      category, title: approvedTitle(category)[0],
      outcome: summary.violations.includes(category) ? 'violation' : summary.uncertain.includes(category) ? 'inconclusive' : 'secure',
      reported: rows.map(row => decision(row.outcome)),
      recorded_verification: d.verification ? decision(d.verification[key]) : null,
      checks: rows.flatMap(row => list(row.checks).map(check => ({
        role: one(check?.role, ['control', 'check']), status: count(check?.status_code),
        evidence_ref: refs([check?.evidence_ref])[0] || null, receipt_id: receipt(d.verification?.receipt_ids?.[check?.name]),
      }))),
    };
  });
  const additional = summary.linked.map(group => {
    const part = d[group.key];
    return {
      section: group.key, title: group.label, run_id: runId(part?.run_id),
      status: one(group.status, ['none', 'running', 'completed', 'halted', 'incomplete']),
      uncertain: group.uncertain, violation: group.violation, requests: count(part?.request_count),
      rules: group.rules.map(row => ({
        finding_id: findingId(row.finding_id), outcome: decision(row.outcome),
        checks: list(row.checks).map(check => ({
          role: one(check?.role, ['control', 'check']), status: count(check?.status_code),
          evidence_ref: refs([check?.evidence_ref])[0] || null,
          receipt_id: receipt(part?.verification?.receipt_ids?.[check?.name]),
        })),
      })),
    };
  });
  const findings = matches.confirmed.map(f => detailsFor(f, d));
  const resolved = matches.resolved.map(f => detailsFor(f, runEvidence(list(data.runs).find(r => r.run_id === f.run_id))));
  const severities = ['critical', 'high', 'medium', 'low', 'unknown'];
  const verdict = overallVerdict(item);
  const business = rawRules.find(rule => rule?.category === 'business_logic');
  const source = business?.financial ? business : matches.confirmed.find(f => f.category === 'business_logic');
  const conflict = runRecordConflict(item);
  const review = Boolean(conflict) || needsReview(d) || d.accepted !== true || item.status !== 'completed'
    || summary.malformed || summary.uncertain.length > 0 || verdict === 'inconclusive';
  return {
    schema: 'kestrel.lab.report.v1', scope, limitations,
    summary: `${verdict.toUpperCase()} / Confirmed findings ${findings.length} / Resolved ${resolved.length}`,
    run_id: runId(item.run_id), revision: revision(item.revision), target: one(d.target_ref, ['tgt-synthetic-lab']),
    build: ref(d.build_id ?? d.build, /^(?:image-[0-9a-f]{12}(?:-dirty)?|build-\d{1,16})$/i),
    image_digest: ref(d.image_digest, /^sha256:[0-9a-f]{64}$/i),
    commit: commit(d.implementation_sha ?? d.commit_sha ?? d.commit), implementation_dirty: flag(d.implementation_dirty),
    received_at: when(d.timestamps?.T0), completed_at: when(d.timestamps?.completed_at),
    execution: state(item.status), verdict, verification: summary.outcome,
    review_required: review,
    ...(conflict ? { record_conflict: conflict } : {}),
    accepted: d.accepted === true && review ? false : flag(d.accepted), rules, uncertain_rules: summary.uncertain, malformed_rules: summary.malformed || !Array.isArray(d.rules),
    severity_distribution: Object.fromEntries(severities.map(level => [level, findings.filter(f => f.severity === level).length])),
    findings, resolved, additional, financial: finance(source, d),
    audit: {
      integrity: one(d.audit_integrity ?? audit?.integrity, ['valid', 'invalid', 'unknown']),
      completeness: one(audit?.completeness, ['verified', 'incomplete', 'unknown', 'unverified']),
      evidence_complete: flag(d.evidence_complete), checked_at: when(audit?.checked_at),
      requests: count(d.metrics?.request_count), budget: count(d.warden_policy?.max_requests_per_run),
      receipt_count: Array.isArray(d.receipts) ? d.receipts.length : null,
      expected: count(d.receipt_reconciliation?.expected), attempts: count(d.receipt_reconciliation?.attempts),
      results: count(d.receipt_reconciliation?.results),
      matched: d.receipt_reconciliation ? receiptMatch(d) : null, stop_requested_at: when(d.stop?.requested_at),
      stop_acknowledged_at: when(d.stop?.acknowledged_at), in_flight: count(d.stop?.in_flight),
      unfinished: count(d.stop?.unfinished_checks), final_receipts: count(d.stop?.final_receipt_count),
    },
    previous_loaded_run: previous ? {
      run_id: runId(previous.run_id), revision: revision(previous.revision), verdict: overallVerdict(previous),
      received_at: when(previous.detail.timestamps.T0), confirmed_count: runCases(previous).confirmed.length,
    } : null,
  };
}

export function ticketDraft(finding, data, ticket) {
  if (!ticket?.ticket_id || ticket.finding_id !== finding.finding_id || ticket.run_id !== finding.run_id)
    throw new Error('Refresh this finding before export.');
  const original = runEvidence(list(data.runs).find(r => r.run_id === finding.run_id));
  return {
    schema: 'kestrel.lab.ticket.v1', scope, limitations,
    ticket_id: ref(ticket.ticket_id, /^KT-[0-9a-f]{32}$/), created_at: when(ticket.created_at),
    status: one(ticket.status, ['draft', 'approved', 'rejected', 'awaiting_review']),
    finding: detailsFor(finding, original),
    observation_count: count(finding.history_count),
    recent_observations: list(finding.occurrences).slice(0, 10).map(event => ({
      run_id: runId(event.run_id), revision: revision(event.revision), lifecycle: lifecycle(event.lifecycle),
      outcome: decision(event.outcome), observed_at: when(event.observed_at), accepted: flag(event.accepted),
      evidence_refs: refs(event.evidence_refs),
    })),
    recent_decisions: list(ticket.decisions).slice(0, 30).map(review => ({
      run_id: runId(review.run_id), decision: one(review.decision, ['approved', 'rejected']),
      reviewed_at: when(review.reviewed_at), reviewer_role: one(review.reviewer_role, ['lab operator']),
    })),
  };
}

function amountLine(x) {
  if (!x) return 'Insufficient financial evidence';
  const percent = (n, base) => n == null ? 'percentage unavailable' : `${n}% of ${base}`;
  return `Expected ${x.fare}, paid ${x.paid}, refunded ${x.refunded}. Excess ${x.excess} (${percent(x.excess_percent_of_paid, 'payment')}). Shortfall ${x.shortfall}. Difference ${percent(x.fare_difference_percent, 'fare')}.`;
}

function moneyRows(facts) {
  return [
    ['Amounts', `${facts.explanation} / ${facts.unit}. Currency ${facts.currency || 'not recorded'}.`],
    ['Observation', amountLine(facts.primary)], ['Control', amountLine(facts.control)],
  ];
}

const show = value => Array.isArray(value) ? value.join(', ') || unknown : value ?? unknown;
function caseRows(f, includeAmounts = true) {
  return [
    ['Finding', `${show(f.finding_id)} / ${f.severity} / ${f.lifecycle}`],
    ['Owner', f.owner ? `${f.owner} / ${f.owner_source} / ${f.owner_confidence}` : unknown],
    ['Expected', f.expected], ['Observed', f.observed], ['Potential impact', f.potential_impact],
    ...(includeAmounts && f.financial ? moneyRows(f.financial) : []),
    ['First observed', `${show(f.first_revision)} / ${show(f.first_run_id)} / ${show(f.first_observed_at)}`],
    ['Opening evidence', f.original_evidence_refs.length && f.original_evidence_refs.join() === f.evidence_refs.join()
      ? 'Same references as the violation below.' : show(f.original_evidence_refs)],
    ['Violation', `${show(f.revision)} / ${show(f.run_id)} / ${show(f.observed_at)}`],
    ['Evidence', show(f.evidence_refs)], ['Receipts', show(f.receipt_refs)], ['Remediation', f.remediation],
    ['Acceptance criteria', f.acceptance_criteria],
    ['Retest', f.retest_run_id ? `${show(f.retest_revision)} / ${f.retest_run_id} / ${show(f.resolved_at)}` : 'No recorded closure'],
    ...(f.retest_run_id ? [['Retest evidence', show(f.retest_evidence_refs)]] : []),
  ];
}

// Both readable formats use these same sections and share the JSON redaction boundary.
export function handoffSections(report) {
  if (report.finding) return [
    ['Local ticket draft', [['Reference', report.ticket_id], ['Created', report.created_at],
      ['Draft status', report.status], ['Scope', report.scope]]],
    [report.finding.title, caseRows(report.finding)],
    ['Retest and observation history', [['Total observations', report.observation_count],
      ['Window', 'Up to 10 latest observations from this finding.'],
      ...report.recent_observations.map(o => [o.lifecycle, `${show(o.observed_at)} / ${show(o.revision)} / ${show(o.run_id)} / ${o.outcome} / accepted ${show(o.accepted)} / ${show(o.evidence_refs)}`])]],
    ['Reviewer history', [['Window', 'Up to 30 latest local decisions. Review does not change evidence or close a finding.'],
      ...report.recent_decisions.map(r => [r.decision, `${r.reviewer_role} / ${show(r.run_id)} / ${show(r.reviewed_at)}`])]],
    ['Limitations', [['Scope', report.limitations]]],
  ];
  const prior = report.previous_loaded_run;
  const a = report.audit;
  return [
    ['Executive summary', [['Result', report.summary], ['Scope', report.scope],
      ['Execution', report.execution], ['Verification', report.verification], ['Review required', report.review_required],
      ...(report.record_conflict ? [['Evidence conflict', report.record_conflict + '. Acceptance and resolutions withheld.']] : []),
      ['Accepted', report.accepted], ['Uncertain rules', report.uncertain_rules.join(', ') || 'None'],
      ['Malformed rule data', report.malformed_rules],
      ['Severity', Object.entries(report.severity_distribution).map(([level, n]) => `${n} ${level}`).join(', ')]]],
    ['Deployment', [['Run', report.run_id], ['Revision', report.revision], ['Target', report.target],
      ['Build', report.build], ['Image digest', report.image_digest], ['Base commit', report.commit],
      ['Local changes', report.implementation_dirty], ['Received', report.received_at], ['Completed', report.completed_at],
      ['Earlier loaded run', prior ? `${show(prior.revision)} / ${show(prior.run_id)} / ${prior.verdict} / ${prior.confirmed_count} confirmed` : unknown]]],
    ['Warden and evidence', [['Integrity', a.integrity], ['Completeness', a.completeness], ['Evidence complete', a.evidence_complete],
      ['Checked', a.checked_at], ['Dispatched / cap', `${show(a.requests)} / ${show(a.budget)}`],
      ['Expected / receipts', `${show(a.expected)} / ${show(a.receipt_count)}`],
      ['Attempts / results', `${show(a.attempts)} / ${show(a.results)}`], ['Reconciled', a.matched],
      ['Stop requested', a.stop_requested_at],
      ...(a.stop_requested_at || a.stop_acknowledged_at || ['stopping', 'halted'].includes(report.execution)
        ? [['Stop acknowledged', a.stop_acknowledged_at], ['In flight', a.in_flight], ['Unfinished', a.unfinished],
          ['Final receipts', a.final_receipts]] : [])]],
    ['Limitations', [['Scope', report.limitations]]],
    ['Rule results', report.rules.map(r => [r.title, `${r.outcome} / reported ${r.reported.join(', ') || 'missing'} / verification ${show(r.recorded_verification)}`])],
    ...report.additional.map(group => [group.title, [
      ['Linked run', show(group.run_id)], ['State', group.status], ['Uncertain', group.uncertain],
      ['Violation observed', group.violation], ['Requests', show(group.requests)],
      ...group.rules.map(row => [show(row.finding_id), row.outcome]),
    ]]),
    ['Financial evidence', moneyRows(report.financial)],
    ...report.findings.map(f => [`Confirmed / ${f.title}`, caseRows(f, false)]),
    ...report.resolved.map(f => [`Retest / ${f.title}`, caseRows(f)]),
    ...report.rules.filter(r => r.checks.length).map(r => [`Evidence / ${r.title}`,
      r.checks.map(c => [`${c.role} / HTTP ${show(c.status)}`, `${show(c.evidence_ref)} / ${show(c.receipt_id)}`])]),
  ];
}

export function handoffMarkdown(report) {
  const clean = value => String(show(value)).replace(/[\\<>\[\]*_`]/g, '\\$&');
  return ['# Kestrel / Synthetic lab', ...handoffSections(report).map(([section, rows]) =>
    `## ${clean(section)}\n\n${rows.map(([k, v]) => `- **${clean(k)}**  ${clean(v)}`).join('\n')}`
  )].join('\n\n') + '\n';
}
