// Run from repository root. No npm dependencies or runtime API.
import { mkdirSync, readFileSync, writeFileSync, lstatSync, existsSync, readdirSync } from 'node:fs';
import { dirname, join } from 'node:path';

const source = 'components/product/ui';
const output = 'dist';
const origin = process.env.KESTREL_CONSOLE_ORIGIN || '';
if (origin && (!/^https:\/\/(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/.test(origin)
  || new URL(origin).origin !== origin)) {
  throw Error('Use a bare HTTPS console origin without path, credentials or trailing slash.');
}
const staging = process.env.KESTREL_PUBLIC_STAGING === '1';
if (staging && !origin) throw Error('Staging requires an approved console origin.');
const assets = [
  'favicon.svg', 'bird-blueprint.svg',
  'css/landing.css', 'css/landing-extras.css', 'css/demo.css', 'css/presentation.css',
  'js/landing.js', 'js/landing-extras.js', 'js/demo.js', 'js/presentation.js',
  'js/three-bird.bundle.js', 'js/THREE-LICENSE.txt',
  'fonts/SPACE-GROTESK-LICENSE.txt', 'fonts/JETBRAINS-MONO-LICENSE.txt',
  ...['space-grotesk', 'jetbrains-mono'].flatMap(f => [400, 700].map(w => 'fonts/' + f + '-' + w + '.woff2')),
];
const files = new Map();
for (const file of [...assets, 'landing.html', 'demo.html', 'presentation.html']) {
  const path = join(source, file);
  if (!lstatSync(path).isFile() || lstatSync(dirname(path)).isSymbolicLink()) throw Error(path);
  files.set(file, readFileSync(path));
}
for (const file of ['landing.html', 'demo.html']) {
  const html = files.get(file).toString()
    .replaceAll('href="/"', 'href="' + (origin ? origin + '/' : '/unavailable.html') + '"')
    .replace('CHECKING ENVIRONMENT', 'PUBLIC SYNTHETIC DEMO')
    .replace('Agentic Real-Time DAST', 'Synthetic demonstration')
    .replaceAll('Launch Console', origin ? 'Launch Console' : 'Console unavailable')
    .replace('<html lang="en">', '<html lang="en" data-public-demo>')
    .replace('[ AGENTIC REAL-TIME DAST ]', '[ PUBLIC SYNTHETIC DEMO ]')
    .replace('The live console uses authenticated Controller responses.', staging ? 'Mission Control requires enrollment. Execution remains blocked.' : 'The operator console uses a synthetic Controller.')
    .replace('Explore KESTREL <span>', 'Guided presentation <span>')
    .replace('class="limeButton" href="#capabilities"', 'class="limeButton" href="/presentation.html"')
    .replace(/<p class="heroFoot">.*?<\/p>/, '<p class="heroFoot">' +
      (staging ? 'Mission Control requires Google enrollment. Execution is blocked.' : origin ? 'Operator console may take a minute to wake. Retry if needed.' : 'Demo backend unavailable · Read-only tour available.') + '</p>');
  files.set(file, html);
}
files.set('index.html', files.get('landing.html'));
function notice(title, message) {
  return `<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>KESTREL · ${title}</title><link rel="icon" href="/favicon.svg">
<link rel="stylesheet" href="/css/landing.css">
<main class="section"><p class="microLabel">KESTREL / PUBLIC SYNTHETIC DEMO</p>
<h1>${title}</h1><p class="heroLead">${message}</p><div class="ctaRow">
<a class="limeButton" href="/demo.html">Explore demo</a>
<a class="outlineButton" href="/presentation.html">Guided presentation</a>
<a class="textLink" href="/">Home</a></div></main></html>`;
}
files.set('404.html', notice('Page not found', 'Choose a public demo below.'));
if (!origin) files.set('unavailable.html', notice('Demo backend unavailable',
  'The authenticated console is not configured here. Both public tours work without signing in.'));

// Reject leftovers instead of silently publishing them or deleting arbitrary directories.
if (existsSync(output)) {
  if (!lstatSync(output).isDirectory()) throw Error('Invalid output directory');
  for (const path of readdirSync(output, {recursive: true})) {
    const entry = lstatSync(join(output, path));
    if (entry.isDirectory() && ['css', 'js', 'fonts'].includes(path)) continue;
    if (!entry.isFile() || entry.nlink !== 1 || !files.has(path.replaceAll('\\', '/'))) {
      throw Error('Unexpected dist entry. Use a fresh build directory.');
    }
  }
}
for (const [file, data] of files) {
  const path = join(output, file);
  mkdirSync(dirname(path), {recursive: true});
  writeFileSync(path, data);
}
console.log('Packaged', files.size, 'public files. Console configured:', Boolean(origin));
