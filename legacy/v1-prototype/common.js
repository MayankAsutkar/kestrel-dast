/* Shared sidebar + helpers for every Kestrel page. */

const SEV_COLORS = { Critical: '#E5484D', High: '#F76B15', Medium: '#D9A200', Low: '#15A661' };
const CLASS_COLORS = { Active: '#15A661', Zombie: '#F76B15', Shadow: '#7A5BE0' };

const MARK_SVG = `<svg class="sbMark" viewBox="0 0 32 32" aria-hidden="true">
  <path d="M16 2 L28 9 V20 L16 30 L4 20 V9 Z" fill="none" stroke="currentColor" stroke-width="1.4" opacity=".45"/>
  <path d="M16 7 l7 4 -7 14 -7 -14 z" fill="currentColor"/></svg>`;

const NAV = [
  { href: 'index.html', key: 'overview', label: 'Overview', ic: '▚' },
  { href: 'scan.html', key: 'scan', label: 'Live Scan', ic: '◎' },
  { href: 'play.html', key: 'play', label: 'Attack Playground', ic: '⚔' },
  { href: 'findings.html', key: 'findings', label: 'Findings', ic: '⚑', badge: true },
  { href: 'graph.html', key: 'graph', label: 'Knowledge Graph', ic: '⬡' },
  { href: 'inventory.html', key: 'inventory', label: 'API Inventory', ic: '≡' },
  { href: 'audit.html', key: 'audit', label: 'Warden Audit', ic: '⛓' },
];

function renderSidebar(active, findingsCount) {
  const el = document.getElementById('sidebar');
  if (!el) return;
  el.innerHTML = `
    <a class="sbBrand" href="landing.html" style="text-decoration:none;color:inherit">${MARK_SVG}
      <div><div class="sbName">KESTREL <em>·</em></div><div class="sbTag">Mission Control</div></div>
    </a>
    <nav class="nav">
      ${NAV.map(n => `<a class="navLink ${n.key === active ? 'active' : ''}" href="${n.href}">
          <span class="ic">${n.ic}</span>${n.label}
          ${n.badge && findingsCount ? `<span class="badge">${findingsCount}</span>` : ''}
        </a>`).join('')}
    </nav>
    <div class="sbFoot"><span class="led"></span>Warden strict · scope locked<br>
      <span style="color:var(--muted2);font-size:10px">TBO Security Hackathon 2026</span></div>`;
}

async function getState() {
  const res = await fetch('/api/state');
  return res.json();
}

function el(id) { return document.getElementById(id); }

/* ---- shared page hero (landing-style) with subtle particle backdrop ---- */
function mountHero(mountId, opts) {
  const host = document.getElementById(mountId);
  if (!host) return;
  const accent = opts.accent ? ` <span class="grad">${opts.accent}</span>` : '';
  const stats = (opts.stats || []).map(s =>
    `<div class="heroStat"><div class="hn ${s.tone || ''}">${s.n}</div><div class="hl">${s.l}</div></div>`).join('');
  host.outerHTML = `
    <header class="pageHero">
      <canvas class="heroBg" id="heroBg"></canvas>
      <div class="pageHeroInner">
        <div class="heroTop">
          <div>
            <div class="eyebrow"><span class="led"></span>${opts.eyebrow}</div>
            <h1>${opts.title}${accent}</h1>
            ${opts.sub ? `<p class="sub">${opts.sub}</p>` : ''}
          </div>
          <div class="heroActions">${opts.actions || ''}</div>
        </div>
        ${stats ? `<div class="heroStats">${stats}</div>` : ''}
      </div>
    </header>`;
  const c = document.getElementById('heroBg');
  if (c && typeof heroCanvas2D === 'function') { try { heroCanvas2D(c); } catch (e) {} }
  // count-up animation on numeric hero stats
  document.querySelectorAll('.heroStat .hn').forEach(elm => {
    const txt = elm.textContent.trim();
    const m = txt.match(/^(\d+)/);
    if (!m) return;
    const target = parseInt(m[1]); const suffix = txt.slice(m[1].length);
    let i = 0; const steps = 18;
    const t = setInterval(() => {
      i++; elm.textContent = Math.round(target * i / steps) + suffix;
      if (i >= steps) { elm.textContent = target + suffix; clearInterval(t); }
    }, 26);
  });
}

/* ---- finding card (clickable) + slide-in detail drawer ---- */
let _stateCache = null;
function setStateCache(s) { _stateCache = s; }

function findingCardHTML(f) {
  return `
    <div class="fcard ${f.severity.toLowerCase()}" data-fid="${f.id}" role="button" tabindex="0">
      <div class="ftop"><span class="sev ${f.severity}">${f.severity.toUpperCase()}</span>
        <span class="tag">${f.class}</span><span class="tag">${f.invariant}</span>
        <span class="fkbis">KBIS <b>${f.kbis}</b></span></div>
      <h3>${f.id} — ${f.title}</h3>
      <div class="ladder">${f.ladder.map(x => `<span class="lstep">${x}</span>`).join('')}</div>
      <div class="fev">${f.evidence}</div>
      <div class="fmeta">owner: ${f.owner} · CVSS ${f.cvss} · <span class="openHint">click for proof &amp; replay →</span></div>
    </div>`;
}

function wireFindingCards(findings) {
  const map = {};
  findings.forEach(f => map[f.id] = f);
  document.querySelectorAll('.fcard[data-fid]').forEach(card => {
    const open = () => openDrawer(map[card.dataset.fid]);
    card.addEventListener('click', open);
    card.addEventListener('keydown', e => { if (e.key === 'Enter') open(); });
  });
}

function ensureDrawer() {
  if (document.getElementById('drawer')) return;
  const d = document.createElement('div');
  d.id = 'drawerWrap';
  d.innerHTML = `<div id="drawerScrim"></div><aside id="drawer"></aside>`;
  document.body.appendChild(d);
  document.getElementById('drawerScrim').addEventListener('click', closeDrawer);
}

function openDrawer(f) {
  ensureDrawer();
  const audit = (_stateCache && _stateCache.audit || []).filter(a => a.case_id && f.proof);
  const pr = f.proof || {};
  const reqBody = pr.request && pr.request.body ? `<div class="kv">body</div><pre>${JSON.stringify(pr.request.body, null, 2)}</pre>` : '';
  const reqHead = pr.request && pr.request.headers ? `<div class="kv">headers</div><pre>${JSON.stringify(pr.request.headers, null, 2)}</pre>` : '';
  document.getElementById('drawer').innerHTML = `
    <div class="dHead">
      <div><span class="sev ${f.severity}">${f.severity.toUpperCase()}</span>
        <span class="dKbis">KBIS ${f.kbis}</span></div>
      <button class="dClose" onclick="closeDrawer()">✕</button>
    </div>
    <h2 class="dTitle">${f.id} — ${f.title}</h2>
    <div class="dSub">${f.class} · ${f.invariant} · owner ${f.owner}${f.found_at != null ? ' · confirmed in ' + f.found_at + 's' : ''}</div>

    <div class="dLadder">${f.ladder.map(x => `<span class="lstep">${x}</span>`).join('')}</div>

    <div class="dSection">Impact</div>
    <p class="dText">${f.evidence}</p>

    <div class="dSection">Proof — attack request</div>
    <div class="proofBox">
      <div class="reqline"><span class="meth">${pr.request ? pr.request.method : ''}</span> ${pr.request ? pr.request.path : ''}</div>
      <div class="kv">identity</div><pre>${pr.request ? pr.request.identity : ''}</pre>
      ${reqHead}${reqBody}
    </div>

    <div class="dSection">Proof — server response</div>
    <div class="proofBox resp">
      <div class="statusline">HTTP ${pr.response ? pr.response.status : ''}</div>
      <pre>${pr.response ? JSON.stringify(pr.response.body, null, 2) : ''}</pre>
    </div>

    <div class="dSection">Replay</div>
    <div class="replayBox"><code>${pr.replay || 'kestrel replay ' + f.id}</code></div>

    <div class="dSection">Suggested fix</div>
    <p class="dText"><b style="color:var(--ok)">✓</b> ${f.fix}</p>

    <div class="dSection">CVSS 3.1</div>
    <div class="cvssBox">${f.cvss}</div>
  `;
  requestAnimationFrame(() => document.getElementById('drawerWrap').classList.add('open'));
}

function closeDrawer() {
  const w = document.getElementById('drawerWrap');
  if (w) w.classList.remove('open');
}
