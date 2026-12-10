/* FULL SIGHT - CHANGES: THEN AND NOW (this PC when Full Sight first measured it, this PC now, and a report to save:
   engine/report.py says what is measured), then everything Full Sight ever changed on this PC, newest first, each with
   one-click undo. */
'use strict';
(() => {
  const C = { items: [], filter: 'all', loaded: 0, rp: null, rpAt: 0 };
  const OPN = { svc_start: 'Service', svc_delete: 'Service removed', fw_block: 'Firewall block', firewall_on: 'Firewall', reg_set: 'Setting', netbios_off: 'NetBIOS',
    net_category: 'Network type', startup_toggle: 'Startup item', task_toggle: 'Scheduled task', task_delete: 'Task removed', quarantine: 'Quarantine', temp_clean: 'Temp clean-up',
    uninstall: 'Uninstall', guest_off: 'Guest account', autologon_off: 'Auto sign-in', winlogon_reset: 'Sign-in shell', ifeo_clear: 'Backdoor hooks', smb1_off: 'SMBv1',
    perf_rebuild: 'Perf counters', mmagent: 'Memory manager', fortress: 'Fortress', cache_clean: 'Cache clean-up', quarantine_empty: 'Quarantine emptied',
    feature_on: 'Windows feature', power_plan: 'Power plan', reg_user: 'Your setting', scan_file: 'Scan', vt_lookup: 'VirusTotal' };
  tab('changes', {
    html: `<section class="panel"><div class="ph"><h2>THEN AND NOW</h2><span class="ph-sub" id="rp-sub">this PC when Full Sight first measured it, and now</span>
        <div class="ph-r"><button class="btn sm go" id="rp-save">SAVE REPORT</button><button class="link" id="rp-restart">NEW STARTING POINT</button></div></div>
        <div id="rp-body"><div class="empty">Measuring...</div></div></section>
      <section class="panel"><div class="ph"><h2>CHANGES</h2><span class="ph-sub" id="ch-sub"></span><div class="ph-r">
        <div class="seg" id="ch-f"><button data-f="all" class="on">ALL</button><button data-f="applied">IN EFFECT</button><button data-f="undone">UNDONE</button></div>
        <button class="link" id="ch-reload">REFRESH</button></div></div>
      <div class="hint" style="margin:-4px 0 10px">Full Sight backs up before every change (registry exports and task copies live in data/backups). UNDO puts things back the way they were.</div>
      <div class="changes" id="ch-list"></div></section>`,
    init(el) {
      $('#ch-f').onclick = e => { const b = e.target.closest('button'); if (!b) return; C.filter = b.dataset.f; $$('#ch-f button').forEach(x => x.classList.toggle('on', x === b)); list(); };
      $('#ch-reload').onclick = load;
      $('#rp-save').onclick = () => act({ action: 'report_save', label: 'Writing the report' });
      $('#rp-restart').onclick = async () => {
        const fresh = !(C.rp && C.rp.first);
        if (!fresh && !await confirmBox('Start measuring from now?', '<p>Full Sight measures this PC now, and THEN becomes today. Use it after a Windows reinstall, or to measure a new round of fixes. The changes in CHANGES stay as they are.</p>', 'START FROM NOW', 'go')) return;
        await act({ action: 'report_restart', label: 'Measuring this PC' });
        loadReport(true);
      };
      el.addEventListener('click', async e => {
        const b = e.target.closest('[data-undo]');
        if (!b) return;
        const it = C.items.find(x => x.id === b.dataset.undo);
        if (!it) return;
        const ok = await confirmBox('Undo this change?', `<p><b>${esc(it.label)}</b></p><p class="hint">${esc(it.note || 'Full Sight puts it back the way it was before.')}</p>`, 'UNDO', 'go');
        if (ok) { await act({ action: 'undo', id: it.id }); load(); }
      });
    },
    show() { load(); loadReport(); },
    render(t) { if (Date.now() - C.loaded > 20000) load(); if (Date.now() - C.rpAt > 60000) loadReport(); },
  });
  async function loadReport(force) {
    if (!force && Date.now() - C.rpAt < 3000) return;
    C.rpAt = Date.now();
    try { C.rp = await api('/api/report'); drawReport(); } catch (e) { /* the next tick tries again */ }
  }
  function drawReport() {
    const r = C.rp, el = $('#rp-body');
    if (!r || !el) return;
    $('#rp-save').disabled = !r.first;
    $('#rp-restart').textContent = r.first ? 'NEW STARTING POINT' : 'MEASURE NOW';
    if (!r.first) {
      $('#rp-sub').textContent = 'the first measurement comes a few minutes after Full Sight starts';
      el.innerHTML = '<div class="empty">Full Sight measures this PC once its first sweep is done, a few minutes after it starts. That measurement is THEN, for good. MEASURE NOW takes it straight away.</div>';
      return;
    }
    const better = r.rows.filter(x => x.better === true).length, worse = r.rows.filter(x => x.better === false).length;
    $('#rp-sub').textContent = `then: ${day(r.first.t)} · now: ${day(r.now.t)} ${hm(r.now.t)}`;
    const fc = r.changes.first_t && r.changes.first_t < r.first.t - 3600
      ? ` Full Sight first changed something here on ${day(r.changes.first_t)}, before it began measuring.` : '';
    el.innerHTML = `<div class="rp-sum">${pill(better ? 'good' : '', better + ' BETTER')} ${pill(worse ? 'warn' : '', worse + ' WORSE')}
        <span class="muted">${r.changes.in_effect} change${r.changes.in_effect === 1 ? '' : 's'} in effect, ${r.changes.undone} undone.${esc(fc)}</span></div>
      <table class="rp"><thead><tr><th></th><th>THEN</th><th>NOW</th><th></th></tr></thead><tbody>${r.rows.map(x => `<tr>
        <td>${esc(x.label)}</td><td class="mono">${esc(x.then)}</td><td class="mono">${esc(x.now)}</td>
        <td class="${x.better === true ? 'rp-good' : x.better === false ? 'rp-bad' : 'muted'}">${x.better === true ? '&#9650; ' : x.better === false ? '&#9660; ' : ''}${esc(x.change)}</td></tr>`).join('')}</tbody></table>
      <div class="hint" style="margin-top:8px">Typical values are averages over ${r.basis.now === '24h' ? 'the last 24 hours' : 'the last few minutes (RECORDS fills in a day)'}, so they depend on what the PC was doing. Start-up time is Windows' own measurement of the last boot, and needs admin. SAVE REPORT writes all of this, and what Full Sight changed, to one file in <b>${esc(r.folder)}</b>, to print or send.</div>`;
  }
  async function load() {
    try { const d = await api('/api/changes'); C.items = d.items || []; C.admin = d.admin; C.loaded = Date.now(); list(); } catch (e) { /* retry on the next tick */ }
  }
  function list() {
    const L = C.items.filter(x => C.filter === 'all' || x.status === C.filter || (C.filter === 'undone' && x.status === 'emptied'));
    const on = C.items.filter(x => x.status === 'applied').length;
    $('#ch-sub').textContent = `${C.items.length} change${C.items.length === 1 ? '' : 's'} · ${on} still in effect`;
    let lastDay = '';
    $('#ch-list').innerHTML = L.map(x => {
      const d = day(x.t), head = d !== lastDay ? `<div class="ch-day">${esc(d)}</div>` : '';
      lastDay = d;
      const undone = x.status !== 'applied';
      return head + `<div class="ch-row${undone ? ' undone' : ''}"><span class="ch-t">${hm(x.t)}</span><span class="ch-op">${esc(OPN[x.op] || x.op)}</span>
        <div class="ch-m"><b>${esc(x.label)}</b>${x.target ? `<div class="muted mono trunc" data-tip="${esc(x.target)}">${esc(x.target)}</div>` : ''}${x.note ? `<div class="hint">${esc(x.note)}</div>` : ''}</div>
        <span class="ch-s">${x.status === 'emptied' ? pill('warn', 'DELETED FOR GOOD ' + (x.emptied_t ? hm(x.emptied_t) : '')) : undone ? pill('', 'UNDONE ' + (x.undone_t ? hm(x.undone_t) : '')) : pill('good', 'IN EFFECT')}${x.restart && !undone ? ' ' + pill('warn', 'RESTART') : ''}</span>
        <span>${!undone && x.undo ? `<button class="btn xs" data-undo="${esc(x.id)}">&#8630; UNDO</button>` : !undone ? '<span class="muted" data-tip="This one can\'t be reversed automatically">one-way</span>' : ''}</span></div>`;
    }).join('') || '<div class="empty">Nothing yet. Every fix you apply shows up here with an UNDO button.</div>';
  }
})();
