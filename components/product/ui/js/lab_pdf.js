// A small text-only PDF writer for the fixed local lab report. No network, images,
// scripts, embedded files, external fonts or raw run records enter the document.
import { handoffSections } from './lab_report.js';

const ascii = text => String(text ?? 'Not recorded')
  .replace(/[‘’]/g, "'").replace(/[–—]/g, '-').replace(/[^\x20-\x7e]/g, '?');
const literal = value => `(${ascii(value).replace(/[()\\]/g, '\\$&')})`;
const INK = '0.09 0.12 0.14';
const GREY = '0.25 0.30 0.32';
const GREEN = '0.10 0.28 0.20';

function lines(text, width) {
  const result = [];
  let line = '';
  for (let word of ascii(text).split(/\s+/)) {
    if (line && line.length + word.length + 1 > width) {
      result.push(line);
      line = '';
    }
    while (word.length > width) {
      result.push(word.slice(0, width));
      word = word.slice(width);
    }
    line += (line ? ' ' : '') + word;
  }
  return [...result, line];
}

function layout(report) {
  const pages = [];
  let y;
  function page() {
    pages.push([]);
    y = 752;
  }
  function block(role, texts) { pages.at(-1).push({ role, texts }); }
  page();
  block('H1', [['Synthetic lab report', 'Bold', 21, INK, 44, y]]);
  y -= 32;
  for (const [title, rows] of handoffSections(report)) {
    const heading = lines(title, 58);
    // Keep sections together whenever they fit. In particular, do not separate
    // a finding's evidence and retest from its title at the foot of a page.
    const rowSizes = rows.map(([key, value]) => 5 + 13 * Math.max(lines(key, 20).length, lines(value, 56).length));
    const room = Math.min(700, 6 + 17 * heading.length + rowSizes.reduce((sum, height) => sum + height, 0));
    if (y - room < 52) page();
    block('H2', heading.map((line, i) => [line, 'Bold', 13, GREEN, 44, y - 17 * i]));
    y -= 17 * heading.length + 6;
    for (const [label, value] of rows) {
      const left = lines(label, 20);
      const right = lines(value, 56);
      let first = true;
      while (left.length || right.length) {
        const n = Math.max(left.length, right.length);
        if (y - Math.min(n, 40) * 13 < 50) {
          page();
          block('H2', lines(`${title} (continued)`, 58).map((line, i) => [line, 'Bold', 13, GREEN, 44, y - 17 * i]));
          y -= 17 * lines(`${title} (continued)`, 58).length + 6;
        }
        const k = Math.min(n, Math.floor((y - 50) / 13));
        block('P', [
          ...(first ? left.splice(0, k) : ['Continued']).map((line, i) => [line, 'Bold', 9, GREY, 44, y - 13 * i]),
          ...right.splice(0, k).map((line, i) => [line, 'Body', 10, INK, 186, y - 13 * i]),
        ]);
        first = false;
        y -= 13 * k + 5;
      }
    }
    y -= 13;
  }
  return pages;
}

const textOp = ([text, font, size, color, x, y]) =>
  `BT /${font} ${size} Tf ${color} rg ${x} ${y} Td ${literal(text)} Tj ET\n`;
const ref = id => `${id} 0 R`;
const arr = ids => `[${ids.map(ref).join(' ')}]`;

export function labPdf(report) {
  const pages = layout(report);
  const objects = [null];
  const add = body => objects.push(body) - 1;
  const root = add(null);
  const tree = add(null);
  const tags = add(null);
  const structure = [];
  const parents = [];
  const body = add('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>');
  const bold = add('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>');
  const info = add('<< /Title (Kestrel synthetic laboratory report) /Creator (Kestrel) >>');
  const pageRefs = pages.map((blocks, index) => {
    const page = add(null);
    const children = [];
    let stream = '/Artifact BMC\n0.06 0.09 0.08 rg 0 778 595 64 re f\n0.78 1 0.08 rg 0 775 595 3 re f\n';
    stream += textOp(['K E S T R E L   /   ENGINEERING HANDOFF', 'Bold', 11, '0.78 1 0.08', 44, 805]);
    stream += textOp([`Page ${index + 1} of ${pages.length}`, 'Bold', 10, '1 1 1', 477, 805]);
    stream += textOp(['SYNTHETIC EVIDENCE     /     UNSIGNED LOCAL COPY     /     NO CUSTOMER DATA', 'Bold', 8, GREY, 44, 28]);
    stream += 'EMC\n';
    for (const [mcid, { role, texts }] of blocks.entries()) {
      stream += `/${role} <</MCID ${mcid}>> BDC\n${texts.map(textOp).join('')}EMC\n`;
      const tag = add(`<< /Type /StructElem /S /${role} /P ${ref(tags)} /Pg ${ref(page)} /K ${mcid} >>`);
      children.push(tag);
      structure.push(tag);
    }
    parents.push(`${index} ${arr(children)}`);
    const content = add(`<< /Length ${stream.length} >>\nstream\n${stream}endstream`);
    objects[page] = `<< /Type /Page /MediaBox [0 0 595 842] /Parent ${ref(tree)} /StructParents ${index} /Resources << /Font << /Body ${ref(body)} /Bold ${ref(bold)} >> >> /Contents ${ref(content)} >>`;
    return page;
  });
  objects[tags] = `<< /Type /StructTreeRoot /K ${arr(structure)} /ParentTree << /Nums [${parents.join(' ')}] >> >>`;
  objects[root] = `<< /Type /Catalog /Lang (en) /MarkInfo << /Marked true >> /ViewerPreferences << /DisplayDocTitle true >> /StructTreeRoot ${ref(tags)} /Pages ${ref(tree)} >>`;
  objects[tree] = `<< /Type /Pages /Count ${pages.length} /Kids ${arr(pageRefs)} >>`;
  // The output is deliberately ASCII-only, so character and byte offsets coincide.
  let pdf = '%PDF-1.7\n';
  let xref = `xref\n0 ${objects.length}\n0000000000 65535 f \n`;
  for (let i = 1; i < objects.length; i++) {
    xref += `${String(pdf.length).padStart(10, '0')} 00000 n \n`;
    pdf += `${i} 0 obj\n${objects[i]}\nendobj\n`;
  }
  return `${pdf}${xref}trailer\n<< /Size ${objects.length} /Root ${ref(root)} /Info ${ref(info)} >>\nstartxref\n${pdf.length}\n%%EOF\n`;
}
