// The job list's rules: filtering, counting, ordering, the "In your jobs" block, one row and the side pane view of one
// job. No DOM here, so tests/test_board_pages.py runs it under node.
//
// A drop-down's selection is null while everything is selected, else {only, list}: with `only` the list holds the
// chosen values, so a value that appears later stays out; without it the list holds the unchecked ones, so a value
// that appears later is selected.
(function (root) {
  const node = typeof module !== 'undefined';
  const { esc, outLink, buttons } = node ? require('./cards.js') : root.BoardCards;
  const { fmtDay } = node ? require('./applied.js') : root.BoardApplied;
  const P = node ? require('./platforms.js') : root.BoardPlatforms;

  // The one status a row shows: [word, dot colour]. Told apart by the word as well as the colour.
  const STATUS = {
    info: ['Reply to read', 'amber'], positive: ['Positive reply', 'green'],
    negative: ['Rejected', 'red'], waiting: ['Waiting for reply', ''], unchecked: ['Reply not checked', ''],
    form: ['Waiting on you', 'amber'], check: ['Check', 'amber'], blocked: ['Blocked', 'red'], closed: ['Position closed', ''],
    skipped: ['Skipped', ''],
    queued: ['Not yet', 'blue'], other: ['Other', ''],
  };
  const LEVELS = ['Junior', 'Mid', 'Senior', 'Lead', 'Staff+', 'Manager+'];
  const UNKNOWN = 'unknown';
  // The drop-downs, in page order. A job passes one when any of its values is selected.
  const MENUS = { status: 'Status', site: 'Platform', level: 'Seniority', tech: 'Technology' };
  const NONE = Object.freeze({ view: 'applied', status: null, site: null, level: null, tech: null, q: '' });

  // The values a job answers to in each drop-down. A job whose posting does not say is "unknown", never guessed.
  const VALUES = {
    status: (j) => [statusOf(j)],
    site: (j) => j.sites,
    level: (j) => (j.levels.length ? j.levels : [UNKNOWN]),
    tech: (j) => (j.tech.length ? j.tech : [UNKNOWN]),
  };

  function statusOf(j) {
    if (j.outcome === 'applied') return ['info', 'positive', 'negative', 'waiting'].includes(j.reply) ? j.reply : 'unchecked';
    if (j.outcome === 'waiting') return 'form';
    return Object.hasOwn(STATUS, j.outcome) ? j.outcome : 'other';
  }

  const chosen = (sel, value) => !sel || sel.list.includes(value) === sel.only;

  // Checks or unchecks one value. Once everything on offer is checked the selection is "everything" again.
  function toggle(sel, value, offered) {
    const was = sel || { only: false, list: [] };
    const list = was.list.includes(value) ? was.list.filter((v) => v !== value) : [...was.list, value];
    const next = { only: was.only, list };
    return offered.every((v) => chosen(next, v)) ? null : next;
  }

  const onlyThis = (value) => ({ only: true, list: [value] });

  // The three lists: a job the owner archived is in the third and in neither of the others.
  const viewOf = (j) => (j.archived ? 'archived' : j.outcome === 'applied' ? 'applied' : 'not');

  const haystack = (j) => [j.company, j.role, j.reason, j.location, ...j.sites, j.through, ...j.tech].join(' ').toLowerCase();

  // `skip` names the filters left out, so a control can count what picking each of its own options would show.
  function matches(j, f, skip) {
    const off = (k) => skip && skip.includes(k);
    if (!off('view') && viewOf(j) !== f.view) return false;
    for (const k of Object.keys(VALUES)) if (!off(k) && f[k] && !VALUES[k](j).some((v) => chosen(f[k], v))) return false;
    if (!off('q') && f.q) {
      const text = haystack(j);
      if (!f.q.toLowerCase().split(/\s+/).filter(Boolean).every((w) => text.includes(w))) return false;
    }
    return true;
  }

  // The server sends newest first and the list keeps that order: what wants the owner's attention has its own block.
  const select = (jobs, f) => jobs.filter((j) => matches(j, f));

  // How many each tab would list under the other filters. The status choices differ per tab, so they are left out.
  function tabCounts(jobs, f) {
    const n = { applied: 0, not: 0, archived: 0 };
    for (const j of jobs) if (matches(j, f, ['view', 'status'])) n[viewOf(j)] += 1;
    return n;
  }

  const labelOf = (key, v) => (key === 'status' ? STATUS[v][0] : v);

  // A drop-down's choices with the number of rows each stands for under the other filters. A value is offered while
  // it would show a row, or while the selection names it, so what was unchecked can always be checked again.
  function options(jobs, f, key) {
    const n = new Map();
    for (const j of jobs) if (matches(j, f, [key])) for (const v of VALUES[key](j)) n.set(v, (n.get(v) || 0) + 1);
    for (const v of f[key] ? f[key].list : []) if (!n.has(v)) n.set(v, 0);
    const fixed = key === 'status' ? Object.keys(STATUS) : key === 'level' ? LEVELS : null;
    const order = (v) => (v === UNKNOWN ? 1000 : fixed ? fixed.indexOf(v) : 0);
    return [...n].sort((a, b) => order(a[0]) - order(b[0]) || b[1] - a[1] || a[0].localeCompare(b[0]))
      .map(([value, count]) => ({ value, label: labelOf(key, value), count, on: chosen(f[key], value) }));
  }

  // What a closed drop-down says: its name while everything is selected, else what is left.
  function summary(key, list) {
    const on = list.filter((o) => o.on);
    if (on.length === list.length) return MENUS[key];
    if (!on.length) return `${MENUS[key]}: none`;
    return on.length === 1 ? on[0].label : `${MENUS[key]}: ${on.length} of ${list.length}`;
  }

  const clean = (f) => Object.keys(NONE).every((k) => k === 'view' || f[k] === NONE[k]);

  // What an empty list says: [title, help]. A board with no jobs is told how it fills, a filter that hides every job is
  // told how to undo it, and a tab with nothing in it says what lands there.
  const EMPTY = {
    applied: ['Nothing sent yet', 'Applications Claude sends for you are listed here.'],
    not: ['Nothing skipped', 'Jobs Claude decides not to apply to are listed here, each with the reason.'],
    archived: ['Nothing is archived', 'A job you archive leaves the lists and waits here until you restore it.'],
  };
  function emptyNote(f, jobs) {
    if (!jobs.length) return ['No jobs yet', 'Claude lists every job it considers here, sent or skipped, with the reason.'];
    if (!clean(f)) return ['No jobs match', 'Clear the search or pick another filter.'];
    return EMPTY[f.view];
  }

  const NEEDS = [
    ['reply to read', 'replies to read', 'applied', ['info', 'positive']],
    ['form waiting on you', 'forms waiting on you', 'not', ['form']],
    ['to check', 'to check', 'not', ['check']],
  ];
  const needFilter = (i) => ({ ...NONE, view: NEEDS[i][2], status: { only: true, list: NEEDS[i][3] } });

  // Each line counts with the same filter its click sets, so the list then shows exactly that many.
  function needsCell(jobs) {
    const lines = NEEDS.map(([one, many], i) => {
      const n = jobs.filter((j) => matches(j, needFilter(i))).length;
      return `<button type="button" data-need="${i}"${n ? '' : ' disabled'}><b>${n}</b>${n === 1 ? one : many}</button>`;
    });
    return `<div class="lab">In your jobs</div><div class="needs">${lines.join('')}</div>`;
  }

  const day = (s) => (s ? fmtDay(s) : '-');
  const unknown = '<span class="unk">unknown</span>';

  // The one-click Archive, or Restore for a job already put away.
  function archiveButton(j, cls) {
    const word = j.archived ? 'Restore' : 'Archive';
    return `<button type="button" class="${cls}" data-archive="${esc(j.id)}" data-to="${j.archived ? 0 : 1}" `
      + `aria-label="${word} ${esc(`${j.company}: ${j.role}`)}">${word}</button>`;
  }

  const why = (j) => j.reason || 'No reason logged';

  // The inside of one row. The title button stretches over the row; the platform links and Archive sit above it. A job
  // that was not applied to says why on a second line.
  function row(j, platforms) {
    const [label, tone] = STATUS[statusOf(j)];
    const more = j.tech.length > 3 ? ` +${j.tech.length - 3}` : '';
    return `<div class="pi">${P.rowIcons(j, platforms)}</div>`
      + `<button type="button" class="t"><b>${esc(j.role)}</b><span>${esc(j.company)}</span></button>`
      + `<div class="st ${tone}"><i></i><span>${label}</span></div>`
      + `<div class="tech">${esc(j.tech.slice(0, 3).join(', ')) + more}</div>` // left blank when unknown: the pane says so
      + `<div class="date">${esc(day(j.date))}</div>`
      + (j.outcome === 'applied' ? '' : `<div class="because">${esc(why(j))}</div>`)
      + archiveButton(j, 'arch');
  }

  const rowClass = (j) => (j.outcome === 'applied' ? 'row' : 'row no');

  // The job panel's own parts; detail.js fills what lies between them.
  function head(j) {
    const [label, tone] = STATUS[statusOf(j)], sent = j.outcome === 'applied';
    const when = `${label}, ${sent ? 'sent' : 'logged or found'} ${day(j.date)}${j.decision === 'later' ? ', marked Later' : ''}`;
    const away = j.archived ? `<span>Archived${j.archived_on ? ` ${esc(day(j.archived_on))}` : ''}, out of the lists</span>` : '';
    return `<h2>${esc(j.role)}</h2><p class="co">${esc(j.company)}</p><div class="st ${tone}"><i></i><span>${esc(when)}</span></div>`
      + `<div class="put">${archiveButton(j, 'btn')}${away}</div>`;
  }

  function reason(j) {
    const sent = j.outcome === 'applied';
    return `<div class="reason"><small>${sent ? 'Sent through' : 'Why not applied'}</small>${esc(sent ? j.through || 'An unnamed route' : why(j))}</div>`;
  }

  function facts(j, platforms) {
    const rows = [];
    if (j.reply_date) rows.push(['Newest mail', esc(day(j.reply_date))]);
    if (j.followed_up) rows.push(['Followed up', esc(day(j.followed_up))]);
    rows.push(['Location', esc(j.location || 'Not listed')], ['Pay', esc(j.pay || 'Not listed')],
      ['Seniority', j.levels.length ? esc(j.levels.join(', ')) : unknown], ['Technologies', j.tech.length ? esc(j.tech.join(', ')) : unknown]);
    const found = j.sites.map((name) => {
      const p = P.find(platforms, name);
      return P.platRow(name, p, p && p.link ? `Opens ${p.opens}` : '');
    }).join('');
    const posting = j.url ? outLink(j.url, 'link', '<i class="ph ph-arrow-up-right" aria-hidden="true"></i>Open posting') : '';
    // Only a job still open on the board can be steered.
    const steer = j.board_id ? `${buttons('job', j.id, j.decision)}<p class="hint">These only record your decision: nothing is sent.</p>` : '';
    return `<dl>${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>`
      + `<div class="found"><small>Found on</small>${found}</div>${posting}${steer}`;
  }

  const pane = (j, platforms) => head(j) + reason(j) + facts(j, platforms);

  const api = { STATUS, MENUS, NONE, statusOf, chosen, toggle, onlyThis, viewOf, matches, select, tabCounts, options, summary, clean, emptyNote, needFilter, needsCell, row, rowClass, head, reason, facts, pane };
  if (node) module.exports = api;
  else root.BoardJobs = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
