// Mission Control shell: router, session, data-origin banner, run picker.
import { del, get, post, setCsrf } from './api.js';
import { alertBox, h, mount } from './dom.js';
import { explainError, isSafeId, labReady } from './logic.js';
import { PAGES } from './pages.js';
import { LAB_PAGES } from './lab_pages.js';

export const state = {
  meta: null,
  labHealth: null,
  authNotice: '',
  session: { authenticated: false, run_ids: [] },
  route: { page: 'overview', params: new URLSearchParams() },
  token: 0, // increments on every navigation; stale async work checks it
};

const AUTH_ERROR_MESSAGES = {
  google_unavailable: 'Google sign-in is not configured for this deployment. Contact your Kestrel administrator.',
  access_denied: 'This Google identity is not enrolled for Kestrel access. Contact your Kestrel administrator.',
  sign_in_cancelled: 'Google sign-in was cancelled.',
  temporarily_unavailable: 'Sign-in is temporarily unavailable. Please wait and try again.',
  provider_unavailable: 'Google authentication could not be reached. No Kestrel session was created.',
  authentication_failed: 'Google sign-in could not be completed. Please start a new sign-in attempt.',
};
const authError = new URLSearchParams(location.search).get('auth_error');
if (authError && Object.hasOwn(AUTH_ERROR_MESSAGES, authError)) {
  state.authNotice = AUTH_ERROR_MESSAGES[authError];
  history.replaceState(null, '', `${location.pathname}${location.hash}`);
}

const NAV = [
  ['Overview', [['overview', 'Command Center']]],
  ['Application intelligence', [['onboarding', 'Targets & Runs'], ['inventory', 'API Inventory'], ['graph', 'Knowledge Graph'], ['deployments', 'Deployment Intelligence']]],
  ['Security operations', [['scan', 'Activity Timeline'], ['replay', 'Mission Replay'], ['findings', 'Findings']]],
  ['Governance', [['warden', 'Warden Safety Center'], ['cost', 'Budget & Cost'], ['reports', 'Reports'], ['retest', 'Retest History']]],
];
// Keep synthetic lab navigation separate from standalone fixture mode.
const LAB_NAV = [
  ...NAV.slice(0, 2),
  ['Security operations', [['plan', 'Test Plan'], ...NAV[2][1]]],
  ['Governance', [...NAV.at(-1)[1], ['evaluation', 'Evaluation'], ['lab', 'Lab'], ['challenge', 'Judge-seeded lab challenge']]],
];

function navigationGroups() { return state.meta?.product_mode === 'lab' ? LAB_NAV : NAV; }

function parseRoute() {
  const raw = location.hash.replace(/^#\/?/, '');
  const [path, query] = raw.split('?');
  const available = state.meta?.product_mode === 'lab' ? LAB_PAGES : PAGES;
  const page = Object.hasOwn(available, path) ? path : (path.startsWith('finding') ? 'finding' : 'overview');
  return { page, params: new URLSearchParams(query || '') };
}

export function runId() {
  const id = state.route.params.get('run');
  return isSafeId(id) ? id : null;
}

export function link(page, extra = {}) {
  const params = new URLSearchParams();
  const run = extra.run !== undefined ? extra.run : runId();
  if (run) params.set('run', run);
  for (const [k, v] of Object.entries(extra)) if (k !== 'run' && v) params.set(k, v);
  const q = params.toString();
  return `#/${page}${q ? `?${q}` : ''}`;
}

export function isCurrent(token) { return token === state.token; }

/** Controller status pill: derived from /api/meta only, like the banner. */
function renderPill() {
  const el = document.getElementById('ctlPill');
  const meta = state.meta;
  let tone = 'down';
  let text = 'Product server unreachable';
  if (meta && !meta.controller.reachable) {
    text = 'Controller unreachable';
  } else if (meta && !meta.controller.compatible) {
    text = 'Controller mode mismatch';
  } else if (meta?.product_mode === 'lab') {
    const ready = labReady(state.labHealth) && meta.controller.ready === true && meta.controller.health?.ready === true;
    tone = ready ? 'up' : 'warn';
    text = ready ? 'Lab ready' : state.labHealth ? 'Lab degraded' : 'Lab health pending';
  } else if (meta) {
    const ready = meta.controller.ready === true && meta.controller.health?.ready === true;
    tone = !ready ? 'warn' : meta.product_mode === 'standalone' ? 'fixture' : 'up';
    text = ready ? 'Controller ready' : 'Degraded — a component is not ready';
  }
  mount(el, h('span', { class: `ctlDot ${tone}`, 'aria-hidden': 'true' }), h('span', {}, text));
}

function renderBanner() {
  renderPill();
  const el = document.getElementById('originBanner');
  const meta = state.meta;
  el.hidden = false;
  const footer = document.getElementById('legalFooter');
  if (footer) footer.textContent = meta?.product_mode === 'lab'
    ? 'Kestrel · Controlled synthetic laboratory · Null Syndicate'
    : meta?.product_mode === 'standalone'
      ? 'Kestrel Product · Contract V1.0 · Standalone fixture data is synthetic and never evidence of a live assessment.'
      : meta
        ? 'Kestrel Product · Contract V1.0 · Authenticated Controller records subject to scope and Warden policy.'
        : 'Kestrel Product · Checking data origin.';
  if (!meta) {
    el.className = 'originBanner error';
    el.textContent = 'Product server unreachable — no data shown.';
    return;
  }
  const c = meta.controller;
  if (!c.reachable) {
    el.className = 'originBanner error';
    el.textContent = `${meta.data_origin} · CONTROLLER UNAVAILABLE (${c.reason}) — no data shown, nothing substituted`;
  } else if (!c.compatible) {
    el.className = 'originBanner error';
    el.textContent = `${meta.data_origin} · CONTROLLER MODE MISMATCH (controller reports "${c.health.mode}") — data refused`;
  } else if (c.ready !== true || c.health?.ready !== true) {
    el.className = 'originBanner error';
    el.textContent = `${meta.data_origin} · CONTROLLER NOT READY (controller reports ready=false) — results may be unavailable`;
  } else if (meta.product_mode === 'lab') {
    el.className = 'originBanner fixture';
    const activation = state.labHealth?.production_activation;
    el.textContent = 'LIVE LAB · Approved synthetic travel application · ' +
      (activation === false ? 'Production disabled' : activation === true ? 'Unexpected activation · review required' : 'Policy status pending');
    if (activation === true) el.className = 'originBanner error';
  } else if (meta.product_mode === 'standalone') {
    el.className = 'originBanner fixture';
    el.textContent = `STANDALONE FIXTURE — NOT LIVE · controller mode "${c.health.mode}" · all records are synthetic`;
  } else {
    el.className = 'originBanner live';
    el.textContent = `INTEGRATED — LIVE CONTROLLER · revision ${c.health.revision} · ready ${c.health.ready}`;
  }
}

function renderNav() {
  const nav = document.getElementById('nav');
  let n = 0;
  mount(nav, navigationGroups().map(([group, items]) => [
    h('div', { class: 'navGroup', 'aria-hidden': 'true' }, group),
    items.map(([key, label]) => {
      n += 1;
      return h('a', {
        href: link(key),
        'aria-current': state.route.page === key || (key === 'findings' && state.route.page === 'finding') ? 'page' : null,
      }, h('span', { class: 'navIdx', 'aria-hidden': 'true' }, String(n).padStart(2, '0')), label);
    }),
  ]));
  const current = nav.querySelector('[aria-current=page]');
  if (current && nav.scrollWidth > nav.clientWidth) nav.scrollLeft = Math.max(0, current.offsetLeft - 12);
}

function renderRunPicker() {
  const box = document.getElementById('runPicker');
  const input = h('input', {
    id: 'runInput', list: 'recentRuns',
    placeholder: state.meta?.product_mode === 'lab' ? 'Following latest deployment' : 'Run ID (e.g. from Onboarding)',
    value: runId() || '',
    'aria-label': 'Run ID', autocomplete: 'off', spellcheck: 'false', maxlength: 256,
  });
  const recent = h('datalist', { id: 'recentRuns' }, state.session.run_ids.map((r) => h('option', { value: r })));
  const msg = h('span', { class: 'small muted', 'aria-live': 'polite' });
  const open = h('button', {
    type: 'button',
    on: {
      click: () => {
        const value = input.value.trim();
        if (!isSafeId(value)) { msg.textContent = 'Invalid run ID format.'; input.setAttribute('aria-invalid', 'true'); input.focus(); return; }
        location.hash = link(state.route.page === 'finding' ? 'findings' : state.route.page, { run: value });
      },
    },
  }, 'Open run');
  input.addEventListener('keydown', event => {
    if (event.key === 'Enter') { event.preventDefault(); open.click(); }
  });
  input.addEventListener('input', () => { msg.textContent = ''; input.removeAttribute('aria-invalid'); });
  mount(box, h('label', { for: 'runInput', class: 'small' }, 'Run'), input, recent, open, msg);
}

// The page already requests the run list. Reuse it for the picker and command palette.
export function updateLabShell(runs, health) {
  const ids = runs.map(r => r.run_id).filter(isSafeId);
  if (JSON.stringify(ids) !== JSON.stringify(state.session.run_ids)) {
    state.session.run_ids = ids;
    const recent = document.getElementById('recentRuns');
    if (recent) mount(recent, ids.map(id => h('option', { value: id })));
  }
  state.labHealth = health;
  renderBanner();
}

function renderAuth() {
  const box = document.getElementById('authBox');
  if (state.session.auth_method === 'local_demo') {
    mount(box, h('span', { class: 'small muted', title: 'Local operator access. Stop the lab to end access; never expose this mode publicly.' }, 'Local demo · no sign-in'));
    return;
  }
  if (!state.session.authenticated) {
    mount(box, h('span', { class: 'small muted' }, 'Not signed in'));
    return;
  }
  const identity = state.session.identity;
  const display = identity?.name || (state.session.auth_method === 'google' ? 'Google account' : 'Operator');
  const initials = identity?.name?.trim()?.split(/\s+/).slice(0, 2).map(part => part[0]).join('').toUpperCase()
    || display.slice(0, 1).toUpperCase();
  mount(box,
    identity ? h('span', { class: 'authIdentity', title: 'Authenticated Kestrel session' },
      h('span', { class: 'authAvatar', 'aria-hidden': 'true' }, initials),
      h('span', { class: 'authIdentityText' }, h('strong', {}, display), h('small', {}, state.session.auth_method === 'google' ? 'Google sign-in' : 'Console access')))
      : h('span', { class: 'small muted' }, state.session.auth_method === 'google' ? 'Google sign-in' : 'Console access'),
    h('button', {
      type: 'button',
      on: {
        click: async () => {
          try { await del('/api/session'); } catch { /* session may already be gone */ }
          setCsrf(null);
          state.session = { authenticated: false, run_ids: [], auth_method: null, identity: null };
          location.replace('/landing.html');
        },
      },
    }, 'Sign out'));
}

function loginView(root) {
  if (state.meta?.local_demo_enabled) {
    mount(root, alertBox('error', 'Local demo unavailable', 'The local Controller did not admit a demo session. Check lab status, then reload. No token or Google login is needed in this mode.'));
    return;
  }
  const token = h('input', { id: 'tokenInput', type: 'password', autocomplete: 'off', required: true, maxlength: 4096 });
  const showToken = h('button', { type: 'button', class: 'showSecret', 'aria-label': 'Show token', on: { click: () => {
    const showing = token.type === 'password';
    token.type = showing ? 'text' : 'password';
    showToken.textContent = showing ? 'Hide' : 'Show';
    showToken.setAttribute('aria-label', showing ? 'Hide token' : 'Show token');
  } } }, 'Show');
  const status = h('div', { 'aria-live': 'polite' });
  const submit = h('button', { type: 'submit', class: 'primary' }, 'Sign in');
  const form = h('form', {
    class: 'form',
    on: {
      submit: async (e) => {
        e.preventDefault();
        submit.disabled = true;
        mount(status, h('p', { class: 'spinner' }, 'Signing in…'));
        try {
          const res = await post('/api/session', { token: token.value });
          token.value = '';
          setCsrf(res.data.csrf);
          state.authNotice = '';
          state.session = res.data;
          render();
        } catch (err) {
          mount(status, alertBox('error', 'Sign-in failed', explainError(err)));
          submit.disabled = false;
        }
      },
    },
  },
  h('label', { for: 'tokenInput' }, 'Controller bearer token',
    h('div', { class: 'hint' }, 'Sent once to this product server and kept only in its memory. It is never stored in this browser. The controller decides your roles and targets.')),
  h('div', { class: 'secretField' }, token, showToken), submit, status);
  mount(root, h('section', { class: 'loginLayout' },
    h('div', { class: 'loginStory' },
      h('a', { class: 'loginBrand', href: '/landing.html' }, h('span', { class: 'loginBrandMark', 'aria-hidden': 'true' }, 'K'), h('span', {}, 'KESTREL', h('small', {}, 'AGENTIC SECURITY SYSTEM'))),
      h('p', { class: 'eyebrow' }, 'CONTROLLED ACCESS'),
      h('h1', {}, 'Security that never stands still.'),
      h('p', { class: 'lead' }, 'Hovers over every deploy. Strikes only on proof.'),
      h('div', { class: 'loginStoryLine' }, h('span', {}, 'IDENTITY'), h('span', { class: 'loginArrow', 'aria-hidden': 'true' }, '→'), h('span', {}, 'KESTREL ACCESS'), h('span', { class: 'loginArrow', 'aria-hidden': 'true' }, '→'), h('span', {}, 'AUTHORIZED WORKSPACE')),
      h('p', { class: 'small muted' }, 'The Warden and Controller continue to enforce independent scope, approval and execution policy.')),
     h('section', { class: 'card loginBox' }, h('div', { class: 'eyebrow' }, 'SECURE WORKSPACE'),
       h('h2', {}, 'Welcome to Kestrel.'),
      h('p', { class: 'lead' }, 'Access your security intelligence workspace.'),
      state.authNotice ? alertBox('error', 'Sign-in not completed', state.authNotice) : null,
      state.meta?.google_auth_enabled === true
        ? h('button', {
          type: 'button',
          class: 'googleSignIn',
          'aria-describedby': 'googleAuthState',
          on: { click: () => { window.location.assign('/auth/google'); } },
        }, h('span', { class: 'googleMark', 'aria-hidden': 'true' }, 'G'), 'Continue with Google')
        : h('button', { type: 'button', class: 'googleSignIn', disabled: true, 'aria-describedby': 'googleAuthState' }, h('span', { class: 'googleMark', 'aria-hidden': 'true' }, 'G'), 'Continue with Google'),
      h('p', { id: 'googleAuthState', class: 'authUnavailable', role: 'status' }, state.meta?.google_auth_enabled === true
        ? 'Authorized identities only · Kestrel permissions remain server-controlled.'
        : 'Configuration required · Google sign-in is not enabled for this deployment.'),
      // Google-only sign-in; the token form appears only if Google is not configured.
      state.meta?.google_auth_enabled !== true
        ? [h('div', { class: 'authDivider' }, h('span', {}, 'OR USE AN EXISTING SCOPED TOKEN')), form]
        : null,
      h('p', { class: 'accessNote' }, 'Access is restricted to authorized Kestrel users.'),
       h('div', { class: 'loginLinks' }, h('a', { href: '/landing.html' }, 'Return to Kestrel overview')))));
}

export async function refreshMeta() {
  try { state.meta = (await get('/api/meta')).data; } catch { state.meta = null; }
  renderBanner();
}

export async function refreshSession() {
  try {
    const s = (await get('/api/session')).data;
    state.session = s;
    setCsrf(s.csrf);
  } catch {
    state.session = { authenticated: false, run_ids: [], auth_method: null, identity: null };
  }
}

/** Called by pages when the server says the session is gone. */
export function handleAuthError(err) {
  if (err && err.code === 'unauthenticated') {
    state.authNotice = 'Your session was rejected or expired. Sign in again.';
    setCsrf(null);
    state.session = { authenticated: false, run_ids: [], auth_method: null, identity: null };
    render();
    return true;
  }
  return false;
}

export async function render() {
  state.token += 1;
  const token = state.token;
  document.body.classList.remove('booting');
  if (state.session.authenticated && isLoginRoute()) history.replaceState(null, '', '/#/overview');
  state.route = parseRoute();
  renderNav();
  renderRunPicker();
  renderAuth();
  const root = document.getElementById('content');
  if (!state.session.authenticated) { document.body.classList.add('authGate'); loginView(root); return; }
  document.body.classList.remove('authGate');
  const page = state.meta?.product_mode === 'lab' ? LAB_PAGES[state.route.page] : PAGES[state.route.page];
  mount(root, h('p', { class: 'spinner' }, 'Loading…'));
  try {
    await page(root, { token, params: state.route.params, runId: runId() });
  } catch (err) {
    if (!isCurrent(token) || handleAuthError(err)) return;
    mount(root, alertBox('error', 'Page failed to load', explainError(err)));
  }
}

window.addEventListener('hashchange', () => { render(); });

function openPalette() {
  if (document.getElementById('commandPalette')) return;
  const input = h('input', { type: 'search', placeholder: 'Search pages or recent runs', 'aria-label': 'Search commands', autocomplete: 'off' });
  const results = h('div', { class: 'paletteResults' });
  const overlay = h('div', { class: 'paletteOverlay', id: 'commandPalette' });
  const previous = document.activeElement;
  const close = () => { overlay.remove(); document.removeEventListener('keydown', onKey); previous?.focus(); };
  const onKey = event => {
    if (event.key === 'Escape') close();
    if (event.key !== 'Tab') return;
    const controls = overlay.querySelectorAll('input,button,a[href]');
    const last = controls[controls.length - 1];
    if (event.shiftKey && document.activeElement === input) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); input.focus(); }
  };
  const renderResults = () => {
    const query = input.value.trim().toLowerCase();
    const pages = navigationGroups().flatMap(([, items]) => items).filter(([, label]) => label.toLowerCase().includes(query));
    const runs = state.session.authenticated
      ? state.session.run_ids.filter(id => id.toLowerCase().includes(query)).slice(0, 8) : [];
    mount(results,
      h('div', { class: 'paletteLabel' }, 'NAVIGATION'),
      pages.map(([page, label]) => h('a', { href: link(page), on: { click: close } }, label, h('span', {}, '↗'))),
      h('div', { class: 'paletteLabel' }, 'RECENT RUNS'),
      runs.length ? runs.map(id => h('a', { href: link('overview', { run: id }), on: { click: close } }, id, h('span', {}, '↗'))) : h('p', {}, 'No matching runs in this session.'));
  };
  input.addEventListener('input', renderResults);
  overlay.addEventListener('click', event => { if (event.target === overlay) close(); });
  mount(overlay, h('div', { class: 'palettePanel', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'Command palette' },
    h('div', { class: 'paletteTop' }, input, h('button', { type: 'button', on: { click: close }, 'aria-label': 'Close command palette' }, 'ESC')),
    results));
  document.body.append(overlay);
  document.addEventListener('keydown', onKey);
  renderResults();
  input.focus();
}
document.getElementById('paletteButton')?.addEventListener('click', openPalette);
window.addEventListener('keydown', (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault();
    openPalette();
  }
});
// Signed-out visitors start on the public site. Its console links open /index.html, which asks them to sign in.
function isLoginRoute() { return location.hash.startsWith('#/login'); }

(async () => {
  await Promise.all([refreshMeta(), refreshSession()]);
  if (state.meta?.local_demo_enabled && location.pathname === '/') {
    location.replace('/landing.html');
    return;
  }
  if (!state.session.authenticated && !state.meta?.local_demo_enabled && !state.authNotice && !isLoginRoute()
      && location.pathname !== '/index.html') {
    location.replace('/landing.html');
    return;
  }
  await render();
  setInterval(() => { if (!document.hidden) refreshMeta(); }, 15000);
})();
