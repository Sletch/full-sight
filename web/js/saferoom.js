/* FULL SIGHT - SAFE ROOM: open sketchy sites in Windows Sandbox - a throwaway Windows inside your Windows.
   Nothing in there can reach your files, logins, clipboard, mic or camera, and it's wiped the moment you close it. */
'use strict';
(() => {
  const R = { d: null, loaded: 0 };
  const SEALED = [
    ['&#128193;', 'Your files', 'not shared - the room has its own empty Windows'],
    ['&#128273;', 'Your logins + passwords', 'not there - its browser starts fresh every time'],
    ['&#128203;', 'Clipboard', 'off - nothing copies in or out'],
    ['&#127908;', 'Microphone + camera', 'off'],
    ['&#128424;', 'Printer', 'off'],
    ['&#128465;', 'When you close it', 'everything inside is deleted - downloads, cookies, malware, all of it'],
    ['&#127760;', 'Internet', 'on (it has to be, to stream) - sites see your normal IP address, Fortress still guards your PC'],
  ];
  tab('safe', {
    html: `<div class="grid"><div class="col span7">
        <section class="panel"><div class="ph"><h2>SAFE ROOM</h2><span class="ph-sub">a throwaway Windows for sketchy sites</span><div class="ph-r" id="sr-open"></div></div>
          <div class="room-box">
            <div class="cd">Paste the address of the site you want - it opens inside a sealed-off Windows (Windows Sandbox). Watch, browse, click whatever;
              when you close the window, the whole room is wiped.</div>
            <form class="room-url" id="sr-form" autocomplete="off"><span>&#128274;</span><input id="sr-url" type="text" placeholder="https://..." spellcheck="false">
              <button class="btn go" id="sr-go" type="submit">OPEN IN SAFE ROOM</button></form>
            <div class="row" style="gap:14px;margin-top:8px"><label class="chk" data-tip="Shares your graphics card with the room: smooth video, slightly less sealed off. Turn off for the strictest room.">
              <input type="checkbox" id="sr-gpu"> smooth video (GPU)</label><button class="link" id="sr-save" type="button">&#9734; SAVE THIS SITE</button></div>
            <div id="sr-msg"></div></div>
          <h4 class="lt-h">YOUR SITES</h4><div class="chips" id="sr-sites"></div></section>
        <section class="panel"><div class="ph"><h2>WHAT'S SEALED OFF</h2></div>
          <div class="cl-list">${SEALED.map(([i, l, d]) => `<div class="doc good"><div class="di">${i}</div><div><div class="dl">${l}</div><div class="dd">${d}</div></div><div></div></div>`).join('')}</div>
          <div class="hint" style="margin-top:8px">Tip: the room's browser forgets everything, so ad-blockers don't stick - add one inside if a site is unbearable; it's gone when you close the room anyway.</div></section></div>
      <div class="col span5"><section class="panel"><div class="ph"><h2>READY?</h2><span class="ph-sub" id="sr-rsub"></span></div>
          <div id="sr-checks" class="cl-list"></div><div id="sr-fix"></div></section>
        <section class="panel"><div class="ph"><h2>HOW IT WORKS</h2></div><div class="cd">Full Sight writes a locked-down sandbox file
          (<span class="mono">data/saferoom.wsb</span>: network on, clipboard/mic/camera/printer off, no shared folders, 4 GB RAM) and asks Windows to open it -
          as you, never as admin. Windows Sandbox is built into Windows 10/11 Pro; it boots in ~20 seconds and only one room can be open at a time.</div></section></div></div>`,
    init(el) {
      $('#sr-form').onsubmit = e => { e.preventDefault(); open($('#sr-url').value); };
      $('#sr-save').onclick = async () => {
        const url = $('#sr-url').value.trim();
        if (!url) return toast('Type an address first.', false);
        const r = await act({ action: 'saferoom_site', add: { url } });
        if (r.ok) load();
      };
      el.addEventListener('click', async e => {
        const x = e.target.closest('[data-rm]');
        if (x) { e.stopPropagation(); await act({ action: 'saferoom_site', remove: x.dataset.rm }, true); return load(); }
        const s = e.target.closest('[data-site]');
        if (s) { $('#sr-url').value = s.dataset.site; open(s.dataset.site); }
      });
    },
    show() { load(); },
    render() { if (Date.now() - R.loaded > (R.d && R.d.probing ? 2500 : 8000)) load(); },
  });
  document.addEventListener('fs:fixed', () => { if (S.tab === 'safe') load(); });

  async function load() {
    try { R.d = await api('/api/saferoom'); R.loaded = Date.now(); draw(); } catch (e) { /* next tick */ }
  }
  async function open(url) {
    if (!url.trim()) return toast('Type an address first.', false);
    const r = await act({ action: 'saferoom_open', url, gpu: $('#sr-gpu').checked }, true);
    $('#sr-msg').innerHTML = `<div class="hint ${r.ok ? '' : 'crit-t'}" style="margin-top:8px">${esc(r.msg || '')}</div>`;
    if (r.ok) load();
  }
  function draw() {
    const d = R.d;
    if (!d) return;
    if (!$('#sr-url').value && d.last) $('#sr-url').value = d.last;
    if (document.activeElement !== $('#sr-gpu')) $('#sr-gpu').checked = d.gpu !== false;
    $('#sr-go').disabled = !d.exe;
    $('#sr-go').dataset.tip = d.exe ? '' : 'Switch on Windows Sandbox first (READY? on the right)';
    $('#sr-open').innerHTML = d.open ? pill('good', '&#9679; A SAFE ROOM IS OPEN') : '';
    $('#sr-sites').innerHTML = d.sites.map(s => `<span class="chip" data-site="${esc(s.url)}" data-tip="Open ${esc(s.url)} in the Safe Room">&#128274; <b>${esc(s.name)}</b>
        <span class="muted" data-rm="${esc(s.url)}" data-tip="Remove">&times;</span></span>`).join('') || '<span class="muted">Save the sites you visit often - one click opens them in a fresh room.</span>';
    $('#sr-rsub').innerHTML = d.probing ? 'checking...' : d.ready ? pill('good', 'READY') : pill('warn', 'ONE STEP LEFT');
    $('#sr-checks').innerHTML = d.checks.map(c => `<div class="doc ${c.ok === true ? 'good' : c.ok === false ? 'bad' : 'info'}"><div class="di">${c.ok === true ? '&#10003;' : c.ok === false ? '&#10007;' : '?'}</div>
        <div><div class="dl">${esc(c.label)}</div><div class="dd">${esc(c.detail)}</div></div><div></div></div>`).join('');
    $('#sr-fix').innerHTML = d.fixes ? `<div style="margin-top:10px">${fixBtns('sr:feature', d.fixes, null, 1)}</div>
        ${d.admin ? '' : '<div class="hint">Switching a Windows feature on needs admin: start Full Sight with FullSight.bat and click Yes.</div>'}`
      : d.installed === 1 && !d.exe ? '<div class="hint warn-t" style="margin-top:8px">Switched on - restart Windows to finish.</div>' : '';
  }
})();
