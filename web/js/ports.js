/* FULL SIGHT - PORTS: every door into this PC as a window in a tower. Lit warm when data is coming in, still when
   nobody is knocking. Fortress shuts every door that isn't whitelisted - VPN apps and devices on your VPN always keep access. */
'use strict';
(() => {
  const D = { fort: null, loaded: 0, busy: false };
  const ST = {
    open: ['OPEN', 'Reachable from your network. Fortress would shut it.'],
    eph: ['HIGH PORT', 'A random high port (Windows RPC for TCP, replies/discovery for UDP). Fortress shuts these by program, not by number.'],
    blk: ['SHUT', 'Full Sight blocked it in the firewall. Devices on your VPN can still reach it.'],
    wl: ['ALLOWED', 'On your whitelist - Fortress leaves it open.'],
    ho: ['VPN APP', 'A VPN app. Full Sight never touches VPN apps, so you never lock yourself out.'],
    core: ['CORE', 'Core networking (DHCP / DNS for WSL and Hyper-V). Always left alone.'],
    local: ['THIS PC ONLY', 'Only programs on this PC can reach it.'],
  };
  tab('ports', {
    html: `<div class="grid">
      <section class="panel span8"><div class="ph"><h2>THE TOWER</h2><span class="ph-sub" id="po-sub"></span><div class="ph-r">
          <span class="po-key"><i class="k-open"></i>open <i class="k-blk"></i>shut <i class="k-wl"></i>allowed <i class="k-warm"></i>data coming in</span></div></div>
        <div class="tower" id="po-tower"></div>
        <div class="basement"><h4>BASEMENT - this-PC-only doors (nothing outside can reach these)</h4><div class="chips" id="po-base"></div></div></section>
      <div class="col span4">
        <section class="panel fort-panel" id="po-fort"></section>
        <section class="panel"><div class="ph"><h2>INCOMING</h2><span class="ph-sub">who is knocking right now</span></div><div id="po-in"></div></section>
        <section class="panel"><div class="ph"><h2>WHITELIST</h2><span class="ph-sub">doors Fortress leaves open</span></div><div id="po-wl"></div></section>
      </div></div>`,
    init(el) {
      el.addEventListener('click', e => {
        const w = e.target.closest('[data-door]');
        if (w) { const [proto, port, pid] = w.dataset.door.split(':'); return openDoor(proto, +port, +pid); }
        const b = e.target.closest('[data-fa]');
        if (!b) return;
        const a = b.dataset.fa;
        if (a === 'on') return fortressOn();
        if (a === 'off') return fortressOff();
        if (a === 'auto') return act({ action: 'fortress_auto', on: !(D.fort && D.fort.auto) }).then(load);
        if (a === 'rm') return confirmBox('Remove from the whitelist?', `<p><b>${esc(b.dataset.label)}</b></p><p>Fortress closes it the next time it opens.</p>`, 'REMOVE', 'danger')
          .then(ok => ok && act({ action: 'disallow', id: b.dataset.id }).then(load));
      });
    },
    show() { load(); },
    render(t) {
      if (Date.now() - D.loaded > 15000) load();
      if (!hovered($('#po-tower'))) tower(t);
      incomingBig(t);
      if (D.fort && (D.fort.on !== t.fort.on || D.fort.auto !== t.fort.auto)) load();
    },
  });

  async function load() {
    if (D.busy) return;
    D.busy = true;
    try { D.fort = await api('/api/fortress'); D.loaded = Date.now(); fortPanel(); whitelist(); } catch (e) { /* engine busy - next tick retries */ }
    D.busy = false;
  }

  // ---------------------------------------------------------------- the tower
  function tower(t) {
    const hot = new Map();
    for (const c of t.conns) if (c[6] === 'in' && c[5] === 'ESTABLISHED' && c[7] !== 'lo') hot.set('T' + c[2], (hot.get('T' + c[2]) || 0) + 1);
    const bytes = new Map((t.pkt && t.pkt.ports || []).map(p => [p[0] + p[1], p[2]]));
    const floors = new Map(), base = [], seen = new Set();
    for (const l of t.listen) {
      const [pid, proto, lip, port, exp, st] = l, k = proto + port + ':' + pid;
      if (seen.has(k)) continue;
      seen.add(k);
      const m = meta(pid);
      if (exp === 'local' || st === 'local') { base.push(l); continue; }
      const fk = pid ? (m.fn || m.name) : 'System';
      if (!floors.has(fk)) floors.set(fk, { name: fk, m, doors: [] });
      floors.get(fk).doors.push(l);
    }
    const order = { open: 0, eph: 1, blk: 2, wl: 3, ho: 4, core: 5 };
    const fl = [...floors.values()].sort((a, b) => Math.min(...a.doors.map(d => order[d[5]] ?? 9)) - Math.min(...b.doors.map(d => order[d[5]] ?? 9)) || b.doors.length - a.doors.length);
    let nOpen = 0, nHigh = 0, nShut = 0, nWarm = 0;
    $('#po-tower').innerHTML = fl.map(f => `<div class="floor"><div class="fl-name" data-tip="${esc(f.m.d || '')}"><span class="dot" style="background:${cat(f.m.cat).color}"></span>${esc(f.name)}</div><div class="fl-wins">${
      f.doors.sort((a, b) => a[3] - b[3]).map(d => {
        const [pid, proto, lip, port, exp, st] = d, info = S.hello.ports[String(port)], risk = info ? info[2] : '';
        const b = proto === 'T' ? bytes.get('T' + port) || 0 : bytes.get('U' + port) || 0, s = proto === 'T' ? hot.get('T' + port) || 0 : 0, warm = b > 0 || s > 0;
        if (st === 'open') nOpen++; else if (st === 'eph') nHigh++; else if (st === 'blk') nShut++;
        if (warm) nWarm++;
        const label = info ? info[0] : svcName(port, meta(pid).name) || (proto === 'U' ? 'UDP' : 'TCP');
        const tip = `${proto === 'T' ? 'TCP' : 'UDP'} ${port} - ${label}\n${(ST[st] || ST.open)[1]}${info ? '\n' + info[1] : ''}\nListening on ${lip}${warm ? `\nDATA COMING IN: ${s ? s + ' session' + (s > 1 ? 's' : '') : ''}${b ? ' ' + fmtR(b) : ''}` : ''}\nClick for what you can do about it.`;
        return `<button class="win st-${st}${warm ? ' warm' : ''}${risk === 'high' && st === 'open' ? ' risky' : ''}" data-door="${proto}:${port}:${pid}" data-tip="${esc(tip)}">
          <span class="wp">${port}</span><span class="wl">${esc(label.slice(0, 14))}</span><span class="ws">${proto === 'U' ? 'UDP · ' : ''}${st === 'eph' ? (proto === 'U' ? 'HIGH PORT' : 'RPC') : (ST[st] || ST.open)[0]}</span></button>`;
      }).join('')}</div></div>`).join('') || '<div class="empty">No doors reachable from your network at all. Perfect.</div>';
    $('#po-base').innerHTML = base.sort((a, b) => a[3] - b[3]).slice(0, 80).map(l => `<span class="chip" data-tip="${esc((meta(l[0]).fn || meta(l[0]).name) + ' on ' + l[2])}">${l[1] === 'T' ? '' : 'UDP '}<b>${l[3]}</b> ${esc((meta(l[0]).name || '').replace(/\.exe$/i, ''))}</span>`).join('')
      || '<span class="muted">none</span>';
    $('#po-sub').innerHTML = `${nOpen} open &middot; ${nHigh} high ports &middot; ${nShut} shut &middot; ${fl.length} program${fl.length === 1 ? '' : 's'} with doors${nWarm ? ` &middot; <span class="dir-in">${nWarm} receiving data</span>` : ''}`;
  }

  function incomingBig(t) {
    const x = incoming(t), on = x.sessions.length || x.bytes > 0;
    const knocks = (t.pkt && t.pkt.knocks || []).slice(0, 5);
    $('#po-in').innerHTML = `<div class="inwin big${on ? ' warm' : ''}"><div class="pane"></div><div class="pane"></div><div class="pane"></div><div class="pane"></div>
      <div class="in-txt">${on ? `<b>${x.sessions.length} inbound session${x.sessions.length === 1 ? '' : 's'}</b>${x.bytes ? '<br>' + fmtR(x.bytes) + ' arriving at your doors' : ''}` : '<b>Still.</b><br>Nobody is knocking.'}</div></div>
      ${x.sessions.slice(0, 6).map(c => `<div class="in-row"><span class="dir-in">&larr;</span> <b>${esc(c[8] || c[3])}</b> &rarr; ${esc(meta(c[0]).fn || meta(c[0]).name)} <span class="muted">port ${c[2]}</span> ${pill(SCOPE[c[7]][0], SCOPE[c[7]][1])}</div>`).join('')}
      ${x.hot.slice(0, 4).map(p => `<div class="in-row"><span class="dir-in">&#9832;</span> ${fmtR(p[2])} arriving at ${p[0] === 'T' ? 'TCP' : 'UDP'} ${p[1]} <span class="muted">${esc(meta(p[4]).name || '')}</span></div>`).join('')}
      ${knocks.length ? `<h4 class="lt-h">KNOCKS ON SHUT DOORS</h4>` + knocks.map(k => `<div class="in-row muted">${esc(k.join(' · '))}</div>`).join('') : ''}
      ${!x.radar ? '<div class="hint">Packet radar is off (needs admin): only full connections show, not bytes or knocks.</div>' : ''}`;
  }

  // ---------------------------------------------------------------- Fortress
  function fortPanel() {
    const f = D.fort, el = $('#po-fort');
    if (!f || !el) return;
    const n = f.plan.length;
    el.innerHTML = `<div class="ph"><h2>FORTRESS</h2>${f.on ? pill('good', '&#9873; ON') : pill('warn', 'OFF')}</div>
      <div class="fort-big ${f.on ? 'on' : 'off'}"><div class="fort-ic">&#9873;</div><div>
        ${f.on ? `<b>Every door is shut</b> except your whitelist. ${f.fortress_rules} Fortress rule${f.fortress_rules === 1 ? '' : 's'} + ${f.fix_rules} from fixes.${n ? `<br><span class="dir-in">${n} new door${n > 1 ? 's' : ''} waiting to be shut</span>` : ''}`
          : `<b>${n} door${n === 1 ? '' : 's'} could be shut.</b> One click closes them all to your network and the internet.`}
        <div class="hint">VPN apps and devices on your VPN always keep access. Apps can still go online as normal.</div></div></div>
      <div class="dr-acts">${f.on ? `<button class="btn" data-fa="off">OPEN THEM AGAIN</button>` : `<button class="btn go" data-fa="on"${n ? '' : ' disabled'}>TURN FORTRESS ON</button>`}
        <label class="chk" data-tip="When a program opens a new door, shut it straight away (while Fortress is on)"><input type="checkbox" data-fa="auto"${f.auto ? ' checked' : ''}> auto-shut new doors</label></div>
      ${!f.admin ? '<div class="hint" style="margin-top:6px">Needs admin - start Full Sight with FullSight.bat and click Yes.</div>' : ''}
      ${n && !f.on ? `<details class="plan"><summary>What it would shut (${n})</summary>${f.plan.map(p => `<div class="in-row">${esc(p.label)} <span class="muted">${esc(p.target.join(' '))}</span></div>`).join('')}</details>` : ''}`;
  }
  async function fortressOn() {
    const f = D.fort, n = f ? f.plan.length : 0;
    const ok = await confirmBox('Turn Fortress on?', `<p>Shuts <b>${n} door${n === 1 ? '' : 's'}</b> to your network and the internet with Windows Firewall block rules (named FullSight-...).</p>
      <div class="plan-list">${(f ? f.plan : []).slice(0, 14).map(p => `<div>&#128274; ${esc(p.label)}</div>`).join('')}${n > 14 ? `<div class="muted">+${n - 14} more</div>` : ''}</div>
      <p class="hint">VPN apps and devices on your VPN keep access. Programs on this PC and going online are not affected. OPEN THEM AGAIN removes every rule.</p>
      <div class="facts">${pill('good', 'SAFE')} ${pill('info', '&#8630; ONE-CLICK UNDO')} ${isAdmin() ? pill('good', 'ADMIN &#10003;') : pill('crit', 'NEEDS ADMIN')}</div>`, 'SHUT THEM', 'go');
    if (ok) { await act({ action: 'fortress', on: true }); load(); }
  }
  async function fortressOff() {
    if (await confirmBox('Open the doors again?', '<p>Removes every block rule Fortress made. Rules you added with individual fixes stay - undo those in CHANGES.</p>', 'OPEN THEM', 'danger')) {
      await act({ action: 'fortress', on: false }); load();
    }
  }
  function whitelist() {
    const f = D.fort, el = $('#po-wl');
    if (!f || !el) return;
    el.innerHTML = `<div class="dr-list">${f.whitelist.map(w => `<div class="wl-row"><span>${w.lock ? '&#128274;' : '&#10003;'} ${esc(w.label)}</span>${w.lock ? '<span class="muted">forever</span>'
      : `<button class="link" data-fa="rm" data-id="${esc(w.id)}" data-label="${esc(w.label)}">REMOVE</button>`}</div>`).join('')}</div>
      <div class="hint" style="margin-top:6px">Add one with ALLOW on any door in the tower.</div>`;
  }

  // ---------------------------------------------------------------- one door
  async function openDoor(proto, port, pid) {
    const key = 'door:' + proto + port;
    drawer('<div class="dr-body"><div class="empty">checking the door...</div></div>', key);
    let d;
    try { d = await api(`/api/door?proto=${proto}&port=${port}&pid=${pid}`); } catch (e) { d = { gone: true }; }
    if (S.drawer !== key) return;
    if (d.gone) return drawer(`<div class="dr-body"><div class="empty">That door has closed by itself.</div></div>`, key);
    const st = ST[d.state] || ST.open, info = d.svc;
    const ins = S.t ? S.t.conns.filter(c => c[6] === 'in' && c[5] === 'ESTABLISHED' && c[2] === port && proto === 'T') : [];
    drawer(`<div class="dr-head"><div class="dr-icon door st-${esc(d.state)}">${port}</div><div class="dr-title"><h3>${proto === 'T' ? 'TCP' : 'UDP'} ${port}${info ? ' - ' + esc(info[0]) : ''}</h3>
        <div>${esc(d.fn || d.name || 'PID ' + d.pid)} &middot; listening on ${esc(d.lip)}</div></div></div>
      <div class="dr-body">
        <div class="dr-what">${esc(st[1])}${info ? '<br><br>' + esc(info[1]) : ''}</div>
        ${d.d ? `<div class="dr-sec"><h4>THE PROGRAM BEHIND IT</h4><div class="hint">${esc(d.d)}</div></div>` : ''}
        ${(d.svcs || []).length ? `<div class="dr-sec"><h4>SERVICE</h4><div class="dr-list">${d.svcs.map(s => `<div>${esc(typeof s === 'string' ? s : s.n)}</div>`).join('')}</div></div>` : ''}
        ${ins.length ? `<div class="dr-sec"><h4>CONNECTED RIGHT NOW</h4><div class="dr-list">${ins.map(c => `<div><span class="dir-in">&larr;</span> ${esc(c[8] || c[3])} ${pill(SCOPE[c[7]][0], SCOPE[c[7]][1])}</div>`).join('')}</div></div>` : ''}
        <div class="dr-sec"><h4>WHAT YOU CAN DO</h4>${fixBtns(key, d.fixes, null, 6) || '<div class="hint">Nothing to do - this door is fine as it is.</div>'}</div>
        <div class="dr-acts"><button class="btn" data-dd="proc">SHOW THE PROCESS</button></div>
      </div>`, key);
    $('#drawer').onclick = e => {
      if (e.target.closest('.dr-x')) return drawerClose();
      if (e.target.closest('[data-dd="proc"]')) { drawerClose(); go('procs', { pid: d.pid }); }
    };
  }
})();
