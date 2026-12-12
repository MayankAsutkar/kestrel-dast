// All examples in this module are static synthetic illustrations. No target request is made.
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
const endpoints = [
  { method: 'GET', path: '/v1/bookings', classification: 'ACTIVE', revision: 'R2', source: 'Observed usage', activity: 'Illustrative usage evidence' },
  { method: 'POST', path: '/v1/legacy/refund', classification: 'ZOMBIE', revision: 'R1', source: 'Reachability + inactivity', activity: 'Illustrative inactivity evidence' },
  { method: 'GET', path: '/internal/fares', classification: 'SHADOW', revision: 'R2', source: 'Observed / undocumented', activity: 'Illustrative observation evidence' },
  { method: 'PATCH', path: '/v1/tickets/{id}', classification: 'UNKNOWN', revision: 'R2', source: 'Insufficient evidence', activity: 'Not available' }
];
const city = document.querySelector('#cityStage');
const buildings = [...document.querySelectorAll('[data-city]')];
function selectEndpoint(index) {
  const item = endpoints[index];
  if (!item) return;
  buildings.forEach((building, position) => building.classList.toggle('isSelected', position === index));
  document.querySelector('#cityPath').textContent = `${item.method} ${item.path}`;
  document.querySelector('#cityClass').textContent = item.classification;
  document.querySelector('#cityRevision').textContent = item.revision;
  document.querySelector('#citySource').textContent = item.source;
  document.querySelector('#cityActivity').textContent = item.activity;
}
buildings.forEach((building, index) => building.addEventListener('click', () => selectEndpoint(index)));
const cityFilter = document.querySelector('#cityFilter');
cityFilter?.addEventListener('change', () => {
  const value = cityFilter.value;
  buildings.forEach(building => { building.hidden = value !== 'all' && !building.classList.contains(value); });
  const first = buildings.find(building => !building.hidden);
  if (first) selectEndpoint(Number(first.dataset.city));
  const tableFilter = document.querySelector('#apiFilter');
  if (tableFilter) { tableFilter.value = value; tableFilter.dispatchEvent(new Event('change')); }
});
document.querySelector('#apiFilter')?.addEventListener('change', event => {
  cityFilter.value = event.target.value;
  buildings.forEach(building => { building.hidden = event.target.value !== 'all' && !building.classList.contains(event.target.value); });
});
if (city && !reducedMotion.matches) {
  let drag = null;
  city.addEventListener('pointerdown', event => {
    if (event.target.closest('button')) return;
    drag = { x: event.clientX, rotation: Number(city.dataset.rotation || 0) };
    city.setPointerCapture(event.pointerId);
  });
  city.addEventListener('pointermove', event => {
    if (!drag) return;
    const rotation = Math.max(-25, Math.min(25, drag.rotation + (event.clientX - drag.x) / 8));
    city.dataset.rotation = String(rotation);
    city.style.setProperty('--city-rotation', `${rotation}deg`);
  });
  city.addEventListener('pointerup', () => { drag = null; });
}

const rules = [
  ['AGENT A', 'BOOKING A-104', 'AGENT B', 'BOOKING B-208', 'BOOKING OWNER = REQUESTING AGENCY', "A request from Agency B for Agency A's booking crosses an ownership boundary even when the HTTP request looks ordinary."],
  ['FARE ₹12,000', 'PAYMENT ₹12,000', 'FARE ₹8,000', 'PAYMENT ₹8,000', 'CHARGED AMOUNT = ACCEPTED FARE', 'A booking total and its accepted payment must preserve the fare invariant across workflow steps.'],
  ['PAID ₹12,000', 'REFUNDED ₹4,000', 'REQUEST ₹10,000', 'REMAINING ₹8,000', 'TOTAL REFUNDS ≤ AMOUNT PAID', 'A refund request is evaluated against the paid amount and already refunded value.']
];
document.querySelectorAll('[data-rule]').forEach(button => button.addEventListener('click', () => {
  const rule = rules[Number(button.dataset.rule)];
  document.querySelectorAll('[data-rule]').forEach(other => other.setAttribute('aria-pressed', String(other === button)));
  ['#ruleIdentity', '#ruleResource', '#ruleOtherIdentity', '#ruleOtherResource', '#ruleInvariant', '#ruleExplanation'].forEach((selector, index) => {
    document.querySelector(selector).textContent = rule[index];
  });
}));

const proof = [
  ['OBSERVATION', 'Capture a candidate behavior', 'An observed response is a question for verification, not a vulnerability finding.'],
  ['EVIDENCE', 'Organize traceable references', 'Relevant observations are linked to the revision, rule and reproducible evidence references.'],
  ['VERIFICATION', 'Evaluate the defined rule', 'Deterministic logic checks whether the evidence supports the claimed boundary violation.'],
  ['VERDICT', 'Assign a supported state', 'Confirmed, inconclusive, rejected and unsupported are distinct outcomes. Confidence alone cannot establish proof.']
];
document.querySelectorAll('[data-proof]').forEach(button => button.addEventListener('click', () => {
  const index = Number(button.dataset.proof);
  document.querySelectorAll('[data-proof]').forEach(other => other.setAttribute('aria-pressed', String(other === button)));
  document.querySelector('.proofDisplay').dataset.stage = String(index);
  document.querySelector('#proofStage').textContent = `${String(index + 1).padStart(2, '0')} / ${proof[index][0]}`;
  document.querySelector('#proofHeading').textContent = proof[index][1];
  document.querySelector('#proofDescription').textContent = proof[index][2];
}));

const budgetToggle = document.querySelector('#budgetToggle');
budgetToggle?.addEventListener('click', () => {
  const exhausted = budgetToggle.getAttribute('aria-pressed') !== 'true';
  budgetToggle.setAttribute('aria-pressed', String(exhausted));
  budgetToggle.textContent = exhausted ? 'Show available state' : 'Show exhausted state';
  document.querySelector('.budgetPanel').classList.toggle('isExhausted', exhausted);
  document.querySelector('#budgetStateHeading').textContent = exhausted ? 'Execution pauses at the boundary' : 'Allowance available';
  document.querySelector('#budgetStateText').textContent = exhausted
    ? 'The illustrative request allowance is exhausted. The pathway stops; no further operation is shown.'
    : 'The visual gauges illustrate separate request, token and retry limits.';
  document.querySelector('[data-budget="requests"] b').textContent = exhausted ? '100%' : '64%';
});

document.querySelectorAll('[data-arch]').forEach(button => button.addEventListener('click', () => {
  const index = Number(button.dataset.arch);
  document.querySelectorAll('.archModule').forEach((module, position) => module.classList.toggle('active', position === index));
  document.querySelector('#archExplorerScene').style.setProperty('--arch-focus', `${(index - 2) * -6}deg`);
}));
document.querySelector('.archModule')?.classList.add('active');

if (!reducedMotion.matches && matchMedia('(pointer:fine)').matches) {
  document.querySelectorAll('.feature').forEach(card => {
    card.addEventListener('pointermove', event => {
      const rect = card.getBoundingClientRect();
      const x = (event.clientX - rect.left) / rect.width;
      const y = (event.clientY - rect.top) / rect.height;
      card.style.setProperty('--spot-x', `${x * 100}%`);
      card.style.setProperty('--spot-y', `${y * 100}%`);
      card.style.setProperty('--tilt-x', `${(0.5 - y) * 5}deg`);
      card.style.setProperty('--tilt-y', `${(x - 0.5) * 5}deg`);
    });
    card.addEventListener('pointerleave', () => { card.style.removeProperty('--tilt-x'); card.style.removeProperty('--tilt-y'); });
  });
}
const footer = document.querySelector('.siteFooter');
const flight = document.querySelector('.flightTransition');
if (flight && !reducedMotion.matches) {
  const observer = new IntersectionObserver(entries => flight.classList.toggle('isVisible', entries[0].isIntersecting), { threshold: .4 });
  observer.observe(flight);
}
if (footer && !reducedMotion.matches) {
  const observer = new IntersectionObserver(entries => {
    footer.classList.toggle('footerVisible', entries[0].isIntersecting);
  }, { threshold: .15 });
  observer.observe(footer);
}
