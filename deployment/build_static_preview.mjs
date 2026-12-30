import { copyFile, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const source = path.join(root, 'components/product/ui');
const output = path.join(root, '.integration-local/static-preview');
const assets = [
  'favicon.svg', 'bird-blueprint.svg',
  'css/landing.css', 'css/landing-extras.css', 'css/demo.css',
  'js/demo.js', 'js/landing-extras.js', 'js/three-bird.bundle.js', 'js/THREE-LICENSE.txt',
  'fonts/space-grotesk-400.woff2', 'fonts/space-grotesk-700.woff2',
  'fonts/jetbrains-mono-400.woff2', 'fonts/jetbrains-mono-700.woff2',
  'fonts/SPACE-GROTESK-LICENSE.txt', 'fonts/JETBRAINS-MONO-LICENSE.txt',
];

function staticHtml(html) {
  const result = html.replaceAll('href="/landing.html"', 'href="./index.html"')
    .replaceAll('href="/demo.html"', 'href="./demo.html"')
    .replaceAll('href="/#/login"', 'href="./demo.html"')
    .replaceAll('href="/favicon.svg"', 'href="./favicon.svg"')
    .replaceAll('href="/css/', 'href="./css/')
    .replaceAll('src="/js/', 'src="./js/')
    .replaceAll('Launch Console', 'Explore Demo')
    .replaceAll('Launch KESTREL', 'Explore Synthetic Demo')
    .replaceAll('Authenticated console', 'Read-only synthetic demo')
    .replaceAll('Security Console', 'Synthetic Demo')
    .replace('CHECKING ENVIRONMENT', 'STATIC SYNTHETIC DEMO')
    .replace('systemTag" id="siteStatus"', 'systemTag warning" id="siteStatus"')
    .replace('Explore isolated demo', 'Explore read-only demo')
    .replace('Every view in the console is built from real run data. Explore a preview below.', 'The preview below uses illustrative records. No live run data is loaded.')
    .replaceAll('Select a run in the authenticated console to view actual Controller records.', 'The read-only demo uses fixed synthetic records; no Controller connection is available.');
  if (/(?:href|src)="\/(?!\/)/.test(result)) throw new Error('Root-relative navigation in static page.');
  return result;
}

function staticCss(css) {
  return css.replaceAll("url('/fonts/", "url('../fonts/")
    .replaceAll("url('/bird-blueprint.svg')", "url('../bird-blueprint.svg')");
}

await rm(output, { recursive: true, force: true });
await mkdir(output, { recursive: true });
for (const asset of assets) {
  const destination = path.join(output, asset);
  await mkdir(path.dirname(destination), { recursive: true });
  if (asset.endsWith('.css')) {
    await writeFile(destination, staticCss(await readFile(path.join(source, asset), 'utf8')));
  } else {
    await copyFile(path.join(source, asset), destination);
  }
}

const landing = await readFile(path.join(source, 'landing.html'), 'utf8');
const demo = await readFile(path.join(source, 'demo.html'), 'utf8');
const landingScript = await readFile(path.join(source, 'js/landing.js'), 'utf8');
const boundary = landingScript.lastIndexOf('\nasync function updateEnvironment()');
if (boundary < 0 || !landingScript.trimEnd().endsWith('setInterval(updateEnvironment, 30000);')) {
  throw new Error('Landing status contract changed; review the static export.');
}
const publicScript = landingScript.slice(0, boundary) + '\n';
if (/\bfetch\s*\(|\/api\//.test(publicScript)) throw new Error('Operational API in static script.');
await writeFile(path.join(output, 'js/landing.js'), publicScript);
await writeFile(path.join(output, 'index.html'), staticHtml(landing));
await writeFile(path.join(output, 'demo.html'), staticHtml(demo));
console.log(`Built ${assets.length + 3} allowlisted public files in ${output}`);
