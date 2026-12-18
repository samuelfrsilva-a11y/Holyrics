// Interpretação de comandos falados em português. Só texto entra e só uma descrição da intenção sai:
// não toca na interface, no microfone nem na projeção, e por isso pode ser testada sem áudio.
(function () {
  const H = (window.H = window.H || {});

  const norm = (s) => String(s ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

  // ---------- Números por extenso ----------
  const UNITS = { um: 1, uma: 1, dois: 2, duas: 2, tres: 3, quatro: 4, cinco: 5, seis: 6, sete: 7, oito: 8, nove: 9 };
  const TEENS = { dez: 10, onze: 11, doze: 12, treze: 13, catorze: 14, quatorze: 14, quinze: 15, dezesseis: 16, dezeseis: 16,
    dezessete: 17, dezesete: 17, dezoito: 18, dezenove: 19, dezanove: 19 };
  const TENS = { vinte: 20, trinta: 30, quarenta: 40, cinquenta: 50, sessenta: 60, setenta: 70, oitenta: 80, noventa: 90 };
  const HUNDREDS = { cem: 100, cento: 100, duzentos: 200, trezentos: 300, quatrocentos: 400, quinhentos: 500,
    seiscentos: 600, setecentos: 700, oitocentos: 800, novecentos: 900 };
  const ORDINALS = { primeiro: 1, primeira: 1, segundo: 2, segunda: 2, terceiro: 3, terceira: 3, quarto: 4, quarta: 4,
    quinto: 5, quinta: 5, sexto: 6, sexta: 6, setimo: 7, setima: 7, oitavo: 8, oitava: 8, nono: 9, nona: 9, decimo: 10, decima: 10 };

  function tokenize(text) {
    const s = String(text || '').toLowerCase().normalize('NFC')
      .replace(/(\d)\s*[ºª°]/g, '$1')
      .replace(/(\d)(\p{L})/gu, '$1 $2').replace(/(\p{L})(\d)/gu, '$1 $2')
      .replace(/(\d)\s*[-–—]\s*(\d)/g, '$1 a $2')
      .replace(/(\d)\s*[:.]\s*(\d)/g, '$1 : $2')
      .replace(/\b(dois\s+pontos|ponto)\b/g, ' : ');
    const raw = s.match(/[\p{L}\p{N}]+|:/gu) || [];
    return raw.map((piece) => {
      if (piece === ':') return { sym: ':', w: ':' };
      if (/^\d+$/.test(piece)) return { n: Number(piece), w: piece, digits: true };
      return { raw: piece, w: norm(piece) };
    });
  }

  // Junta palavras de número ("vinte e três", "trezentos e cinco") num único token numérico.
  // Erros comuns do reconhecedor em números ("sinco", "quato", "dezasseis"): vira a forma certa antes de contar.
  const NUMBER_ALIASES = { sinco: 'cinco', cinquo: 'cinco', cinko: 'cinco', quato: 'quatro', quatu: 'quatro', trez: 'tres', ses: 'seis',
    sais: 'seis', oitu: 'oito', noves: 'nove', dezasseis: 'dezesseis', dezassete: 'dezessete', dezanove: 'dezenove', vint: 'vinte',
    cinqüenta: 'cinquenta', cincoenta: 'cinquenta', sessentas: 'sessenta' };
  function readNumber(T, start) {
    const word = (i) => (T[i] && T[i].n === undefined && !T[i].sym ? (NUMBER_ALIASES[T[i].w] || T[i].w) : '');
    const first = word(start);
    if (first in ORDINALS) return { n: ORDINALS[first], next: start + 1, ord: true };
    // "um" e "uma" também são artigos: só contam como número depois de "capítulo" ou "versículo".
    if (first === 'um' || first === 'uma') return { n: 1, next: start + 1, article: true };
    let i = start, total = 0, stage = 0; // 1 centenas, 2 dezenas, 3 unidades ou 10–19
    const piece = (w, level) => {
      if (level === 1 && w in HUNDREDS) return [HUNDREDS[w], 1];
      if (level === 1 && w in TENS) return [TENS[w], 2];
      if (level === 1 && w in TEENS) return [TEENS[w], 3];
      if (w in UNITS) return [UNITS[w], 3];
      return null;
    };
    for (;;) {
      let at = i, w = word(at);
      if (w === 'e' && stage > 0 && stage < 3) { at++; w = word(at); } // "e" só liga partes de um número já começado
      const hit = piece(w, stage === 2 ? 2 : 1);
      if (!hit || (stage === 1 && hit[1] === 1)) break; // duas centenas seguidas não formam um número
      total += hit[0]; stage = hit[1]; i = at + 1;
      if (stage === 3) break;
    }
    return stage ? { n: total, next: i } : null;
  }
  function numberize(T) {
    const out = [];
    for (let i = 0; i < T.length;) {
      if (T[i].n === undefined && !T[i].sym) {
        const r = readNumber(T, i);
        if (r) { out.push({ n: r.n, ord: !!r.ord, article: !!r.article, w: String(r.n) }); i = r.next; continue; }
      }
      out.push(T[i]); i++;
    }
    return out;
  }

  // ---------- Livros ----------
  // Nomes falados (sem acento). Livros numerados entram pela família, que escolhe o livro pelo ordinal.
  const FAMILIES = {
    samuel: [8, 9], reis: [10, 11], cronicas: [12, 13], corintios: [45, 46], tessalonicenses: [51, 52],
    timoteo: [53, 54], corintio: [45, 46], tessalonicense: [51, 52], pedro: [59, 60], joao: [42, 61, 62, 63],
  };
  const PLAIN = [
    [0, 'genesis'], [1, 'exodo'], [2, 'levitico'], [3, 'numeros'], [4, 'deuteronomio'], [5, 'josue'], [6, 'juizes'], [7, 'rute'],
    [14, 'esdras'], [15, 'neemias'], [16, 'ester'], [18, 'salmo'], [18, 'salmos'], [19, 'proverbios'], [20, 'eclesiastes'],
    [21, 'cantares'], [21, 'cantares de salomao'], [21, 'cantico dos canticos'], [21, 'canticos'], [22, 'isaias'], [23, 'jeremias'],
    [24, 'lamentacoes'], [25, 'ezequiel'], [26, 'daniel'], [27, 'oseias'], [27, 'oseas'], [28, 'joel'], [29, 'amos'],
    [30, 'obadias'], [30, 'abdias'], [31, 'jonas'], [32, 'miqueias'], [32, 'miqueas'], [33, 'naum'], [34, 'habacuque'],
    [35, 'sofonias'], [36, 'ageu'], [37, 'zacarias'], [38, 'malaquias'], [39, 'mateus'], [40, 'marcos'], [41, 'lucas'],
    [43, 'atos'], [43, 'atos dos apostolos'], [44, 'romanos'], [47, 'galatas'], [48, 'efesios'], [49, 'filipenses'],
    [48, 'efesio'], [49, 'filipense'], [50, 'colossenses'], [57, 'ebreus'], [55, 'tito'], [56, 'filemom'], [56, 'filemon'], [57, 'hebreus'], [58, 'tiago'], [64, 'judas'],
    [65, 'apocalipse'],
  ];
  const NAMES = PLAIN.map(([bi, name]) => ({ bi, words: name.split(' ') }));
  Object.keys(FAMILIES).forEach((name) => NAMES.push({ family: name, words: [name] }));
  NAMES.sort((a, b) => b.words.length - a.words.length);
  const FILLERS = new Set(['de', 'do', 'dos', 'da', 'aos', 'ao', 'a', 'carta', 'epistola', 'livro', 'o', 'os', 'sao', 'san', 'santo']);

  // Aproximação fonética: "lukas", "mateu", "apocalise" e "genezis" chegam ao mesmo código que o nome certo.
  const phon = (w) => w.replace(/h/g, '').replace(/k/g, 'c').replace(/y/g, 'i').replace(/z/g, 's').replace(/ss/g, 's')
    .replace(/(.)\1/g, '$1').replace(/s$/, '').replace(/ao$|am$|au$/, 'ao').replace(/u$/, 'o');
  function distance(a, b) {
    if (Math.abs(a.length - b.length) > 1) return 2;
    const row = Array.from({ length: b.length + 1 }, (_, j) => j);
    for (let i = 1; i <= a.length; i++) {
      let prev = row[0]; row[0] = i;
      for (let j = 1; j <= b.length; j++) {
        const keep = row[j];
        row[j] = Math.min(row[j] + 1, row[j - 1] + 1, prev + (a[i - 1] === b[j - 1] ? 0 : 1));
        prev = keep;
      }
    }
    return row[b.length];
  }
  const FUZZY = NAMES.filter((n) => n.words.length === 1).map((n) => ({ ...n, key: phon(n.words[0]) }));
  // Siglas só valem logo antes de um número, e só as que não se confundem com palavras comuns.
  const ABBREVIATIONS = {
    gn: 0, gen: 0, lv: 2, lev: 2, nm: 3, dt: 4, deu: 4, js: 5, jos: 5, jz: 6, rt: 7, rut: 7, sl: 18, pv: 19, ecl: 20, ct: 21, is: null, isa: 22,
    jr: 23, jer: 23, lm: 24, lam: 24, ez: 25, eze: 25, dn: 26, dan: 26, ose: 27, jl: 28, joe: 28, abd: 30, jon: 31, mq: 32, miq: 32,
    nau: 33, hc: 34, hab: 34, sf: 35, sof: 35, zc: 37, zac: 37, ml: 38, mt: 39, mat: 39, mc: 40, lc: 41, luc: 41, joa: 42, rm: 44, rom: 44,
    gl: 47, gal: 47, ef: 48, efe: 48, fp: 49, fil: 49, tit: 55, heb: 57, hb: 57, tg: 58, tia: 58, jd: 64, jud: 64, ap: 65, apo: 65,
  };
  const FAMILY_ABBREVIATIONS = { sm: 'samuel', sa: 'samuel', rs: 'reis', cr: 'cronicas', co: 'corintios', ts: 'tessalonicenses', tm: 'timoteo', ti: 'timoteo',
    pe: 'pedro', pd: 'pedro' };
  // Jó só vale com o acento falado/escrito; "jo" solto é ambíguo com João e não é aceito.
  function matchBookAt(T, i) {
    const t = T[i];
    if (!t || t.n !== undefined || t.sym) return null;
    if (t.raw === 'jó' || t.raw === 'jô') return { bi: 17, len: 1, plain: true };
    for (const name of NAMES) {
      if (name.words.every((w, k) => T[i + k] && T[i + k].n === undefined && !T[i + k].sym && T[i + k].w === w)) {
        return { ...name, len: name.words.length };
      }
    }
    const next = T[i + 1];
    if (t.w in ABBREVIATIONS && ABBREVIATIONS[t.w] !== null && next && next.n !== undefined && t.w.length >= 2) {
      return { bi: ABBREVIATIONS[t.w], len: 1, plain: true, fuzzy: true };
    }
    // "1 Co", "2 Tm": sigla de livro numerado, só depois do número do livro.
    if (t.w in FAMILY_ABBREVIATIONS && next && next.n !== undefined && T[i - 1] && T[i - 1].n !== undefined) {
      return { family: FAMILY_ABBREVIATIONS[t.w], words: [t.w], len: 1, fuzzy: true };
    }
    // Pronúncia ou transcrição aproximada: precisa de um número logo depois para valer.
    if (t.w.length >= 4 && next && (next.n !== undefined || CAP.has(next.w))) {
      const key = phon(t.w);
      const near = FUZZY.filter((n) => n.key === key || (key.length >= 6 && distance(key, n.key) <= 1));
      if (near.length === 1) return { ...near[0], len: 1, fuzzy: true };
    }
    return null;
  }

  // Resolve o livro numerado olhando as palavras anteriores ("primeira carta aos", "segundo", "1").
  function resolveBook(T, i, hit) {
    if (hit.plain || hit.bi !== undefined) return { bi: hit.bi, start: i };
    const family = FAMILIES[hit.family];
    let k = i - 1, steps = 0;
    while (k >= 0 && steps < 4 && T[k].n === undefined && !T[k].sym && FILLERS.has(T[k].w)) { k--; steps++; }
    const prefix = T[k];
    // "Evangelho segundo João" é a forma antiga de dizer o Evangelho de João, não 2 João.
    const gospel = hit.family === 'joao' && T[k - 1] && T[k - 1].w === 'evangelho';
    if (prefix && prefix.n >= 1 && !gospel) {
      const index = hit.family === 'joao' ? family[prefix.n] : family[prefix.n - 1];
      if (index !== undefined && prefix.n <= (hit.family === 'joao' ? 3 : family.length)) return { bi: index, start: k };
    }
    if (hit.family === 'joao') return { bi: 42, start: i };
    return null; // "Pedro", "Reis" ou "Coríntios" sem número não identificam o livro
  }

  // ---------- Referência depois do livro ----------
  // "capítulo" e "versículo" também chegam como "capítulos", "versiculo" sem acento ou com uma letra trocada.
  const marker = (exact, base) => ({ has: (w) => exact.includes(w) || (w.length >= 6 && distance(w, base) <= 1) });
  const CAP = marker(['capitulo', 'cap', 'capitulos'], 'capitulo');
  const VERSE = marker(['versiculo', 'versiculos', 'verso', 'versos', 'v', 'vers'], 'versiculo');
  const RANGE = new Set(['a', 'ao', 'ate']);
  // Palavras que o pregador usa entre o livro, o capítulo e o versículo sem mudar a referência.
  const LINK = new Set(['o', 'a', 'os', 'as', 'no', 'na', 'nos', 'em', 'de', 'do', 'da', 'dos', 'das', 'numero', 'n', 'ao', 'pelo', 'pela']);
  const HESITATION = new Set(['eh', 'ah', 'ahn', 'hum', 'hm', 'hmm', 'tipo', 'assim', 'entao', 'ne', 'bom', 'bem', 'ai', 'la', 'pois', 'ora', 'olha', 'veja', 'vejam', 'ta']);
  // Meio de frase ("a partir do", "acompanhe comigo o"): ignorado enquanto procura o versículo.
  const FILLER = new Set([...LINK, ...HESITATION, 'partir', 'comecando', 'comeca', 'comecar', 'desde', 'acompanhe', 'acompanhem', 'acompanhando',
    'comigo', 'conosco', 'vamos', 'ler', 'leia', 'leiam', 'leiamos', 'vejam', 'ver', 'ate', 'que', 'e', 'irmaos', 'irma', 'irmao', 'igreja',
    'por', 'favor', 'gente', 'pessoal', 'quem', 'encontrou', 'achou', 'achar', 'encontrar', 'tem', 'temos', 'esta', 'estao', 'fica', 'ficamos',
    'la', 'aqui', 'esse', 'este', 'essa', 'esta', 'texto', 'passagem', 'palavra', 'se', 'voces', 'voce', 'nos', 'seguinte', 'proximo']);
  // Número falado ou escrito no lugar i; o artigo "um/uma" só vale logo depois de "capítulo" ou "versículo".
  const numberAt = (T, i) => {
    const t = T[i];
    if (!t || t.n === undefined) return null;
    if (t.article) {
      let k = i - 1;
      while (k >= 0 && i - k <= 3 && isWord(T[k]) && LINK.has(T[k].w)) k--;
      if (!(k >= 0 && (CAP.has(T[k].w) || VERSE.has(T[k].w) || T[k].sym === ':'))) return null;
    }
    return t.n;
  };
  const isWord = (t) => t && t.n === undefined && !t.sym;
  // Depois do "um" vem outro número ou "versículo", com no máximo fala solta no meio: o "um" é o capítulo.
  function reachesVerse(T, k) {
    for (let guard = 0, first = k; guard < 7 && T[k]; guard++, k++) {
      if (T[k].n !== undefined && (!T[k].article || k === first)) return true;
      if (T[k].sym === ':') return true;
      if (!isWord(T[k])) return false;
      if (VERSE.has(T[k].w)) return true;
      if (!FILLER.has(T[k].w)) return false;
    }
    return false;
  }
  // Lê "capítulo", o número do capítulo e, se vier, o do versículo ou intervalo. Procura o versículo mesmo
  // com algumas palavras no meio ("capítulo cinco, acompanhe comigo o versículo quatro").
  function parseTail(T, from) {
    let i = from, v1 = null, v2 = null, pendingVerse = false, explicit = 0;
    for (let guard = 0; guard < 6 && isWord(T[i]) && (CAP.has(T[i].w) || LINK.has(T[i].w) || HESITATION.has(T[i].w) || T[i].w === 'e' || T[i].w === 'livro'); guard++) {
      if (CAP.has(T[i].w)) explicit++;
      i++;
    }
    // "Rute um cinco", "Isaías um verso um": o "um" é o capítulo quando vem seguido de outro número ou de "versículo".
    const article = T[i] && T[i].article && reachesVerse(T, i + 1);
    const ch = article ? T[i].n : numberAt(T, i);
    if (ch === null) return null;
    i++;
    let j = i, verseMarked = false;
    if (T[j] && T[j].sym === ':') j++;
    // Até 8 palavras de ligação; para no primeiro número, outro livro ou palavra que não seja fala solta.
    for (let guard = 0; guard < 8 && isWord(T[j]); guard++) {
      if (VERSE.has(T[j].w)) { verseMarked = true; break; }
      if (!FILLER.has(T[j].w) || matchBookAt(T, j)) break;
      j++;
    }
    if (verseMarked) {
      explicit++;
      j++;
      while (isWord(T[j]) && (LINK.has(T[j].w) || VERSE.has(T[j].w) || HESITATION.has(T[j].w) || T[j].w === 'desde')) j++;
      const first = numberAt(T, j);
      if (first !== null) {
        v1 = first; i = j + 1;
        if (isWord(T[i]) && T[i].w === 'e' && numberAt(T, i + 1) === v1 + 1) { v2 = v1 + 1; i += 2; }
      } else pendingVerse = true;
    } else {
      // Sem a palavra "versículo": "Lucas 5 4", "Lucas 5 e 4", "Lucas 5:4".
      let k = i;
      if (T[k] && T[k].sym === ':') k++;
      while (isWord(T[k]) && (T[k].w === 'e' || HESITATION.has(T[k].w) || ['do', 'de', 'desde'].includes(T[k].w))) k++;
      const bare = T[k] && T[k].article && ((T[k - 1] && (T[k - 1].n !== undefined || (T[k - 1].w === 'e' && T[k - 2] && T[k - 2].n !== undefined))) || (T[k + 1] && RANGE.has(T[k + 1].w))) ? T[k].n : numberAt(T, k);
      if (bare !== null) { v1 = bare; i = k + 1; }
    }
    if (v1 !== null && v2 === null) {
      let r = i;
      if (isWord(T[r]) && RANGE.has(T[r].w)) {
        r++;
        while (isWord(T[r]) && (['o', 'ao', 'versiculo', 'verso'].includes(T[r].w))) r++;
        const last = numberAt(T, r);
        if (last !== null) { v2 = last; i = r + 1; }
      }
    }
    return { ch, v1, v2, end: i, pendingVerse, explicit };
  }

  const NEGATORS = new Set(['nao', 'nunca', 'jamais', 'evite', 'evitem', 'sem', 'ninguem']);
  const negated = (T, anchor) => T.slice(Math.max(0, anchor - 4), anchor).some((t) => NEGATORS.has(t.w));

  // ---------- Cada tipo de comando ----------
  // Obadias, Filemom, 2 João, 3 João e Judas têm um capítulo só: "Judas 24" é o versículo 24 do capítulo 1.
  const ONE_CHAPTER = new Set([30, 56, 62, 63, 64]);
  function findBible(T) {
    for (let i = 0; i < T.length; i++) {
      const hit = matchBookAt(T, i);
      if (!hit) continue;
      const book = resolveBook(T, i, hit);
      if (!book) return { anchor: i, intent: { type: 'none', reason: 'book-ambiguous' } };
      // Repetição ("Lucas, Lucas cinco") e hesitação entre o livro e o resto não mudam a referência.
      let len = hit.len;
      const LEAD_IN = ['evangelho', 'segundo', 'carta', 'livro', 'de', 'do', 'da', 'dos', 'aos', 'ao', 'epistola', 'o'];
      for (;;) {
        let skip = 0;
        while (T[i + len + skip] && ((isWord(T[i + len + skip]) && LEAD_IN.includes(T[i + len + skip].w)) || T[i + len + skip].ord) && skip < 3) skip++;
        const again = matchBookAt(T, i + len + skip);
        if (!again || !(again.bi === book.bi || again.family === hit.family)) break;
        len += skip + again.len;
      }
      // "Primeira de Samuel, primeira de Samuel": a mesma sequência (com o número) dita duas vezes.
      const seq = T.slice(book.start, i + len).map((t) => t.w);
      if (seq.length > 1 && seq.every((w, k) => T[i + len + k] && T[i + len + k].w === w)) len += seq.length;
      let tail = parseTail(T, i + len);
      if (ONE_CHAPTER.has(book.bi)) {
        const at = i + len, verse = T[at] && T[at].n === undefined && VERSE.has(T[at].w) ? numberAt(T, at + 1) : null;
        if (verse !== null) tail = { ch: 1, v1: verse, v2: null, end: at + 2, pendingVerse: false };
        else if (tail && tail.v1 === null && !tail.pendingVerse && tail.ch > 1) tail = { ...tail, ch: 1, v1: tail.ch };
      }
      if (!tail) return { anchor: book.start, intent: { type: 'incomplete', what: 'chapter', bi: book.bi }, end: i + len };
      const ref = { bi: book.bi, ch: tail.ch, v1: tail.v1, v2: tail.v2, hasCh: true };
      // Confiança: nome aproximado ou sigla, e número solto sem "capítulo"/"versículo", pedem confirmação.
      const confidence = Math.max(0, 1 - (hit.fuzzy ? 0.35 : 0) - (tail.explicit ? 0 : 0.1) - (negated(T, book.start) ? 0.5 : 0));
      const base = tail.v1 === null && tail.pendingVerse ? { type: 'incomplete', what: 'verse', ref }
        : { type: 'bible', ref, scope: tail.v1 === null ? 'chapter' : 'verse' };
      const outside = T.length - (tail.end - book.start);
      return { anchor: book.start, end: tail.end, intent: { ...base, confidence, ...(confidence < 0.7 ? { uncertain: true } : {}), bare: !tail.explicit && outside > 2 } };
    }
    return null;
  }

  // ---------- Edição (versão) da Bíblia pelo nome falado ----------
  // Nomes por extenso valem sozinhos; siglas curtas ("nvi", "aa") só depois de uma palavra como "na", "versão" ou "usar".
  const EDITION_NAMES = [
    ['acf', ['almeida', 'corrigida', 'fiel'], false], ['acf', ['almeida', 'corrigida'], false], ['acf', ['acf'], true], ['acf', ['a', 'c', 'f'], true],
    ['aa', ['almeida', 'revisada'], false], ['aa', ['aa'], true],
    ['nvi', ['nova', 'versao', 'internacional'], false], ['nvi', ['nvi'], true], ['nvi', ['n', 'v', 'i'], true],
  ];
  const EDITION_CUES = new Set(['versao', 'edicao', 'traducao', 'na', 'em', 'para', 'pela', 'pelo', 'com', 'usar', 'use', 'usem', 'mude', 'troque']);
  function findEdition(T) {
    for (let i = 0; i < T.length; i++) {
      for (const [version, words, needsCue] of EDITION_NAMES) {
        if (!words.every((w, k) => T[i + k] && T[i + k].n === undefined && !T[i + k].sym && T[i + k].w === w)) continue;
        if (needsCue && !T.slice(Math.max(0, i - 2), i).some((t) => EDITION_CUES.has(t.w))) continue;
        return { anchor: i, end: i + words.length, intent: { type: 'edition', version } };
      }
    }
    return null;
  }

  function hymnNumber(T, i) {
    let k = i;
    while (T[k] && T[k].n === undefined && ['de', 'do', 'da', 'numero', 'n', 'o', 'a', 'no', 'na', 'crista', 'cristao', 'cristas'].includes(T[k].w)) k++;
    return T[k] && T[k].n !== undefined ? { number: T[k].n, end: k + 1 } : null;
  }
  const SING = new Set(['cantar', 'cantemos', 'louvar', 'louvemos', 'entoar', 'entoemos', 'cantaremos', 'louvaremos']);
  const SING_GLUE = new Set(['o', 'a', 'com', 'hino', 'numero', 'n', 'de', 'do', 'da', 'no', 'na', 'agora', 'vamos', 'mais', 'proximo']);
  function findHarpa(T, titles) {
    for (let i = 0; i < T.length; i++) {
      if (['harpa', 'harpas', 'hino', 'hinos', 'hinario'].includes(T[i].w)) {
        const found = hymnNumber(T, i + 1);
        if (found) return { anchor: i, end: found.end, intent: { type: 'harpa', number: found.number, via: 'number' } };
      }
      // "o número quinze da Harpa" / "o quinze da Harpa Cristã"
      if (T[i].n !== undefined && !T[i].ord) {
        const next = T[i + 1], after = T[i + 2];
        if (next && ['da', 'na', 'de'].includes(next.w) && after && after.w === 'harpa') {
          return { anchor: i, end: i + 3, intent: { type: 'harpa', number: T[i].n, via: 'number' } };
        }
      }
    }
    // "Vamos louvar o 212": verbo de canto e um número solto, sem livro da Bíblia na frase, é número de hino.
    if (!T.some((t, k) => matchBookAt(T, k))) {
      for (let i = 0; i < T.length; i++) {
        if (!SING.has(T[i].w)) continue;
        for (let k = i + 1; k < Math.min(T.length, i + 5); k++) {
          if (T[k].n !== undefined && !T[k].ord && (!T[k].article || (k === T.length - 1 && T[k - 1].w === 'o'))) return { anchor: i, end: k + 1, intent: { type: 'harpa', number: T[k].n, via: 'number' } };
          if (T[k].n === undefined && !SING_GLUE.has(T[k].w)) break;
        }
      }
    }
    if (titles && titles.size) {
      const joined = ' ' + T.map((t) => t.w).join(' ') + ' ';
      const cue = T.some((t) => ['hino', 'harpa', 'cantar', 'cantemos', 'louvar', 'louvemos', 'entoar', 'entoemos', 'cante', 'cantaremos'].includes(t.w));
      if (cue) {
        let best = null;
        for (const [title, numbers] of titles) {
          if (!joined.includes(' ' + title + ' ')) continue;
          if (!best || title.length > best.title.length) best = { title, numbers };
          else if (title.length === best.title.length && title !== best.title) best = { title, numbers: [...best.numbers, ...numbers] };
        }
        if (best) {
          if (best.numbers.length !== 1) return { anchor: 0, end: T.length, intent: { type: 'none', reason: 'title-ambiguous' } };
          return { anchor: 0, end: T.length, intent: { type: 'harpa', number: best.numbers[0], via: 'title' } };
        }
      }
    }
    return null;
  }

  const CHORUS_CUES = ['repita', 'repetir', 'repete', 'repitam', 'repitamos', 'volte', 'voltar', 'voltemos', 'vamos', 'agora',
    'cante', 'cantemos', 'cantar', 'passe'];
  function findStanza(T) {
    const chorus = T.findIndex((t) => t.w === 'coro' || t.w === 'refrao');
    if (chorus >= 0 && T.some((t) => CHORUS_CUES.includes(t.w))) {
      return { anchor: chorus, end: chorus + 1, intent: { type: 'stanza', which: 'chorus' } };
    }
    const s = T.findIndex((t) => t.w === 'estrofe' || t.w === 'estrofes');
    if (s >= 0) {
      const before = T[s - 1], after = T[s + 1];
      if (before && before.n !== undefined && before.ord) return { anchor: s - 1, end: s + 1, intent: { type: 'stanza', which: 'number', n: before.n } };
      if (after && after.n !== undefined) return { anchor: s, end: s + 2, intent: { type: 'stanza', which: 'number', n: after.n } };
      if (before && before.w === 'ultima') return { anchor: s - 1, end: s + 1, intent: { type: 'stanza', which: 'last' } };
      if (before && before.w === 'proxima') return { anchor: s - 1, end: s + 1, intent: { type: 'stanza', which: 'next' } };
      if (before && before.w === 'anterior') return { anchor: s - 1, end: s + 1, intent: { type: 'stanza', which: 'prev' } };
      if (after && after.w === 'anterior') return { anchor: s, end: s + 2, intent: { type: 'stanza', which: 'prev' } };
    }
    return null;
  }

  function findFollow(T) {
    const f = T.findIndex((t) => t.w.startsWith('acompanh'));
    if (f < 0) return null;
    const stop = T.slice(Math.max(0, f - 3), f).some((t) => ['parar', 'pare', 'paremos', 'chega', 'encerrar', 'desligar', 'desligue', 'desative', 'interrompa', 'cancelar'].includes(t.w));
    const rest = T.slice(f).map((t) => t.w);
    const scope = rest.includes('leitura') || rest.includes('texto') ? 'reading' : rest.some((w) => ['canto', 'hino', 'letra', 'harpa', 'louvor'].includes(w)) ? 'singing' : null;
    if (!scope) return null;
    return { anchor: Math.max(0, f - 3), end: f + 1, intent: { type: 'follow', on: !stop, scope } };
  }

  // "Versículo oito", "capítulo treze", "do dez ao quinze": dependem do que já está aberto.
  function findPart(T) {
    let ch = null, v1 = null, v2 = null, anchor = -1;
    for (let i = 0; i < T.length; i++) {
      const w = T[i].w;
      if (CAP.has(w) && numberAt(T, i + 1) !== null) { ch = T[i + 1].n; if (anchor < 0) anchor = i; i++; continue; }
      if (VERSE.has(w) && v1 === null) {
        let k = i + 1;
        while (T[k] && T[k].n === undefined && ['numero', 'do', 'de', 'o'].includes(T[k].w)) k++;
        if (numberAt(T, k) !== null) {
          v1 = T[k].n; if (anchor < 0) anchor = i;
          let r = k + 1;
          if (T[r] && RANGE.has(T[r].w)) {
            r++;
            while (T[r] && T[r].n === undefined && ['o', 'ao', 'versiculo', 'verso'].includes(T[r].w)) r++;
            if (T[r] && T[r].n !== undefined) v2 = T[r].n;
          }
        }
      }
    }
    if (v1 === null && ch === null) {
      // "vamos ler do dez ao quinze"
      const read = T.findIndex((t) => ['ler', 'leia', 'leiam', 'leiamos', 'leitura'].includes(t.w));
      if (read >= 0) {
        for (let i = read + 1; i < T.length; i++) {
          if (['do', 'de', 'desde'].includes(T[i].w) && T[i + 1] && T[i + 1].n !== undefined && T[i + 2] && RANGE.has(T[i + 2].w) && T[i + 3] && T[i + 3].n !== undefined) {
            return { anchor: read, intent: { type: 'part', ch: null, v1: T[i + 1].n, v2: T[i + 3].n } };
          }
        }
      }
      return null;
    }
    return { anchor, intent: { type: 'part', ch, v1, v2 } };
  }

  const BACK = ['voltemos', 'volte', 'voltar', 'retorne', 'retornemos', 'volta'];
  function findStep(T) {
    const at = (w) => T.findIndex((t) => t.w === w);
    const verse = T.findIndex((t) => VERSE.has(t.w));
    const back = BACK.map(at).filter((i) => i >= 0);
    if (at('anterior') >= 0 && (back.length || verse >= 0)) return { anchor: Math.min(at('anterior'), ...back, verse >= 0 ? verse : Infinity), intent: { type: 'step', dir: -1 } };
    if (verse >= 0 && (at('proximo') >= 0 || at('seguinte') >= 0)) return { anchor: verse, intent: { type: 'step', dir: 1 } };
    return null;
  }

  // ---------- Correções ("... versículo seis, desculpa, oito") ----------
  const MARKERS = [['desculpa'], ['desculpe'], ['perdao'], ['perdoe'], ['quer', 'dizer'], ['ou', 'melhor'], ['na', 'verdade'], ['corrigindo'], ['errei'], ['opa'], ['digo']];
  function splitCorrections(T) {
    const parts = [[]];
    for (let i = 0; i < T.length; i++) {
      const marker = MARKERS.find((m) => m.every((w, k) => T[i + k] && T[i + k].w === w));
      const notAfterNumber = T[i].w === 'nao' && T[i - 1] && T[i - 1].n !== undefined && T.slice(i + 1, i + 4).some((t) => t.n !== undefined);
      if (marker) { parts.push([]); i += marker.length - 1; } else if (notAfterNumber) parts.push([]);
      else parts[parts.length - 1].push(T[i]);
    }
    return parts.filter((p, i) => p.length || i === 0);
  }

  function patch(intent, T) {
    const numbers = T.filter((t) => t.n !== undefined);
    if (!numbers.length) return { intent, ok: true, unchanged: true };
    if (intent.type === 'harpa') return { intent: { ...intent, number: numbers[numbers.length - 1].n, via: 'number' }, ok: true };
    if (intent.type !== 'bible' && intent.type !== 'part') return { intent, ok: false };
    const ref = intent.type === 'bible' ? { ...intent.ref } : { ch: intent.ch, v1: intent.v1, v2: intent.v2 };
    const hasCap = T.some((t) => CAP.has(t.w)), hasVerse = T.some((t) => VERSE.has(t.w));
    const nums = numbers.map((t) => t.n);
    if (hasCap && !hasVerse) { ref.ch = nums[0]; ref.v1 = ref.v1 ?? null; }
    else if (hasVerse) { ref.v1 = nums[0]; ref.v2 = nums.length > 1 ? nums[1] : null; }
    else if (nums.length >= 2 && ref.v1 !== null && ref.v1 !== undefined) { ref.v1 = nums[0]; ref.v2 = nums[1]; }
    else if (ref.v2 !== null && ref.v2 !== undefined) ref.v2 = nums[0];
    else if (ref.v1 !== null && ref.v1 !== undefined) ref.v1 = nums[0];
    else ref.ch = nums[0];
    return {
      ok: true,
      intent: intent.type === 'bible' ? { ...intent, ref, scope: ref.v1 === null || ref.v1 === undefined ? 'chapter' : 'verse' }
        : { type: 'part', ch: ref.ch, v1: ref.v1, v2: ref.v2 },
    };
  }

  // "...capítulo treze versículo dois" dito como correção troca o capítulo e o versículo juntos.
  function mergePart(intent, part) {
    const ref = intent.type === 'bible' ? { ...intent.ref } : { ch: intent.ch, v1: intent.v1, v2: intent.v2 };
    if (part.ch != null) { ref.ch = part.ch; ref.v1 = part.v1 ?? null; ref.v2 = part.v2 ?? null; } else { ref.v1 = part.v1; ref.v2 = part.v2 ?? null; }
    return intent.type === 'bible' ? { ...intent, ref, scope: ref.v1 == null ? 'chapter' : 'verse' } : { type: 'part', ch: ref.ch, v1: ref.v1, v2: ref.v2 };
  }

  // ---------- Entrada principal ----------
  function parseTokens(T, options) {
    const found = [];
    const add = (f) => { if (f) found.push(f); };
    add(findFollow(T));
    add(findStanza(T));
    if (options.harpa !== false) add(findHarpa(T, options.titles));
    if (options.bible !== false) {
      add(findBible(T));
    }
    if (options.bible !== false && !found.some((f) => ['bible', 'incomplete'].includes(f.intent.type))) {
      add(findPart(T)); add(findStep(T));
    }
    // "Lucas doze seis na NVI" leva a edição junto; "mude para a NVI" sozinho só troca a edição.
    const edition = options.bible !== false ? findEdition(T) : null;
    if (edition) {
      const host = found.find((f) => f.intent.type === 'bible' || f.intent.type === 'part' || f.intent.type === 'step');
      if (host) host.intent = { ...host.intent, version: edition.intent.version };
      else if (!found.length) add(edition);
    }
    if (!found.length) {
      // "Harpa Cristã" ou "o hino" sem número: o número pode vir no resultado seguinte.
      const cue = options.harpa !== false && T.some((t) => t.w === 'harpa' || t.w === 'hino');
      return cue ? { type: 'incomplete', what: 'hymn' } : { type: 'none', reason: 'no-command' };
    }
    found.sort((a, b) => a.anchor - b.anchor);
    const first = found[0];
    if (first.intent.type !== 'none' && negated(T, first.anchor)) return { type: 'none', reason: 'negated' };
    return first.intent;
  }

  const CUES = new Set(['agora', 'vamos', 'vamo', 'va', 'vai', 'passe', 'passemos', 'leia', 'leiam', 'ler', 'leiamos', 'abra', 'abram',
    'mostre', 'mostrem', 'projete', 'projetem', 'volte', 'voltemos', 'voltar', 'retorne', 'retornemos', 'proximo', 'seguinte',
    'mude', 'mudemos', 'troque', 'troquemos', 'use', 'usem', 'usar']);

  // options: { titles: Map(título normalizado → [números]), bible:false, harpa:false }
  function parse(text, options = {}) {
    const T = numberize(tokenize(text));
    const parts = splitCorrections(T);
    let intent = parseTokens(parts[0], options);
    let corrected = false, uncertain = false;
    for (const part of parts.slice(1)) {
      const again = parseTokens(part, options);
      if (again.type === 'bible' || again.type === 'harpa') { intent = again; corrected = true; continue; }
      if (intent.type === 'none' || intent.type === 'incomplete') continue;
      if (again.type === 'part' && (intent.type === 'bible' || intent.type === 'part')) { intent = mergePart(intent, again); corrected = true; continue; }
      const result = patch(intent, part);
      if (!result.ok) uncertain = true;
      else if (!result.unchanged) { intent = result.intent; corrected = true; }
    }
    const cue = T.some((t) => CUES.has(t.w));
    // Livro e número no meio de uma conversa, sem "capítulo", "versículo" nem pedido ("vamos abrir"): só com confirmação.
    if (intent.bare && !cue && !intent.uncertain) { intent = { ...intent, uncertain: true, confidence: Math.min(intent.confidence, 0.6) }; }
    delete intent.bare;
    return { ...intent, cue, ...(corrected ? { corrected: true } : {}), ...(uncertain ? { uncertain: true } : {}) };
  }

  function titleIndex(hymns) {
    const map = new Map();
    for (const h of hymns || []) {
      const key = tokenize(h.titulo).map((t) => t.w).join(' ');
      if (!key || (key.split(' ').length < 2 && key.length < 8)) continue;
      map.set(key, [...(map.get(key) || []), h.numero]);
    }
    return map;
  }

  // Fala que é só um número ("dezesseis", "versículo dezesseis", "do quatro ao sete"): o versículo que faltava
  // depois de um livro e capítulo ditos antes. Devolve null se houver qualquer outra coisa na frase.
  function bareVerse(text) {
    const T = numberize(tokenize(text));
    const numbers = T.filter((t) => t.n !== undefined);
    if (!numbers.length || numbers.length > 2) return null;
    if (!T.every((t) => t.n !== undefined || VERSE.has(t.w) || LINK.has(t.w) || HESITATION.has(t.w) || RANGE.has(t.w) || t.w === 'e' || t.w === 'desde')) return null;
    if (numbers.length === 2 && !T.some((t) => RANGE.has(t.w))) return null;
    return { v1: numbers[0].n, v2: numbers.length > 1 ? numbers[1].n : null };
  }

  // Frase que parece uma tentativa de referência (livro, "capítulo", "versículo" ou hino), entendida ou não.
  function looksLikeReference(text) {
    const T = numberize(tokenize(text));
    const hasNumber = T.some((t) => t.n !== undefined);
    const marker = T.some((t) => t.n === undefined && !t.sym && (CAP.has(t.w) || VERSE.has(t.w)));
    const book = T.some((t, i) => matchBookAt(T, i));
    const hymn = T.some((t) => ['harpa', 'harpas', 'hino', 'hinos'].includes(t.w));
    return (book && (hasNumber || marker)) || (marker && hasNumber) || (hymn && hasNumber);
  }
  // Palavras da fala em forma fonética, para comparar com o que já foi corrigido pelo operador.
  const keyTokens = (text) => tokenize(text).filter((t) => !t.sym).map((t) => (t.n !== undefined ? String(t.n) : phon(t.w))).filter(Boolean);

  H.nlu = { parse, tokenize, numberize, titleIndex, norm, bareVerse, looksLikeReference, keyTokens, distance };
})();
