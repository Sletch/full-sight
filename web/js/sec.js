/* FULL SIGHT - SECURITY: alerts with fix buttons, the posture checklist, what starts with Windows, scheduled tasks,
   SSH and accounts. One section at a time (no endless scrolling). */
'use strict';
(() => {
  const X = { sec: localStorage.getItem('fs.sec') || 'alerts', sig: '', snz: [], q: '' };
  const SECS = [['alerts', 'ALERTS'], ['posture', 'POSTURE'], ['startup', 'STARTUP'], ['tasks', 'TASKS'], ['services', 'SERVICES'], ['ssh', 'SSH & ACCOUNTS']];
  tab('sec', {
    html: `<div class="subnav" id="se-nav">${SECS.map(([k, l]) => `<button data-s="${k}">${l}<span class="sn-n" id="se-n-${k}"></span></button>`).join('')}
        <input id="se-q" type="search" placeholder="Filter... ( / )" style="margin-left:auto;width:220px"></div>
      <div id="se-body"></div>`,
    init(el) {
      $('#se-nav').onclick = e => { const b = e.target.closest('button[data-s]'); if (b) { X.sec = b.dataset.s; localStorage.setItem('fs.sec', X.sec); X.sig = ''; draw(); } };
      $('#se-q').oninput = e => { X.q = e.target.value.toLowerCase(); X.sig = ''; draw(); };
      el.addEventListener('click', e => {
        const u = e.target.closest('[data-unsnz]');
        if (u) act({ action: 'unsnooze', aid: u.dataset.unsnz || null }).then(loadSnz);
        if (e.target.closest('#se-lower')) lowerThreat();
        if (e.target.closest('#se-rescan')) act({ action: 'rescan' });
      });
    },
    show() { loadSnz(); X.sig = ''; draw(); },
    render(t) { counts(t); if (X.sec === 'alerts') draw(); },
    slow() { X.sig = ''; counts(S.t); if (X.sec !== 'alerts') draw(); },
  });
  async function loadSnz() { try { X.snz = await api('/api/snoozed'); } catch (e) { X.snz = []; } X.sig = ''; draw(); }
  const hit = (...s) => !X.q || s.join(' ').toLowerCase().includes(X.q);
  function counts(t) {
    const sl = S.slow || {}, P = sl.posture || [];
    const n = { alerts: t ? t.alerts.length : 0, posture: P.filter(c => c.state === 'bad' || c.state === 'warn').length,
      startup: (sl.autoruns || []).filter(a => a.enabled).length, tasks: (sl.tasks || []).filter(x => !/disabled/i.test(x.state || '')).length,
      services: (sl.tp_services || []).filter(s => !s.ms).length, ssh: ((sl.ssh || {}).keys || []).length };
    for (const [k] of SECS) { const e = $('#se-n-' + k); if (e) e.textContent = n[k] || ''; }
    $$('#se-nav button').forEach(b => b.classList.toggle('on', b.dataset.s === X.sec));
  }
  function draw() {
    const body = $('#se-body');
    if (!body || !S.t) return;
    if (X.sec === 'alerts') {
      const sig = alertSig(S.t.alerts) + X.q + X.snz.length;
      if (sig === X.sig || hovered(body)) return;
      X.sig = sig;
      return alerts(body);
    }
    const sig = X.sec + S.slowv + X.q;
    if (sig === X.sig) return;
    X.sig = sig;
    ({ posture, startup, tasks, services, ssh })[X.sec](body);
  }

  function alerts(el) {
    const t = S.t, sc = score(t.alerts), lv = level(sc);
    const list = t.alerts.filter(a => hit(a.title, a.detail, a.kind));
    const by = k => t.alerts.filter(a => a.kind === k).length;
    el.innerHTML = `<div class="grid"><div class="col span8"><section class="panel"><div class="ph"><h2>ACTIVE ALERTS</h2><div class="ph-r"><button class="link" id="se-rescan">RESCAN</button></div></div>
        <div class="alerts" style="max-height:none">${alertsHtml(list, 4)}</div></section></div>
      <div class="col span4">
        <section class="panel"><div class="ph"><h2>THREAT</h2></div><div class="threat-big lv${lv + 1}"><b style="color:${LV[lv][1]}">${LV[lv][0]}</b><span>${lv + 1}/5 &middot; score ${sc}</span></div>
          <div class="hint">high alert = 6 points, medium = 3, low = 1. CALM 0 &middot; GUARDED up to 4 &middot; ELEVATED up to 9 &middot; HIGH up to 15 &middot; SEVERE above.</div>
          <div class="dr-acts"><button class="btn lower" id="se-lower"${lv ? '' : ' disabled'}>LOWER THREAT &#9660;</button></div>
          <div class="kv" style="margin-top:10px"><span class="k">SECURITY</span><span class="v">${by('sec')}</span><span class="k">PERFORMANCE</span><span class="v">${by('perf')}</span><span class="k">NETWORK</span><span class="v">${by('net')}</span></div></section>
        <section class="panel"><div class="ph"><h2>SNOOZED</h2>${X.snz.length ? '<button class="link" data-unsnz="">WAKE ALL</button>' : ''}</div>
          ${X.snz.length ? `<div class="dr-list">${X.snz.map(z => `<div class="wl-row"><span>${pill((SEVP[z.sev] || SEVP.low)[0], (SEVP[z.sev] || SEVP.low)[1])} ${esc(z.title)} <span class="muted">until ${when(z.until)}</span></span><button class="link" data-unsnz="${esc(z.id)}">WAKE</button></div>`).join('')}</div>`
            : '<div class="hint">Nothing snoozed. SNOOZE on an alert stops it counting for a while.</div>'}</section>
      </div></div>`;
  }

  function posture(el) {
    const ORD = { bad: 0, warn: 1, info: 2, good: 3 }, PI = { good: '&#10003;', warn: '!', bad: '&#10007;', info: 'i' };
    const P = ((S.slow || {}).posture || []).filter(c => hit(c.label, c.detail)).sort((a, b) => (ORD[a.state] ?? 4) - (ORD[b.state] ?? 4));
    const n = s => P.filter(c => c.state === s).length;
    el.innerHTML = `<section class="panel"><div class="ph"><h2>SECURITY POSTURE</h2><span class="ph-sub">${n('bad')} problems &middot; ${n('warn')} warnings &middot; ${n('good')} OK</span></div>
      <div class="posture-grid">${P.map(c => `<div class="pcheck ${esc(c.state)}"><div class="pi">${PI[c.state] || '&middot;'}</div><div><div class="pl">${esc(c.label)}</div><div class="pd">${esc(c.detail)}</div>
        ${c.fix && c.state !== 'good' ? `<div class="pf">FIX &rsaquo; ${esc(c.fix)}</div>` : ''}${c.state !== 'good' ? fixBtns('pos:' + c.id, c.fixes, 'pos:' + c.id) : ''}</div></div>`).join('') || '<div class="empty">sweeping...</div>'}</div></section>`;
  }

  function startup(el) {
    const A = ((S.slow || {}).autoruns || []).filter(a => hit(a.name, a.cmd, a.where, a.pub));
    const on = A.filter(a => a.enabled).length;
    el.innerHTML = `<section class="panel"><div class="ph"><h2>STARTS WITH WINDOWS</h2><span class="ph-sub">${on} on &middot; ${A.length - on} off &middot; fewer = faster boot</span>
        <button class="link" data-go2="rec">BOOT RECORDS &rsaquo;</button></div>
      <div class="tablewrap"><table class="tbl"><thead><tr><th>NAME</th><th>FROM</th><th>PUBLISHER</th><th>RUNS</th><th>STATE</th><th></th></tr></thead><tbody>${A.map(a => `<tr class="${(a.flags || []).length ? 'flag' : ''}">
        <td><b>${esc(a.name)}</b>${(a.flags || []).map(f => ' ' + tag(['warn', esc(f.toUpperCase())])).join('')}</td><td class="ink2">${esc(a.where)}</td><td class="ink2">${esc(a.pub || '-')}</td>
        <td><div class="trunc mono" style="max-width:380px" data-tip="${esc(a.cmd)}">${esc(a.cmd)}</div></td><td>${a.enabled ? pill('warn', 'ON') : pill('', 'OFF')}</td>
        <td>${fixBtns('auto:' + a.where + ':' + a.name, a.fixes, null, 1) || '<span class="muted" data-tip="Not a Run key or Startup folder entry - Full Sight leaves it alone">-</span>'}</td></tr>`).join('')}</tbody></table></div></section>`;
    el.querySelector('[data-go2]').onclick = () => go('rec');
  }

  function tasks(el) {
    const T = (S.slow || {}).tasks;
    if (!T) { el.innerHTML = '<section class="panel"><div class="empty">Reading the Task Scheduler...</div></section>'; return; }
    const L = T.filter(x => hit(x.name, x.run, x.author));
    el.innerHTML = `<section class="panel"><div class="ph"><h2>SCHEDULED TASKS</h2><span class="ph-sub">${L.length} not made by Microsoft</span></div>
      <div class="tablewrap"><table class="tbl"><thead><tr><th>TASK</th><th>RUNS</th><th>AS</th><th>LAST RUN</th><th>NEXT</th><th>STATE</th><th></th></tr></thead><tbody>${L.map(x => `<tr class="${(x.flags || []).length ? 'flag' : ''}">
        <td><b>${esc(x.name)}</b>${(x.flags || []).map(f => ' ' + tag(['warn', esc(f.toUpperCase())])).join('')}<div class="muted">${esc(x.author || '')}</div></td>
        <td><div class="trunc mono" style="max-width:340px" data-tip="${esc(x.run)}">${esc(x.run)}</div></td><td class="ink2">${esc(x.as || '')}</td>
        <td class="ink2">${esc(x.last || '-')}</td><td class="ink2">${esc(x.next || '-')}</td><td>${/disabled/i.test(x.state || '') ? pill('', 'OFF') : pill('info', esc(x.state || '?').toUpperCase())}</td>
        <td>${fixBtns('task:' + x.name, x.fixes, null, 1)}</td></tr>`).join('')}</tbody></table></div></section>`;
  }

  function services(el) {
    const L = ((S.slow || {}).tp_services || []).filter(s => hit(s.name, s.display, s.exe, s.pub));
    el.innerHTML = `<section class="panel"><div class="ph"><h2>AUTO-START SERVICES</h2><span class="ph-sub">${L.filter(s => !s.ms).length} third-party &middot; the SERVICES tab says which ones you can switch off</span>
        <button class="link" data-go2="svc">SERVICE ADVISOR &rsaquo;</button></div>
      <div class="tablewrap"><table class="tbl"><thead><tr><th>SERVICE</th><th>PUBLISHER</th><th>FILE</th><th>RUNS AS</th><th>STATE</th></tr></thead><tbody>${L.map(s => `<tr class="${(s.flags || []).length ? 'flag' : ''}">
        <td><b>${esc(s.display)}</b><div class="muted mono">${esc(s.name)}</div></td><td class="ink2">${esc(s.pub || '-')}${s.ms ? ' ' + tag(['info', 'MICROSOFT']) : ''}</td>
        <td><div class="trunc mono" style="max-width:360px" data-tip="${esc(s.exe)}">${esc(s.exe)}</div></td><td class="ink2">${esc(s.account)}</td>
        <td>${/run/i.test(s.state) ? pill('warn', 'RUNNING') : pill('', esc(s.state).toUpperCase())}${s.delayed ? ' ' + tag(['info', 'DELAYED']) : ''}</td></tr>`).join('')}</tbody></table></div></section>`;
    el.querySelector('[data-go2]').onclick = () => go('svc');
  }

  function ssh(el) {
    const sl = S.slow || {}, inv = sl.ssh || {}, W = {};
    (sl.watched || []).forEach(w => { W[w.name.toLowerCase()] = w; });
    const keys = inv.keys || [], unenc = keys.filter(k => k.private && k.private.encrypted === false).length;
    const auth = (inv.authorized || []).length + ((inv.server || {}).admin_keys || []).length;
    const live = S.t.conns.filter(c => c[5] === 'ESTABLISHED' && (c[2] === 22 || c[4] === 22)).length;
    const svc = w => !w || w.state === 'absent' ? ['#0ca30c', 'Not installed'] : /run/i.test(w.state) ? ['#fab219', 'Running'] : ['#0ca30c', 'Off (' + esc(w.start || w.state) + ')'];
    const card = (k, col, v, s) => `<div class="scard"><div class="k">${k}</div><div class="v"><span class="dot" style="background:${col}"></span> ${v}</div><div class="s">${s}</div></div>`;
    const a = svc(W.sshd), g = svc(W['ssh-agent']);
    const acc = (sl.accounts || []).filter(x => hit(x.name, x.full, x.comment));
    el.innerHTML = `<div class="grid"><section class="panel span12"><div class="ph"><h2>SSH</h2><span class="ph-sub">keys are checked by their header only - Full Sight never reads key contents</span></div>
        <div class="ssh-cards" style="grid-template-columns:repeat(6,minmax(0,1fr))">${card('SSH SERVER', a[0], a[1], 'lets other machines log in here') + card('SSH AGENT', g[1] === 'Running' ? '#38d6f5' : g[0], g[1], 'holds unlocked keys in memory')
          + card('YOUR KEYS', unenc ? '#d03b3b' : '#0ca30c', keys.length, unenc ? `${unenc} with NO passphrase` : 'all passphrase-protected')
          + card('CAN LOG IN HERE', auth ? '#fab219' : '#0ca30c', auth, 'authorized keys on this PC') + card('KNOWN HOSTS', '#38d6f5', inv.known_hosts || 0, 'servers you have connected to')
          + card('LIVE NOW', live ? '#fab219' : '#0ca30c', live, 'SSH connections')}</div>
        ${keys.length ? `<div class="dr-list" style="margin-top:10px">${keys.map(k => `<div class="keyrow"><div class="ki">&#128273;</div><div><div class="kn">${esc(k.file || '')}</div><div class="kd">${esc(k.type || '')} ${esc(k.fp || '')}</div></div>
          <div>${k.private && k.private.encrypted === false ? pill('crit', 'NO PASSPHRASE') : k.private && k.private.encrypted ? pill('good', 'PROTECTED') : k.private ? pill('info', 'UNKNOWN') : pill('info', 'PUBLIC ONLY')}</div></div>`).join('')}</div>` : ''}</section>
      <section class="panel span12"><div class="ph"><h2>ACCOUNTS ON THIS PC</h2><span class="ph-sub">${acc.filter(x => !x.disabled).length} enabled</span></div>
        <div class="tablewrap"><table class="tbl"><thead><tr><th>ACCOUNT</th><th>TYPE</th><th>PASSWORD</th><th class="num">LOGONS</th><th>LAST LOGON</th><th>STATE</th></tr></thead><tbody>${acc.map(x => `<tr>
          <td><b>${esc(x.name)}</b> <span class="muted">${esc(x.full || '')}</span></td><td>${x.admin ? pill('warn', 'ADMIN') : x.guest ? pill('', 'GUEST') : pill('info', 'USER')}</td>
          <td>${x.no_pw_needed ? pill('crit', 'NOT NEEDED') : `${x.pw_age_days}d old`}</td><td class="num">${x.logons}</td><td class="ink2">${x.last_logon ? when(x.last_logon) : 'never'}</td>
          <td>${x.disabled ? pill('', 'DISABLED') : x.locked ? pill('crit', 'LOCKED') : pill('good', 'ENABLED')}</td></tr>`).join('')}</tbody></table></div></section></div>`;
  }
})();
