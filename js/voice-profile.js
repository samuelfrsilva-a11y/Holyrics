// Perfis de voz de quem lê. O reconhecimento do navegador não pode ser treinado, então o que se aprende
// aqui é só texto: pares "o que foi ouvido → a palavra do versículo" (ex.: "sinhor" → "senhor").
// Nenhum áudio é guardado. Os pares ficam neste computador e o perfil pode ser apagado a qualquer momento.
(function () {
  const H = (window.H = window.H || {});

  const KEY = 'voiceProfiles', MAX_PAIRS = 500, TRUSTED = 2;
  const words = (text) => H.norm(text).split(/[^a-z0-9]+/).filter(Boolean);
  const load = () => {
    const data = H.ls.get(KEY, null);
    return data && Array.isArray(data.list) ? data : { active: '', list: [] };
  };
  let data = load();
  const save = () => H.ls.set(KEY, data);
  const current = () => data.list.find((p) => p.id === data.active) || null;
  const pairKey = (heard, expected) => heard + '>' + expected;

  // Alinhamento global (distância de edição por palavras). `same` diz se duas palavras já contam como iguais.
  function align(heard, expected, same) {
    const n = heard.length, m = expected.length;
    const cost = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0));
    for (let i = 0; i <= n; i++) cost[i][0] = i;
    for (let j = 0; j <= m; j++) cost[0][j] = j;
    for (let i = 1; i <= n; i++) {
      for (let j = 1; j <= m; j++) {
        cost[i][j] = Math.min(cost[i - 1][j] + 1, cost[i][j - 1] + 1, cost[i - 1][j - 1] + (same(heard[i - 1], expected[j - 1]) ? 0 : 1));
      }
    }
    const pairs = [];
    for (let i = n, j = m; i > 0 && j > 0;) {
      const diagonal = cost[i - 1][j - 1] + (same(heard[i - 1], expected[j - 1]) ? 0 : 1);
      if (cost[i][j] === diagonal) { pairs.push([heard[i - 1], expected[j - 1], same(heard[i - 1], expected[j - 1])]); i--; j--; }
      else if (cost[i][j] === cost[i - 1][j] + 1) i--;
      else j--;
    }
    return pairs.reverse();
  }

  H.voiceProfile = {
    get active() { return current(); },
    list: () => data.list.map((p) => ({ id: p.id, name: p.name, pairs: Object.keys(p.pairs).length })),
    reload() { data = load(); },
    create(name) {
      const clean = String(name || '').trim().slice(0, 40);
      if (!clean) return null;
      const profile = { id: 'p' + Date.now().toString(36) + Math.random().toString(36).slice(2, 5), name: clean, pairs: {} };
      data.list.push(profile); data.active = profile.id; save();
      return profile;
    },
    select(id) { data.active = data.list.some((p) => p.id === id) ? id : ''; save(); },
    remove(id) {
      data.list = data.list.filter((p) => p.id !== id);
      if (data.active === id) data.active = '';
      save();
    },
    // A palavra ouvida já foi vista, pelo menos duas vezes, no lugar da palavra esperada?
    same(heard, expected) {
      const profile = current();
      return !!profile && (profile.pairs[pairKey(heard, expected)] || 0) >= TRUSTED;
    },
    // Aprende com o que foi ouvido contra o texto esperado; `weight` 2 vale já na hora (treino guiado).
    learn(heardWords, expectedWords, weight = 1, same = (a, b) => a === b) {
      const profile = current();
      if (!profile || !heardWords.length || !expectedWords.length) return 0;
      const rows = align(heardWords, expectedWords, same);
      let learned = 0;
      rows.forEach(([heard, expected, equal], i) => {
        if (equal || heard === expected || heard.length < 3 || expected.length < 3) return;
        // Só vale se o vizinho foi reconhecido: evita aprender de trechos que nada têm a ver.
        const anchored = (rows[i - 1] && rows[i - 1][2]) || (rows[i + 1] && rows[i + 1][2]);
        if (!anchored) return;
        const key = pairKey(heard, expected);
        profile.pairs[key] = (profile.pairs[key] || 0) + weight; learned++;
      });
      const keys = Object.keys(profile.pairs);
      if (keys.length > MAX_PAIRS) {
        keys.sort((a, b) => profile.pairs[a] - profile.pairs[b]).slice(0, keys.length - MAX_PAIRS).forEach((k) => delete profile.pairs[k]);
      }
      if (learned) save();
      return learned;
    },
    words,
  };
})();
