import { renderAccount, renderAuth } from './auth.js';

const root = document.querySelector('#app');
const auth = '/api/auth/';
const base = '/api/projects';
let session = { authenticated: false };
let epoch = 0;
let notice = '';
const dates = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });
const when = iso => dates.format(new Date(iso));
const human = text => text.replaceAll('_', ' ');
const unresolved = finding => finding.status !== 'resolved';

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === 'class') node.className = value;
    else if (key === 'click') node.addEventListener('click', value);
    else if (value !== false && value != null) node.setAttribute(key, value === true ? '' : value);
  }
  node.append(...children.flat().filter(child => child != null && child !== false));
  return node;
}
const box = (c, ...items) => el('div', { class: c }, ...items);
const label = text => el('span', { class: 'label' }, text);
const p = text => el('p', {}, text);
const heading = text => el('h2', {}, text);
const link = (title, href, cls = '') => el('a', { href, class: cls }, title);
const btn = (title, click, cls = '') => el('button', { type: 'button', click, class: cls }, title);
const tag = value => el('span', { class: 'pill ' + value }, human(value));
const field = (name, caption, options = {}) => {
  const { choices, multiline, value = '', ...attrs } = options;
  const control = el(choices ? 'select' : multiline ? 'textarea' : 'input', { name, required: true, ...attrs });
  if (choices) for (const item of choices) control.append(el('option', { value: item }, human(item)));
  if (value) control.value = value;
  return el('label', {}, caption, control);
};

async function api(path, body) {
  const options = { credentials: 'same-origin', cache: 'no-store', redirect: 'error' };
  if (body !== undefined) {
    options.method = 'POST';
    options.headers = { 'Content-Type': 'application/json' };
    if (session.csrf) options.headers['X-Kestrel-CSRF'] = session.csrf;
    options.body = JSON.stringify(body);
  }
  let res;
  try { res = await fetch(path, options); }
  catch { throw new Error('Connection interrupted. Check your connection and refresh before retrying.'); }
  const result = await res.json().catch(() => null);
  if (res.status === 401 && (path.startsWith(base) || path === auth + 'logout')) {
    finish({ authenticated: false });
  }
  if (!res.ok || result == null) throw new Error(typeof result?.detail === 'string' ? result.detail : 'The service is temporarily unavailable. Try again.');
  return result;
}

// A provider outage must not delay local sign-in or prevent access to projects.
async function googleAvailable() {
  try { return (await api(auth + 'google/config')).enabled === true; }
  catch { return false; }
}

function closeModal() { document.querySelector('dialog')?.close(); }
function finish(next) {
  session = next;
  notice = '';
  history.replaceState(null, '', '/');
  render();
}
function go(hash, message = '') {
  notice = message;
  if (location.hash === hash) render();
  else location.hash = hash;
}
function feedback(message, error = false) {
  const zone = document.querySelector('#feedback');
  if (!zone) return;
  zone.className = error ? 'feedback error' : 'feedback';
  zone.textContent = message;
}
function modal(title, fields, submitText, save, danger = false) {
  const dialog = el('dialog', { 'aria-labelledby': 'dialogTitle', class: 'ws' });
  const error = el('p', { class: 'error', role: 'alert' });
  const submit = el('button', { class: danger ? 'danger' : 'primary', type: 'submit' }, submitText);
  const cancel = btn('Cancel', () => dialog.close());
  const form = el('form', {}, el('h2', { id: 'dialogTitle' }, title), fields, error, box('actions', cancel, submit));
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (submit.disabled) return;
    const data = Object.fromEntries(new FormData(form));
    submit.disabled = cancel.disabled = true;
    error.textContent = '';
    submit.textContent = 'Saving…';
    try { await save(data); dialog.close(); }
    catch (err) {
      submit.disabled = cancel.disabled = false;
      error.textContent = err.message;
      submit.textContent = submitText;
    }
  });
  dialog.addEventListener('cancel', event => { if (submit.disabled) event.preventDefault(); });
  dialog.addEventListener('close', () => dialog.remove(), { once: true });
  dialog.append(form);
  document.body.append(dialog);
  dialog.showModal();
}

function frame() {
  const brand = link('KESTREL', '#/projects', 'brand');
  brand.prepend(el('img', { src: '/favicon.svg', alt: '' }));
  const logout = btn('Sign out', async () => {
    logout.disabled = true;
    try { await api(auth + 'logout', {}); finish({ authenticated: false }); }
    catch (err) { feedback(err.message, true); logout.disabled = false; }
  });
  const header = el('header', {}, brand, box('tools', link('Projects', '#/projects'),
    link(session.username, '#/account', 'me'), logout));
  const main = box('page');
  root.replaceChildren(box('ws', header, el('div', { id: 'feedback', role: 'status' }), main));
  if (notice) { feedback(notice); notice = ''; }
  return main;
}

function projectForm(project) {
  modal(project ? 'Edit project' : 'New project', [
    field('name', 'Project name', { maxlength: 96, placeholder: 'Booking service', value: project?.name }),
    field('revision', 'Current revision', { maxlength: 256, placeholder: 'v1.0 or commit ID', value: project?.revision }),
    field('description', 'Description (optional)', { multiline: true, required: false, maxlength: 800, value: project?.description }),
    p('Keep credentials and personal data out of project records.')
  ], project ? 'Save project' : 'Create project', async body => {
    const saved = project ? await api(base + '/' + project.id + '/edit', { ...body, version: project.version }) : await api(base, body);
    go('#/projects/' + saved.id, project ? 'Project updated.' : 'Project created. Import a file or add a record to get started.');
  });
}

function stats(items) {
  return box('stats', items.map(([caption, n, href]) =>
    el(href ? 'a' : 'div', { class: 'stat', href }, label(caption), el('strong', {}, String(n)))));
}
function empty(title, detail, action) {
  return box('empty', heading(title), p(detail), action);
}
function projectList(page, projects) {
  const create = () => projectForm(null);
  const total = key => projects.reduce((sum, item) => sum + item[key], 0);
  page.append(box('title', box('', label('Private workspace'), el('h1', {}, 'Projects')),
    btn('+ New project', create, 'primary')));
  if (!projects.length) {
    page.append(box('start', box('intro', label('Start here'), heading('Bring your API into focus.'),
      p('Create a project, import an OpenAPI file or a Kestrel report, and track findings through review. Your records are private to this account.'),
      btn('Create your first project', create, 'primary')),
    el('img', { src: '/bird-blueprint.svg', alt: '' })));
    return;
  }
  page.append(stats([['Projects', projects.length], ['Endpoints', total('endpoints')], ['Unresolved findings', total('unresolved')]]));
  const grid = box('cards');
  searchable(page, 'Search projects', grid, query => {
    const subset = projects.filter(item => (item.name + ' ' + item.description + ' ' + item.revision).toLowerCase().includes(query));
    grid.replaceChildren(...subset.map(item => el('a', { class: 'card', href: '#/projects/' + item.id },
      box('line', label(item.revision), el('span', { class: 'arrow' }, '↗')), heading(item.name),
      p(item.description || 'Updated ' + when(item.updated_at)),
      box('metrics', el('span', {}, item.endpoints + ' endpoints'), el('span', {}, item.unresolved + ' unresolved')))));
    if (!subset.length) grid.append(p('No matching projects.'));
  });
}
function searchable(target, placeholder, content, update) {
  const input = el('input', { type: 'search', placeholder, 'aria-label': placeholder });
  input.addEventListener('input', () => update(input.value.trim().toLowerCase()));
  target.append(box('search', input), content);
  update('');
}

function projectView(page, project, tab) {
  const prefix = '#/projects/' + project.id;
  const url = base + '/' + project.id;
  const nav = [['overview', 'Overview'], ['inventory', 'API inventory'], ['findings', 'Findings'], ['history', 'Activity'], ['reports', 'Reports']];
  const path = key => key === 'overview' ? prefix : prefix + '/' + key;
  async function change(route, body, message) {
    const saved = await api(url + '/' + route, { ...body, version: project.version });
    go(location.hash, message || saved.history[0].detail);
  }
  function addEndpoint() {
    modal('Add endpoint', [
      field('method', 'Method', { choices: ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS', 'HEAD', 'TRACE'] }),
      field('path', 'Route template', { maxlength: 512, placeholder: '/bookings/{id}' }),
      field('classification', 'Classification', { choices: ['unknown', 'active', 'shadow', 'zombie'] }),
      p('Enter a path without a hostname, query string or credentials. No network requests are sent.')
    ], 'Save endpoint', body => change('endpoints', body, 'Endpoint added.'));
  }
  function addFinding() {
    modal('Record finding', [
      field('title', 'Finding title', { maxlength: 512 }),
      field('severity', 'Severity', { choices: ['unknown', 'low', 'medium', 'high', 'critical'] }),
      field('detail', 'Review notes', { multiline: true, maxlength: 2000, required: false }),
      field('remediation', 'Remediation plan', { multiline: true, maxlength: 2000, required: false }),
    ], 'Save finding', body => change('findings', body, 'Finding recorded.'));
  }
  function review(item) {
    modal('Review finding', [
      heading(item.title), p(item.detail || 'No review notes.'),
      label('Remediation'), p(item.remediation || 'No plan recorded.'),
      field('status', 'Review status', { choices: unresolved(item) ? ['in_review', 'resolved', 'open'] : ['reopened'] }),
      field('note', 'Reason for this decision', { multiline: true, maxlength: 800 }),
      p('This records your decision in project activity. It does not verify a fix.')
    ], 'Save review', body => change('findings/' + item.id, body, 'Review saved.'));
  }
  function upload() {
    modal('Import records', [
      p('Choose an OpenAPI 3 JSON document or a Kestrel JSON report up to 1.4 MB. Remove secrets and personal data before uploading.'),
      field('file', 'JSON file', { type: 'file', accept: '.json,application/json' }),
      p('New endpoints and findings are added to this project. Existing entries stay unchanged. External references are never fetched.')
    ], 'Import', async ({ file }) => {
      if (file.size > 1400000) throw new Error('Use a file smaller than 1.4 MB.');
      let doc;
      try { doc = JSON.parse(await file.text()); }
      catch { throw new Error('Choose a valid JSON document.'); }
      await change('import', { document: doc });
    });
  }
  const findings = project.findings;
  const endpoints = project.endpoints;
  const action = box('tools', btn('Edit project', () => projectForm(project)), btn('↑ Import JSON', upload, 'primary'));
  page.append(link('← All projects', '#/projects', 'back'),
    box('title', box('', label('Revision  /  ' + project.revision), el('h1', {}, project.name)), action),
    el('nav', { 'aria-label': 'Project' }, nav.map(([key, title]) =>
      el('a', { href: path(key), 'aria-current': key === tab ? 'page' : null }, title))));
  if (tab === 'inventory') {
    page.append(box('line', heading('API inventory'), btn('+ Add endpoint', addEndpoint)));
    if (!endpoints.length) return page.append(empty('No endpoints yet', 'Add a route or import an OpenAPI file.', btn('Import JSON', upload)));
    const results = box('table');
    searchable(page, 'Search by method, path or source', results, query => {
      const matches = endpoints.filter(e => [e.method, e.path, e.origin, e.classification].join(' ').toLowerCase().includes(query));
      results.replaceChildren(...matches.map(e => box('row', tag(e.method), el('code', {}, e.path), tag(e.classification), el('small', {}, e.origin))));
      if (!matches.length) results.append(p('No matching endpoints.'));
    });
  } else if (tab === 'findings') {
    page.append(box('line', heading('Findings'), btn('+ Record finding', addFinding)));
    if (!findings.length) return page.append(empty('No findings recorded', 'Add a review item or import a Kestrel report.'));
    const results = box('table');
    searchable(page, 'Search by title, status or severity', results, query => {
      const matches = findings.filter(f => [f.title, f.status, f.severity, f.origin].join(' ').toLowerCase().includes(query));
      results.replaceChildren(...matches.map(f => box('row', tag(f.severity), box('', el('strong', {}, f.title),
        el('small', {}, f.origin)), tag(f.status), btn('Review', () => review(f)))));
      if (!matches.length) results.append(p('No matching findings.'));
    });
  } else if (tab === 'reports') {
    page.append(heading('Export report'), p('Download the current revision, API inventory, findings and recent review history. Keep exported files private.'),
      box('cards', ['json', 'md'].map(ext => el('a', { class: 'card', href: url + '/report.' + ext, download: true },
        box('line', label('↓ Download'), tag(ext)), heading(ext === 'md' ? 'Markdown report' : 'JSON snapshot'),
        p(ext === 'md' ? 'For sharing with your review team.' : 'For offline storage and importing records into another project.')))));
  } else if (tab === 'history') {
    page.append(heading('Project activity'), p('The latest 250 changes, newest first.'), timeline(project.history));
  } else {
    if (project.description) page.append(p(project.description));
    page.append(stats([['Endpoints', endpoints.length, path('inventory')], ['Unresolved', findings.filter(unresolved).length, path('findings')],
      ['Resolved', findings.filter(f => !unresolved(f)).length, path('findings')]]),
      box('actions split', btn('+ Add endpoint', addEndpoint), btn('+ Record finding', addFinding), link('Export report ↗', path('reports'))),
      box('line', heading('Recent activity'), link('View all →', path('history'))), timeline(project.history.slice(0, 5)),
      box('bottom', p('Based on imported documents and manual reviews. No live scanning.'), btn('Delete project', () => {
        modal('Delete project?', [p('This permanently deletes all inventory, findings and history in this project.'),
          field('confirm', 'Type the project name to confirm', { placeholder: project.name })], 'Delete permanently',
        async body => { await api(url + '/delete', { ...body, version: project.version }); go('#/projects', 'Project deleted.'); }, true);
      }, 'quiet')));
  }
}
function timeline(items) {
  return box('timeline', items.map(item => box('event', el('time', {}, when(item.created_at)),
    box('', el('strong', {}, item.action), p(item.detail)))));
}

async function render() {
  const current = ++epoch;
  closeModal();
  if (!session.authenticated) {
    renderAuth(root, api, finish, location.hash === '#/signup' ? 'signup' : 'login', googleAvailable());
    return;
  }
  if (location.hash === '#/account') {
    renderAccount(root, api, session, finish, () => go('#/projects'), googleAvailable());
    return;
  }
  const page = frame();
  const [, , id, tab = 'overview'] = location.hash.split('/');
  const valid = /^[a-f0-9-]{36}$/.test(id);
  page.append(p('Opening workspace…'));
  try {
    const data = await api(valid ? base + '/' + id : base);
    if (current !== epoch) return;
    page.replaceChildren();
    if (valid) projectView(page, data, tab);
    else projectList(page, data);
  } catch (err) {
    if (current === epoch) page.replaceChildren(empty('Could not load workspace', err.message, btn('Retry', render)));
  }
}
async function boot() {
  try { session = await api(auth + 'session'); await render(); }
  catch (err) { root.replaceChildren(box('ws page', empty('Service unavailable', err.message, btn('Retry', boot)))); }
}
window.addEventListener('hashchange', render);
window.addEventListener('pageshow', e => { if (e.persisted) boot(); });
boot();
