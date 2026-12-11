// The platforms from the vault note: their icons, the links on a job row, the dashboard block and the side pane
// list. No DOM here, so tests/test_board_pages.py runs it under node.
(function (root) {
  const node = typeof module !== 'undefined';
  const { esc, outLink } = node ? require('./cards.js') : root.BoardCards;
  const GROUPS = [
    ['profile', 'Job platforms with your profile'], ['own', 'Your own pages'], ['planned', 'Planned, no account yet'],
    ['waiting', 'Waiting on you'], ['feed', 'Sends us jobs, no profile'], ['comps', 'Competition sources, read by hand'],
    ['out', 'Found, not scanned'],
  ];
  const NO_NOTE = 'No platforms listed yet. Add notes/platforms.md to your home folder to list them.';
  const ROW_ICONS = 2; // what the row's icon column holds

  // "Remote OK" and "RemoteOK" are one platform, as on the server.
  const slug = (s) => String(s).toLowerCase().replace(/[^a-z0-9]/g, '');
  const find = (list, name) => list.find((p) => slug(p.name) === slug(name)) || null;

  function icon(name, p, large) {
    let inner;
    if (p && p.icon) inner = `<img src="${esc(p.icon)}" alt="">`;
    else if (p && p.group === 'own') inner = '<i class="ph ph-globe-hemisphere-east"></i>';
    else if (name === 'Employer site') inner = '<i class="ph ph-buildings"></i>';
    else inner = esc(name === 'Unknown' ? '?' : name.charAt(0).toUpperCase());
    return `<span class="ico${large ? ' lg' : ''}" aria-hidden="true">${inner}</span>`;
  }

  // A chip with nowhere to go still takes focus, so its tooltip and name reach a keyboard or screen reader.
  const still = (label, inner) => `<span class="pa" role="img" tabindex="0"${label}>${inner}</span>`;

  // One icon for each site a job was found on. It opens the platform's page from the note, else the posting itself.
  function rowIcons(job, list) {
    const shown = job.sites.length > ROW_ICONS ? ROW_ICONS - 1 : job.sites.length;
    const out = job.sites.slice(0, shown).map((name) => {
      const p = find(list, name);
      const url = (p && p.link) || job.url;
      const tip = p && p.link ? `${name}: opens ${p.opens}` : url ? `${name}: opens the posting` : name;
      const label = ` data-tip="${esc(tip)}" aria-label="${esc(tip)}"`;
      return url ? outLink(url, 'pa', icon(name, p), label) : still(label, icon(name, p));
    });
    if (shown < job.sites.length) {
      const rest = job.sites.slice(shown), also = esc(`Also found on ${rest.join(', ')}`);
      out.push(still(` data-tip="${also}" aria-label="${also}"`, `<span class="ico">+${rest.length}</span>`));
    }
    return out.join('');
  }

  // How many of the listed jobs were found on each site, and how many of those were applied to.
  function stats(jobs) {
    const n = new Map();
    for (const j of jobs) {
      for (const name of j.sites) {
        const s = n.get(slug(name)) || { found: 0, applied: 0 };
        s.found += 1;
        if (j.outcome === 'applied') s.applied += 1;
        n.set(slug(name), s);
      }
    }
    return n;
  }

  function platRow(name, p, sub, after) {
    const link = p && p.link;
    const inner = `${icon(name, p, true)}<span class="tx"><b>${esc(name)}</b>${sub ? `<small>${esc(sub)}</small>` : ''}</span>${after || ''}`;
    return link ? outLink(link, 'pl', `${inner}<i class="ph ph-arrow-up-right go" aria-hidden="true"></i>`) : `<div class="pl">${inner}</div>`;
  }

  function pane(list, jobs) {
    if (!list.length) return `<p class="hint">${NO_NOTE}</p>`;
    const n = stats(jobs);
    return GROUPS.map(([group, title]) => {
      const mine = list.filter((p) => p.group === group);
      if (!mine.length) return '';
      return `<h3>${title}<span>${mine.length}</span></h3>` + mine.map((p) => {
        const s = n.get(slug(p.name));
        return platRow(p.name, p, p.note, s ? `<span class="num">${s.found} found<br>${s.applied} applied</span>` : '');
      }).join('');
    }).join('');
  }

  function cell(list) {
    const head = '<div class="lab">Platforms<i class="ph ph-arrow-right go" aria-hidden="true"></i></div>';
    if (!list.length) return `${head}<div class="big">0</div><div class="sub">job platforms with your profile</div><div class="foot">${NO_NOTE}</div>`;
    const by = (g) => list.filter((p) => p.group === g);
    const rest = [['feed', 'more sends jobs', 'more send jobs'], ['planned', 'planned', 'planned'], ['waiting', 'waits on you', 'wait on you'], ['out', 'not scanned', 'not scanned']]
      .map(([g, one, many]) => [by(g).length, one, many]).filter(([n]) => n).map(([n, one, many]) => `${n} ${n === 1 ? one : many}`).join(', ');
    const strip = [...by('profile'), ...by('own')].map((p) => `<span data-tip="${esc(p.name)}">${icon(p.name, p)}</span>`).join('');
    return `${head}<div class="big">${by('profile').length}</div><div class="sub">job platforms with your profile</div><div class="strip">${strip}</div><div class="foot">${rest}</div>`;
  }

  const api = { GROUPS, slug, find, icon, rowIcons, stats, platRow, pane, cell };
  if (node) module.exports = api;
  else root.BoardPlatforms = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
