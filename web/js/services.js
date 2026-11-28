/* FULL SIGHT - SERVICES: the Service Advisor. Answer a few questions about how you use this PC; it suggests which
   Windows services can go. Gentle by default (stop + Manual), Disabled only for ones that keep coming back. */
'use strict';
(() => {
  const V = { d: null, loaded: 0 };
  const VERD = { off: ['warn', 'SWITCH OFF'], optional: ['info', 'OPTIONAL'], back: ['crit', 'CAME BACK'], ask: ['', 'ANSWER FIRST'], keep: ['good', 'YOU USE IT'], done: ['good', 'OFF'] };
  tab('svc', {
    html: `<div class="grid">
      <section class="panel span12"><div class="ph"><h2>HOW YOU USE THIS PC</h2><span class="ph-sub">your answers decide what's safe to switch off - change them any time</span></div><div class="qs" id="sv-qs"></div></section>
      <section class="panel span12"><div class="ph"><h2>SERVICE ADVISOR</h2><span class="ph-sub" id="sv-sub"></span><div class="ph-r"><button class="btn go sm" id="sv-all" hidden></button><button class="link" id="sv-reload">REFRESH</button></div></div>
        <div class="statrow" id="sv-stats"></div><div id="sv-body"></div></section></div>`,
    init(el) {
      $('#sv-reload').onclick = load;
      $('#sv-all').onclick = allOff;
      el.addEventListener('click', e => {
        const q = e.target.closest('[data-q]');
        if (q) { const v = q.dataset.v; act({ action: 'profile', key: q.dataset.q, value: v === 'y' ? true : v === 'n' ? false : null }, true).then(load); }
        const g = e.target.closest('[data-goch]');
        if (g) go('changes');
      });
    },
    show() { load(); },
    render() { if (Date.now() - V.loaded > 20000) load(); },
  });
  async function load() {
    try { V.d = await api('/api/advisor'); V.loaded = Date.now(); draw(); } catch (e) { $('#sv-body').innerHTML = `<div class="empty">The engine is still sweeping services... (${esc(e.message)})</div>`; }
  }
  const ram = it => it.ram && !it.shared ? fmtB(it.ram) : it.ram ? `${fmtB(it.ram)} (shared)` : '-';
  function card(it) {
    const v = VERD[it.verdict] || VERD.optional;
    const q = it.need && V.d.questions.find(x => x.id === it.need);
    const ev = [
      it.state === 'running' ? pill('warn', 'RUNNING') : pill('', 'STOPPED'),
      pill('info', 'START: ' + esc(it.start).toUpperCase()),
      it.ram ? `<span class="tag">RAM ${ram(it)}</span>` : '',
      ...it.ports.map(p => `<span class="tag ${p[2] === 'local' ? '' : 'warn'}" data-tip="${p[2] === 'local' ? 'this PC only' : 'reachable from your network'}">${p[0] === 'T' ? 'TCP' : 'UDP'} ${p[1]}</span>`),
      it.trigger ? `<span class="tag" data-tip="Windows can wake this service on demand (trigger start) - that's how some come back after Manual">WAKES ON DEMAND</span>` : '',
      it.dependents.length ? `<span class="tag" data-tip="Needs this service: ${esc(it.dependents.join(', '))}">${it.dependents.length} DEPEND ON IT</span>` : '',
    ].join('');
    return `<div class="card sugg-${it.verdict === 'keep' || it.verdict === 'done' ? 'keep' : it.verdict === 'ask' ? 'ask' : 'off'}${it.verdict === 'done' ? ' done' : ''}">
      <div class="ct"><span class="cn" data-tip="${esc(it.name)}">${esc(it.display)}</span>${pill(v[0], v[1])}</div>
      <div class="cs">${esc(it.name)} &middot; ${esc(it.group)}</div>
      <div class="cd">${esc(it.what)}</div>
      <div class="cd"><span class="muted">Without it:</span> ${esc(it.lose)}</div>
      <div class="ce">${ev}</div>
      ${it.verdict === 'ask' && q ? `<div class="hint">Answer &ldquo;${esc(q.q)}&rdquo; above to decide.</div>` : ''}
      ${it.verdict === 'keep' ? '<div class="hint">You said you use this - leaving it alone.</div>' : ''}
      ${it.verdict === 'done' && it.changed ? '<div class="hint">Switched off by Full Sight - <a href="#" data-goch>undo in CHANGES</a>.</div>' : ''}
      ${fixBtns('svc:' + it.name, it.fixes, null, 2)}</div>`;
  }
  function draw() {
    const d = V.d;
    if (!d) return;
    $('#sv-qs').innerHTML = d.questions.map(q => `<div class="q${q.a == null ? ' unanswered' : ''}"><span>${esc(q.q)}</span><div class="seg">
      <button data-q="${q.id}" data-v="y" class="${q.a === true ? 'on' : ''}">YES</button><button data-q="${q.id}" data-v="n" class="${q.a === false ? 'on' : ''}">NO</button><button data-q="${q.id}" data-v="u" class="${q.a == null ? 'on' : ''}" data-tip="Not sure - Full Sight won't touch these">?</button></div></div>`).join('');
    const by = v => d.items.filter(x => x.verdict === v);
    const sugg = [...by('back'), ...by('off'), ...by('optional')];
    const free = sugg.filter(x => x.state === 'running' && !x.shared).reduce((a, x) => a + (x.ram || 0), 0);
    const doors = sugg.reduce((a, x) => a + x.ports.filter(p => p[2] !== 'local').length, 0);
    $('#sv-sub').textContent = `${d.running} of ${d.total} services running`;
    $('#sv-stats').innerHTML = [[sugg.length, 'SUGGESTIONS'], [fmtB(free), 'RAM THEY USE'], [doors, 'DOORS THEY OPEN'], [by('ask').length, 'NEED AN ANSWER'], [by('done').length, 'ALREADY OFF']]
      .map(([b, s]) => `<div class="stat"><b>${b}</b><span>${s}</span></div>`).join('');
    const auto = sugg.filter(x => x.fixes.length && x.risk === 'safe' && x.verdict !== 'optional');
    const all = $('#sv-all');
    all.hidden = !auto.length;
    all.textContent = `SWITCH OFF ALL ${auto.length} SUGGESTED (GENTLY)`;
    const sec = (title, list, hint) => list.length ? `<h4 class="lt-h">${title} (${list.length})${hint ? ` <span class="muted" style="letter-spacing:0;font-weight:400">- ${hint}</span>` : ''}</h4><div class="cards">${list.map(card).join('')}</div>` : '';
    $('#sv-body').innerHTML = sec('CAME BACK AFTER YOU SWITCHED THEM OFF', by('back'), 'something keeps starting these; Disabled stops that')
      + sec('SAFE TO SWITCH OFF FOR YOU', by('off'), 'based on your answers')
      + sec('OPTIONAL EXTRAS', by('optional'), 'most home PCs never need these - your call')
      + sec('ANSWER A QUESTION TO DECIDE', by('ask'))
      + sec('ALREADY OFF', by('done'))
      + sec('YOU USE THESE', by('keep'))
      + (d.keep.length ? `<h4 class="lt-h">ALWAYS KEPT</h4><div class="dr-list">${d.keep.map(k => `<div><b>${esc(k.display)}</b> <span class="muted">${esc(k.name)}</span> - ${esc(k.why)}</div>`).join('')}</div>` : '')
      + (!d.admin ? '<div class="hint" style="margin-top:10px">Switching services needs admin - start Full Sight with FullSight.bat and click Yes.</div>' : '');
  }
  async function allOff() {
    const list = V.d.items.filter(x => ['back', 'off'].includes(x.verdict) && x.fixes.length && x.risk === 'safe');
    const ok = await confirmBox(`Switch off ${list.length} services?`, `<p>Each one is stopped and set to Manual (or Disabled if it came back). Every change is backed up and listed in CHANGES with an UNDO button.</p>
      <div class="plan-list">${list.map(x => `<div>&#9881; <b>${esc(x.display)}</b> <span class="muted">- you lose: ${esc(x.lose)}</span></div>`).join('')}</div>
      <div class="facts">${pill('good', 'SAFE')} ${pill('info', '&#8630; ONE-CLICK UNDO')} ${isAdmin() ? pill('good', 'ADMIN &#10003;') : pill('crit', 'NEEDS ADMIN')}</div>`, 'SWITCH THEM OFF', 'go');
    if (!ok) return;
    let good = 0, bad = [];
    for (const x of list) {
      const r = await runFix(x.fixes[0], null, true);
      if (r && r.ok) good++; else bad.push(x.display + ': ' + (r ? r.msg : 'failed'));
    }
    toast(`${good} switched off${bad.length ? `, ${bad.length} didn't: ${bad[0]}` : ''}.`, !bad.length, 9000);
    load();
  }
})();
