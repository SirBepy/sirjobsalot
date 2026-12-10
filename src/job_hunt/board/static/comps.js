// Competitions: the dashboard block, and each one's line and detail in the side pane. No DOM here, so
// tests/test_board_pages.py runs it under node.
(function (root) {
  const node = typeof module !== 'undefined';
  const { esc, outLink, buttons } = node ? require('./cards.js') : root.BoardCards;
  const W = node ? require('./when.js') : root.BoardWhen;
  const T = node ? require('./timer.js') : root.BoardTimer;
  const { DAY, day0, pl, dated } = W;
  const KIND = { hackathon: 'Hackathon', jam: 'Game jam', grant: 'Grant' };
  const AI = {
    encouraged: ['green', 'AI encouraged'], allowed: ['', 'AI allowed'], banned: ['red', 'AI banned'],
    unknown: ['amber', 'AI rule unknown, check the page'],
  };
  const SOON_DAYS = 5; // an end this close is amber on the line
  const SOON = 2 * DAY; // and the running timer inside it

  const tone = (cls, text) => (cls ? `<span class="${cls}">${text}</span>` : text);
  const short = (s) => new Date(s).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
  const daysTo = (s, now) => Math.round((day0(new Date(s)) - day0(now)) / DAY);
  const cut = (s, n) => (s.length > n ? `${s.slice(0, n).trimEnd()}...` : s);
  const isSoon = (st) => st.ms !== null && st.ms > 0 && st.k !== 'end' && st.ms < SOON;

  // A prize of any kind first, then prize unknown, then none; each group by date, undated last. The server orders
  // each kind this way, and the pane lists the kinds together.
  const GROUP = { prize: 0, unknown: 1, none: 2 };
  const stampOf = (it) => (dated(it) ? Date.parse(dated(it)) : Number.MAX_SAFE_INTEGER);
  const order = (a, b) => GROUP[a.prize_state] - GROUP[b.prize_state] || stampOf(a) - stampOf(b) || a.name.localeCompare(b.name);

  function lists(board) {
    const area = board.areas.find((a) => a.key === 'comp');
    const tabs = area ? area.tabs : [];
    const open = tabs.flatMap((t) => t.items).sort(order);
    return {
      open,
      picked: board.decided.filter((i) => i.decision === 'apply'),
      rejected: board.decided.filter((i) => i.decision === 'reject'),
      banned: open.filter((i) => i.ai_rule === 'banned').length,
      notes: tabs.flatMap((t) => t.notes.map((n) => `${t.label}: ${n}`)),
    };
  }

  function nextDeadline(items, now) {
    const ahead = items.filter((i) => i.end && Date.parse(i.end) >= now.getTime()).sort((a, b) => Date.parse(a.end) - Date.parse(b.end));
    return ahead.length ? { item: ahead[0], days: daysTo(ahead[0].end, now) } : null;
  }

  function cell(board, now) {
    const l = lists(board), next = nextDeadline(l.open, now);
    const deadline = next ? `Next deadline ${next.days === 0 ? 'today' : `in ${pl(next.days, 'day')}`}<b>${esc(next.item.name)}</b>` : '';
    const banned = l.banned ? `${l.banned} ${l.banned === 1 ? 'bans' : 'ban'} AI. ` : '';
    const none = !l.open.length && !l.picked.length && !l.rejected.length;
    return '<div class="lab">Competitions<i class="ph ph-arrow-right go" aria-hidden="true"></i></div>'
      + `<div class="big">${l.open.length}</div><div class="sub">waiting for your decision</div>`
      + `<div class="foot">${none ? 'No competitions found yet.' : `${deadline}${banned}${l.picked.length} you picked, ${l.rejected.length} rejected`}</div>`;
  }

  function prizeLine(it) {
    if (it.prize_state === 'prize') return esc(cut(it.prize, 70));
    if (it.prize_state === 'none') return 'No prize';
    return tone('amber', 'Prize unknown, check the page');
  }

  // The closed line. Online is assumed and never labelled; only an event the owner would have to travel to is tagged.
  function head(it, now) {
    const ai = AI[it.ai_rule] || AI.unknown;
    const flags = [
      KIND[it.kind] || 'Competition', tone(...ai),
      it.in_person ? tone('amber', `In person${it.city ? `, ${esc(it.city)}` : ''}`) : '',
      it.new_today ? tone('blue', 'New today') : '', it.decision === 'later' ? tone('amber', 'Later') : '',
      it.start && Date.parse(it.start) > now.getTime() ? `starts ${short(it.start)}` : '',
    ].filter(Boolean).join(' · ');
    const warn = [it.eligibility ? '' : tone('amber', 'Eligibility not stated, check the page'), it.note ? esc(it.note) : ''].filter(Boolean).join(' · ');
    let due = it.start ? 'no end date' : 'dates not announced', soon = false;
    if (it.end) {
      const d = daysTo(it.end, now);
      due = `${it.kind === 'grant' ? 'deadline' : 'ends'} ${short(it.end)}`;
      soon = d >= 0 && d <= SOON_DAYS;
    }
    return `<button type="button" class="cph" aria-expanded="false"><span class="tx"><b>${esc(it.name)}</b><small>${flags}</small>`
      + `<small>${prizeLine(it)}</small>${warn ? `<small>${warn}</small>` : ''}</span><span class="due${soon ? ' soon' : ''}">${due}</span></button>`;
  }

  const monthsApart = (a, b) => (b.getFullYear() - a.getFullYear()) * 12 + b.getMonth() - a.getMonth();

  // The calendar holds three months at most, so it opens on the one that keeps the event in view: the event's own
  // when it is far ahead, today's when it has been running for months, else the earlier of the two.
  function firstMonth(today, s, e) {
    if (s > today) return monthsApart(today, s) > 2 ? s : today;
    return monthsApart(s, today) > 2 && e >= today ? today : s;
  }

  function cal(it, now) {
    const today = day0(now);
    const s = day0(new Date(dated(it))), e = day0(new Date(it.kind === 'grant' ? it.end : it.end || dated(it)));
    const first = firstMonth(today, s, e);
    const months = [];
    let m = new Date(first.getFullYear(), first.getMonth(), 1);
    while (m <= e && months.length < 3) { months.push(new Date(m)); m = new Date(m.getFullYear(), m.getMonth() + 1, 1); }
    const grid = months.map((mo) => {
      const n = new Date(mo.getFullYear(), mo.getMonth() + 1, 0).getDate(), off = (mo.getDay() + 6) % 7;
      let c = '<div></div>'.repeat(off);
      for (let d = 1; d <= n; d++) {
        const x = new Date(mo.getFullYear(), mo.getMonth(), d), cl = ['c'];
        if (x >= s && x <= e) cl.push('in');
        if (+x === +s) cl.push('s');
        if (+x === +e) cl.push('e');
        if (+x === +today) cl.push('t');
        c += `<div class="${cl.join(' ')}">${d}</div>`;
      }
      const names = ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su'].map((w) => `<div class="h">${w}</div>`).join('');
      return `<div class="cal"><h4>${mo.toLocaleDateString('en-GB', { month: 'long', year: 'numeric' })}</h4><div class="cg">${names}${c}</div></div>`;
    }).join('');
    const what = it.kind === 'grant' ? 'Deadline' : it.kind === 'jam' ? 'Jam days' : 'Event days';
    return `<div class="cals">${grid}</div><div class="keys"><span><i class="sw"></i>${what}</span><span><i class="sw now"></i>Today</span></div>`;
  }

  function facts(it) {
    let prize;
    if (it.prize_state === 'prize') prize = it.prize_items.length ? `<ul>${it.prize_items.map((p) => `<li>${esc(p)}</li>`).join('')}</ul>` : esc(it.prize);
    else if (it.prize_state === 'none') prize = esc(it.prize_note || 'No prize listed on the page');
    else prize = tone('amber', 'Unknown, check the page');
    const rule = it.ai_rule === 'unknown' ? tone('amber', 'Unknown, check the page')
      : it.ai_quote ? `<q>${esc(it.ai_quote)}</q>` : tone('amber', 'No line quoted, check the page');
    const rows = [...W.span(it).map(([k, v]) => [k, esc(v)]), ['Prize', prize],
      ['Who may join', it.eligibility ? esc(it.eligibility) : tone('amber', 'Not stated, check the page')], ['AI rule', rule],
      ['Host', esc(it.host || 'Not named on the page')], ['Checked', `${esc(it.checked_on)} on ${esc(it.source)}`]];
    return `<dl>${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>`;
  }

  // The running countdown is written by the page each second, so the markup stays the same from one draw to the next.
  function detail(it, now) {
    const st = T.state(it, now);
    const timer = st.ms ? `<p class="timer${isSoon(st) ? ' soon' : ''}">${esc(st.label)} <b class="tv" data-id="${esc(it.id)}" data-label="${esc(st.label)}"></b></p>` : '';
    const when = dated(it) ? `<p class="when">${W.whenLine(it, now)}</p>${timer}${cal(it, now)}` : '<p class="when">Dates are not announced yet.</p>';
    const said = it.decision === 'apply' ? 'You picked this one.' : it.decision === 'reject' ? 'You rejected this one.' : '';
    return `${when}${facts(it)}${outLink(it.url, 'link', '<i class="ph ph-arrow-up-right" aria-hidden="true"></i>Open page')}`
      + (said ? `<p class="hint">${said}</p>` : buttons('comp', it.id, it.decision));
  }

  const row = (it, now) => `${head(it, now)}<div class="fold"><div><div class="det">${detail(it, now)}</div></div></div>`;

  const api = { lists, nextDeadline, cell, head, detail, row, isSoon };
  if (node) module.exports = api;
  else root.BoardComps = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
