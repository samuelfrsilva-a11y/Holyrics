// Aprendizado coletivo do assistente de voz, compartilhado por todas as pessoas que falam nos microfones da igreja.
// Não há áudio, voz nem perfil de ninguém: só texto. Duas memórias locais:
//  - frases: "o que o reconhecedor entendeu" → "a referência certa", ensinadas pelas correções do operador
//    (comparadas por semelhança fonética, mesmo com palavras a mais antes ou depois);
//  - palavras: pares "palavra ouvida → palavra do versículo" vistos na leitura acompanhada.
// Isto não é treinamento acústico: o reconhecedor do navegador não muda; só o que fazemos com o texto dele.
(function () {
  const H = (window.H = window.H || {});

  const KEY = 'voiceLearn', MAX_PHRASES = 300, MAX_PAIRS = 500, TRUSTED = 2, MIN_SCORE = 0.78, MAX_TOKENS = 8;
  const words = (text) => H.norm(text).split(/[^a-z0-9]+/).filter(Boolean);
  const empty = () => ({ phrases: [], pairs: {} });
  const load = () => {
    const data = H.ls.get(KEY, null);
    return data && Array.isArray(data.phrases) && data.pairs ? data : empty();
  };
  let data = load();
  const save = () => H.ls.set(KEY, data);

  const same = (a, b) => a === b || (a.length >= 5 && b.length >= 5 && H.nlu.distance(a, b) <= 1);
  // Distância de edição por palavras; devolve a semelhança (0 a 1) da melhor janela da fala.
  function similarity(heard, stored) {
    let best = 0;
    for (let size = Math.max(1, stored.length - 1); size <= stored.length + 1; size++) {
      for (let start = 0; start === 0 || start + size <= heard.length; start++) {
        const window = heard.slice(start, start + size);
        const rows = Array.from({ length: window.length + 1 }, (_, i) => [i, ...new Array(stored.length).fill(0)]);
        for (let j = 1; j <= stored.length; j++) rows[0][j] = j;
        for (let i = 1; i <= window.length; i++) {
          for (let j = 1; j <= stored.length; j++) {
            rows[i][j] = Math.min(rows[i - 1][j] + 1, rows[i][j - 1] + 1, rows[i - 1][j - 1] + (same(window[i - 1], stored[j - 1]) ? 0 : 1));
          }
        }
        best = Math.max(best, 1 - rows[window.length][stored.length] / Math.max(window.length, stored.length));
      }
    }
    return best;
  }
  const signature = (intent) => JSON.stringify(intent.type === 'harpa' ? [intent.type, intent.number]
    : [intent.type, intent.ref.bi, intent.ref.ch, intent.ref.v1 ?? null, intent.ref.v2 ?? null]);
  const clean = (intent) => (intent.type === 'harpa' ? { type: 'harpa', number: intent.number, via: 'number' }
    : { type: 'bible', ref: { bi: intent.ref.bi, ch: intent.ref.ch, v1: intent.ref.v1 ?? null, v2: intent.ref.v2 ?? null, hasCh: true }, scope: intent.ref.v1 == null ? 'chapter' : 'verse' });

  function align(heard, expected, equal) {
    const n = heard.length, m = expected.length;
    const cost = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0));
    for (let i = 0; i <= n; i++) cost[i][0] = i;
    for (let j = 0; j <= m; j++) cost[0][j] = j;
    for (let i = 1; i <= n; i++) {
      for (let j = 1; j <= m; j++) cost[i][j] = Math.min(cost[i - 1][j] + 1, cost[i][j - 1] + 1, cost[i - 1][j - 1] + (equal(heard[i - 1], expected[j - 1]) ? 0 : 1));
    }
    const pairs = [];
    for (let i = n, j = m; i > 0 && j > 0;) {
      const diagonal = cost[i - 1][j - 1] + (equal(heard[i - 1], expected[j - 1]) ? 0 : 1);
      if (cost[i][j] === diagonal) { pairs.push([heard[i - 1], expected[j - 1], equal(heard[i - 1], expected[j - 1])]); i--; j--; }
      else if (cost[i][j] === cost[i - 1][j] + 1) i--;
      else j--;
    }
    return pairs.reverse();
  }
  function learnWords(heardWords, expectedWords, weight = 1, equal = (a, b) => a === b) {
    if (!heardWords.length || !expectedWords.length) return 0;
    const rows = align(heardWords, expectedWords, equal);
    let learned = 0;
    rows.forEach(([heard, expected, ok], i) => {
      if (ok || heard === expected || heard.length < 3 || expected.length < 3) return;
      // Só vale se o vizinho foi reconhecido: evita aprender de trechos que nada têm a ver.
      if (!((rows[i - 1] && rows[i - 1][2]) || (rows[i + 1] && rows[i + 1][2]))) return;
      const key = heard + '>' + expected;
      data.pairs[key] = (data.pairs[key] || 0) + weight; learned++;
    });
    const keys = Object.keys(data.pairs);
    if (keys.length > MAX_PAIRS) keys.sort((a, b) => data.pairs[a] - data.pairs[b]).slice(0, keys.length - MAX_PAIRS).forEach((k) => delete data.pairs[k]);
    if (learned) save();
    return learned;
  }

  H.voiceLearn = {
    reload() { data = load(); },
    // A correção do operador vale mais (peso 2) que uma indicação indireta (peso 1). Uma nova correção para a mesma
    // fala substitui a anterior: a memória nunca insiste numa leitura que o operador já desfez.
    learnPhrase(text, intent, weight = 2) {
      if (!['bible', 'harpa'].includes(intent.type)) return false;
      const tokens = H.nlu.keyTokens(text).slice(-MAX_TOKENS);
      if (tokens.length < 2) return false;
      const sig = signature(intent), key = tokens.join(' '), rows = data.phrases;
      for (let i = rows.length - 1; i >= 0; i--) if (rows[i].key === key && rows[i].sig !== sig) rows.splice(i, 1);
      const found = rows.find((row) => row.key === key);
      if (found) { found.weight += weight; found.at = Date.now(); } else rows.push({ key, tokens, sig, intent: clean(intent), weight, at: Date.now() });
      if (rows.length > MAX_PHRASES) { rows.sort((a, b) => b.weight - a.weight || b.at - a.at); rows.length = MAX_PHRASES; }
      save();
      return true;
    },
    // Procura na fala (e nas anteriores, que dão contexto) algo que o operador já corrigiu. Duas respostas
    // diferentes igualmente parecidas não valem: melhor não projetar do que projetar errado.
    match(texts) {
      for (const text of texts) {
        const tokens = H.nlu.keyTokens(text);
        if (tokens.length < 2) continue;
        let best = null, rival = null;
        for (const row of data.phrases) {
          const score = similarity(tokens, row.tokens) * Math.min(1, 0.85 + 0.075 * row.weight);
          if (score < MIN_SCORE) continue;
          if (!best || score > best.score) { if (best && best.sig !== row.sig) rival = best; best = { score, sig: row.sig, intent: row.intent }; }
          else if (row.sig !== best.sig && (!rival || score > rival.score)) rival = { score, sig: row.sig };
        }
        if (best) return rival && best.score - rival.score < 0.08 ? null : { ...best.intent, cue: true, learned: true };
      }
      return null;
    },
    // Palavras do reconhecedor ("sinhor") que já apareceram, pelo menos duas vezes, no lugar da palavra do texto.
    same(heard, expected) { return (data.pairs[heard + '>' + expected] || 0) >= TRUSTED; },
    learn: learnWords,
    words,
    stats: () => ({ phrases: data.phrases.length, pairs: Object.keys(data.pairs).length }),
    clear() { data = empty(); save(); },
  };
})();
