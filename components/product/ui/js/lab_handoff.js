// Downloads are generated from the selected redacted projection in the current tab.
// Only explicit operator actions can write to the local case ledger.
import { enc, get, post } from './api.js';
import { h, kv, mount } from './dom.js';
import { approvalStatus, canDownloadTicket, formatTime } from './logic.js';
import { labPdf } from './lab_pdf.js';
import { labReport, handoffMarkdown, ticketDraft } from './lab_report.js';

const note = text => h('p', { class: 'small muted' }, text);
const action = (label, click) => h('button', { type: 'button', class: 'btn', on: { click } }, label);
const types = { pdf: 'application/pdf', md: 'text/markdown;charset=utf-8', json: 'application/json;charset=utf-8' };

function saveFile(documentBody, extension, reference) {
  const content = extension === 'pdf' ? labPdf(documentBody) :
    extension === 'md' ? handoffMarkdown(documentBody) : JSON.stringify(documentBody, null, 2);
  saveBlob(new Blob([content], { type: types[extension] }), 'kestrel-' + (reference || 'lab') + '.' + extension);
}

function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  try {
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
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

// Returns the panel and whether it still matches a refreshed finding. A matching panel keeps its
// state, so a refresh never closes an open ticket or drops a typed note.
export function ticketPanel(finding, data) {
  if (typeof finding.finding_id !== 'string' || !/^[A-Za-z0-9_-]{1,128}$/.test(finding.finding_id))
    return { node: note('A valid finding reference is required to open a local ticket.'), matches: () => false };
  const slot = h('div');
  const status = h('p', { class: 'small', role: 'status' });
  const endpoint = '/api/lab/tickets/' + enc(finding.finding_id);
  const resource = '/api/lab/findings/' + enc(finding.finding_id);
  const title = h('h2', {});
  const notes = h('div');
  let current = finding;
  const updateTitle = () => {
    title.textContent = 'Human approval and local ticket · ' + approvalStatus(current).label;
    const history = current.review?.history;
    if (Array.isArray(history) && history.length) mount(notes, h('details', {},
      h('summary', {}, 'Reviewer notes'), h('ul', {}, history.filter(Boolean).map(row =>
        h('li', {}, formatTime(row.at), ' · ', row.run_id, ' · ', row.decision, ' · ', row.note || 'No note')))));
  };
  updateTitle();
  const reviewerNote = h('input', { type: 'text', maxlength: 500, 'aria-label': 'Reviewer note',
    placeholder: 'Reason required for rejection', autocomplete: 'off' });
  let pending = false;
  const observation = f => JSON.stringify([f.finding_id, f.run_id, f.status, f.severity, f.accepted, f.reviewable]);
  const matches = next => observation(next) === observation(finding)
    && (pending || JSON.stringify(next.review) === JSON.stringify(current.review));

  async function refresh(command) {
    if (pending) return;
    const reason = reviewerNote.value.trim();
    if (command === 'dismiss' && !reason) {
      status.textContent = 'A reviewer note is required for rejection.';
      reviewerNote.focus();
      return;
    }
    pending = true;
    slot.setAttribute('aria-busy', 'true');
    slot.querySelectorAll('button').forEach(button => { button.disabled = true; });
    status.textContent = command ? 'Saving the local record…' : 'Opening the local record…';
    try {
      if (command === 'confirm' || command === 'dismiss') {
        const { data: saved } = await post(resource + '/decision', { run_id: finding.run_id, decision: command, note: reason });
        if (saved?.run_id !== finding.run_id || saved.finding_id !== finding.finding_id
          || saved.review?.status !== (command === 'confirm' ? 'confirmed' : 'dismissed')) throw Error('Review not confirmed');
        current = saved;
        reviewerNote.value = '';
        updateTitle();
      }
      const response = command === 'draft' ? await post(endpoint, { run_id: finding.run_id, action: command }) : await get(endpoint);
      if (!slot.isConnected) return;
      const ticket = response.data;
      if (!ticket || ticket.run_id !== finding.run_id || ticket.finding_id !== finding.finding_id)
        throw new Error('Changed observation');
      status.textContent = command ? 'Local record saved.' : '';
      present(ticket);
    } catch (error) {
      if (!slot.isConnected) return;
      mount(slot, action('Reload ticket', () => refresh()));
      status.textContent = error?.status === 403 ? 'The current role cannot update this ticket.' :
        'Could not confirm the ticket state. Reload it, or refresh the finding if the observation changed.';
    } finally {
      pending = false;
      slot.removeAttribute('aria-busy');
      slot.querySelector('button, a')?.focus({ preventScroll: true });
    }
  }

  function present(ticket) {
    const allowed = ticket.can_review === true;
    const open = current.status === 'open';
    const permitted = canDownloadTicket(current, ticket);
    const link = permitted ? action('Download ticket Markdown', async () => {
      if (link.disabled || pending) return;
      link.disabled = true;
      status.textContent = 'Checking current ticket approval…';
      try {
        const response = await fetch(resource + '/ticket.md?run_id=' + enc(current.run_id), {
          credentials: 'same-origin', mode: 'same-origin', redirect: 'error', cache: 'no-store',
          headers: { Accept: 'text/markdown' }, signal: AbortSignal.timeout(10000),
        });
        if (response.status !== 200 || response.headers.get('content-type')?.split(';')[0].trim() !== 'text/markdown')
          throw Error('Ticket unavailable');
        const file = await response.blob();
        if (!file.size || !link.isConnected) throw Error('Ticket unavailable');
        saveBlob(file, 'kestrel-ticket-' + current.finding_id + '.md');
        status.textContent = 'Download requested. Keep the exported evidence private.';
      } catch {
        status.textContent = 'Ticket download unavailable. Refresh the finding and check approval.';
        mount(slot, action('Reload ticket', () => refresh()));
      } finally { link.disabled = false; }
    }) : null;
    if (!ticket.ticket_id) {
      if (open && ['confirmed', 'dismissed'].includes(current.review?.status)) {
        mount(slot, note('Prior decision recorded without a matching local ticket. Review the original evidence before proceeding.'));
        return;
      }
      mount(slot, note('No local draft has been recorded for this finding.'), link,
        allowed && open ? action('Create local draft', () => refresh('draft')) :
          note(open ? 'Only a lab operator can create a draft.' : 'Historical finding. Decision unavailable.'));
      return;
    }
    const draft = ticketDraft(current, data, ticket);
    const review = open && ['critical', 'high'].includes(current.severity) && ticket.status === 'awaiting_review'
      && (current.review === undefined || current.review?.status === 'waiting');
    const label = { draft: 'Draft', awaiting_review: 'Awaiting review', approved: 'Approved', rejected: 'Rejected' };
    const history = draft.recent_decisions.map(entry => h('li', {},
      `${entry.reviewed_at} · ${entry.reviewer_role} · ${entry.decision} · ${entry.run_id}`));
    const eligible = ticket.reviewable === true && current.reviewable !== false && current.accepted !== false;
    const mismatch = open && ((ticket.status === 'approved' && !permitted) ||
      (ticket.status === 'rejected' && current.review?.status !== 'dismissed') ||
      (ticket.status === 'awaiting_review' && !review));
    mount(slot, kv([
      ['Ticket', h('span', { class: 'mono' }, draft.ticket_id)],
      ['Status', mismatch ? 'Review state changed' : label[draft.status] || 'Unknown'],
      ['Observation', draft.finding.run_id],
      ['Suggested owner', draft.finding.owner ? `${draft.finding.owner} · illustrative lab assignment` : 'Unknown'],
      ['Acceptance criteria', draft.finding.acceptance_criteria],
    ]),
    mismatch ? note('The finding and its ticket disagree. Refresh the finding before continuing.') : null,
    review && !eligible ? note('Accepted evidence is required for a decision on this observation.') : null,
    !allowed ? note('Read-only viewer. Only an authorized lab operator can record a review.') : null,
    h('div', { class: 'handoffActions' }, link,
      allowed && review && eligible ? [
        reviewerNote, action('Approve draft', () => refresh('confirm')),
        action('Reject draft', () => refresh('dismiss')),
      ] : null),
    history.length ? h('details', {}, h('summary', {}, 'Recent reviewer decisions'), h('ul', {}, history)) : null);
  }

  mount(slot, action('Open local ticket', () => refresh()));
  return { matches, node: h('section', { class: 'card labHandoff', 'data-card': 'Local ticket' },
    title, notes,
    note('One draft follows this finding across revisions. A decision applies to the displayed violation only. It cannot close the finding or authorize execution.'),
    slot, status) };
}
