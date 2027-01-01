/* Hangos beszélgetés Zeróval: hallgatás = böngésző (hu-HU, ingyen), beszéd = Zero hangja (/api/tts, ingyenes magyar neurális hang).
   Egy kattintás indítja a beszélgetést: beszél, Zero válaszol és felolvassa, utána újra hallgat. Újabb kattintás leállítja. */
(function () {
  'use strict';
  const btn = document.getElementById('micBtn');
  if (!btn) return;
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) { btn.disabled = true; btn.title = 'Ez a böngésző nem tud beszédet felismerni (Chrome vagy Edge kell).'; return; }

  let on = false, rec = null, audio = null, busy = false;
  const toastMsg = (m) => { try { document.dispatchEvent(new CustomEvent('zero:toast', { detail: m })); } catch (e) { /* nincs gond */ } };

  function setState(state) {            // 'off' | 'listen' | 'think' | 'speak'
    btn.classList.toggle('mic-on', state !== 'off');
    btn.classList.toggle('mic-think', state === 'think');
    btn.classList.toggle('mic-speak', state === 'speak');
    btn.setAttribute('aria-pressed', state === 'off' ? 'false' : 'true');
    btn.title = { off: 'Beszélgetés Zeróval hangon (kattintson, és beszéljen)', listen: 'Hallgatom… (kattintson a leállításhoz)', think: 'Zero gondolkodik…', speak: 'Zero beszél… (kattintson a leállításhoz)' }[state];
  }

  function stopAudio() { if (audio) { audio.pause(); audio = null; } }

  function listen() {
    if (!on || busy) return;
    stopAudio();
    rec = new SR();
    rec.lang = 'hu-HU'; rec.interimResults = false; rec.maxAlternatives = 1; rec.continuous = false;
    let got = false;
    rec.onresult = (ev) => {
      const text = (ev.results[0][0].transcript || '').trim();
      if (!text) return;
      got = true;
      const inp = document.getElementById('cmdInput'), form = document.getElementById('cmdForm');
      inp.value = text; busy = true; setState('think');
      window.zeroVoiceActive = true;
      form.requestSubmit();
    };
    rec.onerror = (ev) => {
      if (ev.error === 'not-allowed' || ev.error === 'service-not-allowed') { toastMsg('A mikrofon nincs engedélyezve a böngészőben.'); stop(); }
    };
    rec.onend = () => { if (on && !got && !busy) setTimeout(listen, 300); };   // csend esetén tovább hallgat
    setState('listen');
    try { rec.start(); } catch (e) { setTimeout(listen, 500); }
  }

  async function speak(text) {
    try {
      const r = await fetch('/api/tts', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Zero': '1' }, body: JSON.stringify({ text }) });
      if (!r.ok) throw new Error('tts');
      const url = URL.createObjectURL(await r.blob());
      audio = new Audio(url);
      setState('speak');
      await new Promise((res) => { audio.onended = res; audio.onerror = res; audio.play().catch(res); });
      URL.revokeObjectURL(url);
    } catch (e) {
      if ('speechSynthesis' in window) {   // tartalék: a gép saját hangja, ha a neurális nem érhető el
        const u = new SpeechSynthesisUtterance(text); u.lang = 'hu-HU';
        setState('speak');
        await new Promise((res) => { u.onend = res; u.onerror = res; speechSynthesis.speak(u); });
      }
    }
  }

  document.addEventListener('zero:reply', async (ev) => {
    if (!window.zeroVoiceActive) return;
    window.zeroVoiceActive = false;
    const r = ev.detail || {};
    const text = r.reply || r.msg || '';
    if (on && text) await speak(text);
    busy = false;
    if (on) listen();
  });

  function stop() {
    on = false; busy = false; window.zeroVoiceActive = false;
    try { if (rec) { rec.onend = null; rec.abort(); } } catch (e) { /* nincs gond */ }
    stopAudio();
    if ('speechSynthesis' in window) speechSynthesis.cancel();
    setState('off');
  }

  btn.addEventListener('click', () => { if (on) stop(); else { on = true; listen(); } });
})();
