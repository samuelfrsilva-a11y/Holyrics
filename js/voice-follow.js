// Acompanhamento da leitura bíblica pela voz. Compara sequências de palavras ouvidas com o versículo
// atual e os próximos da edição ativa. Nunca avança por tempo: sem evidência, a saída fica parada.
(function () {
  const H = (window.H = window.H || {});

  const SILENCE_MS = 15000, WINDOW = 40, MISS_LIMIT = 2, RESYNC_AHEAD = 8, RESYNC_RUN = 8;
  const words = (text) => H.norm(text).split(/[^a-z0-9]+/).filter(Boolean);
  // Palavras que o reconhecedor escreve diferente do versículo mas soam igual ("sinhor", "coraçao").
  const sound = (w) => w.replace(/ss|sc|xc/g, 's').replace(/ch/g, 'x').replace(/lh/g, 'li').replace(/nh/g, 'ni').replace(/qu/g, 'k')
    .replace(/c(?=[ei])/g, 's').replace(/ge|gi/g, (m) => 'j' + m[1]).replace(/[cç]/g, 'k').replace(/^h/, '').replace(/[zx]/g, 's')
    .replace(/y/g, 'i').replace(/w/g, 'u').replace(/[mn](?=\b)/g, '').replace(/(.)\1+/g, '$1').replace(/[eo](?=\b)/g, (m) => (m === 'e' ? 'i' : 'u'));
  const near = (a, b) => a === b
    || (Math.min(a.length, b.length) >= 5 && Math.abs(a.length - b.length) <= 1 && distance(a, b) <= 1)
    || (Math.min(a.length, b.length) >= 4 && sound(a) === sound(b))
    || H.voiceLearn.same(a, b);
  function distance(a, b) {
    let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
    for (let i = 1; i <= a.length; i++) {
      const row = [i];
      for (let j = 1; j <= b.length; j++) row[j] = Math.min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      prev = row;
    }
    return prev[b.length];
  }
  const HESITATION = new Set(['eh', 'ah', 'uh', 'hum', 'hm', 'ahn', 'ahm', 'ne', 'hmm', 'uhm']);
  // Maior trecho comum, na mesma ordem, entre o que foi ouvido e o versículo. Aguenta gagueira ("se se
  // senhor"), hesitação ("ahn"), uma palavra engolida e uma palavra trocada pelo reconhecedor.
  function longestRun(heard, verse) {
    let best = { len: 0, at: 0, end: 0, to: 0 };
    for (let i = 0; i < heard.length; i++) {
      for (let j = 0; j < verse.length; j++) {
        let k = i, m = j, len = 0, gaps = 0;
        while (k < heard.length && m < verse.length) {
          if (near(heard[k], verse[m])) { len++; k++; m++; continue; }
          if (!len) break;
          const stutter = HESITATION.has(heard[k]) || heard[k] === heard[k - 1]
            || (heard[k].length <= 3 && heard[k + 1] && heard[k + 1].startsWith(heard[k]));
          if (stutter) { k++; continue; }
          if (gaps >= 2) break;
          if (m + 1 < verse.length && near(heard[k], verse[m + 1])) { m++; gaps++; continue; } // palavra engolida
          if (k + 1 < heard.length && near(heard[k + 1], verse[m])) { k++; gaps++; continue; } // palavra a mais
          if (k + 1 < heard.length && m + 1 < verse.length && near(heard[k + 1], verse[m + 1])) { k++; m++; gaps++; continue; } // trocada
          break;
        }
        if (len > best.len) best = { len, at: j, end: m, to: k }; // to: até onde, no que foi ouvido, o trecho vai
      }
    }
    return best;
  }
  const contains = (verse, phrase) => {
    for (let j = 0; j + phrase.length <= verse.length; j++) if (phrase.every((word, k) => near(word, verse[j + k]))) return true;
    return false;
  };

  // Maior trecho seguido de palavras idênticas: o que separa uma edição da outra são as palavras que
  // mudam, e o reconhecimento aproximado de longestRun apagaria justamente essa diferença.
  function exactRun(heard, verse) {
    let best = 0;
    for (let i = 0; i < heard.length; i++) {
      for (let j = 0; j < verse.length; j++) {
        let len = 0;
        while (i + len < heard.length && j + len < verse.length && heard[i + len] === verse[j + len]) len++;
        if (len > best) best = len;
      }
    }
    return best;
  }
  const EDITION_MIN = 4, EDITION_LEAD = 2;

  // api: { snapshot() → {last, verses[], version} | null, advance(index), countElsewhere(frase), onChange(state, reason),
  //        editions() → [{version, verses[]}], switchEdition(version) → Promise, onEdition(from, to) }
  H.readAlong = (api) => {
    let on = false, state = 'idle', reason = '', finals = [], interim = [], seenAt = -1, evidenceAt = -1, misses = 0, quiet = null, switching = false;
    // Ritmo e estabilidade de quem lê, medidos pelos resultados do reconhecedor (nunca pelo áudio), e quantas
    // vezes seguidas o fim do versículo atual já apareceu sem ser confirmado.
    const rhythm = H.voiceAdapt.tracker('read'), heardBy = H.voiceAdapt.ledger(words);
    let endHits = 0, resent = false;
    // Palavras da frase em andamento que já foram usadas: o reconhecedor repete a frase inteira a cada parcial
    // e no final, e o que já valeu para um versículo não pode contar de novo para o seguinte.
    let cut = 0, flight = 0, lastAll = [];

    const change = (next, why = '') => {
      if (state === next && reason === why) return;
      state = next; reason = why;
      api.onChange(state, reason);
    };
    const hay = () => finals.concat(interim).slice(-WINDOW);
    const clearWindow = () => { finals = []; interim = []; misses = 0; evidenceAt = -1; cut = flight; endHits = 0; };
    const arm = () => {
      if (quiet) clearTimeout(quiet);
      quiet = setTimeout(() => { quiet = null; if (on && state === 'following') change('paused', 'silence'); }, SILENCE_MS);
    };
    const need = (verse) => Math.min(3, verse.length);
    // Cada versículo concluído ensina à memória coletiva como o reconhecedor costuma errar.
    const learn = (heard, verse) => { if (api.learn && verse.length) api.learn(heard, verse, near); };

    // Se o que se ouve bate melhor com outra edição (no versículo atual ou nos dois seguintes), troca já.
    function detectEdition(snap, isFinal, tokens) {
      if (!api.editions || switching) return switching;
      const heard = hay();
      let active = 0, winner = null;
      const scores = api.editions().map((edition) => {
        const score = Math.max(0, ...[0, 1, 2].map((k) => exactRun(heard, words(edition.verses[snap.last + k] || ''))));
        if (edition.version === snap.version) active = score;
        return { version: edition.version, score };
      });
      for (const item of scores) if (item.version !== snap.version && item.score >= EDITION_MIN && (!winner || item.score > winner.score)) winner = item;
      if (!winner || winner.score < active + EDITION_LEAD) return false;
      switching = true;
      Promise.resolve(api.switchEdition(winner.version)).catch(() => {}).then(() => {
        switching = false;
        if (api.onEdition) api.onEdition(snap.version, winner.version);
        const again = on && api.snapshot();
        if (again) {
          seenAt = again.last;
          if (state === 'paused' && reason === 'not-live') change('following'); // a fala durante a troca viu o telão em transição
          evaluate(again, isFinal, tokens);
        }
      });
      return true;
    }

    function evaluate(snap, isFinal, tokens) {
      const current = words(snap.verses[snap.last] || '');
      const next = words(snap.verses[snap.last + 1] || ''), after = words(snap.verses[snap.last + 2] || '');
      const heard = hay();
      const here = longestRun(heard, current), one = next.length ? longestRun(heard, next) : { len: 0 };
      const two = after.length ? longestRun(heard, after) : { len: 0 };

      const readingNow = here.len >= need(current) && current.length > 0;
      if (readingNow) { evidenceAt = snap.last; misses = 0; if (state === 'paused') change('following'); }

      // Evidência de que o próximo versículo começou a ser lido. Versículos parecidos são comuns na Bíblia
      // (João 3:3 e 3:5): um trecho que não passa do ponto até onde o versículo atual explica o que foi ouvido
      // é só o atual lido, não o seguinte.
      const explained = (found) => here.len >= 3 && found.to <= here.to;
      let target = -1, run = null, verse = null;
      if (next.length && one.len >= need(next) && !explained(one)) { target = snap.last + 1; run = one; verse = next; }
      else if (after.length && two.len >= Math.max(5, need(after)) && !explained(two)) { target = snap.last + 2; run = two; verse = after; }
      // A leitura chegou ao fim do versículo atual: passa já, sem esperar o próximo começar. O fim é a ÚLTIMA palavra
      // (here.end é exclusivo): faltando ela, o versículo continua na tela, mesmo com todas as outras lidas. Se o
      // trecho lido cobre o versículo e termina nela exata, avança no parcial; com falhas demais, ou com a última
      // palavra só aproximada, espera o resultado final ou eventos consistentes (nunca o tempo).
      const P = rhythm.params();
      const atEnd = readingNow && next.length && here.end >= current.length && here.len >= Math.min(4, current.length);
      endHits = atEnd ? endHits + (resent ? 0 : 1) : 0;  // o mesmo parcial reenviado não é evidência nova
      if (target < 0 && atEnd) {
        const covered = here.len >= Math.ceil(current.length * (1 - P.tol)), exact = heard[here.to - 1] === current[current.length - 1];
        const settled = isFinal || !interim.length;
        const proceed = covered && exact || settled || endHits >= P.confirm + 1;
        H.voiceAdapt.note({ origin: 'read', verse: snap.last, final: isFinal, why: 'fim', covered, exact, settled, hits: endHits, wait: !proceed, params: P });
        if (proceed) { target = snap.last + 1; run = null; rhythm.sample('omit', 1 - here.len / Math.max(1, here.end - here.at)); }
      }
      // Perdeu o fio (pausado por comentário ou silêncio) e a leitura seguiu adiante: um trecho longo, que não
      // existe em nenhum outro lugar, de um dos próximos versículos reencontra o ponto sem esperar o operador.
      if (target < 0 && state === 'paused' && (reason === 'comment' || reason === 'silence')) {
        for (let k = 3; k <= RESYNC_AHEAD && target < 0; k++) {
          const far = words(snap.verses[snap.last + k] || '');
          if (!far.length) break;
          const found = longestRun(heard, far);
          if (found.len < RESYNC_RUN) continue;
          const phrase = far.slice(found.at, found.at + found.len).join(' ');
          if (api.countElsewhere(phrase) === 0) { target = snap.last + k; run = found; verse = far; }
        }
      }
      if (target >= 0 && run) {
        const phrase = verse.slice(run.at, run.at + run.len);
        // Igual ao versículo atual (repetição): só vale com um trecho longo.
        if (contains(current, phrase.slice(0, need(current) || 1)) && run.len < 5) target = -1;
        else if (api.countElsewhere(phrase.join(' ')) > 0 && evidenceAt !== snap.last) { change('paused', 'parallel'); return; }
      }
      if (target >= 0) {
        change('following');
        if (readingNow) learn(heard, current);
        clearWindow(); evidenceAt = target; seenAt = target;
        api.advance(target);
        return;
      }
      if (isFinal && tokens.length >= 3 && !readingNow && one.len < 2 && two.len < 2) {
        if (++misses >= MISS_LIMIT) change('paused', 'comment');
      } else if (isFinal && (readingNow || one.len >= 2)) misses = 0;
    }

    return {
      get state() { return state; },
      get reason() { return reason; },
      get on() { return on; },
      start() {
        if (on) return;
        on = true; flight = 0; lastAll = []; clearWindow(); seenAt = -1; heardBy.clear();
        change(api.snapshot() ? 'following' : 'paused', api.snapshot() ? '' : 'not-live');
        arm();
      },
      stop() {
        on = false; flight = 0; clearWindow(); seenAt = -1; heardBy.clear();
        if (quiet) { clearTimeout(quiet); quiet = null; }
        change('idle');
      },
      // O operador mudou o versículo ou o item: o que foi ouvido antes deixa de valer.
      reset() { clearWindow(); seenAt = -1; heardBy.clear(); rhythm.forget(); if (on && state === 'paused' && reason === 'silence') change('following'); },
      // Reconexão: o parcial da sessão anterior não vale; o que já foi confirmado (resultados finais) fica.
      forget() { interim = []; cut = 0; lastAll = []; flight = 0; endHits = 0; heardBy.dropPartials(); rhythm.forget(); },
      feed(event) {
        if (!on) return;
        const all = words(event.text);
        if (!all.length) return;
        const isFinal = event.type === 'final';
        arm();
        const snap = api.snapshot();
        if (!snap) { change('paused', 'not-live'); return; }
        // Só a fala ouvida com um versículo no ar mede o ritmo de leitura: o canto de um hino e a pregação não.
        const update = heardBy.feed(event);
        resent = !!update.duplicate;
        rhythm.observe(update);
        // Outro versículo na tela (por mim ou pelo operador): o que foi ouvido antes não vale para ele.
        if (seenAt !== snap.last) { clearWindow(); seenAt = snap.last; if (state === 'paused' && reason === 'not-live') change('following'); }
        // O que já foi usado da frase em andamento só vale até onde ela ia antes deste resultado.
        flight = isFinal ? 0 : all.length;
        // Só continua a mesma frase se o início bate com o que se ouviu antes (o reconhecedor também troca a frase inteira).
        if (cut) {
          const n = Math.min(cut, all.length);
          let same = 0;
          for (let i = 0; i < n; i++) if (all[i] === lastAll[i]) same++;
          if (same < n * 0.5) cut = 0;
        }
        lastAll = isFinal ? [] : all;
        const tokens = all.slice(cut);
        if (isFinal) { finals.push(...tokens); interim = []; cut = 0; } else interim = tokens;
        if (finals.length > 100) finals = finals.slice(-100);
        if (detectEdition(snap, event.type === 'final', tokens)) return; // reavalia quando a troca terminar
        evaluate(snap, event.type === 'final', tokens);
      },
    };
  };
  H.readAlong.near = near;
})();
