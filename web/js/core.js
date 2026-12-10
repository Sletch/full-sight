/* FULL SIGHT - dashboard core.
   Live stream, shared state, the HUD, the tab router, charts, fix buttons and the LOWER THREAT stepper.
   Every tab lives in its own file (hq.js, procs.js, ...) and only the tab on screen renders - kind to an old CPU. */
'use strict';

// ------------------------------------------------------------------ tiny helpers
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const fmtB = b => { b = +b || 0; const u = ['B', 'KB', 'MB', 'GB', 'TB']; let i = 0; while (b >= 1024 && i < 4) { b /= 1024; i++; } return (i && b < 100 ? b.toFixed(1) : Math.round(b)) + ' ' + u[i]; };
const fmtR = b => fmtB(b) + '/s';
const fmtN = n => (+n || 0).toLocaleString();
const ago = t => { const s = Math.max(0, Date.now() / 1000 - t); return s < 90 ? Math.round(s) + 's' : s < 5400 ? Math.round(s / 60) + 'm' : s < 172800 ? Math.round(s / 3600) + 'h' : Math.round(s / 86400) + 'd'; };
const clock = t => new Date(t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
const hm = t => new Date(t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
const day = t => new Date(t * 1000).toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' });
const when = t => day(t) + ' ' + hm(t);
const upt = s => s < 3600 ? Math.floor(s / 60) + 'm' : s < 86400 ? Math.floor(s / 3600) + 'h ' + Math.floor(s % 3600 / 60) + 'm' : Math.floor(s / 86400) + 'd ' + Math.floor(s % 86400 / 3600) + 'h';
const hovered = el => !!el && el.matches(':hover');
const push = (a, v, n = 240) => { a.push(v); if (a.length > n) a.shift(); };
const heat = v => v >= 85 ? '#d03b3b' : v >= 60 ? '#fab219' : '#38d6f5';
const pill = (cls, txt) => `<span class="pill ${cls}">${txt}</span>`;
const tag = t => `<span class="tag ${t[0]}">${t[1]}</span>`;
const api = async path => { const r = await fetch(path); if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); };
const sleep = ms => new Promise(r => setTimeout(r, ms));

// ------------------------------------------------------------------ shared state
// How to get admin rights, said one way everywhere: a LIMITED Full Sight was started with No on the Windows prompt.
const ADMIN_HOW = 'stop Full Sight, open it again and click Yes on the Windows prompt';
const S = {
  hello: null, meta: {}, procs: [], t: null, events: [], slow: null, slowv: -1, n: 0, feedDirty: true,
  tab: localStorage.getItem('fs.tab') || 'hq',
  hist: { t: [], cpu: [], ram: [], rx: [], tx: [], dr: [], dw: [] },
  latHist: {},
};
const SEVW = { high: 6, med: 3, low: 1 };       // threat score per alert
const LVMAX = [0, 4, 9, 15];                     // highest score that still counts as level 0..3
const LV = [['CALM', '#0ca30c'], ['GUARDED', '#38d6f5'], ['ELEVATED', '#fab219'], ['HIGH', '#ec835a'], ['SEVERE', '#d03b3b']];
const SEVP = { high: ['crit', 'HIGH'], med: ['serious', 'MEDIUM'], low: ['warn', 'LOW'], info: ['info', 'INFO'] };
const SEVR = { high: 3, med: 2, low: 1, info: 0 };
const score = list => list.reduce((a, x) => a + (SEVW[x.sev] || 0), 0);
const level = s => s === 0 ? 0 : s <= 4 ? 1 : s <= 9 ? 2 : s <= 15 ? 3 : 4;
const RPC = new Set(['lsass.exe', 'wininit.exe', 'services.exe', 'svchost.exe', 'spoolsv.exe']);
const SAFE = { crit: ['crit', 'CRITICAL'], sys: ['warn', 'WINDOWS'], ok: ['good', 'SAFE TO END'], hog: ['warn', 'HOG'], unknown: ['info', 'UNKNOWN'] };
const FLAG = { ssh: ['info', 'SSH'], rat: ['warn', 'REMOTE ACCESS'], vpn: ['info', 'VPN'], lol: ['warn', 'SCRIPT HOST'], masq: ['crit', 'IMPOSTOR?'],
  susp: ['crit', 'ODD FOLDER'], nopath: ['info', 'PROTECTED'], self: ['good', 'FULL SIGHT'], genuine: ['good', 'GENUINE'], suspect: ['crit', 'SUSPECT'] };
const SCOPE = { net: ['', 'INTERNET'], lan: ['info', 'LAN'], vpn: ['good', 'VPN'], lo: ['info', 'THIS PC'] };
const isHost = p => p[2].toLowerCase() === 'svchost.exe';
const cat = c => (S.hello && S.hello.cats[c]) || { label: 'Unknown / other', color: '#898781' };
const meta = (pid, name) => S.meta[pid] || { name: name || 'PID ' + pid, fn: name || 'PID ' + pid, cat: 'other', safe: 'unknown', flags: [], d: '' };
const svcName = (port, pname) => { const p = S.hello.ports[String(port)]; return p ? p[0] : RPC.has((pname || '').toLowerCase()) ? 'Windows RPC (dynamic)' : ''; };
const sub = (m, name) => esc(name) + (m.svcs && m.svcs.length ? ' &middot; ' + esc(m.svcs.map(s => s.n).join(', ')) : m.role ? ' &middot; ' + esc(m.role) : '');
const words = (p, m) => (p[2] + ' ' + (m.fn || '') + ' ' + p[0] + ' ' + (m.role || '') + ' ' + (m.svcs || []).map(s => s.n + ' ' + s.d).join(' ')).toLowerCase();
const isAdmin = () => !!(S.hello && S.hello.host.admin);

// ------------------------------------------------------------------ toasts, modal, drawer, tooltip
function toast(msg, ok, ms = 5000) {
  const d = document.createElement('div');
  d.className = 'toast ' + (ok ? 'ok' : 'err');
  d.textContent = msg;
  $('#toasts').appendChild(d);
  setTimeout(() => d.remove(), ms);
}
function notice(msg, dir) {
  const d = document.createElement('div');
  d.className = 'toast notice ' + dir;
  d.innerHTML = `<b>${dir === 'down' ? '&#9660;' : '&#9650;'} THREAT</b><span>${esc(msg)}</span>`;
  $('#toasts').appendChild(d);
  setTimeout(() => d.remove(), 10000);
}
async function act(body, quiet, btn) {
  const end = body.action === 'pkt_watch' ? () => {} : busyStart(body.label || ACTW[body.action] || 'Working', btn || document.activeElement);
  try {
    const r = await fetch('/api/action', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-FS-Token': window.FS_TOKEN }, body: JSON.stringify(body) });
    const j = await r.json();
    end(!!j.ok);
    if (!quiet) toast(j.msg || (j.ok ? 'Done.' : 'Failed.'), j.ok);
    return j;
  } catch (e) { end(false); toast('Engine unreachable: ' + e.message, false); return { ok: false, msg: 'Engine unreachable: ' + e.message }; }
}
/* "working..." - an old PC can take a while, so every action shows it's running until the engine answers:
   a small panel bottom-right (after 1/4 s, so quick ones don't flicker) and a spinner on the button you clicked. */
const ACTW = { kill: 'Ending a process', kill_name: 'Ending every copy', priority: 'Changing priority', mode: 'Switching mode', radar: 'Switching the packet radar',
  rescan: 'Starting a full sweep', fix: 'Applying the fix', undo: 'Undoing the change', fortress: 'Switching Fortress', fortress_auto: 'Fortress auto-mode',
  allow: 'Whitelisting', disallow: 'Removing from the whitelist', snooze: 'Snoozing', unsnooze: 'Un-snoozing', cleanup_scan: 'Starting the junk scan',
  reveal_path: 'Opening the folder', reveal: 'Showing the file', boost: 'Foreground Boost', doctor_rescan: 'Re-checking your hardware',
  saferoom_open: 'Opening the Safe Room', saferoom_site: 'Saving your sites', shutdown: 'Stopping Full Sight' };
const BUSY = { box: null, hold: 0 };
function busyStart(label, btn) {
  if (BUSY.hold) return () => {};  // a batch is running: its own panel tells the story
  if (!BUSY.box) { BUSY.box = document.createElement('div'); BUSY.box.id = 'busy'; BUSY.box.setAttribute('role', 'status'); BUSY.box.setAttribute('aria-live', 'polite'); document.body.append(BUSY.box); }
  const el = document.createElement('div'), t0 = performance.now();
  el.className = 'bz';
  el.innerHTML = `<i class="spin"></i><span class="bz-l">${esc(label)}...</span><span class="bz-t"></span>`;
  const b = btn && btn.tagName === 'BUTTON' && !btn.closest('#modal') ? btn : null, was = b && b.disabled;
  if (b) { b.classList.add('busy'); b.disabled = true; }
  const show = setTimeout(() => BUSY.box.append(el), 250);
  const tick = setInterval(() => { el.querySelector('.bz-t').textContent = Math.round((performance.now() - t0) / 1000) + 's'; }, 1000);
  const end = ok => {
    clearTimeout(show); clearInterval(tick);
    if (b) { b.classList.remove('busy'); b.disabled = was; }
    if (!el.isConnected) return;
    el.classList.add(ok ? 'ok' : 'bad');
    el.querySelector('.spin').outerHTML = `<b>${ok ? '&#10003;' : '&#10007;'}</b>`;
    setTimeout(() => el.remove(), 1500);
  };
  end.set = t => { el.querySelector('.bz-l').textContent = t + '...'; };
  return end;
}
/* one panel for a batch (tick-box runs, the ONE BUTTON tune-up): the single steps inside it stay quiet */
function busyBatch(label, btn) {
  const end = busyStart(label, btn);
  BUSY.hold++;
  return { set: t => end.set && end.set(t), end: ok => { BUSY.hold = Math.max(0, BUSY.hold - 1); end(ok); } };
}

let modalClose = null;
/* modal({title, html, buttons:[{label, cls, value} | {label, cls, keep:true, onClick(box, close)}], wide, onShow(box, close)}) -> Promise(value) */
function modal(o) {
  if (modalClose) modalClose(null);
  return new Promise(res => {
    const m = $('#modal');
    m.innerHTML = `<div class="modal-box${o.wide ? ' wide' : ''}" role="dialog" aria-modal="true"><h3>${o.title}</h3><div class="mb">${o.html || ''}</div>
      <div class="row">${(o.buttons || []).map((b, i) => `<button class="btn ${b.cls || ''}" data-mi="${i}">${b.label}</button>`).join('')}</div></div>`;
    m.classList.add('show');
    const key = e => { if (e.key === 'Escape') close(null); };
    const close = v => { m.classList.remove('show'); m.innerHTML = ''; m.onclick = null; document.removeEventListener('keydown', key); modalClose = null; res(v); };
    modalClose = close;
    document.addEventListener('keydown', key);
    m.onclick = e => {
      if (e.target === m && !o.sticky) return close(null);
      const b = e.target.closest('[data-mi]');
      if (!b || b.disabled) return;
      const spec = o.buttons[+b.dataset.mi];
      if (spec.keep) return spec.onClick && spec.onClick(m.firstElementChild, close);
      close(spec.value !== undefined ? spec.value : +b.dataset.mi);
    };
    if (o.onShow) o.onShow(m.firstElementChild, close);
    const def = m.querySelector('.btn.go, .btn.danger');
    if (def) def.focus();
  });
}
const confirmBox = (title, html, ok = 'DO IT', cls = 'go') => modal({ title, html, buttons: [{ label: 'CANCEL', value: false }, { label: ok, cls, value: true }] });

function drawer(html, key) {
  const d = $('#drawer');
  d.innerHTML = `<button class="icon-btn dr-x" title="Close (Esc)">&times;</button>${html}`;
  d.classList.add('open');
  d.classList.toggle('wide', String(key || '').startsWith('fi:'));
  S.drawer = key || 'x';
}
function drawerClose() { $('#drawer').classList.remove('open'); S.drawer = null; }

const TT = $('#tooltip');
let ttEl = null;
document.addEventListener('mouseover', e => {
  const el = e.target.closest('[data-tip]');
  if (el === ttEl) return;
  ttEl = el;
  if (!el) { TT.classList.remove('show'); return; }
  TT.innerHTML = esc(el.dataset.tip).replace(/\n/g, '<br>');
  TT.classList.add('show');
});
document.addEventListener('mousemove', e => {
  if (!ttEl) return;
  const w = TT.offsetWidth, h = TT.offsetHeight;
  TT.style.left = clamp(e.clientX + 14, 4, innerWidth - w - 6) + 'px';
  TT.style.top = (e.clientY + 16 + h > innerHeight ? e.clientY - h - 10 : e.clientY + 16) + 'px';
});

// ------------------------------------------------------------------ charts
function spark(id, data, max, color) {
  const c = typeof id === 'string' ? document.getElementById(id) : id;
  if (!c) return;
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

/* A resizable time chart with a hover crosshair. One y-axis only: series in a chart share a unit.
   new TimeChart(host, {id, h, series:[{label, color}], max, fmt, band:{from, color, label}, tfmt}) then .set(ts, [ys...]) */
class TimeChart {
  constructor(host, o) {
    this.o = Object.assign({ h: 150, fmt: v => Math.round(v), tfmt: clock }, o);
    const saved = +localStorage.getItem('fs.ch.' + o.id);
    host.innerHTML = `<div class="chart" style="height:${saved || this.o.h}px"><canvas></canvas><div class="ch-tip"></div><div class="ch-grip" title="Drag to resize"></div></div>`
      + (o.series.length > 1 ? `<div class="legend">${o.series.map(s => `<span><i class="sw" style="background:${s.color}"></i>${esc(s.label)}</span>`).join('')}</div>` : '');
    this.box = host.firstElementChild;
    this.cv = this.box.firstElementChild;
    this.tip = this.box.children[1];
    this.ts = []; this.ys = o.series.map(() => []);
    this.hx = null;
    this.cv.addEventListener('mousemove', e => { const r = this.cv.getBoundingClientRect(); this.hx = e.clientX - r.left; this.draw(); });
    this.cv.addEventListener('mouseleave', () => { this.hx = null; this.tip.style.display = 'none'; this.draw(); });
    const grip = this.box.children[2];
    grip.addEventListener('pointerdown', e => {
      e.preventDefault();
      grip.setPointerCapture(e.pointerId);
      const y0 = e.clientY, h0 = this.box.offsetHeight;
      const mv = ev => { this.box.style.height = clamp(h0 + ev.clientY - y0, 70, 620) + 'px'; this.draw(); };
      const up = () => { grip.removeEventListener('pointermove', mv); grip.removeEventListener('pointerup', up); localStorage.setItem('fs.ch.' + o.id, this.box.offsetHeight); };
      grip.addEventListener('pointermove', mv);
      grip.addEventListener('pointerup', up);
    });
  }
  set(ts, ys) { this.ts = ts; this.ys = ys; this.draw(); }
  draw() {
    const c = this.cv, w = c.clientWidth, h = c.clientHeight, r = window.devicePixelRatio || 1, o = this.o;
    if (!w || !h) return;
    if (c.width !== Math.round(w * r) || c.height !== Math.round(h * r)) { c.width = Math.round(w * r); c.height = Math.round(h * r); }
    const g = c.getContext('2d');
    g.setTransform(r, 0, 0, r, 0, 0);
    g.clearRect(0, 0, w, h);
    const n = this.ts.length, L = 38, T = 8, B = 16, pw = w - L - 6, ph = h - T - B;
    let max = o.max || Math.max(1, ...this.ys.flat());
    if (!o.max) { const p = 10 ** Math.floor(Math.log10(max)); max = Math.ceil(max / p) * p; }
    g.font = '10px Bahnschrift, "Segoe UI", sans-serif';
    g.textBaseline = 'middle';
    for (let i = 0; i <= 2; i++) {                       // recessive grid: 0, half, max
      const y = T + ph - ph * i / 2;
      g.strokeStyle = i ? '#1a2438' : '#2a3650'; g.lineWidth = 1;
      g.beginPath(); g.moveTo(L, Math.round(y) + .5); g.lineTo(L + pw, Math.round(y) + .5); g.stroke();
      g.fillStyle = '#7a879d'; g.textAlign = 'right';
      g.fillText(o.fmt(max * i / 2), L - 5, y);
    }
    if (n < 2) return;
    const t0 = this.ts[0], t1 = this.ts[n - 1], X = t => L + (t - t0) / Math.max(1, t1 - t0) * pw, Y = v => T + ph - clamp(v / max, 0, 1) * ph;
    if (o.band) {                                        // shade the stretches above a threshold (e.g. CPU spikes)
      const ys = this.ys[o.band.series || 0];
      g.fillStyle = o.band.color;
      for (let i = 0; i < n; i++) if (ys[i] >= o.band.from) { const x0 = X(this.ts[Math.max(0, i - 1)]), x1 = X(this.ts[i]); g.fillRect(x0, T, Math.max(1, x1 - x0), ph); }
    }
    o.series.forEach((s, k) => {
      const ys = this.ys[k];
      if (!ys || !ys.length) return;
      g.beginPath();
      for (let i = 0; i < n; i++) { const x = X(this.ts[i]), y = Y(ys[i] || 0); if (i) g.lineTo(x, y); else g.moveTo(x, y); }
      g.strokeStyle = s.color; g.lineWidth = 2; g.lineJoin = 'round'; g.stroke();
      if (o.series.length === 1 || s.fill) {
        g.lineTo(X(t1), T + ph); g.lineTo(X(t0), T + ph); g.closePath();
        const gr = g.createLinearGradient(0, T, 0, T + ph);
        gr.addColorStop(0, s.color + '44'); gr.addColorStop(1, s.color + '00');
        g.fillStyle = gr; g.fill();
      }
    });
    g.fillStyle = '#7a879d'; g.textAlign = 'left'; g.fillText(o.tfmt(t0), L, h - 7);
    g.textAlign = 'right'; g.fillText(o.right || 'now', L + pw, h - 7);
    if (this.hx == null) return;
    const tx = t0 + clamp((this.hx - L) / pw, 0, 1) * (t1 - t0);
    let i = 0, best = Infinity;
    for (let j = 0; j < n; j++) { const d = Math.abs(this.ts[j] - tx); if (d < best) { best = d; i = j; } }
    const x = X(this.ts[i]);
    g.strokeStyle = 'rgba(234,240,250,.35)'; g.lineWidth = 1;
    g.beginPath(); g.moveTo(Math.round(x) + .5, T); g.lineTo(Math.round(x) + .5, T + ph); g.stroke();
    o.series.forEach((s, k) => {
      const v = (this.ys[k] || [])[i];
      if (v == null) return;
      g.beginPath(); g.arc(x, Y(v), 4, 0, 7); g.fillStyle = s.color; g.fill(); g.lineWidth = 2; g.strokeStyle = '#0d1422'; g.stroke();
    });
    this.tip.innerHTML = `<b>${esc(o.tfmt(this.ts[i]))}</b>` + o.series.map((s, k) => `<div><i class="sw" style="background:${s.color}"></i>${esc(s.label)} <b>${esc(o.fmt((this.ys[k] || [])[i] || 0, true))}</b></div>`).join('')
      + (o.extra ? o.extra(i) : '');
    this.tip.style.display = 'block';
    const tw = this.tip.offsetWidth;
    this.tip.style.left = (x + 12 + tw > w ? x - tw - 12 : x + 12) + 'px';
  }
}

// ------------------------------------------------------------------ fix buttons (every change goes through here)
const LOOK_OPS = new Set(['scan_file', 'vt_lookup', 'open', 'ui']);  // investigate / show - they don't change Windows
const FIXES = new Map();
const needsAdmin = f => S.hello && S.hello.fixops && S.hello.fixops[f.op] === true;
/* key: anything stable for the thing the buttons belong to. aid: the alert to clear when the fix works. */
function fixBtns(key, fixes, aid, max = 4) {
  if (!fixes || !fixes.length) return '';
  FIXES.set(key, { fixes, aid });
  return `<div class="fixes">${fixes.slice(0, max).map((f, i) => {
    const cls = LOOK_OPS.has(f.op) ? 'look' : f.op === 'allow' ? 'allow' : f.risk === 'careful' ? 'careful' : 'go';
    const lock = needsAdmin(f) && !isAdmin();
    return `<button class="btn fixb ${cls}${lock ? ' locked' : ''}" data-fk="${esc(key)}" data-fi="${i}" data-tip="${esc((f.why || f.label) + (lock ? '\nNeeds admin: ' + ADMIN_HOW + '.' : ''))}">${esc(f.label)}</button>`;
  }).join('')}</div>`;
}
document.addEventListener('click', e => {
  const b = e.target.closest('[data-fk]');
  if (!b) return;
  const r = FIXES.get(b.dataset.fk), f = r && r.fixes[+b.dataset.fi];
  if (f) runFix(f, r.aid);
});
function fixFacts(f) {
  return [
    f.risk === 'careful' ? pill('warn', 'CAREFUL') : pill('good', 'SAFE'),
    LOOK_OPS.has(f.op) || f.op === 'allow' ? pill('info', 'CHANGES NOTHING IN WINDOWS') : f.undo ? pill('info', '&#8630; ONE-CLICK UNDO') : pill('serious', 'ONE-WAY'),
    f.restart ? pill('warn', 'NEEDS A RESTART') : '',
    needsAdmin(f) ? (isAdmin() ? pill('good', 'ADMIN &#10003;') : pill('crit', 'NEEDS ADMIN')) : '',
  ].join(' ');
}
async function runFix(f, aid, quiet) {
  if (f.op === 'ui') { go(f.args.tab, f.args); return { ok: true }; }
  const btn = document.activeElement;  // the button you clicked - the confirm box takes focus next
  if (!quiet) {
    const extra = f.op === 'vt_lookup' ? '<p class="hint">Only the file\'s SHA-256 fingerprint goes to VirusTotal, in your browser. The file never leaves this PC.</p>'
      : f.op === 'kill' ? `<p class="hint">${esc(S.hello.safety[meta(f.args.pid).safe] || '')}</p>`
      : f.op === 'kill_many' && f.names ? `<div class="km-list">${f.names.map(n => `<span>${esc(n)}</span>`).join('')}</div>` : '';
    const ok = await confirmBox(esc(f.label), `<p>${esc(f.why || 'Full Sight makes this one change and writes it to CHANGES, where you can undo it.')}</p><div class="facts">${fixFacts(f)}</div>${extra}`,
      LOOK_OPS.has(f.op) ? 'GO' : 'DO IT', f.risk === 'careful' ? 'danger' : 'go');
    if (!ok) return null;
  }
  const res = await act({ action: 'fix', op: f.op, args: f.args, aid, label: f.label }, quiet, btn);
  if (res && res.ok && res.restart) toast('This one finishes after a restart.', true, 7000);
  if (res && res.ok) document.dispatchEvent(new CustomEvent('fs:fixed', { detail: { f, res } }));  // tabs mark the thing as handled
  return res;
}
async function snooze(aid, title) {
  const h = await modal({ title: 'Snooze this alert?', html: `<p><b>${esc(title)}</b></p><p>It stops counting towards the threat level for a while. The problem itself stays - SECURITY lists what you snoozed.</p>`,
    buttons: [{ label: 'CANCEL', value: null }, { label: '1 HOUR', value: 1 }, { label: '1 DAY', value: 24, cls: 'go' }, { label: '1 WEEK', value: 168 }, { label: '30 DAYS', value: 720 }] });
  if (h) return act({ action: 'snooze', aid, hours: h });
}

// ------------------------------------------------------------------ LOWER THREAT: one level at a time, you confirm each step
const safeFix = a => (a.fixes || []).find(f => !LOOK_OPS.has(f.op) && f.op !== 'allow' && f.risk !== 'careful' && (isAdmin() || !needsAdmin(f)));
function threatPlan(alerts) {
  const sc = score(alerts), lv = level(sc);
  if (!lv) return { lv, sc, steps: [], look: [] };
  const target = LVMAX[lv - 1];
  const c = alerts.map(a => ({ a, f: safeFix(a), w: SEVW[a.sev] || 0 }));
  const fixes = c.filter(x => x.f).sort((x, y) => y.w - x.w);
  const snz = c.filter(x => !x.f && x.a.sev !== 'high').sort((x, y) => y.w - x.w);
  const steps = [];
  let left = sc;
  for (const x of [...fixes, ...snz]) { if (left <= target) break; steps.push(x); left -= x.w; }
  for (let i = steps.length - 1; i >= 0; i--) if (!steps[i].f && left + steps[i].w <= target) { left += steps[i].w; steps.splice(i, 1); }  // drop snoozes we don't need
  const look = left > target ? c.filter(x => !x.f && x.a.sev === 'high') : [];
  return { lv, sc, target, left, steps, look, short: left > target };
}
async function lowerThreat() {
  const box = () => $('#modal .modal-box');
  const body = p => {
    if (!p.lv) return `<div class="allclear">&#10003; Threat is CALM - nothing left to lower.</div>`;
    const rows = p.steps.map((x, i) => `<label class="lt-step" data-i="${i}"><input type="checkbox"${p.short ? '' : ' checked'}><span class="lt-ic">${x.f ? '&#128295;' : '&#128164;'}</span>
      <span class="lt-m"><b>${esc(x.a.title)}</b> ${pill(SEVP[x.a.sev][0], SEVP[x.a.sev][1])}<br><span class="${x.f ? 'lt-fix' : 'lt-snz'}">${x.f ? 'FIX: ' + esc(x.f.label) : 'SNOOZE 1 DAY - no safe fix exists, it just stops counting'}</span>
      ${x.f ? `<span class="facts">${fixFacts(x.f)}</span>` : ''}</span><span class="lt-st"></span></label>`).join('');
    const look = p.look.map(x => `<div class="lt-look"><b>${esc(x.a.title)}</b><div class="hint">${esc(x.a.fix || x.a.detail)}</div>${fixBtns('lt:' + x.a.id, x.a.fixes, x.a.id)}</div>`).join('');
    return `<p>${LV[p.lv][0]} &rarr; <b style="color:${LV[p.lv - 1][1]}">${LV[p.lv - 1][0]}</b>: score ${p.sc} must drop to ${p.target} or less.
      ${p.short ? `<b>A high alert below needs you first</b> - ${p.steps.length ? 'these steps alone do not drop the level, so they start unticked:' : 'Full Sight has no safe fix for it.'}`
        : p.steps.length ? (p.steps.length > 1 ? `These ${p.steps.length} steps do it` : 'This one step does it') + " - untick anything you'd rather keep:" : ''}</p>
      <div class="lt-list">${rows || ''}</div>${look ? `<h4 class="lt-h">NEEDS YOUR EYES (high alerts Full Sight won't snooze for you)</h4>${look}` : ''}<div class="lt-res"></div>`;
  };
  let p = threatPlan(S.t ? S.t.alerts : []);
  const buttons = [
    { label: 'CLOSE', value: null },
    { label: 'DO IT', cls: 'go', keep: true, onClick: async b => {
      const go_ = b.querySelector('.row .btn.go');
      if (go_.dataset.next) { p = threatPlan(S.t.alerts); b.querySelector('.mb').innerHTML = body(p); go_.textContent = 'DO IT'; delete go_.dataset.next; go_.disabled = !p.steps.length; return; }
      go_.disabled = true;
      const before = p.lv;
      for (const el of b.querySelectorAll('.lt-step')) {
        const x = p.steps[+el.dataset.i], st = el.querySelector('.lt-st');
        if (!el.querySelector('input').checked) { st.textContent = 'skipped'; continue; }
        st.innerHTML = '<span class="spin"></span>';
        const r = x.f ? await runFix(x.f, x.a.id, true) : await act({ action: 'snooze', aid: x.a.id, hours: 24 }, true);
        st.innerHTML = r && r.ok ? '<span class="ok">&#10003;</span>' : `<span class="bad" data-tip="${esc(r ? r.msg : '')}">&#10007; ${esc((r && r.msg || 'failed').slice(0, 60))}</span>`;
      }
      await sleep(2200);                               // let the next tick land
      const now = level(score(S.t.alerts)), res = b.querySelector('.lt-res');
      res.innerHTML = now < before ? `<div class="allclear">&#9660; Threat is now <b>${LV[now][0]}</b>.${now ? ' Want the next step?' : ' All clear.'}</div>`
        : `<div class="hint">Threat is still ${LV[now][0]} - some steps didn't take, or new alerts arrived. Hover a &#10007; to see why.</div>`;
      if (now) { go_.textContent = `NEXT STEP: ${LV[now][0]} → ${LV[now - 1][0]}`; go_.dataset.next = '1'; go_.disabled = false; }
    } },
  ];
  await modal({ title: 'LOWER THREAT - one step at a time', html: body(p), wide: true, buttons,
    onShow: b => { if (!p.steps.length) b.querySelector('.row .btn.go').disabled = true; } });
}

// ------------------------------------------------------------------ tabs
const TABS = {};
function tab(id, def) { TABS[id] = Object.assign({ id, ready: false }, def); }
function go(id, opt) {
  if (!TABS[id]) id = 'hq';
  const d = TABS[id], prev = TABS[S.tab];
  if (prev && prev !== d && prev.ready && prev.hide) prev.hide();
  S.tab = id;
  localStorage.setItem('fs.tab', id);
  $$('#tabs > button[data-tab]').forEach(b => b.classList.toggle('on', b.dataset.tab === id));
  $$('#views > .view').forEach(v => v.classList.toggle('on', v.id === 'v-' + id));
  const el = $('#v-' + id);
  if (!d.ready) { el.innerHTML = d.html || ''; d.el = el; d.ready = true; if (d.init) d.init(el); }
  if (d.show) d.show(opt || {});
  if (S.t && d.render) d.render(S.t);
  if (S.slow && d.slow) d.slow(S.slow);
  $('#views').scrollTop = 0;
}

// ------------------------------------------------------------------ HUD + ticker + badges
function threatNotice(lv, list) {
  const now = new Map(list.map(a => [a.id, a]));
  if (S.lv == null || Date.now() < (S.graceUntil || 0)) { S.lv = lv; S.aids = now; return; }
  const added = list.filter(a => !S.aids.has(a.id)).sort((x, y) => (SEVW[y.sev] || 0) - (SEVW[x.sev] || 0));
  const cleared = [...S.aids.values()].filter(a => !now.has(a.id));
  const why = arr => arr.slice(0, 2).map(a => `${a.title} (${a.sev})`).join(' · ') + (arr.length > 2 ? ` · +${arr.length - 2} more` : '');
  let msg = '', dir = 'up';
  if (lv > S.lv) msg = `${LV[S.lv][0]} → ${LV[lv][0]} because: ${why(added) || 'alerts got worse'}`;
  else if (lv < S.lv) { dir = 'down'; msg = `${LV[S.lv][0]} → ${LV[lv][0]}, cleared: ${why(cleared) || 'alerts expired'}`; }
  else if (added.some(a => a.sev !== 'low')) msg = `New ${added[0].sev} alert: ${added[0].title} (threat stays ${LV[lv][0]})`;
  S.lv = lv; S.aids = now;
  if (!msg) return;
  notice(msg, dir);
  S.events.push({ t: Date.now() / 1000, k: dir === 'down' ? 'resolved' : 'alert', s: dir === 'down' ? 'info' : (added[0] ? added[0].sev : 'low'), m: 'Threat ' + msg });
  S.feedDirty = true;
}
function hud(t) {
  const s = t.sys, H = S.hist, gb = 2 ** 30;
  const bar = (id, pct, col) => { const e = $(id); e.style.width = clamp(pct, 0, 100) + '%'; e.style.background = col; };
  $('#hv-cpu').innerHTML = `${Math.round(s.cpu)}<small>%</small>`;
  bar('#b-cpu', s.cpu, heat(s.cpu));
  $('#hv-ram').innerHTML = `${(s.mem[1] / gb).toFixed(1)}<small>/ ${Math.round(s.mem[0] / gb)} GB</small>`;
  bar('#b-ram', s.mem[3], heat(s.mem[3]));
  const net = H.rx.map((v, i) => v + (H.tx[i] || 0)), disk = H.dr.map((v, i) => v + (H.dw[i] || 0));
  $('#hv-net').innerHTML = `${fmtR(s.net[0])}<small>&uarr; ${fmtR(s.net[1])}</small>`;
  bar('#b-net', (s.net[0] + s.net[1]) / Math.max(1, ...net) * 100, '#3987e5');
  $('#hv-disk').innerHTML = fmtR(s.disk[0] + s.disk[1]);
  bar('#b-disk', (s.disk[0] + s.disk[1]) / Math.max(1, ...disk) * 100, '#9085e9');
  $('#c-proc').textContent = s.nproc;
  $('#c-conn').textContent = t.conns.filter(c => c[5] === 'ESTABLISHED' && c[7] !== 'lo').length;
  $('#c-port').textContent = new Set(t.listen.filter(l => l[4] !== 'local').map(l => l[1] + l[3])).size;
  const k = -120;
  spark('s-cpu', H.cpu.slice(k), 100, '#38d6f5'); spark('s-ram', H.ram.slice(k), 100, '#9b8cff'); spark('s-net', net.slice(k), 0, '#3987e5'); spark('s-disk', disk.slice(k), 0, '#9085e9');
  const hp = clamp(Math.round(100 - s.cpu * 0.6 - Math.max(0, s.mem[3] - 50) * 0.8), 0, 100);
  $('#hp-v').textContent = hp;
  const hb = $('#hp-b');
  hb.style.width = hp + '%';
  hb.style.background = hp > 60 ? 'linear-gradient(90deg,#0ca30c,#5fd35f)' : hp > 30 ? 'linear-gradient(90deg,#c98500,#fab219)' : 'linear-gradient(90deg,#d03b3b,#ec835a)';
  const sc = score(t.alerts), lv = level(sc), n = t.alerts.length;
  const worst = t.alerts.some(x => x.sev === 'high') ? 'high' : t.alerts.some(x => x.sev === 'med') ? 'medium' : n ? 'low' : '';
  $('#threat').className = 'threat lv' + (lv + 1);
  $('#threat').title = `Threat ${lv + 1}/5 - ${n} alert${n === 1 ? '' : 's'}${worst ? ', worst: ' + worst : ''}${t.snz ? ` · ${t.snz} snoozed` : ''} · click for SECURITY`;
  $('#threat-v').innerHTML = `<span class="dot" style="background:${LV[lv][1]}"></span> ${LV[lv][0]} <small>${lv + 1}/5 · ${n} alert${n === 1 ? '' : 's'}</small>`;
  $('#lower').hidden = !lv;
  threatNotice(lv, t.alerts);
  $$('#modes button').forEach(b => b.classList.toggle('on', b.dataset.m === t.mode));
  const f = t.fort || {}, cf = $('#chip-fort');
  cf.className = 'chip-mini fort ' + (f.on ? 'on' : 'off');
  cf.innerHTML = f.on ? `&#9873; FORTRESS ON<br><small>${f.n} shut</small>` : 'FORTRESS OFF';
}
function badges(t) {
  const sec = $('#bd-sec'), n = t.alerts.length;
  const worst = t.alerts.reduce((a, x) => (SEVR[x.sev] || 0) > (SEVR[a] || 0) ? x.sev : a, 'low');
  sec.textContent = n; sec.className = 'badge' + (n ? ' show sev-' + worst : '');
  const open = new Set(t.listen.filter(l => l[5] === 'open').map(l => l[1] + l[3])).size, bp = $('#bd-ports');
  bp.textContent = open; bp.className = 'badge' + (open ? ' show sev-low' : '');
  bp.parentElement.title = open ? `${open} door${open > 1 ? 's' : ''} open to your network` : 'Every door is shut or whitelisted';
}
function ticker(t) {
  const r = t.radar || {}, k = t.pkt, s = t.sys;
  $('#tk').innerHTML = [
    isAdmin() ? '<span class="pill good">ADMIN</span> full sight' : '<span class="pill warn">LIMITED</span> for full sight, the packet radar and fixes, ' + ADMIN_HOW,
    `<span class="tk-go" data-go="net" data-tip="The packet radar is Full Sight's packet counter (admin only). It has no screen of its own: it feeds the AVIARY's real traffic, UDP included, HQ's INCOMING card and the inspector you get by clicking a pigeon. Click to open the AVIARY.">Packet radar: ${esc((r.status || 'off').toUpperCase())}${k ? ` &middot; ${Math.round(k.rate[0])} in / ${Math.round(k.rate[1])} out packets/s` : ''}${r.err ? ' &middot; ' + esc(r.err) : ''}</span>`,
    `${fmtN(s.nthr)} threads &middot; ${fmtN(s.nhnd)} handles`,
    `Full Sight itself: ${s.self ? s.self[0].toFixed(1) + '% CPU, ' + fmtB(s.self[1]) : '-'}`,
    t.snz ? `${t.snz} alert${t.snz > 1 ? 's' : ''} snoozed` : '',
    t.fort && t.fort.on ? `Fortress ON &middot; ${t.fort.n} door${t.fort.n === 1 ? '' : 's'} shut &middot; ${t.fort.wl} whitelisted` : 'Fortress off',
  ].filter(Boolean).map(x => `<span class="tk-item">${x}</span>`).join('');
  $('#tk-r').textContent = `tick ${t.tickms} ms · frame #${t.seq} · PC up ${upt(s.up)}`;
}
/* Full Sight's own weight in this window: ms per second spent drawing (every tick's render + the AVIARY's frames).
   AUTO: if that stays over budget for 30 s, animations drop to half speed (CALM) for the rest of the session - nothing else
   changes. BALANCE > FULL SIGHT'S FOOTPRINT shows the numbers and lets you pick AUTO / SMOOTH / CALM for good. */
const PERF_LIMIT = 150;  // ms of drawing per second = 15% of one core's main thread
const PERF = { busy: 0, t0: performance.now(), ms: 0, over: 0, calm: false, why: '', pin: localStorage.getItem('fs.calm') || 'auto' };
PERF.calm = PERF.pin === 'on';
const perfAdd = ms => { PERF.busy += ms; };
function perfTick() {
  const now = performance.now(), span = now - PERF.t0;
  if (span < 3000) return;
  const v = PERF.busy / span * 1000;
  PERF.busy = 0; PERF.t0 = now;
  if (document.hidden) { PERF.over = 0; return; }  // a hidden window draws nothing worth counting
  PERF.ms = PERF.ms ? PERF.ms + (v - PERF.ms) * 0.4 : v;
  if (PERF.pin !== 'auto' || PERF.calm) { PERF.over = 0; return; }
  if (PERF.ms <= PERF_LIMIT) { PERF.over = 0; return; }
  PERF.over = PERF.over || now;
  if (now - PERF.over < 30000) return;
  PERF.calm = true;
  PERF.why = `drawing was taking ${Math.round(PERF.ms)} ms of every second`;
  toast('Full Sight calmed its animations to half speed - drawing was busy on this PC. BALANCE > FOOTPRINT can change that.', true, 8000);
}
function setCalm(pin) {
  PERF.pin = pin; localStorage.setItem('fs.calm', pin);
  PERF.calm = pin === 'on'; PERF.why = pin === 'on' ? 'you picked CALM' : ''; PERF.over = 0;
}
function render(t) {
  const t0 = performance.now();
  hud(t);
  badges(t);
  if (S.n % 2 === 0) ticker(t);
  const d = TABS[S.tab];
  if (d && d.ready && d.render) d.render(t);
  perfAdd(performance.now() - t0);
  perfTick();
}

// ------------------------------------------------------------------ live stream
async function loadSlow(v) {
  S.slowv = v;
  try {
    S.slow = await api('/api/slow');
    const d = TABS[S.tab];
    if (d && d.ready && d.slow) d.slow(S.slow);
  } catch (e) { S.slowv = -1; }
}
function connect() {
  const es = new EventSource('/api/stream');
  let off = null;
  const online = () => { clearTimeout(off); off = null; $('#offline').classList.remove('show'); };
  es.addEventListener('hello', e => {
    const h = JSON.parse(e.data), H = h.hist;
    S.hello = h; S.meta = h.meta || {}; S.events = (h.events || []).slice(-400); S.feedDirty = true;
    S.lv = null; S.graceUntil = Date.now() + 20000;
    S.hist = { t: H.t.slice(), cpu: H.cpu.slice(), ram: H.ram.slice(), rx: H.rx.slice(), tx: H.tx.slice(), dr: H.dr.slice(), dw: H.dw.slice() };
    const x = h.host;
    $('#host-sub').textContent = `${x.hostname} · ${(x.cpu || 'CPU').replace(/\((R|TM)\)/g, '').replace(/\s+CPU\s+/, ' ')} · ${fmtB(x.ram)} RAM · ${x.os || 'Windows'} ${x.os_ver || ''}`;
    const ca = $('#chip-admin');
    ca.className = 'chip-mini ' + (x.admin ? 'admin' : 'limited');
    ca.textContent = x.admin ? 'ADMIN' : 'LIMITED';
    ca.title = x.admin ? 'Full Sight runs as admin: every check, the packet radar and fixes work.' : 'Not admin: some checks, the packet radar and most fixes are off. For all of them, ' + ADMIN_HOW + '.';
    online();
    if (!(TABS[S.tab] && TABS[S.tab].ready)) go(S.tab);
  });
  es.addEventListener('tick', e => {
    if (!S.hello) return;
    const t = JSON.parse(e.data), s = t.sys, H = S.hist;
    online();
    Object.assign(S.meta, t.meta);
    S.procs = t.procs; S.t = t;
    if (t.ev.length) { S.events.push(...t.ev); if (S.events.length > 400) S.events.splice(0, S.events.length - 400); S.feedDirty = true; }
    push(H.t, t.t); push(H.cpu, s.cpu); push(H.ram, s.mem[3]); push(H.rx, s.net[0]); push(H.tx, s.net[1]); push(H.dr, s.disk[0]); push(H.dw, s.disk[1]);
    for (const l of t.lat) push(S.latHist[l[0]] || (S.latHist[l[0]] = []), l[2] == null ? null : l[2], 120);
    if (++S.n % 30 === 0) { const live = new Set(t.procs.map(p => String(p[0]))); for (const k of Object.keys(S.meta)) if (!live.has(k)) delete S.meta[k]; }
    if (t.slowv !== S.slowv) loadSlow(t.slowv);
    if (!document.hidden) render(t);
    if (!S.splashed) { S.splashed = true; setTimeout(() => $('#splash').classList.add('gone'), Math.max(250, 1500 - performance.now())); }
  });
  es.onerror = () => {
    if (S.bye) return;  // Full Sight said goodbye: the stream ending is the point, not a fault
    if (!S.splashed) $('#splash-msg').textContent = 'engine not answering yet - if this stays, open Full Sight again from the Start menu';
    if (!off) off = setTimeout(() => { if (!S.bye) $('#offline').classList.add('show'); }, 4000);
  };
  // Full Sight is stopping (the power button, or STOP FULL SIGHT on the eye in the tray): stop listening, say so, and
  // close this window, rather than sitting on ENGINE OFFLINE waiting for an engine that is not coming back.
  es.addEventListener('bye', () => { es.close(); goodbye(); });
}

// ------------------------------------------------------------------ renderers shared by several tabs
function alertsHtml(list, max = 3) {
  const a = list.slice().sort((x, y) => (SEVR[y.sev] || 0) - (SEVR[x.sev] || 0) || y.since - x.since);
  if (!a.length) return '<div class="allclear">&#10003; All clear - no active alerts.</div>';
  return a.map(x => {
    const p = SEVP[x.sev] || SEVP.info;
    return `<div class="alert sev-${esc(x.sev)}"><div class="ai">${x.sev === 'low' ? '!' : '&#9888;'}</div>
      <div style="min-width:0"><div class="at">${esc(x.title)}</div><div class="ad">${esc(x.detail)}</div>${x.fix ? `<div class="af">${esc(x.fix)}</div>` : ''}${fixBtns('a:' + x.id, x.fixes, x.id, max)}</div>
      <div class="ar"><span class="pill ${p[0]}">${p[1]}</span><span class="am">${ago(x.since)} ago</span><button class="link snz" data-snz="${esc(x.id)}" data-tip="Stop it counting towards the threat level for a while">SNOOZE</button></div></div>`;
  }).join('');
}
const alertSig = list => list.map(a => a.id + ':' + (a.fixes || []).length).join('|') + '#' + Math.floor(Date.now() / 15000);
document.addEventListener('click', e => {
  const b = e.target.closest('[data-snz]');
  if (!b) return;
  const a = S.t && S.t.alerts.find(x => x.id === b.dataset.snz);
  snooze(b.dataset.snz, a ? a.title : b.dataset.snz);
});
const EVI = { spawn: '+', exit: '&times;', conn: '&rarr;', inbound: '&larr;', listen: '&#9673;', unlisten: '&#9675;', alert: '&#9888;', resolved: '&#10003;',
  ping: '&#9678;', kill: '&#9760;', prio: '&#8597;', info: 'i', svc: '&#9881;', fix: '&#128295;', undo: '&#8630;', fortress: '&#9873;', snooze: '&#128164;', respawn: '&#8635;', guard: '&#9878;' };
/* a priority change you made gets UNDO while that program still runs at the level you set */
function feedUndo(e) {
  if (e.k !== 'prio' || !e.was || !e.lv || e.was === e.lv) return '';
  const p = prioOf(e.p), m = S.meta[e.p];
  if (!p || p[0] !== e.lv || !m || Math.abs(m.ct - e.ct) > 1) return '';
  return ` <button class="link ev-undo" data-prio-undo="${e.p}" data-level="${esc(e.was)}" data-tip="Set it back to ${esc(PRIO_LABEL[e.was] || e.was).toLowerCase()} priority">UNDO</button>`;
}
const feedHtml = (evs, n = 60) => evs.slice(-n).reverse().map(e => `<div class="ev s-${esc(e.s)}"><span class="tm">${clock(e.t)}</span><span class="ic">${EVI[e.k] || '&middot;'}</span><span class="m">${esc(e.m)}${feedUndo(e)}</span></div>`).join('');
document.addEventListener('click', e => {
  const b = e.target.closest('[data-prio-undo]');
  if (!b) return;
  e.stopPropagation();
  const pid = +b.dataset.prioUndo;
  act({ action: 'priority', pid, ct: meta(pid).ct, level: b.dataset.level }, false, b).then(j => { if (j.ok) S.feedDirty = true; });
});
/* who is coming IN right now: live inbound sessions + bytes arriving at open doors (packet radar, admin only) */
function incoming(t) {
  const doors = new Map(t.listen.filter(l => l[4] !== 'local').map(l => [l[1] + l[3], l]));
  const sessions = t.conns.filter(c => c[6] === 'in' && c[5] === 'ESTABLISHED' && c[7] !== 'lo');
  const hot = (t.pkt && t.pkt.ports || []).filter(p => p[2] > 0 && doors.has(p[0] + p[1]));
  return { sessions, hot, bytes: hot.reduce((a, p) => a + p[2], 0), radar: !!t.pkt };
}
/* processes grouped by program (each Service Host is its own job) */
function procGroups() {
  const g = {};
  for (const p of S.procs) {
    if (p[0] === 0) continue;
    const m = meta(p[0], p[2]), k = isHost(p) ? 'svc:' + p[0] : p[2].toLowerCase();
    const x = g[k] || (g[k] = { name: p[2], fn: m.fn || p[2], cat: m.cat, safe: m.safe, d: m.d, cpu: 0, ram: 0, n: 0, top: p });
    x.cpu += p[3]; x.ram += p[4]; x.n++;
    if (p[3] > x.top[3]) x.top = p;
  }
  return Object.values(g).sort((a, b) => b.cpu - a.cpu || b.ram - a.ram);
}

// ------------------------------------------------------------------ process actions shared by tabs
function endProc(pid) {
  const m = meta(pid);
  return runFix({ op: 'kill', label: `End ${m.fn || m.name} (PID ${pid})`, why: 'Closes this one process. Save your work in it first.', risk: 'careful', undo: false, args: { pid, ct: m.ct } });
}
const slowProc = pid => act({ action: 'priority', pid, ct: meta(pid).ct, level: 'below' });
/* Priorities you changed: [level, was] while that program runs ("was" = where it started). */
const PRIO_LABEL = { idle: 'LOW', below: 'BELOW NORMAL', normal: 'NORMAL', above: 'ABOVE NORMAL' };
const PRIO_RANK = { idle: 0, below: 1, normal: 2, above: 3 };
const prioOf = pid => (S.t && S.t.prio && S.t.prio[pid]) || null;
const prioTag = pid => { const p = prioOf(pid); return p ? (PRIO_RANK[p[0]] < PRIO_RANK[p[1]] ? 'SLOWED' : 'RAISED') : ''; };
/* back to where it started, usually NORMAL */
const restoreProc = pid => { const p = prioOf(pid); return act({ action: 'priority', pid, ct: meta(pid).ct, level: p ? p[1] : 'normal' }); };

/* The browser showing this dashboard: ending it would close Full Sight's own window, so bulk picks leave it alone. */
function dashHosts() {
  const port = location.port || '80', names = new Set();
  for (const c of (S.t && S.t.conns) || []) if (c[7] === 'lo' && String(c[4]) === port) { const n = meta(c[0]).name; if (n) names.add(n.toLowerCase()); }
  return names;
}

// ------------------------------------------------------------------ the top bar: every number is a way in
function thisPc() {
  const x = (S.hello && S.hello.host) || {}, s = S.t && S.t.sys;
  const row = (k, v) => v ? `<span class="k">${k}</span><span class="v">${esc(String(v))}</span>` : '';
  const gpus = (x.gpus || []).map(g => g.name + (g.vram ? ` (${fmtB(g.vram)})` : '')).join(', ');
  const inst = x.installed ? new Date(x.installed * 1000).toLocaleDateString() : '';
  drawer(`<div class="dr-head"><div class="dr-icon" style="background:#1d6f8a"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="12" rx="1.5"/><path d="M8 20h8M12 16v4"/></svg></div>
      <div class="dr-title"><h3>THIS PC</h3><div>${esc(x.hostname || '')}</div></div></div>
    <div class="dr-body">
      <div class="dr-sec"><h4>HARDWARE</h4><div class="kv">${row('CPU', (x.cpu || '').replace(/\((R|TM)\)/g, ''))}${row('CORES', x.ncores ? `${x.ncores} cores, ${x.ncpu} threads` : '')}${row('RAM', x.ram ? fmtB(x.ram) : '')}
        ${row('GRAPHICS', gpus)}${row('MAKER', [x.maker, x.model].filter(Boolean).join(' '))}${row('BOARD', x.board)}${row('BIOS', x.bios)}</div></div>
      <div class="dr-sec"><h4>WINDOWS</h4><div class="kv">${row('EDITION', x.os)}${row('VERSION', [x.os_ver, x.build ? 'build ' + x.build : ''].filter(Boolean).join(', '))}${row('INSTALLED', inst)}${row('RUNNING FOR', s ? upt(s.up) : '')}</div></div>
      <div class="dr-sec"><h4>NETWORK</h4><div class="kv">${row('THIS PC', x.ip)}${row('ROUTER', x.gateway)}</div></div>
      <div class="dr-sec"><h4>FULL SIGHT</h4><div class="kv">${row('VERSION', S.hello && S.hello.version)}${row('MODE', x.admin ? 'Admin: every check, the packet radar and fixes' : 'Limited: for full sight, ' + ADMIN_HOW)}${row('ENGINE PID', x.pid)}</div></div>
      <div class="dr-acts"><button class="btn go" data-go-pc="bal">OLD-PC DOCTOR &rsaquo;</button><button class="btn" data-go-pc="procs">PROCESSES &rsaquo;</button><button class="btn" data-go-pc="sec">SECURITY &rsaquo;</button></div>
      <div class="dr-hint">Everything here is read on this PC. Nothing is sent anywhere.</div>
    </div>`, 'pc');
  $('#drawer').onclick = e => {
    if (e.target.closest('.dr-x')) return drawerClose();
    const b = e.target.closest('[data-go-pc]');
    if (b) { drawerClose(); go(b.dataset.goPc); }
  };
}
function hudLinks() {
  const goTo = el => { const g = el.dataset.go; if (!g) return; const [id, sort] = g.split(':'); go(id, sort ? { sort } : {}); };
  $('#hud').addEventListener('click', e => {
    if (e.target.closest('button, #modes')) return;  // LOWER, the modes and the power button keep their own jobs
    const g = e.target.closest('[data-go]');
    if (g) return goTo(g);
    if (e.target.closest('.brand')) thisPc();
  });
  $('#hud').addEventListener('keydown', e => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    const g = e.target.closest('[data-go]');
    if (g) { e.preventDefault(); goTo(g); } else if (e.target.closest('.brand')) { e.preventDefault(); thisPc(); }
  });
  $('#tk').addEventListener('click', e => { const g = e.target.closest('[data-go]'); if (g) goTo(g); });
}

// ------------------------------------------------------------------ goodbye
/* The engine has stopped, on purpose. Say so, then close the window: a window opened as an app window (or by the
   launcher) may close itself. If the browser refuses - an ordinary tab that has been somewhere else first - the box
   stays and says what to do, without pointing anybody at a file. */
function goodbye() {
  if (S.bye) return;
  S.bye = true;
  $('#offline').classList.remove('show');
  $('#bye').classList.add('show');
  setTimeout(() => window.close(), 900);
}

// ------------------------------------------------------------------ wiring + start
const FS = window.FS = {
  start() {
    // A tab script that didn't load (the page opened while the engine was restarting) would leave that tab dead - reload, a few times at most.
    const missing = $$('#tabs > button[data-tab]').map(b => b.dataset.tab).filter(id => !TABS[id]);
    if (missing.length) {
      const n = +sessionStorage.getItem('fs.reloads') || 0;
      if (n < 3) { sessionStorage.setItem('fs.reloads', n + 1); $('#splash-msg').textContent = 'engine still waking up - reloading…'; return setTimeout(() => location.reload(), 1500 + n * 1500); }
      console.warn('Full Sight: these tabs failed to load:', missing.join(', '));
    } else sessionStorage.removeItem('fs.reloads');
    $('#tabs').addEventListener('click', e => { const b = e.target.closest('button[data-tab]'); if (b) go(b.dataset.tab); });
    $('#chip-fort').onclick = () => go('ports');
    $('#modes').onclick = e => { const m = e.target.closest('button')?.dataset.m; if (m) act({ action: 'mode', mode: m }); };
    $('#power').onclick = async () => {
      if (!await confirmBox('Stop Full Sight?', '<p>Full Sight stops watching this PC, its eye leaves the tray and this window closes. To start it again, open <b>Full Sight</b> from the Start menu.</p>', 'STOP', 'danger')) return;
      const r = await act({ action: 'shutdown' }, true);
      if (r && r.ok) goodbye(); else toast(r && r.msg || 'Full Sight did not stop.', false);
    };
    $('#lower').onclick = lowerThreat;
    hudLinks();
    $('#drawer').addEventListener('click', e => { if (e.target.closest('.dr-x')) drawerClose(); });
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape' && S.drawer && !modalClose) return drawerClose();
      if (e.ctrlKey || e.altKey || e.metaKey || /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName) || modalClose) return;
      const keys = ['hq', 'procs', 'net', 'ports', 'sec', 'svc', 'clean', 'rec', 'bal'];
      if (/^[1-9]$/.test(e.key)) go(keys[+e.key - 1]);
      else if (e.key === '0') go('safe');
      else if (e.key === '/') { const q = $('#v-' + S.tab + ' input[type=search]'); if (q) { e.preventDefault(); q.focus(); } }
    });
    document.addEventListener('visibilitychange', () => { if (!document.hidden && S.t) render(S.t); });
    connect();
  },
};

// Version badge: ask the engine which version is running (an older engine answers too, so you can tell them apart).
fetch('/api/health').then(r => r.json()).then(h => {
  if (!h || !h.version) return;
  for (const id of ['fs-ver', 'fs-ver-splash']) { const e = document.getElementById(id); if (e) e.textContent = 'v' + h.version; }
}).catch(() => {});
