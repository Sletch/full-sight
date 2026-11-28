/* FULL SIGHT - CLEANUP: the years of buildup on an old PC, cleared one confirmed click at a time.
   CACHES rebuild themselves · LEFTOVERS go to quarantine first (undo puts them back) · APPS use their own uninstaller ·
   BROKEN entries point at files that are long gone · QUARANTINE is where moved folders wait until you delete them for good. */
'use strict';
(() => {
  const C = { d: null, sub: localStorage.getItem('fs.clean') || 'caches', loaded: 0, appf: 'notused', sort: 'size', q: '', busy: false, last: null,
    sel: { caches: new Set(), leftovers: new Set(), broken: new Set(), quarantine: new Set() } };  // sel: the ticked boxes, per list
  const SUBS = [['caches', 'CACHES'], ['leftovers', 'LEFTOVERS'], ['apps', 'APPS'], ['broken', 'BROKEN'], ['quarantine', 'QUARANTINE']];
  // space bar: categorical slots validated for the dark panel (adjacent CVD dE >= 10); quarantine is a neutral (already set aside)
  const COL = { caches: '#0fa2c2', apps: '#d55181', leftovers: '#9085e9', quarantine: '#5d6678' };
  const APPF = [['notused', 'NOT USED'], ['unsure', 'NOT SURE'], ['rare', 'RARELY'], ['dev', 'DEV TOOLS'], ['used', 'IN USE'], ['keep', 'KEPT'], ['all', 'ALL']];
  const WIN = { caches: 'free space now - these rebuild themselves', leftovers: 'folders of apps that are long gone', apps: 'apps Windows never saw you open', quarantine: 'already moved, waiting for you' };

  tab('clean', {
    html: `<section class="panel"><div class="ph"><h2>CLEANUP</h2><span class="ph-sub" id="cl-sub"></span>
        <div class="ph-r"><button class="btn go sm" id="cl-scan">SCAN THIS PC</button></div></div>
        <div id="cl-prog" class="cl-prog" hidden><div class="bar1"><i id="cl-pbar"></i></div><span id="cl-ptxt"></span></div>
        <div class="statrow" id="cl-stats"></div><div id="cl-space"></div></section>
      <div class="subnav" id="cl-nav">${SUBS.map(([k, l]) => `<button data-s="${k}">${l}<span class="sn-n" id="cl-n-${k}"></span></button>`).join('')}
        <input id="cl-q" type="search" placeholder="Filter... ( / )" style="margin-left:auto;width:220px"></div>
      <div id="cl-body"></div>`,
    init(el) {
      $('#cl-scan').onclick = scan;
      $('#cl-nav').onclick = e => { const b = e.target.closest('button[data-s]'); if (b) { C.sub = b.dataset.s; localStorage.setItem('fs.clean', C.sub); draw(); } };
      $('#cl-q').oninput = e => { C.q = e.target.value.toLowerCase(); body(); };
      el.addEventListener('click', e => {
        const t = e.target;
        if (t.matches('input[data-tick]')) return tick(t, e.shiftKey);
        if (t.id === 'cl-all') return tickAll(t.checked);
        if (t.closest('#cl-selclear')) { C.sel[C.sub].clear(); return paintSel(); }
        const bk = t.closest('[data-bulk]'); if (bk) return bulk(+bk.dataset.bulk);
        const f = t.closest('[data-appf]'); if (f) { C.appf = f.dataset.appf; body(); }
        const s = t.closest('[data-sort]'); if (s) { C.sort = s.dataset.sort; body(); }
        const r = t.closest('[data-look]'); if (r) act({ action: 'reveal_path', path: r.dataset.look }, true).then(x => { if (!x.ok) toast(x.msg, false); });
        const g = t.closest('[data-gosub]'); if (g) { C.sub = g.dataset.gosub; localStorage.setItem('fs.clean', C.sub); draw(); }
        const u = t.closest('[data-putback]'); if (u) putBack(u.dataset.putback);
        const x = t.closest('[data-binit]'); if (x) binIt(x.dataset.binit);
        if (t.closest('[data-scan]')) scan();
      });
      document.addEventListener('fs:fixed', () => { if (S.tab === 'clean' && !C.busy) load(); });  // a tick-box run reloads once at the end
    },
    show() { load(); },
    render() { if (C.d && C.d.state === 'running' && Date.now() - C.loaded > 1500) load(); },
  });

  async function load() {
    try { C.d = await api('/api/cleanup'); C.loaded = Date.now(); draw(); }
    catch (e) { $('#cl-body').innerHTML = `<div class="empty">The engine didn't answer (${esc(e.message)}).</div>`; }
  }
  async function scan() {
    const r = await act({ action: 'cleanup_scan' }, true);
    toast(r.msg, r.ok);
    load();
  }

  // ---------------------------------------------------------------- numbers
  const since = t => {
    const d = (Date.now() / 1000 - t) / 86400;
    return d < 1 ? 'today' : d < 2 ? 'yesterday' : d < 60 ? Math.round(d) + ' days ago' : d < 730 ? Math.round(d / 30.4) + ' months ago' : (d / 365).toFixed(d < 3650 ? 1 : 0) + ' years ago';
  };
  const ageTxt = days => days < 60 ? days + ' days' : days < 730 ? Math.round(days / 30.4) + ' months' : (days / 365).toFixed(1) + ' years';
  const sz = (b, complete) => fmtB(b) + (complete === false ? '+' : '');
  const appBytes = a => (a.kb || 0) * 1024;
  const hit = (...s) => !C.q || s.join(' ').toLowerCase().includes(C.q);
  function totals(d) {
    const caches = (d.caches || []).filter(c => !c.done), orph = (d.orphans || []).filter(o => !o.done);
    const unused = (d.apps || []).filter(a => a.verdict === 'unused' && !a.done);
    const q = (d.quarantine || []).filter(x => !x.undone);
    return {
      caches, orph, unused, q, broken: (d.broken || []).filter(b => !b.done),
      cb: caches.reduce((a, c) => a + c.bytes, 0), ob: orph.reduce((a, o) => a + o.bytes, 0),
      ab: unused.reduce((a, x) => a + appBytes(x), 0), qb: q.reduce((a, x) => a + x.bytes, 0),
      unsure: (d.apps || []).filter(a => a.verdict === 'unknown').length,
    };
  }

  // ---------------------------------------------------------------- the top panel + sub-nav
  function draw() {
    const d = C.d;
    if (!d) return;
    const run = d.state === 'running';
    $('#cl-scan').textContent = run ? 'SCANNING...' : d.t ? 'SCAN AGAIN' : 'SCAN THIS PC';
    $('#cl-scan').disabled = run;
    $('#cl-prog').hidden = !run;
    if (run) { $('#cl-pbar').style.width = (d.pct || 2) + '%'; $('#cl-ptxt').textContent = `Looking at ${d.phase || '...'} - you can keep using Full Sight.`; }
    $('#cl-sub').textContent = d.t ? `last scan ${since(d.t)} (${when(d.t)}) · took ${d.took}s${d.admin_scan ? '' : ' · without admin'}` : 'nothing scanned yet';
    $$('#cl-nav button').forEach(b => b.classList.toggle('on', b.dataset.s === C.sub));
    if (!d.t) {
      $('#cl-stats').innerHTML = '';
      $('#cl-space').innerHTML = '';
      $$('#cl-nav .sn-n').forEach(e => { e.textContent = ''; });
      $('#cl-body').innerHTML = run ? '<div class="empty">Scanning... the first results land in about a minute.</div>' : hero();
      return;
    }
    const T = totals(d);
    $('#cl-stats').innerHTML = [
      [fmtB(T.cb), 'CACHES TO CLEAR', 'caches'], [`${T.orph.length} · ${fmtB(T.ob)}`, 'LEFTOVER FOLDERS', 'leftovers'],
      [`${T.unused.length} · ${fmtB(T.ab)}`, 'APPS NOT USED', 'apps'], [T.unsure, 'APPS NOT SURE', 'apps'],
      [T.broken.length, 'BROKEN ENTRIES', 'broken'], [fmtB(T.qb), 'IN QUARANTINE', 'quarantine'],
    ].map(([b, s, k]) => `<div class="stat clickable" data-gosub="${k}"><b>${b}</b><span>${s}</span></div>`).join('');
    $('#cl-space').innerHTML = spaceBar(T);
    const n = { caches: T.caches.length, leftovers: T.orph.length, apps: T.unused.length + T.unsure, broken: T.broken.length, quarantine: T.q.length };
    for (const [k] of SUBS) { const e = $('#cl-n-' + k); if (e) e.textContent = n[k] || ''; }
    body();
  }
  function hero() {
    return `<section class="panel cl-hero"><div class="cl-hero-in">
      <div class="cl-big">&#129529;</div>
      <h3>Find the buildup</h3>
      <p>Full Sight looks - it doesn't touch anything until you click a button on a result.</p>
      <div class="checks"><div>&#128230; <b>Apps you never open</b> - from Windows' own records (Start menu, Explorer, Steam${isAdmin() ? ', Prefetch' : ''})</div>
        <div>&#128193; <b>Leftover folders</b> of apps that are long gone - quarantined first, so UNDO puts them back</div>
        <div>&#128279; <b>Broken entries</b> - startup items, tasks and services pointing at deleted files</div>
        <div>&#129529; <b>Caches</b> that rebuild themselves - pip, npm, NuGet, Gradle, shader caches, crash dumps</div></div>
      <button class="btn go" data-scan>SCAN THIS PC</button>
      <div class="hint">Takes about a minute on an old drive. ${isAdmin() ? '' : 'Tip: run Full Sight as admin for better "last used" dates and the Program Files leftovers.'}</div></div></section>`;
  }
  function spaceBar(T) {
    const seg = [['caches', 'Caches', T.cb], ['apps', 'Apps not used', T.ab], ['leftovers', 'Leftover folders', T.ob], ['quarantine', 'In quarantine', T.qb]].filter(s => s[2] > 0);
    const tot = seg.reduce((a, s) => a + s[2], 0);
    if (!tot) return '<div class="hint">Nothing left to reclaim. Nice and tidy.</div>';
    return `<div class="space"><div class="space-h"><b>${fmtB(tot)}</b> <span class="muted">you could get back</span></div>
      <div class="space-bar">${seg.map(([k, l, b]) => `<i data-gosub="${k}" style="flex:${Math.max(b / tot, 0.012)};background:${COL[k]}" data-tip="${l}: ${fmtB(b)} (${Math.round(b / tot * 100)}%) - ${WIN[k]}"></i>`).join('')}</div>
      <div class="space-key">${seg.map(([k, l, b]) => `<span data-gosub="${k}"><i style="background:${COL[k]}"></i>${l} <b>${fmtB(b)}</b></span>`).join('')}</div></div>`;
  }
  function body() {
    const el = $('#cl-body');
    if (!el || !C.d || !C.d.t) return;
    ({ caches, leftovers, apps, broken, quarantine })[C.sub](el, C.d);
    paintSel();
  }

  // ---------------------------------------------------------------- CACHES
  function caches(el, d) {
    const L = (d.caches || []).filter(c => hit(c.label, c.note, c.dirs.join(' ')));
    const max = Math.max(1, ...L.map(c => c.bytes));
    const card = c => `<div class="card${c.done ? ' done' : ''}" data-k="c:${esc(c.id)}">
        <div class="ct"><span class="ct-l">${c.done ? '' : tickBox('caches', c)}<span class="cn">${esc(c.label)}</span></span><b class="cl-size">${c.done ? '&#10003;' : sz(c.bytes, c.complete)}</b></div>
        <div class="bar1"><i style="width:${Math.max(2, c.bytes / max * 100)}%;background:${COL.caches}"></i></div>
        <div class="cd">${esc(c.note)}</div>
        <div class="cs trunc" data-tip="${esc(c.dirs.join('\n'))}">${esc(c.dirs[0])}${c.dirs.length > 1 ? ` +${c.dirs.length - 1}` : ''} &middot; ${fmtN(c.files)} files</div>
        <div class="ce">${c.admin ? (isAdmin() ? pill('good', 'ADMIN &#10003;') : pill('crit', 'NEEDS ADMIN')) : ''}${c.fixes[0].risk === 'careful' ? pill('warn', 'CAREFUL') : ''}</div>
        ${c.done ? `<div class="hint">&#10003; ${esc(c.done)}</div>` : fixBtns('cl:c:' + c.id, c.fixes, null, 1)}</div>`;
    const win = [
      { op: 'open', label: 'Open Disk Cleanup', why: "Windows' own cleaner: old Windows Update files, upgrade leftovers, delivery files - often several GB. Pick 'Clean up system files' in it.", risk: 'safe', undo: false, args: { target: 'cleanmgr' } },
      { op: 'open', label: 'Open Storage Sense', why: 'Windows can clear temp files and the Recycle Bin by itself every month.', risk: 'safe', undo: false, args: { target: 'storage' } },
    ];
    const rb = d.recycle || [0, 0];
    el.innerHTML = `<section class="panel"><div class="ph"><h2>CACHES</h2><span class="ph-sub">files that programs re-create when they need them - clearing them is safe</span></div>
      ${L.some(c => !c.done) ? selbar('caches') : ''}
      ${L.length ? `<div class="cards">${L.map(card).join('')}</div>` : '<div class="empty">No caches worth clearing.</div>'}
      <h4 class="lt-h">WINDOWS' OWN CLEANERS</h4>
      <div class="cards"><div class="card"><div class="ct"><span class="cn">Recycle Bin</span><b class="cl-size">${fmtB(rb[0])}</b></div>
        <div class="cd">${rb[1] ? `${fmtN(rb[1])} item${rb[1] === 1 ? '' : 's'} waiting to be emptied.` : 'Empty.'} Disk Cleanup can empty it too.</div>${fixBtns('cl:win', win, null, 2)}</div></div>
      ${isAdmin() ? '' : '<div class="hint" style="margin-top:8px">Some caches (Windows temp, crash dumps, old update downloads) need admin - start Full Sight with FullSight.bat and click Yes.</div>'}</section>`;
  }
  // ---------------------------------------------------------------- LEFTOVERS
  function leftovers(el, d) {
    const L = (d.orphans || []).filter(o => hit(o.name, o.path, o.where));
    const max = Math.max(1, ...L.map(o => o.bytes));
    const row = o => `<div class="cl-row${o.done ? ' done' : ''}" data-k="${esc(o.path)}">
        ${o.done ? '<span class="cl-ic">&#128193;</span>' : tickBox('leftovers', o)}
        <div class="cl-main"><b>${esc(o.name)}</b> ${pill('', esc(o.where.toUpperCase()))}${o.mine ? ' ' + pill('warn', 'MAY HOLD YOUR DATA') : ''}${o.onpath ? ' ' + pill('warn', 'ON YOUR PATH') : ''}
          <div class="muted mono trunc" data-tip="${esc(o.path)}">${esc(o.path)}</div></div>
        <div class="cl-sz"><b>${sz(o.bytes, o.complete)}</b><div class="bar1"><i style="width:${Math.max(2, o.bytes / max * 100)}%;background:${COL.leftovers}"></i></div><span class="muted">${fmtN(o.files)} files</span></div>
        <div class="cl-age" data-tip="Nothing in it changed for this long">untouched<br><b>${ageTxt(o.age_days)}</b></div>
        <div class="cl-act">${o.done ? `<span class="good-t">&#10003; in quarantine</span> <a href="#" data-gosub="quarantine">see</a>`
          : `<button class="btn xs" data-look="${esc(o.path)}" data-tip="Open it in Explorer first">LOOK INSIDE</button>${fixBtns('cl:o:' + o.path, o.fixes, null, 1)}`}</div></div>`;
    el.innerHTML = `<section class="panel"><div class="ph"><h2>LEFTOVER FOLDERS</h2><span class="ph-sub">${L.length} folders · ${fmtB(L.filter(o => !o.done).reduce((a, o) => a + o.bytes, 0))}</span></div>
      <div class="hint" style="margin:-4px 0 10px">Listed only when no installed app owns it, nothing running, starting or on a service uses it, and nothing in it changed for 6+ months.
        <b>Move to quarantine</b> moves it on the same drive (instant) - UNDO in CHANGES or PUT BACK in QUARANTINE restores it. Delete for good only when you're sure.</div>
      ${L.some(o => !o.done) ? selbar('leftovers') : ''}
      <div class="cl-list">${L.map(row).join('') || '<div class="empty">No leftovers found. Tidy!</div>'}</div>
      ${!isAdmin() ? '<div class="hint" style="margin-top:8px">Folders in Program Files and ProgramData need admin to move - the AppData ones work right away.</div>' : ''}</section>`;
  }

  // ---------------------------------------------------------------- APPS
  function lastTxt(a) {
    if (a.how === 'running now') return '<span class="good-t">running right now</span>';
    if (a.last) return `${since(a.last)} <span class="muted">- ${esc(a.how)}</span>`;
    if (a.how === 'Steam: never played') return 'never played <span class="muted">- Steam</span>';
    return `<span class="muted">no record of it opening</span>${a.changed ? `<div class="muted" data-tip="When anything in its folder last changed (updates count too)">files changed ${since(a.changed)}</div>` : ''}`;
  }
  function apps(el, d) {
    const A = d.apps || [];
    const pick = { notused: a => a.verdict === 'unused', unsure: a => a.verdict === 'unknown', rare: a => a.verdict === 'rare', dev: a => a.dev && a.verdict !== 'keep',
      used: a => a.verdict === 'used', keep: a => a.verdict === 'keep', all: () => true }[C.appf];
    const L = A.filter(pick).filter(a => hit(a.name, a.pub, a.loc));
    L.sort(C.sort === 'name' ? (x, y) => x.name.localeCompare(y.name) : C.sort === 'last' ? (x, y) => (x.last || 0) - (y.last || 0) : (x, y) => appBytes(y) - appBytes(x));
    const max = Math.max(1, ...L.map(appBytes));
    const cnt = k => A.filter({ notused: a => a.verdict === 'unused', unsure: a => a.verdict === 'unknown', rare: a => a.verdict === 'rare', dev: a => a.dev && a.verdict !== 'keep',
      used: a => a.verdict === 'used', keep: a => a.verdict === 'keep', all: () => true }[k]).length;
    const row = a => `<div class="cl-row${a.done ? ' done' : ''}">
        <span class="cl-ic">${a.dev ? '&#128736;' : a.kind === 'driver' ? '&#9881;' : '&#128230;'}</span>
        <div class="cl-main"><b>${esc(a.name)}</b>${a.dev ? ' ' + pill('info', 'DEV TOOL') : ''}${a.kind ? ' ' + pill('good', a.kind === 'keep' ? 'KEEP LIST' : a.kind.toUpperCase()) : ''}${a.ports.length ? ' ' + pill('warn', 'OPENS ' + esc(a.ports.slice(0, 3).join(', '))) : ''}
          <div class="muted trunc">${esc(a.pub || 'unknown publisher')}${a.ver ? ' · v' + esc(a.ver) : ''}${a.date ? ' · installed ' + esc(a.date) : ''}</div></div>
        <div class="cl-sz"><b>${a.kb ? fmtB(appBytes(a)) : '?'}</b><div class="bar1"><i style="width:${Math.max(2, appBytes(a) / max * 100)}%;background:${COL.apps}"></i></div></div>
        <div class="cl-last">${lastTxt(a)}</div>
        <div class="cl-act">${a.done ? `<span class="good-t">&#10003; ${esc(a.done)}</span>` : fixBtns('cl:a:' + a.key, a.fixes, null, 1)}</div></div>`;
    el.innerHTML = `<section class="panel"><div class="ph"><h2>INSTALLED APPS</h2><span class="ph-sub">${A.length} apps · uninstalling always runs the app's own uninstaller</span>
        <div class="ph-r"><div class="seg">${[['size', 'SIZE'], ['last', 'LAST USED'], ['name', 'NAME']].map(([k, l]) => `<button data-sort="${k}" class="${C.sort === k ? 'on' : ''}">${l}</button>`).join('')}</div></div></div>
      <div class="chips cl-chips">${APPF.map(([k, l]) => `<button class="chip${C.appf === k ? ' on' : ''}" data-appf="${k}">${l} <span class="muted">${cnt(k)}</span></button>`).join('')}</div>
      <div class="hint" style="margin:6px 0 10px">${{ notused: 'Windows remembers you opening these, but not for 6+ months' + (d.admin_scan ? ' (or never - Prefetch has no record either).' : '.'),
        unsure: "Windows has no record of you opening these from the Start menu, Explorer or Steam. They may be launched another way (a game launcher, the command line) - you know best." + (d.admin_scan ? '' : ' Scan as admin to also check Prefetch.'),
        rare: 'Opened in the last 2-6 months.', dev: 'Developer tools - SDKs, runtimes, editors, databases. If you no longer code on this PC, these may be leftovers.', used: 'Opened in the last 2 months - kept.',
        keep: 'Drivers, runtimes and the keep list (VPN apps, antivirus, Python, Git, NVIDIA driver, VC++, and anything in your own keep.json) - never offered for removal.', all: 'Everything installed.' }[C.appf]}</div>
      <div class="cl-list">${L.map(row).join('') || '<div class="empty">Nothing here.</div>'}</div></section>`;
  }

  // ---------------------------------------------------------------- BROKEN
  function broken(el, d) {
    const L = (d.broken || []).filter(b => hit(b.name, b.detail, b.missing));
    const ic = { startup: ['&#128640;', 'STARTUP'], task: ['&#9200;', 'TASK'], service: ['&#9881;', 'SERVICE'] };
    el.innerHTML = `<section class="panel"><div class="ph"><h2>BROKEN ENTRIES</h2><span class="ph-sub">things that try to start a program that no longer exists</span></div>
      ${L.some(b => !b.done) ? selbar('broken') : ''}
      <div class="cl-list">${L.map(b => `<div class="cl-row${b.done ? ' done' : ''}" data-k="${esc(b.kind + ':' + b.name)}">${b.done ? `<span class="cl-ic">${ic[b.kind][0]}</span>` : tickBox('broken', b)}
          <div class="cl-main"><b>${esc(b.name)}</b> ${pill('', ic[b.kind][1])}<div class="muted mono trunc" data-tip="${esc(b.detail)}">${esc(b.detail)}</div>
          <div class="trunc"><span class="crit-t">missing:</span> <span class="mono">${esc(b.missing)}</span></div></div>
          <div class="cl-act">${b.done ? '<span class="good-t">&#10003; removed</span>' : fixBtns('cl:b:' + b.kind + b.name, b.fixes, null, 1)}</div></div>`).join('')
        || '<div class="empty">Nothing broken - every startup item, task and service points at a real file.</div>'}</div>
      <div class="hint" style="margin-top:8px">Each one is backed up first (registry export or task copy) - UNDO in CHANGES restores it.</div></section>`;
  }

  // ---------------------------------------------------------------- QUARANTINE
  const base = p => (p || '').split('\\').filter(Boolean).pop() || p;
  function quarantine(el, d) {
    const L = (d.quarantine || []).filter(x => !x.undone && hit(x.path, x.from));
    const tot = L.reduce((a, x) => a + x.bytes, 0);
    el.innerHTML = `<section class="panel"><div class="ph"><h2>QUARANTINE</h2><span class="ph-sub">${L.length} folder${L.length === 1 ? '' : 's'} · ${fmtB(tot)} waiting</span></div>
      <div class="hint" style="margin:-4px 0 10px">Moved, not deleted. Use the PC for a while - if nothing complains, delete them for good to get the space back. PUT BACK restores a folder exactly where it was.</div>
      ${L.length ? selbar('quarantine') : ''}
      <div class="cl-list">${L.map(x => `<div class="cl-row" data-k="${esc(x.path)}">${tickBox('quarantine', x)}
          <div class="cl-main"><b>${esc(base(x.from || x.path))}</b> <span class="muted">moved ${since(x.t)}</span>
            <div class="muted mono trunc" data-tip="Was: ${esc(x.from || '?')}\nNow: ${esc(x.path)}">${esc(x.from || x.path)}</div></div>
          <div class="cl-sz"><b>${sz(x.bytes, x.complete)}</b><span class="muted">${fmtN(x.files)} files</span></div>
          <div class="cl-act"><button class="btn xs" data-look="${esc(x.path)}">LOOK INSIDE</button>${x.eid ? `<button class="btn xs go" data-putback="${esc(x.eid)}">&#8630; PUT BACK</button>` : ''}
            <button class="btn xs danger" data-binit="${esc(x.path)}">DELETE FOR GOOD</button></div></div>`).join('')
        || '<div class="empty">Quarantine is empty. Folders you move from LEFTOVERS wait here.</div>'}</div></section>`;
  }
  async function putBack(eid) {
    const ok = await confirmBox('Put it back?', '<p>The folder moves back to exactly where it was.</p>', 'PUT BACK', 'go');
    if (!ok) return;
    await act({ action: 'undo', id: eid });
    load();
  }
  const binFix = x => ({ op: 'quarantine_empty', label: `Delete ${base(x.from || x.path)} for good`, risk: 'careful', undo: false,
    why: `${fmtB(x.bytes)} is deleted permanently - this one can't be undone. Only do it once you're sure nothing needs it.`, args: { path: x.path } });
  async function binIt(path) {
    const x = (C.d.quarantine || []).find(q => q.path === path);
    if (x) await runFix(binFix(x), null);
  }

  // ---------------------------------------------------------------- TICK BOXES: pick several, confirm once, they run one by one
  const BULK = {
    caches: { list: d => (d.caches || []).filter(c => !c.done), key: c => 'c:' + c.id, name: c => c.label, bytes: c => c.bytes, noun: ['cache', 'caches'],
      can: c => !c.admin || isAdmin(), cant: 'Needs admin: start Full Sight with FullSight.bat', pre: c => c.fixes[0].risk === 'safe', safe: true,
      acts: [{ label: 'CLEAR', cls: 'go', verb: 'Clearing', ic: '&#129529;', done: 'cleared', go: 'CLEAR THEM', run: c => runFix(c.fixes[0], null, true),
        title: n => `Clear ${n} cache${n === 1 ? '' : 's'}?`,
        body: b => `<p>Frees about <b>${fmtB(b)}</b>. Programs rebuild these when they need them (a game may stutter once while its shaders rebuild).</p>`,
        facts: `${pill('good', 'SAFE')} ${pill('serious', 'ONE-WAY - THEY REBUILD')} ${pill('info', 'FILES IN USE ARE SKIPPED')}` }] },
    leftovers: { list: d => (d.orphans || []).filter(o => !o.done), key: o => o.path, name: o => o.name, bytes: o => o.bytes, noun: ['folder', 'folders'],
      can: o => isAdmin() || !/^Program/.test(o.where), cant: 'Program Files and ProgramData folders need admin: start Full Sight with FullSight.bat', pre: o => !o.mine && !o.onpath, safe: true,
      acts: [{ label: 'MOVE TO QUARANTINE', cls: 'go', verb: 'Moving', ic: '&#128193;', done: 'moved to quarantine', go: 'MOVE THEM', run: o => runFix(o.fixes[0], null, true),
        title: n => `Move ${n} folder${n === 1 ? '' : 's'} to quarantine?`,
        body: b => `<p><b>${fmtB(b)}</b> moves into Full Sight's quarantine on the same drive - nothing is deleted. PUT BACK in QUARANTINE (or UNDO in CHANGES) restores any of them.</p>`,
        facts: `${pill('good', 'UNDOABLE')} ${pill('info', 'SAME DRIVE - INSTANT')}` }] },
    broken: { list: d => (d.broken || []).filter(b => !b.done), key: b => b.kind + ':' + b.name, name: b => b.name, bytes: () => 0, noun: ['entry', 'entries'],
      can: b => isAdmin() || !needsAdmin(b.fixes[0]), cant: 'Needs admin: start Full Sight with FullSight.bat', pre: () => true,
      acts: [{ label: 'REMOVE', cls: 'go', verb: 'Removing', ic: '&#128279;', done: 'removed', go: 'REMOVE THEM', run: b => runFix(b.fixes[0], null, true),
        title: n => `Remove ${n} broken entr${n === 1 ? 'y' : 'ies'}?`,
        body: () => '<p>Each one tries to start a program that no longer exists. Each is backed up first - UNDO in CHANGES restores it.</p>',
        facts: `${pill('good', 'SAFE')} ${pill('good', 'UNDOABLE')}` }] },
    quarantine: { list: d => (d.quarantine || []).filter(x => !x.undone), key: x => x.path, name: x => base(x.from || x.path), bytes: x => x.bytes, noun: ['folder', 'folders'],
      can: () => true, pre: () => true,
      acts: [{ label: 'PUT BACK', cls: 'go', verb: 'Putting back', ic: '&#8630;', done: 'put back', go: 'PUT THEM BACK', need: x => !!x.eid, run: x => act({ action: 'undo', id: x.eid }, true),
        title: n => `Put ${n} folder${n === 1 ? '' : 's'} back?`, body: () => '<p>Each folder moves back to exactly where it was.</p>', facts: pill('good', 'SAFE') },
      { label: 'DELETE FOR GOOD', cls: 'danger', verb: 'Deleting', ic: '&#128465;', done: 'deleted for good', go: 'DELETE FOR GOOD', run: x => runFix(binFix(x), null, true),
        title: n => `Delete ${n} folder${n === 1 ? '' : 's'} for good?`, body: b => `<p><b>${fmtB(b)}</b> is deleted permanently. This can't be undone.</p>`,
        facts: `${pill('warn', 'CAREFUL')} ${pill('serious', 'ONE-WAY')}` }] },
  };
  function tickBox(sub, x) {
    const B = BULK[sub], can = B.can(x);
    return `<label class="tick cl-ic"${can ? '' : ` data-tip="${esc(B.cant)}"`}><input type="checkbox" data-tick="${esc(B.key(x))}"${can ? '' : ' disabled'} aria-label="Select ${esc(B.name(x))}"></label>`;
  }
  function selbar(sub) {
    return `<div class="selbar"><label class="sb-all"><input type="checkbox" id="cl-all"> SELECT ALL</label><span class="sb-n" id="cl-seln"></span>
      <span class="sb-r"><button class="btn xs" id="cl-selclear" hidden>UNTICK</button>${BULK[sub].acts.map((a, i) => `<button class="btn sm ${a.cls}" data-bulk="${i}" disabled>${a.label}</button>`).join('')}</span></div>`;
  }
  const keyed = B => new Map(B.list(C.d).map(x => [B.key(x), x]));
  function paintSel() {
    const B = BULK[C.sub];
    if (!B || !C.d || !$('#cl-all')) return;
    const set = C.sel[C.sub], byKey = keyed(B);
    for (const k of [...set]) if (!byKey.has(k)) set.delete(k);          // done or gone since
    const boxes = $$('#cl-body input[data-tick]');
    for (const i of boxes) {
      i.checked = set.has(i.dataset.tick);
      const r = i.closest('[data-k]'); if (r) r.classList.toggle('sel', i.checked);
      if (C.busy) i.disabled = true;
    }
    const live = boxes.filter(i => !i.disabled), pre = live.filter(i => B.pre(byKey.get(i.dataset.tick)));
    const all = $('#cl-all'), on = pre.filter(i => i.checked).length;
    all.checked = pre.length > 0 && on === pre.length;
    all.indeterminate = set.size > 0 && !all.checked;
    all.disabled = C.busy || !live.length;
    const sel = [...set].map(k => byKey.get(k)), bytes = sel.reduce((a, x) => a + (B.bytes(x) || 0), 0);
    if (!C.busy) {
      const pb = pre.reduce((a, i) => a + (B.bytes(byKey.get(i.dataset.tick)) || 0), 0), careful = live.length - pre.length;
      $('#cl-seln').innerHTML = set.size ? `<b>${set.size}</b> ${B.noun[set.size === 1 ? 0 : 1]} selected${bytes ? ` · <b>${fmtB(bytes)}</b>` : ''}`
        : !live.length ? `<span class="muted">${esc(B.cant || 'Nothing to tick here.')}</span>`
        : `<span class="muted">&larr; ticks ${B.safe ? `the ${pre.length} safe one${pre.length === 1 ? '' : 's'}` : `all ${pre.length}`}${pb ? ` (${fmtB(pb)})` : ''}${careful ? ` - the ${careful} CAREFUL one${careful === 1 ? '' : 's'} you tick yourself` : ''} · shift-click ticks a range</span>`;
    }
    for (const b of $$('#cl-body [data-bulk]')) {
      const a = B.acts[+b.dataset.bulk], m = sel.filter(x => !a.need || a.need(x)).length;
      b.disabled = C.busy || !m;
      b.textContent = m ? `${a.label} (${m})` : a.label;
    }
    $('#cl-selclear').hidden = C.busy || !set.size;
  }
  function tick(i, shift) {
    const set = C.sel[C.sub], k = i.dataset.tick, on = i.checked;
    if (shift && C.last && C.last !== k) {                                 // shift-click: everything between the last box and this one
      const keys = $$('#cl-body input[data-tick]').filter(x => !x.disabled).map(x => x.dataset.tick), a = keys.indexOf(C.last), b = keys.indexOf(k);
      if (a >= 0 && b >= 0) for (const x of keys.slice(Math.min(a, b), Math.max(a, b) + 1)) { if (on) set.add(x); else set.delete(x); }
    }
    if (on) set.add(k); else set.delete(k);
    C.last = k;
    paintSel();
  }
  function tickAll(on) {
    const B = BULK[C.sub], set = C.sel[C.sub], byKey = keyed(B);
    if (!on) set.clear();
    else for (const i of $$('#cl-body input[data-tick]')) if (!i.disabled && B.pre(byKey.get(i.dataset.tick))) set.add(i.dataset.tick);
    paintSel();
  }
  async function bulk(ai) {
    const sub = C.sub, B = BULK[sub], A = B.acts[ai], byKey = keyed(B);
    const L = [...C.sel[sub]].map(k => byKey.get(k)).filter(x => x && (!A.need || A.need(x)));
    if (!L.length || C.busy) return;
    const n = L.length, tot = L.reduce((a, x) => a + (B.bytes(x) || 0), 0);
    const ok = await confirmBox(A.title(n), `${A.body(tot)}
      <div class="plan-list">${L.map(x => `<div>${A.ic} <b>${esc(B.name(x))}</b> <span class="muted">${B.bytes(x) ? fmtB(B.bytes(x)) : ''}</span>${B.pre(x) ? '' : ' ' + pill('warn', 'CAREFUL')}</div>`).join('')}</div>
      <div class="facts">${A.facts}</div>`, A.go, A.cls === 'danger' ? 'danger' : 'go');
    if (!ok) return;
    C.busy = true;
    paintSel();
    const job = busyBatch(`${A.verb} ${n} ${B.noun[n === 1 ? 0 : 1]}`);
    let good = 0; const bad = [];
    for (const [i, x] of L.entries()) {
      const k = B.key(x), row = $$('#cl-body [data-k]').find(r => r.dataset.k === k), line = $('#cl-seln');
      job.set(`${A.verb} ${i + 1} of ${n}: ${B.name(x)}`);
      if (line) line.innerHTML = `${A.verb} <b>${i + 1}</b> of ${n} - ${esc(B.name(x))}...`;
      if (row) row.classList.add('working');
      let r;
      try { r = await A.run(x); } catch (e) { r = { ok: false, msg: e.message }; }
      if (row) { row.classList.remove('working'); row.classList.add(r && r.ok ? 'did' : 'didnt'); }
      if (r && r.ok) { good++; C.sel[sub].delete(k); } else bad.push(`${B.name(x)}: ${r ? r.msg : 'failed'}`);
    }
    job.end(!bad.length);
    C.busy = false;
    toast(`${good} ${A.done}${bad.length ? `, ${bad.length} didn't: ${bad[0]}` : ''}.`, !bad.length, 9000);
    load();
  }
})();
