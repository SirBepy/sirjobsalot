// The job panel's views of what is stored about one job: the one thing to do next, the employer's mails with their
// safety checks, what was sent and the posting. No DOM here, so tests/test_board_pages.py runs it under node.
// Mail is untrusted: every string is escaped, nothing in a mail's text becomes a link, and the only outside links are
// the checked next-step link, the posting and the Gmail address.
(function (root) {
  const node = typeof module !== 'undefined';
  const { esc, safeUrl, outLink } = node ? require('./cards.js') : root.BoardCards;
  const { fmtDay } = node ? require('./applied.js') : root.BoardApplied;

  const VERDICTS = { fine: ['Looks fine', 'green'], careful: ['Be careful', 'amber'], scam: ['Likely scam', 'red'] };
  const BUTTONS = { mail: 'Open the link', finish: 'Open the posting', check: 'Open the posting' };
  const arrow = '<i class="ph ph-arrow-up-right" aria-hidden="true"></i>';

  const day = (s) => (/^\d{4}-\d\d-\d\d/.test(s || '') ? fmtDay(s.slice(0, 10)) : s || '');
  const gmail = (url) => (url && url.startsWith('https://mail.google.com/') ? outLink(url, 'link', `${arrow}Open the mail in Gmail`) : '');
  // An unknown word is treated as the worst one: a verdict that cannot be read must not look safe.
  const verdictOf = (v) => (Object.hasOwn(VERDICTS, v) ? v : 'scam');

  function verdictLine(v) {
    const [label, tone] = VERDICTS[verdictOf(v)];
    return `<div class="st verdict ${tone}"><i></i><span>${label}</span></div>`;
  }

  const why = (reasons) => (reasons.length ? `<ul class="why">${reasons.map((r) => `<li class="${esc(r.level)}">${esc(r.text)}</li>`).join('')}</ul>` : '');

  // The button for the next step. A likely scam gets no one-click button: the warning opens first, the link is inside.
  function action(step, bad) {
    const link = step.link;
    if (!link) return '';
    if (safeUrl(link.url) === '#') return '<p class="goes red">The address in the mail is not a web page, so there is no button for it.</p>';
    const proof = link.checked ? `<p class="goes">Claude checked it: ${esc(link.checked)}</p>` : '';
    const goes = `<p class="goes">Goes to <b>${esc(link.host)}</b></p>${proof}`;
    if (!bad) return outLink(link.url, 'act', `${esc(step.button || BUTTONS[step.kind] || 'Open')}${arrow}`) + goes;
    return '<div class="gate"><button type="button" class="act risk" data-gate aria-expanded="false">'
      + '<i class="ph ph-warning" aria-hidden="true"></i>Read the warning before opening</button>'
      + '<div class="fold" inert><div><div class="warnbox"><p>This looks like a scam. Do not type a password, a code, bank or ID details there, '
      + `and never pay. If in doubt, leave it closed.</p>${goes}${outLink(link.url, 'act ghost', `Open it anyway${arrow}`)}</div></div></div></div>`;
  }

  // The worst verdict among a step's mail and its link; '' when neither was scanned.
  function worstOf(step) {
    const checked = [step.verdict, step.link && step.link.verdict].filter(Boolean).map(verdictOf);
    return ['scam', 'careful', 'fine'].find((v) => checked.includes(v)) || '';
  }

  // The top block: the one thing to do for this job.
  function next(step) {
    if (!step) return '';
    const title = `<b>${esc(step.title)}</b>`;
    const detail = step.detail ? `<p>${esc(step.detail)}</p>` : '';
    if (step.kind === 'none' || step.kind === 'wait') return `<div class="next quiet">${title}${detail}</div>`;
    const link = step.link;
    const worst = worstOf(step);
    const due = step.due ? `<p class="by"><i class="ph ph-clock" aria-hidden="true"></i>By ${esc(day(step.due))}</p>` : '';
    const reasons = [...new Map([...step.reasons, ...((link && link.reasons) || [])]
      .filter((r) => r.level !== 'info').map((r) => [r.text, r])).values()];
    let safety = '';
    if (worst) {
      safety = verdictLine(worst) + (reasons.length ? why(reasons)
        : '<p class="goes">No warning signs found. Nothing was opened to check it.</p>');
    }
    const none = worst === 'scam' ? 'Likely scam, so there is no button. Press no link in that mail.' : 'No verified link, so there is no button.';
    const missing = step.kind === 'mail' && !link ? `<p class="goes">${none}</p>` : '';
    return `<div class="next ${worst}">${title}${due}${detail}${safety}${action(step, worst === 'scam')}${missing}${gmail(step.mail_link)}</div>`;
  }

  function linkList(links) {
    if (!links.length) return '';
    return `<div class="part"><small>Links in this mail, shown as text and never opened by the check</small><ul class="lk">${links.map((l) => {
      const flagged = l.verdict !== 'fine' ? ` <em class="${VERDICTS[verdictOf(l.verdict)][1]}">${VERDICTS[verdictOf(l.verdict)][0].toLowerCase()}</em>` : '';
      return `<li><b>${esc(l.host || 'no site')}</b>${flagged}<span class="url">${esc(l.url)}</span></li>`;
    }).join('')}</ul></div>`;
  }

  // One mail as a line that opens in place. The row's id and open state belong to the pane.
  function mail(m) {
    const verdict = verdictOf(m.scan.verdict), [label, tone] = VERDICTS[verdict];
    const flag = verdict === 'fine' ? '' : `<span class="due ${tone}">${label}</span>`;
    const files = m.attachments.length ? `<dt>Attached</dt><dd>${esc(m.attachments.join(', '))}</dd>` : '';
    const notes = m.scan.notes.map((n) => `<p class="hint">${esc(n)}</p>`).join('');
    const age = m.scan.looked_up ? '' : ' Domain ages were not looked up.';
    const body = m.text ? `<div class="mailtext">${esc(m.text)}</div>${m.truncated ? '<p class="hint">The stored text is cut short.</p>' : ''}`
      : '<p class="hint">Mail text: not stored.</p>';
    return `<button type="button" class="cph" aria-expanded="false"><span class="tx"><b>${esc(m.subject)}</b>`
      + `<small>${esc(m.from.replace(/\s*<[^>]*>\s*$/, '').replace(/^"|"$/g, '') || m.from)}, ${esc(day(m.received))}</small></span>${flag}</button>`
      + `<div class="fold" inert><div><div class="det"><dl><dt>From</dt><dd>${esc(m.from)}</dd><dt>Received</dt><dd>${esc(day(m.received))}</dd>${files}</dl>`
      + `${body}${gmail(m.gmail_link)}<div class="part"><small>Safety check, ${esc(day(m.scan.checked_on))}.${age}</small>${verdictLine(verdict)}`
      + `${why(m.scan.reasons)}${notes}</div>${linkList(m.scan.links)}</div></div></div>`;
  }

  function mailHead(job, mails) {
    if (!mails.length) return job.outcome === 'applied' ? '<h3>Mail</h3><p class="hint">No mail text is stored for this one.</p>' : '';
    return `<h3>Mail <span>${mails.length}</span></h3>`;
  }

  // Unlabelled clauses read as one list; a quoted answer keeps its question above it.
  function fields(list) {
    let out = '', open = false;
    for (const f of list) {
      if (!f.label && !open) { out += '<ul class="said">'; open = true; }
      if (f.label && open) { out += '</ul>'; open = false; }
      out += f.label ? `<div class="qa"><small>${esc(f.label)}</small><p>${esc(f.text)}</p></div>` : `<li>${esc(f.text)}</li>`;
    }
    return out + (open ? '</ul>' : '');
  }

  function sent(job, s) {
    if (job.outcome !== 'applied' && !s.answers.length) return '';
    const note = s.note ? `<p class="logged">${esc(s.note)}</p>` : '';
    const answers = s.answers.map((e) => `<div class="ans">${e.date ? `<small>Submitted answers, ${esc(day(e.date))}</small>` : '<small>Submitted answers</small>'}`
      + `${fields(e.fields)}</div>`).join('') || '<p class="hint">Answers and cover letter: not stored.</p>';
    return `<h3>What we sent</h3>${note}<dl><dt>CV</dt><dd>${s.cv ? esc(s.cv) : '<span class="unk">not stored</span>'}</dd></dl>${answers}`;
  }

  // What the employer valued that the owner should refresh (the owner's private apply notes "Brush up").
  const brush = (list) => (list.length
    ? `<h3>Brush up before they call</h3><ul class="said">${list.map((t) => `<li>${esc(t)}</li>`).join('')}</ul>` : '');

  function posting(p) {
    if (!p.text) return '';
    return `<p class="hint">Source: ${esc(p.source)}.</p><div class="desc">${esc(p.text)}</div>`
      + (p.cut ? '<p class="hint">Cut short here: open the posting for the rest.</p>' : '');
  }

  const problems = (list) => (list.length ? `<p class="goes red">${list.map(esc).join('<br>')}</p>` : '');
  const reading = '<div class="next quiet"><p>Reading what is stored...</p></div>';
  const failed = (message) => `<div class="next quiet"><p class="red">The stored details could not be read: ${esc(message)}</p>`
    + '<button type="button" class="btn" data-retry>Try again</button></div>';

  // Built once per job; the parts are then patched, so an update never closes what the owner has open.
  const skeleton = '<div id="jhead"></div><div id="jnext"></div><div id="jmailh"></div><div class="cplist" id="jmails"></div>'
    + '<div id="jreason"></div><div id="jsent"></div>'
    + '<div class="grp" id="jpgrp"><button type="button" class="grph" data-grp="posting" aria-expanded="false" disabled>'
    + '<span>Posting description <em id="jpnote"></em></span><i class="ph ph-caret-down" aria-hidden="true"></i></button>'
    + '<div class="fold" inert><div><div id="jpost"></div></div></div></div><div id="jfacts"></div>';

  const api = { VERDICTS, day, worstOf, next, mail, mailHead, sent, brush, posting, problems, reading, failed, skeleton };
  if (node) module.exports = api;
  else root.BoardDetail = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
