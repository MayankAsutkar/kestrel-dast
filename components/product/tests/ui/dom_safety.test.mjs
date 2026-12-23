// Static + behavioural safety checks for the UI. Run: node --test tests/ui/
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const UI = join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'ui');

function files(dir) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((d) =>
    d.isDirectory() ? files(join(dir, d.name)) : [join(dir, d.name)]);
}

const SOURCES = files(UI).filter((f) => /\.(js|html)$/.test(f));

// ---------------------------------------------------------------- static

const BANNED = [
  [/\.innerHTML\b/, 'innerHTML'],
  [/\.outerHTML\b/, 'outerHTML'],
  [/insertAdjacentHTML/, 'insertAdjacentHTML'],
  [/document\.write/, 'document.write'],
  [/\beval\s*\(/, 'eval'],
  [/new\s+Function\s*\(/, 'new Function'],
  [/localStorage|sessionStorage|indexedDB/, 'persistent browser storage'],
  [/document\.cookie/, 'document.cookie'],
  [/setAttribute\(\s*['"](style|on\w+|src|srcdoc)['"]/, 'dangerous setAttribute'],
  [/createContextualFragment|DOMParser/, 'HTML parsing'],
  [/fetch\(\s*['"`]https?:/, 'cross-origin fetch'],
];

// Comments may *mention* banned APIs (to document why they are absent).
const stripComments = (src) => src.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '').replace(/<!--[\s\S]*?-->/g, '');

test('UI sources contain no unsafe sinks, storage or cross-origin calls', () => {
  assert.ok(SOURCES.length >= 6);
  for (const file of SOURCES) {
    const text = stripComments(readFileSync(file, 'utf8'));
    for (const [re, name] of BANNED) assert.ok(!re.test(text), `${name} found in ${file}`);
  }
});

test('index.html has no inline scripts, styles or event handlers', () => {
  const html = readFileSync(join(UI, 'index.html'), 'utf8');
  assert.ok(!/<script(?![^>]*\bsrc=)[^>]*>/i.test(html), 'inline script');
  assert.ok(!/<style/i.test(html), 'inline style element');
  assert.ok(!/\sstyle=/i.test(html), 'style attribute');
  assert.ok(!/\son[a-z]+=/i.test(html), 'inline event handler');
  assert.ok(/<script type="module" src="\/js\/boot\.js\?v=[a-z0-9-]+">/.test(html));
});

test('the bearer token input is never persisted by the UI', () => {
  const app = readFileSync(join(UI, 'js', 'app.js'), 'utf8');
  assert.match(app, /type: 'password'/);
  assert.match(app, /token\.value = ''/);
});

// ------------------------------------------------------- behavioural (fake DOM)

class FakeNode {
  constructor(kind, tag) {
    this.kind = kind;
    this.tagName = tag;
    this.attributes = {};
    this.children = [];
    this.listeners = {};
    this.style = {};
    this.data = '';
  }
  append(child) { this.children.push(child); }
  replaceChildren() { this.children = []; }
  setAttribute(k, v) { this.attributes[k] = v; }
  addEventListener(evt, fn) { this.listeners[evt] = fn; }
}
globalThis.Node = FakeNode;
globalThis.document = {
  createElement: (tag) => new FakeNode('element', tag),
  createElementNS: (_ns, tag) => new FakeNode('svg', tag),
  createTextNode: (text) => Object.assign(new FakeNode('text'), { data: text }),
};
const { h, svg, mount, table } = await import('../../ui/js/dom.js');

test('h() renders untrusted strings as text nodes, never markup', () => {
  const evil = '<img src=x onerror=alert(1)>';
  const el = h('p', {}, evil);
  assert.equal(el.children.length, 1);
  assert.equal(el.children[0].kind, 'text');
  assert.equal(el.children[0].data, evil);
});

test('h() enforces tag and attribute allowlists', () => {
  for (const tag of ['script', 'iframe', 'object', 'embed', 'img', 'style', 'link', 'meta', 'base']) {
    assert.throws(() => h(tag, {}), /tag not allowed/, tag);
  }
  for (const attr of ['onclick', 'onerror', 'style', 'src', 'srcdoc', 'formaction', 'target']) {
    assert.throws(() => h('div', { [attr]: 'x' }), /attribute not allowed/, attr);
  }
  assert.throws(() => svg('foreignObject', {}), /svg tag not allowed/);
  assert.throws(() => svg('rect', { onload: 'x' }), /svg attr not allowed/);
});

test('h() sanitises hrefs and clamps widths through CSSOM', () => {
  assert.equal(h('a', { href: 'javascript:alert(1)' }).attributes.href, '#/');
  assert.equal(h('a', { href: '#/scan?run=r1' }).attributes.href, '#/scan?run=r1');
  assert.equal(h('div', { width: 250 }).style.width, '100%');
  assert.equal(h('div', { width: 'abc' }).style.width, '0%');
  assert.equal(h('div', { width: 42 }).style.width, '42%');
});

test('mount replaces content and table shows an explicit empty state', () => {
  const root = new FakeNode('element', 'div');
  mount(root, 'a', null, false, ['b', ['c']]);
  assert.deepEqual(root.children.map((c) => c.data), ['a', 'b', 'c']);
  const t = table(['A'], []);
  const text = JSON.stringify(t, (k, v) => (k === 'listeners' ? undefined : v));
  assert.match(text, /No records returned\./);
});
