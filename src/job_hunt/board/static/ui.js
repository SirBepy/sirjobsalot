// Page plumbing shared by the views: patching that moves only what changed, and the one tooltip.
(function (root) {
  const calm = matchMedia('(prefers-reduced-motion: reduce)');
  const $ = (id) => document.getElementById(id);
  const drawn = new WeakMap(); // element -> the markup it was last given

  // Script-driven motion reads the same tokens as the stylesheet.
  function motion() {
    const s = getComputedStyle(document.documentElement);
    return { fast: parseFloat(s.getPropertyValue('--fast')), base: parseFloat(s.getPropertyValue('--base')), ease: s.getPropertyValue('--ease').trim() };
  }
  const flash = (el) => el.animate([{ opacity: 0.25 }, { opacity: 1 }], { duration: motion().base, easing: 'ease' });

  function setText(el, value) {
    const text = String(value);
    if (el.textContent === text) return;
    const first = el.textContent === '';
    el.textContent = text;
    if (!first) flash(el);
  }

  // Writes markup only when it differs from what the element holds; a later change fades in. True when written.
  function setHTML(el, html) {
    if (drawn.get(el) === html) return false;
    const changed = drawn.has(el);
    el.innerHTML = html;
    drawn.set(el, html);
    if (changed) flash(el);
    return true;
  }
  const forget = (el) => drawn.delete(el);

  // Keyed list patching: a row that leaves fades out where it was, the ones that stay slide to their new place, new
  // ones fade in. `items` are {id, html, cls}; the box must be positioned.
  function patch(box, items, animate) {
    const m = motion(), move = !calm.matches;
    const here = [...box.children].filter((el) => !el.dataset.gone);
    const old = new Map(here.map((el) => [el.dataset.id, el]));
    const boxTop = box.getBoundingClientRect().top;
    const before = new Map(here.map((el) => [el, el.getBoundingClientRect().top]));
    here.forEach((el) => el.getAnimations().forEach((a) => a.cancel())); // measured first, so a running slide carries on from here
    const keep = new Set(items.map((i) => i.id));
    for (const [id, el] of old) {
      if (keep.has(id)) continue;
      const top = before.get(el) - boxTop;
      if (!animate || top > innerHeight * 2) { el.remove(); continue; }
      el.dataset.gone = '1';
      el.inert = true;
      el.classList.add('gone');
      el.style.top = `${top}px`;
      el.animate([{ opacity: 1 }, { opacity: 0, transform: move ? 'translateY(6px)' : 'none' }], { duration: m.fast, easing: m.ease, fill: 'forwards' })
        .onfinish = () => el.remove();
    }
    let cursor = box.firstElementChild;
    const fresh = [];
    for (const item of items) {
      let el = old.get(item.id);
      if (!el) {
        el = document.createElement('div');
        el.dataset.id = item.id;
        fresh.push(el);
      }
      el.className = item.cls;
      setHTML(el, item.html);
      while (cursor && cursor.dataset.gone) cursor = cursor.nextElementSibling;
      if (cursor === el) cursor = el.nextElementSibling;
      else box.insertBefore(el, cursor);
    }
    if (!animate) return;
    const top = box.getBoundingClientRect().top;
    for (const [el, was] of before) {
      if (el.dataset.gone || !el.isConnected) continue;
      const delta = (was - boxTop) - (el.getBoundingClientRect().top - top);
      if (delta && move) el.animate([{ transform: `translateY(${delta}px)` }, { transform: 'none' }], { duration: m.base, easing: m.ease });
    }
    fresh.forEach((el, i) => el.animate([{ opacity: 0, transform: move ? 'translateY(6px)' : 'none' }, { opacity: 1, transform: 'none' }],
      { duration: m.base, delay: Math.min(i * 30, 240), easing: m.ease, fill: 'backwards' }));
  }

  // One tooltip for anything with data-tip. It glides when it is already showing, and stays inside the window.
  let hiding;
  function showTip(el) {
    const tip = $('tip');
    clearTimeout(hiding);
    tip.textContent = el.dataset.tip;
    const r = el.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight;
    const x = Math.max(8, Math.min(document.documentElement.clientWidth - w - 8, r.left + r.width / 2 - w / 2));
    const y = r.top - h - 8 < 8 ? r.bottom + 8 : r.top - h - 8;
    tip.classList.toggle('glide', tip.classList.contains('show'));
    tip.style.transform = `translate(${Math.round(x)}px,${Math.round(y)}px)`;
    tip.classList.add('show');
  }
  const hideTip = (wait) => { clearTimeout(hiding); hiding = setTimeout(() => $('tip').classList.remove('show'), wait); };
  for (const [on, off] of [['mouseover', 'mouseout'], ['focusin', 'focusout']]) {
    document.addEventListener(on, (e) => { const t = e.target.closest && e.target.closest('[data-tip]'); if (t) showTip(t); });
    document.addEventListener(off, (e) => { if (e.target.closest && e.target.closest('[data-tip]')) hideTip(80); });
  }
  addEventListener('scroll', () => hideTip(0), true);
  document.addEventListener('click', () => hideTip(0));

  root.BoardUI = { calm, flash, setText, setHTML, forget, patch };
})(globalThis);
