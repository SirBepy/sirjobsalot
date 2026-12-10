// The side pane next to the list: one job, the platforms or the competitions.
(function (root) {
  const J = BoardJobs, D = BoardDetail, P = BoardPlatforms, C = BoardComps, T = BoardTimer, UI = BoardUI;
  const $ = (id) => document.getElementById(id);
  const TITLES = { job: 'Job', plats: 'Platforms', comps: 'Competitions you can enter' };
  const overlay = matchMedia('(max-width: 980px)'); // as in board.css: below this the pane covers the page
  const covers = matchMedia('(max-width: 440px)'); // the pane is then as wide as the window, as in board.css
  const comps = { expanded: new Set(), hideBanned: false };
  // What the server said about each job opened, so reopening one draws at once; and the mails the owner opened or closed.
  const details = new Map(), mailOpen = new Map(), asking = new Set(), again = new Set();
  let open = null, opener = null, source = null, changed = () => {};

  // A page wholly hidden behind the pane takes no focus either.
  const cover = () => { document.querySelector('.main').inert = !!open && covers.matches; };
  covers.addEventListener('change', cover);

  // `data` returns {board, applied}; `onChange` runs after the pane opens, switches or closes.
  function init(data, onChange) {
    source = data;
    changed = onChange;
  }

  function compsSkeleton() {
    const group = (key, title) => `<div class="grp"><button type="button" class="grph" data-grp="${key}" aria-expanded="false">`
      + `<span>${title} <em id="n-${key}"></em></span><i class="ph ph-caret-down" aria-hidden="true"></i></button>`
      + `<div class="fold" inert><div><div class="cplist" id="cp-${key}"></div></div></div></div>`;
    return '<label class="chk" id="banrow"><input type="checkbox" id="hideban"><span>Hide the ones that ban AI (<span id="n-ban"></span>)</span></label>'
      + '<div class="cplist" id="cp-open"></div><p class="empty" id="cp-none" hidden></p>'
      + group('picked', 'You picked') + group('rejected', 'You rejected') + '<div id="cp-notes"></div>'
      + '<p class="hint">Prizes first, then prize unknown, then no prize; each group by date. Dates, prizes and rules are what the source page states, with the day Claude checked it.</p>'
      + '<p class="hint">Apply opens the competition\'s page and records that you want this one, Reject means never, Later holds it. Nothing is sent: entering is yours to do on that page.</p>';
  }

  function expose(el) {
    const on = el.classList.contains('open');
    el.querySelector('.cph').setAttribute('aria-expanded', on);
    el.querySelector('.fold').inert = !on;
  }

  function paintList(id, items, animate) {
    const now = new Date(), box = $(id);
    UI.patch(box, items.map((it) => ({ id: it.id, html: C.row(it, now), cls: `cp${comps.expanded.has(it.id) ? ' open' : ''}` })), animate);
    box.querySelectorAll(':scope > .cp:not([data-gone])').forEach(expose);
  }

  function drawComps(body, board, animate) {
    if (body.dataset.kind !== 'comps') {
      body.innerHTML = compsSkeleton();
      body.dataset.kind = 'comps';
      animate = false;
    }
    const l = C.lists(board);
    const shown = l.open.filter((i) => !comps.hideBanned || i.ai_rule !== 'banned');
    $('hideban').checked = comps.hideBanned;
    $('banrow').hidden = !l.banned;
    UI.setText($('n-ban'), l.banned);
    paintList('cp-open', shown, animate);
    $('cp-none').hidden = shown.length > 0;
    $('cp-none').textContent = l.open.length ? 'Every open one bans AI.' : 'Nothing is waiting for your decision.';
    for (const key of ['picked', 'rejected']) {
      paintList(`cp-${key}`, l[key], animate);
      UI.setText($(`n-${key}`), l[key].length);
      body.querySelector(`[data-grp="${key}"]`).disabled = !l[key].length;
    }
    UI.setHTML($('cp-notes'), l.notes.map((n) => `<p class="hint"><i class="ph ph-eye-slash" aria-hidden="true"></i> ${BoardCards.esc(n)}</p>`).join(''));
    tick();
  }

  function drawJob(body, job, platforms, animate) {
    const kind = `job:${job.id}`;
    if (body.dataset.kind !== kind) {
      body.innerHTML = D.skeleton;
      body.dataset.kind = kind;
      for (const id of ['jnext', 'jmailh', 'jsent', 'jpost']) UI.setHTML($(id), ''); // so what arrives later fades in
      $('jpgrp').hidden = true;
      animate = false;
    }
    UI.setHTML($('jhead'), J.head(job));
    UI.setHTML($('jreason'), J.reason(job));
    UI.setHTML($('jfacts'), J.facts(job, platforms));
    const got = details.get(job.id);
    if (!got || !got.data) {
      UI.setHTML($('jnext'), got && got.error ? D.failed(got.error) : D.reading);
      return;
    }
    const d = got.data;
    UI.setHTML($('jnext'), D.next(d.next) + D.brush(d.sent.brush_up) + D.problems(got.error ? [...d.problems, got.error] : d.problems));
    UI.setHTML($('jmailh'), D.mailHead(job, d.mails));
    // The newest mail starts open; what the owner opens or closes stays that way.
    const opened = (m, i) => (mailOpen.has(m.id) ? mailOpen.get(m.id) : i === 0);
    UI.patch($('jmails'), d.mails.map((m, i) => ({ id: m.id, html: D.mail(m), cls: `cp mail${opened(m, i) ? ' open' : ''}` })), animate);
    $('jmails').querySelectorAll(':scope > .cp:not([data-gone])').forEach(expose);
    UI.setHTML($('jsent'), D.sent(job, d.sent));
    $('jpgrp').hidden = false;
    UI.setText($('jpnote'), d.posting.text ? '' : 'not stored');
    $('jpgrp').querySelector('.grph').disabled = !d.posting.text;
    UI.setHTML($('jpost'), D.posting(d.posting));
  }

  // Reads one job's stored details; a failed read keeps what is already on screen.
  async function fetchDetail(id) {
    if (asking.has(id)) { again.add(id); return; } // the answer on its way may predate this change
    asking.add(id);
    const before = details.get(id);
    try {
      let res;
      try { res = await fetch(`/api/job?id=${encodeURIComponent(id)}`); } catch (e) { throw new Error('the board server did not answer'); }
      const out = await res.json();
      if (!res.ok) throw new Error(out.error || res.statusText);
      details.set(id, { data: out, error: '' });
    } catch (err) {
      details.set(id, { data: before && before.data, error: err.message });
    }
    asking.delete(id);
    if (open && open.kind === 'job' && open.id === id) draw(true);
    if (again.delete(id)) fetchDetail(id);
  }

  function draw(animate) {
    const body = $('pbody'), { board, applied } = source();
    if (open.kind === 'comps') {
      if (board) drawComps(body, board, animate);
      else UI.setHTML(body, '<p class="hint">The competitions could not be loaded.</p>');
    } else if (!applied) {
      UI.setHTML(body, '<p class="hint">The applications log has not been read yet.</p>');
    } else if (open.kind === 'plats') {
      UI.setHTML(body, P.pane(applied.platforms, applied.jobs));
    } else {
      const job = applied.jobs.find((j) => j.id === open.id);
      if (job) drawJob(body, job, applied.platforms, animate);
      else close();
    }
  }

  const same = (a, b) => !!a && !!b && a.kind === b.kind && a.id === b.id;

  // In a narrower window the pane squeezes the page and the blocks above the list grow, so the row in hand is held
  // where it was while the layout moves. Scrolling by hand lets go.
  let letGo = () => {};
  function hold(row) {
    letGo();
    if (!row || overlay.matches) return;
    const at = row.getBoundingClientRect().top;
    if (at < 0 || at > innerHeight) return;
    const until = performance.now() + 450;
    let held = true;
    letGo = () => { held = false; };
    for (const kind of ['wheel', 'touchstart']) addEventListener(kind, letGo, { once: true, passive: true });
    const step = () => {
      if (!held || !row.isConnected) return;
      const by = row.getBoundingClientRect().top - at;
      if (Math.abs(by) >= 1) scrollBy(0, by);
      if (performance.now() < until) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  function show(next, from) {
    const was = open, body = $('pbody');
    if (!was) hold(from.closest('.row'));
    open = next;
    opener = from;
    $('ptitle').textContent = TITLES[next.kind];
    delete body.dataset.kind;
    UI.forget(body);
    body.innerHTML = '';
    draw(false);
    body.scrollTop = 0;
    if (was) { // a pane already open swaps its content instead of sliding in again
      body.classList.remove('swap');
      void body.offsetWidth;
      body.classList.add('swap');
    }
    $('pane').inert = false;
    $('shell').classList.add('open');
    changed();
    cover();
    if (overlay.matches) $('close').focus({ preventScroll: true });
    if (next.kind === 'job') fetchDetail(next.id);
  }

  // A redraw can replace the row that opened the pane, so it is looked up again.
  function origin(was) {
    if (opener && opener.isConnected && !opener.closest('[data-gone], [inert]')) return opener;
    if (was.kind !== 'job') return document.querySelector(`[data-cell="${was.kind}"]`);
    const row = document.querySelector(`#jobs .row:not([data-gone])[data-id="${CSS.escape(was.id)}"] .t`);
    return (row && !row.closest('[inert]') && row) || document.querySelector('.tab.on');
  }

  // The content stays while the pane slides away.
  function close() {
    if (!open) return;
    const inside = $('pane').contains(document.activeElement), was = open;
    // The row it was opened from is the one in hand.
    const from = opener && opener.isConnected && !opener.closest('.fold[inert]') && opener.closest('.row');
    hold(from || document.querySelector('#jobs .row.sel:not([data-gone])'));
    open = null;
    $('shell').classList.remove('open');
    $('pane').inert = true;
    changed();
    cover();
    const to = inside && origin(was);
    if (to) to.focus({ preventScroll: true });
  }

  const toggle = (next, from) => (same(open, next) ? close() : show(next, from));
  const refresh = () => {
    if (!open) return;
    draw(true);
    if (open && open.kind === 'job') fetchDetail(open.id); // the data behind it may have changed too
  };

  // A decision redraws the pane and the old buttons go with it: focus returns to the same button, or to Close when
  // the redraw took it away.
  function refocus(box, status) {
    if (!open) return;
    const [attr, id] = box.dataset.job ? ['data-job', box.dataset.job] : ['data-comp', box.dataset.comp];
    const again = [...$('pbody').querySelectorAll(`.btns[${attr}="${CSS.escape(id)}"] [data-s="${status}"]`)].find((b) => !b.closest('[inert]'));
    (again || $('close')).focus({ preventScroll: true });
  }

  // Only the countdown text changes each second, so nothing re-animates. True when an event has started or ended
  // since it was drawn, so its wording is out of date and the list needs drawing again.
  function tick() {
    const { board } = source();
    if (!board || !open || open.kind !== 'comps') return false;
    const l = C.lists(board);
    const byId = new Map([...l.open, ...l.picked, ...l.rejected].map((i) => [i.id, i]));
    let stale = false;
    $('pbody').querySelectorAll('.tv[data-id]').forEach((el) => {
      const item = byId.get(el.dataset.id);
      if (!item) return;
      const st = T.state(item, new Date());
      if (el.dataset.label !== st.label) stale = true;
      const text = st.ms ? T.dur(st.ms) : '-';
      if (el.textContent !== text) el.textContent = text;
      el.parentElement.classList.toggle('soon', C.isSoon(st));
    });
    return stale;
  }

  // True when the click belonged to the pane.
  function click(e) {
    const hit = (s) => e.target.closest(s);
    const line = hit('.cph'), group = hit('[data-grp]'), gate = hit('[data-gate]');
    if (hit('#close')) close();
    else if (hit('[data-retry]')) {
      const id = open.id;
      details.delete(id);
      draw(true);
      fetchDetail(id);
    } else if (gate) {
      const on = gate.parentElement.classList.toggle('open');
      gate.setAttribute('aria-expanded', on);
      gate.nextElementSibling.inert = !on;
    } else if (line) {
      const el = line.parentElement;
      const on = el.classList.toggle('open');
      if (el.classList.contains('mail')) mailOpen.set(el.dataset.id, on);
      else if (on) comps.expanded.add(el.dataset.id);
      else comps.expanded.delete(el.dataset.id);
      expose(el);
    } else if (group) {
      const on = group.parentElement.classList.toggle('open');
      group.setAttribute('aria-expanded', on);
      group.nextElementSibling.inert = !on;
    } else return false;
    return true;
  }

  document.addEventListener('change', (e) => {
    if (e.target.id !== 'hideban') return;
    comps.hideBanned = e.target.checked;
    refresh();
  });
  // Escape in the search box or a filter beside the pane belongs to that control.
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || e.defaultPrevented) return;
    if (e.target.matches('input, select') && !$('pane').contains(e.target)) return;
    close();
  });
  setInterval(() => { if (source && tick()) refresh(); }, 1000);

  root.BoardPane = { init, toggle, show, close, refresh, refocus, click, current: () => open };
})(globalThis);
