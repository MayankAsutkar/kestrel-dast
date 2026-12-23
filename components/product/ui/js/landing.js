// Promotional visualizations are explicitly illustrative. No mutation or target call lives here.
const publicDemo = document.documentElement.hasAttribute('data-public-demo');
const arch = [
  ['CONTROLLER', 'Durable orchestration, deployment tracking, security workflows, approvals and resource budgets.', 'Internal coordination'],
  ['DISCOVERY', 'Endpoint learning, role-aware application mapping, change analysis and API inventory.', 'Authorized observations'],
  ['VERIFICATION', 'Evidence evaluation, proof oracles, severity classification and revision-aware retesting.', 'Evidence contracts'],
  ['WARDEN', 'Independent safety enforcement, authorized scope, network restrictions, kill switches and audit controls.', 'Safety boundary for target interactions'],
  ['PRODUCT', 'A centralized command center for findings, reports, governance and operational visibility.', 'Authenticated Controller API']
];
const stages = [
  ['DETECT', 'Identify what changed.', 'Deployment and application changes establish the scope of the next security question.'],
  ['LEARN', 'Map application context.', 'Discover endpoints, roles, resources and business relationships from authorized data.'],
  ['PLAN', 'Select constrained tests.', 'Choose relevant checks within the available scope, policy and resource budget.'],
  ['EXECUTE', 'Route through the Warden.', 'Authorized operations pass through an independent safety gateway.'],
  ['VERIFY', 'Evaluate evidence.', 'Deterministic verification logic assesses the observed behavior and supporting evidence.'],
  ['TRIAGE', 'Remove noise.', 'Classify verification state and business impact without promoting unsupported claims.'],
  ['REPORT', 'Make findings actionable.', 'Package evidence references, affected rules and remediation guidance.'],
  ['RETEST', 'Check the newer revision.', 'Reevaluate eligible findings; a completed retest does not automatically mean resolved.']
];
const policies = [
  'Scope allowlists constrain which environments an authorized test may reach.',
  'Rate limits cap activity before the target receives a request.',
  'Human approval may be required for a specific plan digest before execution.',
  'Credential restrictions constrain which identity can be used for an operation.',
  'Resource budgets limit requests, model tokens and retries where applicable.',
  'An emergency halt can stop eligible work through the authenticated Controller workflow.',
  'Audit records preserve policy decisions and references for review.'
];
const previews = [
  ['Command Center', publicDemo ? 'Select a tab to explore the synthetic console preview.'
    : 'Select a run in the authenticated console to view actual Controller records.', ['RUN STATE', 'FINDINGS', 'WARDEN']],
  ['Findings', 'Verification states and evidence references are shown only when returned by the Controller.', ['VERIFICATION', 'SEVERITY', 'EVIDENCE']],
  ['Knowledge Graph', 'Operational relationships come from the selected run inventory snapshot.', ['NODES', 'EDGES', 'SOURCE']],
  ['API Inventory', 'Endpoint classifications follow the evidence in the selected inventory snapshot.', ['ENDPOINTS', 'REVISION', 'CLASS']],
  ['Warden', 'Approvals and audit integrity are read from authenticated Controller responses.', ['POLICY', 'APPROVAL', 'AUDIT']],
  ['Reports', 'JSON and Markdown exports are generated from the selected authenticated run.', ['RUN', 'SUMMARY', 'EXPORT']]
];
const storyCaptions = [
  '01 / THE APPLICATION · Structured modules define the security surface.',
  '02 / THE DEPLOYMENT · A newer revision changes the API surface.',
  '03 / THE INTELLIGENCE · Relevant relationships and rules receive attention.',
  '04 / THE PROOF · Evidence is evaluated before a verdict.',
  '05 / THE RETEST · A newer revision receives its own assessment.'
];

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const menu = $('.menuToggle');
menu?.addEventListener('click', () => {
  const open = menu.getAttribute('aria-expanded') !== 'true';
  menu.setAttribute('aria-expanded', String(open));
  $('#siteNav').classList.toggle('open', open);
});
$$('.siteNav a').forEach(a => a.addEventListener('click', () => {
  menu?.setAttribute('aria-expanded', 'false');
  $('#siteNav').classList.remove('open');
}));
const storySteps = $$('.storySteps article');
if (storySteps.length) {
  const setStory = index => {
    $('#storyModel').dataset.scene = String(index);
    $('#storyCaption').textContent = storyCaptions[index];
    storySteps.forEach((step, position) => step.classList.toggle('active', position === index));
  };
  setStory(0);
  const observer = new IntersectionObserver(entries => {
    const visible = entries.filter(entry => entry.isIntersecting).sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
    if (visible) setStory(Number(visible.target.dataset.scene));
  }, { threshold: [.25, .5, .75] });
  storySteps.forEach(step => observer.observe(step));
}

$$('[data-arch]').forEach(button => button.addEventListener('click', () => {
  const index = Number(button.dataset.arch);
  $$('[data-arch]').forEach(node => node.classList.toggle('isSelected', node === button));
  $('#archDetail').replaceChildren(
    Object.assign(document.createElement('span'), { className: 'microLabel', textContent: `${String(index + 1).padStart(2, '0')} / ${arch[index][0]}` }),
    Object.assign(document.createElement('p'), { textContent: arch[index][1] }),
    Object.assign(document.createElement('span'), { className: 'archBoundary', textContent: arch[index][2] })
  );
}));

$$('[data-stage]').forEach(button => button.addEventListener('click', () => {
  const index = Number(button.dataset.stage);
  window.dispatchEvent(new CustomEvent('kestrel-stage', { detail: index }));
  $$('[data-stage]').forEach(node => node.classList.toggle('active', node === button));
  $('#stageDetail').replaceChildren(
    Object.assign(document.createElement('span'), { className: 'microLabel', textContent: `${String(index + 1).padStart(2, '0')} / ${stages[index][0]}` }),
    Object.assign(document.createElement('h3'), { textContent: stages[index][1] }),
    Object.assign(document.createElement('p'), { textContent: stages[index][2] }),
    Object.assign(document.createElement('small'), { textContent: 'ILLUSTRATIVE WORKFLOW · NO ACTIVE EXECUTION' })
  );
}));
const orbital = $('.orbital');
if (orbital && !matchMedia('(prefers-reduced-motion: reduce)').matches && matchMedia('(min-width: 701px)').matches) {
  let cleanup = null;
  let loading = false;
  const lazyLoop = new IntersectionObserver(async entries => {
    if (!entries[0].isIntersecting) { cleanup?.(); cleanup = null; return; }
    if (cleanup || loading) return;
    loading = true;
    try {
      const { mountLifecycle } = await import('./three-bird.bundle.js');
      if (orbital.getBoundingClientRect().bottom > -100 && orbital.getBoundingClientRect().top < innerHeight + 100) cleanup = mountLifecycle(orbital);
    } catch {
      // Eight accessible stage controls and the CSS orbit remain in place.
    } finally { loading = false; }
  }, { rootMargin: '100px' });
  lazyLoop.observe(orbital);
}

$$('[data-policy]').forEach(button => button.addEventListener('click', () => {
  const index = Number(button.dataset.policy);
  $$('[data-policy]').forEach(node => node.classList.toggle('active', node === button));
  window.dispatchEvent(new CustomEvent('warden-policy', { detail: index }));
  $('#policyDetail').replaceChildren(
    Object.assign(document.createElement('span'), { textContent: 'ILLUSTRATIVE POLICY VIEW' }),
    Object.assign(document.createElement('p'), { textContent: policies[index] })
  );
}));

const wardenCore = $('.wardenCore');
if (wardenCore) {
  const states = document.createElement('div');
  states.className = 'wardenDemoStates';
  const label = document.createElement('span');
  label.textContent = 'ILLUSTRATIVE POLICY STATES';
  states.append(label);
  [['authorized', 'Authorized'], ['awaiting', 'Awaiting approval'], ['blocked', 'Blocked']].forEach(([value, title], index) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = title;
    button.dataset.state = value;
    button.setAttribute('aria-pressed', String(index === 0));
    button.addEventListener('click', () => {
      states.querySelectorAll('button').forEach(item => item.setAttribute('aria-pressed', String(item === button)));
      window.dispatchEvent(new CustomEvent('warden-demo-state', { detail: value }));
      $('#policyDetail').querySelector('span').textContent = `ILLUSTRATIVE POLICY VIEW · ${title.toUpperCase()}`;
    });
    states.append(button);
  });
  $('.safetyControls').after(states);
  if (!matchMedia('(prefers-reduced-motion: reduce)').matches && matchMedia('(min-width: 701px)').matches) {
    let cleanup = null;
    let loading = false;
    const lazyWarden = new IntersectionObserver(async entries => {
      if (!entries[0].isIntersecting) { cleanup?.(); cleanup = null; wardenCore.classList.remove('webglReady'); return; }
      if (cleanup || loading) return;
      loading = true;
      try {
        const { mountWarden } = await import('./three-bird.bundle.js');
        if (wardenCore.getBoundingClientRect().bottom > -100 && wardenCore.getBoundingClientRect().top < innerHeight + 100) cleanup = mountWarden(wardenCore);
      } catch {
        // The labelled gateway diagram remains usable without WebGL.
      } finally { loading = false; }
    }, { rootMargin: '100px' });
    lazyWarden.observe(wardenCore);
  }
}

$$('[data-preview]').forEach(button => button.addEventListener('click', () => {
  const index = Number(button.dataset.preview);
  $$('[data-preview]').forEach(node => node.setAttribute('aria-selected', String(node === button)));
  const panel = $('#previewContent');
  panel.replaceChildren();
  const label = document.createElement('span');
  label.className = 'microLabel';
  label.textContent = 'CONSOLE PREVIEW';
  const heading = document.createElement('h3');
  heading.textContent = previews[index][0];
  const cards = document.createElement('div');
  cards.className = 'previewCards';
  previews[index][2].forEach(item => {
    const card = document.createElement('div');
    const title = document.createElement('small');
    title.textContent = item;
    const value = document.createElement('b');
    value.textContent = 'SELECT RUN';
    card.append(title, value);
    cards.append(card);
  });
  const description = document.createElement('p');
  description.textContent = previews[index][1];
  panel.append(label, heading, cards, description);
}));

$('#apiFilter')?.addEventListener('change', event => {
  const value = event.target.value;
  $$('#apiRows tr').forEach(row => { row.hidden = value !== 'all' && row.dataset.class !== value; });
});

const graph = $('#graphScene');
function graphDescription(name) {
  const description = name.toUpperCase() + ' · Conceptual relationship in a synthetic application graph.';
  return publicDemo ? description : description + ' Open the console for actual inventory data.';
}
let graphScale = 1;
let graph3D = null;
const graph2DView = $('.graphViewport');
const graph3DView = document.createElement('div');
graph3DView.className = 'graph3DViewport';
graph3DView.hidden = true;
graph2DView?.after(graph3DView);
const graphToolbar = $('.graphToolbar div');
const graphSearch = document.createElement('input');
graphSearch.type = 'search';
graphSearch.placeholder = 'Search nodes';
graphSearch.setAttribute('aria-label', 'Search synthetic graph nodes');
graphToolbar?.prepend(graphSearch);
graphSearch.addEventListener('input', () => {
  const query = graphSearch.value.trim().toLowerCase();
  const node = $$('.graphNode').find(item => item.dataset.node.toLowerCase().includes(query));
  if (query && node) {
    if (graph3D) graph3D.select(node.dataset.node);
    node.classList.add('selected');
    $('#graphInspector').textContent = `${node.dataset.node.toUpperCase()} · Synthetic node selected from search.`;
  }
});
const graphToggle = document.createElement('button');
graphToggle.type = 'button';
graphToggle.textContent = '3D view';
graphToggle.setAttribute('aria-pressed', 'false');
graphToolbar?.append(graphToggle);
graphToggle.addEventListener('click', async () => {
  const opening = graph3DView.hidden;
  if (opening && !graph3D) {
    try {
      const { mountKnowledgeGraph } = await import('./three-bird.bundle.js');
      graph3D = mountKnowledgeGraph(graph3DView, name => {
        $$('.graphNode').forEach(node => node.classList.toggle('selected', node.dataset.node === name));
        $('#graphInspector').textContent = graphDescription(name);
      });
    } catch {
      $('#graphInspector').textContent = '3D view unavailable. The 2D graph remains available.';
      return;
    }
  }
  graph3DView.hidden = !opening;
  graph2DView.hidden = opening;
  if (!opening && graph3D) { graph3D.dispose(); graph3D = null; }
  graphToggle.textContent = opening ? '2D view' : '3D view';
  graphToggle.setAttribute('aria-pressed', String(opening));
});
function setGraphScale(value) {
  graphScale = Math.max(.7, Math.min(1.5, value));
  graph.style.transform = `scale(${graphScale})`;
}
$('#graphZoomIn')?.addEventListener('click', () => { if (graph3D && !graph3DView.hidden) graph3D.zoom(-.6); else setGraphScale(graphScale + .15); });
$('#graphZoomOut')?.addEventListener('click', () => { if (graph3D && !graph3DView.hidden) graph3D.zoom(.6); else setGraphScale(graphScale - .15); });
$('#graphReset')?.addEventListener('click', () => { if (graph3D && !graph3DView.hidden) graph3D.reset(); else setGraphScale(1); });
$$('.graphNode').forEach(node => {
  node.setAttribute('tabindex', '0');
  node.setAttribute('role', 'button');
  node.setAttribute('aria-label', `Inspect ${node.dataset.node}`);
  const select = () => {
    $$('.graphNode').forEach(other => other.classList.toggle('selected', other === node));
    $('#graphInspector').textContent = graphDescription(node.dataset.node);
  };
  node.addEventListener('click', select);
  node.addEventListener('keydown', event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); select(); } });
});

const bird = $('#birdStage');
if (bird && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
  $('.heroVisual')?.addEventListener('pointermove', event => {
    if (event.pointerType === 'touch') return;
    const rect = event.currentTarget.getBoundingClientRect();
    const x = (event.clientX - rect.left) / rect.width - .5;
    const y = (event.clientY - rect.top) / rect.height - .5;
    bird.style.transform = `rotateY(${x * 16}deg) rotateX(${-y * 12}deg)`;
  });
  $('.heroVisual')?.addEventListener('pointerleave', () => { bird.style.transform = ''; });
  if (matchMedia('(min-width: 701px)').matches) {
    let cleanup = null;
    let loading = false;
    const lazyBird = new IntersectionObserver(async entries => {
      if (!entries[0].isIntersecting) { cleanup?.(); cleanup = null; bird.classList.remove('webglReady'); return; }
      if (cleanup || loading) return;
      loading = true;
      try {
        const { mountBird } = await import('./three-bird.bundle.js');
        if (bird.getBoundingClientRect().bottom > -100 && bird.getBoundingClientRect().top < innerHeight + 100) cleanup = mountBird(bird);
      } catch {
        // The accessible SVG remains visible when WebGL or the local module fails.
      } finally { loading = false; }
    }, { rootMargin: '100px' });
    lazyBird.observe(bird);
  }
}

async function updateEnvironment() {
  const status = $('#siteStatus');
  try {
    const response = await fetch('/api/meta', { credentials: 'same-origin', cache: 'no-store' });
    if (!response.ok) throw new Error('meta unavailable');
    const body = await response.json();
    const meta = body.data;
    if (!meta || !meta.controller) throw new Error('meta malformed');
    const label = meta.product_mode === 'standalone'
      ? 'DEMO ENVIRONMENT'
      : !meta.controller.reachable ? 'CONTROLLER UNAVAILABLE'
      : !meta.controller.compatible || !meta.controller.health?.ready ? 'EXECUTION NOT READY'
      : 'SYSTEMS ONLINE';
    status.querySelector('span').textContent = label;
    status.className = `systemTag ${label === 'SYSTEMS ONLINE' ? 'good' : label === 'DEMO ENVIRONMENT' ? 'warning' : 'bad'}`;
  } catch {
    status.querySelector('span').textContent = 'STATUS UNAVAILABLE';
    status.className = 'systemTag bad';
  }
}
if (publicDemo) {
  $('#siteStatus').className = 'systemTag warning';
} else {
  updateEnvironment();
  setInterval(updateEnvironment, 30000);
}
