// The multiple-choice drop-downs over the job list: a button and a popover of check boxes. The selection rules live in
// jobs.js; this draws them and reports each change. A menu is patched in place, so it stays open while the owner ticks.
(function (root) {
  const J = BoardJobs, UI = BoardUI;
  const { esc } = BoardCards;
  const GAP = 6, EDGE = 8;
  const $ = (id) => document.getElementById(id);
  const trigger = (key) => document.querySelector(`.pick[data-menu="${key}"]`);
  const menuOf = (el) => el && el.closest && el.closest('.menu');
  const openMenu = () => document.querySelector('.menu:popover-open');
  const offered = new Map(); // key -> the choices last painted
  let selection = () => null, changed = () => {};

  // `read(key)` returns the current selection; `write(key, selection)` stores a new one and repaints.
  function init(read, write) {
    selection = read;
    changed = write;
  }

  const skeleton = (key) => `<button type="button" class="pick" data-menu="${key}" popovertarget="menu-${key}" aria-haspopup="true" aria-expanded="false">`
    + `<span>${J.MENUS[key]}</span><i class="ph ph-caret-down" aria-hidden="true"></i></button>`
    + `<div class="menu" id="menu-${key}" data-key="${key}" popover role="group" aria-label="${J.MENUS[key]}">`
    + `<div class="mhead"><span>${J.MENUS[key]}</span><button type="button" data-all>Select all</button></div>`
    + '<div class="opts"></div></div>';

  const option = (o) => `<label><input type="checkbox" value="${esc(o.value)}"><span>${esc(o.label)}</span></label>`
    + `<em></em><button type="button" class="only" aria-label="Only ${esc(o.label)}">only</button>`;

  function paint(key, list) {
    offered.set(key, list);
    const button = trigger(key), menu = $(`menu-${key}`), box = menu.querySelector('.opts');
    UI.setText(button.querySelector('span'), J.summary(key, list));
    button.classList.toggle('on', list.some((o) => !o.on));
    button.disabled = !list.length;
    if (!list.length && menu.matches(':popover-open')) menu.hidePopover();
    const shown = menu.matches(':popover-open');
    UI.patch(box, list.map((o) => ({ id: o.value, html: option(o), cls: 'opt' })), shown);
    const rows = new Map([...box.children].filter((el) => !el.dataset.gone).map((el) => [el.dataset.id, el]));
    for (const o of list) {
      const row = rows.get(o.value);
      row.querySelector('input').checked = o.on;
      const count = row.querySelector('em');
      if (shown) UI.setText(count, o.count);
      else count.textContent = o.count;
    }
    menu.querySelector('[data-all]').disabled = list.every((o) => o.on);
    if (shown) place(menu);
  }

  // Under its button, or above when there is more room there; never past an edge of the window.
  function place(menu) {
    const r = trigger(menu.dataset.key).getBoundingClientRect();
    const wide = document.documentElement.clientWidth, tall = document.documentElement.clientHeight;
    menu.style.maxHeight = '';
    const want = menu.offsetHeight, below = tall - r.bottom - GAP - EDGE, above = r.top - GAP - EDGE;
    const up = want > below && above > below;
    const height = Math.min(want, Math.max(up ? above : below, 120));
    menu.style.maxHeight = `${height}px`;
    menu.style.left = `${Math.max(EDGE, Math.min(r.left, wide - menu.offsetWidth - EDGE))}px`;
    menu.style.top = `${up ? r.top - GAP - height : r.bottom + GAP}px`;
    menu.classList.toggle('up', up);
  }

  const boxes = (menu) => [...menu.querySelectorAll('.opt:not([data-gone]) input')];

  function shut(menu, refocus) {
    menu.hidePopover();
    if (refocus) trigger(menu.dataset.key).focus();
  }

  document.addEventListener('beforetoggle', (e) => {
    if (!e.target.matches('.menu')) return;
    const open = e.newState === 'open';
    trigger(e.target.dataset.key).setAttribute('aria-expanded', open);
  }, true);
  document.addEventListener('toggle', (e) => {
    if (e.target.matches('.menu') && e.newState === 'open') place(e.target);
  }, true);
  addEventListener('resize', () => { const m = openMenu(); if (m) place(m); });
  addEventListener('scroll', (e) => { const m = openMenu(); if (m && !m.contains(e.target)) place(m); }, true);

  document.addEventListener('change', (e) => {
    const menu = menuOf(e.target);
    if (!menu) return;
    const key = menu.dataset.key;
    changed(key, J.toggle(selection(key), e.target.value, offered.get(key).map((o) => o.value)));
  });

  document.addEventListener('click', (e) => {
    const button = e.target.closest('.pick');
    // Opened from the keyboard (no click count): the focus goes in, so arrows work at once.
    if (button && e.detail === 0) {
      requestAnimationFrame(() => { const menu = openMenu(), first = menu && boxes(menu)[0]; if (first) first.focus(); });
      return;
    }
    const menu = menuOf(e.target);
    if (!menu) return;
    const key = menu.dataset.key, only = e.target.closest('.only');
    if (only) changed(key, J.onlyThis(only.closest('.opt').dataset.id));
    else if (e.target.closest('[data-all]')) {
      changed(key, null);
      const first = boxes(menu)[0]; // the button just went disabled: focus must not fall out of the menu
      if (first && e.detail === 0) first.focus();
    }
  });

  document.addEventListener('keydown', (e) => {
    const open = openMenu(), button = e.target.closest && e.target.closest('.pick');
    // Escape closes the menu only: the side pane reads defaultPrevented and stays.
    if (e.key === 'Escape' && open) { e.preventDefault(); shut(open, true); return; }
    if (button && e.key === 'ArrowDown') {
      e.preventDefault();
      const menu = $(`menu-${button.dataset.menu}`);
      if (!menu.matches(':popover-open')) menu.showPopover();
      const first = boxes(menu)[0];
      if (first) first.focus();
      return;
    }
    const menu = menuOf(e.target);
    if (!menu) return;
    const all = boxes(menu), row = e.target.closest('.opt');
    const at = row ? all.indexOf(row.querySelector('input')) : -1;
    const only = e.target.classList.contains('only');
    const to = { ArrowDown: all[Math.min(at + 1, all.length - 1)], ArrowUp: all[Math.max(at - 1, 0)], Home: all[0], End: all[all.length - 1] }[e.key]
      || (e.key === 'ArrowRight' && row ? row.querySelector('.only') : null)
      || (e.key === 'ArrowLeft' && only ? row.querySelector('input') : null);
    if (to) { e.preventDefault(); to.focus(); }
    else if (e.key === 'Enter' && e.target.type === 'checkbox') { e.preventDefault(); e.target.click(); }
  });

  // Tabbing out of a menu closes it. A click outside is the popover's own business.
  document.addEventListener('focusout', (e) => {
    const menu = menuOf(e.target), to = e.relatedTarget;
    if (menu && to && !menu.contains(to) && to !== trigger(menu.dataset.key) && menu.matches(':popover-open')) menu.hidePopover();
  });

  root.BoardMulti = { init, skeleton, paint };
})(globalThis);
