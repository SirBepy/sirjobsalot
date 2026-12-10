// The job list under the dashboard blocks: Applied, Not applied or Archived, search and filters, one entry per job. It
// is built once and patched from then on, so a new filter or a data update only moves what changed.
(function (root) {
  const J = BoardJobs, UI = BoardUI, Multi = BoardMulti;
  const PAGE = 50;
  const state = { data: null, filters: { ...J.NONE }, limit: PAGE, selected: null };
  const $ = (id) => document.getElementById(id);

  function skeleton() {
    const tab = (view, label, cls) => `<button type="button" class="tab${cls || ''}" data-view="${view}" aria-pressed="false">${label}<span></span></button>`;
    // "Clear filters" sits on the tab line, so showing it never moves the list.
    return `<nav class="tabs" id="tabs">${tab('applied', 'Applied')}${tab('not', 'Not applied')}${tab('archived', 'Archived', ' aside off')}`
      + '<button type="button" class="clear off" id="clear" inert>Clear<span class="long"> filters</span></button></nav>'
      + '<div class="tools"><label class="search"><i class="ph ph-magnifying-glass" aria-hidden="true"></i>'
      + '<input type="search" id="q" placeholder="Search company, role or reason" aria-label="Search" autocomplete="off"></label>'
      + Object.keys(J.MENUS).map(Multi.skeleton).join('') + '</div>'
      + '<div class="listbox"><div class="rows" id="rows"></div>'
      + '<p class="empty" id="none" hidden></p>'
      + '<div class="morebar"><span id="count" aria-live="polite"></span><button type="button" class="btn" id="moreb">Show 50 more</button></div></div>';
  }

  function paintControls() {
    const { jobs } = state.data, f = state.filters, n = J.tabCounts(jobs, f);
    // The Archived tab is there only once something has been put away; it keeps its place either way.
    const any = f.view === 'archived' || jobs.some((j) => j.archived);
    document.querySelectorAll('.tab').forEach((b) => {
      const on = b.dataset.view === f.view;
      b.classList.toggle('on', on);
      b.setAttribute('aria-pressed', on);
      UI.setText(b.querySelector('span'), n[b.dataset.view]);
      if (b.dataset.view === 'archived') {
        b.classList.toggle('off', !any);
        b.inert = !any;
      }
    });
    for (const key of Object.keys(J.MENUS)) Multi.paint(key, J.options(jobs, f, key));
    if ($('q').value !== f.q) $('q').value = f.q;
    const clean = J.clean(f);
    $('clear').classList.toggle('off', clean);
    $('clear').inert = clean;
  }

  function paintRows(animate) {
    const found = J.select(state.data.jobs, state.filters), list = found.slice(0, state.limit);
    UI.patch($('rows'), list.map((j) => ({ id: j.id, html: J.row(j, state.data.platforms), cls: `${J.rowClass(j)}${state.selected === j.id ? ' sel' : ''}` })), animate);
    UI.setText($('count'), found.length ? `${list.length} of ${found.length} ${found.length === 1 ? 'job' : 'jobs'}` : '');
    $('none').hidden = found.length > 0;
    const [title, help] = J.emptyNote(state.filters, state.data.jobs);
    $('none').innerHTML = `<b>${title}</b><span>${help}</span>`; // fixed wording, never job data
    $('moreb').hidden = found.length <= list.length;
  }

  // Draws into `box`; the first data builds the list, anything later patches it.
  function render(box, data) {
    state.data = data;
    const first = !$('rows');
    if (first) box.innerHTML = skeleton();
    paintControls();
    paintRows(!first);
    if (first) UI.flash(box);
  }

  function filter(change) {
    if (!state.data) return;
    Object.assign(state.filters, change);
    state.limit = PAGE;
    paintControls();
    paintRows(true);
  }

  function select(id) {
    state.selected = id;
    document.querySelectorAll('.row').forEach((el) => el.classList.toggle('sel', el.dataset.id === id));
  }

  const rowOf = (id) => id && document.querySelector(`#rows > .row:not([data-gone])[data-id="${CSS.escape(id)}"]`);

  // The job listed after `id` (before it, for the last one): where the eye goes once `id` leaves the list.
  function neighbour(id) {
    const here = [...document.querySelectorAll('#rows > .row:not([data-gone])')].map((el) => el.dataset.id);
    const at = here.indexOf(id);
    return at < 0 ? null : here[at + 1] || here[at - 1] || null;
  }

  // True when the click belonged to the list. A row click is reported to `open`.
  function click(e, open) {
    const hit = (s) => e.target.closest(s);
    const tab = hit('.tab'), row = hit('.row');
    if (tab) filter({ view: tab.dataset.view, status: null });
    else if (hit('#clear')) filter({ ...J.NONE, view: state.filters.view });
    else if (hit('#moreb')) { state.limit += PAGE; paintRows(true); }
    else if (row) open(row.dataset.id, row.querySelector('.t'));
    else return false;
    return true;
  }

  Multi.init((key) => state.filters[key], (key, sel) => filter({ [key]: sel }));
  document.addEventListener('input', (e) => { if (e.target.id === 'q') filter({ q: e.target.value }); });

  root.BoardTable = { state, render, filter, select, rowOf, neighbour, click };
})(globalThis);
