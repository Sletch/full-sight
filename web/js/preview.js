/* FULL SIGHT - PREVIEW dashboard (temporary single-page build).
   The engine behind it is complete. Next session the full game UI (arena, radar, port universe, tabs) replaces this file. */
'use strict';
const $ = s => document.querySelector(s);
const $$ = s => document.querySelectorAll(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const fmtB = b => { b = +b || 0; const u = ['B', 'KB', 'MB', 'GB', 'TB']; let i = 0; while (b >= 1024 && i < 4) { b /= 1024; i++; } return (i && b < 100 ? b.toFixed(1) : Math.round(b)) + ' ' + u[i]; };
const fmtR = b => fmtB(b) + '/s';
const ago = t => { const s = Math.max(0, Date.now() / 1000 - t); return s < 90 ? Math.round(s) + 's' : s < 5400 ? Math.round(s / 60) + 'm' : Math.round(s / 3600) + 'h'; };
const clock = t => new Date(t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
const upt = s => s < 3600 ? Math.floor(s / 60) + 'm' : s < 86400 ? Math.floor(s / 3600) + 'h ' + Math.floor(s % 3600 / 60) + 'm' : Math.floor(s / 86400) + 'd ' + Math.floor(s % 86400 / 3600) + 'h';
const hovered = sel => { const e = $(sel); return !!e && e.matches(':hover'); };
const push = (a, v) => { a.push(v); if (a.length > 120) a.shift(); };
const heat = v => v >= 85 ? '#d03b3b' : v >= 60 ? '#fab219' : '#38d6f5';

const S = { hello: null, meta: {}, procs: [], t: null, events: [], slow: null, slowv: -1, sort: 'cpu', q: '', n: 0, feedDirty: true, boss: null,
  hist: { cpu: [], ram: [], net: [], disk: [] } };
const SEVW = { high: 3, med: 2, low: 1 };
const SEVP = { high: ['crit', 'HIGH'], med: ['serious', 'MEDIUM'], low: ['warn', 'LOW'] };
const RPC = new Set(['lsass.exe', 'wininit.exe', 'services.exe', 'svchost.exe', 'spoolsv.exe']);
const SAFE = { crit: ['crit', 'CRITICAL'], sys: ['warn', 'WINDOWS'], ok: ['good', 'SAFE TO END'], hog: ['warn', 'HOG'], unknown: ['info', 'UNKNOWN'] };
const FLAG = { ssh: ['info', 'SSH'], rat: ['warn', 'REMOTE ACCESS'], vpn: ['info', 'VPN'], lol: ['warn', 'SCRIPT HOST'], masq: ['crit', 'IMPOSTOR?'],
  susp: ['crit', 'ODD FOLDER'], nopath: ['info', 'PROTECTED'], self: ['good', 'FULL SIGHT'], genuine: ['good', 'GENUINE'], suspect: ['crit', 'SUSPECT'] };
const EVI = { spawn: '+', exit: '&times;', conn: '&rarr;', inbound: '&larr;', listen: '&#9673;', unlisten: '&#9675;', alert: '&#9888;', resolved: '&#10003;',
  ping: '&#9678;', kill: '&#9760;', prio: '&darr;', info: 'i', svc: '&#9881;' };
const isHost = p => p[2].toLowerCase() === 'svchost.exe';
// second line under a process name: the exe, plus what this copy is doing (its services, or its role)
const sub = (m, name) => esc(name) + (m.svcs && m.svcs.length ? ' &middot; ' + esc(m.svcs.map(s => s.n).join(', ')) : m.role ? ' &middot; ' + esc(m.role) : '');
const words = (p, m) => (p[2] + ' ' + (m.fn || '') + ' ' + p[0] + ' ' + (m.role || '') + ' ' + (m.svcs || []).map(s => s.n + ' ' + s.d).join(' ')).toLowerCase();
const SCOPE = { net: ['', 'INTERNET'], lan: ['info', 'LAN'], vpn: ['good', 'VPN'], lo: ['info', 'THIS PC'] };
const cat = c => (S.hello && S.hello.cats[c]) || { label: 'Unknown / other', color: '#898781' };
const meta = (pid, name) => S.meta[pid] || { name: name || 'PID ' + pid, fn: name || 'PID ' + pid, cat: 'other', safe: 'unknown', flags: [], d: '' };
const svcName = (port, pname) => { const p = S.hello.ports[String(port)]; return p ? p[0] : RPC.has((pname || '').toLowerCase()) ? 'Windows RPC (dynamic)' : ''; };
const tag = t => `<span class="tag ${t[0]}">${t[1]}</span>`;

// ------------------------------------------------------------------ actions
function toast(msg, ok) {
  const d = document.createElement('div');
  d.className = 'toast ' + (ok ? 'ok' : 'err');
  d.textContent = msg;
  $('#toasts').appendChild(d);
  setTimeout(() => d.remove(), 4500);
}
async function act(body) {
  try {
    const r = await fetch('/api/action', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-FS-Token': window.FS_TOKEN }, body: JSON.stringify(body) });
    const j = await r.json();
    toast(j.msg || (j.ok ? 'Done.' : 'Failed.'), j.ok);
    return j;
  } catch (e) { toast('Engine unreachable: ' + e.message, false); }
}
function endProc(pid) {
  const m = meta(pid);
  if (confirm(`End ${m.fn || m.name} (PID ${pid})?\n\n${S.hello.safety[m.safe] || ''}`)) act({ action: 'kill', pid, ct: m.ct });
}
const slowProc = pid => act({ action: 'priority', pid, ct: meta(pid).ct, level: 'below' });

// ------------------------------------------------------------------ threat-change notices (say WHY the level moved)
const LVN = ['CALM', 'GUARDED', 'ELEVATED', 'HIGH', 'SEVERE'];
const SEVL = { high: 'high', med: 'medium', low: 'low' };
function notice(msg, dir) {
  const d = document.createElement('div');
  d.className = 'toast notice ' + dir;
  d.innerHTML = `<b>${dir === 'down' ? '&#9660;' : '&#9650;'} THREAT</b><span>${esc(msg)}</span>`;
  $('#toasts').appendChild(d);
  setTimeout(() => d.remove(), 10000);
}
function threatNotice(lv, list) {
  const now = new Map(list.map(a => [a.id, a]));
  // first frames after (re)connecting: the engine is re-finding steady-state alerts, so just learn the baseline
  if (S.lv == null || Date.now() < (S.graceUntil || 0)) { S.lv = lv; S.aids = now; return; }
  const added = list.filter(a => !S.aids.has(a.id)).sort((x, y) => (SEVW[y.sev] || 0) - (SEVW[x.sev] || 0));
  const cleared = [...S.aids.values()].filter(a => !now.has(a.id));
  const why = arr => arr.slice(0, 2).map(a => `${a.title} (${SEVL[a.sev] || a.sev})`).join(' · ') + (arr.length > 2 ? ` · +${arr.length - 2} more` : '');
  let msg = '', dir = 'up';
  if (lv > S.lv) msg = `${LVN[S.lv]} → ${LVN[lv]} because: ${why(added) || 'alerts got worse'}`;
  else if (lv < S.lv) { dir = 'down'; msg = `${LVN[S.lv]} → ${LVN[lv]}, cleared: ${why(cleared) || 'alerts expired'}`; }
  else if (added.some(a => a.sev !== 'low')) msg = `New ${SEVL[added[0].sev]} alert: ${added[0].title} (threat stays ${LVN[lv]})`;
  S.lv = lv; S.aids = now;
  if (!msg) return;
  notice(msg, dir);
  S.events.push({ t: Date.now() / 1000, k: dir === 'down' ? 'resolved' : 'alert', s: dir === 'down' ? 'info' : (added[0] ? added[0].sev : 'low'), m: 'Threat ' + msg });
  S.feedDirty = true;
}

// ------------------------------------------------------------------ sparkline
function spark(id, data, max, color) {
  const c = document.getElementById(id);
  const w = c.clientWidth, h = c.clientHeight, r = window.devicePixelRatio || 1;
  if (!w || !h) return;
  if (c.width !== Math.round(w * r)) { c.width = Math.round(w * r); c.height = Math.round(h * r); }
  const g = c.getContext('2d');
  g.setTransform(r, 0, 0, r, 0, 0);
  g.clearRect(0, 0, w, h);
  if (data.length < 2) return;
  const m = max || Math.max(1, ...data), n = data.length;
  g.beginPath();
  data.forEach((v, i) => { const x = i / (n - 1) * w, y = h - 2 - clamp(v / m, 0, 1) * (h - 4); if (i) g.lineTo(x, y); else g.moveTo(x, y); });
  g.strokeStyle = color; g.lineWidth = 1.5; g.lineJoin = 'round'; g.stroke();
  g.lineTo(w, h); g.lineTo(0, h); g.closePath();
  const gr = g.createLinearGradient(0, 0, 0, h);
  gr.addColorStop(0, color + '55'); gr.addColorStop(1, color + '00');
  g.fillStyle = gr; g.fill();
}

// ------------------------------------------------------------------ panels
function hud(t) {
  const s = t.sys, H = S.hist, gb = 2 ** 30;
  const bar = (id, pct, col) => { const e = $(id); e.style.width = clamp(pct, 0, 100) + '%'; e.style.background = col; };
  $('#v-cpu').innerHTML = `${Math.round(s.cpu)}<small>%</small>`;
  bar('#b-cpu', s.cpu, heat(s.cpu));
  $('#v-ram').innerHTML = `${(s.mem[1] / gb).toFixed(1)}<small>/ ${Math.round(s.mem[0] / gb)} GB</small>`;
  bar('#b-ram', s.mem[3], heat(s.mem[3]));
  $('#v-net').innerHTML = `${fmtR(s.net[0])}<small>&uarr; ${fmtR(s.net[1])}</small>`;
  bar('#b-net', (s.net[0] + s.net[1]) / Math.max(1, ...H.net) * 100, '#3987e5');
  $('#v-disk').innerHTML = fmtR(s.disk[0] + s.disk[1]);
  bar('#b-disk', (s.disk[0] + s.disk[1]) / Math.max(1, ...H.disk) * 100, '#9085e9');
  $('#c-proc').textContent = s.nproc;
  spark('s-cpu', H.cpu, 100, '#38d6f5'); spark('s-ram', H.ram, 100, '#9b8cff'); spark('s-net', H.net, 0, '#3987e5'); spark('s-disk', H.disk, 0, '#9085e9');
  const hp = clamp(Math.round(100 - s.cpu * 0.6 - Math.max(0, s.mem[3] - 50) * 0.8), 0, 100);
  $('#hp-v').textContent = hp;
  const hb = $('#hp-b');
  hb.style.width = hp + '%';
  hb.style.background = hp > 60 ? 'linear-gradient(90deg,#0ca30c,#5fd35f)' : hp > 30 ? 'linear-gradient(90deg,#c98500,#fab219)' : 'linear-gradient(90deg,#d03b3b,#ec835a)';
  // Lows are FYI, so they barely move the needle; one HIGH alert alone means ELEVATED.
  const score = t.alerts.reduce((a, x) => a + ({ high: 6, med: 3, low: 1 }[x.sev] || 0), 0);
  const lv = score === 0 ? 0 : score <= 4 ? 1 : score <= 9 ? 2 : score <= 15 ? 3 : 4;
  const L = [['CALM', '#0ca30c'], ['GUARDED', '#38d6f5'], ['ELEVATED', '#fab219'], ['HIGH', '#ec835a'], ['SEVERE', '#d03b3b']][lv];
  const n = t.alerts.length;
  const worst = t.alerts.some(x => x.sev === 'high') ? 'high' : t.alerts.some(x => x.sev === 'med') ? 'medium' : n ? 'low' : '';
  $('#threat').className = 'threat lv' + (lv + 1);
  $('#threat').title = `Threat ${lv + 1}/5 - ${n} alert${n === 1 ? '' : 's'}${worst ? ', worst: ' + worst : ''}`;
  $('#threat-v').innerHTML = `<span class="dot" style="background:${L[1]}"></span> ${L[0]} <small>${lv + 1}/5 · ${n} alert${n === 1 ? '' : 's'}${worst ? ' (' + worst + ')' : ''}</small>`;
  threatNotice(lv, t.alerts);
  $$('#modes button').forEach(b => b.classList.toggle('on', b.dataset.m === t.mode));
}

function groups() {
  const g = {};
  for (const p of S.procs) {
    if (p[0] === 0) continue;
    const m = meta(p[0], p[2]), k = isHost(p) ? 'svc:' + p[0] : p[2].toLowerCase();  // every Service Host is its own job
    const x = g[k] || (g[k] = { name: p[2], fn: m.fn || p[2], cat: m.cat, safe: m.safe, d: m.d, cpu: 0, ram: 0, n: 0, top: p });
    x.cpu += p[3]; x.ram += p[4]; x.n++;
    if (p[3] > x.top[3]) x.top = p;
  }
  return Object.values(g).sort((a, b) => b.cpu - a.cpu || b.ram - a.ram);
}

function boss(gs) {
  const b = gs[0];
  S.boss = b;
  if (!b) return;
  const c = cat(b.cat), ncpu = S.hello.host.ncpu || 1;
  $('#boss').innerHTML = `<div class="boss-top"><div class="crest" style="background:radial-gradient(circle at 50% 35%,rgba(255,255,255,.2),transparent 60%),${c.color}"><span style="font-size:28px;color:#fff">&#9876;</span></div>
    <div class="who"><div class="lbl">CURRENT BOSS</div><div class="nm trunc">${esc(b.fn)}</div><div class="ttl">${esc(b.name)}${b.n > 1 ? ' &times;' + b.n : ''} &middot; ${esc(S.hello.boss[b.cat] || '')}</div></div></div>
    <div class="bar-row"><span class="k">CPU</span><div class="bossbar"><i style="width:${clamp(b.cpu * ncpu, 0, 100)}%"></i></div><span class="v">${b.cpu.toFixed(1)}% of CPU</span></div>
    <div class="bar-row"><span class="k">RAM</span><div class="bossbar ram"><i style="width:${clamp(b.ram / 2 ** 32 * 100, 0, 100)}%"></i></div><span class="v">${fmtB(b.ram)}</span></div>
    <div class="desc">${esc(b.d)}</div>
    <div class="acts"><button class="btn slow" data-a="slow">SLOW IT DOWN</button><button class="btn danger" data-a="kill"${b.safe === 'crit' ? ' disabled' : ''}>BANISH${b.n > 1 ? ' ALL ' + b.n : ''}</button></div>
    <div class="hint" style="margin-top:6px">${esc(S.hello.safety[b.safe] || '')}</div>`;
}

function hogs(gs) {
  const top = gs.slice(0, 8), mx = Math.max(2, top.length ? top[0].cpu : 0);
  $('#hogs').innerHTML = top.map((g, i) => `<div class="hog" title="${esc(g.d)}"><div class="rank">${i + 1}</div>
    <div style="min-width:0"><div class="nm"><span class="dot" style="background:${cat(g.cat).color}"></span><span class="t">${esc(g.fn)}</span>${g.n > 1 ? `<span class="x">&times;${g.n}</span>` : ''}</div>
    <div class="meter"><i style="width:${g.cpu / mx * 100}%;background:${cat(g.cat).color}"></i></div></div>
    <div class="val">${g.cpu.toFixed(1)}%<small>${fmtB(g.ram)}</small></div></div>`).join('');
  const by = {};
  for (const g of gs) by[g.cat] = (by[g.cat] || 0) + g.cpu;
  const ks = Object.keys(S.hello.cats);
  $('#catstack').innerHTML = ks.filter(k => by[k] > 0.05).map(k => `<i style="flex-grow:${by[k].toFixed(2)};background:${cat(k).color}" title="${esc(cat(k).label)}: ${by[k].toFixed(1)}%"></i>`).join('');
  $('#catleg').innerHTML = ks.map(k => `<span><i class="sw" style="background:${cat(k).color}"></i>${esc(cat(k).label)} ${(by[k] || 0).toFixed(1)}%</span>`).join('');
}

function alerts(list) {
  const a = list.slice().sort((x, y) => (SEVW[y.sev] || 0) - (SEVW[x.sev] || 0) || y.since - x.since);
  $('#alerts').innerHTML = a.length ? a.map(x => {
    const p = SEVP[x.sev] || ['info', 'INFO'];
    return `<div class="alert sev-${esc(x.sev)}"><div class="ai">${x.sev === 'low' ? '!' : '&#9888;'}</div>
      <div style="min-width:0"><div class="at">${esc(x.title)}</div><div class="ad">${esc(x.detail)}</div>${x.fix ? `<div class="af">${esc(x.fix)}</div>` : ''}</div>
      <div class="ar"><span class="pill ${p[0]}">${p[1]}</span><span class="am">${ago(x.since)} ago</span></div></div>`;
  }).join('') : '<div class="allclear">&#10003; All clear - no active alerts.</div>';
}

function feed() {
  $('#feed').innerHTML = S.events.slice(-60).reverse().map(e => `<div class="ev s-${esc(e.s)}"><span class="tm">${clock(e.t)}</span><span class="ic">${EVI[e.k] || '&middot;'}</span><span class="m">${esc(e.m)}</span></div>`).join('');
}

function ports(t) {
  const tcp = t.listen.filter(l => l[1] === 'T'), udp = new Set(t.listen.filter(l => l[1] === 'U').map(l => l[3]));
  const open = new Set(tcp.map(l => l[3])), seen = new Set(), rows = [];
  for (const l of tcp.slice().sort((a, b) => a[3] - b[3])) if (l[4] !== 'local' && !seen.has(l[3])) { seen.add(l[3]); rows.push(l); }
  const local = [...open].filter(p => !seen.has(p)).length;
  $('#c-port').textContent = open.size;
  $('#ports-sub').textContent = `${rows.length} reachable from your network · ${local} this-PC-only · ${udp.size} UDP · ${(65535 - open.size).toLocaleString()} TCP closed`;
  $('#ports').innerHTML = rows.map(l => {
    const m = meta(l[0]), info = S.hello.ports[String(l[3])], risk = info ? info[2] : '';
    return `<tr title="${esc(info ? info[1] : '')}"><td class="mono"><b>${l[3]}</b></td><td>${esc(svcName(l[3], m.name) || '-')}</td>
      <td><div class="pname"><span class="dot" style="background:${cat(m.cat).color}"></span><span class="nm">${esc(m.fn || m.name)}</span></div></td>
      <td>${l[4] === 'all' ? '<span class="pill">ALL INTERFACES</span>' : `<span class="pill info">${esc(l[2])}</span>`}${risk === 'high' ? ' <span class="pill crit">RISKY</span>' : risk === 'med' ? ' <span class="pill warn">CAUTION</span>' : ''}</td></tr>`;
  }).join('');
}

function lat(list) {
  $('#lat').innerHTML = list.map(([n, ip, last, loss, avg, jit]) => {
    const st = loss >= 50 ? ['crit', 'DOWN'] : (avg || 0) > 150 || loss > 5 ? ['warn', 'SLOW'] : ['good', 'OK'];
    return `<div class="lat-card" title="${esc(ip)}"><div class="n">${esc(n.toUpperCase())} <span class="pill ${st[0]}">${st[1]}</span></div>
      <div class="v">${last == null ? '-' : Math.round(last)}<small> ms</small></div><div class="s">avg ${avg ?? '-'} · jitter ${jit ?? '-'} · loss ${loss}%</div></div>`;
  }).join('');
}

function ssh(t) {
  if (!S.slow) return;
  const inv = S.slow.ssh || {}, W = {};
  (S.slow.watched || []).forEach(w => { W[w.name.toLowerCase()] = w; });
  const keys = inv.keys || [], unenc = keys.filter(k => k.private && k.private.encrypted === false).length;
  const auth = (inv.authorized || []).length + ((inv.server || {}).admin_keys || []).length;
  const progs = S.procs.filter(p => (meta(p[0], p[2]).flags || []).includes('ssh')).length;
  const live = t.conns.filter(c => c[5] === 'ESTABLISHED' && (c[2] === 22 || c[4] === 22)).length;
  const svc = w => !w || w.state === 'absent' ? ['#0ca30c', 'Not installed'] : /run/i.test(w.state) ? ['#fab219', 'Running'] : ['#0ca30c', 'Off (' + esc(w.start || w.state) + ')'];
  const card = (k, col, v, s) => `<div class="scard"><div class="k">${k}</div><div class="v"><span class="dot" style="background:${col}"></span> ${v}</div><div class="s">${s}</div></div>`;
  const a = svc(W.sshd), g = svc(W['ssh-agent']);
  if (g[1] === 'Running') g[0] = '#38d6f5';
  $('#ssh').innerHTML = card('SSH SERVER', a[0], a[1], 'lets other machines log in here') + card('SSH AGENT', g[0], g[1], 'holds unlocked keys in memory')
    + card('YOUR KEYS', unenc ? '#d03b3b' : '#0ca30c', keys.length, unenc ? `${unenc} with NO passphrase` : 'all passphrase-protected')
    + card('CAN LOG IN HERE', auth ? '#fab219' : '#0ca30c', auth, 'authorized keys on this PC')
    + card('KNOWN HOSTS', '#38d6f5', inv.known_hosts || 0, 'servers you have connected to')
    + card('LIVE NOW', live ? '#fab219' : '#0ca30c', progs + live, `${progs} SSH programs · ${live} SSH connections`);
}

function procs() {
  const q = S.q.trim().toLowerCase(), ncpu = S.hello.host.ncpu || 1;
  let ps = S.procs.filter(p => p[0] !== 0);
  if (S.onlySvc) ps = ps.filter(isHost);
  if (q) ps = ps.filter(p => words(p, meta(p[0], p[2])).includes(q));
  const K = { cpu: p => -p[3], ram: p => -p[4], name: p => p[2].toLowerCase() }[S.sort];
  ps.sort((a, b) => { const x = K(a), y = K(b); return x < y ? -1 : x > y ? 1 : 0; });
  $('#proc-count').textContent = `${ps.length} of ${S.procs.length}`;
  $('#procs').innerHTML = ps.slice(0, 120).map(p => {
    const m = meta(p[0], p[2]), c = cat(m.cat);
    return `<tr title="${esc(m.d)}"><td><div class="pname"><span class="dot" style="background:${c.color}"></span><span class="nm">${esc(m.fn || p[2])}</span><span class="fn">${sub(m, p[2])}</span></div></td>
      <td class="num mono">${p[0]}</td><td class="ink2">${esc(c.label)}</td>
      <td class="num"><div class="cellbar">${p[3].toFixed(1)}%<span class="b"><i style="width:${clamp(p[3] * ncpu, 0, 100)}%;background:${c.color}"></i></span></div></td>
      <td class="num">${fmtB(p[4])}</td><td class="num">${p[6]}</td>
      <td><div class="flags">${tag(SAFE[m.safe] || SAFE.unknown)}${(m.flags || []).filter(f => FLAG[f]).map(f => tag(FLAG[f])).join('')}</div></td>
      <td style="white-space:nowrap"><button class="btn slow" data-a="slow" data-pid="${p[0]}" style="padding:2px 7px">SLOW</button> <button class="btn danger" data-a="kill" data-pid="${p[0]}" style="padding:2px 7px"${m.safe === 'crit' ? ' disabled' : ''}>END</button></td></tr>`;
  }).join('');
}

function conns(t) {
  const cs = t.conns.filter(c => c[5] === 'ESTABLISHED' && c[7] !== 'lo');
  $('#c-conn').textContent = cs.length;
  cs.sort((a, b) => (a[6] === 'in' ? 0 : 1) - (b[6] === 'in' ? 0 : 1) || a[0] - b[0]);
  $('#conn-sub').textContent = `${cs.length} live · ${cs.filter(c => c[6] === 'in').length} inbound · who your programs are talking to right now`;
  $('#conns').innerHTML = cs.slice(0, 150).map(c => {
    const m = meta(c[0]), inb = c[6] === 'in', port = inb ? c[2] : c[4], sv = svcName(port, ''), sc = SCOPE[c[7]] || SCOPE.net;
    return `<tr><td><div class="pname"><span class="dot" style="background:${cat(m.cat).color}"></span><span class="nm">${esc(m.fn || m.name)}</span><span class="fn">${sub(m, m.name)}</span></div></td>
      <td class="${inb ? 'dir-in' : 'dir-out'}">${inb ? '&larr; IN' : '&rarr; OUT'}</td><td class="trunc" style="max-width:340px">${esc(c[8] || c[3])}</td>
      <td class="mono">${port}${sv ? ` <span class="muted">${esc(sv)}</span>` : ''}</td><td><span class="pill ${sc[0]}">${sc[1]}</span></td><td class="mono muted">${esc(c[3])}:${c[4]}</td></tr>`;
  }).join('');
}

function posture() {
  const sl = S.slow, ORD = { bad: 0, warn: 1, info: 2, good: 3 }, PI = { good: '&#10003;', warn: '!', bad: '&#10007;', info: 'i' };
  const P = (sl.posture || []).slice().sort((a, b) => (ORD[a.state] ?? 4) - (ORD[b.state] ?? 4));
  const n = s => P.filter(c => c.state === s).length;
  $('#post-sub').textContent = `${n('bad')} problems · ${n('warn')} warnings · ${n('good')} OK`;
  $('#posture').innerHTML = P.map(c => `<div class="pcheck ${esc(c.state)}"><div class="pi" style="font-weight:700;text-align:center">${PI[c.state] || '&middot;'}</div><div><div class="pl">${esc(c.label)}</div><div class="pd">${esc(c.detail)}</div>${c.fix && c.state !== 'good' ? `<div class="pf">FIX &rsaquo; ${esc(c.fix)}</div>` : ''}</div></div>`).join('')
    + `<div class="hint" style="margin-top:8px">Second-hand sweep: ${(sl.autoruns || []).length} startup items · ${sl.tasks ? sl.tasks.length : '...'} non-Microsoft scheduled tasks · ${(sl.tp_services || []).filter(s => !s.ms).length} third-party auto-start services · ${(sl.accounts || []).length} local accounts. Full tables arrive with the SOC tab.</div>`;
}

function ticker(t) {
  const r = t.radar || {}, k = t.pkt, s = t.sys;
  $('#tk').innerHTML = [
    S.hello.host.admin ? '<span class="pill good">ADMIN</span> full sight' : '<span class="pill warn">LIMITED</span> for full sight and the packet radar, stop Full Sight, open it again and click Yes',
    `Packet radar: ${esc((r.status || 'off').toUpperCase())}${k ? ` &middot; ${Math.round(k.rate[0])} in / ${Math.round(k.rate[1])} out packets/s` : ''}${r.err ? ' &middot; ' + esc(r.err) : ''}`,
    `${s.nthr.toLocaleString()} threads &middot; ${s.nhnd.toLocaleString()} handles`,
    `Full Sight itself: ${s.self ? s.self[0].toFixed(1) + '% CPU, ' + fmtB(s.self[1]) : '-'}`,
    'PREVIEW BUILD &middot; full game UI lands next session',
  ].map(x => `<span class="tk-item">${x}</span>`).join('');
  $('#tk-r').textContent = `tick ${t.tickms} ms · frame #${t.seq} · PC up ${upt(s.up)}`;
}

function render(t) {
  hud(t);
  const gs = groups();
  if (!hovered('#boss')) boss(gs);
  hogs(gs);
  alerts(t.alerts);
  if (S.feedDirty) { feed(); S.feedDirty = false; }
  ports(t); lat(t.lat); ssh(t); ticker(t);
  if (!hovered('#procwrap')) procs();
  if (!hovered('#connwrap')) conns(t);
}

function svcline() {
  const h = S.slow && S.slow.svchost, el = $('#svcline');
  if (!h || !h.hosts) { el.innerHTML = ''; return; }
  const ok = h.suspect ? `<span class="pill crit">${h.suspect} SUSPECT</span>` : `<span class="pill good">&#10003; ${h.genuine}/${h.hosts} GENUINE</span>`;
  const acc = Object.entries(h.accounts || {}).map(([k, v]) => `${v} as ${k}`).join(', ');
  el.innerHTML = `<b>SERVICE HOSTS</b><span>${h.hosts} &times; svchost.exe running ${h.services} different Windows services &middot; ${h.single} solo, ${h.multi.length} shared &middot; ${fmtB(h.ram)}</span>${ok}
    <button class="link" id="svc-only">${S.onlySvc ? 'SHOW ALL PROCESSES' : 'SHOW ONLY THESE'}</button>`;
  el.title = `Same program file, different jobs: each svchost.exe runs its own Windows service. Windows gives every service its own host on PCs with more than ${((h.split_kb || 3670016) / 1048576).toFixed(1)} GB of RAM, so one crash only takes down one service and you can see exactly which service uses CPU, RAM or the network.\n\nGENUINE = the real Microsoft file in System32, started by services.exe, running a registered service.\nAccounts: ${acc}.`;
}

// ------------------------------------------------------------------ live stream
async function loadSlow(v) {
  S.slowv = v;
  try { S.slow = await (await fetch('/api/slow')).json(); posture(); svcline(); if (S.t) ssh(S.t); } catch (e) { S.slowv = -1; }
}

function connect() {
  const es = new EventSource('/api/stream');
  let off = null;
  const online = () => { clearTimeout(off); off = null; $('#offline').classList.remove('show'); };
  es.addEventListener('hello', e => {
    const h = JSON.parse(e.data), H = h.hist;
    S.hello = h; S.meta = h.meta || {}; S.events = (h.events || []).slice(-400); S.feedDirty = true;
    S.lv = null; S.graceUntil = Date.now() + 20000;
    S.hist = { cpu: H.cpu.slice(-120), ram: H.ram.slice(-120), net: H.rx.map((v, i) => v + H.tx[i]).slice(-120), disk: H.dr.map((v, i) => v + H.dw[i]).slice(-120) };
    const x = h.host;
    $('#host-sub').textContent = `${x.hostname} · ${(x.cpu || 'CPU').replace(/\((R|TM)\)/g, '').replace(/\s+CPU\s+/, ' ')} · ${fmtB(x.ram)} RAM · ${x.os || 'Windows'} ${x.os_ver || ''}`;
    online();
  });
  es.addEventListener('tick', e => {
    if (!S.hello) return;
    const t = JSON.parse(e.data), s = t.sys;
    online();
    Object.assign(S.meta, t.meta);
    S.procs = t.procs; S.t = t;
    if (t.ev.length) { S.events.push(...t.ev); if (S.events.length > 400) S.events.splice(0, S.events.length - 400); S.feedDirty = true; }
    push(S.hist.cpu, s.cpu); push(S.hist.ram, s.mem[3]); push(S.hist.net, s.net[0] + s.net[1]); push(S.hist.disk, s.disk[0] + s.disk[1]);
    if (++S.n % 30 === 0) { const live = new Set(t.procs.map(p => String(p[0]))); for (const k of Object.keys(S.meta)) if (!live.has(k)) delete S.meta[k]; }
    if (t.slowv !== S.slowv) loadSlow(t.slowv);
    if (!document.hidden) render(t);
    if (!S.splashed) { S.splashed = true; setTimeout(() => $('#splash').classList.add('gone'), Math.max(250, 1500 - performance.now())); }
  });
  es.onerror = () => {
    if (!S.splashed) $('#splash-msg').textContent = 'engine not answering yet - if this stays, open Full Sight again from the Start menu';
    if (!off) off = setTimeout(() => $('#offline').classList.add('show'), 4000);
  };
}

// ------------------------------------------------------------------ wiring
$('#modes').onclick = e => { const m = e.target.closest('button')?.dataset.m; if (m) act({ action: 'mode', mode: m }); };
$('#q').oninput = e => { S.q = e.target.value; if (S.t) procs(); };
$('#sort').onclick = e => { const b = e.target.closest('button'); if (!b) return; S.sort = b.dataset.s; $$('#sort button').forEach(x => x.classList.toggle('on', x === b)); if (S.t) procs(); };
$('#rescan').onclick = () => act({ action: 'rescan' });
$('#svcline').onclick = e => { if (e.target.id !== 'svc-only') return; S.onlySvc = !S.onlySvc; svcline(); if (S.t) procs(); };
$('#power').onclick = () => { if (confirm('Stop Full Sight? To start it again, open Full Sight from the Start menu.')) act({ action: 'shutdown' }); };
$('#procs').onclick = e => { const b = e.target.closest('button'); if (!b) return; const pid = +b.dataset.pid; if (b.dataset.a === 'slow') slowProc(pid); else endProc(pid); };
$('#boss').onclick = e => {
  const a = e.target.closest('button')?.dataset.a, b = S.boss;
  if (!a || !b) return;
  if (a === 'slow') return slowProc(b.top[0]);
  if (b.n === 1) return endProc(b.top[0]);
  if (confirm(`Banish all ${b.n} copies of ${b.fn} (${b.name})?\n\n${S.hello.safety[b.safe] || ''}`)) act({ action: 'kill_name', name: b.name });
};
connect();
