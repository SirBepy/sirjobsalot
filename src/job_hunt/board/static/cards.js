// Pieces every view shares: escaping, safe links and the decision buttons. Kept apart from the DOM code so
// tests/test_board_pages.py can run it under node.
(function (root) {
  const SAFE_PROTOCOLS = new Set(['http:', 'https:']);

  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const safeUrl = (u) => { try { return SAFE_PROTOCOLS.has(new URL(u).protocol) ? u : '#'; } catch (e) { return '#'; } };

  // An outside link, always in a new tab.
  const outLink = (url, cls, inner, extra) => `<a class="${cls}" href="${esc(safeUrl(url))}" target="_blank" rel="noopener noreferrer"${extra || ''}>${inner}</a>`;

  // `kind` is "job" or "comp"; the click handler reads which one from the attribute.
  function buttons(kind, id, decision) {
    const later = decision === 'later';
    return `<div class="btns" data-${kind}="${esc(id)}"><button type="button" data-s="reject">Reject</button>`
      + `<button type="button" data-s="later" class="${later ? 'sel' : ''}" aria-pressed="${later}">Later</button>`
      + '<button type="button" class="yes" data-s="apply">Apply</button></div>';
  }

  const api = { esc, safeUrl, outLink, buttons };
  if (typeof module !== 'undefined') module.exports = api;
  else root.BoardCards = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
