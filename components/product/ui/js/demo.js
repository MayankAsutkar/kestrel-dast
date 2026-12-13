const tabs = [...document.querySelectorAll('[data-demo-tab]')];
const panel = document.querySelector('#demoPanel');
const endpoints = [
  { method: 'GET', path: '/v1/bookings', type: 'active', evidence: 'Synthetic usage sample', revision: 'demo-r2' },
  { method: 'POST', path: '/v1/refunds/preview', type: 'unknown', evidence: 'Insufficient synthetic observations', revision: 'demo-r2' },
  { method: 'GET', path: '/internal/fares', type: 'shadow', evidence: 'Illustrative undocumented observation', revision: 'demo-r2' },
];

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function section(title, lead) {
  const root = node('section', 'demoView');
  root.append(node('h2', '', title), node('p', 'demoLead', lead));
  return root;
}

function renderOverview() {
  const root = section('A controlled workflow, in miniature.', 'Synthetic illustration · no Controller records are loaded on this page.');
  const cards = node('div', 'demoMetricGrid');
  for (const [label, value, note] of [
    ['REVISION', 'demo-r2', 'Illustrative deployment label'],
    ['RUN STATE', 'RECORDED EXAMPLE', 'Static demonstration only'],
    ['FINDING STATE', 'UNVERIFIED', 'No live vulnerability asserted'],
  ]) {
    const card = node('article', 'demoMetric'); card.append(node('small', '', label), node('strong', '', value), node('span', '', note)); cards.append(card);
  }
  const loop = node('ol', 'demoLoop');
  for (const stage of ['Detect', 'Learn', 'Plan', 'Execute', 'Verify', 'Triage', 'Report', 'Retest']) loop.append(node('li', '', stage));
  root.append(cards, node('h3', '', 'Illustrative security loop'), loop,
    node('p', 'demoCaveat', 'The stages describe the product model. This page does not report stage completion or execute work.'));
  return root;
}

function renderGraph() {
  const root = section('Relationship map', 'A small conceptual graph. Nodes and edges are synthetic, not discovered application data.');
  const graph = node('div', 'demoGraph');
  const links = node('div', 'demoGraphLinks', 'AGENCY A  →  BOOKING A-104  →  REFUND RULE');
  graph.append(links);
  const info = node('div', 'demoNodeInfo');
  for (const [label, category] of [['AGENCY A', 'ROLE'], ['BOOKING A-104', 'RESOURCE'], ['REFUND RULE', 'WORKFLOW']]) {
    const button = node('button', `demoGraphNode ${category.toLowerCase()}`);
    button.type = 'button'; button.setAttribute('aria-label', `Inspect synthetic ${category.toLowerCase()} ${label}`);
    button.append(node('small', '', category), node('strong', '', label));
    button.addEventListener('click', () => { info.textContent = `${label} · synthetic ${category.toLowerCase()} node. No live relationship is asserted.`; graph.querySelectorAll('button').forEach(item => item.setAttribute('aria-pressed', String(item === button))); });
    button.setAttribute('aria-pressed', 'false'); graph.append(button);
  }
  root.append(graph, info);
  return root;
}

function renderInventory() {
  const root = section('Synthetic API inventory', 'Classification examples only. Real inventory classification requires supporting observations.');
  const filter = document.createElement('select'); filter.setAttribute('aria-label', 'Filter synthetic API classification');
  for (const [value, label] of [['all', 'All classifications'], ['active', 'Active'], ['unknown', 'Unknown'], ['shadow', 'Shadow']]) {
    const option = document.createElement('option'); option.value = value; option.textContent = label; filter.append(option);
  }
  const wrap = node('div', 'tableWrap');
  const table = document.createElement('table'); table.setAttribute('aria-label', 'Synthetic endpoint inventory');
  const head = document.createElement('thead'); const tr = document.createElement('tr');
  for (const label of ['Method', 'Endpoint', 'Classification', 'Evidence note', 'Revision']) { const th = node('th', '', label); th.scope = 'col'; tr.append(th); }
  head.append(tr); const body = document.createElement('tbody'); table.append(head, body); wrap.append(table);
  function rows() {
    body.replaceChildren();
    for (const item of endpoints.filter(endpoint => filter.value === 'all' || endpoint.type === filter.value)) {
      const row = document.createElement('tr');
      for (const text of [item.method, item.path, item.type.toUpperCase(), item.evidence, item.revision]) row.append(node('td', text === item.path ? 'mono' : '', text));
      body.append(row);
    }
  }
  filter.addEventListener('change', rows); rows(); root.append(filter, wrap);
  return root;
}

function renderWarden() {
  const root = section('Safety decision example', 'Illustrative blocked pathway. This is not an actual Warden policy decision.');
  const decision = node('article', 'demoDecision');
  decision.append(node('span', 'demoDecisionGlyph', '⬡'), node('small', 'microLabel', 'SYNTHETIC POLICY EXAMPLE'),
    node('h3', '', 'Blocked at the safety boundary'),
    node('p', '', 'A conceptual operation is shown stopping before the target environment. No endpoint is contacted and no authorization is changed.'),
    node('code', '', 'EXAMPLE · scope_not_recorded'));
  root.append(decision); return root;
}

function renderEvidence() {
  const root = section('Evidence provenance', 'A visual walkthrough of how a finding should preserve traceability without overstating the result.');
  const pipeline = node('ol', 'demoEvidencePipeline');
  for (const [name, description] of [['Observation', 'A candidate behavior is recorded.'], ['Reference', 'A synthetic reference points to its source.'], ['Verification', 'A rule is evaluated against available evidence.'], ['State', 'The example remains unverified.']]) {
    const item = node('li', ''); item.append(node('strong', '', name), node('span', '', description)); pipeline.append(item);
  }
  root.append(pipeline, node('p', 'demoCaveat', 'Evidence body unavailable. Reference recorded. No live evidence is included.'));
  return root;
}

const renderers = { overview: renderOverview, graph: renderGraph, inventory: renderInventory, warden: renderWarden, evidence: renderEvidence };
function selectTab(index, focus = false) {
  const tab = tabs[index]; if (!tab) return;
  tabs.forEach((item, current) => { item.setAttribute('aria-selected', String(current === index)); item.tabIndex = current === index ? 0 : -1; });
  panel.setAttribute('aria-labelledby', tab.id);
  panel.replaceChildren(renderers[tab.dataset.demoTab]());
  if (focus) tab.focus();
}
tabs.forEach((tab, index) => {
  tab.addEventListener('click', () => selectTab(index));
  tab.addEventListener('keydown', event => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (index + (event.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length;
    selectTab(next, true);
  });
});
selectTab(0);
