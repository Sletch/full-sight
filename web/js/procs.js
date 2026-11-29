/* FULL SIGHT - PROCESSES: every process, what it is, and a detail drawer with its family, files and connections. */
'use strict';
(() => {
  const P = { q: '', sort: 'cpu', cats: new Set(), onlySvc: false, sel: new Map(), shown: [] };  // sel: pid -> ct when ticked
  tab('procs', {
    html: `<section class="panel"><div class="ph"><h2>PROCESSES</h2><div class="ph-r">
        <input id="pr-q" type="search" placeholder="Search name, PID, service... ( / )" style="width:260px">
        <div class="seg" id="pr-sort"><button data-s="cpu" class="on">CPU</button><button data-s="ram">RAM</button><button data-s="disk">DISK</button><button data-s="net">NET</button><button data-s="new">NEWEST</button><button data-s="name">NAME</button></div>
        <span class="ph-sub" id="pr-count"></span></div></div>
      <div class="chips" id="pr-cats" style="margin-bottom:8px"></div>
      <div class="svcline" id="pr-svcline"></div>
      <div class="bulk"><button class="link" id="pr-pick" data-tip="Ticks the background programs shown that can close without hurting Windows: apps, updaters and helpers you started. Never Windows itself, security software, VPNs, services, browsers or dev tools. Nothing ends until you click END SELECTED and confirm, so untick anything you use.">SELECT SAFE TO END</button>
        <span class="ph-sub" id="pr-selinfo"></span>
        <span class="bulk-acts" id="pr-bulk-acts" hidden><button class="btn slow sm" id="pr-slowsel" data-tip="Below normal priority for each one, until it closes">SLOW SELECTED</button><button class="btn danger sm" id="pr-endsel">END SELECTED</button><button class="link" id="pr-clear">CLEAR</button></span></div>
      <div class="tablewrap" id="pr-wrap"><table class="tbl"><thead><tr><th class="sel"><input type="checkbox" id="pr-all" title="Tick every process shown that can be picked: never Windows' own, security software, VPNs, services, or the browser showing Full Sight"></th><th>PROCESS</th><th class="num">PID</th><th>TYPE</th><th class="num">CPU</th><th class="num">RAM</th><th class="num">DISK</th><th class="num">NET</th><th class="num">THREADS</th><th>SAFETY</th><th></th></tr></thead><tbody id="pr-rows"></tbody></table></div>
      <div class="hint" style="margin-top:6px">Hover the table to freeze it &middot; click a row for the full story &middot; tick boxes to end or slow several at once &middot; CPU bar = share of one core &middot; SLOW = below normal priority, NORMAL puts it back &middot; END = close it</div></section>`,
    init(el) {
      $('#pr-q').oninput = e => { P.q = e.target.value; rows(); };
      $('#pr-sort').onclick = e => { const b = e.target.closest('button'); if (b) setSort(b.dataset.s); };
      $('#pr-cats').onclick = e => { const c = e.target.closest('[data-cat]'); if (!c) return; const k = c.dataset.cat; if (k === '__none') P.cats.clear(); else if (P.cats.has(k)) P.cats.delete(k); else P.cats.add(k); cats(); rows(); };
      $('#pr-svcline').onclick = e => { if (e.target.id !== 'pr-svc-only') return; P.onlySvc = !P.onlySvc; svcline(); rows(); };
      $('#pr-rows').onclick = e => {
        const cb = e.target.closest('input[data-sel]');
        if (cb) { e.stopPropagation(); pick(+cb.dataset.sel, cb.checked); return selInfo(); }
        if (e.target.closest('td.sel')) return;  // the space around a tick box
        const b = e.target.closest('button[data-a]');
        if (b) {
          e.stopPropagation();
          const pid = +b.dataset.pid, a = b.dataset.a;
          if (a === 'kill') return endProc(pid);
          // The table stays still while the mouse is on it, so swap the button straight away when it worked.
          return (a === 'slow' ? slowProc(pid) : restoreProc(pid)).then(j => { if (j.ok && b.isConnected) b.outerHTML = a === 'slow' ? prioBtn(pid, ['below', 'normal']) : prioBtn(pid, null); });
        }
        const tr = e.target.closest('tr[data-pid]');
        if (tr) openProc(+tr.dataset.pid);
      };
      $('#pr-all').onclick = e => {
        const ok = P.shown.filter(p => pickable(p, dashHosts()));
        const all = ok.length && ok.every(p => P.sel.has(p[0]));
        for (const p of ok) pick(p[0], !all);
        e.target.checked = !all && ok.length > 0;
        rows(); selInfo();
      };
      $('#pr-pick').onclick = () => {
        const hosts = dashHosts();
        let n = 0;
        for (const p of P.shown) if (trimmable(p, hosts) && !P.sel.has(p[0])) { pick(p[0], true); n++; }
        rows(); selInfo();
        toast(n ? `Ticked ${n} background program${n === 1 ? '' : 's'} that can close safely. Untick anything you use, then END SELECTED.`
          : 'Nothing shown is a background program Full Sight would pick.', true);
      };
      $('#pr-clear').onclick = () => { P.sel.clear(); rows(); selInfo(); };
      $('#pr-endsel').onclick = endSelected;
      $('#pr-slowsel').onclick = slowSelected;
    },
    show(o) { if (o.sort) setSort(o.sort); if (o.pid) openProc(o.pid); cats(); selInfo(); },
    render() { if (!hovered($('#pr-wrap'))) rows(); if (S.n % 5 === 0) cats(); },
    slow() { svcline(); },
  });
  function setSort(s) { P.sort = s; $$('#pr-sort button').forEach(x => x.classList.toggle('on', x.dataset.s === s)); rows(); }

  function cats() {
    if (!S.hello) return;
    const n = {};
    for (const p of S.procs) { const c = meta(p[0], p[2]).cat; n[c] = (n[c] || 0) + 1; }
    $('#pr-cats').innerHTML = Object.keys(S.hello.cats).map(k => `<span class="chip${P.cats.size && !P.cats.has(k) ? ' off' : ''}" data-cat="${k}" style="cursor:pointer"><i class="sw" style="background:${cat(k).color}"></i>${esc(cat(k).label)} <b>${n[k] || 0}</b></span>`).join('')
      + (P.cats.size ? '<span class="chip" data-cat="__none" style="cursor:pointer">&times; clear</span>' : '');
  }

  function rows() {
    if (!S.hello) return;
    const q = P.q.trim().toLowerCase(), ncpu = S.hello.host.ncpu || 1;
    let ps = S.procs.filter(p => p[0] !== 0);
    if (P.onlySvc) ps = ps.filter(isHost);
    if (P.cats.size) ps = ps.filter(p => P.cats.has(meta(p[0], p[2]).cat));
    if (q) ps = ps.filter(p => words(p, meta(p[0], p[2])).includes(q));
    const K = { cpu: p => -p[3], ram: p => -p[4], disk: p => -p[8], net: p => -(p[12] + p[13]), new: p => -p[9], name: p => p[2].toLowerCase() }[P.sort];
    ps.sort((a, b) => { const x = K(a), y = K(b); return x < y ? -1 : x > y ? 1 : 0; });
    $('#pr-count').textContent = `${ps.length} of ${S.procs.length}`;
    for (const [pid, ct] of P.sel) { const m = S.meta[pid]; if (!m || Math.abs(m.ct - ct) > 1) P.sel.delete(pid); }  // closed since you ticked it
    P.shown = ps.slice(0, 150);
    const hosts = dashHosts();
    $('#pr-rows').innerHTML = P.shown.map(p => {
      const m = meta(p[0], p[2]), c = cat(m.cat), nt = p[12] + p[13], why = whyNot(p, hosts), can = !why, pt = prioTag(p[0]);
      return `<tr data-pid="${p[0]}" data-tip="${esc(m.d)}"${(m.flags || []).some(f => f === 'masq' || f === 'susp' || f === 'suspect') ? ' class="flag"' : ''}>
        <td class="sel"><input type="checkbox" data-sel="${p[0]}"${P.sel.has(p[0]) ? ' checked' : ''}${can ? '' : ` disabled title="${esc(why)}"`}></td>
        <td><div class="pname"><span class="dot" style="background:${c.color}"></span><span class="nm">${esc(m.fn || p[2])}</span><span class="fn">${sub(m, p[2])}</span></div></td>
        <td class="num mono">${p[0]}</td><td class="ink2">${esc(c.label)}</td>
        <td class="num"><div class="cellbar">${p[3].toFixed(1)}%<span class="b"><i style="width:${clamp(p[3] * ncpu, 0, 100)}%;background:${c.color}"></i></span></div></td>
        <td class="num">${fmtB(p[4])}</td><td class="num ink2">${p[8] >= 1024 ? fmtR(p[8]) : '-'}</td><td class="num ink2">${nt ? fmtR(nt) : '-'}</td><td class="num">${p[6]}</td>
        <td><div class="flags">${tag(SAFE[m.safe] || SAFE.unknown)}${pt ? tag(['warn', pt]) : ''}${(m.flags || []).filter(f => FLAG[f]).map(f => tag(FLAG[f])).join('')}</div></td>
        <td style="white-space:nowrap">${prioBtn(p[0], prioOf(p[0]))} <button class="btn danger xs" data-a="kill" data-pid="${p[0]}"${m.safe === 'crit' ? ' disabled' : ''}>END</button></td></tr>`;
    }).join('');
    const ok = P.shown.filter(p => pickable(p, hosts)), all = $('#pr-all');
    all.checked = ok.length > 0 && ok.every(p => P.sel.has(p[0]));
    all.indeterminate = !all.checked && ok.some(p => P.sel.has(p[0]));
  }

  /* SLOW, or the way back once you've changed it (to where it started: almost always NORMAL) */
  const prioBtn = (pid, pr) => pr
    ? `<button class="btn go xs" data-a="restore" data-pid="${pid}" title="Back to ${PRIO_LABEL[pr[1]].toLowerCase()} priority">${pr[1] === 'normal' ? 'NORMAL' : 'RESTORE'}</button>`
    : `<button class="btn slow xs" data-a="slow" data-pid="${pid}" title="Below normal priority until it closes">SLOW</button>`;
  /* What a tick box can take - the engine checks the same again (bulk_skip). Never: Windows' own processes, security
     software and VPNs, programs that host services (SERVICES stops those properly), Full Sight itself, or the browser
     this dashboard runs in. Any of them can still be ended one at a time with END. */
  function whyNot(p, hosts) {
    const m = meta(p[0], p[2]);
    if (m.safe === 'crit' || m.safe === 'sys') return "Windows needs this one";
    if (m.cat === 'sec' || (m.flags || []).includes('vpn')) return 'Security software and VPNs are never picked in bulk';
    if ((m.svcs || []).length) return 'It runs Windows services: the SERVICES tab stops those properly';
    if (p[0] === S.hello.host.pid) return 'Full Sight itself';
    if (hosts.has(String(p[2]).toLowerCase())) return 'The browser showing Full Sight: ending it closes this window';
    return '';
  }
  const pickable = (p, hosts) => !whyNot(p, hosts);
  /* SELECT SAFE TO END: only programs you started that Full Sight knows can close safely - apps, updaters and other
     background programs. Never Windows' shell (cat svc), browsers or dev tools, where your open work lives. */
  const trimmable = (p, hosts) => {
    const m = meta(p[0], p[2]);
    return pickable(p, hosts) && m.safe === 'ok' && ['app', 'upd', 'other'].includes(m.cat) && !/SYSTEM|service/i.test(m.user || '');
  };
  function pick(pid, on) {
    const m = S.meta[pid];
    if (on && m) P.sel.set(pid, m.ct); else P.sel.delete(pid);
  }
  function selInfo() {
    const n = P.sel.size;
    $('#pr-selinfo').textContent = n ? `${n} selected` : '';
    $('#pr-bulk-acts').hidden = !n;
  }
  function selected() {
    return [...P.sel].map(([pid, ct]) => ({ pid, ct, m: meta(pid) })).filter(x => x.m && x.m.name);
  }
  async function endSelected() {
    const list = selected();
    if (!list.length) return;
    const count = {};
    for (const x of list) { const k = x.m.fn || x.m.name; count[k] = (count[k] || 0) + 1; }
    const names = Object.entries(count).sort((a, b) => b[1] - a[1]).map(([k, n]) => n > 1 ? `${k} ×${n}` : k);
    const r = await runFix({ op: 'kill_many', label: `End ${list.length} selected process${list.length === 1 ? '' : 'es'}`,
      why: "Closes each one now, the same as END. Save your work in them first. Windows' own processes, security software, VPNs and services are always skipped, and most programs simply start again next time you open them.",
      risk: 'careful', undo: false, names, args: { procs: list.map(x => ({ pid: x.pid, ct: x.ct })) } });
    if (r && r.ok) { P.sel.clear(); rows(); selInfo(); }
  }
  async function slowSelected() {
    const list = selected();
    if (!list.length) return;
    const b = busyBatch(`Slowing ${list.length} process${list.length === 1 ? '' : 'es'}`, $('#pr-slowsel'));
    let ok = 0;
    for (const x of list) { const j = await act({ action: 'priority', pid: x.pid, ct: x.ct, level: 'below' }, true); if (j.ok) ok++; }
    b.end(ok > 0);
    toast(`${ok} of ${list.length} now run at below normal priority. NORMAL on each row puts it back.`, ok > 0);
  }

  function svcline() {
    const h = S.slow && S.slow.svchost, el = $('#pr-svcline');
    if (!el) return;
    if (!h || !h.hosts) { el.innerHTML = ''; return; }
    const ok = h.suspect ? pill('crit', h.suspect + ' SUSPECT') : pill('good', `&#10003; ${h.genuine}/${h.hosts} GENUINE`);
    const acc = Object.entries(h.accounts || {}).map(([k, v]) => `${v} as ${k}`).join(', ');
    el.innerHTML = `<b>SERVICE HOSTS</b><span>${h.hosts} &times; svchost.exe running ${h.services} different Windows services &middot; ${h.single} solo, ${h.multi.length} shared &middot; ${fmtB(h.ram)}</span>${ok}
      <button class="link" id="pr-svc-only">${P.onlySvc ? 'SHOW ALL PROCESSES' : 'SHOW ONLY THESE'}</button>`;
    el.dataset.tip = `Same program file, different jobs: each svchost.exe runs its own Windows service. Windows gives every service its own host on PCs with more than ${((h.split_kb || 3670016) / 1048576).toFixed(1)} GB of RAM, so one crash only takes down one service.\nGENUINE = the real Microsoft file in System32, started by services.exe, running a registered service.\nAccounts: ${acc}.`;
  }

  // Windows priority classes, lowest first, with Task Manager's names. Full Sight never sets High or Realtime.
  const PRIO = [[64, 'idle', 'LOW'], [16384, 'below', 'BELOW NORMAL'], [32, 'normal', 'NORMAL'], [32768, 'above', 'ABOVE NORMAL'],
    [128, null, 'HIGH'], [256, null, 'REALTIME']];

  async function openProc(pid) {
    drawer('<div class="dr-body"><div class="empty">loading...</div></div>', 'proc:' + pid);
    let d;
    try { d = await api('/api/proc?pid=' + pid); } catch (e) { d = { gone: true }; }
    if (S.drawer !== 'proc:' + pid) return;
    if (d.gone) return drawer(`<div class="dr-body"><div class="empty">PID ${pid} has already exited.</div></div>`, 'proc:' + pid);
    const m = d.meta, c = cat(m.cat), row = S.procs.find(p => p[0] === pid);
    const fixes = [];
    if (m.exe) fixes.push({ op: 'scan_file', label: 'Scan its file for malware', why: 'Your antivirus checks just this file.', risk: 'safe', undo: false, args: { path: m.exe } },
      { op: 'vt_lookup', label: 'Check it on VirusTotal', why: 'Opens VirusTotal with the file\'s SHA-256 fingerprint. The file never leaves this PC.', risk: 'safe', undo: false, args: { path: m.exe } });
    const conns = (d.conns || []).filter(x => x[5] === 'ESTABLISHED');
    const pi = PRIO.findIndex(p => p[0] === d.nice), crit = m.safe === 'crit';
    const down = crit ? null : pi > 0 ? PRIO[pi - 1][1] : pi < 0 ? 'below' : null;
    const up = crit || pi < 0 || pi + 1 >= PRIO.length ? null : PRIO[pi + 1][1];
    const pbtn = (dir, lvl, txt) => `<button class="btn${dir === 'lower' ? ' slow' : ''}" data-dp="${dir}" data-level="${lvl || ''}"${lvl ? ` title="Set it to ${PRIO.find(p => p[1] === lvl)[2].toLowerCase()} priority"` : ' disabled'}>${txt}</button>`;
    drawer(`<div class="dr-head"><div class="dr-icon" style="background:${c.color}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="5" y="5" width="14" height="14" rx="2"/><rect x="9" y="9" width="6" height="6"/></svg></div>
        <div class="dr-title"><h3>${esc(m.fn || m.name)}</h3><div>${esc(m.name)} &middot; PID ${pid}${m.role ? ' &middot; ' + esc(m.role) : ''}</div></div></div>
      <div class="dr-body">
        ${m.d ? `<div class="dr-what">${esc(m.d)}</div>` : ''}
        <div class="flags" style="margin-top:8px">${tag(SAFE[m.safe] || SAFE.unknown)}${(m.flags || []).filter(f => FLAG[f]).map(f => tag(FLAG[f])).join('')}</div>
        <div class="dr-hint">${esc(S.hello.safety[m.safe] || '')}</div>
        <div class="dr-sec"><div class="dr-stats"><div><b>${row ? row[3].toFixed(1) + '%' : '-'}</b><span>CPU</span></div><div><b>${row ? fmtB(row[4]) : '-'}</b><span>RAM</span></div><div><b>${row ? row[6] : '-'}</b><span>THREADS</span></div>
          <div><b>${ago(m.ct)}</b><span>RUNNING FOR</span></div><div><b>${pi >= 0 ? PRIO[pi][2] : '-'}</b><span>PRIORITY</span></div><div><b>${conns.length}</b><span>CONNECTIONS</span></div></div></div>
        <div class="dr-acts">${pbtn('lower', down, '&#9660; LOWER PRIORITY')}${pbtn('raise', up, '&#9650; RAISE PRIORITY')}<button class="btn danger" data-dp="kill"${m.safe === 'crit' ? ' disabled' : ''}>END IT</button>${m.exe ? '<button class="btn" data-dp="reveal">SHOW FILE</button>' : ''}</div>
        <div class="dr-hint">Priority lasts until the program closes: Windows starts it at its usual level again next time.</div>
        ${fixBtns('proc:' + pid, fixes)}
        <div class="dr-sec"><h4>WHO MADE IT</h4><div class="kv"><span class="k">COMPANY</span><span class="v">${esc(m.co || '-')}</span><span class="k">PRODUCT</span><span class="v">${esc(m.prod || m.fd || '-')}</span><span class="k">USER</span><span class="v">${esc(m.user || '-')}</span></div></div>
        ${m.exe ? `<div class="dr-sec"><h4>FILE</h4><div class="dr-code">${esc(m.exe)}</div></div>` : ''}
        ${d.cmd ? `<div class="dr-sec"><h4>COMMAND LINE</h4><div class="dr-code">${esc(d.cmd)}</div></div>` : ''}
        ${(m.svcs || []).length ? `<div class="dr-sec"><h4>SERVICES IT RUNS</h4><div class="dr-list">${m.svcs.map(s => `<div><b>${esc(s.n)}</b> - ${esc(s.d)}${s.acct ? ` <span class="muted">as ${esc(s.acct)}</span>` : ''}</div>`).join('')}</div></div>` : ''}
        <div class="dr-sec"><h4>STARTED BY</h4><div class="dr-list">${(d.parents || []).map(p => `<div class="clickable" data-pp="${p[0]}">${esc(p[2] || p[1])} <span class="muted">${esc(p[1])} &middot; PID ${p[0]}</span></div>`).join('') || '<div class="muted">nothing still running</div>'}</div></div>
        ${(d.children || []).length ? `<div class="dr-sec"><h4>IT STARTED (${d.children.length})</h4><div class="dr-list">${d.children.slice(0, 30).map(p => `<div class="clickable" data-pp="${p[0]}">${esc(p[1])} <span class="muted">PID ${p[0]} &middot; ${p[2]}% CPU</span></div>`).join('')}</div></div>` : ''}
        ${(d.listen || []).length ? `<div class="dr-sec"><h4>DOORS IT OPENED</h4><div class="dr-list">${d.listen.map(l => `<div>${l[1] === 'T' ? 'TCP' : 'UDP'} <b>${l[3]}</b> on ${esc(l[2])} <span class="muted">${esc(svcName(l[3], m.name) || '')}</span></div>`).join('')}</div></div>` : ''}
        ${conns.length ? `<div class="dr-sec"><h4>TALKING TO</h4><div class="dr-list">${conns.slice(0, 40).map(x => `<div><span class="${x[6] === 'in' ? 'dir-in' : 'dir-out'}">${x[6] === 'in' ? '&larr;' : '&rarr;'}</span> ${esc(x[8] || x[3])}:${x[4]} ${pill((SCOPE[x[7]] || SCOPE.net)[0], (SCOPE[x[7]] || SCOPE.net)[1])}</div>`).join('')}</div></div>` : ''}
      </div>`, 'proc:' + pid);
    const dr = $('#drawer');
    dr.onclick = e => {
      if (e.target.closest('.dr-x')) return drawerClose();
      const b = e.target.closest('[data-dp]');
      if (b) {
        const a = b.dataset.dp;
        if (a === 'lower' || a === 'raise') return act({ action: 'priority', pid, ct: meta(pid).ct, level: b.dataset.level }, false, b).then(j => { if (j.ok) openProc(pid); });
        return a === 'kill' ? endProc(pid) : act({ action: 'reveal', pid });
      }
      const pp = e.target.closest('[data-pp]');
      if (pp) openProc(+pp.dataset.pp);
    };
  }
  window.openProc = openProc;
})();
