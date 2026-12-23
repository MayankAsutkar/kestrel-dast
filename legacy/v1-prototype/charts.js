/* Tiny dependency-free SVG chart helpers (donut, bars, sparkline/line).
   No external libraries — safe for an offline live demo. */

function donut(el, segments, opts = {}) {
  // segments: [{label, value, color}]
  const size = opts.size || 150, stroke = opts.stroke || 22, r = (size - stroke) / 2;
  const cx = size / 2, cy = size / 2, C = 2 * Math.PI * r;
  const total = segments.reduce((s, x) => s + x.value, 0) || 1;
  let offset = 0;
  const arcs = segments.map(s => {
    const frac = s.value / total;
    const dash = `${frac * C} ${C - frac * C}`;
    const circle = `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${s.color}"
      stroke-width="${stroke}" stroke-dasharray="${dash}" stroke-dashoffset="${-offset * C}"
      transform="rotate(-90 ${cx} ${cy})" stroke-linecap="butt"/>`;
    offset += frac;
    return circle;
  }).join('');
  const centerVal = opts.centerVal != null ? opts.centerVal : total;
  const centerLbl = opts.centerLbl || '';
  el.innerHTML = `
    <svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}">
      <circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="var(--border)" stroke-width="${stroke}"/>
      ${arcs}
      <text x="${cx}" y="${cy - 2}" text-anchor="middle" font-size="26" font-weight="800" fill="var(--ink)">${centerVal}</text>
      <text x="${cx}" y="${cy + 16}" text-anchor="middle" font-size="10" fill="var(--muted2)" style="text-transform:uppercase;letter-spacing:.06em">${centerLbl}</text>
    </svg>`;
}

function legend(el, segments) {
  el.innerHTML = segments.map(s => `
    <div class="item"><span class="sw" style="background:${s.color}"></span>${s.label}
      <span class="val">${s.value}</span></div>`).join('');
}

function bars(el, rows, opts = {}) {
  // rows: [{label, value, color}]
  const max = opts.max || Math.max(1, ...rows.map(r => r.value));
  el.innerHTML = rows.map(r => `
    <div class="barRow">
      <div class="bl">${r.label}</div>
      <div class="barTrack"><div class="barFill" style="width:0%;background:${r.color}" data-w="${(r.value / max) * 100}"></div></div>
      <div class="bv">${r.value}</div>
    </div>`).join('');
  requestAnimationFrame(() => {
    el.querySelectorAll('.barFill').forEach(b => { b.style.width = b.dataset.w + '%'; });
  });
}

function line(el, points, opts = {}) {
  // points: array of numbers; draws a simple area+line sparkline
  const w = opts.width || 520, h = opts.height || 160, pad = 24;
  const n = points.length;
  if (n === 0) { el.innerHTML = ''; return; }
  const max = Math.max(...points), min = Math.min(...points, 0);
  const span = (max - min) || 1;
  const x = i => pad + (i * (w - 2 * pad)) / Math.max(1, n - 1);
  const y = v => h - pad - ((v - min) / span) * (h - 2 * pad);
  const pts = points.map((v, i) => `${x(i)},${y(v)}`).join(' ');
  const area = `${pad},${h - pad} ${pts} ${x(n - 1)},${h - pad}`;
  const dots = points.map((v, i) => `<circle cx="${x(i)}" cy="${y(v)}" r="3" fill="${opts.color || 'var(--brand)'}"/>`).join('');
  const grid = [0, 0.5, 1].map(f => {
    const gy = pad + f * (h - 2 * pad);
    return `<line x1="${pad}" y1="${gy}" x2="${w - pad}" y2="${gy}" stroke="var(--border)" stroke-width="1"/>`;
  }).join('');
  el.innerHTML = `
    <svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" preserveAspectRatio="none">
      ${grid}
      <polygon points="${area}" fill="${opts.fill || 'var(--brand-soft)'}"/>
      <polyline points="${pts}" fill="none" stroke="${opts.color || 'var(--brand)'}" stroke-width="2.5" stroke-linejoin="round"/>
      ${dots}
    </svg>`;
}

function knowledgeGraph(container, graph, opts = {}) {
  // graph: {nodes:[{id,label,type,x,y}], edges:[{from,to,label,violation}]}
  const W = container.clientWidth || 800, H = 440;
  const ICONS = { agency: '🏢', user: '👤', booking: '🎫', traveller: '🧳' };
  const pos = {};
  graph.nodes.forEach(n => pos[n.id] = { x: n.x * W, y: n.y * H });
  // edges as SVG lines
  const lines = graph.edges.map(e => {
    const a = pos[e.from], b = pos[e.to];
    const color = e.violation ? 'var(--crit)' : 'var(--border2)';
    const dash = e.violation ? 'stroke-dasharray="7 5"' : '';
    const wdt = e.violation ? 2.5 : 1.6;
    return `<line x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" stroke="${color}" stroke-width="${wdt}" ${dash}>
      ${e.violation ? '<animate attributeName="stroke-dashoffset" from="24" to="0" dur="0.7s" repeatCount="indefinite"/>' : ''}
    </line>`;
  }).join('');
  const edgeLabels = graph.edges.map(e => {
    const a = pos[e.from], b = pos[e.to];
    const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
    return `<div class="gedgelabel ${e.violation ? 'violation' : ''}" style="left:${mx}px;top:${my}px">${e.violation ? '⚠ ' : ''}${e.label}</div>`;
  }).join('');
  const nodes = graph.nodes.map(n => {
    const p = pos[n.id];
    return `<div class="gnode" style="left:${p.x}px;top:${p.y}px">
      <div class="gdot ${n.type}">${ICONS[n.type] || '●'}</div>
      <div class="glabel">${n.label}</div><div class="gtype">${n.type}</div>
    </div>`;
  }).join('');
  container.innerHTML = `
    <svg width="${W}" height="${H}" style="position:absolute;inset:0">${lines}</svg>
    ${edgeLabels}${nodes}`;
}

function gauge(el, value, max, opts = {}) {
  // half-circle gauge, value out of max
  const w = 180, h = 104, r = 74, cx = w / 2, cy = h - 6, stroke = 16;
  const frac = Math.min(value / max, 1);
  const C = Math.PI * r;
  const color = opts.color || 'var(--crit)';
  el.innerHTML = `
    <svg viewBox="0 0 ${w} ${h}" width="${w}" height="${h}">
      <path d="M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r} ${cy}" fill="none" stroke="var(--border)" stroke-width="${stroke}" stroke-linecap="round"/>
      <path d="M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r} ${cy}" fill="none" stroke="${color}" stroke-width="${stroke}"
        stroke-linecap="round" stroke-dasharray="${frac * C} ${C}"/>
      <text x="${cx}" y="${cy - 14}" text-anchor="middle" font-size="26" font-weight="800" fill="var(--ink)">${value}</text>
      <text x="${cx}" y="${cy + 2}" text-anchor="middle" font-size="10" fill="var(--muted2)">${opts.label || ''}</text>
    </svg>`;
}
