// What the owner archived or restored that the server's list may not show yet. The page changes the moment he clicks; the
// change is laid over every read until one that started after the save has arrived. No DOM here, so
// tests/test_board_pages.py runs it under node.
(function (root) {
  function create() {
    const waiting = new Map(); // job id -> {archived, day, saved: the read count when the save landed, or null}
    let reads = 0, newest = 0;

    function lay(jobs) {
      for (const j of jobs) {
        const w = waiting.get(j.id);
        if (w) {
          j.archived = w.archived;
          j.archived_on = w.archived ? w.day : null;
        }
      }
    }

    return {
      lay,
      // The returned click is handed back with its save's outcome, which says nothing once a newer click replaced it.
      // `was` is what the server holds, as far as the page knows: what a failed save falls back to.
      want(id, archived, day, was) {
        const before = waiting.get(id);
        if (before) was = before.saved === null ? before.was : before.archived;
        const click = { archived, day, was, saved: null };
        waiting.set(id, click);
        return click;
      },
      saved(id, click) {
        const w = waiting.get(id);
        if (w === click) click.saved = reads;
        else if (w) w.was = click.archived;
      },
      // The state to show again, or null when a newer click has taken over.
      failed(id, click) {
        if (waiting.get(id) !== click) return null;
        waiting.delete(id);
        return { archived: click.was };
      },
      begin: () => (reads += 1),
      // False when a later read has already arrived: this older answer must not replace it.
      arrived(read, jobs) {
        if (read < newest) return false;
        newest = read;
        for (const [id, w] of waiting) if (w.saved !== null && read > w.saved) waiting.delete(id);
        lay(jobs);
        return true;
      },
    };
  }

  const api = { create };
  if (typeof module !== 'undefined') module.exports = api;
  else root.BoardArchive = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
