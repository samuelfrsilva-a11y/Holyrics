// Avanço de hinos por intervalo fixo ou por reconhecimento de voz.
(function () {
  const H = (window.H = window.H || {});

  const stored = H.ls.get('auto', {}) || {};
  const cfg = {
    mode: stored.mode === 'voice' ? 'voice' : 'time',
    // Ritmo em % do andamento previsto para o hino (100 = normal). Versões antigas guardavam segundos por slide.
    speed: Math.min(200, Math.max(50, Math.round(Number(stored.speed) || (Number(stored.seconds) ? 800 / Number(stored.seconds) : 100)))),
    finishSong: ['loop','stay','wall'].includes(stored.finishSong) ? stored.finishSong : 'wall',
    keep: !!stored.keep, showHeard: stored.showHeard !== false
  };
  const save = () => H.ls.set('auto', cfg);
  // A sensibilidade manual (1 a 9) deixou de existir: o valor antigo sai de hw_auto e os demais ajustes ficam.
  if ('voiceSens' in stored) save();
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
  // keep: a troca veio da própria voz; o que foi ouvido além do fim do slide anterior vale para o novo.
  function startSlide(keep) {
    E.acc = 0;
    E.dur = estimate(run && run.slides[run.idx]);
    E.last = now();
    voice.reset(keep);
  }
  function go(i, keep) {
    run.idx = i;
    E.internal = true;
    try {
      if (H.rail.meta().uid === run.uid) H.rail.go(i); else H.project(run.slides[i], { ...run, idx: i, end: i, count: run.slides.length });
    } finally { E.internal = false; }
    startSlide(keep);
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
  // O avanço do canto só obedece ao texto: nada aqui olha volume, silêncio, ganho ou o relógio. A decisão compara o
  // que foi ouvido com a letra do slide atual e só passa para o PRÓXIMO slide diante de evidência do fim dele.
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
  function same(a, b) {
    if (a === b) return true;
    const mn = Math.min(a.length, b.length);
    if (mn < 3) return false;
    if (mn >= 4 && (a.startsWith(b) || b.startsWith(a)) && Math.abs(a.length - b.length) <= 2) return true;
    if (mn >= 5 && lev(a, b) <= 1) return true;
    return mn >= 8 && lev(a, b) <= 2;
  }
  let eqMemo = new Map();
  function eq(a, b) {
    if (a === b) return true;
    const key = a + '|' + b;
    let known = eqMemo.get(key);
    if (known === undefined) {
      if (eqMemo.size > 6000) eqMemo = new Map();
      known = same(a, b);
      eqMemo.set(key, known);
    }
    return known;
  }
  // Alinhamento monótono da letra com o que foi ouvido (maior subsequência comum aproximada): uma palavra engolida
  // ou trocada só tira aquela palavra. Cada palavra ouvida serve a uma só palavra da letra e, entre alinhamentos do
  // mesmo tamanho, vale o que usa as primeiras palavras da letra: um trecho repetido no fim (coro, refrão) não pode
  // "emprestar" as palavras já cantadas das linhas anteriores e parecer que o fim foi cantado.
  function pairsOf(exp, heard) {
    const n = exp.length, m = heard.length;
    if (!n || !m) return [];
    const ok = exp.map((word) => heard.map((other) => eq(word, other)));
    const best = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
    for (let i = n - 1; i >= 0; i--) {
      for (let j = m - 1; j >= 0; j--) best[i][j] = ok[i][j] ? best[i + 1][j + 1] + 1 : Math.max(best[i + 1][j], best[i][j + 1]);
    }
    const pairs = [];
    for (let i = 0, j = 0; i < n && j < m;) {
      if (ok[i][j]) { pairs.push([i, j]); i++; j++; }
      else if (best[i][j + 1] >= best[i + 1][j]) j++;
      else i++;
    }
    return pairs;
  }
  // A letra de um slide: palavras, e onde começa a última linha (a que fecha a unidade).
  let unitMemo = new Map();
  // O que há de cantável na letra, linha a linha. A letra projetada não muda; só o modelo do acompanhamento ignora
  // o que ninguém canta: pontuação isolada, créditos ("Autor: ...") e a marcação de repetição "(bis)", "(2x)" ou
  // "(x2)", que repete a linha (a segunda vez também precisa ser cantada antes de o slide passar).
  const CREDIT = /^\s*(autor|autora|autores|letra|musica|traducao|versao|compositor|compositora|fonte)\s*:/;
  const REPEAT = /\(\s*(bis|\d\s*x|x\s*\d)\s*\)\s*$|\s\bbis\b\s*$/i;
  function lyricLines(text) {
    const out = [];
    for (const raw of String(text || '').split(/\r?\n/)) {
      if (CREDIT.test(H.norm(raw))) continue;
      let line = raw, times = 1;
      const mark = REPEAT.exec(line);
      if (mark) { line = line.slice(0, mark.index); times = /bis/i.test(mark[1] || 'bis') ? 2 : Math.min(3, Number(/\d/.exec(mark[1])[0]) || 2); }
      const words = tokens(line);
      for (let k = 0; k < times && words.length; k++) out.push(words);
    }
    return out;
  }
  function unitOf(slide) {
    const text = textOf(slide);
    let unit = unitMemo.get(text);
    if (!unit) {
      if (unitMemo.size > 300) unitMemo = new Map();
      const exp = [];
      let last = 0;
      for (const words of lyricLines(text)) { last = exp.length; exp.push(...words); }
      unit = { exp, last, text: exp.join(' ') };
      unitMemo.set(text, unit);
    }
    return unit;
  }
  // O que o alinhamento diz de um slide: quantas palavras da letra foram ouvidas antes e na última linha, onde o
  // trecho começa e termina na letra e no que foi ouvido, e se a última palavra foi ouvida (exata ou aproximada).
  function measure(unit, heard) {
    const { exp, last } = unit, n = exp.length;
    const got = new Array(n).fill(-1);
    for (const [e, h] of pairsOf(exp, heard)) got[e] = h;
    const m = { pre: 0, tail: 0, firstE: -1, lastE: -1, firstH: -1, lastH: -1 };
    for (let e = 0; e < n; e++) {
      if (got[e] < 0) continue;
      if (e < last) m.pre++; else m.tail++;
      if (m.firstE < 0) { m.firstE = e; m.firstH = got[e]; }
      m.lastE = e; m.lastH = got[e];
    }
    m.matched = m.pre + m.tail;
    m.end = got[n - 1] >= 0;
    m.exactEnd = m.end && heard[got[n - 1]] === exp[n - 1];
    return m;
  }
  // Maior trecho seguido em comum entre duas listas de palavras.
  function sharedRun(a, b) {
    let best = 0;
    for (let i = 0; i < a.length; i++) {
      for (let j = 0; j < b.length; j++) {
        let k = 0;
        while (i + k < a.length && j + k < b.length && eq(a[i + k], b[j + k])) k++;
        if (k > best) best = k;
      }
    }
    return best;
  }
  const rate = (m) => {
    const span = m.lastE - m.firstE + 1, hspan = m.lastH - m.firstH + 1;
    return { omit: (span - m.matched) / span, extra: (hspan - m.matched) / hspan };
  };

  // Decide, com o que foi ouvido (win) e os parâmetros atuais (P), se o slide i terminou. Devolve a medida do slide
  // atual e, se houver evidência, o veredito: to = slide que passa a valer, upTo = quantas palavras ouvidas já valeram.
  //  fim: a última palavra e pelo menos dois terços da última linha foram ouvidos, depois das linhas anteriores
  //       (que precisam estar presentes, menos as omissões que a tolerância permite). Sem a última palavra, nada.
  //  inicio-do-proximo: o fim foi omitido pelo reconhecedor, mas as linhas anteriores estão lá e logo depois vem uma
  //       sequência própria do começo do próximo slide, que não existe no atual.
  //  reposicionar: a fala não tem nada a ver com o slide atual e completa, sem falta, um dos seguintes ainda não cantado.
  // "clean" avança já no parcial; "ambiguous" espera confirmação (resultado final ou eventos consistentes).
  function judge(slides, i, win, P) {
    const unit = unitOf(slides[i]), n = unit.exp.length;
    if (!n) return { m: null, verdict: null };
    const look = Math.max(60, Math.ceil(n * P.look)), off = Math.max(0, win.length - look), heard = win.slice(off);
    const m = measure(unit, heard);
    const tailLen = n - unit.last, preLen = unit.last;
    const tailNeed = !preLen ? Math.ceil(tailLen * 0.8) : tailLen <= 2 ? tailLen : Math.ceil(tailLen * 0.66);
    const preNeed = Math.ceil(preLen * (1 - P.tol));
    if (m.end && m.tail >= tailNeed && m.pre >= preNeed) {
      const clean = m.exactEnd && m.tail === tailLen && m.pre >= Math.ceil(preLen * (1 - Math.min(P.tol, 0.10)));
      return { m, verdict: { kind: clean ? 'clean' : 'ambiguous', why: 'fim', to: i + 1, upTo: off + m.lastH + 1, proofTo: off + m.lastH + 1 } };
    }
    const next = slides[i + 1];
    if (next && m.matched >= Math.ceil(n * 0.6)) {
      const first = unitOf(next).exp, size = Math.min(P.recover, first.length), after = heard.slice(m.lastH + 1);
      // size palavras, em ordem e juntas, entre as size+1 de uma janela do começo do próximo slide (uma pode ter sido
      // mal ouvida) e que não existam no atual. Se o começo repete o atual, ou foi perdido, vale a primeira janela
      // seguinte que seja própria do próximo slide: cantá-la prova que o atual terminou.
      for (let at = 0; size >= 3 && at <= Math.min(8, first.length - size); at++) {
        const own = first.slice(at, at + size);
        if (sharedRun(unit.exp, own) >= Math.min(3, size)) continue;
        const run = pairsOf(first.slice(at, at + size + 1), after);
        if (run.length >= size && run[run.length - 1][1] - run[0][1] < size + 3) {
          return { m, verdict: { kind: 'ambiguous', why: 'inicio-do-proximo', to: i + 1, upTo: off + m.lastH + 1, proofTo: off + m.lastH + 1 + run[run.length - 1][1] + 1 } };
        }
      }
    }
    if (m.matched < n * 0.35 && win.length >= 6) {
      const seen = new Set(slides.slice(0, i + 1).map((slide) => unitOf(slide).text));
      for (let j = i + 1; j < slides.length && j <= i + 4; j++) {
        const other = unitOf(slides[j]);
        // O coro se repete por natureza: cantado "fora de hora" ele não prova a posição. Só estrofes reposicionam.
        if (!other.exp.length || seen.has(other.text) || /^coro/i.test(slides[j].label || '')) continue;
        const mj = measure(other, heard), len = other.exp.length - other.last;
        if (mj.end && mj.exactEnd && mj.tail === len && mj.pre >= Math.ceil(other.last * 0.9)) {
          return { m, verdict: { kind: 'ambiguous', why: 'reposicionar', to: j + 1, upTo: off + mj.lastH + 1, proofTo: off + mj.lastH + 1, extra: 1 } };
        }
      }
    }
    return { m, verdict: null };
  }

  // Quem ouve é o serviço único H.speech; aqui só se consome o texto reconhecido. O razão guarda cada resultado
  // pela chave (sessão:índice) e o estimador "song" mede o canto para ajustar os parâmetros da decisão.
  const song = H.voiceAdapt.tracker('song'), ledger = H.voiceAdapt.ledger(tokens);
  let movedAt = 0;
  const voice = {
    on: false, unsubscribe: null, hits: 0, hitKey: '', sampled: -1,
    supported() { return H.speech.supported(); },
    // Troca manual ou slide novo: o que foi ouvido até agora vale para o anterior. Pela voz (keep), o que vier
    // depois do fim reconhecido fica para o slide novo.
    reset(keep) {
      if (!keep) ledger.consumeAll();
      this.hits = 0; this.hitKey = ''; this.sampled = -1;
    },
    get last() { return ledger.recent(7).join(' '); },
    start() {
      if (this.on) return;
      this.on = true; ledger.clear(); this.reset();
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
      const update = ledger.feed(event);
      if (!update.ignored) {
        song.observe(update);
        voiceCheck(update, event.type === 'final');
      }
      ui();
    },
  };

  // Aprende com o trecho bem alinhado: omissões no meio e palavras a mais, uma amostra a cada 4 palavras de avanço.
  function learnRhythm(m) {
    if (!m || m.matched < 6 || m.lastE < voice.sampled + 4) return;
    voice.sampled = m.lastE;
    const seen = rate(m);
    song.sample('omit', seen.omit);
    song.sample('extra', seen.extra);
  }

  function voiceCheck(update, final) {
    for (let step = 0; step < 2; step++) {
      if (!run || !E.on || E.paused || H.state.screen !== 'normal' || E.mode !== 'voice') return;
      const win = ledger.words();
      if (win.length < 2) return;
      const P = song.params(), { m, verdict } = judge(run.slides, run.idx, win, P);
      learnRhythm(m);
      if (!verdict) { voice.hits = 0; voice.hitKey = ''; return; }
      const id = verdict.why + ':' + verdict.to;
      // Um parcial reenviado sem nenhuma mudança não traz informação nova: não conta como confirmação.
      voice.hits = voice.hitKey === id ? voice.hits + (update.duplicate ? 0 : 1) : 1;
      voice.hitKey = id;
      // Evidência ambígua: o resultado final do reconhecedor (a prova já fechada) ou, além do evento que a trouxe,
      // `confirm` eventos DIFERENTES que a mantêm. Reenvio idêntico e tempo nunca confirmam.
      const settled = ledger.settled(verdict.proofTo);
      const wait = verdict.kind !== 'clean' && !settled && voice.hits < P.confirm + 1 + (verdict.extra || 0);
      H.voiceAdapt.note({ origin: 'song', slide: run.idx, key: update.key, final, kind: verdict.kind, why: verdict.why, to: verdict.to, hits: voice.hits, wait, params: P });
      if (wait) return;
      movedAt = now();
      ledger.consumeTo(verdict.upTo);
      if (verdict.to < run.slides.length) go(verdict.to, true); else { finish(); return; }
    }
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
    follow, judge, lyricLines, unit: unitOf, movedAt: () => movedAt, heard: () => ledger.words().slice(),
    get running() { return E.on; },
    get internal() { return E.internal; },
    get voiceFollowing() { return E.on && E.mode === 'voice'; },
    get paused() { return E.paused; },
  };
})();
