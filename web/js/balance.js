/* FULL SIGHT - BALANCE: give the old PC some love. The PRESSURE MAP shows where the PC sits - CPU load across, memory in use
   up - and which one is holding it back (live trail or the last 24 h); Foreground Boost (the app in front wins, background hogs
   wait); the Old-PC Doctor (checks with one-click, undoable fixes); STREAM SETUP (dated backups of OBS Studio and Streamlabs:
   scenes, overlays, settings and the pictures and videos they show - engine/streamkit.py says what is kept, and what never is). */
'use strict';
(() => {
  const B = { d: null, loaded: 0, win: localStorage.getItem('fs.pmap') === 'day' ? 'day' : 'live', day: null, dayAt: 0, pts: [], dayDots: '' };
  const ICON = { good: '&#10003;', warn: '!', bad: '&#10007;', info: 'i' };
  const CX = 75, RY = 85;                                              // CPU-bound from 75 % load, memory-bound from 85 % in use
  const Z = [['Comfortable', '#0ca30c'], ['CPU-bound', '#fab219'], ['Memory-bound', '#ec835a'], ['Both full', '#d03b3b']];
  const zone = (c, r) => c >= CX && r >= RY ? 3 : c >= CX ? 1 : r >= RY ? 2 : 0;
  const P = { x0: 40, x1: 392, y0: 8, y1: 200 };
  const X = v => P.x0 + (P.x1 - P.x0) * clamp(v, 0, 100) / 100, Y = v => P.y1 - (P.y1 - P.y0) * clamp(v, 0, 100) / 100;
  const avg = a => a.length ? a.reduce((x, y) => x + y, 0) / a.length : 0;
  tab('bal', {
    html: `<div class="grid"><div class="col span5">
        <section class="panel"><div class="ph"><h2>PRESSURE MAP</h2><span class="ph-sub" id="bl-psub">where your PC sits: CPU load vs memory in use</span>
            <div class="ph-r"><div class="seg" id="bl-win"><button data-w="live">LIVE</button><button data-w="day">24 H</button></div></div></div>
          <div class="pm-read"><div><b id="bl-cpu">-</b><span>CPU LOAD</span></div><div><b id="bl-ram">-</b><span>RAM IN USE</span></div><div><b id="bl-swap">-</b><span>PAGE FILE</span></div></div>
          <svg class="pmap" id="bl-map" viewBox="0 0 400 232" role="img" aria-label="Pressure map: CPU load across, memory in use up"><g id="pm-static"></g><g id="pm-dyn"></g></svg>
          <div class="ss-verdict" id="bl-verdict"></div>
          <div class="pm-zones" id="bl-zones"></div>
          <div class="ss-cores" id="bl-cores"></div></section>
        <section class="panel"><div class="ph"><h2>FOREGROUND BOOST</h2><span class="ph-sub" id="bl-bsub"></span>
            <div class="ph-r"><button class="btn sm" id="bl-boost">-</button></div></div>
          <div class="cd">The app you're using gets the CPU first: anything else burning CPU drops to <b>below-normal priority</b> until you switch to it.
            Nothing is closed and nothing is permanent - turn it off and every program is back to normal.</div>
          <div class="hint" style="margin-top:6px">Never touched: Windows itself, audio, Discord/Spotify/OBS/Streamlabs (so calls, music and streams don't stutter), game launchers and anti-cheat (a program they start would inherit the low priority), VPN apps and Full Sight.</div>
          <div id="bl-low" class="cl-list" style="margin-top:10px"></div></section>
        <section class="panel"><div class="ph"><h2>FULL SIGHT'S FOOTPRINT</h2><span class="ph-sub">what watching costs this PC</span>
            <div class="ph-r" id="bl-guard"></div></div>
          <div class="fp-h"><span>Engine CPU <span class="muted">- 30 s average, all cores</span></span><b id="bl-fcpu">-</b></div>
          <div class="fp-bar" id="bl-fbar"><i></i><s></s></div>
          <div class="fp-ax"><span>0%</span><span id="bl-flim"></span></div>
          <div class="pm-read fp-read"><div><b id="bl-fram">-</b><span>ENGINE RAM</span></div><div><b id="bl-ftick">-</b><span>WORK PER REFRESH</span></div>
            <div><b id="bl-fui">-</b><span>DRAWING THIS WINDOW</span></div></div>
          <div class="fp-line" id="bl-fline"></div>
          <div class="fp-anim"><span>Animations</span><div class="seg" id="bl-calm"><button data-c="auto">AUTO</button><button data-c="off">SMOOTH</button><button data-c="on">CALM</button></div>
            <span class="muted" id="bl-calmt"></span></div></section></div>
      <div class="col span7"><section class="panel"><div class="ph"><h2>OLD-PC DOCTOR</h2><span class="ph-sub" id="bl-dsub"></span>
          <div class="ph-r"><button class="link" id="bl-recheck">RE-CHECK</button></div></div>
        <div id="bl-doc"></div></section>
        <section class="panel"><div class="ph"><h2>STREAM SETUP</h2><span class="ph-sub" id="bl-ssub">OBS Studio and Streamlabs: scenes, overlays and settings</span>
            <div class="ph-r"><button class="link" id="bl-sfolder">OPEN FOLDER</button></div></div>
          <div id="bl-stream"><div class="empty">Looking for OBS Studio and Streamlabs...</div></div></section></div></div>`,
    init(el) {
      $('#bl-boost').onclick = () => act({ action: 'boost', on: !(B.d && B.d.boost.on), label: 'Foreground Boost' }).then(load);
      $('#bl-recheck').onclick = () => act({ action: 'doctor_rescan', label: 'Re-checking your hardware' }, true).then(() => setTimeout(load, 7000));
      el.addEventListener('click', e => { const g = e.target.closest('[data-gotab]'); if (g) go(g.dataset.gotab); });
      $('#bl-sfolder').onclick = () => act({ action: 'stream_folder', label: 'Opening the backups folder' }, true);
      $('#bl-stream').addEventListener('click', e => {
        const b = e.target.closest('[data-sk-backup]'), s = e.target.closest('[data-sk-show]');
        if (b) act({ action: 'stream_backup', app: b.dataset.skBackup, label: 'Backing up ' + b.dataset.skName }, false, b).then(loadKit);
        else if (s) act({ action: 'stream_reveal', id: s.dataset.skShow, label: 'Showing the backup' }, true);
      });
      $('#bl-stream').addEventListener('change', e => {
        if (e.target.id === 'bl-sauto') act({ action: 'stream_auto', on: e.target.checked, label: 'Automatic backups' }).then(loadKit);
      });
      $('#bl-win').onclick = e => {
        const b = e.target.closest('button'); if (!b) return;
        B.win = b.dataset.w; localStorage.setItem('fs.pmap', B.win); winBtns();
        if (B.win === 'day') loadDay(); else if (S.t) pmap(S.t);
      };
      winBtns();
      $('#pm-static').innerHTML = frame();
      const svg = $('#bl-map');
      svg.addEventListener('mousemove', e => {
        const m = svg.getScreenCTM();
        if (!m) return;
        const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse());
        let best = null, bd = 100;
        for (const q of B.pts) { const dx = X(q[1]) - p.x, dy = Y(q[2]) - p.y, d = dx * dx + dy * dy; if (d < bd) { bd = d; best = q; } }
        if (!best) return TT.classList.remove('show');
        TT.innerHTML = `<div class="tt-h">${B.win === 'live' ? clock(best[0]) : when(best[0])}</div><div class="tt-g"><span>CPU load</span><span>${Math.round(best[1])}%${best[4] != null ? ` (peak ${Math.round(best[4])}%)` : ''}</span>
          <span>RAM in use</span><span>${Math.round(best[2])}%</span><span>zone</span><span>${Z[zone(best[1], best[2])][0]}</span>${best[3] ? `<span>busiest</span><span>${esc(best[3])}</span>` : ''}</div>`;
        TT.classList.add('show');
        TT.style.left = clamp(e.clientX + 14, 4, innerWidth - TT.offsetWidth - 6) + 'px';
        TT.style.top = (e.clientY + 16 + TT.offsetHeight > innerHeight ? e.clientY - TT.offsetHeight - 10 : e.clientY + 16) + 'px';
      });
      svg.addEventListener('mouseleave', () => TT.classList.remove('show'));
    },
    show() { load(); loadKit(); if (B.win === 'day') loadDay(); },
    render(t) {
      pmap(t); verdict(t); foot(t);
      if (B.win === 'day' && Date.now() - B.dayAt > 60000) loadDay();
      if (Date.now() - B.loaded > (B.d && B.d.probing ? 2500 : 4000)) load();
      if (Date.now() - K.at > 15000) loadKit();
    },
  });
  document.addEventListener('fs:fixed', () => { if (S.tab === 'bal') { load(); loadKit(); } });
  document.addEventListener('click', e => {
    const b = e.target.closest('#bl-calm button');
    if (!b) return;
    setCalm(b.dataset.c);
    toast({ auto: 'AUTO: animations calm down by themselves only if drawing gets heavy.', off: 'SMOOTH: full-speed animations, always.', on: 'CALM: animations at half speed, always.' }[b.dataset.c], true);
    if (S.t) foot(S.t);
  });
  // ---------------------------------------------------------------- STREAM SETUP
  const K = { d: null, at: 0 };
  async function loadKit() {
    K.at = Date.now();
    try { K.d = await api('/api/streamkit'); drawKit(); } catch (e) { /* the next refresh tries again */ }
  }
  const n = (k, one, many) => `${k} ${k === 1 ? one : many}`;
  function drawKit() {
    const d = K.d, el = $('#bl-stream');
    if (!d || !el) return;
    const found = d.apps.filter(a => a.found);
    $('#bl-ssub').textContent = found.length ? `${found.map(a => a.name).join(' and ')} on this PC` : 'no OBS Studio or Streamlabs on this PC';
    if (!found.length) {
      el.innerHTML = '<div class="empty">No OBS Studio or Streamlabs Desktop here. Stream with one of them, and this keeps dated backups of its scenes, overlays and settings, with the pictures and videos they show.</div>';
      return;
    }
    const apps = found.map(a => `<div class="sk-row"><span class="sk-ic ${a.stale ? 'warn' : 'good'}">${a.stale ? '!' : '&#10003;'}</span>
        <div><b>${esc(a.name)}</b> <span class="muted">${n(a.collections.length, 'scene collection', 'scene collections')}${a.collections.length ? ': ' + esc(a.collections.slice(0, 4).join(', ')) + (a.collections.length > 4 ? ', ...' : '') : ''}</span>
          <div class="muted">changed ${ago(a.changed)} ago &middot; ${a.last ? `last backup ${ago(a.last)} ago${a.stale ? ', before that change' : ''}` : pill('warn', 'NEVER BACKED UP')}</div></div>
        <div class="sk-acts"><button class="btn sm ${a.stale ? 'go' : ''}" data-sk-backup="${a.id}" data-sk-name="${esc(a.name)}"${d.busy ? ' disabled' : ''}>BACK UP NOW</button></div></div>`).join('');
    const list = d.backups.slice(0, 6).map(b => {
      const left = b.left_out.length ? ` &middot; <span class="warn-t" data-tip="${esc(b.left_out.map(x => x.file + ' - ' + x.why).join('\n'))}">${b.left_out.length} left out</span>` : '';
      const gone = b.missing.length ? ` &middot; <span class="warn-t" data-tip="${esc(b.missing.join('\n'))}">${n(b.missing.length, 'file was', 'files were')} already missing</span>` : '';
      return `<div class="sk-row${b.exists ? '' : ' gone'}"><span class="sk-ic">&#128190;</span>
        <div><b>${esc(b.name)}</b> <span class="muted">${when(b.t)}${b.why !== 'manual' ? ' &middot; ' + esc(b.why) : ''}</span>
          <div class="muted">${n(b.collections.length, 'collection', 'collections')}, ${n(b.media, 'picture/video file', 'picture/video files')} &middot; ${fmtB(b.size)}${left}${gone}${b.exists ? '' : ' &middot; the zip was moved or deleted'}</div></div>
        <div class="sk-acts">${b.exists ? `<button class="btn xs" data-sk-show="${esc(b.id)}">SHOW</button>${fixBtns('sk:' + b.id, b.fixes, null, 1)}` : ''}</div></div>`;
    }).join('');
    const slobs = found.some(a => a.id === 'slobs');
    el.innerHTML = apps
      + `<label class="chk sk-auto"><input type="checkbox" id="bl-sauto"${d.auto ? ' checked' : ''}> Back up by itself when the setup changes <span class="muted">(checks every 10 minutes, keeps the last ${d.keep_auto} of each)</span></label>`
      + (list ? `<h4 class="lt-h">BACKUPS, NEWEST FIRST</h4>${list}` : '<div class="empty">No backups yet. BACK UP NOW makes the first one.</div>')
      + `<div class="hint" style="margin-top:8px">Saved in <b>${esc(d.folder)}</b>, outside OBS and Streamlabs, so resetting or uninstalling them doesn't take the backups too. ${/\\onedrive/i.test(d.folder) ? 'It is in OneDrive, so OneDrive keeps a copy online too.' : 'Copy that folder to a USB stick for a second copy.'}</div>`
      + '<div class="hint" style="margin-top:6px">Stream keys are never kept: after putting a backup back, paste yours again from your Twitch, YouTube or Kick dashboard. Alert and widget links stay in, because your overlays need them, so keep the zips to yourself.</div>'
      + (d.running.length ? '<div class="hint" style="margin-top:6px">OBS or Streamlabs is open: backing up is fine, but close it before putting a backup back.</div>' : '')
      + (slobs ? '<div class="hint" style="margin-top:6px">Signed in to Streamlabs? It also keeps your scene collections on its servers, and signing in on a fresh install brings them back. The pictures and videos on this PC are not on its servers: these backups have them.</div>' : '');
  }

  function winBtns() { $$('#bl-win button').forEach(b => b.classList.toggle('on', b.dataset.w === B.win)); }

  async function load() {
    try { B.d = await api('/api/balance'); B.loaded = Date.now(); draw(); } catch (e) { /* next tick */ }
  }
  async function loadDay() {
    B.dayAt = Date.now();
    try { const d = await api('/api/records'); B.day = d.minutes || []; B.dayDots = ''; if (S.t) pmap(S.t); } catch (e) { /* next minute */ }
  }
  // the fixed parts: zones, grid, thresholds, axes
  function frame() {
    const zl = (x, y, t, a) => `<text x="${x}" y="${y}" class="zl" text-anchor="${a}">${t}</text>`;
    let s = `<rect class="pz cpu" x="${X(CX)}" y="${Y(RY)}" width="${X(100) - X(CX)}" height="${Y(0) - Y(RY)}"/>
      <rect class="pz mem" x="${X(0)}" y="${Y(100)}" width="${X(CX) - X(0)}" height="${Y(RY) - Y(100)}"/>
      <rect class="pz both" x="${X(CX)}" y="${Y(100)}" width="${X(100) - X(CX)}" height="${Y(RY) - Y(100)}"/>`;
    for (const v of [25, 50]) s += `<line class="grid" x1="${X(v)}" y1="${Y(0)}" x2="${X(v)}" y2="${Y(100)}"/><line class="grid" x1="${X(0)}" y1="${Y(v)}" x2="${X(100)}" y2="${Y(v)}"/>`;
    s += `<line class="thr" x1="${X(CX)}" y1="${Y(0)}" x2="${X(CX)}" y2="${Y(100)}"/><line class="thr" x1="${X(0)}" y1="${Y(RY)}" x2="${X(100)}" y2="${Y(RY)}"/>
      <rect class="frame" x="${X(0)}" y="${Y(100)}" width="${X(100) - X(0)}" height="${Y(0) - Y(100)}"/>`;
    for (const v of [0, 25, 50, 75, 100]) s += `<text x="${X(v)}" y="${Y(0) + 13}" text-anchor="middle">${v}</text>`;
    for (const v of [0, 25, 50, 85, 100]) s += `<text x="${X(0) - 5}" y="${Y(v) + 3}" text-anchor="end">${v}</text>`;
    s += `<text x="${X(100)}" y="${Y(0) + 27}" text-anchor="end" class="ax">CPU LOAD % &#8594;</text>
      <text transform="rotate(-90)" x="${-(P.y0 + P.y1) / 2}" y="11" text-anchor="middle" class="ax">RAM IN USE % &#8594;</text>
      ${zl(X(0) + 6, Y(0) - 7, 'COMFORTABLE', 'start')}${zl(X(100) - 6, Y(0) - 7, 'CPU-BOUND', 'end')}${zl(X(0) + 6, Y(100) + 13, 'MEMORY-BOUND', 'start')}${zl(X(100) - 6, Y(100) + 13, 'BOTH FULL', 'end')}`;
    return s;
  }
  // the moving parts: trail (live: last 4 min, fading; 24 h: one dot per minute) + where it is now
  function pmap(t) {
    const live = B.win === 'live', H = S.hist;
    let pts = [];
    if (live) { for (let i = Math.max(0, H.t.length - 240); i < H.t.length; i++) pts.push([H.t[i], H.cpu[i], H.ram[i], null, null]); }
    else pts = (B.day || []).map(m => [m[0], m[1], m[3], m[4] ? `${m[4]} (${Math.round(m[5])}%)` : null, m[2]]);
    B.pts = pts;
    const n = pts.length, rec = live ? pts.slice(-5) : pts.slice(-1);
    const c = rec.length ? avg(rec.map(p => p[1])) : t.sys.cpu, r = rec.length ? avg(rec.map(p => p[2])) : t.sys.mem[3];
    let dots;
    if (live) dots = pts.map((p, i) => `<circle cx="${X(p[1]).toFixed(1)}" cy="${Y(p[2]).toFixed(1)}" r="1.9" fill-opacity="${(0.07 + 0.75 * (i / Math.max(1, n - 1)) ** 2).toFixed(2)}"/>`).join('');
    else dots = B.dayDots || (B.dayDots = pts.map(p => `<circle cx="${X(p[1]).toFixed(1)}" cy="${Y(p[2]).toFixed(1)}" r="1.7" fill-opacity=".3"/>`).join(''));
    const line = live && n > 1 ? `<polyline class="trail" points="${pts.slice(-45).map(p => X(p[1]).toFixed(1) + ',' + Y(p[2]).toFixed(1)).join(' ')}"/>` : '';
    const col = Z[zone(c, r)][1], right = c > 82;
    $('#pm-dyn').innerHTML = `${line}<g class="dots">${dots}</g><circle cx="${X(c)}" cy="${Y(r)}" r="10" fill="none" stroke="${col}" stroke-opacity=".45" stroke-width="2"/>
      <circle cx="${X(c)}" cy="${Y(r)}" r="5.5" fill="${col}" stroke="#0d1422" stroke-width="2"/><text x="${X(c) + (right ? -15 : 15)}" y="${Y(r) + 3.5}" class="now" text-anchor="${right ? 'end' : 'start'}">NOW</text>`;
    $('#bl-cpu').textContent = Math.round(c) + '%';
    $('#bl-ram').textContent = Math.round(r) + '%';
    $('#bl-swap').textContent = Math.round(t.sys.swap ? t.sys.swap[2] || 0 : 0) + '%';
    const cnt = [0, 0, 0, 0];
    for (const p of pts) cnt[zone(p[1], p[2])]++;
    const tot = Math.max(1, n), span = n > 1 ? pts[n - 1][0] - pts[0][0] : 0;
    $('#bl-psub').textContent = live ? `last ${span >= 90 ? Math.round(span / 60) + ' min' : Math.round(span) + ' s'} · newer dots are brighter` : n ? `last 24 h · one dot per minute (${n})` : 'last 24 h · collecting - Full Sight keeps one dot per minute';
    $('#bl-zones').innerHTML = `<div class="pm-bar">${cnt.map((k, i) => k ? `<i style="flex:${k};background:${Z[i][1]}" data-tip="${Z[i][0]}: ${Math.round(k / tot * 100)}% of the time"></i>` : '').join('')}</div>
      <div class="pm-leg">${Z.map((z, i) => `<span><i style="background:${z[1]}"></i>${z[0]} <b>${Math.round(cnt[i] / tot * 100)}%</b></span>`).join('')}<span class="muted">of the time shown</span></div>`;
  }
  function verdict(t) {
    const cpu = avg(S.hist.cpu.slice(-30)), ram = avg(S.hist.ram.slice(-30));
    const rows = (t.procs || []).filter(p => p[0]);
    const hc = [...rows].sort((a, b) => b[3] - a[3])[0], hr = [...rows].sort((a, b) => b[4] - a[4])[0];
    const nm = p => p ? esc(meta(p[0]).fn || p[2]) : '?';
    const swap = t.sys.swap ? t.sys.swap[2] || 0 : 0;
    const v = cpu >= CX && ram >= RY ? ['crit', 'Both full', `CPU and memory are both full. Close something big - <b>${nm(hr)}</b> uses the most RAM.`]
      : cpu >= CX ? ['warn', 'CPU is the bottleneck', `The processor is the tight spot - <b>${nm(hc)}</b> is busiest now. Foreground Boost keeps the app you're using smooth.`]
      : ram >= RY ? ['serious', 'RAM is the bottleneck', `Memory is nearly full, so Windows starts using the page file. <b>${nm(hr)}</b> uses the most.`]
      : cpu >= 50 ? ['info', 'Leaning on the CPU', `Busy but coping. Busiest: <b>${nm(hc)}</b>.`]
      : ['good', 'Balanced', `Plenty of headroom on both sides${swap > 50 ? ' (the page file is fairly busy, though)' : ''}.`];
    $('#bl-verdict').innerHTML = `${pill(v[0], v[1].toUpperCase())} <span>${v[2]}</span>`;
    const cores = t.sys.cores || [];
    $('#bl-cores').innerHTML = `<span class="muted">cores</span>${cores.map((c, i) => `<i data-tip="core ${i + 1}: ${c}%"><b style="height:${c}%;background:${heat(c)}"></b></i>`).join('')}
      <span class="muted">${cores.length && Math.max(...cores) > 90 && avg(cores) < 60 ? 'one core is pegged - a single-threaded program is the limit' : ''}</span>`;
  }
  // ---------------------------------------------------------------- FULL SIGHT'S FOOTPRINT: the watcher watching itself
  function foot(t) {
    const g = t.guard, el = $('#bl-fcpu');
    if (!g || !el) return;
    const lim = g.lim, top = lim * 1.25, frac = g.cpu / lim;
    const st = frac > 1 ? ['crit', '#d03b3b'] : frac > 0.5 ? ['warn', '#fab219'] : ['good', '#0ca30c'];
    el.textContent = `${g.cpu < 1 ? g.cpu.toFixed(1) : Math.round(g.cpu * 10) / 10}%`;
    const bar = $('#bl-fbar');
    bar.querySelector('i').style.cssText = `width:${clamp(g.cpu / top * 100, 0.6, 100)}%;background:${st[1]}`;
    bar.querySelector('s').style.left = (lim / top * 100) + '%';
    bar.dataset.tip = `Full Sight's engine: ${g.cpu.toFixed(2)}% of the whole CPU (30 s average). Its limit in ${t.mode.toUpperCase()} mode is ${lim}%.`;
    $('#bl-flim').textContent = `limit ${lim}% in ${t.mode.toUpperCase()}`;
    $('#bl-flim').parentElement.style.setProperty('--lim', (lim / top * 100) + '%');
    $('#bl-fram').textContent = g.ram ? fmtB(g.ram) : '-';
    $('#bl-ftick').textContent = `${Math.round(t.tickms)} ms`;
    $('#bl-ftick').nextElementSibling.textContent = `WORK EVERY ${t.mode === 'eco' ? '2.5' : t.mode === 'turbo' ? '0.5' : '1'} S`;
    $('#bl-fui').textContent = PERF.ms ? `${Math.round(PERF.ms)} ms/s` : '...';
    const a = g.auto, ago_ = a ? Date.now() / 1000 - a.t : 1e9;
    $('#bl-guard').innerHTML = g.warm ? pill('info', 'GUARD WARMING UP') : g.hold ? pill('info', `GUARD WAITS ${Math.ceil(g.hold / 60)} MIN`) : pill('good', 'GUARD ON');
    $('#bl-guard').dataset.tip = g.warm ? 'The first 3 minutes after a start are allowed to be busy (the first sweep).'
      : g.hold ? 'You picked a mode yourself, so the guard leaves it alone for 10 minutes.' : `If the engine stays over ${lim}% for 30 s, Full Sight steps itself down a mode (TURBO > NORMAL > ECO).`;
    $('#bl-fline').innerHTML = a && ago_ < 1800
      ? `${pill('warn', 'STEPPED DOWN')} ${ago(a.t)} ago: it was using <b>${a.cpu}%</b> of your CPU, so it switched itself from ${a.from.toUpperCase()} to ${a.to.toUpperCase()}. It never steps back up by itself.`
      : frac > 1 ? `${pill('crit', 'OVER ITS LIMIT')} If this lasts 30 s, Full Sight ${t.mode === 'eco' ? 'raises an alert - ECO is already its slowest pace' : 'steps itself down a mode'}.`
      : `${pill(st[0], frac > 0.5 ? 'NOTICEABLE' : 'LIGHT')} Full Sight uses about <b>${g.cpu < 1 ? g.cpu.toFixed(1) : g.cpu.toFixed(1)}%</b> of your CPU${frac < 0.5 ? ` - ${frac < 0.125 ? 'less than an eighth' : frac < 0.25 ? 'under a quarter' : 'under half'} of its limit` : ''}. The guard steps it down a mode if it ever stays over ${lim}%.`;
    $$('#bl-calm button').forEach(b => b.classList.toggle('on', b.dataset.c === PERF.pin));
    $('#bl-calmt').textContent = PERF.calm ? `half speed now${PERF.why && PERF.pin === 'auto' ? ' - ' + PERF.why : ''}` : PERF.pin === 'auto' ? `half speed if drawing stays over ${PERF_LIMIT} ms/s` : '';
  }
  function draw() {
    const d = B.d;
    if (!d) return;
    const b = d.boost, btn = $('#bl-boost');
    btn.textContent = b.on ? 'TURN OFF' : 'TURN ON';
    btn.className = 'btn sm ' + (b.on ? 'danger' : 'go');
    $('#bl-bsub').innerHTML = b.on ? `${pill('good', 'ON')} in front: <b>${esc(b.fg.name || '-')}</b>` : pill('', 'OFF');
    $('#bl-low').innerHTML = b.on ? (b.lowered.length ? `<h4 class="lt-h">WAITING THEIR TURN (${b.lowered.length})</h4>` + b.lowered.map(x => `<div class="cl-row bl-low"><span class="cl-ic">&#8615;</span>
        <div class="cl-main"><b>${esc(x.fn)}</b> <span class="muted">${esc(x.name)} &middot; PID ${x.pid}</span></div><div class="cl-last">${x.cpu}% CPU</div><div class="cl-last">since ${esc(hm(x.since))}</div></div>`).join('')
      : '<div class="empty">No background hogs right now - nothing to slow down.</div>') : '';
    $('#bl-dsub').textContent = d.probing ? 'checking your hardware - a few seconds...' : d.probed ? `checked ${ago(d.probed)} ago${d.admin ? '' : ' · some checks need admin'}` : '';
    const order = { bad: 0, warn: 1, info: 2, good: 3 };
    const L = [...d.doctor].sort((x, y) => order[x.state] - order[y.state]);
    $('#bl-doc').innerHTML = L.map(c => `<div class="doc ${c.state}"><div class="di">${ICON[c.state]}</div>
        <div><div class="dl">${esc(c.label)}</div><div class="dd">${esc(c.detail)}</div>${fixBtns('bl:' + c.id, c.fixes, null, 2)}</div>
        <div>${c.link ? `<button class="btn xs" data-gotab="${c.link}">${{ rec: 'RECORDS', clean: 'CLEANUP', svc: 'SERVICES' }[c.link] || 'OPEN'} &#8250;</button>` : ''}</div></div>`).join('')
      || '<div class="empty">Checking...</div>';
  }
})();
