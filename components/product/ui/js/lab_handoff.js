// Downloads are generated from the selected redacted projection in the current tab.
// Only explicit operator actions can write to the local case ledger.
import { enc, get, post } from './api.js';
import { h, kv, mount } from './dom.js';
import { labPdf } from './lab_pdf.js';
import { labReport, handoffMarkdown, ticketDraft } from './lab_report.js';

const note = text => h('p', { class: 'small muted' }, text);
const action = (label, click) => h('button', { type: 'button', class: 'btn', on: { click } }, label);
const types = { pdf: 'application/pdf', md: 'text/markdown;charset=utf-8', json: 'application/json;charset=utf-8' };

function saveFile(documentBody, extension, reference) {
  const content = extension === 'pdf' ? labPdf(documentBody) :
    extension === 'md' ? handoffMarkdown(documentBody) : JSON.stringify(documentBody, null, 2);
  const url = URL.createObjectURL(new Blob([content], { type: types[extension] }));
  try {
    const link = document.createElement('a');
    link.href = url;
    link.download = `kestrel-${reference || 'lab'}.${extension}`;
    link.click();
  } finally {
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }
}

function download(label, build, format, status) {
  return action(label, () => {
    try {
      const projection = build();
      saveFile(projection, format, projection.ticket_id || projection.run_id);
      status.textContent = 'Download requested. Keep the exported evidence private.';
    } catch {
      status.textContent = 'Unable to build the handoff from these records. Refresh the view and retry.';
    }
  });
}

export function reportDownloads(item, data) {
  const build = () => labReport(item, data);
  const status = h('p', { class: 'small', role: 'status' });
  return h('section', { class: 'card labHandoff', 'data-card': 'Export report' },
    h('h2', {}, 'Export report'),
    note('Download a redacted snapshot of this revision. The files are unsigned. No report is sent outside the lab.'),
    h('div', { class: 'handoffActions' },
      download('Download PDF', build, 'pdf', status),
      download('Download JSON', build, 'json', status),
      download('Download Markdown', build, 'md', status)), status);
}

export function ticketPanel(finding, data) {
  if (typeof finding.finding_id !== 'string' || !/^[A-Za-z0-9_-]{1,128}$/.test(finding.finding_id))
    return note('A valid finding reference is required to open a local ticket.');
  const slot = h('div');
  const status = h('p', { class: 'small', role: 'status' });
  const endpoint = `/api/lab/tickets/${enc(finding.finding_id)}`;
  let pending = false;

  async function refresh(command) {
    if (pending) return;
    pending = true;
    slot.setAttribute('aria-busy', 'true');
    slot.querySelectorAll('button').forEach(button => { button.disabled = true; });
    status.textContent = command ? 'Saving the local record…' : 'Opening the local record…';
    try {
      const response = command ? await post(endpoint, { run_id: finding.run_id, action: command }) : await get(endpoint);
      if (!slot.isConnected) return;
      const ticket = response.data;
      if (!ticket || ticket.run_id !== finding.run_id || ticket.finding_id !== finding.finding_id)
        throw new Error('Changed observation');
      present(ticket);
      status.textContent = command ? 'Local record saved.' : '';
    } catch (error) {
      if (!slot.isConnected) return;
      mount(slot, action('Reload ticket', () => refresh()));
      status.textContent = error?.status === 403 ? 'The current role cannot update this ticket.' :
        'Could not confirm the ticket state. Reload it, or refresh the finding if the observation changed.';
    } finally {
      pending = false;
      slot.removeAttribute('aria-busy');
      slot.querySelector('button')?.focus({ preventScroll: true });
    }
  }

  function present(ticket) {
    const allowed = ticket.can_review === true;
    if (!ticket.ticket_id) {
      mount(slot, note('No local draft has been recorded for this finding.'),
        allowed ? action('Create local draft', () => refresh('draft')) : note('Only a lab operator can create a draft.'));
      return;
    }
    const build = () => ticketDraft(finding, data, ticket);
    const draft = build();
    const review = ticket.status === 'awaiting_review';
    const label = { draft: 'Draft', awaiting_review: 'Awaiting critical review', approved: 'Approved', rejected: 'Rejected' };
    const history = draft.recent_decisions.map(entry => h('li', {},
      `${entry.reviewed_at} · ${entry.reviewer_role} · ${entry.decision} · ${entry.run_id}`));
    mount(slot, kv([
      ['Ticket', h('span', { class: 'mono' }, draft.ticket_id)],
      ['Status', label[draft.status] || 'Unknown'],
      ['Observation', draft.finding.run_id],
      ['Suggested owner', draft.finding.owner ? `${draft.finding.owner} · illustrative lab assignment` : 'Unknown'],
      ['Acceptance criteria', draft.finding.acceptance_criteria],
    ]),
    review && !ticket.reviewable ? note('Accepted evidence is required for a decision on this observation.') : null,
    !allowed ? note('Read-only viewer. Only an authorized lab operator can record a review.') : null,
    h('div', { class: 'handoffActions' },
      download('Download ticket Markdown', build, 'md', status),
      allowed && review && ticket.reviewable ? [
        action('Approve draft', () => refresh('approve')),
        action('Reject draft', () => refresh('reject')),
      ] : null),
    history.length ? h('details', {}, h('summary', {}, 'Recent reviewer decisions'), h('ul', {}, history)) : null);
  }

  mount(slot, action('Open local ticket', () => refresh()));
  return h('section', { class: 'card labHandoff', 'data-card': 'Local ticket' },
    h('h2', {}, 'Local ticket'),
    note('One draft follows this finding across revisions. A decision applies to the displayed violation only. It cannot close the finding or authorize execution.'),
    slot, status);
}
