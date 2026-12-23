// Run from repository root. No npm dependencies or runtime API.
import { mkdirSync, readFileSync, writeFileSync, lstatSync, existsSync, readdirSync } from 'node:fs';
import { dirname, join } from 'node:path';

const source = 'components/product/ui';
const output = 'dist';
const origin = process.env.KESTREL_CONSOLE_ORIGIN || '';
if (origin && (origin.length > 'https://'.length + 253
  || !/^https:\/\/(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/.test(origin)
  || new URL(origin).origin !== origin)) {
  throw Error('Use a bare HTTPS console origin without path, credentials or trailing slash.');
}
const consoleLink = origin ? origin + '/#/login' : '/unavailable.html';
const assets = [
  'favicon.svg', 'bird-blueprint.svg',
  'css/landing.css', 'css/landing-extras.css', 'css/demo.css',
  'js/landing.js', 'js/landing-extras.js', 'js/demo.js',
  'js/three-bird.bundle.js', 'js/THREE-LICENSE.txt',
  'fonts/SPACE-GROTESK-LICENSE.txt', 'fonts/JETBRAINS-MONO-LICENSE.txt',
  ...['space-grotesk', 'jetbrains-mono'].flatMap(f => [400, 700].map(w => 'fonts/' + f + '-' + w + '.woff2')),
];
const files = new Map();
for (const file of [...assets, 'landing.html', 'demo.html']) {
  const path = join(source, file);
  if (!lstatSync(path).isFile()) throw Error(path);
  for (let parent = dirname(path); parent !== '.'; parent = dirname(parent)) {
    if (!lstatSync(parent).isDirectory()) throw Error(parent);
  }
  files.set(file, readFileSync(path));
}
for (const file of ['landing.html', 'demo.html']) {
  const template = files.get(file).toString();
  if (!template.includes('href="/#/login"') || !template.includes('<html lang="en">')) {
    throw Error('Review public packaging for the new template: ' + file);
  }
  const html = template
    .replaceAll('href="/#/login"', 'href="' + consoleLink + '"')
    .replace('CHECKING ENVIRONMENT', 'PUBLIC SYNTHETIC DEMO')
    .replace('Agentic Real-Time DAST', 'Synthetic demonstration')
    .replaceAll(/Launch Console|Launch KESTREL|Security Console|Authenticated console/g,
      label => origin ? label : 'Console unavailable')
    .replace('<html lang="en">', '<html lang="en" data-public-demo>')
    .replace('[ AGENTIC REAL-TIME DAST ]', '[ PUBLIC SYNTHETIC DEMO ]')
    .replace('Every view in the console is built from real run data. Explore a preview below.',
      'Explore the console with synthetic run data.')
    .replace('Select a run in the authenticated console to view actual Controller records.',
      'Select a tab to explore the synthetic console preview.')
    .replace(/<p class="heroFoot">.*?<\/p>/, '<p class="heroFoot">' +
      (origin ? 'The operator console requires a demo token and may take a minute to start.'
        : 'The read-only demo is available without signing in.') + '</p>');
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
<a class="textLink" href="/">Home</a></div></main></html>`;
}
files.set('404.html', notice('Page not found', 'Return to the home page or explore the read-only demo.'));
if (!origin) files.set('unavailable.html', notice('Demo backend unavailable',
  'The operator console is not configured here. Explore the read-only demo without signing in.'));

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
