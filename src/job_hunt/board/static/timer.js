// Countdown wording, shared by the page and by tests/test_board_pages.py (which runs it under node).
(function (root) {
  const DAY = 864e5;
  const p2 = (v) => String(v).padStart(2, '0');

  // Days, hours and minutes while a day or more is left; hours, minutes and seconds below that.
  function dur(ms) {
    ms = Math.max(0, ms);
    const d = Math.floor(ms / DAY), h = Math.floor((ms % DAY) / 36e5), m = Math.floor((ms % 36e5) / 6e4), s = Math.floor((ms % 6e4) / 1e3);
    return d > 0 ? `${d}d ${p2(h)}h ${p2(m)}m` : `${p2(h)}h ${p2(m)}m ${p2(s)}s`;
  }

  // k: up (not started), live, end (over), tba (no date). Grants only have a deadline.
  function state(item, now) {
    if (item.kind === 'grant') {
      const d = item.end ? new Date(item.end) : null;
      if (!d) return { k: 'tba', label: 'Dates', ms: null };
      return now < d ? { k: 'up', label: 'Deadline in', ms: d - now } : { k: 'end', label: 'Closed', ms: 0 };
    }
    if (!item.start) return { k: 'tba', label: 'Dates', ms: null };
    const s = new Date(item.start), e = item.end ? new Date(item.end) : null;
    if (now < s) return { k: 'up', label: 'Starts in', ms: s - now };
    if (!e) return { k: 'live', label: 'Started', ms: null };
    if (now < e) return { k: 'live', label: 'Live, ends in', ms: e - now };
    return { k: 'end', label: 'Ended', ms: 0 };
  }

  function text(item, now) {
    const st = state(item, now);
    return st.ms ? `${st.label} ${dur(st.ms)}` : st.label;
  }

  const api = { dur, state, text, DAY };
  if (typeof module !== 'undefined') module.exports = api;
  else root.BoardTimer = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
