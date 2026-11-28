/* FULL SIGHT - RECORDS: a small diary of this PC (no database - Windows' own event log + data/records.json).
   24 hours of CPU (the LOVE chart) · what starts with Windows every time · what came back after you ended it ·
   what restarts all day · every CPU spike and who caused it. */
'use strict';
(() => {
  const R = { d: null, sub: localStorage.getItem('fs.rec') || 'starters', loaded: 0, chart: null, allwin: false, q: '' };
  const SUBS = [['starters', 'STARTS WITH WINDOWS'], ['boots', 'BOOTS'], ['respawns', 'CAME BACK'], ['churn', 'RESTARTS A LOT'], ['spikes', 'SPIKES']];
  const PEAK = '#4f6a8f', AVG = '#38d6f5', SPIKE = 'rgba(208,59,59,.16)';
  // what a usual culprit means, and the love it needs
  const LOVE = [
    [/bitdefender|\bbd(agent|servicehost|ntwrk)|vsserv|\bavp(ui)?\b|avast|\bavg|\bekrn|mcshield|\bmfe|norton|mbam|malwarebytes|sophos|\bwrsa|avguard|avira|coreserviceshell|kaspersky|\beset\b/i,
      'Your antivirus is scanning. Set its scheduled scan to a time you are away (in its own settings).'],
    [/antimalware|msmpeng|defender/i, 'Windows Defender is scanning. Let one full scan finish while you are away - after that it mostly checks new files.'],
    [/tiworker|trustedinstaller|wuauserv|windows update|usocore|mousocore/i, 'Windows Update is installing. Let it finish once (leave the PC on for an hour) - the spikes stop when it is done.'],
    [/searchindexer|searchprotocol|wsearch/i, 'The search indexer is cataloguing files. The Service Advisor (SERVICES) can switch it off if you never search from Start.'],
    [/chrome|msedge|firefox|brave|opera/i, 'Browser tabs - every tab is its own process. Close the heavy ones, or use Foreground Boost in BALANCE so the tab you are on wins.'],
    [/sysmain|superfetch/i, 'SysMain pre-loads apps into RAM. On an old hard drive it can thrash - BALANCE explains when to switch it off.'],
    [/compattelrunner|diagtrack|telemetry/i, 'Windows telemetry. The Service Advisor (SERVICES) can switch Connected User Experiences off.'],
    [/full sight|python/i, 'Full Sight itself - ECO mode (top bar) makes it lighter.'],
    [/dwm|desktop window manager/i, 'Drawing the screen. Fewer animations help - see the visual-effects tip in BALANCE.'],
    [/nvidia|nvcontainer|nvdisplay/i, 'NVIDIA helpers. GeForce Experience overlays and telemetry can be switched off in its own settings.'],
    [/system interrupts|^system$|\(dpc\)|interrupt/i, 'Hardware interrupts - often a driver (network, USB, audio). Keep drivers up to date; unplug USB devices you do not use.'],
  ];

  tab('rec', {
    html: `<div class="grid"><section class="panel span12 love"><div class="ph"><h2>24 HOURS OF CPU &#9829;</h2><span class="ph-sub" id="rc-sub"></span>
          <div class="ph-r"><button class="link" id="rc-reload">REFRESH</button></div></div>
        <div id="rc-chart"></div><div class="statrow" id="rc-stats" style="margin-top:10px;margin-bottom:0"></div></section></div>
      <div class="subnav" id="rc-nav">${SUBS.map(([k, l]) => `<button data-s="${k}">${l}<span class="sn-n" id="rc-n-${k}"></span></button>`).join('')}
        <input id="rc-q" type="search" placeholder="Filter... ( / )" style="margin-left:auto;width:220px"></div>
      <div id="rc-body"></div>`,
    init(el) {
      R.chart = new TimeChart($('#rc-chart'), { id: 'rec-cpu', h: 170, max: 100, fmt: v => Math.round(v) + '%', tfmt: t => day(t) + ' ' + hm(t),
        series: [{ label: 'Peak in that minute', color: PEAK }, { label: 'Average', color: AVG, fill: true }], band: { from: 85, color: SPIKE, series: 0 },
        extra: i => { const m = R.mins && R.mins[i]; return m && m[4] ? `<div class="muted">busiest: <b>${esc(m[4])}</b> ${m[5]}%</div><div class="muted">RAM ${Math.round(m[3])}%</div>` : ''; } });
      $('#rc-reload').onclick = load;
      $('#rc-nav').onclick = e => { const b = e.target.closest('button[data-s]'); if (b) { R.sub = b.dataset.s; localStorage.setItem('fs.rec', R.sub); draw(); } };
      $('#rc-q').oninput = e => { R.q = e.target.value.toLowerCase(); body(); };
      el.addEventListener('click', e => {
        const s = e.target.closest('[data-gosub]'); if (s) { R.sub = s.dataset.gosub; localStorage.setItem('fs.rec', R.sub); draw(); }
        const w = e.target.closest('#rc-allwin'); if (w) { R.allwin = w.checked; body(); }
        const g = e.target.closest('[data-gotab]'); if (g) { e.preventDefault(); go(g.dataset.gotab); }
        if (e.target.closest('[data-fast]')) runFix(R.d.fast_fix[0]).then(load);
      });
    },
    show(opt) { if (opt && opt.sub) { R.sub = opt.sub; localStorage.setItem('fs.rec', R.sub); } load(); },
    render() { if (Date.now() - R.loaded > 30000) load(); },
  });
  document.addEventListener('fs:fixed', () => { if (S.tab === 'rec') load(); });

  async function load() {
    try { R.d = await api('/api/records'); R.loaded = Date.now(); draw(); }
    catch (e) { $('#rc-body').innerHTML = `<div class="empty">The engine didn't answer (${esc(e.message)}).</div>`; }
  }
  const hit = (...s) => !R.q || s.join(' ').toLowerCase().includes(R.q);
  const dur = s => s < 90 ? Math.round(s) + 's' : s < 5400 ? Math.round(s / 60) + ' min' : s < 172800 ? (s / 3600).toFixed(1) + ' h' : (s / 86400).toFixed(1) + ' days';
  const loveFor = name => (LOVE.find(([re]) => re.test(name)) || [null, null])[1];

  // ---------------------------------------------------------------- the LOVE chart + tiles
  function draw() {
    const d = R.d;
    if (!d) return;
    $$('#rc-nav button').forEach(b => b.classList.toggle('on', b.dataset.s === R.sub));
    const mins = R.mins = d.minutes || [];
    const day0 = Date.now() / 1000 - 86400;
    const sp24 = d.spikes.filter(s => s.t0 >= day0);
    const cul = {};
    for (const s of sp24) if (s.top[0]) cul[s.top[0][0]] = (cul[s.top[0][0]] || 0) + 1;
    const who = Object.entries(cul).sort((a, b) => b[1] - a[1])[0];
    if (mins.length >= 2) R.chart.set(mins.map(m => m[0]), [mins.map(m => m[2]), mins.map(m => m[1])]);
    else R.chart.set([], [[], []]);
    const avg = mins.length ? mins.reduce((a, m) => a + m[1], 0) / mins.length : 0;
    $('#rc-sub').innerHTML = mins.length < 2 ? 'one point a minute - the chart fills in as Full Sight runs'
      : `last ${dur(mins[mins.length - 1][0] - mins[0][0])} &middot; avg ${Math.round(avg)}% &middot; ${sp24.length} spike${sp24.length === 1 ? '' : 's'}${who ? ` &middot; usual culprit: <b>${esc(who[0])}</b>` : ''}`;
    const B = bootSessions(d.boots), b30 = B.filter(s => s.t0 >= Date.now() / 1000 - 30 * 86400);
    const crashes = b30.filter(s => s.end === 'crash').length;
    const tiles = [
      [upt(Date.now() / 1000 - (d.boot || 0)), 'UP SINCE LAST BOOT', 'boots'], [b30.length, 'BOOTS (30 DAYS)', 'boots'],
      [crashes, crashes === 1 ? 'CRASH (30 DAYS)' : 'CRASHES (30 DAYS)', 'boots', crashes ? 'crit' : ''], [sp24.length, 'SPIKES (24 H)', 'spikes', sp24.length > 20 ? 'warn' : ''],
      [d.respawns.length, 'CAME BACK', 'respawns', d.respawns.length ? 'warn' : ''], [d.churn.filter(c => !c.helper).length, 'RESTART A LOT', 'churn'],
    ];
    $('#rc-stats').innerHTML = tiles.map(([b, s, k, c]) => `<div class="stat clickable ${c ? 'st-' + c : ''}" data-gosub="${k}"><b>${b}</b><span>${s}</span></div>`).join('');
    const n = { starters: d.starters.filter(s => s.seen === d.nsessions && !isWin(s)).length, boots: b30.length, respawns: d.respawns.length,
      churn: d.churn.filter(c => !c.helper).length, spikes: sp24.length };
    for (const [k] of SUBS) { const e = $('#rc-n-' + k); if (e) e.textContent = n[k] || ''; }
    body();
  }
  function body() {
    const el = $('#rc-body');
    if (!el || !R.d) return;
    ({ starters, boots, respawns, churn, spikes })[R.sub](el, R.d);
  }
  const isWin = s => s.safe === 'crit' || s.safe === 'sys' || /^microsoft/i.test(s.co || '') || /^[a-z]:[\\/]windows[\\/]/i.test(s.exe || '') || s.helper;

  // ---------------------------------------------------------------- STARTS WITH WINDOWS
  function starters(el, d) {
    const N = d.nsessions || 1;
    const L = d.starters.filter(s => (R.allwin || !isWin(s)) && hit(s.name, s.fn, s.co, s.exe));
    const why = s => s.why ? pill(s.why.enabled ? 'warn' : '', esc(s.why.where.toUpperCase())) + ` <span class="muted">${esc(s.why.entry)}</span>`
      : s.svcs && s.svcs.length ? `${pill('info', 'SERVICE')} <span class="muted">${esc(s.svcs.join(', '))}</span> <a href="#" data-gotab="svc">advisor</a>`
      : '<span class="muted">started by Windows or another program</span>';
    el.innerHTML = `<section class="panel"><div class="ph"><h2>STARTS WITH WINDOWS</h2>
        <span class="ph-sub">what started in the first 3 minutes of your last ${N} session${N === 1 ? '' : 's'}</span>
        <div class="ph-r"><label class="chk"><input type="checkbox" id="rc-allwin"${R.allwin ? ' checked' : ''}> show Windows' own too</label></div></div>
      ${N < 3 ? `<div class="hint" style="margin:-4px 0 10px">Recorded ${N} session${N === 1 ? '' : 's'} so far - after a few restarts you'll see what starts <b>every</b> time vs. once.</div>` : ''}
      <div class="cl-list">${L.map(s => `<div class="cl-row rc-st">
          <span class="rc-every" data-tip="Started in ${s.seen} of ${N} recorded sessions"><b>${s.seen}</b>/${N}</span>
          <div class="cl-main"><b>${esc(s.fn || s.name)}</b> <span class="muted">${esc(s.name)}</span>${s.seen === N && N > 1 ? ' ' + pill('warn', 'EVERY TIME') : ''}
            <div class="muted trunc">${esc(s.co || 'unknown publisher')}${s.exe ? ' &middot; ' + esc(s.exe) : ''}</div></div>
          <div class="cl-last">about <b>${s.secs}s</b> in</div>
          <div class="rc-why">${why(s)}</div>
          <div class="cl-act">${fixBtns('rc:st:' + s.name, (s.fixes || []).filter(f => !f.args || f.args.enable === false), null, 1)}</div></div>`).join('')
        || `<div class="empty">${R.allwin ? 'Nothing recorded yet.' : "Only Windows' own programs started with this session - tick the box to see them."}</div>`}</div>
      <div class="hint" style="margin-top:8px">STARTUP and RUN entries can be switched off right here (same switch as Task Manager &gt; Startup, with undo). Services: use the Service Advisor in SERVICES.</div></section>`;
  }

  // ---------------------------------------------------------------- BOOTS: a 14-day on/off strip + the list
  function bootSessions(evs) {
    const E = [...(evs || [])].sort((a, b) => a.t - b.t);
    const S2 = [];
    let cur = null, who = null;
    for (const e of E) {
      if (e.k === 'boot') {
        if (cur && !cur.t1) { cur.t1 = e.t; cur.end = cur.end || 'crash'; }
        cur = { t0: e.t, t1: 0, kind: 'boot', end: '', who: '' };
        S2.push(cur);
      } else if (!cur) continue;
      else if (e.k === 'boottype') cur.kind = e.fast ? 'fast' : e.m.startsWith('resumed') ? 'hiber' : 'cold';
      else if (e.k === 'boottime') cur.took = e.ms;
      else if (e.k === 'who') who = e;
      else if (e.k === 'off') { cur.t1 = e.t; cur.end = 'off'; cur.who = who && Math.abs(who.t - e.t) < 600 ? who.m : ''; cur.why = who ? who.why : ''; who = null; }
      else if (e.k === 'crash') { const prev = S2[S2.length - 2]; if (prev && Math.abs(e.t - cur.t0) < 300) { prev.end = 'crash'; prev.crash = e.m; } }
    }
    if (cur && !cur.t1) { cur.t1 = Date.now() / 1000; cur.end = 'now'; }
    return S2.reverse();
  }
  function boots(el, d) {
    const B = bootSessions(d.boots);
    const now = new Date(), days = [];
    for (let i = 0; i < 14; i++) { const dd = new Date(now.getFullYear(), now.getMonth(), now.getDate() - i); days.push(dd.getTime() / 1000); }
    const strip = days.map(d0 => {
      const d1 = d0 + 86400;
      const segs = B.filter(s => s.t1 > d0 && s.t0 < d1).map(s => {
        const a = Math.max(s.t0, d0), b = Math.min(s.t1, d1);
        return `<i class="rc-on ${s.end}" style="left:${(a - d0) / 864}%;width:${Math.max(0.3, (b - a) / 864)}%" data-tip="${esc(when(s.t0))} - ${s.end === 'now' ? 'now' : esc(hm(s.t1))} (${dur(s.t1 - s.t0)})${s.end === 'crash' ? '\nended badly: ' + esc(s.crash || 'unexpected shutdown') : s.who ? '\n' + esc(s.who) : ''}"></i>`;
      }).join('');
      return `<div class="rc-day"><span>${esc(day(d0))}</span><div class="rc-track">${segs}</div></div>`;
    }).join('');
    const endTxt = s => s.end === 'now' ? pill('good', 'RUNNING NOW') : s.end === 'crash' ? pill('crit', 'ENDED BADLY') + ` <span class="muted">${esc(s.crash || '')}</span>` : esc(s.who || 'shut down');
    el.innerHTML = `<div class="grid"><div class="col span7"><section class="panel"><div class="ph"><h2>WHEN THE PC WAS ON</h2><span class="ph-sub">last 14 days, from Windows' own event log</span></div>
        <div class="rc-strip">${strip}<div class="rc-hours"><span>00</span><span>06</span><span>12</span><span>18</span><span>24</span></div></div>
        <div class="space-key" style="margin-top:8px"><span><i style="background:${AVG}"></i>on</span><span><i style="background:var(--crit)"></i>ended badly (crash, power cut, forced off)</span></div></section>
      ${d.fast_startup ? `<section class="panel"><div class="ph"><h2>FAST STARTUP IS ON</h2></div><div class="cd">"Shut down" only hibernates Windows' core, so the PC never gets a truly fresh start (that's why uptime can say days).
          Restart does a real one. Turning Fast Startup off makes Shut down clean every time - boots take a few seconds longer.</div>
          <div class="dr-acts"><button class="btn go sm" data-fast>TURN FAST STARTUP OFF</button></div></section>` : ''}</div>
      <div class="col span5"><section class="panel"><div class="ph"><h2>SESSIONS</h2><span class="ph-sub">${B.length} in the log</span></div>
        <div class="cl-list rc-sess">${B.slice(0, 40).map(s => `<div class="cl-row"><span class="cl-ic">${s.end === 'crash' ? '&#9888;' : s.kind === 'fast' ? '&#9889;' : '&#9211;'}</span>
          <div class="cl-main"><b>${esc(when(s.t0))}</b> <span class="muted">${s.kind === 'fast' ? 'fast startup' : s.kind === 'hiber' ? 'from hibernation' : 'cold boot'}${s.took ? ` &middot; boot took ${Math.round(s.took / 1000)}s` : ''}</span>
            <div class="trunc">${endTxt(s)}</div></div><div class="cl-last">on for<br><b>${dur(s.t1 - s.t0)}</b></div></div>`).join('') || '<div class="empty">Windows has no boot records.</div>'}</div>
        ${d.admin ? '' : '<div class="hint" style="margin-top:8px">Run Full Sight as admin to also see how long each boot took.</div>'}</section></div></div>`;
  }

  // ---------------------------------------------------------------- CAME BACK
  function respawns(el, d) {
    const L = d.respawns.filter(r => hit(r.name, r.fn, r.parent));
    const tip = p => /services\.exe/i.test(p) ? `It's a Windows service - switch it off in <a href="#" data-gotab="svc">SERVICES</a> instead of ending it.`
      : /svchost|taskhost|taskeng/i.test(p) ? `Probably a scheduled task - look in <a href="#" data-gotab="sec">SECURITY &gt; TASKS</a>.`
      : /explorer/i.test(p) ? 'Explorer started it - a Startup entry or a tray app. Check STARTS WITH WINDOWS.'
      : p ? `<b>${esc(p)}</b> keeps launching it - deal with that one instead.` : '';
    el.innerHTML = `<section class="panel"><div class="ph"><h2>CAME BACK AFTER YOU ENDED IT</h2><span class="ph-sub">within 2 minutes - and who brought it back</span></div>
      <div class="cl-list">${L.map(r => `<div class="cl-row"><span class="cl-ic">&#8635;</span>
          <div class="cl-main"><b>${esc(r.fn || r.name)}</b> <span class="muted">${esc(r.name)}</span>${r.n > 1 ? ' ' + pill('warn', r.n + ' TIMES') : ''}
            <div class="cd">${tip(r.parent)}</div></div>
          <div class="cl-last">back after<br><b>${r.after}s</b></div>
          <div class="cl-last">started by<br><b>${esc(r.parent || '?')}</b></div>
          <div class="cl-last">${esc(when(r.t))}</div></div>`).join('')
        || '<div class="empty">Nothing came back. When you END something in PROCESSES and it returns within 2 minutes, it shows up here with whoever restarted it.</div>'}</div></section>`;
  }

  // ---------------------------------------------------------------- RESTARTS A LOT
  function churn(el, d) {
    const L = d.churn.filter(c => (R.allwin || !c.helper) && hit(c.name, c.fn, c.parent));
    el.innerHTML = `<section class="panel"><div class="ph"><h2>RESTARTS ALL DAY</h2><span class="ph-sub">programs that started ${10}+ times within an hour</span>
        <div class="ph-r"><label class="chk"><input type="checkbox" id="rc-allwin"${R.allwin ? ' checked' : ''}> show Windows helpers too</label></div></div>
      <div class="hint" style="margin:-4px 0 10px">A program that keeps starting and exiting is usually crashing, retrying an update, or being polled by another program (its parent).</div>
      <div class="cl-list">${L.map(c => `<div class="cl-row"><span class="cl-ic">&#128260;</span>
          <div class="cl-main"><b>${esc(c.fn || c.name)}</b> <span class="muted">${esc(c.name)}</span>${c.helper ? ' ' + pill('', 'WINDOWS HELPER') : ''}
            <div class="muted trunc">${esc(c.exe || '')}</div></div>
          <div class="cl-last">up to<br><b>${c.max}/hour</b></div>
          <div class="cl-last">started by<br><b>${esc(c.parent || '?')}</b></div>
          <div class="cl-last">last<br><b>${esc(ago(c.last))} ago</b></div></div>`).join('')
        || `<div class="empty">Nothing restarts all day${R.allwin ? '' : " (Windows' own helpers hidden)"}. Good sign.</div>`}</div></section>`;
  }

  // ---------------------------------------------------------------- SPIKES: when they happen + who causes them
  function spikes(el, d) {
    const L = d.spikes.filter(s => hit(...s.top.map(x => x[0])));
    const hours = Array(24).fill(0);
    for (const s of d.spikes) hours[new Date(s.t0 * 1000).getHours()]++;
    const hmax = Math.max(1, ...hours);
    const who = {};
    for (const s of d.spikes) s.top.forEach(([n, c], i) => { const w = who[n] || (who[n] = { n, times: 0, first: 0, share: 0 }); w.times++; if (!i) w.first++; w.share += c; });
    const top = Object.values(who).sort((a, b) => b.first - a.first || b.times - a.times).slice(0, 8);
    const tmax = Math.max(1, ...top.map(w => w.times));
    const love = top.map(w => [w.n, loveFor(w.n)]).filter(x => x[1]).slice(0, 4);
    el.innerHTML = `<div class="grid"><div class="col span5">
        <section class="panel"><div class="ph"><h2>WHO CAUSES THEM</h2><span class="ph-sub">${d.spikes.length} spikes recorded</span></div>
          ${top.map(w => `<div class="rc-who"><span class="trunc" data-tip="${esc(w.n)}">${esc(w.n)}</span><div class="bar1"><i style="width:${w.times / tmax * 100}%;background:${AVG}"></i></div>
            <span class="muted" data-tip="top culprit in ${w.first}, in the top 3 of ${w.times}">${w.first}&times; #1</span></div>`).join('') || '<div class="empty">No spikes yet - the CPU stayed under 85%.</div>'}</section>
        <section class="panel"><div class="ph"><h2>WHEN THEY HAPPEN</h2><span class="ph-sub">by hour of the day</span></div>
          <div class="rc-hist">${hours.map((n, h) => `<i style="height:${n / hmax * 100}%" data-tip="${String(h).padStart(2, '0')}:00 - ${n} spike${n === 1 ? '' : 's'}"></i>`).join('')}</div>
          <div class="rc-hours"><span>00</span><span>06</span><span>12</span><span>18</span><span>24</span></div></section>
        ${love.length ? `<section class="panel"><div class="ph"><h2>LOVE TIPS &#9829;</h2></div><div class="cl-list">${love.map(([n, t]) => `<div class="doc info"><div class="di">&#9829;</div><div><div class="dl">${esc(n)}</div><div class="dd">${esc(t)}</div></div></div>`).join('')}</div></section>` : ''}
      </div><div class="col span7"><section class="panel"><div class="ph"><h2>EVERY SPIKE</h2><span class="ph-sub">85%+ for 3 seconds or more</span></div>
        ${d.live_spike ? `<div class="hint warn-t" style="margin:-4px 0 8px">&#9889; Spiking right now - ${d.live_spike.peak}% peak so far.</div>` : ''}
        <div class="cl-list">${L.slice(0, 80).map(s => `<div class="cl-row rc-spk"><span class="rc-peak" style="--p:${s.peak}%"><b>${s.peak}%</b></span>
            <div class="cl-main"><b>${esc(when(s.t0))}</b> <span class="muted">for ${dur(s.dur)} &middot; avg ${s.avg}%</span>
              <div class="trunc">${s.top.map(([n, c]) => `<span class="tag">${esc(n)} ${c}%</span>`).join(' ')}</div></div></div>`).join('')
          || '<div class="empty">No spikes recorded yet.</div>'}</div></section></div></div>`;
  }
})();
