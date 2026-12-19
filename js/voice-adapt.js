// Adaptação automática do acompanhamento por voz (canto e leitura). Dois pedaços pequenos, só em memória:
//  - o razão (ledger): guarda o texto de cada resultado do reconhecedor pela sua chave (sessão:índice), sabe quais
//    palavras já valeram para um slide e separa o que é fala nova de revisão e de reenvio;
//  - o estimador (tracker): mede ritmo, instabilidade das revisões, omissões internas e palavras a mais, e devolve
//    os parâmetros que a decisão usa. Não grava nada, não olha o áudio e não depende de volume ou de confiança.
(function () {
  const H = (window.H = window.H || {});
  const now = () => performance.now();
  const clamp = (value, min, max) => Math.max(min, Math.min(max, value));

  // Silêncio maior que PAUSE_MS interrompe a medida do ritmo; maior que FORGET_MS devolve tudo ao padrão.
  // Um intervalo só vira amostra de ritmo com pelo menos BATCH_MS (o navegador agrupa entregas) e no máximo
  // MAX_INTERVAL_MS (acima disso é atraso ou pausa, não canto).
  const PAUSE_MS = 6000, FORGET_MS = 90000, BATCH_MS = 300, MAX_INTERVAL_MS = 5000, REPLAY_MS = 4000;
  // Valores de partida (sem nenhuma evidência): o estimador só se afasta deles na medida em que a fala recente pede.
  // pace: palavras novas por segundo. revise: fração de parciais que mudam palavras já ditas. omit: fração de palavras
  // da letra puladas no meio do trecho bem alinhado. extra: fração de palavras ouvidas a mais no mesmo trecho.
  const BASE = {
    song: { pace: 1.6, revise: 0.15, omit: 0.10, extra: 0.15 },
    read: { pace: 2.6, revise: 0.15, omit: 0.06, extra: 0.10 },
  };

  // Amostras recentes com peso decrescente no tempo e um peso fixo para o valor de partida: com poucos dados o
  // resultado fica perto do padrão, com dados novos e consistentes ele se afasta, e sem dados ele volta sozinho.
  function series(size, tau, prior, strength) {
    let items = [];
    return {
      push(x, t) { items.push({ x, at: t }); if (items.length > size) items.shift(); },
      // skip: ignora as últimas amostras (para comparar o que é recente com o que veio antes).
      est(t, skip = 0) {
        let weight = strength, sum = prior * strength;
        for (const item of items.slice(0, items.length - skip)) { const w = Math.exp(-Math.max(0, t - item.at) / tau); weight += w; sum += w * item.x; }
        return sum / weight;
      },
      last(n) { return items.slice(-n).map((item) => item.x); },
      trim(n) { items = items.slice(-n); },
      get size() { return items.length; },
      clear() { items = []; },
    };
  }

  const trackers = {}, ledgers = new Set(), frozen = {};

  function tracker(kind) {
    if (trackers[kind]) return trackers[kind];
    const base = BASE[kind];
    let pace, revise, omit, extra, acc, lastAt;
    const build = () => {
      pace = series(16, 60000, base.pace, 3); revise = series(24, 90000, base.revise, 6);
      omit = series(10, 180000, base.omit, 3); extra = series(10, 180000, base.extra, 4);
      acc = null; lastAt = 0;
    };
    build();
    // Mudança brusca e sustentada de ritmo (outra pessoa, outro andamento): as 4 amostras mais recentes, todas muito
    // acima ou abaixo do que veio antes, passam a valer sozinhas e o passado deixa de pesar.
    function addPace(x, t) {
      pace.push(clamp(x, 0.05, 12), t);
      if (pace.size < 8) return;
      const before = pace.est(t, 4), recent = pace.last(4);
      if (recent.every((v) => v > before * 1.8) || recent.every((v) => v < before / 1.8)) pace.trim(4);
    }
    const api = {
      kind,
      // update vem do razão: { key, isNew, final, grown, revised, shrank }.
      observe(update, t = now()) {
        if (!update || update.ignored) return;
        attach(); // o serviço de voz só existe depois deste arquivo ser carregado
        if (lastAt && t - lastAt > FORGET_MS) build();
        else if (lastAt && t - lastAt > PAUSE_MS) acc = null;
        lastAt = t;
        // Só um parcial que continua o mesmo resultado diz algo sobre estabilidade; o reenvio idêntico não é revisão.
        if (!update.isNew && !update.final && !update.duplicate) revise.push(update.revised || update.shrank ? 1 : 0, t);
        // Fala nova depois de uma pausa do reconhecedor: o intervalo anterior não vale.
        if (update.isNew) acc = { at: t, words: 0 };
        else if (update.grown > 0) {
          if (!acc) acc = { at: t, words: 0 };
          else {
            acc.words += update.grown;
            const dt = t - acc.at;
            if (dt >= BATCH_MS) {
              if (dt <= MAX_INTERVAL_MS) addPace(acc.words / (dt / 1000), t);
              acc = { at: t, words: 0 };
            }
          }
        }
      },
      sample(what, value, t = now()) { (what === 'omit' ? omit : extra).push(clamp(value, 0, 1), t); },
      // O que a decisão usa. tol: omissões internas toleradas; look: tamanho da janela de alinhamento em múltiplos
      // da letra; confirm: eventos consistentes exigidos de uma evidência ambígua; recover: palavras do começo da
      // próxima unidade exigidas para recuperar um fim omitido.
      params(t = now()) {
        if (frozen[kind]) return { ...frozen[kind] };
        const instab = revise.est(t), speed = pace.est(t), omitted = omit.est(t), more = extra.est(t);
        const slow = clamp((base.pace - speed) / base.pace, 0, 1);
        const edge = Math.max(clamp((instab - 0.05) / 0.5, 0, 1), slow);
        return {
          pace: speed, instab, omit: omitted, extra: more, edge,
          tol: clamp(0.05 + 1.5 * omitted, 0.12, 0.35),
          look: clamp(2.5 + 6 * more, 2.5, 6),
          confirm: edge < 0.15 ? 1 : edge < 0.55 ? 2 : 3,
          recover: edge < 0.15 ? 3 : edge < 0.55 ? 4 : 5,
        };
      },
      snapshot(t = now()) { return { ...this.params(t), samples: { pace: pace.size, revise: revise.size, omit: omit.size, extra: extra.size } }; },
      // Evidência em curso (intervalos): descartada em reconexão, troca de item e pausa; as estimativas ficam.
      forget() { acc = null; lastAt = 0; },
      reset() { build(); },
    };
    trackers[kind] = api;
    return api;
  }

  // O razão guarda o texto de cada resultado pela chave. Um parcial pode crescer, encolher ou ser corrigido e o
  // final repete o parcial: nada disso é fala nova. Cada resultado tem um limite "usado": as palavras até ele já
  // valeram para um slide e não valem de novo, mas o que vier depois dele (a mesma fala atravessando uma troca) vale.
  function ledger(tokenize) {
    const pieces = new Map(), done = new Set();
    let session = null, sessionAt = 0, anonymous = 0, cache = null;
    const sessionOf = (key) => (String(key).includes(':') ? String(key).split(':')[0] : '');
    const sweep = () => {
      for (const [key, piece] of pieces) {
        if (piece.final && piece.used >= piece.words.length) { pieces.delete(key); done.add(key); }
      }
      while (done.size > 64) done.delete(done.values().next().value);
      while (pieces.size > 24) pieces.delete(pieces.keys().next().value);
    };
    // Depois de uma reconexão o texto já confirmado (final) da sessão anterior continua valendo, mas uma sessão nova que
    // o repete do começo (o reconhecedor reenviando, não o coral cantando de novo) não pode contá-lo uma segunda vez:
    // o trecho repetido já vale como usado e só o que vier depois dele é fala nova.
    const replay = (piece) => {
      if (now() - sessionAt > REPLAY_MS) return; // depois disso é o coral cantando de novo, e isso conta
      const mine = sessionOf(piece.key);
      let best = 0;
      for (const [other, old] of pieces) {
        if (old === piece || !old.final || sessionOf(other) === mine) continue;
        let k = 0;
        while (k < old.words.length && k < piece.words.length && old.words[k] === piece.words[k]) k++;
        if (k >= Math.min(4, old.words.length)) best = Math.max(best, k);
      }
      piece.used = Math.max(piece.used, best);
    };
    const self = {
      feed(event) {
        const words = tokenize(event.text), final = event.type === 'final';
        let key = event.key;
        if (key == null) { if (final) { pieces.delete('p'); key = 'f' + (++anonymous); } else key = 'p'; }
        if (done.has(key)) return { key, ignored: true };
        // Nova sessão do reconhecedor (reconexão): o parcial que ficou na sessão anterior não vale mais.
        const current = sessionOf(key);
        if (current !== session) {
          for (const [other, piece] of pieces) if (!piece.final && sessionOf(other) !== current) pieces.delete(other);
          session = current; sessionAt = now();
        }
        cache = null;
        const piece = pieces.get(key);
        if (!piece) {
          pieces.set(key, { key, words, final, used: 0, max: words.length });
          replay(pieces.get(key));
          sweep();
          return { key, isNew: true, final, grown: words.length, revised: false, shrank: false, duplicate: false };
        }
        const old = piece.words;
        let same = 0;
        while (same < old.length && same < words.length && old[same] === words[same]) same++;
        const revised = same < Math.min(old.length, words.length), shrank = words.length < old.length;
        const update = {
          key, isNew: false, final, grown: Math.max(0, words.length - piece.max), revised, shrank,
          duplicate: !revised && words.length === old.length && (final === piece.final || piece.final),
        };
        piece.words = words; piece.final = piece.final || final; piece.max = Math.max(piece.max, words.length);
        piece.used = Math.min(piece.used, words.length);
        replay(piece);
        return update;
      },
      // Palavras que ainda não valeram para nenhum slide, na ordem em que foram ouvidas.
      words() {
        if (!cache) {
          cache = [];
          for (const piece of pieces.values()) for (let i = piece.used; i < piece.words.length; i++) cache.push(piece.words[i]);
        }
        return cache;
      },
      // As primeiras n palavras de words() já valeram. Resultados finais esgotados saem do razão.
      consumeTo(n) {
        let left = n;
        for (const piece of pieces.values()) {
          if (left <= 0) break;
          const take = Math.min(piece.words.length - piece.used, left);
          piece.used += take; left -= take;
        }
        cache = null; sweep();
      },
      consumeAll() { for (const piece of pieces.values()) piece.used = piece.words.length; cache = null; sweep(); },
      // Todas as primeiras n palavras vêm de resultados finais (o reconhecedor já fechou essa fala)?
      settled(n) {
        let left = n;
        for (const piece of pieces.values()) {
          const avail = piece.words.length - piece.used;
          if (left <= 0) return true;
          if (avail > 0 && !piece.final) return false;
          left -= avail;
        }
        return true;
      },
      // As últimas n palavras ouvidas, valham ou não ainda para algum slide (é o que o operador vê no cartão).
      recent(n) {
        const out = [];
        for (const piece of [...pieces.values()].reverse()) {
          out.unshift(...piece.words.slice(-(n - out.length)));
          if (out.length >= n) break;
        }
        return out;
      },
      dropPartials() { for (const [key, piece] of pieces) if (!piece.final) pieces.delete(key); cache = null; },
      clear() { pieces.clear(); done.clear(); session = null; cache = null; },
    };
    ledgers.add(self);
    return self;
  }

  // Serviço único de voz: a sessão acabou (escuta reiniciada) → estimativas voltam ao padrão; o reconhecedor
  // reconectou → o parcial da sessão anterior e os intervalos em curso deixam de valer, o texto já confirmado fica.
  let attached = false;
  function attach() {
    if (attached || !H.speech) return;
    attached = true;
    H.speech.subscribe((event) => {
      if (event.type !== 'state') return;
      if (event.state === 'off') api.reset();
      else if (event.state === 'retrying') api.dropEvidence();
    });
  }

  const api = {
    BASE, PAUSE_MS, FORGET_MS, BATCH_MS, MAX_INTERVAL_MS, REPLAY_MS,
    // Registro de decisões só para testes e diagnóstico em desenvolvimento: [] liga, null desliga.
    trace: null,
    note(record) { if (api.trace) api.trace.push(record); },
    // Só para testes: congela os parâmetros de um contexto, para comparar a adaptação com valores fixos
    // (as proteções do fim do trecho não dependem dos parâmetros). freeze(kind, null) devolve a adaptação.
    freeze(kind, value) { if (value) frozen[kind] = { ...value }; else delete frozen[kind]; },
    tracker(kind) { attach(); return tracker(kind); },
    ledger,
    // Troca de entrada ou nova escuta: outra voz, outro ganho. Estimativas e evidências voltam ao começo.
    reset() { for (const item of Object.values(trackers)) item.reset(); for (const item of ledgers) item.clear(); },
    dropEvidence() { for (const item of Object.values(trackers)) item.forget(); for (const item of ledgers) item.dropPartials(); },
    snapshot() { return Object.fromEntries(Object.entries(trackers).map(([kind, item]) => [kind, item.snapshot()])); },
  };
  H.voiceAdapt = api;
})();
