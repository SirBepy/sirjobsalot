// Wires the page: reads the board, the applications and the "Needs you" list, draws the dashboard blocks, the job list
// and the side pane, and records decisions.
(function () {
  const A = BoardApplied, J = BoardJobs, P = BoardPlatforms, C = BoardComps, UI = BoardUI, Table = BoardTable, Pane = BoardPane, N = BoardNeeds;
  const $ = (id) => document.getElementById(id);
  const { esc, safeUrl } = BoardCards;
  const data = { board: null, applied: null, needs: null, home: null };
  const errors = { board: '', applied: '', needs: '' };
  const put = BoardArchive.create();
  const ticks = BoardArchive.create();
  // The reads an unsaved click has to be laid over: which overlay, and the list it covers.
  const overlaid = { applied: [put, (out) => out.jobs], needs: [ticks, (out) => (out.items = out.items.map(N.shape))] };
  let saving = Promise.resolve(); // saves go one at a time, so an Undo cannot overtake what it undoes
  // The catch keeps the queue usable: a rejected one would silently send none of the later saves.
  const queue = (work) => { saving = saving.then(work).catch((err) => toast(`Something went wrong, reload the page: ${err.message}`, true)); };

  function today() {
    const now = new Date();
    return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
  }

  // A failed read keeps what is on screen and says what went wrong.
  async function read(key, url, what) {
    const [overlay, listOf] = overlaid[key] || [];
    const turn = overlay ? overlay.begin() : 0;
    try {
      let res;
      try { res = await fetch(url); } catch (e) { throw new Error('the board server did not answer. Restart it and reload.'); }
      const out = await res.json();
      if (!res.ok) throw new Error(out.error || res.statusText);
      if (turn && !overlay.arrived(turn, listOf(out))) return;
      data[key] = out;
      errors[key] = '';
    } catch (err) { errors[key] = `${what} could not be read: ${err.message}`; }
    paint();
  }
  const readNeeds = () => read('needs', '/api/needs', 'The "Needs you" list');
  // The home folder decides only whether the first-run screen shows, so a failed read is not worth a banner: the board
  // then simply looks as it did before the screen existed.
  async function readHome() {
    try {
      const res = await fetch('/api/profile');
      if (res.ok) data.home = await res.json();
    } catch (e) { /* keeps what was there */ }
    paint();
  }
  const load = () => Promise.all([readNeeds(), read('board', '/api/board', 'The board'), read('applied', '/api/applied', 'The applications log'), readHome()]);

  function paintProblems() {
    const bad = [...new Set(['needs', 'board', 'applied'].flatMap((k) => (data[k] && data[k].problems) || []))];
    const failed = Object.values(errors).filter(Boolean);
    const box = $('problems');
    const list = bad.length ? `<b>${bad.length} data ${bad.length === 1 ? 'problem' : 'problems'}.</b> Skipped, fix the file:<ul>${bad.map((p) => `<li>${esc(p)}</li>`).join('')}</ul>` : '';
    box.hidden = !bad.length && !failed.length;
    UI.setHTML(box, failed.map((f) => `<p>${esc(f)}</p>`).join('') + list);
  }

  function cell(id, html) {
    const el = $(id), first = !el.dataset.drawn;
    if (!first) el.classList.add('still'); // the bars grow once; an update only fades
    UI.setHTML(el, html);
    if (first) UI.flash(el);
    el.dataset.drawn = '1';
  }

  // A block with no data yet keeps its title, so it says what is coming and its button has a name.
  const waiting = (id, key, title) => { $(id).innerHTML = `<div class="lab">${title}</div><div class="wait">${errors[key] ? 'Not loaded' : 'Reading...'}</div>`; };

  function paintCells() {
    const { board, applied } = data;
    if (applied) {
      cell('c-apps', A.cell(applied.entries, today()));
      cell('c-needs', J.needsCell(applied.jobs));
      cell('c-plats', P.cell(applied.platforms));
    } else {
      waiting('c-apps', 'applied', 'Applications');
      waiting('c-needs', 'applied', 'In your jobs');
      waiting('c-plats', 'applied', 'Platforms');
    }
    if (board) cell('c-comps', C.cell(board, new Date()));
    else waiting('c-comps', 'board', 'Competitions');
  }

  // A board nothing has filled yet says how it fills. It goes the moment anything is sent, listed or put on "Needs you",
  // and never shows while a read is missing or failed: an empty read would then look like an empty board.
  const WELCOME = '<h2 id="wtitle">Nothing here yet</h2><p>This page fills in as Claude works for you.</p><ul>'
    + '<li>Every job Claude considers is listed below, sent or skipped, with the reason.</li>'
    + '<li>Anything only you can do goes under Needs you.</li>'
    + '<li>Competitions and platforms open in the side panel.</li></ul>';
  function paintWelcome() {
    const { needs, applied } = data, box = $('welcome');
    const fresh = !!needs && !!applied && !Object.values(errors).some(Boolean) && !needs.items.length && !applied.entries.length && !applied.jobs.length;
    box.hidden = !fresh;
    if (fresh) UI.setHTML(box, WELCOME);
  }

  // A home folder still waiting for its interview: the lists would only show zeros, so the screen explains the next step
  // instead and everything else steps aside. A "Needs you" line, should one exist, stays.
  function paintFirstRun() {
    const first = !!data.home && data.home.state === 'empty';
    const box = $('firstrun');
    box.hidden = !first;
    document.querySelector('.main').classList.toggle('first', first);
    $('needsyou').hidden = first && !(data.needs && data.needs.items.length);
    if (first) UI.setHTML(box, BoardHome.firstRun(data.home));
    return first;
  }

  function mark() {
    const open = Pane.current();
    document.querySelectorAll('[data-cell]').forEach((el) => {
      const on = !!open && open.kind === el.dataset.cell;
      el.classList.toggle('on', on);
      el.setAttribute('aria-expanded', on);
    });
    Table.select(open && open.kind === 'job' ? open.id : null);
  }

  function paint() {
    paintProblems();
    if (paintFirstRun()) $('welcome').hidden = true;
    else paintWelcome();
    if (data.needs) N.render($('needsyou'), data.needs.items, !!data.needs.problems.length);
    paintCells();
    if (data.applied) Table.render($('jobs'), data.applied);
    else $('jobs').innerHTML = `<p class="empty">${errors.applied ? 'The job list could not be loaded.' : 'Reading the applications log...'}</p>`;
    Pane.refresh();
  }

  const hideToast = () => { const el = $('toast'); el.classList.remove('show'); el.inert = true; };

  // `undo`, when given, is offered as a button; the message then stays longer, and waits while the owner is on it.
  function toast(text, err, undo) {
    const el = $('toast');
    el.innerHTML = `<span>${esc(text)}</span>${undo ? '<button type="button" id="undo">Undo</button>' : ''}`;
    el.className = 'toast show' + (err ? ' err' : '') + (undo ? ' act-on' : '');
    el.inert = false;
    toast.undo = undo;
    toast.wait = err || undo ? 7000 : 3200;
    clearTimeout(toast.t);
    toast.t = setTimeout(hideToast, toast.wait);
  }
  const holdToast = () => clearTimeout(toast.t);
  const freeToast = () => { clearTimeout(toast.t); toast.t = setTimeout(hideToast, toast.wait); };
  for (const [kind, then] of [['mouseenter', holdToast], ['mouseleave', freeToast], ['focusin', holdToast], ['focusout', freeToast]]) {
    $('toast').addEventListener(kind, then);
  }

  // Everything drawn from the applications read, so a change to it shows everywhere at once.
  function save(job, archived) {
    const click = put.want(job.id, archived, today(), job.archived);
    put.lay(data.applied.jobs);
    paint();
    queue(async () => {
      try {
        const res = await fetch('/api/archive', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: job.id, company: job.company, role: job.role, date: job.date, archived }) });
        const out = await res.json();
        if (!res.ok) throw new Error(out.error || res.statusText);
        put.saved(job.id, click);
      } catch (err) {
        const back = put.failed(job.id, click), now = back && data.applied.jobs.find((j) => j.id === job.id);
        if (now) now.archived = back.archived;
        toast(`Not saved: ${err.message}`, true);
      }
      await load();
    });
  }

  // Keyboard focus goes to the archive button of `at` (a row or the button), or to the open tab when there is none.
  function focusOn(at) {
    const button = at && (at.matches('[data-archive]') ? at : at.querySelector('[data-archive]'));
    const target = button || $('jobs').querySelector('.tab.on');
    if (target) target.focus({ preventScroll: true });
  }

  // Archives or restores one job from its row or the pane. The list closes the gap; an open pane moves on to the next
  // job in the list, so the owner can go through them one after another, and Undo brings back both.
  function archive(button) {
    const id = button.dataset.archive, archived = button.dataset.to === '1';
    const job = data.applied.jobs.find((j) => j.id === id);
    if (!job) return;
    const open = Pane.current(), reading = !!open && open.kind === 'job' && open.id === id;
    const inPane = $('pane').contains(button), focused = document.activeElement === button;
    const next = Table.neighbour(id);
    save(job, archived);
    if (reading && next) Pane.show({ kind: 'job', id: next }, Table.rowOf(next).querySelector('.t'));
    if (focused) {
      const to = inPane ? $('pbody').querySelector('[data-archive]') : Table.rowOf(next);
      focusOn(to);
    }
    toast(`${archived ? 'Archived' : 'Restored'}: ${job.company}: ${job.role}`, false, () => {
      const back = data.applied.jobs.find((j) => j.id === id);
      if (!back) return;
      const inToast = $('toast').contains(document.activeElement);
      save(back, !archived);
      const row = Table.rowOf(id), now = Pane.current();
      if (reading && row && now && now.kind === 'job' && now.id === next) Pane.show({ kind: 'job', id }, row.querySelector('.t'));
      if (inToast) focusOn(row);
      hideToast();
    });
  }

  function saveTick(item, done) {
    const click = ticks.want(item.id, done, today(), item.archived);
    ticks.lay(data.needs.items);
    paint();
    queue(async () => {
      try {
        const res = await fetch('/api/needs', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: item.id, done }) });
        const out = await res.json();
        if (!res.ok) throw new Error(out.error || res.statusText);
        ticks.saved(item.id, click);
      } catch (err) {
        const back = ticks.failed(item.id, click), now = back && data.needs.items.find((n) => n.id === item.id);
        if (now) N.putBack(now, back.archived);
        toast(`Not saved: ${err.message}`, true);
      }
      await readNeeds();
    });
  }

  // Ticks a "Needs you" line off, or brings a done one back. Keyboard focus moves on to the next tick in the same list.
  function tick(button) {
    const id = button.dataset.tick, done = button.dataset.to === '1';
    const item = data.needs.items.find((n) => n.id === id);
    if (!item) return;
    const row = button.closest('.need'), list = row.parentElement, focused = document.activeElement === button;
    const near = [row.nextElementSibling, row.previousElementSibling].find((el) => el && !el.dataset.gone);
    const nextId = near && near.dataset.id;
    saveTick(item, done);
    if (focused) {
      const to = [...list.children].find((el) => el.dataset.id === nextId && !el.dataset.gone) || $('need-top').querySelector('.need:not(.gone)');
      if (to) to.querySelector('.tick').focus({ preventScroll: true });
    }
    toast(`${done ? 'Done' : 'Back on the list'}: ${item.title}`, false, () => {
      const back = data.needs.items.find((n) => n.id === id);
      if (back) saveTick(back, !done);
      hideToast();
    });
  }

  const said = (status, name, note) => (status === 'apply' ? `Apply recorded: ${name}, ${note}` : status === 'later' ? `Later: ${name}` : `Rejected: ${name}`);

  // Runs one decision with its buttons held, then reads both sources again so every block says what is true now.
  async function decide(button) {
    const box = button.closest('.btns'), status = button.dataset.s;
    let id, name;
    if (box.dataset.job) {
      const job = data.applied.jobs.find((j) => j.id === box.dataset.job);
      id = job.board_id;
      name = `${job.company}: ${job.role}`;
    } else {
      const item = C.lists(data.board).open.find((i) => i.id === box.dataset.comp);
      id = item.id;
      name = item.name;
      // Opened before the first await: a tab asked for later no longer counts as the owner's click and gets blocked.
      if (status === 'apply' && safeUrl(item.url) !== '#') window.open(item.url, '_blank', 'noopener,noreferrer');
    }
    const held = [...box.querySelectorAll('button')], focused = box.contains(document.activeElement);
    held.forEach((b) => { b.disabled = true; });
    try {
      const res = await fetch('/api/decision', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id, status }) });
      const out = await res.json();
      if (!res.ok) throw new Error(out.error || res.statusText);
      toast(said(status, name, out.note));
      await load();
    } catch (err) {
      toast(`Not saved: ${err.message}`, true);
    }
    held.forEach((b) => { b.disabled = false; });
    // Only focus that fell away with the buttons is put back: anywhere the owner has moved it since stays.
    if (focused && (document.activeElement === document.body || box.contains(document.activeElement))) Pane.refocus(box, status);
  }

  // A "Needs you" line shows exactly those jobs in the list.
  function need(i) {
    Table.filter(J.needFilter(i));
    const tabs = $('tabs');
    if (tabs && tabs.getBoundingClientRect().top > innerHeight * 0.7) tabs.scrollIntoView({ behavior: UI.calm.matches ? 'auto' : 'smooth', block: 'start' });
  }

  document.addEventListener('click', (e) => {
    if (e.target.closest('a')) return; // a link only opens
    const hit = (s) => e.target.closest(s);
    const choice = hit('.btns [data-s]'), line = hit('[data-need]'), block = hit('[data-cell]'), away = hit('[data-archive]'), off = hit('[data-tick]');
    if (BoardHome.act(e, toast)) return;
    if (off) tick(off);
    else if (away) archive(away);
    else if (hit('#undo')) { const undo = toast.undo; toast.undo = null; if (undo) undo(); }
    else if (choice) decide(choice);
    else if (line) need(+line.dataset.need);
    else if (block) { if (block.dataset.drawn) Pane.toggle({ kind: block.dataset.cell }, block); }
    else if (!Pane.click(e)) Table.click(e, (id, from) => Pane.toggle({ kind: 'job', id }, from));
  });

  Pane.init(() => data, mark);
  $('today').textContent = new Date().toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' });
  paint();
  load();
  // The app's window can stay open all day: coming back to it reads again, and a run's new "Needs you" lines show up
  // within a minute either way. Both patch in place.
  let lastRead = Date.now();
  addEventListener('focus', () => { if (Date.now() - lastRead > 15000) { lastRead = Date.now(); load(); } });
  setInterval(() => { if (!document.hidden) readNeeds(); }, 60000);
})();
