// Avanço de hinos por intervalo fixo ou por reconhecimento de voz.
(function () {
  const H = (window.H = window.H || {});

  const stored = H.ls.get('auto', {}) || {};
  const cfg = {
    mode: stored.mode === 'voice' ? 'voice' : 'time',
    // Ritmo em % do andamento previsto para o hino (100 = normal). Versões antigas guardavam segundos por slide.
    speed: Math.min(200, Math.max(50, Math.round(Number(stored.speed) || (Number(stored.seconds) ? 800 / Number(stored.seconds) : 100)))),
    finishSong: ['loop','stay','wall'].includes(stored.finishSong) ? stored.finishSong : 'wall',
    keep: !!stored.keep, showHeard: stored.showHeard !== false,
    voiceSens: Number(stored.voiceSens) || 0.55
  };
  const save = () => H.ls.set('auto', cfg);
  const clamp = (value,min,max) => Math.max(min, Math.min(max,value));
  const now = () => performance.now();
  const textOf = slide => String(slide?.blocks?.[0]?.text || '');
  const eligible = item => !!item?.count && item.kind !== 'bible' &&
    ['harpa','net','internet'].includes(item.source || String(item.id || '').split(':')[0]);
  // Duração prevista de um slide cantado. Quando o slide traz o tempo real (`dur`, vindo da letra
  // sincronizada), vale ele; senão estima pelas sílabas: a congregação canta cerca de 1,9 sílaba por
  // segundo, respira entre os versos e faz uma pausa de ~2 s ao fim da estrofe.
  const SYLLABLES_PER_SECOND = 1.9, BREATH = 0.6, STANZA_PAUSE = 2;
  const syllables = text => (H.norm(text).match(/[aeiou]+/g) || []).length;
  const baseSeconds = slide => {
    if (slide && slide.dur > 0) return slide.dur;
    const text = textOf(slide);
    const lines = text.split('\n').filter(line => line.trim()).length;
    return Math.max(6, syllables(text) / SYLLABLES_PER_SECOND + lines * BREATH + STANZA_PAUSE);
  };
  const estimate = slide => clamp(baseSeconds(slide) * 100 / cfg.speed, 2, 300);
  const fmt = (s) => {
    s = Math.round(s);
    if (s < 60) return s + ' s';
    const m = Math.floor(s / 60), r = s % 60;
    return r ? `${m} min ${r} s` : `${m} min`;
  };
  const totalOf = slides => slides.reduce((sum, slide) => sum + estimate(slide), 0);

  // ---------- Estado ----------
  const E = { on: false, paused: false, mode: cfg.mode, internal: false, acc: 0, dur: 0, last: 0, voiceErr: '' };
  let run = null;   // item em execução: { uid, id, kind, slides, idx }
  let track = null; // último item compatível projetado
  let stopTicker = null;

  // Ticker em Web Worker: não é freado quando a janela do operador fica em segundo plano.
  function makeTicker(ms, fn) {
    let interval = null, worker = null, got = false;
    const fallback = () => { if (worker) { worker.terminate(); worker = null; } if (!interval) interval = setInterval(fn, ms); };
    try {
      const url = URL.createObjectURL(new Blob([`setInterval(function(){postMessage(0)},${ms})`], { type: 'text/javascript' }));
      worker = new Worker(url);
      setTimeout(() => URL.revokeObjectURL(url), 2000);
      worker.onmessage = () => { got = true; fn(); };
      worker.onerror = fallback;
      setTimeout(() => { if (!got && worker) fallback(); }, 800);
    } catch (_) { fallback(); }
    return () => { if (worker) worker.terminate(); if (interval) clearInterval(interval); worker = null; interval = null; };
  }

  // Mantém a tela do computador acordada enquanto o automático roda.
  let lock = null;
  async function wake(on) {
    try {
      if (on && 'wakeLock' in navigator && !lock) { lock = await navigator.wakeLock.request('screen'); lock.addEventListener('release', () => { lock = null; }); }
      else if (!on && lock) { await lock.release(); lock = null; }
    } catch (_) { /* sem suporte ou negado: segue sem */ }
  }
  document.addEventListener('visibilitychange', () => { if (E.on && document.visibilityState === 'visible') wake(true); });

  // ---------- Motor por tempo ----------
  function startSlide() {
    E.acc = 0;
    E.dur = estimate(run && run.slides[run.idx]);
    E.last = now();
    voice.reset();
  }
  function go(i) {
    run.idx = i;
    E.internal = true;
    try {
      if (H.rail.meta().uid === run.uid) H.rail.go(i); else H.project(run.slides[i], { ...run, idx: i, end: i, count: run.slides.length });
    } finally { E.internal = false; }
    startSlide();
  }
  function next() {
    if (!run) return stop();
    if (run.idx < run.slides.length - 1) go(run.idx + 1); else finish();
  }
  function finish() {
    const act = cfg.finishSong;
    if (act === 'loop') { go(0); return; }
    if (act === 'wall') {
      E.internal = true;
      try { H.clear(); } finally { E.internal = false; }
      H.toast('Automático concluído: papel de parede');
    } else H.toast('Automático concluído');
    stop();
  }

  function tick() {
    if (!E.on || E.paused) return;
    const t = now(), dt = Math.max(0, t - E.last);
    E.last = t;
    if (E.mode === 'time') {
      if (H.state.screen === 'normal' && H.state.slide) E.acc += dt / 1000; // tela preta/branca congela a contagem
      if (E.acc >= E.dur) next();
    }
    if (E.on) ui();
  }

  function start() {
    const m = H.rail.meta();
    if (!eligible(m)) { H.toast('O automático está disponível na Harpa e nos louvores da internet.'); return; }
    if (E.mode === 'voice' && !voice.supported()) {
      H.toast('Reconhecimento de voz indisponível neste navegador (use Chrome ou Edge). Usando o modo por tempo.');
      E.mode = cfg.mode = 'time'; save();
    }
    const continuing = !!H.state.slide && !!track && track.uid === m.uid && m.end >= 0;
    run = { ...m, slides: m.slides.slice(), idx: continuing ? m.end : -1 };
    E.on = true; E.paused = false; E.voiceErr = ''; E.last = now();
    if (stopTicker) stopTicker();
    stopTicker = makeTicker(100, tick);
    wake(true);
    if (continuing) startSlide();
    else go(0);
    if (E.mode === 'voice') voice.start();
    ui();
  }
  function pause() { E.paused = true; voice.stop(); H.emit('autopause'); ui(); }
  function resume() { E.paused = false; E.last = now(); E.voiceErr = ''; if (E.mode === 'voice') voice.start(); ui(); }
  function stop() {
    E.on = false; E.paused = false; run = null;
    if (stopTicker) { stopTicker(); stopTicker = null; }
    voice.stop();
    wake(false);
    ui();
  }
  function toggle() { if (!E.on) start(); else if (E.paused) resume(); else pause(); }

  function setMode(m) {
    if (m === 'voice' && !voice.supported()) { H.toast('Reconhecimento de voz indisponível neste navegador (use Chrome ou Edge).'); m = 'time'; }
    cfg.mode = E.mode = m; save();
    if (E.on && !E.paused) { if (m === 'voice') { E.voiceErr = ''; voice.start(); } else { voice.stop(); if (run) startSlide(); } }
    syncSettings();
    ui();
  }
  function setSpeed(value) {
    const fraction = E.dur ? E.acc / E.dur : 0;
    cfg.speed = clamp(Math.round(Number(value)) || 100, 50, 200);
    if (E.on && run) { E.dur = estimate(run.slides[run.idx]); E.acc = fraction * E.dur; }
    save(); H.rail.durations(); syncSettings(); ui();
  }
  // Acompanhamento do canto pedido pelo painel de voz: usa o motor por voz sem mudar o modo salvo.
  function follow(on) {
    if (!on) { if (E.on && E.mode === 'voice') stop(); E.mode = cfg.mode; ui(); return true; }
    if (!voice.supported() || !eligible(H.rail.meta())) return false;
    if (E.on && E.mode === 'voice' && !E.paused) return true;
    E.mode = 'voice';
    if (E.on) { E.paused = false; E.voiceErr = ''; voice.start(); ui(); } else start();
    return true;
  }
  function setSens(value) { cfg.voiceSens = clamp(Number(value) || 0.55, 0.3, 0.9); save(); syncSettings(); }

  // ---------- Reação ao que é projetado ----------
  H.on('slide', (slide) => {
    const m = H.live || { uid: -1, count: 0, idx: -1, end: -1 };
    if (!E.internal) { // projeção manual (clique, setas, outro item)
      if (!eligible(m)) { track = null; if (E.on) stop(); ui(); return; }
      if (E.on) {
        if (run && m.uid === run.uid) { run.idx = m.end; startSlide(); }
        else if (cfg.keep && m.count) { run = { ...m, slides: m.slides.slice(), idx: m.end }; startSlide(); }
        else stop();
      }
    }
    track = { uid: m.uid };
  });
  H.on('clear', () => { track = null; if (E.on) stop(); ui(); });
  H.on('rail', () => ui());
  H.on('cover', () => { E.last = now(); });
  H.on('tick', tick);

  // ---------- Modo voz ----------
  const tokens = (s) => H.norm(s).split(/[^a-z]+/).filter(Boolean);
  function lev(a, b) {
    const m = a.length, n = b.length;
    if (Math.abs(m - n) > 2) return 3;
    let prev = Array.from({ length: n + 1 }, (_, j) => j);
    for (let i = 1; i <= m; i++) {
      const cur = [i];
      for (let j = 1; j <= n; j++) cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      prev = cur;
    }
    return prev[n];
  }
  // Palavras "iguais" para o reconhecimento de voz (tolera plural, pequenas trocas).
  function eq(a, b) {
    if (a === b) return true;
    const mn = Math.min(a.length, b.length);
    if (mn < 3) return false;
    if (mn >= 4 && (a.startsWith(b) || b.startsWith(a)) && Math.abs(a.length - b.length) <= 2) return true;
    if (mn >= 5 && lev(a, b) <= 1) return true;
    return mn >= 8 && lev(a, b) <= 2;
  }
  // Alinha o que foi ouvido à letra do slide pela maior subsequência comum: uma palavra engolida ou trocada
  // pelo reconhecedor só tira aquela palavra e não desmancha o resto. Devolve a fração da letra ouvida e
  // até onde da letra a leitura chegou (índice da última palavra encontrada).
  function align(exp, heard) {
    const hay = heard.slice(-Math.max(60, exp.length * 4)), n = exp.length, m = hay.length;
    const dp = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
    const same = Array.from({ length: n }, (_, i) => hay.map((word) => eq(exp[i], word)));
    for (let i = 1; i <= n; i++) {
      for (let j = 1; j <= m; j++) dp[i][j] = same[i - 1][j - 1] ? dp[i - 1][j - 1] + 1 : Math.max(dp[i - 1][j], dp[i][j - 1]);
    }
    let i = n, j = m, last = -1;
    while (i > 0 && j > 0) {
      if (same[i - 1][j - 1] && dp[i][j] === dp[i - 1][j - 1] + 1) { if (last < 0) last = i - 1; i--; j--; }
      else if (dp[i - 1][j] >= dp[i][j - 1]) i--;
      else j--;
    }
    return { cover: dp[n][m] / n, last };
  }
  // A leitura chegou ao fim da letra? Basta uma das últimas palavras: a última sozinha costuma ser a mal ouvida.
  const reachedEnd = (exp, hit) => hit.last >= exp.length - Math.max(2, Math.round(exp.length * 0.2));
  // Devolve o índice do slide que acabou de ser lido (ou -1). Também detecta pulos de até 2 slides e, se a
  // letra ouvida já passou bem do slide atual sem casar com ele, procura nos slides seguintes.
  function findAdvance(slides, i, win, sens) {
    const seen = slides.slice(0, i + 1).map((slide) => tokens(textOf(slide)).join(' '));
    const test = (j, need) => {
      const exp = tokens(textOf(slides[j]));
      if (!exp.length) return false;
      // Um texto igual ao de um slide já cantado (coro repetido) é ambíguo: não é pulo.
      if (j > i && (win.length < exp.length * 0.5 || seen.includes(exp.join(' ')))) return false;
      const hit = align(exp, win);
      return hit.cover >= need && (exp.length <= 2 ? hit.cover >= 1 : reachedEnd(exp, hit));
    };
    for (let j = i; j <= Math.min(i + 2, slides.length - 1); j++) if (test(j, j === i ? sens : Math.max(sens, 0.7))) return j;
    // Perdeu o fio: já se cantou mais de um slide inteiro sem casar com nenhum dos próximos.
    const here = tokens(textOf(slides[i])).length;
    if (win.length >= here * 1.5) for (let j = i + 3; j < slides.length; j++) if (test(j, Math.max(sens, 0.8))) return j;
    return -1;
  }

  // Quem ouve é o serviço único H.speech; aqui só se consome o texto reconhecido.
  const voice = {
    on: false, finals: [], interim: [], cur: [], consumed: 0, last: '', unsubscribe: null,
    supported() { return H.speech.supported(); },
    reset() { this.consumed = this.cur.length; },
    start() {
      if (this.on) return;
      this.on = true; this.finals = []; this.interim = []; this.cur = []; this.consumed = 0; this.last = '';
      this.unsubscribe = H.speech.subscribe((event) => this.onEvent(event));
      H.speech.acquire('auto');
    },
    stop() {
      if (!this.on) return;
      this.on = false;
      if (this.unsubscribe) { this.unsubscribe(); this.unsubscribe = null; }
      H.speech.release('auto');
    },
    onEvent(event) {
      if (!this.on) return;
      if (event.type === 'state') {
        if (event.state === 'error') { E.voiceErr = event.message; H.toast(event.message); E.paused = true; this.stop(); }
        else E.voiceErr = event.state === 'retrying' ? event.message : '';
        ui();
        return;
      }
      if (event.type === 'final') { this.finals.push(...tokens(event.text)); this.interim = []; }
      else this.interim = tokens(event.text);
      if (this.finals.length > 400) { const drop = this.finals.length - 400; this.finals.splice(0, drop); this.consumed = Math.max(0, this.consumed - drop); }
      this.cur = this.finals.concat(this.interim);
      if (this.consumed > this.cur.length) this.consumed = this.cur.length;
      this.last = this.cur.slice(-7).join(' ');
      voiceCheck();
      ui();
    },
  };

  function voiceCheck() {
    if (!run || !E.on || E.paused || H.state.screen !== 'normal' || E.mode !== 'voice') return;
    const win = voice.cur.slice(voice.consumed);
    if (win.length < 2) return;
    const j = findAdvance(run.slides, run.idx, win, cfg.voiceSens);
    if (j < 0) return;
    voice.consumed = voice.cur.length;
    if (j + 1 < run.slides.length) go(j + 1); else finish();
  }

  // ---------- Interface (cartão na coluna lateral) ----------
  const cache = {};
  const setText = (el, t) => { if (el && cache[el.id] !== t) { cache[el.id] = t; el.textContent = t; } };
  function statusText() {
    if (E.on && run) {
      const n = run.slides.length, pos = `Slide ${Math.min(run.idx + 1, n)} de ${n}`;
      if (E.paused) return E.voiceErr || `Pausado · ${pos}`;
      if (E.mode === 'voice') return E.voiceErr || (cfg.showHeard && voice.last ? `Ouvindo: “${voice.last}”` : `Ouvindo… · ${pos}`);
      const left = Math.max(0, Math.ceil(E.dur - E.acc));
      const hold = H.state.screen !== 'normal' ? ' · em espera' : '';
      return run.idx >= n - 1 ? `${pos} · termina em ${left} s${hold}` : `${pos} · próximo em ${left} s${hold}`;
    }
    const m = H.rail.meta();
    if (!eligible(m)) return 'Selecione um hino da Harpa ou um louvor da internet.';
    return `Pronto · ${m.count} slides · ~${fmt(totalOf(m.slides))}`;
  }
  function ui() {
    const btn = H.$('#autoBtn');
    if (!btn) return;
    H.$('#autoCard').hidden = !E.on && !eligible(H.rail.meta());
    const st = !E.on ? 'off' : E.paused ? 'paused' : 'on';
    if (cache.st !== st) {
      cache.st = st;
      btn.innerHTML = st === 'on' ? `${H.ico('pause')}Pausar` : st === 'paused' ? `${H.ico('play')}Continuar` : `${H.ico('play')}Automático`;
      btn.classList.toggle('primary', st !== 'on');
      H.$('#autoCard').classList.toggle('live', st === 'on');
    }
    H.$$('#autoMode button').forEach((b) => b.classList.toggle('on', b.dataset.m === E.mode));
    H.$('#autoCard').classList.toggle('voice', E.mode === 'voice');
    setText(H.$('#autoSpeed'), cfg.speed + '%');
    H.$$('#autoTempo button').forEach(b => b.setAttribute('aria-pressed', String(+b.dataset.speed === cfg.speed)));
    const bar = H.$('#autoBar');
    if (bar) bar.style.width = (E.on && E.mode === 'time' && E.dur ? clamp(E.acc / E.dur, 0, 1) * 100 : 0).toFixed(1) + '%';
    setText(H.$('#autoStatus'), statusText());
  }

  // ---------- Configurações (aba Configurações) ----------
  function syncSettings() {
    const speed = H.$('#aSpeed');
    if (speed) speed.value = cfg.speed;
    const mode = H.$('#aMode');
    if (mode) mode.value = E.mode;
  }
  function mountSettings() {
    const box = H.$('#autoSettings');
    box.innerHTML = `<h3>Avanço automático dos hinos</h3><p class="lead">Disponível na Harpa e nos louvores da internet, inclusive ao abri-los pelo roteiro. Cada slide dura o previsto para cantá-lo, com pausa entre as estrofes; nos louvores da internet o tempo vem da gravação. 100% é o andamento normal, valores menores deixam mais lento. O modo “Acompanhar a voz” usa o reconhecimento de voz do navegador, que pode enviar o áudio a um serviço online (Google, no Chrome; Microsoft, no Edge).</p>
      <div class="fx"><label for="aSpeed">Ritmo (%)</label><input type="number" id="aSpeed" min="50" max="200" step="5">
      <label for="aMode">Modo</label><select id="aMode"><option value="time">Intervalo fixo</option><option value="voice" ${voice.supported() ? '' : 'disabled'}>Acompanhar a voz (experimental)</option></select>
      <label for="aFinS">Ao terminar</label><select id="aFinS"><option value="wall">Papel de parede</option><option value="stay">Manter o último slide</option><option value="loop">Repetir o hino</option></select></div>
      <label class="ck"><input type="checkbox" id="aKeep"> Continuar ao projetar outro hino compatível</label>`;
    syncSettings();
    H.$('#aSpeed').onchange = e => setSpeed(e.target.value);
    H.$('#aMode').onchange = e => setMode(e.target.value);
    H.$('#aFinS').value = cfg.finishSong;
    H.$('#aFinS').onchange = e => { cfg.finishSong = e.target.value; save(); };
    H.$('#aKeep').checked = cfg.keep;
    H.$('#aKeep').onchange = e => { cfg.keep = e.target.checked; save(); };
  }

  function init() {
    H.$('#autoBtn').onclick = toggle;
    H.$('#autoMode').onclick = (e) => { const b = e.target.closest('[data-m]'); if (b && !b.disabled) setMode(b.dataset.m); };
    H.$('#autoSlow').onclick = () => setSpeed(cfg.speed - 10);
    H.$('#autoTempo').onclick = e => { const b = e.target.closest('[data-speed]'); if (b) setSpeed(+b.dataset.speed); };
    H.$('#autoFast').onclick = () => setSpeed(cfg.speed + 10);
    if (!voice.supported()) {
      const vb = H.$('#autoMode [data-m=voice]');
      vb.disabled = true; vb.title = 'Indisponível neste navegador (use Chrome ou Edge)';
      if (E.mode === 'voice') E.mode = cfg.mode = 'time';
    }
    ui();
  }

  H.auto = {
    cfg, eligible, estimate, baseSeconds, fmt, init, mountSettings, toggle, stop,
    faster: () => setSpeed(cfg.speed + 10), slower: () => setSpeed(cfg.speed - 10),
    follow, setSens, DEFAULT_SENS: 0.55,
    get running() { return E.on; },
    get internal() { return E.internal; },
    get voiceFollowing() { return E.on && E.mode === 'voice'; },
    get paused() { return E.paused; },
  };
})();
