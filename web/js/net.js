/* FULL SIGHT - AVIARY: your network as a little city of windows.
   THIS PC is a tower: one floor per program, one window per port it is using, and your open doors on the ground floor.
   Every place your programs talk to is a building with a window per port. Pigeons carry your data window to window along
   fixed flight lanes: out (cool) and back (warm). Lit window = open, dashed = knocking, dim = closing, shutters = just closed.
   Click a pigeon, a window, a floor or a building to inspect it - with the packet radar on (admin) you see every packet
   header live (never the contents). Prefer plain dots? Flip PIGEONS / PACKETS. Animates only while this tab is on screen;
   buildings are drawn once per update into a cached layer, so each frame only moves the birds. */
'use strict';
(() => {
  const N = { birds: [], raf: 0, last: 0, mode: localStorage.getItem('fs.aviary') || 'pigeons', hover: null, sel: null, pingAt: {}, w: 0, h: 0,
    M: null, L: null, W: new Map(), hits: [], dirty: true, blink: false, acc: new Map(), owner: new Map(), udp: new Map(), prev: new Map(), gone: new Map(),
    focusLanes: null, layer: null };
  const SC = { net: '#3987e5', lan: '#38d6f5', vpn: '#5fd35f' };
  const OUT = '#9cc7ff', IN = '#ffcf8a';
  const FONT = 'Bahnschrift, "Segoe UI", sans-serif';
  const WW = 38, WH = 19, WG = 4;                                   // window size + gap
  const RANK = { open: 3, knock: 2, closing: 1, closed: 0 };
  const STW = { open: 'open', knock: 'knocking (opening)', closing: 'closing', closed: 'closed', door: 'open door, nobody inside', visit: 'visitor inside', blk: 'shut by Fortress' };
  const ENC = new Set([22, 443, 465, 853, 993, 995, 3389, 5223, 5228, 8443]);
  const FLG = [[2, 'SYN'], [16, 'ACK'], [8, 'PSH'], [1, 'FIN'], [4, 'RST']];
  const group = h => { if (!h || /^[\d.]+$|:/.test(h)) return h; const p = h.split('.'); if (p.length <= 2) return h; return (p[p.length - 2].length <= 3 ? p.slice(-3) : p.slice(-2)).join('.'); };
  const rate = b => b > 0 ? clamp(0.12 + Math.log10(1 + b / 1024) * 0.3, 0.12, 2) : 0;
  const trunc = (s, n) => s.length > n ? s.slice(0, n - 1) + '…' : s;
  const kb = x => x < 1024 ? Math.round(x) + 'B' : x < 1048576 ? (x / 1024).toFixed(x < 10240 ? 1 : 0) + 'K' : (x / 1048576).toFixed(1) + 'M';
  const svc = p => { const x = S.hello && S.hello.ports[String(p)]; return x ? x[0] : ''; };
  const uniq = a => [...new Set(a)];
  const prog = f => { const m = meta(f.pid); return m.fn || m.name || 'PID ' + f.pid; };
  const placeOf = f => group(f.host) || f.rip;
  const tcpState = s => s === 'ESTABLISHED' ? 'open' : s === 'SYN_SENT' || s === 'SYN_RECV' ? 'knock' : 'closing';
  const udpDir = (lport, rport) => rport < 1024 || svc(rport) ? 'out' : lport < 1024 || svc(lport) ? 'in' : 'out';
  const glyph = st => `<span class="wglyph w-${st}"></span>`;
  const stPill = f => f.st === 'open' ? pill('good', f.proto === 'U' ? 'ACTIVE' : 'OPEN') : f.st === 'knock' ? pill('warn', 'KNOCKING') : f.st === 'closed' ? pill('', 'CLOSED') : pill('', f.proto === 'U' ? 'QUIET' : 'CLOSING');

  tab('net', {
    html: `<div class="grid">
      <section class="panel span12"><div class="ph"><h2>AVIARY</h2><span class="ph-sub" id="av-sub"></span><div class="ph-r">
          <span class="av-key">${glyph('open')}open ${glyph('knock')}knocking ${glyph('closing')}closing ${glyph('closed')}closed
            <i style="background:${OUT}"></i>you send <i style="background:${IN}"></i>you receive</span>
          <div class="seg" id="av-mode"><button data-m="pigeons">PIGEONS</button><button data-m="packets">PACKETS</button></div></div></div>
        <div class="aviary" id="av-wrap"><canvas id="av"></canvas><div class="ch-grip" title="Drag to resize"></div></div>
        <div class="hint" id="av-hint" style="margin-top:6px"></div></section>
      <section class="panel span8"><div class="ph"><h2>CONVERSATIONS</h2><span class="ph-sub" id="av-csub"></span><button class="link" id="av-clear" hidden>SHOW ALL</button></div>
        <div class="tablewrap" id="av-cwrap" style="max-height:420px"><table class="tbl"><thead><tr><th>PROGRAM</th><th>DIR</th><th>PLACE</th><th>WINDOW</th><th>STATE</th><th>DATA</th><th>IP</th></tr></thead><tbody id="av-conns"></tbody></table></div></section>
      <div class="col span4">
        <section class="panel"><div class="ph"><h2>TRAFFIC</h2><span class="ph-sub" id="av-tsub"></span></div><div id="av-traffic"></div></section>
        <section class="panel"><div class="ph"><h2>PING</h2><span class="ph-sub">milliseconds, lower is better</span></div><div id="av-ping"></div></section>
        <section class="panel"><div class="ph"><h2>TOP PLACES</h2><span class="ph-sub">by data moved</span></div><div class="ranks" id="av-top"></div></section>
        <section class="panel"><div class="ph"><h2>ADAPTERS</h2></div><div class="nics" id="av-nics"></div></section>
      </div></div>`,
    init() {
      N.cv = $('#av');
      N.layer = document.createElement('canvas');
      const saved = +localStorage.getItem('fs.ch.aviary');
      if (saved) $('#av-wrap').style.height = saved + 'px';
      $('#av-mode').onclick = e => { const b = e.target.closest('button'); if (!b) return; N.mode = b.dataset.m; localStorage.setItem('fs.aviary', N.mode); modeBtns(); };
      modeBtns();
      N.cv.addEventListener('mousemove', hover);
      N.cv.addEventListener('mouseleave', () => { if (N.hover) { N.hover = null; N.dirty = true; } N.cv.style.cursor = 'default'; TT.classList.remove('show'); });
      N.cv.addEventListener('click', e => { const h = pickAt(e); if (h) { TT.classList.remove('show'); inspect({ kind: h.kind, key: h.key, keys: h.keys, label: h.label }); } });
      $('#av-clear').onclick = () => { N.sel = null; N.dirty = true; table(); };
      $('#av-conns').addEventListener('click', e => { const tr = e.target.closest('[data-fk]'); if (tr) inspect({ kind: 'flow', key: tr.dataset.fk }); });
      grip($('#av-wrap'));
      N.traffic = new TimeChart($('#av-traffic'), { id: 'av-traffic', h: 120, fmt: v => fmtR(v), series: [{ label: 'Download', color: '#3987e5' }, { label: 'Upload', color: '#d55181' }] });
      N.ping = new TimeChart($('#av-ping'), { id: 'av-ping', h: 110, fmt: v => Math.round(v) + ' ms', series: [{ label: 'Router', color: '#38d6f5' }, { label: 'Cloudflare', color: '#9b8cff' }, { label: 'Google', color: '#c98500' }] });
    },
    show() { start(); },
    hide() { stop(); },
    render(t) {
      model(t);
      if (!hovered($('#av-cwrap'))) table();
      side(t);
    },
  });
  function modeBtns() { $$('#av-mode button').forEach(b => b.classList.toggle('on', b.dataset.m === N.mode)); }
  function grip(box) {
    const g = box.querySelector('.ch-grip');
    g.addEventListener('pointerdown', e => {
      e.preventDefault(); g.setPointerCapture(e.pointerId);
      const y0 = e.clientY, h0 = box.offsetHeight;
      const mv = ev => { box.style.height = clamp(h0 + ev.clientY - y0, 300, 1000) + 'px'; };
      const up = () => { g.removeEventListener('pointermove', mv); g.removeEventListener('pointerup', up); localStorage.setItem('fs.ch.aviary', box.offsetHeight); };
      g.addEventListener('pointermove', mv); g.addEventListener('pointerup', up);
    });
  }

  // ---------------------------------------------------------------- the model: conversations -> floors, places, windows, doors
  function model(t) {
    const radar = !!t.pkt, flows = new Map(), live = new Set(), now = Date.now() / 1000;
    for (const c of t.conns) {                                       // TCP, every state, so windows can show knocking / closing
      if (c[7] === 'lo') continue;
      const ok = c[2] + '|' + c[3] + '|' + c[4];
      live.add(ok);
      let pid = c[0];
      if (pid) N.owner.set(ok, pid); else if (!(pid = N.owner.get(ok))) continue;   // a closing leftover we never saw open
      flows.set('T|' + ok, { key: 'T|' + ok, proto: 'T', pid, lport: c[2], rip: c[3], rport: c[4], st: tcpState(c[5]), raw: c[5], dir: c[6], scope: c[7], host: c[8], rx: 0, tx: 0 });
    }
    if (N.owner.size > 3000) for (const k of N.owner.keys()) if (!live.has(k)) N.owner.delete(k);
    if (radar) {
      for (const r of t.pkt.flows || []) {                         // real bytes per conversation + the UDP ones (games, calls, QUIC)
        if (r[8] === 'lo') continue;
        const key = r[0] + '|' + r[1] + '|' + r[2] + '|' + r[3];
        let f = flows.get(key);
        if (!f) {
          if (r[0] !== 'U' || !r[6]) continue;
          f = { key, proto: 'U', pid: r[6], lport: r[1], rip: r[2], rport: r[3], st: 'open', raw: 'UDP', dir: udpDir(r[1], r[3]), scope: r[8], host: r[7], rx: 0, tx: 0 };
          flows.set(key, f);
          N.udp.set(key, { f, last: now });
        }
        f.rx += r[4]; f.tx += r[5];
      }
      for (const [k, u] of N.udp) {                                  // UDP has no "closed" - keep it a while after it goes quiet
        if (now - u.last > 25) { N.udp.delete(k); continue; }
        if (!flows.has(k)) flows.set(k, Object.assign({}, u.f, { rx: 0, tx: 0, st: now - u.last < 8 ? 'open' : 'closing' }));
      }
    } else {
      const open = [...flows.values()].filter(f => f.st === 'open');
      for (const f of open) { f.rx = t.sys.net[0] / open.length; f.tx = t.sys.net[1] / open.length; f.est = true; }
    }
    // the ground floor: doors open to your network (the listening ports PORTS shows as the tower)
    const doors = new Map(), W = new Map();
    for (const l of t.listen) {
      if (l[4] === 'local' || l[5] === 'local' || l[5] === 'eph') continue;
      const k = 'D|' + l[1] + l[3];
      if (!doors.has(k)) doors.set(k, { key: k, side: 'door', port: l[3], proto: l[1], pid: l[0], ds: l[5], st: l[5] === 'blk' ? 'blk' : 'door', flows: [], rx: 0, tx: 0, n: 0 });
    }
    if (radar) for (const p of t.pkt.ports || []) { const d = doors.get('D|' + p[0] + p[1]); if (d && p[2] > 0) { d.rx += p[2]; d.tx += p[3]; if (d.st === 'door') d.st = 'visit'; } }
    const floors = new Map(), places = new Map();
    const win = (map, key, side, port, proto, dir) => { let w = map.get(key); if (!w) map.set(key, w = { key, side, port, proto, dir, st: 'closed', flows: [], rx: 0, tx: 0, n: 0 }); return w; };
    const add = (w, f) => { w.flows.push(f); w.rx += f.rx; w.tx += f.tx; if (f.st === 'open') w.n++; if (RANK[f.st] > RANK[w.st]) w.st = f.st; };
    for (const f of flows.values()) {
      const m = meta(f.pid), fk = 'F:' + (m.fn || m.name || 'PID ' + f.pid);
      let fl = floors.get(fk);
      if (!fl) floors.set(fk, fl = { key: fk, name: fk.slice(2), color: cat(m.cat).color, pids: new Set(), flows: [], wins: new Map(), rx: 0, tx: 0, n: 0 });
      fl.pids.add(f.pid); fl.flows.push(f); fl.rx += f.rx; fl.tx += f.tx; if (f.st === 'open') fl.n++;
      f.floor = fk;
      const door = f.dir === 'in' && doors.get('D|' + f.proto + f.lport);
      if (door) { door.flows.push(f); door.rx += f.rx; door.tx += f.tx; if (f.st === 'open') { door.n++; if (door.st !== 'blk') door.st = 'visit'; } f.pcw = door.key; }
      else { const sp = f.dir === 'in' ? f.lport : f.rport, w = win(fl.wins, fk + '|' + f.proto + sp + f.dir, 'pc', sp, f.proto, f.dir); add(w, f); f.pcw = w.key; }
      const pk = 'P:' + placeOf(f);
      let p = places.get(pk);
      if (!p) places.set(pk, p = { key: pk, name: pk.slice(2), scope: f.scope, ips: new Set(), flows: [], wins: new Map(), rx: 0, tx: 0, n: 0, inb: 0 });
      p.ips.add(f.rip); p.flows.push(f); p.rx += f.rx; p.tx += f.tx; if (f.st === 'open') p.n++;
      f.place = pk;
      if (f.dir === 'in') { p.inb++; f.pw = pk + '|visitor'; }
      else { const w = win(p.wins, pk + '|' + f.proto + f.rport, 'place', f.rport, f.proto, 'out'); add(w, f); f.pw = w.key; }
    }
    // windows that just closed keep their shutters down for a minute
    const cur = new Map();
    for (const o of [...floors.values(), ...places.values()]) for (const w of o.wins.values()) cur.set(w.key, { parent: o.key, side: w.side, port: w.port, proto: w.proto, dir: w.dir });
    for (const [k, d] of N.prev) if (!cur.has(k) && !N.gone.has(k)) N.gone.set(k, Object.assign({ t: now }, d));
    for (const [k, g] of N.gone) {
      if (now - g.t > 60 || cur.has(k)) { N.gone.delete(k); continue; }
      const o = (g.parent[0] === 'F' ? floors : places).get(g.parent);
      if (o) o.wins.set(k, { key: k, side: g.side, port: g.port, proto: g.proto, dir: g.dir, st: 'closed', flows: [], rx: 0, tx: 0, n: 0, closedAt: g.t });
    }
    N.prev = cur;
    const busy = o => o.rx + o.tx + o.n * 64;
    const fls = order([...floors.values()], 'F', busy), pls = order([...places.values()], 'P', busy);
    const live1 = w => w.st === 'open' || w.st === 'knock' ? 0 : 1;   // windows sit in port order (open ones first) - they never shuffle
    for (const o of [...fls, ...pls]) { o.wl = [...o.wins.values()].sort((a, b) => live1(a) - live1(b) || a.port - b.port || (a.proto < b.proto ? -1 : 1)); for (const w of o.wl) W.set(w.key, Object.assign(w, { owner: o.key })); }
    const dl = [...doors.values()].sort((a, b) => (b.st === 'visit') - (a.st === 'visit') || a.port - b.port);
    for (const d of dl) W.set(d.key, d);
    N.M = { flows, floors: fls, places: pls, doors: dl, radar };
    N.W = W;
    N.blink = !N.blink; N.dirty = true;
    const open = [...flows.values()].filter(f => f.st === 'open'), inb = open.filter(f => f.dir === 'in').length;
    $('#av-sub').innerHTML = `${pls.length} place${pls.length === 1 ? '' : 's'} &middot; ${open.length} conversation${open.length === 1 ? '' : 's'}${inb ? ` &middot; <span class="dir-in">${inb} coming in</span>` : ''} &middot; ${fmtR(t.sys.net[0])} in, ${fmtR(t.sys.net[1])} out`;
    $('#av-hint').innerHTML = (radar ? 'Packet radar ON: real bytes per conversation, UDP (games, calls) included' : 'Packet radar off (needs admin): traffic is shared out by connection count and UDP conversations (games, calls) are hidden')
      + ' &middot; hover anything to light up its lanes &middot; click a pigeon, window, floor or building to inspect it';
  }

  /* Busiest first, but calmly: traffic is smoothed over ~5 updates, a floor needs a clear lead to overtake the one above,
     and nothing moves while the mouse is on the aviary - so what you aim at stays where it is. */
  function order(list, kind, busy) {
    const E = N.ema || (N.ema = new Map()), prev = (N.order || (N.order = {}))[kind] || [];
    for (const o of list) { const e = E.get(o.key); E.set(o.key, e == null ? busy(o) : e * .8 + busy(o) * .2); }
    const live = new Map(list.map(o => [o.key, o])), had = new Set(prev);
    const out = prev.filter(k => live.has(k)).map(k => live.get(k)).concat(list.filter(o => !had.has(o.key)).sort((a, b) => E.get(b.key) - E.get(a.key)));
    if (!N.hover) for (let pass = 0; pass < out.length; pass++) {
      let moved = false;
      for (let i = 1; i < out.length; i++) if (E.get(out[i].key) > E.get(out[i - 1].key) * 1.35 + 600) { [out[i - 1], out[i]] = [out[i], out[i - 1]]; moved = true; }
      if (!moved) break;
    }
    N.order[kind] = out.map(o => o.key);
    if (E.size > 600) for (const k of E.keys()) if (!live.has(k) && !N.order.F.includes(k) && !(N.order.P || []).includes(k)) E.delete(k);
    return out;
  }

  // which conversations a selection / hover covers
  function selFlows(s) {
    const M = N.M;
    if (!M || !s) return [];
    const all = [...M.flows.values()];
    switch (s.kind) {
      case 'flow': return all.filter(f => f.key === s.key);
      case 'lane': return all.filter(f => f.pcw + '>' + f.pw === s.key);
      case 'pc': case 'door': return all.filter(f => f.pcw === s.key);
      case 'pwin': return all.filter(f => f.pw === s.key);
      case 'floor': return all.filter(f => s.keys ? s.keys.includes(f.floor) : f.floor === s.key);
      case 'place': return all.filter(f => s.keys ? s.keys.includes(f.place) : f.place === s.key);
    }
    return [];
  }

  // ---------------------------------------------------------------- layout: where every floor, building, window and lane goes
  function layout() {
    const M = N.M, w = N.w, h = N.h, L = { anchors: new Map(), lanes: new Map() };
    N.L = L;
    const top = 44, bot = h - 10;
    const T = L.tower = { x: 14, y: top, w: clamp(Math.round(w * 0.34), 262, 470), h: bot - top, lw: 136, floors: [] };
    T.cols = Math.max(1, Math.floor((T.w - T.lw - 12) / (WW + WG)));
    const P = L.places = { w: clamp(Math.round(w * 0.28), 232, 420), list: [] };
    P.x = w - 14 - P.w; P.cols = Math.max(1, Math.floor((P.w - 16) / (WW + WG)));
    if (!M) return L;
    const dCols = Math.max(1, Math.floor((T.w - 104) / (WW + WG))), dRows = M.doors.length ? Math.min(2, Math.ceil(M.doors.length / dCols)) : 0;
    T.door = { cols: dCols, rows: dRows, h: dRows ? 12 + dRows * (WH + WG) + 2 : 0, wins: [] };
    T.door.y = bot - T.door.h;
    const rowsOf = (n, cols) => Math.min(2, Math.ceil(n / cols));
    let y = top + 32;
    const avail = T.door.y - 4;
    for (let i = 0; i < M.floors.length; i++) {
      const o = M.floors[i], fh = Math.max(38, 10 + rowsOf(o.wl.length, T.cols) * (WH + WG)), rest = M.floors.length - i - 1;
      if (T.floors.length && y + fh + (rest ? 30 : 0) > avail) { T.more = { y, h: Math.max(24, Math.min(30, avail - y)), list: M.floors.slice(i) }; break; }
      T.floors.push({ o, y, h: fh, wins: [] }); y += fh;
    }
    const place = (list, cols, x0, y0, right, owner, slots) => {
      const n = list.length, over = n > slots, out = [];
      for (let i = 0; i < n; i++) {
        const s = over ? Math.min(i, slots - 1) : i, x = x0 + (s % cols) * (WW + WG), wy = y0 + Math.floor(s / cols) * (WH + WG);
        L.anchors.set(list[i].key, { x: x + WW / 2, y: wy + WH / 2 });
        if (!over || i < slots - 1) out.push({ wd: list[i], x, y: wy });
        else if (i === slots - 1) out.push({ wd: { key: owner + '|more', more: n - slots + 1, st: 'open', port: 0, flows: [] }, x, y: wy, more: true });
      }
      return out;
    };
    for (const F of T.floors) F.wins = place(F.o.wl, T.cols, T.x + T.lw, F.y + 7, true, F.o.key, rowsOf(F.o.wl.length, T.cols) * T.cols);
    if (T.more) for (const o of T.more.list) for (const wd of o.wl) L.anchors.set(wd.key, { x: T.x + T.w - 10, y: T.more.y + T.more.h / 2 });
    if (dRows) T.door.wins = place(M.doors, dCols, T.x + 96, T.door.y + 8, true, 'D', dRows * dCols);
    let py = top;
    for (let i = 0; i < M.places.length; i++) {
      const o = M.places[i], ph = 26 + (o.wl.length ? rowsOf(o.wl.length, P.cols) * (WH + WG) : 0) + 2, rest = M.places.length - i - 1;
      if (P.list.length && py + ph + (rest ? 30 : 0) > bot) { P.more = { y: py, h: Math.max(24, Math.min(28, bot - py)), list: M.places.slice(i) }; break; }
      const Pl = { o, y: py, h: ph, wins: [] };
      Pl.wins = place(o.wl, P.cols, P.x + 8, py + 24, false, o.key, rowsOf(o.wl.length, P.cols) * P.cols);
      L.anchors.set(o.key + '|visitor', { x: P.x + 3, y: py + 12 });
      P.list.push(Pl); py += ph + 6;
    }
    if (P.more) for (const o of P.more.list) { L.anchors.set(o.key + '|visitor', { x: P.x + 3, y: P.more.y + P.more.h / 2 }); for (const wd of o.wl) L.anchors.set(wd.key, { x: P.x + 12, y: P.more.y + P.more.h / 2 }); }
    for (const f of M.flows.values()) {
      const A = L.anchors.get(f.pcw), B = L.anchors.get(f.pw);
      if (!A || !B) continue;
      const k = f.pcw + '>' + f.pw;
      let ln = L.lanes.get(k);
      if (!ln) { const mx = (A.x + B.x) / 2; L.lanes.set(k, ln = { key: k, A, B, c1: { x: mx, y: A.y }, c2: { x: mx, y: B.y }, tx: 0, rx: 0, open: 0, inb: 0, scope: f.scope, flows: [] }); }
      ln.tx += f.tx; ln.rx += f.rx; ln.flows.push(f.key);
      if (f.st === 'open') ln.open++;
      if (f.dir === 'in') ln.inb++;
    }
    return L;
  }

  // ---------------------------------------------------------------- painting the cached layer
  function rr(g, x, y, w, h, r) { g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath(); }
  function text(g, s, x, y, font, col, align) { g.font = font; g.fillStyle = col; g.textAlign = align || 'left'; g.fillText(s, x, y); }
  function paint() {
    N.dirty = false;
    const c = N.layer, r = window.devicePixelRatio || 1, w = N.w, h = N.h;
    if (c.width !== N.cv.width || c.height !== N.cv.height) { c.width = N.cv.width; c.height = N.cv.height; }
    const g = c.getContext('2d');
    g.setTransform(r, 0, 0, r, 0, 0); g.clearRect(0, 0, w, h); g.textBaseline = 'middle';
    const L = layout(), M = N.M, hits = N.hits = [];
    const sky = g.createLinearGradient(0, 0, 0, h);
    sky.addColorStop(0, 'rgba(56,120,245,.09)'); sky.addColorStop(1, 'rgba(5,8,15,0)');
    g.fillStyle = sky; g.fillRect(0, 0, w, h);
    // focus: what the mouse is on (or what's selected) lights up, everything else steps back
    const foc = N.hover || N.sel, F = foc ? new Set(selFlows(foc).map(f => f.key)) : null;
    const lit = o => !F || o.flows.some(f => F.has(f.key));
    N.focusLanes = F ? new Set([...L.lanes.values()].filter(l => l.flows.some(k => F.has(k))).map(l => l.key)) : null;
    pingStrip(g, L);
    // flight lanes (under the buildings)
    for (const ln of L.lanes.values()) {
      const on = N.focusLanes && N.focusLanes.has(ln.key), b = ln.tx + ln.rx;
      g.strokeStyle = SC[ln.scope] || SC.net;
      g.globalAlpha = N.focusLanes ? (on ? .85 : .07) : clamp(.14 + Math.log10(1 + b / 1024) * .08, .14, .45);
      g.lineWidth = (on ? 1.5 : 1) + Math.min(2.5, Math.log10(1 + b / 4096));
      g.beginPath(); g.moveTo(ln.A.x, ln.A.y); g.bezierCurveTo(ln.c1.x, ln.c1.y, ln.c2.x, ln.c2.y, ln.B.x, ln.B.y); g.stroke();
    }
    g.globalAlpha = 1;
    if (!M) return;
    // THIS PC: the tower
    const T = L.tower;
    rr(g, T.x, T.y, T.w, T.h, 8); g.fillStyle = '#0b1322'; g.fill(); g.strokeStyle = '#2b3a57'; g.lineWidth = 1; g.stroke();
    g.save(); rr(g, T.x, T.y, T.w, 30, 8); g.clip(); g.fillStyle = '#121d33'; g.fillRect(T.x, T.y, T.w, 30); g.restore();
    text(g, 'THIS PC', T.x + 12, T.y + 15, `700 11px ${FONT}`, '#38d6f5');
    text(g, trunc(S.hello ? S.hello.host.hostname : '', 22), T.x + 70, T.y + 15, `11px ${FONT}`, '#7a879d');
    const tot = M.floors.reduce((a, o) => [a[0] + o.rx, a[1] + o.tx], [0, 0]);
    text(g, `↓ ${kb(tot[0])}/s  ↑ ${kb(tot[1])}/s`, T.x + T.w - 10, T.y + 15, `600 11px ${FONT}`, '#aab5c9', 'right');
    hits.push({ kind: 'floor', key: 'F:*', keys: M.floors.map(o => o.key), label: 'Every program on this PC', x: T.x, y: T.y, w: T.w, h: 30 });
    for (const Fl of T.floors) {
      const o = Fl.o;
      g.globalAlpha = lit(o) ? 1 : .38;
      g.strokeStyle = '#1b2740'; g.beginPath(); g.moveTo(T.x + 1, Fl.y + .5); g.lineTo(T.x + T.w - 1, Fl.y + .5); g.stroke();
      g.fillStyle = o.color; g.fillRect(T.x + 1, Fl.y + 5, 3, Fl.h - 10);
      text(g, trunc(o.name, 19), T.x + 12, Fl.y + 13, `600 12px ${FONT}`, '#eaf0fa');
      text(g, `↓${kb(o.rx)} ↑${kb(o.tx)} · ${o.n} open`, T.x + 12, Fl.y + 28, `10.5px ${FONT}`, '#7a879d');
      hits.push({ kind: 'floor', key: o.key, label: o.name, x: T.x, y: Fl.y, w: T.w, h: Fl.h });
      for (const v of Fl.wins) { drawWin(g, v, F); hits.push(v.more ? { kind: 'floor', key: o.key, label: o.name, x: v.x, y: v.y, w: WW, h: WH } : { kind: 'pc', key: v.wd.key, x: v.x, y: v.y, w: WW, h: WH }); }
    }
    g.globalAlpha = 1;
    if (T.more) {
      const keys = T.more.list.map(o => o.key), n = T.more.list.reduce((a, o) => a + o.n, 0);
      g.globalAlpha = !F || T.more.list.some(lit) ? 1 : .38;
      g.strokeStyle = '#1b2740'; g.beginPath(); g.moveTo(T.x + 1, T.more.y + .5); g.lineTo(T.x + T.w - 1, T.more.y + .5); g.stroke();
      text(g, `+${T.more.list.length} more program${T.more.list.length === 1 ? '' : 's'} · ${n} open`, T.x + 12, T.more.y + T.more.h / 2, `11px ${FONT}`, '#7a879d');
      hits.push({ kind: 'floor', key: 'F:+more', keys, label: `${T.more.list.length} more programs`, x: T.x, y: T.more.y, w: T.w, h: T.more.h });
      g.globalAlpha = 1;
    }
    if (T.door.rows) {
      const D = T.door;
      g.fillStyle = '#0e1729'; g.fillRect(T.x + 1, D.y, T.w - 2, D.h - 1);
      g.strokeStyle = '#2b3a57'; g.beginPath(); g.moveTo(T.x + 1, D.y + .5); g.lineTo(T.x + T.w - 1, D.y + .5); g.stroke();
      text(g, 'DOORS', T.x + 12, D.y + 14, `700 10px ${FONT}`, '#aab5c9');
      text(g, 'open to your network', T.x + 12, D.y + 27, `9.5px ${FONT}`, '#5d6b85');
      for (const v of D.wins) { drawWin(g, v, F); hits.push(v.more ? { kind: 'floor', key: 'F:*', keys: M.floors.map(o => o.key), label: 'Every program on this PC', x: v.x, y: v.y, w: WW, h: WH } : { kind: 'door', key: v.wd.key, x: v.x, y: v.y, w: WW, h: WH }); }
    }
    // the places they talk to
    const P = L.places;
    if (P.list.length || P.more) text(g, 'WHERE THEY GO', P.x + 2, top0(L) - 12, `700 10px ${FONT}`, '#5d6b85');
    for (const Pl of P.list) {
      const o = Pl.o, on = F && lit(o);
      g.globalAlpha = lit(o) ? 1 : .38;
      rr(g, P.x, Pl.y, P.w, Pl.h, 7); g.fillStyle = '#0d1526'; g.fill(); g.strokeStyle = on ? 'rgba(234,240,250,.7)' : '#24324a'; g.lineWidth = 1; g.stroke();
      g.fillStyle = SC[o.scope] || SC.net; g.beginPath(); g.arc(P.x + 12, Pl.y + 12, 3.5, 0, 7); g.fill();
      text(g, trunc(o.name, Math.floor((P.w - 110) / 6.6)), P.x + 21, Pl.y + 12, `600 12px ${FONT}`, '#eaf0fa');
      const b = o.rx + o.tx;
      text(g, b > 0 ? `↓${kb(o.rx)} ↑${kb(o.tx)}` : `${o.n} open`, P.x + P.w - 9, Pl.y + 12, `10.5px ${FONT}`, o.inb ? IN : '#7a879d', 'right');
      if (o.inb) { g.fillStyle = IN; g.beginPath(); g.arc(P.x + 3, Pl.y + 12, 3, 0, 7); g.fill(); }
      hits.push({ kind: 'place', key: o.key, label: o.name, x: P.x, y: Pl.y, w: P.w, h: Pl.h });
      for (const v of Pl.wins) { drawWin(g, v, F); hits.push(v.more ? { kind: 'place', key: o.key, label: o.name, x: v.x, y: v.y, w: WW, h: WH } : { kind: 'pwin', key: v.wd.key, x: v.x, y: v.y, w: WW, h: WH }); }
    }
    g.globalAlpha = 1;
    if (P.more) {
      const keys = P.more.list.map(o => o.key);
      rr(g, P.x, P.more.y, P.w, P.more.h, 7); g.fillStyle = '#0d1526'; g.fill(); g.strokeStyle = '#24324a'; g.stroke();
      text(g, `+${P.more.list.length} more place${P.more.list.length === 1 ? '' : 's'}`, P.x + 12, P.more.y + P.more.h / 2, `11px ${FONT}`, '#7a879d');
      hits.push({ kind: 'place', key: 'P:+more', keys, label: `${P.more.list.length} more places`, x: P.x, y: P.more.y, w: P.w, h: P.more.h });
    }
    if (!M.flows.size) text(g, 'Quiet skies - nothing is connected right now.', (T.x + T.w + P.x) / 2, h / 2, `13px ${FONT}`, '#7a879d', 'center');
  }
  const top0 = L => L.tower.y + 4;
  function drawWin(g, v, F) {
    const wd = v.wd, st = wd.st, x = v.x, y = v.y, act = (wd.rx || 0) + (wd.tx || 0);
    const on = F && wd.flows && wd.flows.some(f => F.has(f.key));
    if (v.more) {
      g.fillStyle = 'rgba(122,135,157,.12)'; g.fillRect(x, y, WW, WH); g.strokeStyle = 'rgba(122,135,157,.5)'; g.lineWidth = 1; g.strokeRect(x + .5, y + .5, WW - 1, WH - 1);
      return text(g, '+' + wd.more, x + WW / 2, y + WH / 2 + .5, `600 10px ${FONT}`, '#aab5c9', 'center');
    }
    if (st === 'closed' || st === 'blk') {
      g.fillStyle = '#0a0f1a'; g.fillRect(x, y, WW, WH);
      g.strokeStyle = '#26324a'; g.lineWidth = 1;
      for (let i = 3; i < WH; i += 3) { g.beginPath(); g.moveTo(x + 1, y + i + .5); g.lineTo(x + WW - 1, y + i + .5); g.stroke(); }   // shutters
      g.strokeStyle = on ? '#eaf0fa' : '#33425f'; g.strokeRect(x + .5, y + .5, WW - 1, WH - 1);
    } else {
      const c = st === 'open' ? '56,214,245' : st === 'knock' ? '250,178,25' : st === 'visit' ? '255,207,138' : st === 'door' ? '93,107,133' : '122,135,157';
      const a = st === 'open' ? clamp(.14 + Math.log10(1 + act / 1024) * .13, .14, .62) : st === 'visit' ? .45 : st === 'door' ? .07 : .08;
      g.fillStyle = `rgba(${c},${a})`; g.fillRect(x, y, WW, WH);
      if (st === 'knock') { g.setLineDash([3, 2]); g.lineDashOffset = N.blink ? 0 : 2.5; }
      g.strokeStyle = on ? '#eaf0fa' : `rgba(${c},${st === 'closing' ? .45 : st === 'door' ? .6 : .95})`; g.lineWidth = on ? 1.5 : 1;
      g.strokeRect(x + .5, y + .5, WW - 1, WH - 1); g.setLineDash([]);
    }
    const label = String(wd.port);
    text(g, label, x + WW / 2, y + WH / 2 + .5, `600 ${label.length > 4 ? 9.5 : 10.5}px ${FONT}`, st === 'closed' || st === 'blk' ? '#5d6b85' : st === 'closing' || st === 'door' ? '#aab5c9' : '#eaf0fa', 'center');
    if (wd.proto === 'U') text(g, 'u', x + 3, y + 5, `600 7px ${FONT}`, '#7a879d');
    if (wd.dir === 'in' && wd.side === 'pc') { g.fillStyle = IN; g.fillRect(x + WW - 4, y + 2, 2, 2); }
  }
  function pingStrip(g, L) {
    const lat = S.t ? S.t.lat : [], x0 = Math.max(70, L.tower.x + L.tower.w * .5), x1 = Math.max(x0 + 1, N.w - 150), y = 20;   // above the buildings, full width
    L.ping = { y, xs: lat.map((l, i) => lat.length > 1 ? x0 + (x1 - x0) * i / (lat.length - 1) : (x0 + x1) / 2), from: { x: L.tower.x + L.tower.w - 18, y: L.tower.y + 15 } };
    g.setLineDash([3, 6]); g.strokeStyle = '#2a3650'; g.lineWidth = 1;
    g.beginPath(); g.moveTo(x0 - 40, y + .5); g.lineTo(x1 + 30, y + .5); g.stroke(); g.setLineDash([]);
    text(g, 'PING', x0 - 44, y, `700 9.5px ${FONT}`, '#5d6b85', 'right');
    lat.forEach((l, i) => {
      const x = L.ping.xs[i], bad = l[3] >= 50, slow = (l[4] || 0) > 150;
      g.fillStyle = bad ? '#d03b3b' : slow ? '#fab219' : '#38d6f5'; g.beginPath(); g.arc(x, y, 4, 0, 7); g.fill();
      text(g, `${l[0].toUpperCase()} ${l[2] == null ? '-' : Math.round(l[2]) + ' ms'}`, x + 9, y, `600 10px ${FONT}`, '#aab5c9');
    });
  }

  // ---------------------------------------------------------------- animation
  function start() { if (!N.raf) { N.last = 0; N.dirty = true; N.raf = requestAnimationFrame(frame); } }
  function stop() { cancelAnimationFrame(N.raf); N.raf = 0; }
  function frame(now) {
    N.raf = requestAnimationFrame(frame);
    if (document.hidden) return;
    const fps = (S.t && S.t.mode === 'eco' ? 15 : 30) / (PERF.calm ? 2 : 1);   // CALM: half speed
    if (now - N.last < 1000 / fps - 2) return;
    const t0 = performance.now();
    const dt = N.last ? Math.min(0.2, (now - N.last) / 1000) : 0;
    N.last = now;
    const c = N.cv, r = window.devicePixelRatio || 1, w = c.clientWidth, h = c.clientHeight;
    if (!w || !h) return;
    if (w !== N.w || h !== N.h || c.width !== Math.round(w * r) || c.height !== Math.round(h * r)) { N.w = w; N.h = h; c.width = Math.round(w * r); c.height = Math.round(h * r); N.dirty = true; }
    if (N.dirty) paint();
    const g = c.getContext('2d');
    g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, c.width, c.height); g.drawImage(N.layer, 0, 0);
    g.setTransform(r, 0, 0, r, 0, 0);
    spawn(dt, now);
    birds(g, dt);
    perfAdd(performance.now() - t0);
  }
  function spawn(dt, now) {
    const L = N.L;
    if (!L || !N.M) return;
    for (const ln of L.lanes.values()) {
      let a = N.acc.get(ln.key);
      if (!a) N.acc.set(ln.key, a = [Math.random(), Math.random()]);
      const beat = ln.open ? 0.07 : 0;                             // an open but quiet conversation still gets a visitor now and then
      a[0] += dt * Math.max(rate(ln.tx), beat);
      a[1] += dt * Math.max(rate(ln.rx), ln.inb ? beat : 0);
      while (a[0] >= 1 && N.birds.length < 110) { a[0] -= 1; N.birds.push(bird(ln, true)); }
      while (a[1] >= 1 && N.birds.length < 110) { a[1] -= 1; N.birds.push(bird(ln, false)); }
      a[0] = Math.min(a[0], 2); a[1] = Math.min(a[1], 2);
    }
    if (N.acc.size > 800) for (const k of N.acc.keys()) if (!L.lanes.has(k)) N.acc.delete(k);
    if (!S.t || !L.ping) return;
    S.t.lat.forEach((l, i) => {                                     // ping pigeons: out to the target and back
      if (now - (N.pingAt[l[0]] || 0) < 3200) return;
      N.pingAt[l[0]] = now + i * 400;
      const A = L.ping.from, B = { x: L.ping.xs[i], y: L.ping.y };
      N.birds.push({ P: [A, { x: A.x + (B.x - A.x) * .3, y: B.y - 6 }, { x: A.x + (B.x - A.x) * .7, y: B.y - 6 }, B], t: 0, dur: clamp(1.5 + (l[2] || 300) / 40, 1.6, 4.5),
        out: true, ping: true, lost: l[2] == null, back: true, off: 0 });
    });
  }
  function bird(ln, out) {
    const P = out ? [ln.A, ln.c1, ln.c2, ln.B] : [ln.B, ln.c2, ln.c1, ln.A], d = Math.hypot(ln.B.x - ln.A.x, ln.B.y - ln.A.y);
    return { lane: ln.key, P, out, t: 0, dur: 2.4 + d / 420 + Math.random() * .8, off: (Math.random() - .5) * 6, ph: Math.random() * 6 };
  }
  function birds(g, dt) {
    const keep = [];
    for (const b of N.birds) {
      b.t += dt;
      let k = b.t / b.dur;
      if (b.ping && b.back && k >= 1) { if (b.lost) continue; b.back = false; b.t = 0; b.P = b.P.slice().reverse(); b.out = false; k = 0; }
      if (k >= 1) continue;
      if (b.ping && b.lost && k > 0.55) continue;                   // a lost ping never arrives
      keep.push(b);
      const e = k < .5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2, u = 1 - e, [p0, p1, p2, p3] = b.P;
      const x = u * u * u * p0.x + 3 * u * u * e * p1.x + 3 * u * e * e * p2.x + e * e * e * p3.x;
      const y = u * u * u * p0.y + 3 * u * u * e * p1.y + 3 * u * e * e * p2.y + e * e * e * p3.y + b.off * Math.sin(Math.PI * e);
      b.x = x; b.y = y;
      const dir = p3.x >= p0.x ? 1 : -1, fade = Math.min(1, k * 8, (1 - k) * 8);
      g.globalAlpha = fade * (N.focusLanes && !b.ping && !N.focusLanes.has(b.lane) ? .25 : 1);
      if (N.mode === 'packets') { g.fillStyle = b.out ? OUT : IN; g.beginPath(); g.arc(x, y, b.ping ? 2.5 : 3, 0, 7); g.fill(); }
      else pigeon(g, x, y, dir, b.out ? OUT : IN, b.ph = (b.ph || 0) + dt * 8, b.ping ? 0.7 : 1, !b.ping);
      g.globalAlpha = 1;
    }
    N.birds = keep;
  }
  function pigeon(g, x, y, dir, col, ph, s, mail) {
    g.save(); g.translate(x, y); g.scale(dir * s, s);
    const flap = Math.sin(ph) * 0.9;
    g.fillStyle = '#c9d3e3';
    g.beginPath(); g.ellipse(0, 0, 7, 3.6, 0, 0, 7); g.fill();                    // body
    g.beginPath(); g.arc(6.5, -2.2, 2.6, 0, 7); g.fill();                        // head
    g.fillStyle = '#fab219'; g.beginPath(); g.moveTo(9, -2.4); g.lineTo(11.2, -1.6); g.lineTo(9, -1); g.fill();   // beak
    g.fillStyle = '#9aa6ba'; g.beginPath(); g.moveTo(-6, -1); g.lineTo(-11, -3.5); g.lineTo(-11, 2.5); g.closePath(); g.fill();  // tail
    g.strokeStyle = col; g.lineWidth = 2.2; g.lineCap = 'round';                // wing, tinted by direction
    g.beginPath(); g.moveTo(-1, -1.5); g.quadraticCurveTo(-3, -8 * flap - 2, -8, -10 * flap - 1); g.stroke();
    if (mail) { g.fillStyle = col; g.fillRect(-2.5, 3.2, 6, 4); g.strokeStyle = '#0d1422'; g.lineWidth = .8; g.beginPath(); g.moveTo(-2.5, 3.2); g.lineTo(.5, 5.4); g.lineTo(3.5, 3.2); g.stroke(); }
    g.restore();
  }

  // ---------------------------------------------------------------- hover + tooltip
  function pickAt(e) {
    const r = N.cv.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
    const inside = h => mx >= h.x && mx <= h.x + h.w && my >= h.y && my <= h.y + h.h;
    const win = N.hits.find(h => h.w === WW && h.h === WH && inside(h));       // a window beats a pigeon taking off from it
    if (win) return win;
    for (const b of N.birds) if (!b.ping && b.x != null && Math.abs(b.x - mx) < 10 && Math.abs(b.y - my) < 9) return { kind: 'lane', key: b.lane, bird: b };
    for (let i = N.hits.length - 1; i >= 0; i--) if (inside(N.hits[i])) return N.hits[i];
    return null;
  }
  function hover(e) {
    const h = pickAt(e), k = h ? h.kind + h.key : '';
    if (k !== (N.hover ? N.hover.kind + N.hover.key : '')) { N.hover = h; N.dirty = true; }
    N.cv.style.cursor = h ? 'pointer' : 'default';
    if (!h) return TT.classList.remove('show');
    TT.innerHTML = tip(h);
    TT.classList.add('show');
    TT.style.left = clamp(e.clientX + 14, 4, innerWidth - TT.offsetWidth - 6) + 'px';
    TT.style.top = (e.clientY + 16 + TT.offsetHeight > innerHeight ? e.clientY - TT.offsetHeight - 10 : e.clientY + 16) + 'px';
  }
  function tip(h) {
    const fl = selFlows(h), wd = N.W.get(h.key), open = fl.filter(f => f.st === 'open').length;
    const rx = fl.reduce((a, f) => a + f.rx, 0), tx = fl.reduce((a, f) => a + f.tx, 0), est = fl.some(f => f.est) ? ' <span class="muted">(estimate)</span>' : '';
    const progs = uniq(fl.map(prog)), places = uniq(fl.map(placeOf));
    let head, sub = '';
    if (h.kind === 'pc' || h.kind === 'pwin' || h.kind === 'door') {
      head = `${glyph(wd.st)}${h.kind === 'door' ? 'Door' : 'Window'} ${wd.port}${wd.proto === 'U' ? ' (UDP)' : ''}${svc(wd.port) ? ' - ' + esc(svc(wd.port)) : ''}`;
      sub = h.kind === 'door' ? `${esc(meta(wd.pid).fn || meta(wd.pid).name)} &middot; ${STW[wd.st]}${wd.st === 'visit' && !fl.length ? ' (data arriving)' : ''}`
        : h.kind === 'pc' ? `${esc(progs.join(', '))} &middot; ${STW[wd.st]}${wd.dir === 'in' ? ' &middot; visitors come in here' : places.length ? ' &middot; to ' + esc(trunc(places.join(', '), 60)) : ''}`
        : `${esc(wd.owner.slice(2))} &middot; ${STW[wd.st]}${progs.length ? ' &middot; from ' + esc(trunc(progs.join(', '), 60)) : ''}`;
      if (wd.st === 'closed' && wd.closedAt) sub += ` ${ago(wd.closedAt)} ago`;
    } else if (h.kind === 'lane') {
      head = `${h.bird ? 'Pigeon' : 'Lane'}: ${esc(trunc(progs.join(', '), 40))} &rarr; ${esc(trunc(places.join(', '), 40))}`;
      sub = h.bird ? (h.bird.out ? 'carrying data you send' : 'bringing data back to you') : '';
    } else {
      head = esc(h.label || h.key.slice(2));
      sub = h.kind === 'floor' ? `talking to ${places.length} place${places.length === 1 ? '' : 's'}` : `${uniq(fl.map(f => f.rip)).length} address${uniq(fl.map(f => f.rip)).length === 1 ? '' : 'es'} &middot; ${esc(trunc(progs.join(', '), 60))}`;
    }
    return `<div class="tt-h">${head}</div>${sub ? `<div class="tt-s">${sub}</div>` : ''}<div class="tt-g"><span>conversations</span><span>${open} open${fl.length > open ? ` &middot; ${fl.length - open} closing/closed` : ''}</span>
      <span>you send</span><span>${fmtR(tx)}${est}</span><span>you receive</span><span>${fmtR(rx)}${est}</span></div><div class="tt-s">click to inspect${N.M && N.M.radar ? ' every packet' : ''}</div>`;
  }

  // ---------------------------------------------------------------- the inspector (a wide drawer)
  const I = { sel: null, key: '', since: 0, rows: [], paused: false, timer: 0, armed: '', last: null, d: null };
  function inspect(sel) {
    clearTimeout(I.timer);
    Object.assign(I, { sel, key: 'fi:' + sel.kind + ':' + sel.key, since: 0, rows: [], paused: false, armed: '', last: null, d: null, seen: 0 });
    N.sel = sel; N.dirty = true;
    table();
    drawer(`<div class="dr-head"><div class="dr-icon fi-icon" id="fi-icon"></div><div class="dr-title"><h3 id="fi-title"></h3><div id="fi-subt"></div></div></div>
      <div class="dr-body"><div class="dr-what" id="fi-what"></div>
        <div class="dr-sec"><div class="dr-stats" id="fi-stats"></div></div>
        <div class="dr-sec"><h4>PACKETS <span class="muted" id="fi-pksub"></span><button class="link fi-pause" id="fi-pause" type="button">PAUSE</button></h4><div class="fi-strip" id="fi-strip"></div><div id="fi-pk"></div></div>
        <div class="dr-sec"><h4>WINDOWS</h4><div class="dr-list" id="fi-win"></div></div>
        <div class="dr-sec"><h4>CONVERSATIONS</h4><div class="dr-list" id="fi-conv"></div></div>
        <div class="dr-sec"><h4>THE OTHER END</h4><div class="kv" id="fi-who"></div></div>
        <div class="dr-acts" id="fi-acts"></div></div>`, I.key);
    $('#drawer').onclick = e => {
      if (e.target.closest('.dr-x')) return drawerClose();
      const pz = e.target.closest('#fi-pause');
      if (pz) { I.paused = !I.paused; pz.textContent = I.paused ? 'RESUME' : 'PAUSE'; return; }
      const c = e.target.closest('[data-fk]');
      if (c) return inspect({ kind: 'flow', key: c.dataset.fk });
      const p = e.target.closest('[data-pid]');
      if (p) return openProc(+p.dataset.pid);
      const gt = e.target.closest('[data-go]');
      if (gt) { drawerClose(); go(gt.dataset.go); }
    };
    refresh();
  }
  async function refresh() {
    clearTimeout(I.timer);
    if (S.drawer !== I.key) { if (N.sel === I.sel) { N.sel = null; N.dirty = true; table(); } return; }
    const live = selFlows(I.sel);
    if (live.length) I.last = live;
    const fl = live.length ? live : (I.last || []).map(f => Object.assign({}, f, { st: 'closed', rx: 0, tx: 0 }));
    const ips = uniq(fl.map(f => f.rip)).filter(ip => /^\d{1,3}(\.\d{1,3}){3}$/.test(ip)).sort().slice(0, 32).join(',');
    let d = null;
    if (ips) {
      if (ips !== I.armed && S.t && S.t.pkt) { I.armed = ips; await act({ action: 'pkt_watch', ips: ips.split(',') }, true); }
      try { d = await api('/api/flow?ips=' + encodeURIComponent(ips) + '&since=' + I.since); } catch (e) { /* next round */ }
    }
    if (S.drawer !== I.key) return;
    if (d && d.pkt) {
      I.since = d.pkt.seq; I.tot = d.pkt.tot; I.t0 = d.pkt.t0;
      if (d.pkt.rows.length) { I.rows.push(...d.pkt.rows); if (I.rows.length > 600) I.rows.splice(0, I.rows.length - 600); }
    }
    I.d = d;
    try { paintI(fl, d, live.length > 0); } catch (e) { console.error(e); }
    I.timer = setTimeout(refresh, 1000);
  }
  // does a packet belong to what's selected? (the radar watches whole addresses; other programs may share them)
  function rowMatch(r, fl, s) {
    if (r[3] === 1) return true;
    const k = (r[3] === 6 ? 'T' : 'U') + '|' + r[4] + '|' + r[5] + '|' + r[6];
    if (fl.some(f => f.key === k)) return true;
    if (s.kind === 'place') return true;
    if (s.kind === 'pwin') return fl.some(f => f.rport === r[6] && f.rip === r[5]);
    if (s.kind === 'floor') { const pids = new Set(fl.map(f => f.pid)); return pids.has(r[12]); }
    return false;
  }
  const svcPort = (lp, rp) => rp < 49152 && (rp < 1024 || svc(rp)) ? rp : lp < 49152 && (lp < 1024 || svc(lp)) ? lp : rp;
  function what(r) {
    const proto = r[3], fl = r[9], data = r[8], sp = svcPort(r[4], r[6]);
    if (proto === 1) return fl === 8 ? 'ping' : fl === 0 ? 'ping reply' : fl === 3 ? 'unreachable' : fl === 11 ? 'TTL ran out (traceroute)' : 'ICMP type ' + fl;
    if (proto === 17) {
      const k = sp === 53 ? 'DNS lookup' : sp === 443 ? 'QUIC (encrypted web)' : sp === 123 ? 'clock sync' : sp === 5353 ? 'mDNS' : sp === 1900 ? 'SSDP' : sp === 3478 || sp === 3479 || sp === 19302 ? 'call setup (STUN)'
        : sp === 3074 ? 'Xbox Live' : sp >= 27000 && sp <= 27100 ? 'Steam game' : sp === 41641 ? 'Tailscale' : sp === 51820 ? 'WireGuard' : sp === 9993 ? 'ZeroTier' : 'datagram';
      return data ? `${k} &middot; ${fmtB(data)}` : k + ' (empty)';
    }
    if (fl & 4) return '<b class="crit-t">slammed shut</b> (reset)';
    if ((fl & 0x12) === 0x02) return '<b class="warn-t">knock</b> - asks to open';
    if ((fl & 0x12) === 0x12) return 'door opens - says yes';
    if (fl & 1) return 'goodbye - closing';
    if (data) return `data &middot; ${fmtB(data)}${ENC.has(sp) ? ' <span class="muted">encrypted</span>' : ''}`;
    if (r[11] === 0) return '<b class="warn-t">full</b> - asks to wait';
    return '<span class="muted">ack - got it</span>';
  }
  const flags = r => r[3] === 6 ? FLG.filter(([b]) => r[9] & b).map(x => x[1]).join(' ') || '-' : r[3] === 17 ? 'UDP' : 'ICMP';
  const t3 = t => { const d = new Date(t * 1000); return d.toLocaleTimeString([], { hour12: false, minute: '2-digit', second: '2-digit' }) + '.' + String(d.getMilliseconds()).padStart(3, '0'); };
  function paintI(fl, d, live) {
    const s = I.sel, open = fl.filter(f => f.st === 'open'), rx = fl.reduce((a, f) => a + f.rx, 0), tx = fl.reduce((a, f) => a + f.tx, 0);
    const progs = uniq(fl.map(prog)), places = uniq(fl.map(placeOf)), ips = uniq(fl.map(f => f.rip));
    const ports = uniq(fl.map(f => f.dir === 'in' ? f.lport : f.rport)), wd = N.W.get(s.key);
    const est = fl.some(f => f.est) ? '~' : '';
    // header
    const port = wd ? wd.port : ports.length === 1 ? ports[0] : '';
    const st = wd ? wd.st : open.length ? 'open' : fl.some(f => f.st === 'knock') ? 'knock' : fl.length && live ? 'closing' : 'closed';
    $('#fi-icon').className = 'dr-icon fi-icon w-' + st;
    $('#fi-icon').innerHTML = port ? esc(port) : `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">${s.kind === 'floor'
      ? '<rect x="6" y="3" width="12" height="18" rx="1"/><path d="M9.5 7h1M13.5 7h1M9.5 11h1M13.5 11h1M9.5 15h1M13.5 15h1"/>'
      : s.kind === 'place' ? '<path d="M3 21h18M5 21V8l7-4 7 4v13"/><path d="M9 12h1M14 12h1M9 16h1M14 16h1"/>' : '<path d="M4 8h15l-4-4M20 16H5l4 4"/>'}</svg>`;
    const title = s.kind === 'flow' ? `${progs[0] || '?'} ⇄ ${places[0] || '?'}` : s.kind === 'lane' ? `${progs.join(', ')} → ${places.join(', ')}`
      : s.kind === 'pc' ? `Window ${port} · ${progs.join(', ')}` : s.kind === 'pwin' ? `Window ${port} at ${wd ? wd.owner.slice(2) : places[0] || '?'}`
      : s.kind === 'door' ? `Door ${port}${svc(port) ? ' - ' + svc(port) : ''}` : s.label || s.key.slice(2);
    $('#fi-title').textContent = title;
    const f0 = fl[0];
    $('#fi-subt').innerHTML = s.kind === 'flow' && f0 ? `${f0.proto === 'U' ? 'UDP' : 'TCP'} &middot; this PC :${f0.lport} ${f0.dir === 'in' ? '&larr;' : '&rarr;'} ${esc(f0.rip)}:${f0.rport}${svc(f0.dir === 'in' ? f0.lport : f0.rport) ? ' (' + esc(svc(f0.dir === 'in' ? f0.lport : f0.rport)) + ')' : ''}`
      : `${fl.length} conversation${fl.length === 1 ? '' : 's'} &middot; ${places.length} place${places.length === 1 ? '' : 's'} &middot; ${ips.length} address${ips.length === 1 ? '' : 'es'}`;
    // plain words
    const sv = uniq(ports.map(p => svc(p)).filter(Boolean)), enc = fl.some(f => ENC.has(f.dir === 'in' ? f.lport : f.rport) || (f.proto === 'U' && f.rport === 443));
    const udp = fl.length && fl.every(f => f.proto === 'U');
    const lean = rx > tx * 3 ? `Mostly receiving${udp ? ' (a game, call or live stream)' : ' (pages, video, downloads)'}.` : tx > rx * 3 ? `Mostly sending${udp ? ' (your voice, video or game moves)' : ' (uploads, backups)'}.`
      : rx + tx > 0 ? 'Data is flowing both ways.' : 'Quiet right now.';
    $('#fi-what').innerHTML = !fl.length ? (s.kind === 'door' && wd ? `Port ${wd.port} is ${STW[wd.st]}. ${esc(meta(wd.pid).fn || meta(wd.pid).name)} opened it. Nobody is connected through it right now.` : 'Nothing is using this right now.')
      : !live ? 'This conversation has ended - the window closed. Below is what it did while it was open.'
      : `<b>${esc(trunc(progs.join(', '), 80))}</b> ${fl.some(f => f.dir === 'in') && !fl.some(f => f.dir === 'out') ? 'is being visited by' : 'is talking to'} <b>${esc(trunc(places.join(', '), 80))}</b>
         through window${ports.length === 1 ? '' : 's'} ${esc(trunc(ports.join(', '), 40))}${sv.length ? ' (' + esc(sv.slice(0, 3).join(', ')) + ')' : ''}. ${open.length} open. ${lean}
         ${enc ? '<span class="muted">The data is encrypted - and Full Sight only ever reads packet headers, never contents.</span>' : ''}`;
    // stats
    const longest = d && d.conns ? Math.min(...d.conns.map(c => c.since || Infinity)) : Infinity;
    const shown = I.rows.filter(r => rowMatch(r, fl, s)), avg = shown.length ? shown.reduce((a, r) => a + r[7], 0) / shown.length : 0;
    $('#fi-stats').innerHTML = `<div><b>${est}${fmtR(rx)}</b><span>&darr; YOU RECEIVE</span></div><div><b>${est}${fmtR(tx)}</b><span>&uarr; YOU SEND</span></div>
      <div><b>${open.length}<span class="muted" style="font-size:12px;letter-spacing:0"> / ${fl.length}</span></b><span>OPEN / ALL</span></div>
      <div><b>${I.tot ? fmtN(I.tot[0] + I.tot[1]) : '-'}</b><span>PACKETS SEEN</span></div><div><b>${avg ? fmtB(avg) : '-'}</b><span>AVG PACKET</span></div>
      <div><b>${isFinite(longest) ? ago(longest) : '-'}</b><span>OPEN FOR</span></div>`;
    // packets
    const radar = d && d.pkt;
    $('#fi-pause').hidden = !radar;
    if (!radar) {
      $('#fi-pksub').textContent = '';
      $('#fi-strip').innerHTML = '';
      $('#fi-pk').innerHTML = `<div class="hint">${!d ? (ips ? 'Asking the engine...' : 'No addresses to watch.') : !d.admin ? 'Every packet, live, needs the packet radar - it needs admin. Start Full Sight with <b>FullSight.bat</b> and click Yes. Below is what Windows\' connection table shows.'
        : 'The packet radar isn\'t running' + (d.radar && d.radar.err ? ': ' + esc(d.radar.err) : '.')}</div>`;
    } else {
      $('#fi-pksub').innerHTML = `${I.tot ? `${fmtN(I.tot[0])} in &middot; ${fmtN(I.tot[1])} out` : ''} &middot; watching since ${I.t0 ? hm(I.t0) : '-'} &middot; headers only, IPv4`;
      $('#fi-strip').innerHTML = strip(shown, d.t);
      if (!I.paused) {
        const rows = shown.slice(-80).reverse(), fresh = I.seen;
        $('#fi-pk').innerHTML = rows.length ? `<div class="fi-pk"><table><thead><tr><th>TIME</th><th></th><th>WHAT</th><th>SIZE</th><th>FLAGS</th><th>TTL</th></tr></thead><tbody>${rows.map(r => {
          const m = r[12] ? meta(r[12]) : null;
          const tipT = `${r[3] === 6 ? 'TCP' : r[3] === 17 ? 'UDP' : 'ICMP'} this PC:${r[4]} ${r[2] ? '→' : '←'} ${r[5]}:${r[6]} · ${r[7]} bytes on the wire${r[8] ? `, ${r[8]} of data` : ''}${r[3] === 6 ? ' · window ' + r[11] : ''} · TTL ${r[10]}${m ? ' · ' + (m.fn || m.name) : ''}`;
          return `<tr class="${r[0] > fresh ? 'new' : ''}" data-tip="${esc(tipT)}"><td class="mono muted">${t3(r[1])}</td><td class="${r[2] ? 'dir-out' : 'dir-in'}">${r[2] ? '&rarr;' : '&larr;'}</td>
            <td class="w">${what(r)}</td><td class="mono">${fmtB(r[7])}</td><td class="flg">${flags(r)}</td><td class="mono muted">${r[10]}</td></tr>`;
        }).join('')}</tbody></table></div>` : '<div class="hint">Watching... no packets for this yet. Quiet connections only send a keep-alive now and then.</div>';
        I.seen = shown.length ? shown[shown.length - 1][0] : I.seen;
      }
    }
    // windows
    const wins = new Map();
    for (const f of fl) {
      const p = f.dir === 'in' ? f.lport : f.rport, k = f.proto + p + f.dir;
      let w = wins.get(k);
      if (!w) wins.set(k, w = { port: p, proto: f.proto, dir: f.dir, st: 'closed', n: 0, rx: 0, tx: 0, places: new Set() });
      w.n += f.st === 'open' ? 1 : 0; w.rx += f.rx; w.tx += f.tx; w.places.add(placeOf(f));
      if (RANK[f.st] > RANK[w.st]) w.st = f.st;
    }
    $('#fi-win').innerHTML = [...wins.values()].sort((a, b) => RANK[b.st] - RANK[a.st] || a.port - b.port).map(w => `<div>${glyph(w.st)}<b>${w.port}</b>${w.proto === 'U' ? ' <span class="muted">UDP</span>' : ''}
        ${svc(w.port) ? ' ' + esc(svc(w.port)) : ''} <span class="muted">&middot; ${w.dir === 'in' ? 'your door - visitors come in' : 'their window'} &middot; ${STW[w.st]} &middot; ${w.n} open &middot; &darr;${fmtR(w.rx)} &uarr;${fmtR(w.tx)}</span></div>`).join('')
      || (wd && s.kind === 'door' ? `<div>${glyph(wd.st)}<b>${wd.port}</b> ${esc(svc(wd.port))} <span class="muted">&middot; ${STW[wd.st]}</span></div>` : '<div class="muted">none</div>');
    // conversations
    const since = new Map((d && d.conns || []).map(c => [c.lport + '|' + c.rip + '|' + c.rport, c.since]));
    $('#fi-conv').innerHTML = fl.slice().sort((a, b) => RANK[b.st] - RANK[a.st] || (b.rx + b.tx) - (a.rx + a.tx)).slice(0, 40).map(f => {
      const t0 = since.get(f.lport + '|' + f.rip + '|' + f.rport);
      return `<div class="clickable" data-fk="${esc(f.key)}"><span class="${f.dir === 'in' ? 'dir-in' : 'dir-out'}">${f.dir === 'in' ? '&larr;' : '&rarr;'}</span> <b>${esc(prog(f))}</b>
        <span class="mono muted">:${f.lport}</span> ${f.dir === 'in' ? '&larr;' : '&rarr;'} ${esc(f.host || f.rip)}<span class="mono muted">:${f.rport}</span> ${stPill(f)}
        <span class="muted">${t0 ? 'open ' + ago(t0) : ''}${f.rx + f.tx ? ` &middot; &darr;${fmtR(f.rx)} &uarr;${fmtR(f.tx)}` : ''}</span></div>`;
    }).join('') || '<div class="muted">none right now</div>';
    // the other end: where, how far, what it probably is (from the TTL its packets arrive with)
    const ttls = shown.filter(r => !r[2] && r[3] !== 1).map(r => r[10]).sort((a, b) => a - b), ttl = ttls.length ? ttls[ttls.length >> 1] : 0;
    const init = ttl ? (ttl <= 64 ? 64 : ttl <= 128 ? 128 : 255) : 0;
    const scope = uniq(fl.map(f => (SCOPE[f.scope] || SCOPE.net)[1]));
    $('#fi-who').innerHTML = `<span class="k">PLACE</span><span class="v">${esc(trunc(places.join(', '), 120) || '-')}</span>
      <span class="k">ADDRESS</span><span class="v mono">${esc(trunc(ips.join(', '), 160) || '-')}</span><span class="k">WHERE</span><span class="v">${esc(scope.join(', ') || '-')}</span>
      ${ttl ? `<span class="k">DISTANCE</span><span class="v">~${init - ttl} hop${init - ttl === 1 ? '' : 's'} away <span class="muted">(packets arrive with TTL ${ttl} of ${init})</span></span>
      <span class="k">LOOKS LIKE</span><span class="v">${init === 64 ? 'Linux / Mac / phone / router (most big websites run Linux)' : init === 128 ? 'a Windows machine' : 'network gear (a router or switch)'}</span>` : ''}`;
    const pids = uniq(fl.map(f => f.pid)).filter(Boolean);
    $('#fi-acts').innerHTML = (pids.length === 1 ? `<button class="btn" data-pid="${pids[0]}">SHOW THE PROGRAM</button>` : '')
      + (s.kind === 'door' || fl.some(f => f.dir === 'in') ? '<button class="btn" data-go="ports">OPEN PORTS</button>' : '');
  }
  // the last 20 seconds of packets: out above the line, in below; tall = big, bright = carries data, dim = control (acks)
  function strip(rows, now) {
    const W = 560, H = 72, M = H / 2, t0 = now - 20, p = { od: '', oc: '', id: '', ic: '' };
    for (const r of rows) {
      if (r[1] < t0) continue;
      const x = ((r[1] - t0) / 20 * (W - 4) + 2).toFixed(1), hgt = Math.min(M - 4, 3 + Math.log2(Math.max(2, r[7])) * 2.4).toFixed(1), k = (r[2] ? 'o' : 'i') + (r[8] ? 'd' : 'c');
      p[k] += r[2] ? `M${x} ${M - 1}v-${hgt}` : `M${x} ${M + 1}v${hgt}`;
    }
    const n = rows.filter(r => r[1] >= t0).length;
    return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="${n} packets in the last 20 seconds">
      <line x1="0" y1="${M}" x2="${W}" y2="${M}" stroke="#24324a"/>
      <path d="${p.oc}" stroke="${OUT}" stroke-opacity=".35" stroke-width="1.4"/><path d="${p.od}" stroke="${OUT}" stroke-width="1.6"/>
      <path d="${p.ic}" stroke="${IN}" stroke-opacity=".35" stroke-width="1.4"/><path d="${p.id}" stroke="${IN}" stroke-width="1.6"/>
      <text x="4" y="11" class="fi-ax">OUT &uarr;</text><text x="4" y="${H - 4}" class="fi-ax">IN &darr;</text><text x="${W - 4}" y="${H - 4}" class="fi-ax" text-anchor="end">now</text><text x="${W - 4}" y="11" class="fi-ax" text-anchor="end">20 s</text></svg>`;
  }

  // ---------------------------------------------------------------- the lists beside it
  function table() {
    const M = N.M;
    if (!M) return;
    const fl = (N.sel ? selFlows(N.sel) : [...M.flows.values()]).slice()
      .sort((a, b) => RANK[b.st] - RANK[a.st] || (a.dir === 'in' ? 0 : 1) - (b.dir === 'in' ? 0 : 1) || (b.rx + b.tx) - (a.rx + a.tx));
    $('#av-clear').hidden = !N.sel;
    const open = fl.filter(f => f.st === 'open');
    $('#av-csub').textContent = N.sel ? `${fl.length} shown · what you clicked in the aviary` : `${open.length} open · ${open.filter(f => f.dir === 'in').length} inbound${M.radar ? ' · UDP included' : ''}`;
    $('#av-conns').innerHTML = fl.slice(0, 200).map(f => {
      const m = meta(f.pid), inb = f.dir === 'in', port = inb ? f.lport : f.rport, sv = svc(port), sc = SCOPE[f.scope] || SCOPE.net;
      return `<tr class="clickable" data-fk="${esc(f.key)}"><td><div class="pname"><span class="dot" style="background:${cat(m.cat).color}"></span><span class="nm">${esc(m.fn || m.name)}</span></div></td>
        <td class="${inb ? 'dir-in' : 'dir-out'}">${inb ? '&larr; IN' : '&rarr; OUT'}</td><td class="trunc" style="max-width:260px">${esc(f.host || f.rip)} ${pill(sc[0], sc[1])}</td>
        <td class="mono">${glyph(f.st)}${port}${f.proto === 'U' ? ' <span class="muted">UDP</span>' : ''}${sv ? ` <span class="muted">${esc(sv)}</span>` : ''}</td><td>${stPill(f)}</td>
        <td class="mono">${f.rx + f.tx > 0 ? `${f.est ? '~' : ''}&darr;${fmtB(f.rx)} &uarr;${fmtB(f.tx)}` : '<span class="muted">-</span>'}</td><td class="mono muted">${esc(f.rip)}:${f.rport}</td></tr>`;
    }).join('') || '<tr><td colspan="7" class="empty">Nothing here right now.</td></tr>';
  }
  function side(t) {
    const H = S.hist, n = Math.min(H.t.length, 240), ts = H.t.slice(-n);
    N.traffic.set(ts, [H.rx.slice(-n), H.tx.slice(-n)]);
    $('#av-tsub').textContent = `${fmtR(t.sys.net[0])} down · ${fmtR(t.sys.net[1])} up`;
    const L = ['Router', 'Cloudflare', 'Google'].map(k => (S.latHist[k] || []));
    const m = Math.max(...L.map(a => a.length));
    if (m > 1) N.ping.set(H.t.slice(-m), L.map(a => a.slice(-m).map(v => v ?? 0)));
    const talk = (N.M ? N.M.places : []).slice(0, 8).map(p => ({ k: p.name, v: p.rx + p.tx, sc: p.scope }));
    const mx = Math.max(1, ...talk.map(x => x.v));
    $('#av-top').innerHTML = talk.map(x => `<div class="rank-row"><div class="l"><div class="t"><span class="dot" style="background:${SC[x.sc] || SC.net}"></span>${esc(x.k)}</div><div class="meter"><i style="width:${x.v / mx * 100}%;background:${SC[x.sc] || SC.net}"></i></div></div><div class="v">${fmtR(x.v)}</div></div>`).join('')
      || '<div class="empty">Nothing moving.</div>';
    $('#av-nics').innerHTML = (t.sys.nics || []).filter(x => x[1] + x[2] > 0 || /ethernet|wi-?fi|vpn|tailscale|wireguard|zerotier|wintun|tap-windows/i.test(x[0])).map(x => `<div class="nic"><b>${esc(x[0])}</b><span class="r">&darr; ${fmtR(x[1])} &uarr; ${fmtR(x[2])}</span></div>`).join('');
  }
})();
