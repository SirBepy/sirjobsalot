// Date wording, shared by the page and by tests/test_board_pages.py (which runs it under node).
(function (root) {
  const DAY = 864e5;
  const day0 = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const fmt = (d, o) => d.toLocaleDateString('en-GB', Object.assign({ weekday: 'short', day: 'numeric', month: 'short' }, o || {}));
  const tm = (d) => d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
  const pl = (n, w) => n + ' ' + w + (n === 1 ? '' : 's');
  // ISO week number, so "week 49" means the same as in a calendar app.
  const isoWeek = (d) => {
    const t = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
    t.setUTCDate(t.getUTCDate() + 4 - (t.getUTCDay() || 7));
    return Math.ceil(((t - Date.UTC(t.getUTCFullYear(), 0, 1)) / DAY + 1) / 7);
  };
  const stamp = (d) => `${fmt(d)}, week ${isoWeek(d)}, ${tm(d)}`;
  const dated = (it) => (it.kind === 'grant' ? it.end : it.start || it.end);
  const lenDays = (it) => Math.round((new Date(it.end) - new Date(it.start)) / DAY);

  // What each card prints under the prize line: [label, stamp] pairs, so start and end both show weekday and week.
  function span(it) {
    if (it.kind === 'grant') return it.end ? [['Deadline', stamp(new Date(it.end))]] : [];
    if (!it.start && !it.end) return [];
    return [
      ['Starts', it.start ? stamp(new Date(it.start)) : 'not announced'],
      ['Ends', it.end ? stamp(new Date(it.end)) : 'not announced'],
    ];
  }

  // The detail view's sentence. `now` is a parameter so tests can pin the day.
  function whenLine(it, now) {
    const today = day0(now);
    const days = (d) => Math.round((day0(d) - today) / DAY);
    const head = `Today is <b>${fmt(today)}</b>.`;
    if (it.kind === 'grant') {
      const d = new Date(it.end);
      return `${head} Deadline <b>${stamp(d)}</b>, ${pl(days(d), 'day')} from today.`;
    }
    if (!it.start) {
      const e = new Date(it.end), de = days(e);
      return `${head} The start is not announced; ${de >= 0 ? `ends in <b>${pl(de, 'day')}</b>` : 'ended'} (${stamp(e)}).`;
    }
    const s = new Date(it.start);
    const ds = days(s);
    const a = ds > 0 ? (ds === 1 ? 'Starts <b>tomorrow</b>' : `Starts in <b>${pl(ds, 'day')}</b>`) : ds === 0 ? 'Starts <b>today</b>' : `Started <b>${pl(-ds, 'day')} ago</b>`;
    if (!it.end) return `${head} ${a} (${stamp(s)}). The end is not announced.`;
    const e = new Date(it.end), de = days(e);
    const b = de >= 0 ? `ends in <b>${pl(de, 'day')}</b> (${stamp(e)})` : `ended ${stamp(e)}`;
    return `${head} ${a} (${stamp(s)}), ${b}. ${pl(lenDays(it), 'day')} in total.`;
  }

  const api = { DAY, day0, fmt, tm, pl, isoWeek, stamp, dated, lenDays, span, whenLine };
  if (typeof module !== 'undefined') module.exports = api;
  else root.BoardWhen = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
