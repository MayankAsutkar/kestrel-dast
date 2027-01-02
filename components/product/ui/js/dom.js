// Safe DOM construction. All text goes through text nodes; there is no
// innerHTML/outerHTML/insertAdjacentHTML anywhere in the UI (enforced by a
// test). Attributes are allowlisted and hrefs pass through safeHref().
import { safeHref } from './logic.js';

const TAGS = new Set([
  'a', 'article', 'button', 'code', 'dd', 'details', 'div', 'dl', 'dt', 'em', 'fieldset', 'form',
  'h1', 'h2', 'h3', 'h4', 'input', 'label', 'legend', 'li', 'ol', 'option', 'p', 'pre', 'section',
  'select', 'small', 'span', 'strong', 'summary', 'table', 'tbody', 'td', 'textarea', 'th', 'thead',
  'tr', 'ul', 'datalist', 'time',
]);
const ATTRS = new Set([
  'class', 'id', 'type', 'role', 'title', 'name', 'value', 'for', 'placeholder', 'min', 'max',
  'step', 'tabindex', 'colspan', 'scope', 'autocomplete', 'maxlength', 'pattern', 'required',
  'disabled', 'checked', 'selected', 'hidden', 'download', 'list', 'datetime', 'spellcheck', 'open',
  'inputmode', 'rel',
]);
const SVG_NS = 'http://www.w3.org/2000/svg';
const SVG_TAGS = new Set(['svg', 'g', 'line', 'rect', 'text', 'title', 'circle']);
const SVG_ATTRS = new Set(['class', 'viewBox', 'x', 'y', 'x1', 'y1', 'x2', 'y2', 'width', 'height', 'rx', 'r', 'cx', 'cy', 'role', 'tabindex', 'text-anchor', 'focusable']);

function append(el, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
}

export function h(tag, attrs, ...children) {
  if (!TAGS.has(tag)) throw new Error(`tag not allowed: ${tag}`);
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === 'on') {
      for (const [evt, fn] of Object.entries(value)) el.addEventListener(evt, fn);
    } else if (key === 'href') {
      el.setAttribute('href', safeHref(value));
    } else if (key === 'width') {
      el.style.width = `${Math.max(0, Math.min(100, Number(value) || 0))}%`;
    } else if (ATTRS.has(key) || key.startsWith('aria-') || key.startsWith('data-')) {
      el.setAttribute(key, value === true ? '' : String(value));
    } else {
      throw new Error(`attribute not allowed: ${key}`);
    }
  }
  append(el, children);
  return el;
}

export function svg(tag, attrs, ...children) {
  if (!SVG_TAGS.has(tag)) throw new Error(`svg tag not allowed: ${tag}`);
  const el = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined) continue;
    if (!SVG_ATTRS.has(key) && !key.startsWith('aria-')) throw new Error(`svg attr not allowed: ${key}`);
    el.setAttribute(key, String(value));
  }
  append(el, children);
  return el;
}

export function mount(target, ...children) {
  target.replaceChildren();
  append(target, children);
}

export function badge(text, cls) {
  return h('span', { class: `badge ${cls || 'b-muted'}` }, text);
}

export function alertBox(tone, title, detail) {
  return h('div', { class: `alert ${tone}`, role: tone === 'error' ? 'alert' : 'status' },
    h('strong', {}, title), detail ? h('span', {}, detail) : null);
}

export function kv(pairs) {
  return h('dl', { class: 'kv' }, pairs.flatMap(([k, v]) => [h('dt', {}, k), h('dd', {}, v)]));
}

export function table(headers, rows, caption) {
  return h('div', { class: 'tableWrap', tabindex: '0', role: 'region', 'aria-label': caption || 'Data table' },
    h('table', { 'aria-label': caption || null },
      h('thead', {}, h('tr', {}, headers.map((x) => h('th', { scope: 'col' }, x)))),
      h('tbody', {}, rows.length ? rows.map((r) => h('tr', {}, r.map((c) => h('td', {}, c))))
        : h('tr', {}, h('td', { colspan: headers.length, class: 'muted' }, 'No records returned.')))));
}
