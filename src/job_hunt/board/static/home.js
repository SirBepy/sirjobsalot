// The person's home folder on the page: the first-run screen on the board and the Profile page. The markup builders
// have no DOM, so tests/test_board_home_page.py runs them under node; the page wiring at the end runs in the browser only.
(function (root) {
  const node = typeof module !== 'undefined';
  const { esc } = node ? require('./cards.js') : root.BoardCards;

  const copyBtn = (text, label = 'Copy') => `<button type="button" class="btn" data-copy="${esc(text)}">${label}</button>`;
  const editBtn = (key, what) => `<button type="button" class="btn edit" data-open="${esc(key)}" aria-label="Edit ${esc(what)}: opens the file">`
    + '<span>Edit</span><i class="ph ph-arrow-square-out" aria-hidden="true"></i></button>';

  const RESTART = 'Your home folder is set up now. Restart the board once (tray icon, Restart board server) and this page follows it.';

  // What a board with an empty home shows instead of its lists: what happens next, what to tell the AI, where it lands.
  function firstRun(p) {
    const here = p.home.exists;
    return '<h2 id="ftitle">Set up your job hunt</h2>'
      + '<p class="lede">Your AI assistant interviews you for about half an hour: your work history, stack, pay floor and where you can work.</p>'
      + '<p>It saves your answers in a folder on this computer, and this board fills in from them. Nothing is sent to anyone.</p>'
      + (p.home.restart ? `<p class="fnote"><i class="ph ph-info" aria-hidden="true"></i><span>${esc(RESTART)}</span></p>` : '')
      + '<dl class="steps">'
      + `<div><dt>Tell your AI</dt><dd><code>${esc(p.onboarding.sentence)}</code>${copyBtn(p.onboarding.sentence)}</dd></div>`
      + `<div><dt>${here ? 'Your files live in' : 'Your files will be saved in'}</dt><dd><code>${esc(p.home.path)}</code>`
      + `${copyBtn(p.home.path, 'Copy path')}${here ? '<button type="button" class="btn" data-open="home">Open folder</button>' : ''}</dd></div>`
      + '</dl>';
  }

  const chips = (list, years) => list.map((n) => `<li>${esc(n)}${years && years[n] ? `<small>${esc(years[n])} yr</small>` : ''}</li>`).join('');

  function pay(p) {
    const head = `<div class="pch"><h2 id="pay-h">Pay floor</h2>${p.files.profile && p.files.profile.exists ? editBtn('profile', 'pay floor') : ''}</div>`;
    const note = p.pay_note ? `<details class="read"><summary>From your form answers</summary><pre class="doc">${esc(p.pay_note)}</pre></details>` : '';
    if (p.pay && p.pay.set) {
      const per = p.pay.period ? `per ${p.pay.period}` : '';
      const expected = p.pay.default_expected ? `<p class="sub">Typed where a form wants a figure and states no range: ${esc(p.pay.currency)} ${esc(p.pay.default_expected)}.</p>` : '';
      return `${head}<div class="big">${esc(p.pay.currency)} ${esc(p.pay.amount)}</div><div class="sub">${per ? `${esc(per)}. ` : ''}A job that pays less is skipped.</div>${expected}${note}`;
    }
    if (p.pay_note) return `${head}<pre class="doc">${esc(p.pay_note)}</pre>`;
    return `${head}<p class="none">Not set yet.</p><p class="sub">Your AI asks for it in the interview. A job that pays less is skipped, so this is the number to get right.</p>`;
  }

  function stack(p) {
    const s = p.stack, file = p.files.stack && p.files.stack.exists;
    const head = `<div class="pch"><h2 id="stack-h">Stack</h2>${file ? editBtn('stack', 'stack') : (p.years_note && p.files.form_answers && p.files.form_answers.exists ? editBtn('form_answers', 'years of experience') : '')}</div>`;
    if (s && s.filled) {
      const group = (title, list, cls) => (list.length ? `<h3>${title}</h3><ul class="chips ${cls}">${chips(list, s.years)}</ul>` : '');
      const facts = [s.want.length ? `Wants ${s.want.map(esc).join(', ')}` : '',
        s.min_level || s.max_level ? `${esc([s.min_level, s.max_level].filter(Boolean).join(' to '))}` : '',
        s.remote_only ? 'Remote only' : 'Onsite or hybrid considered', s.contract_types.length ? esc(s.contract_types.join(', ')) : ''].filter(Boolean);
      return `${head}${s.confirmed ? '' : '<p class="tag">Not confirmed yet</p>'}${group('Built around', s.core, 'core')}${group('Next to the main work', s.supporting, '')}`
        + `${group('Touched briefly', s.short, 'dim')}${group('Not for me', s.outside, 'dim')}<p class="sub facts">${facts.join(' · ')}</p>`;
    }
    if (p.years_note) return `${head}<h3>Years of experience</h3><pre class="doc">${esc(p.years_note)}</pre>`;
    return `${head}<p class="none">Not filled in yet.</p><p class="sub">Your AI builds this from the interview: what you can be hired for, how long you have used each technology, which titles to skip.</p>`;
  }

  function note(n) {
    const sub = n.exists ? `${n.lines} ${n.lines === 1 ? 'line' : 'lines'}` : 'Not written yet';
    const head = `<div class="pch"><div class="pt"><h2>${esc(n.title)}</h2><small>${esc(sub)}</small></div>${n.exists ? editBtn(n.key, n.title) : ''}</div>`;
    const where = `<p class="where">${esc(n.path)}</p>`;
    if (!n.exists) return `${head}${where}<p class="none">Your AI writes this during the interview.</p>`;
    const flag = n.template ? '<p class="tag">Still the template</p>' : '';
    const cut = n.truncated ? '<p class="sub">The file is long: edit it to read the rest.</p>' : '';
    return `${head}${where}${flag}<details class="read"><summary>Read it here</summary><pre class="doc">${esc(n.text)}</pre>${cut}</details>`;
  }

  // The whole Profile page body: a banner when the home is not ready, then the facts and the two notes.
  function profilePage(p) {
    const banner = p.state === 'empty'
      ? `<div class="pban"><b>Nothing is filled in yet.</b><span>Your AI collects all of this in the interview. Tell it:</span><code>${esc(p.onboarding.sentence)}</code>${copyBtn(p.onboarding.sentence)}</div>`
      : p.state === 'legacy'
        ? `<div class="pban"><b>These come from your older notes.</b><span>A home folder keeps them all in one place. This board uses it once it is set up at ${esc(p.home.path)}.</span></div>` : '';
    const restart = p.home.restart ? `<div class="pban"><b>Restart needed.</b><span>${esc(RESTART)}</span></div>` : '';
    const folder = p.home.active
      ? `<p class="homeline"><span>Read from</span><code>${esc(p.home.path)}</code>${copyBtn(p.home.path, 'Copy path')}${p.home.exists ? '<button type="button" class="btn" data-open="home">Open folder</button>' : ''}</p>`
      : `<p class="homeline"><span>Home folder, once set up</span><code>${esc(p.home.path)}</code>${copyBtn(p.home.path, 'Copy path')}</p>`;
    const problems = p.problems.length ? `<div class="problems" role="alert"><ul>${p.problems.map((x) => `<li>${esc(x)}</li>`).join('')}</ul></div>` : '';
    return `${problems}${banner}${restart}${folder}`
      + `<div class="pgrid"><div class="pcol"><section class="pcard" aria-labelledby="pay-h">${pay(p)}</section>`
      + `<section class="pcard" aria-labelledby="stack-h">${stack(p)}</section></div>`
      + `<div class="pcol">${p.notes.map((n) => `<section class="pcard" aria-label="${esc(n.title)}">${note(n)}</section>`).join('')}</div></div>`;
  }

  const api = { firstRun, profilePage, pay, stack, note, RESTART };
  if (node) { module.exports = api; return; }
  root.BoardHome = api;

  // --- the browser side: buttons that copy a text or open a file through the board server ---
  function say(text, err) {
    const el = document.getElementById('toast');
    if (!el) return;
    el.innerHTML = `<span>${esc(text)}</span>`;
    el.className = 'toast show' + (err ? ' err' : '');
    clearTimeout(say.t);
    say.t = setTimeout(() => { el.classList.remove('show'); }, err ? 7000 : 3200);
  }

  async function open(what, tell) {
    try {
      let res;
      try { res = await fetch('/api/open', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ what }) }); } catch (e) { throw new Error('the board server did not answer'); }
      const out = await res.json();
      if (!res.ok) throw new Error(out.error || res.statusText);
      tell(what === 'home' ? 'Opened the folder.' : 'Opened in your editor. Save it there; this page reads it again when you come back.');
    } catch (err) { tell(err.message, true); }
  }

  // True when the click was one of ours. `tell` shows a message; the board passes its own toast.
  api.act = function (e, tell = say) {
    const copy = e.target.closest('[data-copy]'), edit = e.target.closest('[data-open]');
    if (copy) {
      const done = () => { const was = copy.textContent; copy.textContent = 'Copied'; setTimeout(() => { copy.textContent = was; }, 1600); };
      (navigator.clipboard ? navigator.clipboard.writeText(copy.dataset.copy) : Promise.reject(new Error('no clipboard')))
        .then(done, () => tell('Copying was blocked. Select the text and copy it by hand.', true));
      return true;
    }
    if (edit) { open(edit.dataset.open, tell); return true; }
    return false;
  };

  if (document.body && document.body.dataset.page === 'profile') {
    const box = document.getElementById('prof');
    let drawn = '';
    // Only a changed page is written, so a fold the person opened stays open when the page reads again.
    const draw = (p) => {
      const html = profilePage(p);
      if (html !== drawn) { box.innerHTML = html; drawn = html; }
      box.setAttribute('aria-busy', 'false');
    };
    const read = async () => {
      try {
        const res = await fetch('/api/profile'), out = await res.json();
        if (!res.ok) throw new Error(out.error || res.statusText);
        draw(out);
      } catch (err) { drawn = ''; box.innerHTML =`<p class="empty">The profile could not be read: ${esc(err.message)}</p>`; }
    };
    document.addEventListener('click', (e) => { api.act(e); });
    // Coming back from the editor reads the files again, so a saved edit shows without a reload.
    addEventListener('focus', read);
    read();
  }
})(typeof globalThis !== 'undefined' ? globalThis : this);
