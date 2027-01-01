/* Zero Asszisztens: dashboard. Minden dinamikus szöveg textContent-tel kerül ki (a térképes forrásból jövő adat nem megbízható),
   soha nem innerHTML-lel. Élő frissítés: SSE (push), tartaléknak 12 mp-es lekérdezés. */
'use strict';
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const NS = 'http://www.w3.org/2000/svg';

  function h(tag, props, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v == null || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'text') el.textContent = v;
      else if (k === 'on') for (const [ev, fn] of Object.entries(v)) el.addEventListener(ev, fn);
      else if (k === 'vars') for (const [n, val] of Object.entries(v)) el.style.setProperty('--' + n, val);
      else if (k === 'value') el.value = v;
      else if (k === 'checked') el.checked = !!v;
      else if (k === 'disabled') el.disabled = !!v;
      else el.setAttribute(k, v === true ? '' : v);
    }
    for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    return el;
  }
  const svg = (tag, attrs) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v); return e; };
  const num = n => (n == null || Number.isNaN(n)) ? '–' : Number(n).toLocaleString('hu-HU');
  const money = n => (n == null ? '–' : Number(n).toLocaleString('hu-HU', { maximumFractionDigits: 0 }) + ' €');
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

  const api = {
    async get(p) {
      const r = await fetch(p, { cache: 'no-store' });
      return r.json();
    },
    async post(p, b) {
      const r = await fetch(p, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Zero': '1' }, body: JSON.stringify(b || {}) });
      return r.json();
    },
    async upload(file) {
      const r = await fetch('/api/file?name=' + encodeURIComponent(file.name), { method: 'POST', headers: { 'X-Zero': '1' }, body: file });
      return r.json();
    },
  };

  const CAPS = { 'leads.search': 'Lead-keresés', 'web.read': 'Weboldal olvasása', 'email.draft': 'Levélírás', 'email.send': 'Levélküldés',
                 'reply.handle': 'Válaszok kezelése', 'meeting.book': 'Meeting-foglalás', 'files.read': 'Fájlok olvasása', 'crm.write': 'Adatok rögzítése' };
  const PERM = [['off', 'Tiltva'], ['approve', 'Jóváhagyással'], ['auto', 'Önállóan']];
  const STATUS = { found: 'Megtalálva', qualified: 'Minősítve', email_found: 'Email megvan', no_email: 'Nincs email', bad_email: 'Hibás email', drafted: 'Levél kész', handed: 'Átadva az AGY-nak',
                   contacted: 'Megkeresve', replied: 'Válaszolt', meeting: 'Meeting', customer: 'Ügyfél', lost: 'Elveszett', rejected: 'Kizárva' };
  const MSTATUS = { requested: 'Kérés', proposed: 'Javasolva', booked: 'Lefoglalva', done: 'Megtartva', canceled: 'Lemondva' };
  const OSTATUS = { draft: 'Jóváhagyásra vár', approved: 'Jóváhagyva', sending: 'Küldés alatt', sent: 'Elküldve', discarded: 'Elvetve', unsure: 'Nem biztos, hogy elment' };
  const ICON = {
    overview: 'M3 12 12 4l9 8M5 10v10h5v-6h4v6h5V10',
    agents: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21c0-4 3.6-7 8-7s8 3 8 7',
    leads: 'M3 5h18l-7 8v6l-4 2v-8z',
    outbox: 'M4 6h16v12H4zM4 7l8 6 8-6',
    meetings: 'M4 6h16v14H4zM8 3v5M16 3v5M4 11h16',
    files: 'M7 3h7l5 5v13H7zM14 3v5h5',
    replies: 'M9 14 4 9l5-5M4 9h10a6 6 0 0 1 6 6v3',
    approvals: 'M12 3l8 3v6c0 4.5-3.2 8-8 9-4.8-1-8-4.5-8-9V6zM9 12l2 2 4-4',
    notes: 'M5 4h14v11l-5 5H5zM14 20v-5h5',
    info: 'M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h7',
    questions: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.4-1 .9-1 1.7M12 17h.01',
    knowledge: 'M5 4h10a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3zM9 8h5M9 12h5',
    integrations: 'M9 7V3M15 7V3M7 7h10v4a5 5 0 0 1-10 0zM12 16v5',
    settings: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19 12l2-1-2-4-2 .6-1.5-1L15 4h-4l-.5 2.6-1.5 1L7 7l-2 4 2 1v2l-2 1 2 4 2-.6 1.5 1L11 20h4l.5-2.6 1.5-1 2 .6 2-4-2-1z',
  };
  const NAV = [['overview', 'Áttekintés'], ['agents', 'Agentek'], ['leads', 'Leadek'], ['replies', 'Válaszok'], ['outbox', 'Kimenő levelek'], ['meetings', 'Meetingek'], ['approvals', 'Engedélyek'], ['questions', 'Kérdések'], ['info', 'Információk'], ['notes', 'Jegyzetek'], ['knowledge', 'Tudás és szabályok'], ['integrations', 'Integrációk'], ['files', 'Fájlok'], ['settings', 'Beállítások']];

  const S = { dash: null, view: 'overview', events: [], leadFilters: { country: '', tier: '', status: '', category: '', q: '', sort: 'score' }, live: false, cur: null };
  const $view = $('#view');

  /* ---------- kis segédek ---------- */
  function toast(text, kind = 'ok', ms = 4200) {
    const t = h('div', { class: 'toast ' + kind, role: 'status' }, h('span', { text }));
    $('#toasts').append(t);
    setTimeout(() => { t.classList.add('out'); setTimeout(() => t.remove(), 450); }, ms);
  }
  function ago(ts) {
    if (!ts) return '';
    const s = Math.max(0, Date.now() / 1000 - ts);
    if (s < 45) return 'most';
    if (s < 3600) return Math.round(s / 60) + ' perce';
    if (s < 86400) return Math.round(s / 3600) + ' órája';
    return new Date(ts * 1000).toLocaleDateString('hu-HU', { month: '2-digit', day: '2-digit' });
  }
  function fmtDate(ts) {
    if (!ts) return null;
    const d = new Date(ts * 1000);
    return { day: d.getDate(), mon: d.toLocaleDateString('hu-HU', { month: 'short' }).toUpperCase(), time: d.toLocaleTimeString('hu-HU', { hour: '2-digit', minute: '2-digit' }),
             full: d.toLocaleString('hu-HU', { month: 'long', day: 'numeric', weekday: 'long', hour: '2-digit', minute: '2-digit' }) };
  }
  function countTo(el, to, fmt = num) {
    if (to == null || Number.isNaN(to)) { el.textContent = '–'; el._v = null; return; }
    const from = el._v == null ? 0 : el._v;
    el._v = to;
    if (from === to || matchMedia('(prefers-reduced-motion: reduce)').matches) { el.textContent = fmt(to); return; }
    const t0 = performance.now(), dur = 900;
    const step = now => {
      const p = clamp((now - t0) / dur, 0, 1), e = 1 - Math.pow(1 - p, 3);
      el.textContent = fmt(Math.round(from + (to - from) * e));
      if (p < 1 && el._v === to) requestAnimationFrame(step); else el.textContent = fmt(to);
    };
    requestAnimationFrame(step);
  }
  function spotlight(root) {
    root.addEventListener('pointermove', e => {
      const c = e.target.closest('.card'); if (!c) return;
      const r = c.getBoundingClientRect();
      c.style.setProperty('--mx', (e.clientX - r.left) + 'px'); c.style.setProperty('--my', (e.clientY - r.top) + 'px');
    });
  }
  function confirmDlg(title, text, okLabel, danger) {
    return new Promise(res => {
      const dlg = $('#dlg'); dlg.replaceChildren(
        h('h3', { text: title }), h('p', { text }),
        h('div', { class: 'row' },
          h('button', { class: 'btn ghost', type: 'button', text: 'Mégse', on: { click: () => { dlg.close(); res(false); } } }),
          h('button', { class: 'btn' + (danger ? ' danger' : ''), type: 'button', text: okLabel, on: { click: () => { dlg.close(); res(true); } } })));
      dlg.onclose = () => res(false);
      dlg.showModal();
    });
  }
  const agentOf = id => (S.dash && S.dash.agents.find(a => a.id === id)) || { name: 'Zero', color: '#ff8a26' };

  /* ---------- navigáció ---------- */
  function buildNav() {
    const nav = $('#nav'); nav.replaceChildren();
    for (const [id, label] of NAV) {
      const ic = svg('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' }); ic.append(svg('path', { d: ICON[id] }));
      nav.append(h('a', { href: '#/' + id, 'data-v': id }, ic, h('span', { text: label }), h('span', { class: 'badge', id: 'bd-' + id, hidden: true })));
    }
  }
  function markNav() {
    document.querySelectorAll('#nav a').forEach(a => a.classList.toggle('on', a.dataset.v === S.view));
    const d = S.dash; if (!d) return;
    const set = (id, n) => { const b = $('#bd-' + id); if (!b) return; b.hidden = !n; if (n && b.textContent !== String(n)) { b.textContent = n; } };
    set('outbox', d.kpi.outbox); set('meetings', d.kpi.meetings); set('approvals', d.kpi.approvals); set('notes', d.kpi.notes); set('questions', d.kpi.questions);
  }
  function go(view, push = true) {
    if (!NAV.some(n => n[0] === view)) view = 'overview';
    S.view = view; if (push && location.hash !== '#/' + view) history.pushState(null, '', '#/' + view);
    $('#app').classList.remove('menu'); $('#burger').setAttribute('aria-expanded', 'false');
    markNav(); S.cur = null;
    $view.replaceChildren(); const r = views[view]; if (r) r();
    window.scrollTo({ top: 0 });
  }
  window.addEventListener('popstate', () => go((location.hash.match(/#\/(\w+)/) || [])[1] || 'overview', false));

  /* ---------- Áttekintés ---------- */
  const views = {};
  views.overview = () => {
    const d = S.dash;
    const kpis = [['leads', 'Leadek', '🎯'], ['emails', 'Emailes lead', '✉'], ['sent_today', 'Ma kiment', '➤'], ['replies', 'Válaszok', '↩'], ['meetings', 'Meeting', '▦'], ['customers', 'Ügyfél', '★']];
    const kp = h('section', { class: 'grid-kpi' });
    for (const [k, lab] of kpis) kp.append(h('div', { class: 'card kpi' + (k === 'customers' ? ' hot' : ''), 'data-k': k },
      h('div', { class: 'lab' }, h('span', { text: lab })), h('div', { class: 'num', text: '–' }), h('div', { class: 'sub' }), h('i', { class: 'glowline' })));
    const agentsCard = h('section', { class: 'card' }, h('h2', {}, 'Agent-csapat', h('span', { class: 'sp' }), h('a', { class: 'pill o', href: '#/agents', text: 'Mind' })), h('div', { class: 'agents', id: 'ovAgents' }));
    const funnelCard = h('section', { class: 'card' }, h('h2', { text: 'Ügyfélszerzési tölcsér' }), h('div', { class: 'funnel', id: 'ovFunnel' }),
      h('svg', { class: 'spark', id: 'ovSpark', viewBox: '0 0 400 60', preserveAspectRatio: 'none', 'aria-label': 'Új leadek naponta' }));
    const goal = h('section', { class: 'card' }, h('h2', {}, 'Cél', h('span', { class: 'sp' }), h('button', { class: 'btn sm ghost', type: 'button', text: 'Új ügyfél', on: { click: dealDlg } })),
      h('div', { class: 'goal' },
        h('div', { class: 'ringbox' }, (() => { const s = svg('svg', { viewBox: '0 0 130 130', 'aria-hidden': 'true' }); s.append(svg('circle', { class: 'bgc', cx: 65, cy: 65, r: 56 }), svg('circle', { class: 'fgc', id: 'ringFg', cx: 65, cy: 65, r: 56 })); return s; })(),
          h('div', { class: 'mid' }, h('b', { id: 'ringN', text: '0' }), h('span', { id: 'ringOf' }))),
        h('div', { class: 'meta' }, h('div', { class: 'big', id: 'goalRev', text: '0 €' }), h('div', { id: 'goalDay', class: 'sub' }), h('div', { id: 'goalHint', class: 'sub' }))));
    const apCard = h('section', { class: 'card' }, h('h2', {}, 'Engedélyre vár', h('span', { class: 'sp' }), h('a', { class: 'pill o', href: '#/approvals', text: 'Mind' })), h('div', { id: 'ovAp' }));
    const ntCard = h('section', { class: 'card' }, h('h2', {}, 'Jegyzetek', h('span', { class: 'sp' }), h('a', { class: 'pill o', href: '#/notes', text: 'Fal' })), h('div', { id: 'ovNt' }));
    const feed = h('section', { class: 'card' }, h('h2', {}, 'Élő tevékenység', h('span', { class: 'sp' }), h('span', { class: 'pill ok', id: 'liveConn' }, h('i', { class: 'dot' }), 'élő')), h('div', { class: 'feed', id: 'ovFeed' }));
    const meet = h('section', { class: 'card' }, h('h2', {}, 'Közelgő meetingek', h('span', { class: 'sp' }), h('a', { class: 'pill o', href: '#/meetings', text: 'Mind' })), h('div', { id: 'ovMeet' }));
    $view.append(h('div', { class: 'page-h' }, h('div', {}, h('h1', { text: 'Áttekintés' }), h('p', { text: 'Az üzlet élő képe: leadek, levelek, meetingek és az agentek munkája.' }))), kp,
      h('div', { class: 'cols' }, h('div', { class: 'stack' }, agentsCard, funnelCard), h('div', { class: 'stack' }, goal, apCard, ntCard, feed, meet)));
    spotlight($view);
    S.cur = { update: updateOverview };
    renderFeed(true);
    if (d) updateOverview(d);
  };

  function agentCard(a, onClick) {
    const stateTxt = { working: 'Dolgozik', idle: 'Szabad', offline: 'Offline' }[a.state] || 'Szabad';
    const off = !a.enabled;
    return h('button', { class: 'agent ' + a.state + (off ? ' off' : ''), type: 'button', 'data-id': a.id, on: { click: () => onClick(a) }, 'aria-label': a.name + ', ' + a.title },
      h('div', { class: 'orb', vars: { c: a.color }, text: a.icon }),
      h('div', { style: false }, h('div', { class: 'nm' }, a.name, a.kind === 'boss' ? h('span', { class: 'pill o', text: 'fő' }) : null),
        h('div', { class: 'ti', text: a.title }),
        h('div', { class: 'st', text: off ? 'Szünetel.' : (a.state === 'working' ? a.task : (a.state === 'offline' ? 'Offline: ' + a.task : (a.last || a.about))) }),
        h('span', { class: 'pill ' + (off ? 'idle' : a.state) }, h('i', { class: 'dot' }), off ? 'Szünetel' : stateTxt)));
  }

  function updateOverview(d) {
    const k = d.kpi, set = (key, val, sub, fmt) => { const c = document.querySelector(`.kpi[data-k="${key}"]`); if (!c) return; countTo(c.querySelector('.num'), val, fmt); c.querySelector('.sub').textContent = sub || ''; };
    set('leads', k.leads, k.leads_today ? `+${num(k.leads_today)} ma` : 'még nincs új ma');
    set('emails', k.emails, k.leads ? Math.round(100 * k.emails / Math.max(1, k.leads)) + '% a leadekből' : '');
    set('sent_today', k.sent_today, 'napi korlát: 20');
    set('replies', k.replies, d.engine.online ? `${num(d.engine.megvalaszolt)} megválaszolva` : 'az AGY most nem elérhető');
    set('meetings', k.meetings, k.outbox ? `${num(k.outbox)} levél vár jóváhagyásra` : 'nincs függő jóváhagyás');
    set('customers', k.customers, money(k.revenue) + ' bevétel');
    const ag = $('#ovAgents');
    if (ag) { const keep = ag.querySelectorAll('.agent').length; const list = d.agents.filter(a => a.kind !== 'worker' || a.state === 'working' || ['scout', 'writer_hu', 'meeting', 'analyst', 'qualifier', 'researcher'].includes(a.id)).slice(0, 8);
      if (!keep || keep !== list.length || ag.dataset.sig !== list.map(a => a.id + a.name + a.state + a.task + a.enabled).join('|')) { ag.dataset.sig = list.map(a => a.id + a.name + a.state + a.task + a.enabled).join('|'); ag.replaceChildren(...list.map(a => agentCard(a, openAgent))); } }
    const fn = $('#ovFunnel');
    if (fn) { const max = Math.max(1, ...d.funnel.map(f => f.value)); if (!fn.children.length) for (const f of d.funnel) fn.append(h('div', { class: 'fr', 'data-k': f.key }, h('div', { class: 'l', text: f.label }), h('div', { class: 'tr' }, h('i', { class: 'fill' })), h('div', { class: 'v' }, h('span', {}), h('small', {}))));
      d.funnel.forEach((f, i) => { const row = fn.children[i]; row.querySelector('.fill').style.width = (f.value ? Math.max(3, 100 * f.value / max) : 0) + '%'; row.querySelector('.v span').textContent = num(f.value);
        const prev = i ? d.funnel[i - 1].value : 0; row.querySelector('small').textContent = i && prev && f.value <= prev ? Math.round(100 * f.value / prev) + '%' : ''; }); }
    spark(d.per_day);
    const g = d.settings, p = g.goal_customers ? clamp(g.customers / g.goal_customers, 0, 1) : 0;
    const fg = $('#ringFg'); if (fg) fg.style.strokeDashoffset = String(352 * (1 - p));
    const rn = $('#ringN'); if (rn) countTo(rn, g.customers); const ro = $('#ringOf'); if (ro) ro.textContent = 'cél: ' + g.goal_customers;
    const gr = $('#goalRev'); if (gr) countTo(gr, Math.round(g.revenue), money);
    const gd = $('#goalDay'); if (gd) gd.textContent = `${g.day}. nap a ${g.goal_days}-ból`;
    const gh = $('#goalHint'); if (gh) gh.textContent = g.customers >= g.goal_customers ? 'A cél teljesült.' : `Még ${g.goal_customers - g.customers} ügyfél a célig.`;
    const mt = $('#ovMeet'); if (mt) renderMeetList(mt, d.meetings, true);
    const oa = $('#ovAp'); if (oa) { oa.replaceChildren(); if (!d.pending.length) oa.append(h('div', { class: 'empty', text: 'Nincs függő kérés.' })); for (const q of d.pending) oa.append(h('a', { class: 'tk', href: '#/approvals' }, h('div', { class: 'nm', text: q.title }), h('span', { class: 'pill warn', text: 'vár' }), h('div', { class: 'ms', text: q.label + ' · ' + agentOf(q.agent).name }))); }
    const on = $('#ovNt'); if (on) { on.replaceChildren(); if (!d.notes.length) on.append(h('div', { class: 'empty', text: 'Nincs új javaslat.' })); for (const n of d.notes) on.append(h('a', { class: 'tk', href: '#/notes' }, h('div', { class: 'nm', text: n.text.length > 90 ? n.text.slice(0, 90) + '…' : n.text }), h('span', { class: 'pill', text: { idea: 'Ötlet', bug: 'Hiba', todo: 'Teendő', own: 'Saját' }[n.kind] }))); }
  }
  function spark(perDay) {
    const s = $('#ovSpark'); if (!s) return;
    const days = []; for (let i = 13; i >= 0; i--) { const dt = new Date(Date.now() - i * 864e5); days.push(dt.toLocaleDateString('sv-SE')); }
    const vals = days.map(x => perDay[x] || 0), max = Math.max(1, ...vals);
    const pts = vals.map((v, i) => [i * (400 / 13), 54 - (v / max) * 46]);
    const dstr = pts.map((p, i) => (i ? 'L' : 'M') + p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join(' ');
    const sig = vals.join(','); if (s.dataset.sig === sig) return; s.dataset.sig = sig;
    const area = svg('path', { class: 'ar', d: dstr + ' L400 60 L0 60 Z' }), ln = svg('path', { class: 'ln', d: dstr });
    s.replaceChildren(area, ln); try { ln.style.setProperty('--len', Math.ceil(ln.getTotalLength())); } catch (e) { /* nem kritikus */ }
  }
  function keyRow(k, reload) {
    const st = k.ok === true ? 'ok' : (k.ok === false ? 'warn' : '');
    const detail = [k.text, k.model ? 'modell: ' + k.model : '', k.balance !== undefined ? k.balance + ' kredit' : '', k.address || '', k.chat_id ? 'chat: ' + k.chat_id : ''].filter(Boolean).join(' · ');
    const row = h('div', { class: 'perm keyrow' },
      h('div', { class: 'kmain' }, h('b', { text: k.name }), h('div', { class: 'sub', text: detail }), h('div', { class: 'sub', text: k.note })),
      h('span', { class: 'pill ' + st, text: k.tail ? (k.id === 'google' ? k.tail : 'kulcs vége: …' + k.tail) : (k.ok ? 'rendben' : 'nincs kulcs') }));
    if (k.readonly) return row;
    const key = h('input', { class: 'fld', type: 'password', autocomplete: 'new-password', spellcheck: 'false', placeholder: 'Új kulcs beillesztése', 'aria-label': 'Új ' + k.name, maxlength: 400 });
    const model = k.id === 'anthropic' ? h('input', { class: 'fld', value: k.model ? 'anthropic:' + k.model : 'anthropic:claude-sonnet-5-5', 'aria-label': 'Modell' }) : null;
    const form = h('div', { class: 'row kform' }, key, model,
      h('button', { class: 'btn sm', type: 'button', text: 'Ellenőrzés és mentés', on: { click: async ev => {
        const b = ev.target; b.disabled = true; b.textContent = 'Ellenőrzöm…';
        const r = await api.post('/api/keys/change', { which: k.id, key: key.value, model: model ? model.value : '' });
        b.disabled = false; b.textContent = 'Ellenőrzés és mentés';
        toast(r.msg || (r.ok ? 'Elmentve.' : 'Nem sikerült.'), r.ok ? 'ok' : 'err'); if (r.ok) { key.value = ''; reload(); }
      } } }),
      h('button', { class: 'btn sm ghost', type: 'button', text: 'Mégse', on: { click: () => { key.value = ''; form.hidden = true; } } }));
    form.hidden = true;
    row.append(h('button', { class: 'btn sm ghost', type: 'button', text: 'API kulcs módosítása', on: { click: () => { form.hidden = false; key.focus(); } } }), form);
    return row;
  }
  const DUTY_MODES = [['off', 'Tiltva'], ['approve', 'Engedélyt kér'], ['auto', 'Önállóan']];
  function dutyRows(a, after) {
    const box = h('div', {});
    if (!(a.duties || []).length) box.append(h('p', { class: 'sub', text: 'Ennek az agentnek nincs külön engedélye: a piaci Levélíró és Válaszoló engedélyei szerint dolgozik.' }));
    for (const d of a.duties || []) {
      const cur = a.perms[d.cap] || 'off';
      const seg = h('div', { class: 'seg', role: 'group', 'aria-label': d.text });
      for (const [val, vl] of DUTY_MODES) {
        if (!d.modes.includes(val)) continue;
        seg.append(h('button', { type: 'button', class: cur === val ? 'on' : '', text: vl, on: { click: async () => {
          if (val === 'auto' && (d.cap === 'email.send' || d.cap === 'reply.handle') && !(await confirmDlg('Önálló levélküldés', `${a.name}: „${d.text}”. Jóváhagyás nélkül mehet ki. A tiltólista és a napi korlát közben érvényes marad. Biztosan engedélyezi?`, 'Igen, engedélyezem', true))) return;
          const r = await api.post('/api/agent/perm', { id: a.id, cap: d.cap, value: val });
          if (r.ok) { toast(`${a.name}: ${vl.toLowerCase()}`); after(); refresh(); } else toast(r.msg || 'Nem sikerült.', 'err');
        } } }));
      }
      box.append(h('div', { class: 'perm' }, h('span', {}, d.text, h('span', { class: 'sub', text: d.label })), seg));
    }
    return box;
  }
  function localInput(ts) {
    if (!ts) return '';
    const d = new Date(ts * 1000), p = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
  }
  function meetEditor(m, onChange) {
    const company = h('input', { class: 'fld', value: m.company, maxlength: 120, 'aria-label': 'Cég' });
    const when = h('input', { class: 'fld', type: 'datetime-local', value: localInput(m.when), 'aria-label': 'Dátum és idő' });
    const status = h('select', { class: 'fld', 'aria-label': 'Állapot' }, ...Object.entries(MSTATUS).map(([k, v]) => h('option', { value: k, text: v })));
    status.value = m.status;
    const save = h('button', { class: 'btn sm', type: 'button', text: 'Mentés', on: { click: async () => {
      const body = { id: m.id, company: company.value, status: status.value };
      if (when.value) body.when = when.value; else if (m.when) { toast('Az időpontot nem lehet üresre állítani, törölje a meetinget.', 'err'); return; }
      const r = await api.post('/api/meeting/update', body);
      if (r.ok) { toast('Meeting módosítva.'); onChange(); } else toast(r.msg || 'Nem sikerült.', 'err');
    } } });
    return h('div', { class: 'mt edit' }, h('div', { class: 'row' }, company, when, status, save, h('button', { class: 'btn sm ghost', type: 'button', text: 'Mégse', on: { click: () => onChange() } })));
  }
  function renderMeetList(box, items, compact, onChange) {
    box.replaceChildren();
    if (!items.length) { box.append(h('div', { class: 'empty' }, h('b', { text: 'Nincs közelgő meeting' }), 'Mondja Zerónak: „Foglalj meetinget a Példa Kft.-vel holnap 10:00-ra”.')); return; }
    for (const m of items) {
      const d = fmtDate(m.when);
      const after = () => { if (onChange) onChange(); refresh(); };
      let del = null, edit = null;
      if (!compact) {
        edit = h('button', { class: 'btn sm ghost', type: 'button', text: 'Módosítás', on: { click: ev => { const row = ev.target.closest('.mt'); row.replaceWith(meetEditor(m, after)); } } });
        del = h('button', { class: 'btn sm ghost', type: 'button', text: 'Törlés', on: { click: async ev => {
          const b = ev.target;
          if (b.dataset.sure !== '1') { b.dataset.sure = '1'; b.textContent = 'Biztosan törli?'; setTimeout(() => { b.dataset.sure = ''; b.textContent = 'Törlés'; }, 4000); return; }
          const r = await api.post('/api/meeting/delete', { id: m.id });
          if (r.ok) { toast('Meeting törölve.'); after(); } else toast(r.msg || 'Nem sikerült.', 'err');
        } } });
      }
      box.append(h('div', { class: 'mt' }, d ? h('div', { class: 'd' }, h('small', { text: d.mon }), d.day) : h('div', { class: 'd none', text: '?' }),
        h('div', { class: 'i' }, h('b', { text: m.company }), h('span', { text: (d ? d.full : 'Időpontot javaslok') + (m.contact ? ' · ' + m.contact : '') })),
        h('span', { class: 'pill ' + (m.status === 'booked' ? 'ok' : 'warn'), text: MSTATUS[m.status] || m.status }),
        !compact && m.when ? h('a', { class: 'btn sm ghost', href: '/api/meeting.ics?id=' + encodeURIComponent(m.id), text: 'Naptár' }) : null, edit, del));
    }
  }

  /* ---------- élő folyam ---------- */
  function renderFeed(full) {
    const box = $('#ovFeed'); if (!box) return;
    if (full) { box.replaceChildren(); if (!S.events.length) box.append(h('div', { class: 'empty' }, h('b', { text: 'Még nincs tevékenység' }), 'Adjon egy parancsot Zerónak, és itt látja az agentek munkáját.')); for (const e of S.events.slice(-40).reverse()) box.append(evRow(e, false)); return; }
  }
  function evRow(e, fresh) {
    const a = agentOf(e.agent);
    const t = new Date(e.t * 1000);
    return h('div', { class: 'ev ' + (e.level || '') + (fresh ? ' new' : '') }, h('i', { vars: { c: a.color } }), h('div', { class: 't' }, h('b', { text: a.name }), e.text),
      h('time', { text: t.toLocaleTimeString('hu-HU', { hour: '2-digit', minute: '2-digit', second: '2-digit' }) }));
  }
  function pushEvent(e) {
    if (S.events.some(x => x.seq === e.seq)) return;
    S.events.push(e); if (S.events.length > 120) S.events.shift();
    const box = $('#ovFeed'); if (!box) return;
    const empty = box.querySelector('.empty'); if (empty) empty.remove();
    const row = evRow(e, true); box.prepend(row); setTimeout(() => row.classList.remove('new'), 2200);
    while (box.children.length > 60) box.lastChild.remove();
  }

  /* ---------- Agentek ---------- */
  views.agents = () => {
    const d = S.dash;
    const grid = h('div', { class: 'agents', id: 'agAll' }), lib = h('div', { class: 'lib', id: 'libList' });
    const q = h('input', { class: 'fld', type: 'search', placeholder: 'Keresés a könyvtárban (pl. sales, email, seo)…', 'aria-label': 'Agent-könyvtár keresése', on: { input: () => loadLib(q.value) } });
    $view.append(h('div', { class: 'page-h' }, h('div', {}, h('h1', { text: 'Agentek' }), h('p', { text: 'Zero a főfőnök. Kattintson egy agentre: átnevezheti, szüneteltetheti, és beállíthatja, mit tehet önállóan.' }))),
      h('section', { class: 'card' }, h('h2', { text: 'A csapat' }), grid),
      h('section', { class: 'card', style: false }, h('h2', {}, 'Agent-könyvtár', h('span', { class: 'sp' }), h('span', { class: 'pill', text: 'agency-agents, MIT licenc' })),
        h('div', { class: 'filters' }, q), lib));
    spotlight($view);
    S.cur = { update: dd => { const sig = dd.agents.map(a => a.id + a.name + a.state + a.task + a.enabled + a.last).join('|'); if (grid.dataset.sig !== sig) { grid.dataset.sig = sig; grid.replaceChildren(...dd.agents.map(a => agentCard(a, openAgent))); } } };
    if (d) S.cur.update(d);
    loadLib('');
    async function loadLib(term) {
      const r = await api.get('/api/library?q=' + encodeURIComponent(term));
      lib.replaceChildren();
      if (!r.items.length) { lib.append(h('div', { class: 'empty' }, h('b', { text: 'Nincs találat' }), 'Próbáljon más szót.')); return; }
      for (const it of r.items) lib.append(h('div', { class: 'it' }, h('b', { text: (it.emoji ? it.emoji + ' ' : '') + it.name }), h('span', { text: it.description || it.vibe }), h('span', { class: 'pill', text: it.category })));
    }
  };
  function openAgent(a) {
    const dr = $('#drawer');
    const name = h('input', { class: 'fld', value: a.name, maxlength: 40, 'aria-label': 'Az agent neve' });
    const msg = h('div', { class: 'sub' });
    const save = h('button', { class: 'btn sm', type: 'button', text: 'Átnevezés', on: { click: async () => {
      const r = await api.post('/api/agent/rename', { id: a.id, name: name.value });
      if (r.ok) { toast(`Mostantól: ${r.name}`); closeDrawer(); refresh(); } else { msg.textContent = r.msg; } } } });
    const perms = dutyRows(a, async () => { const x = await api.get('/api/agents'); const n = x.agents.find(z => z.id === a.id); if (n) openAgent(n); });
    const tog = a.kind === 'boss' ? null : h('button', { class: 'btn sm ghost', type: 'button', text: a.enabled ? 'Szüneteltetés' : 'Bekapcsolás', on: { click: async () => {
      await api.post('/api/agent/toggle', { id: a.id, enabled: !a.enabled }); closeDrawer(); refresh(); toast(a.enabled ? `${a.name} szünetel.` : `${a.name} újra dolgozik.`); } } });
    dr.replaceChildren(...[h('div', { class: 'row' }, h('div', { class: 'orb', vars: { c: a.color }, text: a.icon }), h('div', {}, h('h3', { text: a.name }), h('div', { class: 'ti sub', text: a.title }))),
      h('p', { class: 'sub', text: a.about }), h('div', { class: 'field' }, h('label', { text: 'Név (átírható, a rendszer mindenhol ezt használja)' }), h('div', { class: 'row' }, name, save), msg),
      a.aliases.length ? h('p', { class: 'sub', text: 'Korábbi nevei (erre is hallgat): ' + a.aliases.join(', ') }) : null,
      a.kind === 'engine' ? h('p', { class: 'pill o', text: 'Az AGY a magyar ÉS a szlovák levelezést is viszi: sorban intézi a Levélíró (HU, SK) és a Válaszoló (HU, SK) feladatait. Az engedélyeiket azok kártyáján állítja.' }) : null,
      h('h2', { class: 'sub', text: 'Felelősség és engedély (csak ami az ő dolga)' }), perms, h('div', { class: 'row' }, tog, h('button', { class: 'btn sm ghost', type: 'button', text: 'Bezárás', on: { click: closeDrawer } }))].filter(Boolean));
    $('#scrim').hidden = false; dr.classList.add('open'); dr.setAttribute('aria-hidden', 'false'); name.focus();
  }
  function closeDrawer() { $('#drawer').classList.remove('open'); $('#drawer').setAttribute('aria-hidden', 'true'); $('#scrim').hidden = true; }
  $('#scrim').addEventListener('click', closeDrawer);
  document.addEventListener('keydown', e => { if (e.key === 'Escape') closeDrawer(); if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); $('#cmdInput').focus(); $('#cmdInput').select(); } });

  /* ---------- Leadek ---------- */
  views.leads = () => {
    const F = S.leadFilters;
    const country = h('div', { class: 'chips' }), tier = h('div', { class: 'chips' });
    const status = h('select', { class: 'fld', 'aria-label': 'Állapot' }, h('option', { value: '', text: 'Minden állapot' }), ...Object.entries(STATUS).map(([k, v]) => h('option', { value: k, text: v })));
    const cat = h('select', { class: 'fld', 'aria-label': 'Iparág' }, h('option', { value: '', text: 'Minden iparág' }));
    const q = h('input', { class: 'fld', type: 'search', placeholder: 'Keresés: név, email, város…', value: F.q, 'aria-label': 'Keresés', on: { input: debounce(() => { F.q = q.value; load(); }, 250) } });
    const sort = h('select', { class: 'fld', 'aria-label': 'Rendezés' }, ...[['score', 'Pontszám szerint'], ['new', 'Legújabb elöl'], ['name', 'Név szerint']].map(([v, t]) => h('option', { value: v, text: t })));
    status.value = F.status; sort.value = F.sort;
    status.onchange = () => { F.status = status.value; load(); }; cat.onchange = () => { F.category = cat.value; load(); }; sort.onchange = () => { F.sort = sort.value; load(); };
    const chipSet = (box, opts, key) => { box.replaceChildren(...opts.map(([v, t]) => h('button', { class: 'chip' + (F[key] === v ? ' on' : ''), type: 'button', text: t, on: { click: () => { F[key] = v; chipSet(box, opts, key); load(); } } }))); };
    chipSet(country, [['', 'Mind'], ['HU', 'Magyarország'], ['SK', 'Szlovákia']], 'country'); chipSet(tier, [['', 'Minden szint'], ['A', 'A'], ['B', 'B'], ['C', 'C']], 'tier');
    const tbody = h('tbody'), count = h('span', { class: 'pill o' });
    const table = h('div', { class: 'tw' }, h('table', {}, h('thead', {}, h('tr', {}, ...['Pont', 'Vállalkozás', 'Iparág', 'Elérhetőség', 'Állapot', ''].map(t => h('th', { text: t })))), tbody));
    $view.append(h('div', { class: 'page-h' }, h('div', {}, h('h1', {}, 'Leadek ', count), h('p', { text: 'Minősített, jó esélyű kisvállalkozások Magyarországról és Szlovákiából. Szűrje, rendezze, és indítsa a megkeresést.' }))),
      h('section', { class: 'card' }, h('div', { class: 'filters' }, country, tier, status, cat, sort, q), table));
    spotlight($view);
    S.cur = { reload: load };
    let cats = false;
    async function load() {
      const p = new URLSearchParams(Object.entries(F).filter(([, v]) => v));
      const r = await api.get('/api/leads?' + p);
      if (!cats) { cats = true; for (const [c, n] of Object.entries(r.counts.by.category).filter(([c]) => c !== '-').sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'hu'))) cat.append(h('option', { value: c, text: n ? `${c} (${n})` : c })); cat.value = F.category; }
      count.textContent = num(r.leads.length) + ' / ' + num(r.counts.total);
      tbody.replaceChildren();
      if (!r.leads.length) { tbody.append(h('tr', {}, h('td', { colspan: 6 }, h('div', { class: 'empty' }, h('div', { class: 'ico', text: '⌕' }), h('b', { text: r.counts.total ? 'Erre a szűrésre nincs találat' : 'Még nincs lead' }), r.counts.total ? 'Próbáljon más szűrést.' : 'Mondja Zerónak: „Keress fodrászt Győrben”.')))); return; }
      r.leads.forEach((l, i) => {
        const tr = h('tr', { class: '', vars: {} },
          h('td', {}, h('div', { class: 'sc', vars: { p: l.score } }, h('span', { text: l.score }))),
          h('td', {}, h('b', { text: l.name }), h('span', { class: 'sub', text: [l.city, l.country === 'HU' ? 'Magyarország' : l.country === 'SK' ? 'Szlovákia' : ''].filter(Boolean).join(' · ') }), l.notes ? h('span', { class: 'sub brief', text: l.notes }) : null,
            h('span', { class: 'tier ' + l.tier, text: l.tier, title: (l.reasons || []).join('\n') })),
          h('td', { text: l.category || '–' }),
          h('td', {}, l.email ? h('span', { text: l.email }) : h('span', { class: 'sub', text: 'nincs email' }), l.website ? h('span', { class: 'sub', text: l.domain || l.website }) : null, l.phone ? h('span', { class: 'sub', text: l.phone }) : null),
          h('td', {}, h('span', { class: 'pill ' + ({ customer: 'ok', meeting: 'ok', replied: 'ok', contacted: 'o', drafted: 'warn', handed: 'o' }[l.status] || ''), text: STATUS[l.status] || l.status })),
          h('td', {}, h('div', { class: 'acts' }, l.website && !l.notes ? h('button', { class: 'btn sm ghost', type: 'button', text: 'Cégkép', on: { click: async ev => { ev.currentTarget.disabled = true; await api.post('/api/lead/research', { id: l.id }); toast('A Kutató átnézi a weboldalt, a cégkép pár perc múlva megjelenik.'); setTimeout(load, 20000); } } }) : null, l.email && ['qualified', 'email_found', 'no_email'].includes(l.status) ? h('button', { class: 'btn sm', type: 'button', text: 'Megkeresés', on: { click: async ev => {
            const b = ev.currentTarget; b.disabled = true; const r2 = await api.post('/api/lead/outreach', { id: l.id }); toast(r2.ok ? 'Elindítottam a megkeresés előkészítését.' : (r2.msg || 'Nem sikerült.'), r2.ok ? 'ok' : 'err'); setTimeout(load, 1500); } } }) : null,
            h('select', { class: 'fld', 'aria-label': 'Állapot módosítása', on: { change: async ev => { await api.post('/api/lead/status', { id: l.id, status: ev.target.value }); toast('Állapot mentve.'); load(); } } },
              h('option', { value: '', text: 'Állapot…' }), ...['contacted', 'replied', 'meeting', 'customer', 'lost'].map(k => h('option', { value: k, text: STATUS[k] }))))));
        tr.style.animationDelay = Math.min(i, 14) * 25 + 'ms'; tbody.append(tr);
      });
    }
    load();
  };
  function debounce(fn, ms) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }

  /* ---------- Kimenő levelek ---------- */
  views.outbox = () => {
    const F = S.mailFilters || (S.mailFilters = { market: '', state: '', category: '', q: '', from: '', to: '' });
    F.from = F.from || ''; F.to = F.to || '';
    const box = h('div', { id: 'obList' }), marketBox = h('div', { class: 'chips' }), stateBox = h('div', { class: 'chips' });
    const cat = h('select', { class: 'fld', 'aria-label': 'Iparág' }, h('option', { value: '', text: 'Minden iparág' }));
    const q = h('input', { class: 'fld', type: 'search', placeholder: 'Keresés: cég, email, tárgy…', value: F.q, 'aria-label': 'Keresés', on: { input: debounce(() => apply(), 200), keydown: ev => { if (ev.key === 'Enter') apply(); } } });
    const from = h('input', { class: 'fld', type: 'date', value: F.from, 'aria-label': 'Mettől (kiküldés napja)', title: 'Mettől', on: { change: () => apply() } }), to = h('input', { class: 'fld', type: 'date', value: F.to, 'aria-label': 'Meddig (kiküldés napja)', title: 'Meddig', on: { change: () => apply() } });
    const go = h('button', { class: 'btn sm', type: 'button', text: 'Keresés', on: { click: () => apply() } });
    const clr = h('button', { class: 'btn sm ghost', type: 'button', text: 'Törlés', on: { click: () => { q.value = from.value = to.value = ''; apply(); } } });
    function apply() { F.q = q.value; F.from = from.value; F.to = to.value; paint(); }
    cat.onchange = () => { F.category = cat.value; paint(); };
    $view.append(h('div', { class: 'page-h' }, h('div', {}, h('h1', { text: 'Kimenő levelek' }), h('p', { text: 'Az összes levél egy helyen: magyar és szlovák. Szűrhető piac, állapot és iparág szerint, és élőben frissül.' }))),
      h('section', { class: 'card' }, h('div', { class: 'filters' }, marketBox, cat, q), h('div', { class: 'filters dates' }, h('span', { class: 'dl', text: 'Kiküldés napja:' }), from, h('span', { class: 'dl', text: '–' }), to, go, clr), h('div', { class: 'filters' }, stateBox)), box);
    let ALL = [], STATES = {}, catsDone = false;
    S.cur = { reload: load };
    const match = (m, skip) => (skip === 'market' || !F.market || m.market === F.market) && (skip === 'state' || !F.state || m.state === F.state) && (!F.category || m.category === F.category)
      && (!F.q || (m.company + ' ' + m.to + ' ' + m.subject).toLowerCase().includes(F.q.toLowerCase())) && inRange(m);
    const dayStart = v => new Date(v + 'T00:00:00').getTime() / 1000, dayEnd = v => new Date(v + 'T23:59:59').getTime() / 1000;
    const inRange = m => (!F.from || (m.at || 0) >= dayStart(F.from)) && (!F.to || (m.at || 0) <= dayEnd(F.to));
    const fmtDT = t => t ? new Date(t * 1000).toLocaleString('hu-HU', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }) : '';
    const dtLabel = m => (['sent', 'delivered', 'bounced', 'unsure'].includes(m.state) ? 'Elküldve: ' : 'Megírva: ') + fmtDT(m.at);
    function chips() {
      const mk = [['', 'Összes kimenő levél'], ['HU', 'Magyar levelek'], ['SK', 'Szlovák levelek']];
      marketBox.replaceChildren(...mk.map(([v, t]) => h('button', { class: 'chip' + (F.market === v ? ' on' : ''), type: 'button', text: `${t} ${ALL.filter(m => match(m, 'market') && (!v || m.market === v) && (F.state || m.state !== 'discarded')).length}`, on: { click: () => { F.market = v; paint(); } } })));
      const order = ['checking', 'approved', 'sending', 'sent', 'delivered', 'bounced', 'unsure', 'discarded'];
      stateBox.replaceChildren(h('button', { class: 'chip sm' + (!F.state ? ' on' : ''), type: 'button', text: 'Minden állapot ' + ALL.filter(m => match(m, 'state') && m.state !== 'discarded').length, on: { click: () => { F.state = ''; paint(); } } }),
        ...order.map(k => [k, ALL.filter(m => m.state === k && match(m, 'state')).length]).filter(([k, n]) => n || F.state === k).map(([k, n]) =>
          h('button', { class: 'chip sm' + (F.state === k ? ' on' : ''), type: 'button', text: `${STATES[k]} ${n}`, on: { click: () => { F.state = F.state === k ? '' : k; paint(); } } })));
    }
    function roCard(m) {
      return h('section', { class: 'card mail' }, h('div', { class: 'hd' }, h('div', {}, h('div', { class: 'subj', text: m.company || m.to }), h('div', { class: 'to', text: m.to + ' · ' + (m.market === 'HU' ? 'magyar' : 'szlovák') + (m.category ? ' · ' + m.category : '') + ' · ' + dtLabel(m) })),
        h('span', { class: 'pill ' + ({ delivered: 'ok', sent: 'ok', bounced: 'offline', approved: 'o', checking: 'warn', draft: 'warn', sending: 'o' }[m.state] || ''), text: m.wait && ['approved', 'checking'].includes(m.state) ? m.wait : m.state_label })),
        h('div', { class: 'subj', text: m.subject }), h('pre', { text: m.body }), m.error ? h('div', { class: 'sub', text: m.error }) : null);
    }
    function paint() {
      chips();
      const items = ALL.filter(m => match(m) && (F.state || m.state !== 'discarded'));
      box.replaceChildren();
      if (!items.length) { box.append(h('div', { class: 'card empty' }, h('div', { class: 'ico', text: '✉' }), h('b', { text: ALL.length ? 'Erre a szűrésre nincs levél' : 'Még nincs levél' }), ALL.length ? 'Próbáljon más szűrést.' : 'Amikor az AGY megír egyet, itt jelenik meg.')); return; }
      for (const m of items.slice(0, 150)) box.append(m.editable ? mailCard(m, load) : roCard(m));
      spotlight(box);
    }
    async function load() {
      const a = document.activeElement;
      if (a && box.contains(a) && ['TEXTAREA', 'INPUT'].includes(a.tagName)) return;          // szerkesztés közben nem írjuk felül
      const r = await api.get('/api/mails'); ALL = r.items; STATES = r.states;
      if (!catsDone) { catsDone = true; }
      const cats = [...new Set(ALL.map(m => m.category).filter(Boolean))].sort((x, y) => x.localeCompare(y, 'hu'));
      if (cat.options.length - 1 !== cats.length) { cat.replaceChildren(h('option', { value: '', text: 'Minden iparág' }), ...cats.map(c => h('option', { value: c, text: c }))); cat.value = F.category; }
      paint();
    }
    load();
  };
  function mailCard(it, reload) {
    const editing = it.status === 'draft' || it.status === 'approved';
    const subj = h('input', { class: 'fld', value: it.subject, maxlength: 200, 'aria-label': 'Tárgy', disabled: !editing }), body = h('textarea', { class: 'fld', 'aria-label': 'A levél szövege', disabled: !editing }); body.value = it.body;
    const issues = h('div', { hidden: true });
    const showIssues = (list, title) => { issues.replaceChildren(); issues.hidden = !list.length; if (list.length) { issues.className = 'issues'; issues.append(h('b', { text: title }), h('ul', {}, ...list.map(x => h('li', { text: x })))); } };
    const save = async () => { const r = await api.post('/api/outbox/edit', { id: it.id, subject: subj.value, body: body.value }); showIssues(r.problems || [], 'A levél még nem felel meg a szabályoknak:'); if (r.ok) toast('Mentve.'); return r; };
    const act = (label, fn, cls = '') => h('button', { class: 'btn sm ' + cls, type: 'button', text: label, on: { click: async ev => { const b = ev.currentTarget; b.disabled = true; try { await fn(); } finally { b.disabled = false; } } } });
    return h('section', { class: 'card mail' }, h('div', { class: 'hd' }, h('div', {}, h('div', { class: 'subj', text: it.company || it.to }), h('div', { class: 'to', text: it.to + (it.at ? ' · Megírva: ' + new Date(it.at * 1000).toLocaleString('hu-HU', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }) : '') })),
      h('span', { class: 'pill ' + (it.bounced ? 'offline' : ({ sent: 'ok', approved: 'o', draft: 'warn' }[it.status] || '')), text: (it.status === 'sent' && it.bounced ? 'Visszapattant' : (it.status === 'sent' && it.delivered ? 'Kézbesítve' : (it.status === 'approved' && it.wait ? it.wait : (OSTATUS[it.status] || it.status)))) })),
      editing ? h('div', { class: 'field' }, h('label', { text: 'Tárgy' }), subj) : h('div', { class: 'subj', text: it.subject }),
      editing ? body : h('pre', { text: it.body }), issues,
      editing ? h('div', { class: 'row' },
        act('Mentés', save, 'ghost'),
        act('Jóváhagyás', async () => { await save(); const r = await api.post('/api/outbox/approve', { id: it.id }); if (r.ok) { toast('Jóváhagyva.'); reload(); } else showIssues(r.problems || [r.msg], r.problems ? 'A levél még nem felel meg a szabályoknak:' : 'Nem sikerült:'); }),
        act('Jóváhagyás és küldés', async () => { await save(); const r = await api.post('/api/outbox/approve', { id: it.id, send: true }); if (r.ok) { toast('Elküldve.'); reload(); } else showIssues(r.problems || [r.msg], r.problems ? 'A levél még nem felel meg a szabályoknak:' : 'Nem ment ki:'); }),
        act('Elvetés', async () => { if (await confirmDlg('Elveti a levelet?', 'A levél törlődik a sorból. Ez nem vonható vissza.', 'Igen, elvetem', true)) { await api.post('/api/outbox/discard', { id: it.id }); reload(); } }, 'ghost'))
        : (it.error ? h('div', { class: 'sub', text: it.error }) : null));
  }

  /* ---------- Meetingek ---------- */
  views.meetings = () => {
    const company = h('input', { class: 'fld', placeholder: 'Cég neve', maxlength: 120, 'aria-label': 'Cég' }), when = h('input', { class: 'fld', placeholder: 'Mikor? pl. holnap 10:00, 2026-11-20 14:00', maxlength: 60, 'aria-label': 'Időpont' });
    const list = h('div', { id: 'mtAll' });
    const form = h('form', { class: 'row', on: { submit: async e => { e.preventDefault(); const r = await api.post('/api/meeting/add', { company: company.value, when: when.value }); if (r.ok) { toast('Meeting rögzítve.'); company.value = when.value = ''; load(); refresh(); } else toast(r.msg, 'err'); } } }, company, when, h('button', { class: 'btn', type: 'submit', text: 'Rögzítés' }));
    $view.append(h('div', { class: 'page-h' }, h('div', {}, h('h1', { text: 'Meetingek' }), h('p', { text: 'Rögzített és javasolt időpontok. A lefoglalt meeting naptárfájlként letölthető.' }))),
      h('section', { class: 'card' }, h('h2', { text: 'Új meeting' }), form), h('section', { class: 'card' }, h('h2', { text: 'Naptár' }), list));
    spotlight($view); S.cur = { reload: load };
    async function load() { const r = await api.get('/api/meetings'); renderMeetList(list, r.items, false, load); }
    load();
  };

  /* ---------- Fájlok ---------- */
  views.files = () => {
    const input = h('input', { type: 'file', hidden: true, accept: '.pdf,.docx,.xlsx,.csv,.txt,.md,.json', multiple: true });
    const drop = h('div', { class: 'drop', tabindex: '0', role: 'button', 'aria-label': 'Fájl feltöltése' }, h('div', { class: 'ico', text: '⤒' }), h('b', { text: 'Húzza ide a fájlt, vagy kattintson' }), 'PDF, Word, Excel, CSV, TXT, MD, JSON · legfeljebb 25 MB. Az Excel/CSV táblázatból leadeket veszek ki.');
    const tl = h('div', { id: 'flTasks' });
    const send = async files => { for (const f of files) { const r = await api.upload(f); toast(r.ok ? `Feldolgozom: ${f.name}` : r.msg, r.ok ? 'ok' : 'err'); } loadTasks(); };
    drop.addEventListener('click', () => input.click()); drop.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); input.click(); } });
    input.addEventListener('change', () => { send([...input.files]); input.value = ''; });
    ['dragenter', 'dragover'].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add('over'); }));
    ['dragleave', 'drop'].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove('over'); }));
    drop.addEventListener('drop', e => send([...e.dataTransfer.files]));
    $view.append(h('div', { class: 'page-h' }, h('div', {}, h('h1', { text: 'Fájlok' }), h('p', { text: 'Töltsön fel PDF-et, Word-öt, Excelt vagy CSV-t: elolvasom, a táblázatból leadeket veszek ki.' }))), h('section', { class: 'card' }, drop, input), h('section', { class: 'card' }, h('h2', { text: 'Feldolgozások' }), tl));
    spotlight($view); S.cur = { update: loadTasks, reload: loadTasks };
    async function loadTasks() { const r = await api.get('/api/tasks'); tl.replaceChildren(); const items = r.tasks.filter(t => t.agent === 'files');
      if (!items.length) { tl.append(h('div', { class: 'empty', text: 'Még nem töltött fel fájlt.' })); return; }
      for (const t of items) tl.append(h('div', { class: 'tk' }, h('div', { class: 'nm', text: t.title }), h('span', { class: 'pill ' + (t.status === 'done' ? 'ok' : t.status === 'failed' ? 'offline' : 'working'), text: { done: 'Kész', failed: 'Hiba', waiting: 'Vár', running: 'Folyamatban', queued: 'Sorban' }[t.status] || t.status }), h('div', { class: 'tbar' }, h('i', { vars: {} })), h('div', { class: 'ms', text: t.msg || '' }))); tl.querySelectorAll('.tbar i').forEach((i, n) => { i.style.width = (items[n].progress || 0) + '%'; }); }
    loadTasks();
  };

  /* ---------- Beállítások ---------- */
  views.settings = () => {
    const d = S.dash, g = d ? d.settings : {};
    const days = h('input', { class: 'fld', type: 'number', min: 1, max: 365, value: g.goal_days, 'aria-label': 'Cél napok' }), cust = h('input', { class: 'fld', type: 'number', min: 1, max: 100000, value: g.goal_customers, 'aria-label': 'Cél ügyfelek' });
    const stop = h('input', { class: 'fld', type: 'number', min: 50, max: 100, step: '0.5', value: g.claude_stop, 'aria-label': 'Claude-keret határa' });
    $view.append(h('div', { class: 'page-h' }, h('div', {}, h('h1', { text: 'Beállítások' }), h('p', { text: 'Célok, küldés és a rendszer állapota.' }))),
      h('div', { class: 'cols3' },
        h('section', { class: 'card' }, h('h2', { text: 'Cél' }), h('div', { class: 'field' }, h('label', { text: 'Napok száma' }), days), h('div', { class: 'field' }, h('label', { text: 'Ügyfelek száma' }), cust),
          h('button', { class: 'btn', type: 'button', text: 'Mentés', on: { click: async () => { await api.post('/api/settings/goal', { days: parseInt(days.value, 10), customers: parseInt(cust.value, 10) }); toast('Cél mentve.'); refresh(); } } })),
        h('section', { class: 'card' }, h('h2', { text: 'Claude-keret' }), h('p', { class: 'sub', text: 'Ennél a heti használatnál (százalék) Zero megáll és szól. A beállított határig minden agent és a Telegram-bot szabadon használja a keretet.' }), h('div', { class: 'field' }, h('label', { text: 'Határ (%)' }), stop), h('button', { class: 'btn', type: 'button', text: 'Mentés', on: { click: async () => { const r = await api.post('/api/settings/claude', { stop: parseFloat(stop.value) }); toast(r.ok ? 'Mentve.' : r.msg, r.ok ? 'ok' : 'err'); refresh(); } } })),
        h('section', { class: 'card' }, h('h2', { text: 'Levélküldés' }), h('p', { class: 'sub', text: 'Az élő küldés alapból ki van kapcsolva. Bekapcsolva a jóváhagyott levelek valóban kimennek, a tiltólista, a napi 20-as korlát és a szünetek közben is érvényesek.' }),
          h('p', { class: 'sub', text: 'A leveleket az AGY írja és küldi sorban (magyar és szlovák is), a Levélíró (HU) és a Levélíró (SK) megbízásából.' })),
        h('section', { class: 'card' }, h('h2', { text: 'Rendszer' }), h('p', { class: 'sub', id: 'setEng' }), h('p', { class: 'sub', text: 'Zero önálló rendszer (8780-as port), saját motorral és adatokkal.' }))));
    spotlight($view); S.cur = { update: dd => { const e = $('#setEng'); if (e) e.textContent = dd.engine.online ? 'Az AGY elérhető és működik.' : 'Az AGY most nem érhető el.'; } }; if (d) S.cur.update(d);
  };
  function dealDlg() {
    const dlg = $('#dlg'), co = h('input', { class: 'fld', placeholder: 'Cég neve', maxlength: 120, 'aria-label': 'Cég' }), am = h('input', { class: 'fld', type: 'number', min: 0, step: '1', placeholder: 'Bevétel (EUR)', 'aria-label': 'Bevétel' });
    dlg.replaceChildren(h('h3', { text: 'Új megnyert ügyfél' }), h('p', { text: 'Rögzítse a megnyert ügyfelet: a célszámláló és a bevétel frissül.' }), h('div', { class: 'field' }, h('label', { text: 'Cég' }), co), h('div', { class: 'field' }, h('label', { text: 'Összeg (EUR)' }), am),
      h('div', { class: 'row' }, h('button', { class: 'btn ghost', type: 'button', text: 'Mégse', on: { click: () => dlg.close() } }), h('button', { class: 'btn', type: 'button', text: 'Rögzítés', on: { click: async () => { const r = await api.post('/api/deal/add', { company: co.value, amount: parseFloat(am.value || '0') }); if (r.ok) { dlg.close(); toast('Ügyfél rögzítve.'); refresh(); } else toast(r.msg, 'err'); } } })));
    dlg.showModal(); co.focus();
  }

  /* ---------- Engedélyek ---------- */
  const ALABEL = { 'email.send_new': 'Új levél küldése leadnek', 'email.new_recipient': 'Új címzett megkeresése', 'email.send_reply': 'Válasz küldése', 'calendar.book': 'Meeting foglalása a naptárba',
                   'note.act': 'Jegyzet-javaslat végrehajtása', 'lead.search': 'Lead-keresés indítása', 'telegram.notify': 'Telegram-értesítés küldése', 'phone.call': 'Telefonhívás (tervezett)' };
  const LEVEL = [['off', 'Tiltva'], ['ask', 'Engedélyt kér'], ['auto', 'Önállóan']];
  views.approvals = () => {
    const duty = h('div', { id: 'apDuty' }), pend = h('div', { id: 'apPend' }), pol = h('div', { id: 'apPol' }), grn = h('div', { id: 'apGr' }), hist = h('div', { id: 'apHist' });
    $view.append(h('div', { class: 'page-h' }, h('div', {}, h('h1', { text: 'Engedélyek' }), h('p', { text: 'Itt dönt arról, mit tehetnek az agentek. Minden döntés és beállítás bekerül a memóriába.' }))),
      h('section', { class: 'card' }, h('h2', { text: 'Jóváhagyásra vár' }), pend),
      h('section', { class: 'card' }, h('h2', { text: 'Agentek felelőssége és engedélye' }), h('p', { class: 'sub', text: 'Minden agent csak a saját feladatához kap engedélyt. Ami nem az ő dolga, azt nem teheti meg: nem írhat, nem küldhet.' }), duty),
      h('div', { class: 'cols' }, h('section', { class: 'card' }, h('h2', { text: 'Műveletek szintje' }), pol),
        h('div', { class: 'stack' }, h('section', { class: 'card' }, h('h2', { text: 'Tartós engedélyek' }), grn), h('section', { class: 'card' }, h('h2', { text: 'Előzmények' }), hist))));
    spotlight($view); S.cur = { reload: load }; load();
    async function load() {
      const r = await api.get('/api/approvals');
      const ar = await api.get('/api/agents');
      duty.replaceChildren(...ar.agents.filter(a => (a.duties || []).length).map(a => h('div', { class: 'agent-duty' }, h('div', { class: 'row' }, h('div', { class: 'orb sm', vars: { c: a.color }, text: a.icon }), h('b', { text: a.name }), h('span', { class: 'sub', text: a.title }), a.enabled ? null : h('span', { class: 'pill idle', text: 'szünetel' })), dutyRows(a, load))));
      const open = r.requests.filter(x => x.status === 'pending');
      pend.replaceChildren(); if (!open.length) pend.append(h('div', { class: 'empty' }, h('b', { text: 'Nincs függő kérés' }), 'Amikor egy agent engedélyt kér, itt jelenik meg.'));
      for (const q of open) pend.append(reqCard(q, r, load));
      pol.replaceChildren(...r.policies.map(p => h('div', { class: 'perm' }, h('span', {}, p.label, h('span', { class: 'sub', text: p.default === p.level ? 'alapérték' : 'módosítva' })),
        (() => { const seg = h('div', { class: 'seg', role: 'group', 'aria-label': p.label }); for (const [v, t] of LEVEL) seg.append(h('button', { type: 'button', class: p.level === v ? 'on' : '', text: t, disabled: p.action === 'phone.call' && v !== 'off',
          on: { click: async () => { if (v === 'auto' && p.action.startsWith('email.') && !(await confirmDlg('Önálló levélküldés', `„${p.label}” jóváhagyás nélkül mehet. A tiltólista és a napi korlát közben érvényes marad. Biztosan engedélyezi?`, 'Igen, engedélyezem', true))) return;
            const res = await api.post('/api/approvals/policy', { action: p.action, level: v }); toast(res.ok ? `${p.label}: ${t.toLowerCase()}` : res.msg, res.ok ? 'ok' : 'err'); load(); refresh(); } } })); return seg; })())));
      grn.replaceChildren(); const gs = r.grants;
      if (!gs.length) grn.append(h('div', { class: 'empty', text: 'Nincs tartós engedély.' }));
      for (const g of gs) grn.append(h('div', { class: 'perm' }, h('span', {}, ALABEL[g.action] || g.action, h('span', { class: 'sub', text: (g.agent ? (r.agents.find(a => a.id === g.agent) || { name: g.agent }).name : 'régi, mindenkire szóló (vonja vissza)') + ' · ' + (g.until ? 'lejár: ' + new Date(g.until * 1000).toLocaleString('hu-HU', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }) : 'visszavonásig') })),
        h('button', { class: 'btn sm ghost', type: 'button', text: 'Visszavonás', on: { click: async () => { await api.post('/api/approvals/revoke', { id: g.id }); toast('Visszavonva.'); load(); } } })));
      const act = h('select', { class: 'fld', 'aria-label': 'Művelet' }, ...Object.entries(ALABEL).filter(([k]) => k !== 'phone.call').map(([k, v]) => h('option', { value: k, text: v })));
      const ag = h('select', { class: 'fld', 'aria-label': 'Felelős agent' });
      const fillAg = () => { const cap = r.action_caps[act.value]; ag.replaceChildren(...r.agents.filter(a => !cap || a.caps.includes(cap)).map(a => h('option', { value: a.id, text: a.name }))); };
      act.onchange = fillAg; fillAg();
      const du = h('select', { class: 'fld', 'aria-label': 'Időtartam' }, ...[['1', '1 óra'], ['24', '24 óra'], ['168', '7 nap'], ['', 'Visszavonásig']].map(([v, t]) => h('option', { value: v, text: t })));
      grn.append(h('div', { class: 'row grant-new' }, act, ag, du, h('button', { class: 'btn sm', type: 'button', text: 'Engedélyezés', on: { click: async () => {
        if (!(await confirmDlg('Tartós engedély', 'Az agent kérdés nélkül végezheti ezt a műveletet. Később az Engedélyek oldalon visszavonhatja.', 'Igen, engedélyezem', false))) return;
        const res = await api.post('/api/approvals/grant', { action: act.value, agent: ag.value, hours: du.value ? parseInt(du.value, 10) : null }); toast(res.ok ? 'Tartós engedély rögzítve.' : res.msg, res.ok ? 'ok' : 'err'); load(); } } })));
      hist.replaceChildren(); const done = r.requests.filter(x => x.status !== 'pending').slice(0, 12);
      if (!done.length) hist.append(h('div', { class: 'empty', text: 'Még nincs döntés.' }));
      for (const q of done) hist.append(h('div', { class: 'tk' }, h('div', { class: 'nm', text: q.title }), h('span', { class: 'pill ' + ({ done: 'ok', denied: 'offline', failed: 'warn', expired: 'idle' }[q.status] || ''), text: { done: 'Végrehajtva', denied: 'Elutasítva', failed: 'Nem sikerült', expired: 'Lejárt', queued: 'Sorban, magától kimegy' }[q.status] || q.status }),
        h('div', { class: 'ms', text: (q.result || q.note || '') })));
    }
  };
  function reqCard(q, r, reload) {
    const ag = (r.agents.find(a => a.id === q.agent) || { name: q.agent }).name;
    const dur = h('select', { class: 'fld', 'aria-label': 'Tartós engedély időtartama' }, h('option', { value: 'x', text: 'Csak most' }), ...[['1', 'Utána 1 órára önállóan'], ['24', 'Utána 24 órára önállóan'], ['168', 'Utána 7 napra önállóan'], ['0', 'Utána visszavonásig önállóan']].map(([v, t]) => h('option', { value: v, text: t })));
    const act = (label, fn, cls) => h('button', { class: 'btn sm ' + (cls || ''), type: 'button', text: label, on: { click: async ev => { const b = ev.currentTarget; b.disabled = true; try { await fn(); } finally { b.disabled = false; } } } });
    return h('div', { class: 'mail card' }, h('div', { class: 'hd' }, h('div', {}, h('div', { class: 'subj', text: q.title }), h('div', { class: 'to', text: q.label + ' · ' + ag + ' · ' + ago(q.created) })), h('span', { class: 'pill warn', text: 'Döntésre vár' })),
      h('pre', { text: q.detail }),
      h('div', { class: 'row' }, dur,
        act('Jóváhagyás', async () => { const res = await api.post('/api/approvals/approve', { id: q.id });
          if (res.ok && dur.value !== 'x') await api.post('/api/approvals/grant', { action: q.action, agent: q.agent, hours: dur.value === '0' ? null : parseInt(dur.value, 10) });
          toast(res.msg || (res.ok ? 'Kész.' : 'Nem sikerült.'), res.ok ? 'ok' : 'err'); reload(); refresh(); }),
        act('Elutasítás', async () => { const why = h('input', { class: 'fld', placeholder: 'Indok (az agentek tanulnak belőle)', maxlength: 300, 'aria-label': 'Indok' }); const dlg = $('#dlg');
          dlg.replaceChildren(h('h3', { text: 'Elutasítás' }), h('div', { class: 'field' }, h('label', { text: 'Miért? (nem kötelező)' }), why), h('div', { class: 'row' }, h('button', { class: 'btn ghost', type: 'button', text: 'Mégse', on: { click: () => dlg.close() } }),
            h('button', { class: 'btn danger', type: 'button', text: 'Elutasítom', on: { click: async () => { await api.post('/api/approvals/deny', { id: q.id, reason: why.value }); dlg.close(); toast('Elutasítva, az indok a memóriába került.'); reload(); refresh(); } } }))); dlg.showModal(); why.focus(); }, 'ghost')));
  }

  /* ---------- Információk ---------- */
  views.info = () => {
    const box = h('div', { id: 'infoBox' });
    $view.append(h('div', { class: 'page-h' }, h('div', {}, h('h1', { text: 'Információk' }), h('p', { text: 'Ide töltse fel az AGY-nak a termékleírást, az árlistát, a GYIK-ot és a jelenlegi akciókat (PDF, Word, Excel, szöveg). Az AGY elolvassa, megírja, mit értett belőle, és a levelek ezekre épülnek.' }))), box);
    spotlight($view); S.cur = { reload: load }; load();
    async function load() {
      const r = await api.get('/api/info'); box.replaceChildren();
      if (!r.ok) { box.append(h('div', { class: 'empty card', text: r.msg || 'Nem érhető el.' })); return; }
      for (const area of r.areas) {
        const input = h('input', { type: 'file', hidden: true, accept: r.exts.join(','), multiple: true });
        const list = h('div', {});
        const send = async files => { for (const f of files) { const res = await (await fetch('/api/info/upload?area=' + area.id + '&name=' + encodeURIComponent(f.name), { method: 'POST', headers: { 'X-Zero': '1' }, body: f })).json(); toast(res.msg || (res.ok ? 'Feltöltve.' : 'Nem sikerült.'), res.ok ? 'ok' : 'err'); } load(); };
        input.addEventListener('change', () => { send([...input.files]); input.value = ''; });
        for (const it of area.items) {
          list.append(h('div', { class: 'tk' }, h('div', { class: 'nm', text: it.name }), h('span', { class: 'pill ' + (it.usable === false ? 'warn' : 'ok'), text: it.usable === false ? 'Nem olvasható' : ({ new: 'Az AGY olvassa…', read: 'Elolvasta' }[it.status] || it.status || 'Feltöltve') }),
            h('div', { class: 'ms', text: it.summary || it.note || (Math.round(it.size / 1024) + ' KB') }),
            h('div', { class: 'row' },
              h('button', { class: 'btn sm ghost', type: 'button', text: 'Megnézem', on: { click: async () => { const p = await api.get('/api/info/preview?area=' + area.id + '&name=' + encodeURIComponent(it.name)); const dlg = $('#dlg'); dlg.replaceChildren(h('h3', { text: it.name }), h('pre', { text: (p.text || p.note || 'Nincs olvasható szöveg.').slice(0, 6000) }), h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', text: 'Bezár', on: { click: () => dlg.close() } }))); dlg.showModal(); } } }),
              h('button', { class: 'btn sm ghost', type: 'button', text: 'Törlés', on: { click: async () => { if (await confirmDlg('Törli a fájlt?', 'Az AGY nem fogja használni.', 'Igen, törlöm', true)) { const res = await api.post('/api/info/delete', { area: area.id, name: it.name }); toast(res.msg || 'Törölve.'); load(); } } } }))));
        }
        if (!area.items.length) list.append(h('div', { class: 'empty', text: area.id === 'akcio' ? 'Nincs akció: az AGY nem enged akciót vagy ajándékot a levélbe.' : 'Még nincs feltöltött információ.' }));
        box.append(h('section', { class: 'card' }, h('h2', { text: area.label }), list, h('div', { class: 'row' }, h('button', { class: 'btn sm', type: 'button', text: 'Fájl feltöltése', on: { click: () => input.click() } }), input)));
      }
    }
  };

  /* ---------- Kérdések ---------- */
  views.questions = () => {
    const box = h('div', { id: 'qBox' });
    $view.append(h('div', { class: 'page-h' }, h('div', {}, h('h1', { text: 'Kérdések' }), h('p', { text: 'Ide gyűlnek a kérdések, amelyekre az AGY vagy Zero az Ön válaszát várja. A válasz tartós tudás lesz: legközelebb már nem kérdezik újra ugyanazt.' }))), h('section', { class: 'card' }, box));
    spotlight($view); S.cur = { reload: load }; load();
    async function load() {
      const r = await api.get('/api/questions'); box.replaceChildren();
      if (!r.questions.length) { box.append(h('div', { class: 'empty' }, h('b', { text: 'Nincs nyitott kérdés' }), 'Amikor az AGY vagy Zero kérdez, itt jelenik meg.')); return; }
      for (const q of r.questions) {
        const ta = h('textarea', { class: 'fld', rows: 2, maxlength: 1500, placeholder: 'Az Ön válasza…', 'aria-label': 'Válasz' });
        box.append(h('div', { class: 'mail card' }, h('div', { class: 'hd' }, h('div', {}, h('div', { class: 'subj', text: q.text }), h('div', { class: 'to', text: q.who + ' kérdezi · ' + ago(q.created) })), h('span', { class: 'pill warn', text: 'Válaszra vár' })),
          q.detail ? h('pre', { text: q.detail }) : null, ta,
          h('div', { class: 'row' },
            h('button', { class: 'btn sm', type: 'button', text: 'Válaszolok', on: { click: async ev => { if (ta.value.trim().length < 2) { toast('Írjon be egy választ.', 'err'); return; } ev.currentTarget.disabled = true; const res = await api.post('/api/questions/answer', { id: q.id, answer: ta.value }); toast(res.msg || (res.ok ? 'Köszönöm, megjegyeztem.' : 'Nem sikerült.'), res.ok ? 'ok' : 'err'); load(); refresh(); } } }),
            h('button', { class: 'btn sm ghost', type: 'button', text: 'Elvetem', on: { click: async () => { if (await confirmDlg('Elveti a kérdést?', 'Nem kell rá válaszolnia, és nem kérdezik újra ugyanezt.', 'Igen, elvetem', true)) { await api.post('/api/questions/dismiss', { id: q.id }); load(); refresh(); } } } }))));
      }
    }
  };

  /* ---------- Jegyzetek ---------- */
  const NCOLORS = { amber: '#ffc653', orange: '#ff9a3d', mint: '#6fe3b4', sky: '#74c4ff', rose: '#ff8a9a', grey: '#c9c3b8' };
  views.notes = () => {
    let filter = 'open';
    const board = h('div', { class: 'wall', id: 'wall' }), chips = h('div', { class: 'chips' });
    const ta = h('textarea', { class: 'fld', placeholder: 'Új jegyzet…', maxlength: 600, 'aria-label': 'Új jegyzet', rows: 2 });
    let col = 'amber'; const dots = h('div', { class: 'dots', role: 'group', 'aria-label': 'Szín' });
    const paint = () => dots.replaceChildren(...Object.keys(NCOLORS).map(c => h('button', { type: 'button', class: 'dot2' + (c === col ? ' on' : ''), 'aria-label': c, vars: { c: NCOLORS[c] }, on: { click: () => { col = c; paint(); } } })));
    paint();
    const scanBtn = h('button', { class: 'btn sm ghost', type: 'button', text: 'Őrszem futtatása', on: { click: async () => { const r = await api.post('/api/notes/scan'); toast(r.added ? `${r.added} új észrevétel.` : 'Nincs új észrevétel.'); load(); } } });
    const insBtn = h('button', { class: 'btn sm ghost', type: 'button', text: 'Elemzés kérése', on: { click: async ev => { const b = ev.currentTarget; b.disabled = true; await api.post('/api/notes/insights'); toast('Az Elemző átnézi a számokat, az észrevételek pár perc múlva kerülnek a falra.'); setTimeout(() => { b.disabled = false; }, 4000); } } });
    $view.append(h('div', { class: 'page-h' }, h('div', {}, h('h1', { text: 'Jegyzetek' }), h('p', { text: 'Az Ötletelő gyűjti az agentek és az AGY javaslatait, Zero átnézi és kiegészíti őket, és itt Nyitottban várnak a döntésére. Ha elfogadja, Zero tervet ír, az Ötletelő végrehajtja.' })), h('div', { class: 'row' }, scanBtn, insBtn)),
      h('section', { class: 'card' }, h('div', { class: 'row noteform' }, ta, dots, h('button', { class: 'btn', type: 'button', text: 'Felírom', on: { click: async () => { const r = await api.post('/api/notes/add', { text: ta.value, color: col }); if (r.ok) { ta.value = ''; load(); } else toast(r.msg, 'err'); } } }))),
      h('div', { class: 'filters' }, chips), board);
    spotlight($view); S.cur = { reload: load };
    const tabs = [['open', 'Nyitott'], ['accepted', 'Elfogadott'], ['done', 'Kész'], ['dismissed', 'Elvetett']];
    const setChips = () => chips.replaceChildren(...tabs.map(([v, t]) => h('button', { class: 'chip' + (filter === v ? ' on' : ''), type: 'button', text: t, on: { click: () => { filter = v; setChips(); load(); } } })));
    setChips();
    async function load() {
      const r = await api.get('/api/notes?status=' + filter); board.replaceChildren();
      const list = r.notes;
      if (!list.length) { board.append(h('div', { class: 'empty card' }, h('div', { class: 'ico', text: '✎' }), h('b', { text: 'Nincs jegyzet' }), 'Írjon egyet, vagy kérjen ötleteket az Ötletelőtől.')); return; }
      list.forEach((n, i) => { const c = noteCard(n, load); c.style.animationDelay = Math.min(i, 12) * 35 + 'ms'; board.append(c); });
    }
    load();
  };
  function noteCard(n, reload) {
    const who = n.author === 'owner' ? 'A tulajdonos' : agentOf(n.agent).name;
    const btn = (label, fn, cls) => h('button', { class: 'btn sm ' + (cls || 'ghost'), type: 'button', text: label, on: { click: async () => { await fn(); reload(); refresh(); } } });
    const set = st => api.post('/api/notes/update', { id: n.id, status: st });
    const acts = [];
    if (n.status === 'open' && n.author !== 'owner') acts.push(btn(n.action ? 'Elfogadom és indítom' : 'Elfogadom', async () => { const r = await api.post('/api/notes/accept', { id: n.id }); if (r.reply) toast(r.reply); if (r.ui && r.ui.view) go(r.ui.view); }, ''));
    if (n.stage === 'failed') acts.push(btn('Újra próbálom', async () => { await api.post('/api/notes/retry', { id: n.id }); toast('Újraindítva.'); }, ''));
    if (n.status !== 'done') acts.push(btn('Kész', () => set('done')));
    if (n.status !== 'dismissed') acts.push(btn('Elvet', async () => { if (await confirmDlg('Elveti a jegyzetet?', 'Az agentek megtanulják, hogy ezt nem kéri. Az Elvetett fülön visszanézhető.', 'Igen, elvetem', true)) await set('dismissed'); }));
    else acts.push(btn('Visszahozom', () => set('open')));
    const txt = h('div', { class: 'nt', text: n.text });
    const thread = (n.replies || []).length ? h('div', { class: 'thread' }, ...n.replies.map(x => h('div', { class: 'nt sub', text: (x.by === 'owner' ? 'Ön: ' : 'Zero: ') + x.text }))) : null;
    const replyBox = h('div', {});
    if (n.status === 'open') acts.unshift(h('button', { class: 'btn sm ghost', type: 'button', text: 'Válasz', on: { click: () => {
      if (replyBox.firstChild) { replyBox.replaceChildren(); return; }
      const ta = h('textarea', { class: 'fld', maxlength: 600, rows: 2, placeholder: 'Kérdése vagy módosítási kérése…', 'aria-label': 'Válasz az ötletre' });
      replyBox.append(ta, h('div', { class: 'row' }, h('button', { class: 'btn sm', type: 'button', text: 'Elküldöm', on: { click: async () => { if (ta.value.trim().length < 2) return; await api.post('/api/notes/reply', { id: n.id, text: ta.value }); toast('Elküldtem Zerónak, átnézi és válaszol.'); reload(); refresh(); } } })));
      ta.focus(); } } }));
    const edit = h('button', { class: 'icon-btn', type: 'button', title: 'Szerkesztés', 'aria-label': 'Szerkesztés', text: '✎', on: { click: () => {
      const ta = h('textarea', { class: 'fld', maxlength: 600, 'aria-label': 'Jegyzet szövege' }); ta.value = n.text;
      const box = h('div', {}, ta, h('div', { class: 'row' }, h('button', { class: 'btn sm', type: 'button', text: 'Mentés', on: { click: async () => { await api.post('/api/notes/update', { id: n.id, text: ta.value }); toast('Mentve.'); reload(); } } }),
        h('button', { class: 'btn sm ghost', type: 'button', text: 'Elvetés', on: { click: async () => { if (ta.value === n.text || await confirmDlg('Elveti a változtatást?', 'A módosítás elvész.', 'Igen, elvetem', true)) reload(); } } })));
      txt.replaceWith(box); ta.focus(); } } });
    const pin = h('button', { class: 'icon-btn' + (n.pinned ? ' on' : ''), type: 'button', title: 'Kitűzés', 'aria-label': 'Kitűzés', text: '⌖', on: { click: async () => { await api.post('/api/notes/update', { id: n.id, pinned: !n.pinned }); reload(); } } });
    return h('article', { class: 'sticky' + (n.pinned ? ' pinned' : ''), vars: { c: NCOLORS[n.color] || NCOLORS.amber } },
      h('div', { class: 'row top2' }, h('span', { class: 'tag', text: { idea: 'Ötlet', bug: 'Hiba', todo: 'Teendő', own: 'Saját' }[n.kind] || n.kind }), h('span', { class: 'who', text: who + ' · ' + ago(n.created) }), h('span', { class: 'sp2' }), pin, edit),
      txt, n.stage_label ? h('div', { class: 'stage' }, h('span', { class: 'pill o', text: n.stage_label }), n.plan_file ? h('a', { class: 'btn sm ghost', href: '/api/notes/plan?id=' + encodeURIComponent(n.id), target: '_blank', rel: 'noopener', text: 'Terv megnyitása' }) : null) : null, n.result && n.status !== 'open' ? h('div', { class: 'nt sub', text: n.result }) : null, thread, replyBox, h('div', { class: 'row acts2' }, ...acts));
  }

  /* ---------- Tudás és szabályok ---------- */
  const KNAMES = { company: 'Cégadatok', product: 'Termék', price: 'Ár, tarifa, akció', template: 'Levélminta', rule: 'Szabály', fact: 'Tény és tanulság', playbook: 'Munkafolyamat', style: 'Stílus és megszólítás', permission: 'Engedély', decision: 'Döntés', question: 'Nyitott kérdés' };
  const AREAS = ['levélírás', 'válaszok', 'telegram', 'termék', 'ár', 'email-keresés', 'működés', 'nyelv', 'cég', 'biztonság', 'engedély', 'naptár', 'szlovák'];
  views.knowledge = () => {
    const F = { kind: '', tag: '', q: '' };
    const kinds = h('div', { class: 'chips' }), tags = h('div', { class: 'chips' }), list = h('div', { id: 'kn' });
    const q = h('input', { class: 'fld', type: 'search', placeholder: 'Keresés a tudásban…', 'aria-label': 'Keresés', on: { input: debounce(() => { F.q = q.value; load(); }, 250) } });
    $view.append(h('div', { class: 'page-h' }, h('div', {}, h('h1', { text: 'Tudás és szabályok' }), h('p', { text: 'Cégadatok, playbook, szabályok, megszólítás, döntések és nyitott kérdések. Minden módosítás azonnal érvényes, és a memóriába kerül.' })),
      h('button', { class: 'btn', type: 'button', text: 'Új bejegyzés', on: { click: () => editEntry(null, load) } })),
      h('section', { class: 'card' }, h('div', { class: 'filters' }, kinds, q), h('div', { class: 'filters' }, tags)), list);
    spotlight($view); S.cur = { reload: load };
    async function load() {
      const p = new URLSearchParams(Object.entries(F).filter(([, v]) => v)); const r = await api.get('/api/memory?' + p);
      kinds.replaceChildren(h('button', { class: 'chip' + (!F.kind ? ' on' : ''), type: 'button', text: 'Mind', on: { click: () => { F.kind = ''; load(); } } }),
        ...Object.entries(r.kinds).map(([k, v]) => h('button', { class: 'chip' + (F.kind === k ? ' on' : ''), type: 'button', text: `${v} ${r.counts ? r.counts[k] : ''}`.trim(), on: { click: () => { F.kind = F.kind === k ? '' : k; load(); } } })));
      const chip = ([t, c]) => h('button', { class: 'chip sm' + (F.tag === t ? ' on' : ''), type: 'button', text: `${t} ${c}`, on: { click: () => { F.tag = F.tag === t ? '' : t; load(); } } });
      const area = Object.entries(r.tags).filter(([t]) => AREAS.includes(t)), other = Object.entries(r.tags).filter(([t]) => !AREAS.includes(t)).slice(0, 18);
      tags.replaceChildren(h('span', { class: 'sub', text: 'Terület: ' }), ...area.map(chip), h('span', { class: 'sub', text: ' Egyéb címkék: ' }), ...other.map(chip));
      list.replaceChildren();
      if (!r.items.length) { list.append(h('div', { class: 'card empty' }, h('b', { text: 'Nincs találat' }), 'Próbáljon más szűrést, vagy hozzon létre új bejegyzést.')); return; }
      r.items.forEach((e, i) => { const c = entryCard(e, load); c.style.animationDelay = Math.min(i, 12) * 30 + 'ms'; list.append(c); });
    }
    load();
  };
  function entryCard(e, reload) {
    let answer = null;
    if (e.kind === 'question' && e.status === 'open') {
      const a = h('input', { class: 'fld grow', placeholder: 'Az Ön válasza…', maxlength: 2000, 'aria-label': 'Válasz' });
      answer = h('div', { class: 'row' }, a, h('button', { class: 'btn sm', type: 'button', text: 'Válasz mentése', on: { click: async () => { const r = await api.post('/api/memory/answer', { id: e.id, answer: a.value }); toast(r.ok ? 'Mentve, szabály lett belőle.' : r.msg, r.ok ? 'ok' : 'err'); reload(); refresh(); } } }));
    }
    return h('section', { class: 'card entry' + (e.enabled ? '' : ' off') }, h('div', { class: 'hd' }, h('div', {}, h('div', { class: 'subj', text: e.title }), h('div', { class: 'row' }, h('span', { class: 'pill o', text: KNAMES[e.kind] || e.kind }), ...e.tags.map(t => h('span', { class: 'pill', text: t })),
      e.kind === 'question' ? h('span', { class: 'pill ' + (e.status === 'open' ? 'warn' : 'ok'), text: e.status === 'open' ? 'Nyitott' : 'Megválaszolt' }) : null)),
      h('div', { class: 'row' }, h('label', { class: 'mini-sw', title: e.enabled ? 'Be van kapcsolva' : 'Ki van kapcsolva' }, h('input', { type: 'checkbox', checked: e.enabled, 'aria-label': 'Bekapcsolva', on: { change: async ev => { await api.post('/api/memory/toggle', { id: e.id, on: ev.target.checked }); toast(ev.target.checked ? 'Bekapcsolva.' : 'Kikapcsolva.'); reload(); } } }), h('span', { class: 'sw' }, h('i'))),
        h('button', { class: 'btn sm ghost', type: 'button', text: 'Megnyitás', on: { click: () => editEntry(e, reload) } }))),
      h('p', { class: 'body-prev', text: e.body.length > 260 ? e.body.slice(0, 260) + '…' : e.body }), answer);
  }
  function editEntry(e, reload) {
    const dr = $('#drawer'); let editing = !e; let cur = e ? { ...e } : { kind: 'rule', title: '', body: '', tags: [], data: {}, enabled: true };
    const render = () => {
      const kind = h('select', { class: 'fld', disabled: !!e || !editing, 'aria-label': 'Típus' }, ...Object.entries(KNAMES).filter(([k]) => k !== 'permission' || e).map(([k, v]) => h('option', { value: k, text: v }))); kind.value = cur.kind;
      const title = h('input', { class: 'fld', value: cur.title, maxlength: 120, disabled: !editing, 'aria-label': 'Cím' });
      const body = h('textarea', { class: 'fld', disabled: !editing, 'aria-label': 'Szöveg', rows: 10 }); body.value = cur.body;
      const tags = h('input', { class: 'fld', value: cur.tags.join(', '), disabled: !editing, placeholder: 'címkék, vesszővel elválasztva', 'aria-label': 'Címkék' });
      const st = cur.kind === 'style' ? styleFields(cur, editing) : null;
      const note = h('div', { class: 'sub', id: 'edMsg' });
      const dirty = () => title.value !== cur.title || body.value !== cur.body || tags.value !== cur.tags.join(', ') || (st && st.dirty()) || (!e && (title.value || body.value));
      const save = h('button', { class: 'btn', type: 'button', text: 'Mentés', on: { click: async () => {
        const data = st ? st.read() : cur.data;
        const r = await api.post('/api/memory/save', { id: e ? e.id : '', kind: e ? e.kind : kind.value, title: title.value, body: body.value, tags: tags.value.split(','), data, enabled: cur.enabled, base_version: e ? e.version : null });
        if (r.ok) { toast('Mentve.'); cur = { ...r.entry }; e = r.entry; editing = false; render(); reload(); refresh(); } else note.textContent = r.msg; } } });
      const discard = h('button', { class: 'btn ghost', type: 'button', text: 'Elvetés', on: { click: async () => { if (dirty() && !(await confirmDlg('Elveti a változtatásokat?', 'A nem mentett módosítások elvesznek. Ez nem vonható vissza.', 'Igen, elvetem', true))) return; if (!e) closeDrawer(); else { editing = false; cur = { ...e }; render(); } } } });
      const hist = e ? h('button', { class: 'btn sm ghost', type: 'button', text: 'Korábbi változatok', on: { click: async () => { const r = await api.get('/api/memory/history?id=' + e.id);
        dr.replaceChildren(h('h3', { text: 'Korábbi változatok' }),
          ...(r.history.length ? r.history.map(v => h('div', { class: 'tk' }, h('div', { class: 'nm', text: `${v.v}. változat · ${new Date(v.t * 1000).toLocaleString('hu-HU')}` }), h('button', { class: 'btn sm ghost', type: 'button', text: 'Betöltés', on: { click: () => { cur = { ...cur, title: v.title, body: v.body, tags: v.tags }; editing = true; render(); } } }), h('div', { class: 'ms', text: v.body.slice(0, 120) }))) : [h('div', { class: 'empty', text: 'Még nincs korábbi változat.' })]),
          h('button', { class: 'btn sm ghost', type: 'button', text: 'Vissza', on: { click: render } })); } } }) : null;
      const arch = e ? h('button', { class: 'btn sm ghost', type: 'button', text: 'Archiválás', on: { click: async () => { if (await confirmDlg('Archiválja a bejegyzést?', 'Az agentek nem használják tovább. Később visszahozható.', 'Igen, archiválom', true)) { await api.post('/api/memory/archive', { id: e.id }); closeDrawer(); reload(); } } } }) : null;
      dr.replaceChildren(...[h('h3', { text: e ? e.title : 'Új bejegyzés' }), e ? h('div', { class: 'sub', text: `${e.version}. változat · ${e.author === 'owner' ? 'A tulajdonos' : 'Zero'} · ${ago(e.updated)}` }) : null,
        h('div', { class: 'field' }, h('label', { text: 'Típus' }), kind), h('div', { class: 'field' }, h('label', { text: 'Cím' }), title), h('div', { class: 'field' }, h('label', { text: 'Szöveg' }), body),
        st ? st.node : null, h('div', { class: 'field' }, h('label', { text: 'Címkék' }), tags), note,
        h('div', { class: 'row' }, ...(editing ? [save, discard] : [h('button', { class: 'btn', type: 'button', text: 'Módosítás', on: { click: () => { editing = true; render(); } } })]), h('button', { class: 'btn sm ghost', type: 'button', text: 'Bezárás', on: { click: closeDrawer } })),
        h('div', { class: 'row' }, hist, arch)].filter(Boolean));
    };
    render(); $('#scrim').hidden = false; dr.classList.add('open'); dr.setAttribute('aria-hidden', 'false');
  }
  function styleFields(cur, editing) {
    const d = cur.data || {}, g = h('input', { class: 'fld', value: (d.greetings || []).join(', '), disabled: !editing, 'aria-label': 'Köszönések' }), c = h('input', { class: 'fld', value: d.cta_word || '', disabled: !editing, 'aria-label': 'Felhívás szava' });
    const s = h('input', { class: 'fld', value: d.sender || '', disabled: !editing, 'aria-label': 'Feladó bemutatkozása' });
    const node = h('div', {}, h('div', { class: 'field' }, h('label', { text: 'Megengedett köszönések (vesszővel)' }), g), h('div', { class: 'field' }, h('label', { text: 'A felhívás szava (a levél végén)' }), c), h('div', { class: 'field' }, h('label', { text: 'Feladó bemutatkozása' }), s));
    return { node, dirty: () => g.value !== (d.greetings || []).join(', ') || c.value !== (d.cta_word || '') || s.value !== (d.sender || ''),
             read: () => ({ ...d, greetings: g.value.split(',').map(x => x.trim()).filter(Boolean), cta_word: c.value.trim(), sender: s.value.trim() }) };
  }

  /* ---------- Integrációk ---------- */
  views.integrations = () => {
    const box = h('div', { class: 'cols3 integ', id: 'integ' });
    $view.append(h('div', { class: 'page-h' }, h('div', {}, h('h1', { text: 'Integrációk' }), h('p', { text: 'Telegram, naptár, levelezés és a későbbi telefonhívás. Minden kártyán ott a beállítás menete.' }))), box);
    spotlight($view); S.cur = { reload: load }; load();
    const steps = (...x) => h('ol', { class: 'steps' }, ...x.map(t => h('li', { text: t })));
    async function load() {
      const r = await api.get('/api/integrations'); box.replaceChildren();
      const kr = await api.get('/api/keys');
      box.append(h('section', { class: 'card span-all' }, h('h2', { text: 'API-kulcsok' }),
        h('p', { class: 'sub', text: 'A kulcsok értéke nem látszik, csak a vége. Csere előtt kipróbálom a szolgáltatónál, rossz kulcsot nem mentek el.' }),
        ...kr.items.map(k => keyRow(k, load))));
      const tg = r.telegram;
      box.append(h('section', { class: 'card' }, h('h2', {}, 'Telegram', h('span', { class: 'sp' }), h('span', { class: 'pill ' + (tg.configured ? 'ok' : 'warn'), text: tg.configured ? 'Összekötve' : 'Nincs bot' })),
        h('p', { class: 'sub', text: 'Zero a meglévő Telegram-botján értesít: engedélykérés, új javaslat, napi összefoglaló. Az Ön üzeneteit Zero fogadja és válaszolja meg: Telegramon is vele beszél.' }),
        ...Object.entries(tg.labels).map(([k, v]) => h('div', { class: 'perm' }, h('span', { text: v }), h('label', { class: 'mini-sw' }, h('input', { type: 'checkbox', checked: !!tg.events[k], 'aria-label': v, on: { change: async ev => { await api.post('/api/integrations/telegram', { events: { [k]: ev.target.checked } }); toast('Mentve.'); } } }), h('span', { class: 'sw' }, h('i'))))),
        h('div', { class: 'row' }, h('button', { class: 'btn sm', type: 'button', text: 'Teszt üzenet', on: { click: async () => { const t = await api.post('/api/integrations/telegram/test'); toast(t.msg, t.ok ? 'ok' : 'err'); } } })),
        h('h2', { class: 'sub', text: 'Beállítás' }), steps('A bot adatait a Zero már tartalmazza, új botot nem kell létrehozni.', 'Kattintson a Teszt üzenetre. Ha megérkezik a Telegramra, minden rendben.', 'Ha nem érkezik meg, ellenőrizze az API-kulcsoknál a Telegram-tokent, és hogy írt-e a botnak.', 'Az üzeneteit Zero fogadja, vele beszél Telegramon. Ha nem válaszol, nézze meg az Agentek oldalon Zero „Telegram-beszélgetés” engedélyét.')));
      const g = r.calendar.google, cd = r.calendar;
      const cid = h('input', { class: 'fld', placeholder: 'Ügyfél-azonosító (….apps.googleusercontent.com)', 'aria-label': 'Google ügyfél-azonosító', autocomplete: 'off' }), cs = h('input', { class: 'fld', type: 'password', placeholder: 'Ügyfél-titok', 'aria-label': 'Google ügyfél-titok', autocomplete: 'off' });
      const mins = h('input', { class: 'fld', type: 'number', min: 10, max: 240, value: cd.minutes, 'aria-label': 'Meeting hossza (perc)' }), from = h('input', { class: 'fld', type: 'time', value: cd.from, 'aria-label': 'Kezdés' }), to = h('input', { class: 'fld', type: 'time', value: cd.to, 'aria-label': 'Vége' });
      box.append(h('section', { class: 'card' }, h('h2', {}, 'Naptár', h('span', { class: 'sp' }), h('span', { class: 'pill ' + (g.connected ? 'ok' : 'warn'), text: g.connected ? 'Google összekötve' : 'Meghívó emailben' })),
        h('p', { class: 'sub', text: g.connected ? `Összekötött fiók: ${g.email || 'Google Naptár'}. Zero ütközést ellenőriz, és meghívót küld.` : 'Összekötés nélkül is működik: a foglalás után naptár-meghívót (.ics) küldök emailben, amit minden naptár elfogad.' }),
        h('div', { class: 'field' }, h('label', { text: 'Meeting hossza (perc) és idősáv' }), h('div', { class: 'row' }, mins, from, to, h('button', { class: 'btn sm', type: 'button', text: 'Mentés', on: { click: async () => { const x = await api.post('/api/calendar/defaults', { minutes: parseInt(mins.value, 10), from: from.value, to: to.value }); toast(x.ok ? 'Mentve.' : x.msg, x.ok ? 'ok' : 'err'); } } }))),
        g.has_client ? h('div', { class: 'row' }, g.connected ? h('button', { class: 'btn sm ghost', type: 'button', text: 'Leválasztás', on: { click: async () => { if (await confirmDlg('Leválasztja a Google Naptárt?', 'Zero ezután meghívót küld emailben.', 'Igen, leválasztom', true)) { await api.post('/api/calendar/disconnect'); load(); } } } }) : h('a', { class: 'btn sm', href: '/oauth/google/start', text: 'Összekötés Google-lal' })) : null,
        h('h2', { class: 'sub', text: 'Google összekötés menete' }),
        steps('Nyissa meg a Google Cloud Console-t (console.cloud.google.com), és hozzon létre egy projektet.', 'Kapcsolja be a „Google Calendar API”-t (API-k és szolgáltatások).', 'Az OAuth-hozzájárulási képernyőnél válassza a „Külső” típust, és adja hozzá a saját Google-fiókját tesztfelhasználónak.',
          'Létrehozás: Hitelesítő adatok, OAuth-ügyfél azonosító, típus: „Asztali alkalmazás”.', 'Másolja be ide az ügyfél-azonosítót és a titkot, mentse, majd kattintson az „Összekötés Google-lal” gombra.'),
        h('div', { class: 'field' }, cid, cs), h('div', { class: 'row' }, h('button', { class: 'btn sm', type: 'button', text: 'Kulcsok mentése', on: { click: async () => { const x = await api.post('/api/calendar/client', { client_id: cid.value, client_secret: cs.value }); toast(x.ok ? 'Mentve. Most kattintson az Összekötés gombra.' : x.msg, x.ok ? 'ok' : 'err'); if (x.ok) load(); } } })),
        g.has_client ? h('p', { class: 'sub', text: 'Mentett azonosító: ' + g.client_id_hint }) : null));
      box.append(h('section', { class: 'card' }, h('h2', {}, 'Levelezés', h('span', { class: 'sp' }), h('span', { class: 'pill ' + (r.mail.ok ? 'ok' : 'warn'), text: r.mail.ok ? 'Működik' : 'Nincs beállítva' })),
        h('p', { class: 'sub', text: r.mail.address ? `Küldő postafiók: ${r.mail.address}` : 'A postafiók nincs beállítva.' }), h('p', { class: 'sub', text: 'A postafiókot az API-kulcsoknál és a Beállításoknál kezeli. A jelszó soha nem jelenik meg a felületen.' })));
      box.append(h('section', { class: 'card' }, h('h2', {}, 'AGY (levelezés)', h('span', { class: 'sp' }), h('span', { class: 'pill ' + (r.engine ? 'ok' : 'offline'), text: r.engine ? 'Működik' : 'Nem elérhető' })),
        h('p', { class: 'sub', text: 'Az AGY Zero munkatársa: sorban viszi a magyar és szlovák levelezést. A Telegramot Zero viszi. Zero az API-ján át használja, a szabályai változatlanok.' })));
      box.append(h('section', { class: 'card' }, h('h2', {}, 'Telefonhívás', h('span', { class: 'sp' }), h('span', { class: 'pill', text: 'Tervezett' })),
        h('p', { class: 'sub', text: 'A hívások helye előkészítve: engedélyszint, agent-szerep és naplózás. Szolgáltatót akkor kötünk be, amikor eljutunk ide.' }),
        steps('Szükséges lesz egy telefonszám-szolgáltató és egy hívás-kezelő szolgáltatás kulcsa.', 'Minden hívás engedélykéréssel indul, és a beszélgetés összefoglalója a CRM-be kerül.', 'Addig a „Telefonhívás” engedély tiltva marad.')));
    }
  };

  /* ---------- Válaszok ---------- */
  views.replies = () => {
    const box = h('div', { id: 'rpl' });
    $view.append(h('div', { class: 'page-h' }, h('div', {}, h('h1', { text: 'Válaszok' }), h('p', { text: 'Az ügyfelek válaszai. A Válaszoló javaslatot ír, a küldéshez az Ön engedélye kell.' }))), box);
    spotlight($view); S.cur = { reload: load }; load();
    async function load() {
      const r = await api.get('/api/replies'); box.replaceChildren();
      if (!r.replies.length) { box.append(h('div', { class: 'card empty' }, h('b', { text: r.online ? 'Nincs válasz' : 'Az AGY most nem elérhető' }), r.online ? 'Amikor egy ügyfél válaszol, itt jelenik meg.' : 'Indítsa el az Ügynök-teret.')); return; }
      for (const x of r.replies) box.append(h('section', { class: 'card mail' }, h('div', { class: 'hd' }, h('div', {}, h('div', { class: 'subj', text: x.from || x.addr }), h('div', { class: 'to', text: x.subject + ' · ' + ago(x.at) })),
        h('div', { class: 'row' }, h('span', { class: 'pill', text: { hu: 'Magyar', sk: 'Szlovák', en: 'Angol' }[x.lang] }), x.answered ? h('span', { class: 'pill ok', text: 'Megválaszolva' }) : null, x.decline ? h('span', { class: 'pill offline', text: 'Nem kér' }) : null)),
        h('pre', { text: x.body }), x.answered || x.decline ? null : h('div', { class: 'row' }, h('button', { class: 'btn sm', type: 'button', text: 'Válaszjavaslat kérése', on: { click: async ev => { ev.currentTarget.disabled = true; await api.post('/api/replies/propose', { id: x.id }); toast('A Válaszoló dolgozik, a javaslat az Engedélyeknél jelenik meg.'); } } }))));
      spotlight(box);
    }
  };

  /* ---------- parancssáv ---------- */
  $('#cmdForm').addEventListener('submit', async e => {
    e.preventDefault();
    const inp = $('#cmdInput'), text = inp.value.trim(); if (!text) return;
    const btn = $('#cmdGo'); btn.disabled = true; btn.replaceChildren(h('i', { class: 'spin' }), 'Dolgozom');
    try {
      const r = await api.post('/api/command', { text, source: window.zeroVoiceActive ? 'voice' : 'app' });
      const box = $('#reply'); box.hidden = false; box.replaceChildren(h('b', { text: agentOf(r.agent).name + ': ' }), r.reply || r.msg || '');
      box.style.animation = 'none'; void box.offsetWidth; box.style.animation = ''; clearTimeout(box._t); box._t = setTimeout(() => { box.hidden = true; }, 20000);
      if (r.ok !== false) inp.value = '';
      document.dispatchEvent(new CustomEvent('zero:reply', { detail: r }));
      if (r.ui && r.ui.view) { if (r.ui.filters) Object.assign(S.leadFilters, { country: '', tier: '', status: '', category: '' }, r.ui.filters); go(r.ui.view); }
      refresh();
    } catch (err) { toast('A kapcsolat megszakadt, próbálja újra.', 'err'); }
    finally { btn.disabled = false; btn.replaceChildren('Küldés'); }
  });

  /* ---------- élő küldés kapcsoló ---------- */
  $('#industrySel').addEventListener('change', async e => {
    const v = e.target.value; await api.post('/api/search/auto', { industry: v });
    toast(v ? 'Keresett iparág: ' + v + '.' : 'Minden iparágat keres.'); refresh();
  });
  $('#marketSel').addEventListener('change', async e => {
    const v = e.target.value; const r = await api.post('/api/search/auto', { markets: v === 'both' ? ['HU', 'SK'] : [v] });
    toast(v === 'both' ? 'Mindkét piac dolgozik: magyar és szlovák.' : (v === 'HU' ? 'Csak a magyar piac dolgozik.' : 'Csak a szlovák piac dolgozik.')); refresh();
  });
  $('#searchBtn').addEventListener('click', async e => {
    const b = e.currentTarget; b.disabled = true;
    try { const on = b.getAttribute('aria-pressed') !== 'true'; const r = await api.post('/api/search/auto', { on }); toast(on ? 'Lead-keresés elindítva: magyar és szlovák városokban körbejár.' : 'Lead-keresés leállítva.'); const ap = r; b.classList.toggle('on', ap.search_on); b.setAttribute('aria-pressed', ap.search_on ? 'true' : 'false'); b.textContent = ap.search_on ? 'Lead-keresés leállítása' : 'Lead-keresés indítása'; refresh(); }
    finally { b.disabled = false; }
  });
  $('#liveSwitch').addEventListener('change', async e => {
    const on = e.target.checked; e.target.checked = !on;
    if (on && !(await confirmDlg('Élő küldés bekapcsolása', 'Bekapcsolva a jóváhagyott levelek valóban kimennek a címzetteknek (tiltólista, napi 20-as korlát és szünetek közben is érvényesek). Biztosan bekapcsolja?', 'Igen, bekapcsolom', false))) return;
    const r = await api.post('/api/settings/live_send', { on, confirm: on }); if (r.ok) { e.target.checked = r.live_send; toast(r.live_send ? 'Élő küldés BE.' : 'Élő küldés KI.', r.live_send ? 'warn' : 'ok'); refresh(); } else toast(r.msg || 'Nem sikerült.', 'err');
  });

  /* ---------- fejléc és oldalsáv ---------- */
  function paintChrome(d) {
    const g = d.settings;
    $('#dayNow').textContent = g.day; $('#dayGoal').textContent = '/ ' + g.goal_days;
    const ap = d.autopilot; if (ap) { const is = $('#industrySel'); if (is) { if (is.options.length <= 1) for (const n of ap.industries) is.append(h('option', { value: n, text: n })); if (document.activeElement !== is) is.value = ap.industry || ''; } const ms = $('#marketSel'); if (ms && document.activeElement !== ms) ms.value = ap.markets.length === 2 ? 'both' : ap.markets[0]; const b = $('#searchBtn'); b.classList.toggle('on', ap.search_on); b.setAttribute('aria-pressed', ap.search_on ? 'true' : 'false'); b.textContent = ap.search_on ? 'Lead-keresés leállítása' : 'Lead-keresés indítása'; b.title = ap.search_on ? (ap.running ? 'Fut: ' + ap.current : (ap.waiting_approval ? 'Engedélyre vár (Telegramon is kértem)' : 'Következő keresés hamarosan')) : 'Elindítja a magyar és szlovák térképes keresést, megállás nélkül'; }
    const sw = $('#liveSwitch'); sw.checked = g.live_send; $('#liveBox').classList.toggle('on', g.live_send); $('#liveTxt').textContent = 'Élő küldés: ' + (g.live_send ? 'BE' : 'KI');
    const hl = d.health || { online: !!d.engine.online, issues: d.engine.online ? [] : [{ agent: 'AGY', reason: 'nem elérhető' }] };
    const eng = $('#engPill'); eng.className = 'eng ' + (hl.online ? 'on' : 'off'); $('#engText').textContent = hl.online ? 'Online' : 'Offline';
    const hi = $('#healthIssues'); hi.hidden = hl.online; hi.replaceChildren(...hl.issues.map(x => h('div', { class: 'hi' }, h('b', { text: x.agent }), h('span', { text: ' offline: ' + x.reason }))));
    const c = d.engine.claude || {}; const w = c.d7;
    $('#claudeVal').textContent = w == null ? '–' : Math.round(w) + '% használva';
    const bar = $('#claudeBar'); bar.style.width = (w == null ? 0 : clamp(w, 0, 100)) + '%'; bar.classList.toggle('hi', w >= 85);
    $('#claudeReset').textContent = c.d7_reset ? 'Nullázódik: ' + new Date(c.d7_reset * 1000).toLocaleString('hu-HU', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }) : '';
  }
  $('#burger').addEventListener('click', () => { const on = $('#app').classList.toggle('menu'); $('#burger').setAttribute('aria-expanded', String(on)); });

  /* ---------- adatfrissítés ---------- */
  let inflight = false, again = false;
  async function refresh() {
    if (inflight) { again = true; return; }
    inflight = true;
    try {
      const d = await api.get('/api/dashboard'); S.dash = d;
      if (!S.events.length) { S.events = d.events.slice(); renderFeed(true); }
      paintChrome(d); markNav(); if (S.cur && S.cur.update) S.cur.update(d);
    } catch (e) {
      const eng = $('#engPill'), hi = $('#healthIssues');                       // a szerver nem válaszol: Zero Offline, és látszik az ok
      if (eng && hi) { eng.className = 'eng off'; $('#engText').textContent = 'Offline'; hi.hidden = false; hi.replaceChildren(h('div', { class: 'hi' }, h('b', { text: 'Zero' }), h('span', { text: ' offline: a szerver nem válaszol, újracsatlakozom' }))); }
    }
    finally { inflight = false; if (again) { again = false; setTimeout(refresh, 200); } }
  }
  const kick = debounce(() => { refresh(); if (S.cur && S.cur.reload) S.cur.reload(); }, 450);

  function stream() {
    const es = new EventSource('/api/stream');
    const conn = ok => { const p = $('#liveConn'); if (p) { p.className = 'pill ' + (ok ? 'ok' : 'warn'); p.lastChild.textContent = ok ? 'élő' : 'újracsatlakozás…'; } };
    es.addEventListener('open', () => conn(true));
    es.addEventListener('ev', m => { try { const e = JSON.parse(m.data); pushEvent(e); if (e.kind === 'error') toast(e.text, 'err'); kick(); } catch (x) { /* hibás csomag, kihagyjuk */ } });
    es.addEventListener('error', () => conn(false));
  }

  buildNav();
  const first = (location.hash.match(/#\/(\w+)/) || [])[1] || 'overview';
  refresh().then(() => go(first, false));
  stream();
  setInterval(refresh, 12000);
  setInterval(() => { if (S.cur && S.cur.reload && !document.hidden && /#\/(outbox|replies|approvals|meetings)/.test(location.hash)) S.cur.reload(); }, 8000);       // minden élőben frissül, akkor is, ha épp nem jött esemény
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
})();
