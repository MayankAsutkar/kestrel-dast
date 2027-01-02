// Strictly local projections. No request generation, authentication inference or traffic synthesis.
import { isSafeId } from './logic.js';

const methods = /^(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)$/;
const pathPattern = /^\/(?:(?:[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+)*|\{[A-Za-z]\w*\})(?:\/|$))*$/;
const labels = new Set(['active', 'zombie', 'shadow', 'unknown']);
const time = value => typeof value === 'string' && /^\d{4}-\d\d-\d\dT.*(?:Z|[+-]\d\d:\d\d)$/.test(value)
  && Number.isFinite(Date.parse(value)) ? value : null;
const list = v => Array.isArray(v) ? v.filter(isSafeId) : [];
const reasons = {
  active: 'Observed in navigation for a synthetic identity.',
  shadow: 'Referenced in a script without navigation evidence. Registry status unknown.',
  zombie: 'Previously navigated, now marked retired and still reachable in the lab.',
  unknown: 'Evidence does not establish a classification.',
};
const offlineReasons = {
  active: 'Traffic observed in the reviewed window.',
  shadow: 'Traffic in the window and an unlisted registry review.',
  zombie: 'Earlier traffic, listed and reachable with at least 90 days of complete inactivity coverage.',
  unknown: reasons.unknown,
};

const sampleOwners = new Set(['Bookings API team', 'Identity team', 'Customer Data team', 'Finance API team', 'Search team']);
const count = n => Number.isSafeInteger(n) && n >= 0;

// Accept sample data only from the labelled 90-day fixture. A missing log and
// a recorded window with no matching route have different meanings.
function sampleTraffic(row, fromSampleLog) {
  const t = row.traffic;
  if (!t || (t.source ?? (fromSampleLog ? 'sample' : null)) !== 'sample'
    || (t.window_days ?? (fromSampleLog ? 90 : null)) !== 90) return null;
  const { requests_30d: recent, requests_90d: total, opened_without_login: unauth, last_seen_days_ago: age } = t;
  const unused = total === undefined && recent === undefined && age === undefined &&
    /^Not used once in 90 days of (?:sample )?traffic\./.test(t.note);
  if (unused) return { requests_30d: 0, requests_90d: 0, opened_without_login: null, last_seen_days_ago: null };
  if (!count(total) || !count(recent) || recent > total) return null;
  return {
    requests_30d: recent, requests_90d: total,
    opened_without_login: count(unauth) && unauth <= total ? unauth : null,
    last_seen_days_ago: total && count(age) && age <= 90 && (age <= 30) === (recent > 0) ? age : null,
  };
}

export function inventoryRows(input, offline = false, fromSampleLog = false) {
  if (!Array.isArray(input) || input.length > 1000) throw Error('Invalid inventory');
  const groups = new Map();
  for (const row of input) {
    const path = row?.path ?? row?.route_template;
    if (typeof path !== 'string' || path.length > 300 || !pathPattern.test(path)
        || typeof row.method !== 'string' || !methods.test(row.method)) throw Error('Invalid endpoint');
    const key = row.method + ' ' + path;
    const refs = list([row.evidence_ref, ...list(row.evidence_refs)]);
    const sources = list(row.sources);
    const traffic = offline && sources.includes('traffic') && refs.length ? time(row.last_seen) : null;
    const supported = row.classification !== 'zombie' || !offline ||
      (row.reachable === true && Number.isInteger(row.traffic_window_days) && row.traffic_window_days >= 90);
    const classification = supported && refs.length && labels.has(row.classification) && (!offline || traffic)
      ? row.classification : 'unknown';
    const dates = [time(row.first_seen), time(row.observed_at), time(row.last_observed_at), traffic].filter(Boolean);
    const sample = offline ? null : sampleTraffic(row, fromSampleLog);
    const sampleOwner = !offline && (row.owner_source === 'sample' || (fromSampleLog && !row.owner_source))
      && sampleOwners.has(row.owner_ref) ? row.owner_ref : null;
    const source = ['direct', 'script'].includes(row.observation_source) ? row.observation_source : 'unknown';
    const reachable = typeof row.reachable === 'boolean' ? row.reachable : null;
    const auth = refs.length && ['required', 'not_required'].includes(row.auth_exposure) ? row.auth_exposure : 'unknown';
    const prev = groups.get(key);
    const unique = arr => [...new Set(arr)];
    if (prev) {
      // Multiple identities in a lab observation must never create extra endpoints.
      if (offline) throw Error('Duplicate snapshot endpoint');
      if (prev.classification !== classification) {
        prev.classification = 'unknown';
        prev.reason = 'Conflicting observations. Review the source records.';
        prev.confidence = 'unknown';
      }
      if (prev.observation_source !== source) prev.observation_source = 'unknown';
      if (prev.reachable !== reachable) prev.reachable = null;
      if (prev.auth_exposure !== auth) prev.auth_exposure = 'unknown';
      if (prev.sample_owner !== sampleOwner) prev.sample_owner = null;
      if (prev.owner_ref !== row.owner_ref) prev.owner_ref = null;
      if (JSON.stringify(prev.traffic) !== JSON.stringify(sample)) prev.traffic = null;
      prev.refs = unique([...prev.refs, ...refs]);
      prev.observed_fields = unique([...prev.observed_fields, ...list(row.observed_fields)]);
      dates.push(...[prev.first, prev.last].filter(Boolean));
    }
    dates.sort((a, b) => Date.parse(a) - Date.parse(b));
    const item = prev || {
      path, method: row.method, classification, refs: unique(refs), observed_fields: list(row.observed_fields),
      reason: (offline ? offlineReasons : reasons)[classification],
      confidence: classification === 'unknown' ? 'unknown' : offline ? 'reviewed fixture inference' :
        classification === 'shadow' ? 'limited · script only' : 'limited to the observed lab revision',
      version: isSafeId(row.api_version) ? row.api_version : 'unknown',
      last_seen: traffic, legitimate: traffic && list(row.legitimate_evidence_refs).some(ref => refs.includes(ref))
        && time(row.last_legitimate_at) && Date.parse(row.last_legitimate_at) <= Date.parse(traffic)
        && Date.parse(row.last_legitimate_at) >= Date.parse(row.first_seen) ? row.last_legitimate_at : null,
      reachable, observation_source: source, traffic: sample, sample_owner: sampleOwner,
      likely_data: Array.isArray(row.likely_data) ? row.likely_data.filter(name => typeof name === 'string') : [],
      owner_ref: !sampleOwner && row.owner_source !== 'sample' && isSafeId(row.owner_ref) && refs.length ? row.owner_ref : null,
      auth_exposure: auth,
      version_risk: refs.length ? row.version_risk : 'unknown', data_categories: refs.length ? list(row.data_categories) : [],
      recommendation: typeof row.recommendation === 'string' && row.recommendation.trim()
        ? row.recommendation.slice(0, 400) : 'Check the registry, owner and traffic evidence.',
    };
    item.first = dates[0] || null;
    item.last = offline && !time(row.last_observed_at) ? traffic : dates.at(-1) || null;
    groups.set(key, item);
  }
  return [...groups.values()];
}

export function offlineSnapshot(input) {
  const snapshot = input?.data?.snapshot ?? input?.snapshot ?? input?.data ?? input;
  if (!isSafeId(snapshot?.revision) || !Array.isArray(snapshot.endpoints)) throw Error('Invalid snapshot');
  return { revision: snapshot.revision, items: inventoryRows(snapshot.endpoints, true) };
}

// Only export routes corroborated by the selected inventory. Never copy server URLs,
// example bodies, arbitrary schema extensions, query strings or credentials.
export function projectOpenApi(spec, items, revision) {
  if ((spec?.info?.version !== undefined && spec.info.version !== revision) || spec?.['x-inferred'] !== true || spec.openapi !== '3.1.0' || !isSafeId(revision)) return null;
  const paths = {};
  for (const { method, path, refs, classification, traffic, observation_source, reachable, sample_owner, auth_exposure } of items) {
    const key = method.toLowerCase();
    const operation = spec.paths?.[path]?.[key];
    if (!operation || !pathPattern.test(path) || !methods.test(method)) continue;
    const evidence = list(operation['x-evidence-refs']).filter(ref => refs.includes(ref));
    if (!evidence.length) continue;
    paths[path] ||= {};
    paths[path][key] = {
      parameters: [...path.matchAll(/\{(\w+)\}/g)].map(([, name]) => ({ name, in: 'path', required: true, schema: {} })),
      responses: { default: { description: 'Response schema not inferred' } },
      'x-evidence-refs': evidence, 'x-inventory-classification': classification,
      'x-observation-source': observation_source, 'x-reachable': reachable, 'x-auth-exposure': auth_exposure,
      'x-sample-traffic': traffic, 'x-sample-owner': sample_owner,
    };
  }
  return Object.keys(paths).length ? {
    openapi: '3.1.0', info: { title: 'Kestrel observed synthetic API', version: revision }, paths,
    'x-inferred': true,
    'x-limitations': ['Observed synthetic routes with matching references only. Coverage may be partial.',
      'No authentication or response schema inference. Classification is a review lead, not a security finding.',
      'Sample traffic and owners describe a synthetic 90-day fixture. Missing values are unknown.'],
  } : null;
}
