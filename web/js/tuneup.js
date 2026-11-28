/* FULL SIGHT - ONE BUTTON TUNE-UP: scan this PC, then do every SAFE fix in one go.
   Made for the friend who just wants to push one button. It only picks things that rebuild themselves or have UNDO in CHANGES:
   caches (not the graphics shader caches - games stutter while those rebuild), broken startup entries, the hardware Doctor's
   flagged Windows settings, the Service Advisor's gentle suggestions, and Foreground Boost.
   Never in it: leftover folders (they could hold your stuff), uninstalls, security changes, anything marked CAREFUL. */
'use strict';
const TUNE = (() => {
  const T = { phase: 'idle', steps: [], scan: {}, stop: false, t0: 0, took: 0 };
  const G = {
    space: ['&#129529;', 'FREE SPACE', 'caches that rebuild themselves'],
    broken: ['&#128279;', 'BROKEN ENTRIES', 'things that try to start a program that is long gone'],
    win: ['&#9881;', 'WINDOWS SETTINGS', "the hardware Doctor's picks for this PC"],
    svc: ['&#128268;', 'SERVICES', 'switched off gently - stopped and set to Manual'],
    boost: ['&#9889;', 'FOREGROUND BOOST', 'the app you are using gets the CPU first'],
  };
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const lastRun = () => { try { return JSON.parse(localStorage.getItem('fs.tune') || 'null'); } catch (e) { return null; } };
  const plural = (n, a, b) => `${n} ${n === 1 ? a : b || a + 's'}`;

  // ---------------------------------------------------------------- the HQ card
  function card() {
    const l = lastRun();
    return `<div class="tune-hero-in"><button class="btn tune-go" data-tune>&#9889; TUNE UP MY PC</button>
      <div class="tune-txt"><b>ONE BUTTON TUNE-UP</b><span>Scans this PC, then does every safe fix in one go. Each one lands in CHANGES with UNDO.</span>
        ${l ? `<span class="muted">Last time: ${ago(l.t)} ago - ${plural(l.n, 'thing')} done${l.freed ? `, about ${fmtB(l.freed)} freed` : ''}.</span>` : ''}</div></div>`;
  }

  // ---------------------------------------------------------------- the overlay
  let ov = null;
  function open() {
    if (T.phase === 'run') return show();
    Object.assign(T, { phase: 'scan', steps: [], scan: {}, stop: false });
    show();
    scan();
  }
  function show() {
    if (!ov) {
      ov = document.createElement('div');
      ov.className = 'tune-ov';
      ov.setAttribute('role', 'dialog'); ov.setAttribute('aria-modal', 'true'); ov.setAttribute('aria-label', 'One button tune-up');
      ov.innerHTML = `<div class="tune-box"><div class="tune-h"><span class="tune-ic">&#9889;</span><div class="tune-ht"><h2>ONE BUTTON TUNE-UP</h2><span class="ph-sub" id="tu-sub"></span></div>
          <button class="icon-btn" id="tu-x" aria-label="Close">&times;</button></div>
        <div class="tune-bar"><i id="tu-bar"></i></div><div class="tune-body" id="tu-body"></div><div class="tune-f" id="tu-foot"></div></div>`;
      document.body.append(ov);
      ov.addEventListener('click', click);
      document.addEventListener('keydown', e => { if (e.key === 'Escape' && ov.classList.contains('show') && T.phase !== 'run') close(); });
    }
    ov.classList.add('show');
    paint();
  }
  function close() {
    if (T.phase === 'run') return;
    ov.classList.remove('show');
    if (T.phase !== 'done') T.phase = 'idle';  // closing during the scan stops waiting for it (the scan itself just finishes)
    const h = $('#hq-tune'); if (h) h.innerHTML = card();
  }
  function click(e) {
    const t = e.target;
    if (t.closest('#tu-x') || t.closest('[data-tu=close]')) return close();
    if (t.closest('[data-tu=go]')) return run();
    if (t.closest('[data-tu=again]')) return open();
    if (t.closest('[data-tu=stop]')) { T.stop = true; return paint(); }
    if (t.closest('[data-tu=changes]')) { close(); return go('changes'); }
    const cb = t.closest('input[data-ti]');
    if (cb) { T.steps[+cb.dataset.ti].on = cb.checked; return paint(); }
    const gb = t.closest('input[data-tg]');
    if (gb) { for (const s of T.steps) if (s.g === gb.dataset.tg && !s.locked) s.on = gb.checked; return paint(); }
  }

  // ---------------------------------------------------------------- 1. look around (nothing changes yet)
  async function scan() {
    const since = Math.floor(Date.now() / 1000) - 2, t0 = Date.now();
    BUSY.hold++;  // the overlay shows the progress - no extra "working" panels
    try { await Promise.all([act({ action: 'cleanup_scan' }, true), act({ action: 'doctor_rescan' }, true), act({ action: 'rescan' }, true)]); }
    finally { BUSY.hold--; }
    let cl = null, bal = null, idle = 0;
    while (T.phase === 'scan') {
      [cl, bal] = await Promise.all([api('/api/cleanup').catch(() => cl), api('/api/balance').catch(() => bal)]);
      const running = cl && cl.state === 'running';
      idle = cl && !running && (cl.t || 0) < since ? idle + 1 : 0;           // the scan didn't start: use the last one
      const clDone = !!cl && !running && ((cl.t || 0) >= since || idle >= 3);
      const docDone = !!bal && ((bal.probed || 0) >= since || Date.now() - t0 > 90000);
      T.scan = { cl: clDone, pct: running ? cl.pct || 2 : clDone ? 100 : 2, phase: running ? cl.phase : '', doc: docDone };
      paint();
      if ((clDone && docDone) || Date.now() - t0 > 240000) break;
      await wait(1500);
    }
    if (T.phase !== 'scan') return;  // closed meanwhile
    T.scan.svc = 'run'; paint();
    const adv = await api('/api/advisor').catch(() => null);
    T.steps = plan(cl, bal, adv);
    T.phase = 'plan';
    paint();
  }
  function plan(cl, bal, adv) {
    const out = [];
    const add = (g, label, o) => out.push({ g, label, on: true, st: 'todo', ...o });
    for (const c of (cl && cl.caches) || []) {
      if (c.done || !c.fixes.length || c.id === 'shader' || c.fixes[0].risk !== 'safe') continue;
      add('space', `Clear ${c.label}`, { fix: c.fixes[0], bytes: c.bytes, admin: !!c.admin });
    }
    for (const b of (cl && cl.broken) || []) {
      if (!b.done && b.fixes.length && b.fixes[0].risk === 'safe') add('broken', `${b.fixes[0].label}: ${b.name}`, { fix: b.fixes[0], admin: needsAdmin(b.fixes[0]) });
    }
    for (const x of (bal && bal.doctor) || []) {
      const f = x.fixes[0];
      if ((x.state === 'bad' || x.state === 'warn') && f && f.risk === 'safe' && f.op !== 'open') add('win', f.label, { why: x.label, fix: f, admin: needsAdmin(f) });
    }
    for (const x of (adv && adv.items) || []) {
      if (['back', 'off'].includes(x.verdict) && x.fixes.length && x.risk === 'safe') add('svc', `Switch off ${x.display}`, { why: x.lose ? 'you lose: ' + x.lose : '', fix: x.fixes[0], admin: needsAdmin(x.fixes[0]) });
    }
    if (bal && bal.boost && !bal.boost.on) add('boost', 'Turn on Foreground Boost', { why: 'turn it off any time on BALANCE', run: () => act({ action: 'boost', on: true }, true) });
    for (const s of out) if (s.admin && !isAdmin()) Object.assign(s, { on: false, locked: true });
    return out;
  }

  // ---------------------------------------------------------------- 2. do it, one step at a time
  async function run() {
    const todo = T.steps.filter(s => s.on);
    if (!todo.length || T.phase !== 'plan') return;
    Object.assign(T, { phase: 'run', stop: false, t0: Date.now() });
    for (const s of T.steps) if (!s.on) s.st = 'off';
    BUSY.hold++;
    try {
      for (const s of todo) {
        if (T.stop) { s.st = 'skip'; continue; }
        s.st = 'run'; paint();
        let r;
        try { r = s.fix ? await runFix(s.fix, null, true) : await s.run(); } catch (e) { r = { ok: false, msg: e.message }; }
        Object.assign(s, { st: r && r.ok ? 'ok' : 'bad', msg: r ? r.msg : 'No answer from the engine.', restart: !!(r && r.restart) });
      }
    } finally { BUSY.hold--; }
    T.took = Math.round((Date.now() - T.t0) / 1000);
    T.phase = 'done';
    const ok = T.steps.filter(s => s.st === 'ok');
    localStorage.setItem('fs.tune', JSON.stringify({ t: Date.now() / 1000, n: ok.length, freed: ok.filter(s => s.g === 'space').reduce((a, s) => a + (s.bytes || 0), 0) }));
    paint();
  }

  // ---------------------------------------------------------------- drawing
  function paint() {
    if (!ov) return;
    const P = T.phase, sub = $('#tu-sub'), body = $('#tu-body'), foot = $('#tu-foot'), bar = $('#tu-bar');
    $('#tu-x').hidden = P === 'run';
    if (P === 'scan') {
      const sc = T.scan;
      sub.textContent = 'Step 1 of 2 - looking around. Nothing is changed yet.';
      bar.style.width = Math.max(4, (sc.pct || 2) * 0.7 + (sc.doc ? 15 : 0) + (sc.svc ? 10 : 0)) + '%';
      body.innerHTML = `<div class="tu-scan">${[
        [sc.cl, `Looking for junk: caches and broken startup entries${!sc.cl && sc.phase ? ` <span class="muted">- ${esc(sc.phase)}</span>` : ''}`],
        [sc.doc, 'Checking Windows settings: power plan, Fast Startup, Game DVR, background apps'],
        [sc.svc === 'ok', 'Reading which services this PC can do without'],
        [sc.cl && sc.doc, 'Security sweep - it keeps running in the background'],
      ].map(([ok, l]) => `<div class="tu-row ${ok ? 'ok' : 'run'}">${ok ? '<b>&#10003;</b>' : '<i class="spin"></i>'}<span class="tu-l">${l}</span></div>`).join('')}</div>
        <div class="tu-note">This takes about a minute on an old drive. You'll see the list before anything changes.</div>`;
      foot.innerHTML = '<span></span><button class="btn" data-tu="close">CANCEL</button>';
      return;
    }
    const on = T.steps.filter(s => s.on), done = T.steps.filter(s => ['ok', 'bad', 'skip'].includes(s.st)).length;
    const groups = Object.keys(G).filter(g => T.steps.some(s => s.g === g));
    const mark = (s, i) => P === 'plan' ? `<input type="checkbox" data-ti="${i}"${s.on ? ' checked' : ''}${s.locked ? ' disabled' : ''} aria-label="${esc(s.label)}">`
      : s.st === 'run' ? '<i class="spin"></i>' : `<b>${{ ok: '&#10003;', bad: '&#10007;', skip: '&ndash;', off: '&middot;', todo: '&middot;' }[s.st]}</b>`;
    const list = groups.map(g => {
      const L = T.steps.map((s, i) => [s, i]).filter(([s]) => s.g === g), open = L.filter(([s]) => !s.locked);
      return `<div class="tu-g"><div class="tu-gh">${P === 'plan' ? `<input type="checkbox" data-tg="${g}"${open.length && open.every(([s]) => s.on) ? ' checked' : ''}${open.length ? '' : ' disabled'} aria-label="All of ${G[g][1]}">` : ''}
          <span class="tu-gi">${G[g][0]}</span><b>${G[g][1]}</b><span class="muted">${G[g][2]}</span></div>
        ${L.map(([s, i]) => `<div class="tu-row ${s.st}${s.locked ? ' locked' : ''}${P === 'plan' && !s.on ? ' off' : ''}">${mark(s, i)}<span class="tu-l">${esc(s.label)}${s.why ? ` <span class="muted">- ${esc(s.why)}</span>` : ''}</span>${s.bytes ? `<span class="tu-b">${fmtB(s.bytes)}</span>` : ''}${s.locked ? pill('crit', 'NEEDS ADMIN') : ''}${s.st === 'bad' ? `<div class="tu-err">${esc(s.msg || '')}</div>` : ''}</div>`).join('')}</div>`;
    }).join('');
    const kept = `<div class="tu-note muted">Never in the one button: leftover folders (they could hold your stuff), uninstalling apps, graphics shader caches (games stutter while they rebuild),
      and anything marked CAREFUL. CLEANUP has those for you to decide.</div>`;
    if (P === 'plan') {
      const locked = T.steps.filter(s => s.locked).length, bytes = on.reduce((a, s) => a + (s.g === 'space' ? s.bytes || 0 : 0), 0);
      sub.textContent = 'Step 2 of 2 - here is the plan. Untick anything you want to keep as it is.';
      bar.style.width = '100%';
      body.innerHTML = !T.steps.length ? '<div class="tu-empty"><div class="cl-big">&#127942;</div><b>Nothing to do - this PC is already tuned.</b><span class="muted">Run it again in a few weeks.</span></div>'
        : (locked ? `<div class="tu-warn">${pill('warn', 'LIMITED')} Full Sight isn't running as admin, so ${plural(locked, 'step')} can't run. For the full tune-up: stop Full Sight with the power button, double-click <b>FullSight.bat</b> and click Yes.</div>` : '') + list + kept;
      foot.innerHTML = T.steps.length ? `<span><b>${plural(on.length, 'thing')}</b> picked${bytes ? ` · frees about <b>${fmtB(bytes)}</b>` : ''}</span>
        <button class="btn" data-tu="close">NOT NOW</button><button class="btn tune-go sm" data-tu="go"${on.length ? '' : ' disabled'}>&#9889; GO - DO ${on.length}</button>`
        : '<span></span><button class="btn go" data-tu="close">DONE</button>';
      return;
    }
    if (P === 'run') {
      const n = T.steps.filter(s => s.st !== 'off').length;
      sub.textContent = 'Working - every change lands in CHANGES with UNDO.';
      bar.style.width = Math.max(3, done / Math.max(1, n) * 100) + '%';
      body.innerHTML = list;
      foot.innerHTML = `<span>Done <b>${done}</b> of ${n}</span><button class="btn" data-tu="stop"${T.stop ? ' disabled' : ''}>${T.stop ? 'STOPPING AFTER THIS ONE...' : 'STOP'}</button>`;
      const cur = body.querySelector('.tu-row.run'); if (cur) cur.scrollIntoView({ block: 'nearest' });
      return;
    }
    // done
    const ok = T.steps.filter(s => s.st === 'ok'), bad = T.steps.filter(s => s.st === 'bad'), skip = T.steps.filter(s => s.st === 'skip');
    const freed = ok.filter(s => s.g === 'space').reduce((a, s) => a + (s.bytes || 0), 0), restart = ok.filter(s => s.restart).length;
    const alerts = S.t ? S.t.alerts.filter(a => a.kind === 'sec' || !a.kind).length : 0;
    sub.textContent = `Finished in ${T.took < 90 ? T.took + ' s' : Math.round(T.took / 60) + ' min'}.`;
    bar.style.width = '100%';
    body.innerHTML = `<div class="tu-stats">${[[freed ? '~' + fmtB(freed) : '0 B', 'FREED'], [ok.filter(s => s.g === 'win').length, 'SETTINGS TUNED'],
        [ok.filter(s => s.g === 'svc').length, 'SERVICES OFF'], [ok.filter(s => s.g === 'broken').length, 'BROKEN REMOVED']].map(([b, l]) => `<div><b>${b}</b><span>${l}</span></div>`).join('')}</div>
      <div class="tu-note">${bad.length ? `${pill('warn', plural(bad.length, 'STEP') + " DIDN'T WORK")} The reason is next to each one below - nothing else was touched.` : `${pill('good', 'ALL DONE')} Everything worked.`}
        ${skip.length ? ` You stopped it before ${plural(skip.length, 'step')}.` : ''}
        ${restart ? `<br>${pill('info', 'RESTART')} ${plural(restart, 'change')} finish${restart === 1 ? 'es' : ''} after a restart - restart when it suits you.` : ''}
        <br>Changed your mind? CHANGES has UNDO for each one (cleared caches simply rebuild themselves).
        ${alerts ? `<br>${pill('warn', 'SECURITY')} ${plural(alerts, 'alert')} on HQ worth a look.` : ''}</div>` + list;
    foot.innerHTML = '<span></span><button class="btn" data-tu="changes">SEE CHANGES</button><button class="btn go" data-tu="close">DONE</button>';
  }

  return { card, open };
})();
