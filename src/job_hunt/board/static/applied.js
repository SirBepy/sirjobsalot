// The applications block: how many were sent, and one stacked bar per day split by how each was sent. No DOM here,
// so tests/test_board_pages.py runs it under node.
(function (root) {
  const node = typeof module !== 'undefined';
  const { esc } = node ? require('./cards.js') : root.BoardCards;
  const DAY = 864e5;
  const DAYS = 14;
  const TALL = 72; // pixels of the busiest day's bar
  // Dates stay 'YYYY-MM-DD' strings and are stepped in UTC, so a timezone never shifts a day.
  const toDay = (s) => Date.UTC(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10));
  const iso = (t) => new Date(t).toISOString().slice(0, 10);

  // A fixed hue per channel, so a channel keeps its colour whatever else is on the chart. The set passes the
  // colour-vision separation check on the block's surface.
  const CHANNELS = { LinkedIn: '#3987e5', 'Employer site': '#199e70', Toptal: '#c98500', Proxify: '#d55181', Other: '#9085e9' };
  const channel = (through) => {
    const name = through === 'LinkedIn Easy Apply' ? 'LinkedIn' : through;
    return Object.hasOwn(CHANNELS, name) ? name : 'Other';
  };

  function days(end, n) {
    const last = toDay(end);
    return Array.from({ length: n }, (_, i) => iso(last - (n - 1 - i) * DAY));
  }

  // Per-day numbers for the last n days ending on `end`.
  function series(entries, end, n) {
    const labels = days(end, n), at = new Map(labels.map((d, i) => [d, i]));
    const lines = {}, total = labels.map(() => 0);
    for (const e of entries) {
      const i = at.get(e.date);
      if (i === undefined) continue;
      const k = channel(e.through);
      (lines[k] = lines[k] || labels.map(() => 0))[i] += 1;
      total[i] += 1;
    }
    return { labels, keys: Object.keys(CHANNELS).filter((k) => lines[k]), lines, total };
  }

  function counts(entries, today) {
    const t = toDay(today), monday = t - ((new Date(t).getUTCDay() + 6) % 7) * DAY;
    let day = 0, week = 0;
    for (const e of entries) {
      const d = toDay(e.date);
      if (d === t) day += 1;
      if (d >= monday && d <= t) week += 1;
    }
    return { today: day, week, all: entries.length };
  }

  const fmtDay = (s, o) => new Date(toDay(s)).toLocaleDateString('en-GB', Object.assign({ timeZone: 'UTC', day: 'numeric', month: 'short' }, o || {}));

  function bars(s) {
    const max = Math.max(0, ...s.total), busiest = s.total.indexOf(max);
    return s.labels.map((d, i) => {
      const here = s.keys.filter((k) => s.lines[k][i]);
      const split = here.map((k) => `${s.lines[k][i]} ${k}`).join(', ');
      const tip = `${fmtDay(d)}: ${s.total[i]} sent${split ? ` (${split})` : ''}`;
      // The first element sits on top, so the channels are written in reverse: the first one stands on the baseline.
      const parts = here.reverse().map((k) => `<b style="height:${((s.lines[k][i] * TALL) / max).toFixed(1)}px;background:${CHANNELS[k]}"></b>`).join('');
      return `<div class="bar" data-tip="${esc(tip)}">${max && i === busiest ? `<em>${max}</em>` : ''}${parts}</div>`;
    }).join('');
  }

  function cell(entries, today) {
    const c = counts(entries, today), s = series(entries, today, DAYS);
    const legend = s.keys.map((k) => `<div><i style="background:${CHANNELS[k]}"></i>${esc(k)}</div>`).join('');
    const sent = s.total.reduce((a, b) => a + b, 0);
    return `<div class="in"><div><div class="lab">Applications sent</div><div class="big">${c.all}</div>`
      + `<div class="sub">${c.all ? `${c.week} this week, ${c.today || 'none'} today` : 'Nothing sent yet'}</div><div class="legend">${legend || 'None in the last 14 days'}</div></div>`
      + `<div class="chart"><div class="bars" role="img" aria-label="Applications per day: ${sent} in the last ${DAYS} days">${bars(s)}</div>`
      + `<div class="axis"><span>${fmtDay(s.labels[0])}</span><span>${fmtDay(s.labels[DAYS / 2])}</span><span>Today</span></div></div></div>`;
  }

  const api = { CHANNELS, days, series, counts, bars, cell, fmtDay };
  if (node) module.exports = api;
  else root.BoardApplied = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
