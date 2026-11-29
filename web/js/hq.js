/* FULL SIGHT - HQ: everything that matters on one screen, no long scrolling. */
'use strict';
(() => {
  const H = { sig: '', boss: null, spikes: {} };
  tab('hq', {
    html: `<section class="panel tune-hero" id="hq-tune"></section>
    <div class="grid hq3">
      <div class="col">
        <section class="panel"><div class="ph"><h2>BOSS FIGHT</h2><span class="ph-sub">the program hitting your CPU hardest</span></div><div class="boss" id="hq-boss"></div></section>
        <section class="panel"><div class="ph"><h2>TOP HOGS</h2><button class="link" data-go="procs">ALL PROCESSES &rsaquo;</button></div>
          <div class="hogs" id="hq-hogs"></div><div class="cat-stack" id="hq-cat"></div><div class="cat-stack-legend" id="hq-catleg"></div></section>
      </div>
      <div class="col">
        <section class="panel"><div class="ph"><h2>ALERTS</h2><div class="ph-r"><button class="btn lower sm" id="hq-lower" hidden>LOWER THREAT &#9660;</button><button class="link" id="hq-rescan" data-tip="Re-run every security sweep now">RESCAN</button></div></div>
          <div class="alerts" id="hq-alerts" style="max-height:380px"></div></section>
        <section class="panel grow"><div class="ph"><h2>KILL FEED</h2><span class="ph-sub">everything that just happened</span></div><div class="feed fill" id="hq-feed"></div></section>
      </div>
      <div class="col">
        <section class="panel"><div class="ph"><h2>CPU <span class="love">&#9829;</span></h2><span class="ph-sub" id="hq-cpu-sub"></span><div class="ph-r"><button class="link" id="hq-24h" data-tip="24 hours of CPU, every spike and who caused it">24 H &#8250;</button></div></div><div id="hq-cpu"></div></section>
        <section class="panel"><div class="ph"><h2>RAM</h2><span class="ph-sub" id="hq-ram-sub"></span></div><div id="hq-ram"></div></section>
        <section class="panel"><div class="ph"><h2>INCOMING</h2><button class="link" data-go="ports">DOORS &rsaquo;</button></div><div id="hq-in"></div></section>
        <section class="panel"><div class="ph"><h2>PING</h2><span class="ph-sub">your router and the internet</span></div><div class="lat-cards" id="hq-lat"></div></section>
      </div>
    </div>`,
    init(el) {
      if (typeof TUNE !== 'undefined') { $('#hq-tune').innerHTML = TUNE.card(); $('#hq-tune').addEventListener('click', e => { if (e.target.closest('[data-tune]')) TUNE.open(); }); }
      else $('#hq-tune').hidden = true;
      $('#hq-24h').onclick = () => go('rec', { sub: 'spikes' });
      H.cpu = new TimeChart($('#hq-cpu'), { id: 'hq-cpu', h: 130, max: 100, fmt: v => Math.round(v) + '%', series: [{ label: 'CPU', color: '#38d6f5' }],
        band: { from: 85, color: 'rgba(208,59,59,.16)' }, extra: i => (S.hist.cpu[S.hist.cpu.length - H.cpu.ts.length + i] >= 85 ? '<div class="hint">spike</div>' : '') });
      H.ram = new TimeChart($('#hq-ram'), { id: 'hq-ram', h: 90, max: 100, fmt: v => Math.round(v) + '%', series: [{ label: 'RAM in use', color: '#9b8cff' }] });
      el.addEventListener('click', e => {
        const g = e.target.closest('[data-go]');
        if (g) return go(g.dataset.go);
        const b = e.target.closest('#hq-boss button[data-a]'), x = H.boss;
        if (b && x) {
          // The card stays still while the mouse is on it, so swap the button straight away when it worked.
          if (b.dataset.a === 'slow') return slowProc(x.top[0]).then(j => { if (j.ok && b.isConnected) b.outerHTML = '<button class="btn go" data-a="restore">&#9650; BACK TO NORMAL</button>'; });
          if (b.dataset.a === 'restore') return restoreProc(x.top[0]).then(j => { if (j.ok && b.isConnected) b.outerHTML = '<button class="btn slow" data-a="slow">SLOW IT DOWN</button>'; });
          if (x.n === 1) return endProc(x.top[0]);
          return runFix({ op: 'kill_name', label: `Banish all ${x.n} copies of ${x.fn}`, why: `Ends every ${x.name}. ${S.hello.safety[x.safe] || ''}`, risk: 'careful', undo: false, args: { name: x.name } });
        }
      });
      $('#hq-lower').onclick = lowerThreat;
      $('#hq-rescan').onclick = () => act({ action: 'rescan' });
    },
    show() { H.sig = ''; S.feedDirty = true; },
    render(t) {
      const gs = procGroups();
      if (!hovered($('#hq-boss'))) boss(gs);
      hogs(gs);
      const al = $('#hq-alerts'), sig = alertSig(t.alerts);
      if (sig !== H.sig && !hovered(al)) { H.sig = sig; al.innerHTML = alertsHtml(t.alerts, 2); }
      $('#hq-lower').hidden = !t.alerts.length;
      if (S.feedDirty && !hovered($('#hq-feed'))) { $('#hq-feed').innerHTML = feedHtml(S.events, 40); S.feedDirty = false; }
      charts(t, gs);
      inbound(t);
      lat(t.lat);
    },
  });

  function boss(gs) {
    const b = gs[0];
    H.boss = b;
    if (!b) return;
    const c = cat(b.cat), ncpu = S.hello.host.ncpu || 1, pr = prioOf(b.top[0]);
    $('#hq-boss').innerHTML = `<div class="boss-top"><div class="crest" style="background:radial-gradient(circle at 50% 35%,rgba(255,255,255,.2),transparent 60%),${c.color}"><span style="font-size:28px;color:#fff">&#9876;</span></div>
      <div class="who"><div class="lbl">CURRENT BOSS</div><div class="nm trunc">${esc(b.fn)}</div><div class="ttl">${esc(b.name)}${b.n > 1 ? ' &times;' + b.n : ''} &middot; ${esc(S.hello.boss[b.cat] || '')}</div></div></div>
      <div class="bar-row"><span class="k">CPU</span><div class="bossbar"><i style="width:${clamp(b.cpu * ncpu, 0, 100)}%"></i></div><span class="v">${b.cpu.toFixed(1)}% of CPU</span></div>
      <div class="bar-row"><span class="k">RAM</span><div class="bossbar ram"><i style="width:${clamp(b.ram / 2 ** 32 * 100, 0, 100)}%"></i></div><span class="v">${fmtB(b.ram)}</span></div>
      <div class="desc">${esc(b.d)}</div>
      <div class="acts">${pr ? `<button class="btn go" data-a="restore" title="Set it back to ${PRIO_LABEL[pr[1]].toLowerCase()} priority, where it started">&#9650; BACK TO ${PRIO_LABEL[pr[1]]}</button>`
        : '<button class="btn slow" data-a="slow">SLOW IT DOWN</button>'}<button class="btn danger" data-a="kill"${b.safe === 'crit' ? ' disabled' : ''}>BANISH${b.n > 1 ? ' ALL ' + b.n : ''}</button></div>
      <div class="hint" style="margin-top:6px">${pr ? `You set it to ${PRIO_LABEL[pr[0]].toLowerCase()} priority. ` : ''}${esc(S.hello.safety[b.safe] || '')}</div>`;
  }

  function hogs(gs) {
    const top = gs.slice(0, 7), mx = Math.max(2, top.length ? top[0].cpu : 0);
    $('#hq-hogs').innerHTML = top.map((g, i) => `<div class="hog" data-tip="${esc(g.d)}"><div class="rank">${i + 1}</div>
      <div style="min-width:0"><div class="nm"><span class="dot" style="background:${cat(g.cat).color}"></span><span class="t">${esc(g.fn)}</span>${g.n > 1 ? `<span class="x">&times;${g.n}</span>` : ''}${prioTag(g.top[0]) ? `<span class="pr">${prioTag(g.top[0])}</span>` : ''}</div>
      <div class="meter"><i style="width:${g.cpu / mx * 100}%;background:${cat(g.cat).color}"></i></div></div>
      <div class="val">${g.cpu.toFixed(1)}%<small>${fmtB(g.ram)}</small></div></div>`).join('');
    const by = {};
    for (const g of gs) by[g.cat] = (by[g.cat] || 0) + g.cpu;
    const ks = Object.keys(S.hello.cats);
    $('#hq-cat').innerHTML = ks.filter(k => by[k] > 0.05).map(k => `<i style="flex-grow:${by[k].toFixed(2)};background:${cat(k).color}" data-tip="${esc(cat(k).label)}: ${by[k].toFixed(1)}%"></i>`).join('');
    $('#hq-catleg').innerHTML = ks.map(k => `<span><i class="sw" style="background:${cat(k).color}"></i>${esc(cat(k).label)} ${(by[k] || 0).toFixed(1)}%</span>`).join('');
  }

  function charts(t, gs) {
    const Hs = S.hist, n = Math.min(Hs.t.length, 240), ts = Hs.t.slice(-n), cpu = Hs.cpu.slice(-n);
    // LOVE: count the spikes (>= 85% for 3+ samples) and remember who was on top during them
    if (t.sys.cpu >= 85 && gs[0]) H.spikes[gs[0].fn] = (H.spikes[gs[0].fn] || 0) + 1;
    let spikes = 0, run = 0;
    for (const v of cpu) { if (v >= 85) { if (++run === 3) spikes++; } else run = 0; }
    const who = Object.entries(H.spikes).sort((a, b) => b[1] - a[1])[0];
    const avg = cpu.reduce((a, v) => a + v, 0) / Math.max(1, cpu.length);
    $('#hq-cpu-sub').innerHTML = `avg ${Math.round(avg)}% &middot; ${spikes} spike${spikes === 1 ? '' : 's'} in ${upt(Math.max(60, (ts[ts.length - 1] || 0) - (ts[0] || 0)))}${who ? ` &middot; usual culprit: <b>${esc(who[0])}</b>` : ''}`;
    H.cpu.set(ts, [cpu]);
    const m = t.sys.mem;
    $('#hq-ram-sub').textContent = `${fmtB(m[1])} used · ${fmtB(m[2])} free${t.sys.swap ? ' · page file ' + t.sys.swap[2] + '%' : ''}`;
    H.ram.set(ts, [Hs.ram.slice(-n)]);
  }

  function inbound(t) {
    const x = incoming(t), on = x.sessions.length || x.bytes > 0;
    const who = x.sessions.slice(0, 3).map(c => `<div class="in-row"><span class="dir-in">&larr;</span> <b>${esc(c[8] || c[3])}</b> &rarr; ${esc(meta(c[0]).fn || meta(c[0]).name)} <span class="muted">port ${c[2]}</span> ${pill(SCOPE[c[7]][0], SCOPE[c[7]][1])}</div>`).join('');
    $('#hq-in').innerHTML = `<div class="inwin${on ? ' warm' : ''}"><div class="pane"></div><div class="pane"></div>
      <div class="in-txt">${on ? `<b>${x.sessions.length} inbound session${x.sessions.length === 1 ? '' : 's'}</b>${x.bytes ? ' &middot; ' + fmtR(x.bytes) + ' arriving' : ''}` : '<b>Still.</b> Nobody is knocking.'}</div></div>
      ${who}${!x.radar ? '<div class="hint">Packet radar is off (needs admin) - only full connections show here.</div>' : ''}`;
  }

  function lat(list) {
    $('#hq-lat').innerHTML = list.map(([n, ip, last, loss, avg, jit]) => {
      const st = loss >= 50 ? ['crit', 'DOWN'] : (avg || 0) > 150 || loss > 5 ? ['warn', 'SLOW'] : ['good', 'OK'];
      return `<div class="lat-card" data-tip="${esc(ip)}"><div class="n">${esc(n.toUpperCase())} ${pill(st[0], st[1])}</div>
        <div class="v">${last == null ? '-' : Math.round(last)}<small> ms</small></div><div class="s">avg ${avg ?? '-'} · jitter ${jit ?? '-'} · loss ${loss}%</div></div>`;
    }).join('');
  }
})();
