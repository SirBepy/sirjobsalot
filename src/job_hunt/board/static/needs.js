// "Needs you": the things only the owner can do, each with its link and a tick. Open ones in the order to do them (the
// file's order), the done ones folded away. The markup rules run under node in tests/test_board_pages.py.
(function (root) {
  const node = typeof module !== 'undefined';
  const { esc, outLink } = node ? require('./cards.js') : root.BoardCards;
  const A = node ? require('./applied.js') : root.BoardApplied;
  const TOP = 5; // the rest fold away, so the applications stay near the top of the page

  // A tick is put away and brought back like an archived job, so archive.js lays an unsaved one over what is read.
  const shape = (n) => ({ ...n, archived: !!n.done_on, archived_on: n.done_on });
  // After a save that failed: the line goes back, with its day when that is still known.
  const putBack = (n, archived) => Object.assign(n, { archived, archived_on: archived ? n.done_on : null });

  function row(n) {
    const done = n.archived;
    const mins = Number.isInteger(n.minutes) && n.minutes > 0 ? `~${n.minutes} min` : '';
    const under = done ? (n.archived_on ? `Done ${A.fmtDay(n.archived_on)}` : 'Done') : [mins, n.detail].filter(Boolean).join(' - ');
    const care = !done && n.caution
      ? `<em><i class="ph ph-warning" aria-hidden="true"></i><span><b>Be careful.</b> ${esc(n.caution)}</span></em>` : '';
    const link = !done && n.url
      ? outLink(n.url, 'visit', `<span>${esc(n.link_label || 'Open')}</span><i class="ph ph-arrow-up-right" aria-hidden="true"></i>`,
        ` aria-label="${esc(`${n.link_label || 'Open'}: ${n.title}`)}"`) : '';
    return `<button type="button" class="tick" data-tick="${esc(n.id)}" data-to="${done ? 0 : 1}" `
      + `aria-label="${esc(`${done ? 'Not done' : 'Mark done'}: ${n.title}`)}"><i class="ph ph-check" aria-hidden="true"></i></button>`
      + `<div class="tx"><b>${esc(n.title)}</b>${under ? `<span>${esc(under)}</span>` : ''}${care}</div>${link}`;
  }

  const SORTS = { quick: 'Quickest first', new: 'Newest first' };
  const byNewest = (a, b) => String(b.added_on || '').localeCompare(String(a.added_on || ''));
  // Quickest first: no estimate sorts last; ties, and the unestimated among themselves, go newest first.
  const inf = (n) => (Number.isInteger(n.minutes) && n.minutes > 0 ? n.minutes : Infinity);
  const byQuick = (a, b) => (inf(a) === inf(b) ? byNewest(a, b) : inf(a) < inf(b) ? -1 : 1);

  // The open lines split into the ones always shown and the folded rest, and the done ones, the latest first.
  function lists(items, sort = 'quick') {
    const line = (n) => ({ id: n.id, html: row(n), cls: n.archived ? 'need done' : 'need' });
    const open = items.filter((n) => !n.archived).sort(sort === 'new' ? byNewest : byQuick).map(line);
    const done = items.filter((n) => n.archived).sort((a, b) => String(b.archived_on).localeCompare(String(a.archived_on))).map(line);
    return { top: open.slice(0, TOP), rest: open.slice(TOP), done };
  }

  const group = (key, title) => `<div class="grp" id="need-${key}-grp"><button type="button" class="grph" data-grp="need-${key}" aria-expanded="false">`
    + `<span>${title} <em id="need-${key}-n"></em></span><i class="ph ph-caret-down" aria-hidden="true"></i></button>`
    + `<div class="fold" inert><div><div class="rows" id="need-${key}"></div></div></div></div>`;

  const switcher = `<div class="sortsw" role="group" aria-label="Sort Needs you">${Object.entries(SORTS)
    .map(([key, label]) => `<button type="button" data-sort="${key}" aria-pressed="false">${label}</button>`).join('')}</div>`;
  const skeleton = `<h2>Needs you <span id="needn"></span>${switcher}</h2><div class="listbox"><div class="rows" id="need-top"></div>`
    + '<p class="empty" id="need-none" hidden>Nothing needs you.</p>'
    + `<div class="needfolds">${group('rest', 'More')}${group('done', 'Done')}</div></div>`;

  // Built once, patched from then on: a fold stays as the owner left it.
  // The sort lives in memory only: a reload goes back to Quickest first.
  let sort = 'quick', last = null;
  function render(box, items, broken) {
    const UI = root.BoardUI, $ = (id) => document.getElementById(id);
    const first = !box.firstElementChild;
    last = [box, items, broken];
    if (first) {
      box.innerHTML = skeleton;
      box.addEventListener('click', (e) => {
        const b = e.target.closest('[data-sort]');
        if (!b || b.dataset.sort === sort) return;
        sort = b.dataset.sort;
        render(...last);
      });
    }
    for (const b of box.querySelectorAll('[data-sort]')) b.setAttribute('aria-pressed', String(b.dataset.sort === sort));
    const l = lists(items, sort), open = l.top.length + l.rest.length;
    UI.patch($('need-top'), l.top, !first);
    for (const key of ['rest', 'done']) {
      UI.patch($(`need-${key}`), l[key], !first);
      UI.setText($(`need-${key}-n`), l[key].length);
      $(`need-${key}-grp`).hidden = !l[key].length;
    }
    UI.setText($('needn'), open);
    $('needn').classList.toggle('none', !open);
    $('needn').hidden = broken && !open;
    UI.setText($('need-none'), empty(broken));
    $('need-none').hidden = open > 0;
    if (first) UI.flash(box);
  }

  // A list read with mistakes may be hiding lines, so an empty one never reads as "nothing".
  const empty = (broken) => (broken ? 'The list has a mistake and may be missing lines. The problem is named above.' : 'Nothing needs you right now. Anything only you can do will be listed here.');

  const api = { TOP, shape, putBack, row, lists, empty, render };
  if (node) module.exports = api;
  else root.BoardNeeds = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
