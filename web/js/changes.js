/* FULL SIGHT - CHANGES: everything Full Sight ever changed on this PC, newest first, each with one-click undo. */
'use strict';
(() => {
  const C = { items: [], filter: 'all', loaded: 0 };
  const OPN = { svc_start: 'Service', svc_delete: 'Service removed', fw_block: 'Firewall block', firewall_on: 'Firewall', reg_set: 'Setting', netbios_off: 'NetBIOS',
    net_category: 'Network type', startup_toggle: 'Startup item', task_toggle: 'Scheduled task', task_delete: 'Task removed', quarantine: 'Quarantine', temp_clean: 'Temp clean-up',
    uninstall: 'Uninstall', guest_off: 'Guest account', autologon_off: 'Auto sign-in', winlogon_reset: 'Sign-in shell', ifeo_clear: 'Backdoor hooks', smb1_off: 'SMBv1',
    perf_rebuild: 'Perf counters', mmagent: 'Memory manager', fortress: 'Fortress', cache_clean: 'Cache clean-up', quarantine_empty: 'Quarantine emptied',
    feature_on: 'Windows feature', power_plan: 'Power plan', reg_user: 'Your setting', scan_file: 'Scan', vt_lookup: 'VirusTotal' };
  tab('changes', {
    html: `<section class="panel"><div class="ph"><h2>CHANGES</h2><span class="ph-sub" id="ch-sub"></span><div class="ph-r">
        <div class="seg" id="ch-f"><button data-f="all" class="on">ALL</button><button data-f="applied">IN EFFECT</button><button data-f="undone">UNDONE</button></div>
        <button class="link" id="ch-reload">REFRESH</button></div></div>
      <div class="hint" style="margin:-4px 0 10px">Full Sight backs up before every change (registry exports and task copies live in data/backups). UNDO puts things back the way they were.</div>
      <div class="changes" id="ch-list"></div></section>`,
    init(el) {
      $('#ch-f').onclick = e => { const b = e.target.closest('button'); if (!b) return; C.filter = b.dataset.f; $$('#ch-f button').forEach(x => x.classList.toggle('on', x === b)); list(); };
      $('#ch-reload').onclick = load;
      el.addEventListener('click', async e => {
        const b = e.target.closest('[data-undo]');
        if (!b) return;
        const it = C.items.find(x => x.id === b.dataset.undo);
        if (!it) return;
        const ok = await confirmBox('Undo this change?', `<p><b>${esc(it.label)}</b></p><p class="hint">${esc(it.note || 'Full Sight puts it back the way it was before.')}</p>`, 'UNDO', 'go');
        if (ok) { await act({ action: 'undo', id: it.id }); load(); }
      });
    },
    show() { load(); },
    render(t) { if (Date.now() - C.loaded > 20000) load(); },
  });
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
