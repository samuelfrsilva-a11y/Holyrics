// Bíblia (estilo Holyrics): grade de livros coloridos, capítulos, versículos e modal de pesquisa rápida.
// 3 versões em português carregadas de JSON estático (jsDelivr) e guardadas em cache (IndexedDB).
(function () {
  const H = (window.H = window.H || {});

  const VERS = [
    ['acf', 'ACF', 'ACF – Almeida Corrigida Fiel'],
    ['aa', 'AA', 'AA – Almeida Revisada'],
    ['nvi', 'NVI', 'NVI – Nova Versão Internacional'],
  ];
  const URL_BASE = 'https://cdn.jsdelivr.net/gh/thiagobodruk/biblia@16ac7ec8831f8d19162bb320740e536c1bc8e21a/json/';

  // [nome, aliases, abreviação exibida]
  const BOOKS = [
    ['Gênesis', 'gn,gen', 'Gn'], ['Êxodo', 'ex,exo', 'Êx'], ['Levítico', 'lv,lev', 'Lv'], ['Números', 'nm,num', 'Nm'], ['Deuteronômio', 'dt,deu', 'Dt'],
    ['Josué', 'js,jos', 'Js'], ['Juízes', 'jz,jui', 'Jz'], ['Rute', 'rt,rut', 'Rt'], ['1 Samuel', '1sm,1sa', '1Sm'], ['2 Samuel', '2sm,2sa', '2Sm'],
    ['1 Reis', '1rs,1re', '1Rs'], ['2 Reis', '2rs,2re', '2Rs'], ['1 Crônicas', '1cr', '1Cr'], ['2 Crônicas', '2cr', '2Cr'], ['Esdras', 'ed,esd', 'Ed'],
    ['Neemias', 'ne', 'Ne'], ['Ester', 'et,est', 'Et'], ['Jó', 'job', 'Jó'], ['Salmos', 'sl,sal,salmo', 'Sl'], ['Provérbios', 'pv,pr,pro', 'Pv'],
    ['Eclesiastes', 'ec,ecl', 'Ec'], ['Cantares', 'ct,can,cantares', 'Ct'], ['Isaías', 'is,isa', 'Is'], ['Jeremias', 'jr,jer', 'Jr'], ['Lamentações', 'lm,lam', 'Lm'],
    ['Ezequiel', 'ez,eze', 'Ez'], ['Daniel', 'dn,dan', 'Dn'], ['Oseias', 'os,ose', 'Os'], ['Joel', 'jl,joe', 'Jl'], ['Amós', 'am', 'Am'],
    ['Obadias', 'ob', 'Ob'], ['Jonas', 'jn,jon', 'Jn'], ['Miqueias', 'mq,miq', 'Mq'], ['Naum', 'na,nau', 'Na'], ['Habacuque', 'hc,hab', 'Hc'],
    ['Sofonias', 'sf,sof', 'Sf'], ['Ageu', 'ag', 'Ag'], ['Zacarias', 'zc,zac', 'Zc'], ['Malaquias', 'ml,mal', 'Ml'],
    ['Mateus', 'mt,mat', 'Mt'], ['Marcos', 'mc,mar', 'Mc'], ['Lucas', 'lc,luc', 'Lc'], ['João', 'jo,joa', 'Jo'], ['Atos', 'at,atos', 'At'],
    ['Romanos', 'rm,rom', 'Rm'], ['1 Coríntios', '1co', '1Co'], ['2 Coríntios', '2co', '2Co'], ['Gálatas', 'gl,gal', 'Gl'], ['Efésios', 'ef,efe', 'Ef'],
    ['Filipenses', 'fp,fil', 'Fp'], ['Colossenses', 'cl,col', 'Cl'], ['1 Tessalonicenses', '1ts,1te', '1Ts'], ['2 Tessalonicenses', '2ts,2te', '2Ts'],
    ['1 Timóteo', '1tm,1ti', '1Tm'], ['2 Timóteo', '2tm,2ti', '2Tm'], ['Tito', 'tt,tit', 'Tt'], ['Filemom', 'fm,flm', 'Fm'], ['Hebreus', 'hb,heb', 'Hb'],
    ['Tiago', 'tg,tia', 'Tg'], ['1 Pedro', '1pe,1pd', '1Pe'], ['2 Pedro', '2pe,2pd', '2Pe'], ['1 João', '1jo,1jn', '1Jo'], ['2 João', '2jo,2jn', '2Jo'],
    ['3 João', '3jo,3jn', '3Jo'], ['Judas', 'jd,jud', 'Jd'], ['Apocalipse', 'ap,apo', 'Ap'],
  ];

  // Categorias e cores (tons escuros: texto branco com contraste mínimo de 4,5:1).
  const CATS = [
    { n: 'Pentateuco', c: '#7a4a22', to: 4 }, { n: 'Históricos', c: '#b45f06', to: 16 }, { n: 'Poéticos', c: '#c0392b', to: 21 },
    { n: 'Profetas maiores', c: '#7d3c98', to: 26 }, { n: 'Profetas menores', c: '#a23b8f', to: 38 }, { n: 'Evangelhos', c: '#2e4a9e', to: 42 },
    { n: 'Atos', c: '#0e7490', to: 43 }, { n: 'Epístolas', c: '#1a7f4b', to: 64 }, { n: 'Apocalipse', c: '#4f7a14', to: 65 },
  ];
  const cat = (i) => CATS.find((c) => i <= c.to);

  const keyOf = (s) => H.norm(s).replace(/[\s.]/g, '');
  const ALIAS = BOOKS.map(([n, a]) => [keyOf(n), ...a.split(',')]);

  function findBook(k) {
    // 1º abreviações (jo = João), 2º nome completo, 3º início do nome (3+ letras).
    let i = ALIAS.findIndex((a) => a.slice(1).includes(k));
    if (i < 0) i = ALIAS.findIndex((a) => a[0] === k);
    if (i < 0 && k.length >= 3) i = ALIAS.findIndex((a) => a[0].startsWith(k));
    return i;
  }

  function matchBooks(raw) {
    if (/^jó(?=$|[\s:.,])/i.test(String(raw || '').trim())) return [17];
    const k = keyOf(raw);
    if (!k || /\d/.test(k.replace(/^[1-3]/, ''))) return [];
    const exactAlias = [], exactFull = [], starts = [], numBook = [];
    for (let i = 0; i < BOOKS.length; i++) {
      const [full, ...als] = ALIAS[i];
      if (als.includes(k)) exactAlias.push(i);
      else if (full === k) exactFull.push(i);
      else if (full.startsWith(k) || als.some((a) => a.startsWith(k))) starts.push(i);
      else if (/^[1-3]/.test(full) && full.slice(1).startsWith(k)) numBook.push(i);
    }
    return [...exactAlias, ...exactFull, ...starts, ...numBook].slice(0, 8);
  }

  // Aceita abreviações e nomes completos, inclusive livros com mais de uma palavra.
  // Exemplos: "jo 3:16", "1 coríntios 13:4-7", "1 cor 13", "salmos 23", "gn 1.1".
  H.parseRef = (q) => {
    const clean = H.norm(q || '').replace(/[.]+/g, '.').replace(/\s+/g, ' ').trim();
    if (!clean) return null;

    const aliases = [];
    BOOKS.forEach(([name, short], bi) => {
      short.split(',').forEach((alias) => {
        const value = H.norm(alias).replace(/\s+/g, ' ').trim();
        if (value) aliases.push({ bi, value, priority: 0 });
      });
      const fullName = H.norm(name).replace(/\s+/g, ' ').trim();
      if (fullName) aliases.push({ bi, value: fullName, priority: 1 });
    });
    aliases.sort((a, b) => b.value.length - a.value.length || a.priority - b.priority);

    let book = null;
    let bookEnd = 0;

    // Com o acento explícito, "Jó" continua podendo ser diferenciado de "João".
    if (/^jó(?=$|[\s:.,])/i.test(String(q || '').trim())) {
      book = { bi: 17, value: H.norm('Jó') };
      bookEnd = 2;
    } else {
      book = aliases.find(({ value }) =>
        clean === value ||
        clean.startsWith(value + ' ') ||
        clean.startsWith(value + ':') ||
        clean.startsWith(value + '.') ||
        clean.startsWith(value + ',')
      );
      if (book) bookEnd = book.value.length;
    }

    // Permite abreviação parcial com número, por exemplo "1 cor 13".
    if (!book) {
      const numberStart = clean.search(/(?:\s+|[:.,])\d/);
      if (numberStart > 0) {
        const bookPart = clean.slice(0, numberStart).trim();
        const bi = findBook(keyOf(bookPart));
        if (bi >= 0) {
          book = { bi, value: bookPart };
          bookEnd = bookPart.length;
        }
      }
    }
    if (!book) return null;

    const rest = clean.slice(bookEnd).trim().replace(/^[:.,]\s*/, '');
    if (!rest) return { bi: book.bi, ch: 1, v1: null, v2: null, hasCh: false };

    const m = /^(\d+)(?:(?:\s*[:.,v]\s*|\s+)(\d+)(?:(?:\s*[-–]\s*|\s+a\s+|\s+)(\d+))?)?$/.exec(rest);
    if (!m) return null;

    return {
      bi: book.bi,
      ch: Number(m[1]),
      v1: m[2] ? Number(m[2]) : null,
      v2: m[3] ? Number(m[3]) : null,
      hasCh: true,
    };
  };

  const cache = {};
  const normIndex = {}; // índice normalizado por versão para pesquisa rápida instantânea
  const wordIndex = {}; // o mesmo índice sem pontuação, para o acompanhamento da leitura
  let quickKeyCaptureInstalled = false;

  const pendingLoads = new Map();
  const savedVersions = new Set();
  async function readVersion(v) {
    let stored = await H.idb.get('bible_' + v).catch(() => null);
    if (stored) {
      try { H.catalog.bible(stored); savedVersions.add(v); return stored; }
      catch { /* Tenta recuperar uma edição antiga incompleta. */ }
    }
    if (!window.KASPER_CONFIG.onlineBible) throw new Error('Importe a edição em Configurações.');
    const response = await fetch(URL_BASE + v + '.json', { signal: AbortSignal.timeout(15000) });
    if (!response.ok) throw new Error('HTTP ' + response.status);
    const data = H.catalog.bible(JSON.parse((await response.text()).replace(/^\uFEFF/, '')));
    try { await H.idb.set('bible_' + v, data); savedVersions.add(v); } catch { /* Disponível nesta sessão. */ }
    return data;
  }
  function load(v) {
    if (cache[v]) return Promise.resolve(cache[v]);
    if (!pendingLoads.has(v)) pendingLoads.set(v, readVersion(v)
      .then(data => (cache[v] ||= data)).finally(() => pendingLoads.delete(v)));
    return pendingLoads.get(v);
  }

  function getNormIndex(v, data) {
    if (normIndex[v]) return normIndex[v];
    const idx = [];
    for (let bi = 0; bi < data.length; bi++) {
      const chs = data[bi].chapters;
      for (let ci = 0; ci < chs.length; ci++) {
        const vs = chs[ci];
        for (let vi = 0; vi < vs.length; vi++) {
          idx.push({ bi, ci, vi, t: vs[vi], n: H.norm(vs[vi]) });
        }
      }
    }
    return (normIndex[v] = idx);
  }

  const S = {
    ver: VERS.find(([v]) => v === H.ls.get('bver', 'acf'))?.[0] || 'acf',
    ver2: VERS.find(([v]) => v === H.ls.get('bver2', 'nvi'))?.[0] || 'nvi',
    cmp: false,
    bi: 0,
    ci: 0,
    sel: [],
    touched: false, // o operador (ou a voz) já escolheu algo: a tela inicial em Gênesis 1 não é contexto
    data: null,
    data2: null,
  };
  const verses = () => (S.data && S.data[S.bi] && S.data[S.bi].chapters[S.ci]) || [];
  const labelFor = (a, b) => `${BOOKS[S.bi][0]} ${S.ci + 1}:${a + 1}${b > a ? '-' + (b + 1) : ''}`;

  function slideFor(a, b) {
    const refTxt = (v) => `${labelFor(a, b)} – ${v.toUpperCase()}`;
    const text = (d) => (d[S.bi]?.chapters[S.ci] || []).slice(a, b + 1).map((t, i) => (b > a ? `${a + i + 1} ` : '') + t).join(' ');
    const blocks = [{ text: text(S.data), ref: refTxt(S.ver) }];
    if (S.cmp && S.data2) blocks.push({ text: text(S.data2), ref: refTxt(S.ver2) });
    return { label: labelFor(a, b), blocks };
  }

  // Destaca termos buscados no texto mantendo acentos originais
  function highlightText(text, term) {
    const words = H.norm(term).split(/\s+/).filter((w) => w.length >= 2);
    if (!words.length) return H.esc(text);
    const normT = H.norm(text);
    const marks = new Array(text.length).fill(false);
    if (normT.length === text.length) {
      words.forEach((w) => {
        let pos = 0;
        while ((pos = normT.indexOf(w, pos)) !== -1) {
          for (let k = pos; k < pos + w.length; k++) marks[k] = true;
          pos += w.length;
        }
      });
      let out = '';
      let open = false;
      for (let i = 0; i < text.length; i++) {
        if (marks[i] && !open) { out += '<mark>'; open = true; }
        else if (!marks[i] && open) { out += '</mark>'; open = false; }
        out += H.esc(text[i]);
      }
      if (open) out += '</mark>';
      return out;
    }
    return H.esc(text);
  }

  // ----- Coluna lateral: versículos do capítulo atual -----
  function buildRail() {
    const slides = verses().map((_, i) => { const s = slideFor(i, i); s.rail = String(i + 1); return s; });
    const vl = VERS.find((v) => v[0] === S.ver)[1] + (S.cmp ? ' + ' + VERS.find((v) => v[0] === S.ver2)[1] : '');
    H.rail.show({
      title: `${BOOKS[S.bi][0]} ${S.ci + 1}`, sub: `${cat(S.bi).n} · ${vl}`, slides, kind: 'bible', id: 'bible',
      range: slideFor, edge: stepChapter,
      onGo: (a, b) => { S.sel = [a, b]; markVerses(); },
    });
    if (S.sel.length) H.rail.mark(S.sel[0], S.sel[1]);
  }

  function stepChapter(d) {
    S.touched = true;
    if (d > 0) {
      if (S.ci + 1 < S.data[S.bi].chapters.length) S.ci++;
      else if (S.bi + 1 < S.data.length) { S.bi++; S.ci = 0; } else return;
      S.sel = [0, 0];
    } else {
      if (S.ci > 0) S.ci--;
      else if (S.bi > 0) { S.bi--; S.ci = S.data[S.bi].chapters.length - 1; } else return;
      const n = verses().length; S.sel = [n - 1, n - 1];
    }
    paintAll();
    H.rail.go(S.sel[0]);
  }

  // ----- Cabeçalho, faixa de capítulos e lista de versículos -----
  const testament = (i) => (i < 39 ? 'Antigo Testamento' : 'Novo Testamento');
  function paintHead() {
    const chapters = S.data ? S.data[S.bi].chapters.length : 0;
    H.$('#bTitleText').textContent = `${BOOKS[S.bi][0]} ${S.ci + 1}`;
    H.$('#bTrail').innerHTML = `${testament(S.bi)} <span aria-hidden="true">/</span> ${cat(S.bi).n}`;
    H.$('#bChapPrev').disabled = S.bi === 0 && S.ci === 0;
    H.$('#bChapNext').disabled = !S.data || (S.bi === BOOKS.length - 1 && S.ci >= chapters - 1);
  }
  function paintBooks() {
    H.$('#pane-biblia').style.setProperty('--bk', cat(S.bi).c);
    paintHead();
  }
  function paintChaps() {
    const n = S.data ? S.data[S.bi].chapters.length : 0;
    const strip = H.$('#bChaps');
    strip.innerHTML = Array.from({ length: n }, (_, i) => `<button type="button" class="chap ${i === S.ci ? 'sel' : ''}" data-i="${i}" aria-label="Capítulo ${i + 1}" aria-pressed="${i === S.ci}" tabindex="${i === S.ci ? 0 : -1}">${i + 1}</button>`).join('');
    const current = H.$('.sel', strip);
    if (current) strip.scrollLeft = current.offsetLeft - (strip.clientWidth - current.offsetWidth) / 2;
    paintHead();
  }
  function paintVerses() {
    const second = S.cmp && S.data2 ? S.data2[S.bi]?.chapters[S.ci] || [] : null;
    H.$('#bVerses').innerHTML = verses().map((text, i) =>
      `<button type="button" class="num vrow" data-i="${i}" aria-pressed="false"><b>${i + 1}</b><span class="vtext">${H.esc(text)}${second && second[i] != null ? `<em class="v2"><small>${S.ver2.toUpperCase()}</small> ${H.esc(second[i])}</em>` : ''}</span><i class="vchk" aria-hidden="true">${H.ico('check')}</i></button>`).join('')
      || `<div class="empty"><p>${S.data ? 'Capítulo sem versículos.' : 'Carregando a Bíblia…'}</p></div>`;
    markVerses();
  }
  function markVerses() {
    const [a, b] = S.sel.length ? S.sel : [-1, -1];
    H.$$('#bVerses .num').forEach((n, i) => {
      const on = i >= a && i <= b;
      n.classList.toggle('sel', on);
      n.setAttribute('aria-pressed', String(on));
      n.tabIndex = (a >= 0 ? i === a : i === 0) ? 0 : -1; // um só ponto de parada no Tab; as setas percorrem a lista
    });
    const s = H.$('#bVerses .sel'); if (s) s.scrollIntoView({ block: 'nearest' });
  }
  function paintAll() { paintBooks(); paintChaps(); paintVerses(); buildRail(); }

  function paintVers() {
    H.$('#bVers').innerHTML = VERS.map(([v, s, l]) => `<button type="button" role="menuitemradio" aria-checked="${v === S.ver}" data-v="${v}" class="${v === S.ver ? 'on' : ''}"><b>${s}</b><span>${l.split('– ')[1]}</span></button>`).join('');
    H.$('#bVers2').innerHTML = VERS.map(([v, s, l]) => `<button type="button" data-v="${v}" title="${l}" class="${v === S.ver2 ? 'on' : ''}">${s}</button>`).join('');
    H.$('#bVerLabel').textContent = S.ver.toUpperCase();
    H.$('#bVers2').hidden = !S.cmp;
    H.$('#bCmp').classList.toggle('on', S.cmp);
    H.$('#bCmp').setAttribute('aria-pressed', String(S.cmp));
  }

  let versionChange = 0;
  async function setVersions() {
    const token = versionChange;
    const { ver, ver2, cmp } = S;
    const status = H.$('#bStatus');
    status.textContent = 'Carregando ' + ver.toUpperCase() + '…';
    try {
      const [first, second] = await Promise.all([load(ver), cmp ? load(ver2) : null]);
      if (token !== versionChange) return false;
      S.data = first;
      S.data2 = second;
      const editions = cmp ? [ver, ver2] : [ver];
      status.textContent = editions.join(' + ').toUpperCase() +
        (editions.every(v => savedVersions.has(v)) ? ' · disponível offline' : ' · nesta sessão');
      return true;
    } catch (error) {
      if (token !== versionChange) return false;
      status.textContent = 'Edição indisponível';
      H.$('#bVerses').innerHTML = `<div class="empty"><p>${H.esc(error.message)}</p><button type="button" id="bRetry">Tentar novamente</button></div>`;
      H.$('#bRetry').onclick = refreshAll;
      return false;
    }
  }
  async function refreshAll() {
    if (!(await setVersions())) return false;
    paintBooks(); paintChaps(); paintVerses();
    if (H.$('#pane-biblia').classList.contains('active')) buildRail();
    return true;
  }

  const isLive = () => S.sel.length && H.state.slide && H.state.slide.label === labelFor(S.sel[0], S.sel[1]);
  async function changeVersions(fn) {
    const live = isLive() && H.rail.meta().uid === H.live?.uid;
    const priorSlide = H.state.slide;
    fn(); ++versionChange; S.data = null; S.data2 = null;
    H.$('#bChaps').replaceChildren(); H.$('#bVerses').replaceChildren();
    paintVers();
    if (!await refreshAll()) return;
    if (live && priorSlide === H.state.slide && S.sel.length && H.$('#pane-biblia').classList.contains('active')) {
      H.rail.goRange(S.sel[0], S.sel[1]);
    }
  }

  // ----- Busca por palavra (lista completa) -----
  function findWordMatches(term, limit) {
    const words = H.norm(term).split(/\s+/).filter(Boolean);
    if (!words.length || !S.data) return [];
    const idx = getNormIndex(S.ver, S.data);
    const out = [];
    for (let i = 0; i < idx.length && out.length < limit; i++) {
      const item = idx[i];
      if (words.every((w) => item.n.includes(w))) out.push(item);
    }
    return out;
  }

  function closeSearch() { H.$('#bResults').hidden = true; H.$('#bBody').hidden = false; }
  function searchWords(term) {
    const out = findWordMatches(term, 200);
    const box = H.$('#bResults');
    box.innerHTML = `<div class="res-head"><div><b>${out.length}${out.length >= 200 ? '+' : ''} resultado(s)</b> <small>em ${S.ver.toUpperCase()} para “${H.esc(term)}”</small></div><button type="button" id="bClose">${H.ico('x')}Fechar busca</button></div>
      <div class="res-list">${out.map((r, i) => `<div class="res-row" data-r="${i}"><small>${BOOKS[r.bi][0]} ${r.ci + 1}:${r.vi + 1}</small><span>${highlightText(r.t, term)}</span></div>`).join('') || '<div class="empty"><p>Nada encontrado.</p></div>'}</div>`;
    box.hidden = false; H.$('#bBody').hidden = true;
    H.$('#bClose').onclick = closeSearch;
    box.onclick = (e) => {
      const row = e.target.closest('[data-r]'); if (!row) return;
      const r = out[+row.dataset.r];
      // Um clique prepara o versículo; quem projeta é o botão Projetar (ou Enter, depois de preparar).
      H.bible.goto({ bi: r.bi, ch: r.ci + 1, v1: r.vi + 1 }, 'arm');
    };
  }

  // Pesquisa rápida: três campos reais, navegação independente por teclado.
  function openQuickModal(initial = '', reference = null) {
    if (H.modal.isOpen()) return;
    const previousFocus = document.activeElement;
    const box = H.modal.open(`
      <div class="kq-head"><button type="button" id="kqCancel">Esc para cancelar</button></div>
      <div class="kq-fields" aria-label="Pesquisa rápida bíblica">
        <div class="kq-row"><label class="kq-label" for="bqmIn">Livro</label><input id="bqmIn" aria-label="Livro" autocomplete="off" spellcheck="false" aria-describedby="kqOptions"><div id="kqOptions" class="kq-options" role="group" aria-label="Livros encontrados" hidden></div></div>
        <div class="kq-row"><label class="kq-label" for="kqChapter">Capítulo</label><input id="kqChapter" aria-label="Capítulo" inputmode="numeric" autocomplete="off" disabled></div>
        <div class="kq-row"><label class="kq-label" for="kqVerse">Versículo</label><input id="kqVerse" aria-label="Versículo" inputmode="numeric" autocomplete="off" disabled></div>
      </div>
      <div id="kqPreview" hidden aria-live="polite"></div><div class="kq-hint" id="kqHint" role="status" aria-live="polite"></div>
    `);
    box.classList.add('kq-box');
    box.setAttribute('role','dialog');
    box.setAttribute('aria-label','Pesquisa rápida bíblica');
    const fields = [H.$('#bqmIn', box), H.$('#kqChapter', box), H.$('#kqVerse', box)];
    const hint = H.$('#kqHint', box);
    const options = H.$('#kqOptions', box);
    let bi = null, ch = null, matches = [], cursor = -1, query = '', busy = false;
    let ready = !!S.data;
    const alive = () => box.isConnected && H.modal.isOpen() && H.$('#bqmIn') === fields[0];
    const say = (s = '', error = false) => { hint.textContent = s; hint.classList.toggle('kq-error', error); };
    const focus = (i) => { fields[i].focus(); fields[i].select(); };
    let prepared = '';
    function resetPreview() { prepared = ''; H.$('#kqPreview',box).hidden = true; }
    const resetAfter = (i) => {
      resetPreview();
      if (i === 0) { bi = null; fields[1].value = ''; fields[1].disabled = true; }
      if (i <= 1) { ch = null; fields[2].value = ''; fields[2].disabled = true; }
    };
    // Prefixo de nome ou abreviação. Livros numerados exigem o número inicial
    // (ex.: 1 Samuel), para que S/SA não sejam confundidos com Samuel.
    const bookMatches = (s) => {
      const k = keyOf(s);
      if (!k) return BOOKS.map((_, i) => i);
      if (/^jó$/i.test(s.trim())) return [17];
      const found = ALIAS.map((a,i) => ({a,i}))
        .filter(({a}) => a.some(x => x.startsWith(k)));
      // Abreviação exata vem primeiro, mas só avançamos se não houver concorrentes.
      found.sort((x,y) => Number(y.a.slice(1).includes(k)) - Number(x.a.slice(1).includes(k)));
      return found.map(x => x.i);
    };
    function renderOptions() {
      options.replaceChildren();
      options.hidden = !query.trim() || bi !== null;
      if (options.hidden) return;
      if (!matches.length) { options.textContent = 'Nenhum livro encontrado'; return; }
      matches.forEach((index, position) => {
        const button = document.createElement('button');
        button.type = 'button';
        button.tabIndex = -1;
        button.textContent = `${BOOKS[index][0]} (${BOOKS[index][2]})`;
        // Destaca o livro que Enter ou ↓ vão escolher.
        button.setAttribute('aria-pressed', String(position === (cursor >= 0 ? cursor : 0)));
        button.addEventListener('mousedown', e => e.preventDefault());
        button.addEventListener('click', () => { cursor = position; chooseBook(); });
        options.appendChild(button);
      });
    }
    function refreshBooks(auto = false) {
      query = fields[0].value; matches = bookMatches(query); cursor = -1;
      renderOptions();
      // Um número sozinho ainda pode ser o começo de um livro numerado.
      if (auto && ready && /[\p{L}]/u.test(query) && matches.length === 1) chooseBook();
    }
    const chapterCount = () => S.data?.[bi]?.chapters?.length || 0;
    const verseCount = () => S.data?.[bi]?.chapters?.[ch-1]?.length || 0;
    const close = () => { H.modal.close(); if (previousFocus?.isConnected && !/^(INPUT|TEXTAREA|SELECT)$/.test(previousFocus.tagName)) previousFocus.focus({preventScroll:true}); };
    function chooseBook() {
      if (!ready) { say('Aguarde o carregamento da Bíblia.', true); return; }
      const candidate = cursor >= 0 ? matches[cursor] : fields[0].value.trim() ? matches[0] : undefined;
      if (candidate == null || !S.data?.[candidate]?.chapters?.length) { say('Digite ou selecione um livro válido.', true); return; }
      resetAfter(0); bi = candidate;
      fields[0].value = BOOKS[bi][0]; fields[1].disabled = false;
      renderOptions(); say(''); focus(1);
    }
    function chooseChapter() {
      const n = /^\d+$/.test(fields[1].value.trim()) ? Number(fields[1].value) : 0;
      if (n < 1 || n > chapterCount()) { say(`Escolha um capítulo de 1 a ${chapterCount()}.`, true); return; }
      resetAfter(1); ch = n; fields[1].value = String(n);
      fields[2].disabled = false; say(''); focus(2);
      // Nenhuma projeção aqui: o versículo precisa ser escolhido explicitamente.
    }
    async function chooseVerse(project) {
      const m = /^(\d+)(?:\s*[-–]\s*(\d+))?$/.exec(fields[2].value.trim());
      const a = m ? Number(m[1]) : 0, b = m && m[2] ? Number(m[2]) : a;
      if (a < 1 || b < a || b > verseCount()) { say(`Escolha um versículo de 1 a ${verseCount()}.`, true); return; }
      const key = [bi,ch,a,b].join('/');
      if (project && prepared !== key) {
        prepared = key;
        const preview = H.$('#kqPreview',box);
        const versions = [[S.ver,S.data], ...(S.cmp && S.data2 ? [[S.ver2,S.data2]] : [])];
        preview.textContent = versions.map(([version,data]) => BOOKS[bi][0] + ' ' + ch + ':' + a +
          (b > a ? '-' + b : '') + ' · ' + version.toUpperCase() + '\n' +
          (data[bi]?.chapters[ch-1]?.slice(a-1,b).join(' ') || '')).join('\n');
        preview.hidden = false;
        say('Enter para projetar · Esc para cancelar.'); return;
      }
      if (busy) return; busy = true;
      close(); await H.bible.goto({bi, ch, v1:a, v2:b}, project);
    }
    // Como no Holyrics: as setas alternam entre Livro, Capítulo e Versículo.
    // ↑/← voltam um campo mantendo o que já foi digitado; ↓/→ confirmam o campo
    // atual (como o Enter) e avançam. Nenhuma seta altera os números.
    function goField(i, d) {
      if (d < 0) { if (i > 0) focus(i - 1); return; }
      if (i >= 2) return;
      if (!fields[i + 1].disabled) focus(i + 1);
      else if (i === 0) chooseBook(); else chooseChapter();
    }
    fields.forEach((field,i) => {
      field.addEventListener('input', (e) => {
        resetAfter(i); say('');
        if (i === 0) { if (!e.isComposing) refreshBooks(true); }
        else field.value = field.value.replace(i === 1 ? /[^0-9]/g : /[^0-9\-–\s]/g, '');
      });
      if (i === 0) field.addEventListener('compositionend', () => refreshBooks(true));
      field.addEventListener('keydown', (e) => {
        if(e.isComposing) return;
        // Não deixar o teclado do modal disparar os atalhos de projeção.
        e.stopPropagation();
        if (i > 0 && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey && !(i === 1 ? /[0-9]/ : /[0-9\-– ]/).test(e.key)) { e.preventDefault(); return; }
        if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(e.key)) {
          e.preventDefault();
          goField(i, e.key === 'ArrowUp' || e.key === 'ArrowLeft' ? -1 : 1);
          return;
        }
        if(e.key==='Escape') { e.preventDefault(); close(); return; }
        if(e.key==='Enter'||e.key==='Tab') {
          e.preventDefault();
          if(e.key==='Tab' && e.shiftKey && i>0) { focus(i-1); return; }
          if(e.repeat) return;
          if(i===0) chooseBook(); else if(i===1) chooseChapter(); else if(e.key==='Enter') chooseVerse(!e.shiftKey);
          return;
        }
        if(e.key==='Backspace' && !field.value && i>0) { e.preventDefault(); focus(i-1); }
      });
    });
    H.$('#kqCancel',box).onclick = close;
    fields[0].value = initial; fields[0].focus(); fields[0].setSelectionRange(initial.length,initial.length); refreshBooks(!reference);
    if (reference) {
      bi = reference.bi; ch = reference.ch;
      fields[1].disabled = fields[2].disabled = false;
      fields[1].value = ch;
      fields[2].value = reference.v1 + (reference.v2 ? '-' + reference.v2 : '');
      renderOptions(); focus(2); chooseVerse(true);
    }
    if (!ready) {
      say('Carregando Bíblia…');
      setVersions().then(ok => { if(!alive()) return; ready = ok; say(ok?'':'Não foi possível carregar a Bíblia. Feche e tente novamente.',!ok); if (ok && document.activeElement === fields[0] && cursor < 0) refreshBooks(true); });
    }
  }

  // API pública da Bíblia
  // Repertório: consulta sem alterar seleção, versão ativa ou saída ao vivo.
  async function departmentReference(query, version) {
    const ref = typeof query === 'string' ? H.parseRef(query) : query;
    if (!ref || !ref.hasCh || !ref.v1) throw new Error('Informe livro, capítulo e versículo. Ex.: João 3:16-18.');
    if (typeof query === 'string' && /(?:^|[\s:.,-])0+(?=$|[\s:.,-])/.test(query)) throw new Error('Capítulo e versículo começam em 1.');
    if (!VERS.some(v => v[0] === version)) throw new Error('Versão bíblica inválida.');
    const data = await load(version);
    const chapter = data[ref.bi]?.chapters?.[ref.ch - 1];
    const end = ref.v2 ?? ref.v1;
    if (!chapter || ref.v1 < 1 || end < ref.v1 || end > chapter.length) throw new Error('Capítulo ou intervalo de versículos inexistente nessa versão.');
    const base = `${BOOKS[ref.bi][0]} ${ref.ch}:`;
    const title = base + ref.v1 + (end > ref.v1 ? '-' + end : '');
    const slides = chapter.slice(ref.v1 - 1, end).map((text, i) => {
      const label = base + (ref.v1 + i);
      return {label, rail: String(ref.v1 + i), blocks: [{text, ref: label + ' – ' + version.toUpperCase()}]};
    });
    return {type:'bible', title, sub: version.toUpperCase(), slides, sourceId: version.toUpperCase() + ':' + title};
  }

  H.bible = {
    departmentReference,
    prepare: load,
    async importEdition(v, raw) {
      if (!VERS.some(([key]) => key === v)) throw new Error('Edição inválida.');
      const data = H.catalog.bible(raw);
      // A importação explícita tem precedência sobre um download já iniciado.
      await pendingLoads.get(v)?.catch(() => {});
      await H.idb.set('bible_' + v, data);
      cache[v] = data;
      savedVersions.add(v);
      delete normIndex[v]; delete wordIndex[v];
      if (v === S.ver || (S.cmp && v === S.ver2)) { ++versionChange; await refreshAll(); }
    },
    departmentSelection() {
      if (!S.sel.length) throw new Error('Selecione um versículo ou intervalo antes de adicionar.');
      const a = S.sel[0], b = S.sel[1];
      const title = labelFor(a,b);
      const sub = S.ver.toUpperCase() + (S.cmp && S.data2 ? ' + ' + S.ver2.toUpperCase() : '');
      const slides = Array.from({length:b-a+1}, (_,i) => ({...slideFor(a+i,a+i), rail:String(a+i+1)}));
      return {type:'bible',title,sub,slides,sourceId:sub+':'+title};
    },
    async goto(ref, project) {
      closeSearch();
      if (!(await setVersions())) return;
      const chapter = S.data[ref.bi]?.chapters[(ref.ch ?? 1) - 1];
      if (!chapter || (ref.v1 != null && (ref.v1 < 1 || ref.v1 > chapter.length ||
          (ref.v2 != null && (ref.v2 < ref.v1 || ref.v2 > chapter.length))))) {
        H.toast('A referência está fora dos limites desta edição.'); return;
      }
      S.bi = ref.bi; S.touched = true;
      S.ci = Math.max(0, Math.min(S.data[S.bi].chapters.length - 1, (ref.ch || 1) - 1));
      const n = verses().length;
      if (ref.v1 && n > 0) {
        const a = Math.max(0, Math.min(n, ref.v1) - 1);
        const b = Math.max(a, Math.min(n, ref.v2 || ref.v1) - 1);
        S.sel = [a, b];
      } else {
        S.sel = [];
      }
      paintAll();
      if (ref.v1 && project && S.sel.length) {
        // "arm" só prepara na coluna lateral: o próximo Projetar ou Próximo mostra a seleção.
        if (project === 'arm') H.rail.arm(S.sel[0], S.sel[1]);
        else if (S.sel[0] === S.sel[1]) H.rail.go(S.sel[0]);
        else H.rail.goRange(S.sel[0], S.sel[1]);
      }
    },
    bookName: (index) => BOOKS[index]?.[0] || '',
    // O que está aberto agora (1-based), para o assistente de voz resolver "o versículo oito".
    current() {
      if (!S.data || S.bi == null) return null;
      return { bi: S.bi, ch: S.ci + 1, v1: S.sel.length ? S.sel[0] + 1 : null, v2: S.sel.length && S.sel[1] > S.sel[0] ? S.sel[1] + 1 : null,
        version: S.ver, active: S.touched && H.rail.meta().id === 'bible' };
    },
    // Confere uma referência na edição ativa sem alterar seleção nem saída.
    async validate(ref, version = S.ver) {
      let data;
      try { data = await load(version); } catch (error) { return { ok: false, error: error.message }; }
      const chapter = data[ref.bi]?.chapters?.[ref.ch - 1];
      const label = `${BOOKS[ref.bi]?.[0] || '?'} ${ref.ch}` + (ref.v1 ? ':' + ref.v1 + (ref.v2 ? '–' + ref.v2 : '') : '');
      if (!chapter) return { ok: false, label, error: 'Capítulo inexistente' };
      if (ref.v1 == null) return { ok: true, label, count: chapter.length, version };
      const end = ref.v2 ?? ref.v1;
      if (ref.v1 < 1 || end < ref.v1 || end > chapter.length) return { ok: false, label, error: 'Versículo ou intervalo inexistente', count: chapter.length };
      return { ok: true, label, count: chapter.length, version, text: chapter.slice(ref.v1 - 1, end).join(' ') };
    },
    // Versículos do capítulo aberto e último versículo projetado, para acompanhar a leitura.
    reading() {
      if (!S.data || !S.sel.length || H.rail.meta().id !== 'bible' || H.live?.uid !== H.rail.meta().uid) return null;
      return { bi: S.bi, ci: S.ci, last: S.sel[1], verses: verses().slice(), version: S.ver };
    },
    // O capítulo aberto em cada edição já carregada, para descobrir qual delas o orador está lendo.
    editions() {
      if (!S.data || S.bi == null) return [];
      return VERS.filter(([key]) => cache[key]).map(([key]) => ({ version: key, verses: cache[key][S.bi]?.chapters[S.ci] || [] }));
    },
    // Carrega todas as edições em segundo plano: a troca durante a leitura não pode esperar download.
    preloadEditions() { VERS.forEach(([key]) => load(key).catch(() => {})); },
    // Troca a edição ativa mantendo o que está no telão; usada quando a leitura revela outra edição.
    useEdition(key) {
      if (key === S.ver || !VERS.some(([v]) => v === key)) return Promise.resolve();
      return changeVersions(() => { S.ver = key; if (S.ver2 === S.ver) S.ver2 = VERS.find((v) => v[0] !== S.ver)[0]; H.ls.set('bver', S.ver); });
    },
    // Em quantos versículos da edição ativa a frase (já normalizada) aparece, fora do capítulo aberto?
    countElsewhere(phrase) {
      if (!S.data) return 0;
      // Índice só de palavras (sem pontuação), montado na primeira consulta de cada edição.
      const words = wordIndex[S.ver] || (wordIndex[S.ver] = getNormIndex(S.ver, S.data)
        .map((item) => ({ bi: item.bi, ci: item.ci, w: ' ' + item.n.replace(/[^a-z0-9]+/g, ' ').trim() + ' ' })));
      const needle = ' ' + phrase + ' ';
      let found = 0;
      for (const item of words) if (!(item.bi === S.bi && item.ci === S.ci) && item.w.includes(needle)) found++;
      return found;
    },
    // Inclui a seleção atual no roteiro, sem enviar nada à saída.
    addToRoteiro() {
      if (!S.sel.length) { H.toast('Selecione um versículo antes de adicionar ao roteiro.'); return false; }
      if (H.rail.meta().id !== 'bible') buildRail();
      return H.rail.runAction('dep-add');
    },
    openQuick: openQuickModal,
    isQuickOpen() { return H.modal.isOpen() && !!H.$('#bqmIn'); },
    closeQuick() { if (H.$('#bqmIn')) H.modal.close(); },
  };

  H.bible.init = async function () {
    H.$('#bBooks').innerHTML = BOOKS.map((b, i) => `<button type="button" class="bk" data-i="${i}" style="--c:${cat(i).c}" title="${b[0]} · ${cat(i).n}" aria-pressed="false"><b>${b[2]}</b><small>${b[0]}</small></button>`).join('');
    paintVers(); paintBooks();

    // ----- Seletor de livro e capítulo (área temporária; nada muda até escolher um capítulo) -----
    const picker = H.$('#bPicker');
    let pk = null, back = null;
    function paintPicker() {
      const q = keyOf(H.$('#bPickQ').value);
      H.$$('#bBooks .bk').forEach((button) => {
        const i = +button.dataset.i;
        button.hidden = !!q && !ALIAS[i].some((name) => name.includes(q));
        button.classList.toggle('sel', i === pk.bi);
        button.setAttribute('aria-pressed', String(i === pk.bi));
      });
      H.$('#bPickBook').textContent = BOOKS[pk.bi][0];
      const n = S.data ? S.data[pk.bi].chapters.length : 0;
      H.$('#bPickChaps').innerHTML = Array.from({ length: n }, (_, i) => `<button type="button" class="chap ${pk.bi === S.bi && i === S.ci ? 'sel' : ''}" data-i="${i}">${i + 1}</button>`).join('');
    }
    function openPicker() {
      if (!S.data) { H.toast('Aguarde o carregamento da Bíblia.'); return; }
      back = { focus: document.activeElement, scroll: H.$('#bVerses').scrollTop };
      pk = { bi: S.bi };
      picker.hidden = false;
      H.$('#bTitle').setAttribute('aria-expanded', 'true');
      H.$('#bPickQ').value = '';
      paintPicker();
      H.$('#bPickQ').focus();
    }
    function closePicker(restore = true) {
      if (picker.hidden) return;
      picker.hidden = true;
      H.$('#bTitle').setAttribute('aria-expanded', 'false');
      if (restore && back) {
        H.$('#bVerses').scrollTop = back.scroll;
        if (back.focus && back.focus.isConnected) back.focus.focus({ preventScroll: true });
      }
      back = null;
    }
    H.bible.pickerOpen = () => !picker.hidden;
    H.bible.closePicker = closePicker;
    H.$('#bTitle').onclick = () => (picker.hidden ? openPicker() : closePicker());
    H.$('#bPickClose').onclick = () => closePicker();
    H.$('#bPickQ').oninput = paintPicker;
    H.$('#bPickQ').onkeydown = (e) => {
      if (e.key !== 'Enter') return;
      e.preventDefault();
      const first = H.$('#bBooks .bk:not([hidden])');
      if (first) first.click();
    };
    H.$('#bBooks').onclick = (e) => { const button = e.target.closest('.bk'); if (button) { pk.bi = +button.dataset.i; paintPicker(); } };
    H.$('#bPickChaps').onclick = (e) => {
      const button = e.target.closest('.chap'); if (!button) return;
      const i = +button.dataset.i;
      if (pk.bi === S.bi && i === S.ci) { closePicker(); return; }
      S.touched = true; S.bi = pk.bi; S.ci = i; S.sel = [];
      paintAll();
      closePicker(false);
      H.$('#bTitle').focus({ preventScroll: true });
    };

    // ----- Faixa de capítulos: anterior, próximo e salto direto -----
    H.$('#bChaps').onclick = (e) => {
      const button = e.target.closest('.chap'); if (!button) return;
      S.touched = true; S.ci = +button.dataset.i; S.sel = [];
      paintChaps(); paintVerses(); buildRail();
    };
    // Um só ponto de parada no Tab; as setas percorrem os capítulos (sem acionar o avanço de slides).
    H.$('#bChaps').onkeydown = (e) => {
      if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return;
      const buttons = H.$$('#bChaps .chap'), at = buttons.indexOf(document.activeElement);
      if (at < 0) return;
      e.preventDefault(); e.stopPropagation();
      const to = e.key === 'Home' ? 0 : e.key === 'End' ? buttons.length - 1 : Math.max(0, Math.min(buttons.length - 1, at + (e.key === 'ArrowRight' ? 1 : -1)));
      buttons.forEach((button, i) => { button.tabIndex = i === to ? 0 : -1; });
      buttons[to].focus();
    };
    function moveChapter(d) {
      if (!S.data) return;
      if (d > 0) { if (S.ci + 1 < S.data[S.bi].chapters.length) S.ci++; else if (S.bi + 1 < S.data.length) { S.bi++; S.ci = 0; } else return; }
      else if (S.ci > 0) S.ci--; else if (S.bi > 0) { S.bi--; S.ci = S.data[S.bi].chapters.length - 1; } else return;
      S.touched = true; S.sel = [];
      paintAll();
    }
    H.$('#bChapPrev').onclick = () => moveChapter(-1);
    H.$('#bChapNext').onclick = () => moveChapter(1);

    // ----- Lista de versículos: um clique prepara, o segundo na mesma seleção projeta -----
    H.$('#bVerses').onclick = (e) => {
      const b = e.target.closest('.num'); if (!b) return;
      const i = +b.dataset.i;
      S.touched = true;
      if (H.rail.meta().id !== 'bible') buildRail();
      if (e.shiftKey && S.sel.length) {
        S.sel = [Math.min(S.sel[0], i), Math.max(S.sel[0], i)];
        H.rail.arm(S.sel[0], S.sel[1]); markVerses();
      } else if (S.sel.length && i >= S.sel[0] && i <= S.sel[1]) {
        if (S.sel[0] === S.sel[1]) H.rail.go(i); else H.rail.goRange(S.sel[0], S.sel[1]);
      } else {
        S.sel = [i, i]; H.rail.arm(i); markVerses();
      }
    };
    H.$('#bVerses').onkeydown = (e) => {
      const rows = H.$$('#bVerses .num'), at = rows.indexOf(document.activeElement);
      if ((e.key === 'Enter' || e.key === ' ') && e.repeat) { e.preventDefault(); return; } // segurar a tecla não projeta
      if (at < 0 || !['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) return;
      e.preventDefault();
      const to = e.key === 'Home' ? 0 : e.key === 'End' ? rows.length - 1 : Math.max(0, Math.min(rows.length - 1, at + (e.key === 'ArrowDown' ? 1 : -1)));
      rows.forEach((row, i) => { row.tabIndex = i === to ? 0 : -1; });
      rows[to].focus();
    };
    H.$('#bVerBtn').onclick = () => {
      const menu = H.$('#bVers');
      menu.hidden = !menu.hidden;
      H.$('#bVerBtn').setAttribute('aria-expanded', String(!menu.hidden));
    };
    const closeVersionMenu = () => { H.$('#bVers').hidden = true; H.$('#bVerBtn').setAttribute('aria-expanded', 'false'); };
    H.$('#bVers').onclick = (e) => {
      const b = e.target.closest('[data-v]'); closeVersionMenu();
      if (b && b.dataset.v !== S.ver) changeVersions(() => { S.ver = b.dataset.v; if (S.ver2 === S.ver) S.ver2 = VERS.find((v) => v[0] !== S.ver)[0]; H.ls.set('bver', S.ver); });
    };
    document.addEventListener('click', (e) => { if (!e.target.closest('.verwrap')) closeVersionMenu(); });
    H.$('#bVers2').onclick = (e) => { const b = e.target.closest('[data-v]'); if (b && b.dataset.v !== S.ver2 && b.dataset.v !== S.ver) changeVersions(() => { S.ver2 = b.dataset.v; H.ls.set('bver2', S.ver2); }); };
    H.$('#bCmp').onclick = () => changeVersions(() => { S.cmp = !S.cmp; });
    H.$('#bAdd').onclick = () => H.bible.addToRoteiro();

    const quickBtn = H.$('#bQuickOpen');
    if (quickBtn) quickBtn.onclick = () => openQuickModal('');

    // ----- Campo único: referência ou palavra -----
    // Referência com versículo válida prepara sozinha (a lista e a prévia acompanham); Enter projeta,
    // uma vez só, e a repetição da tecla é ignorada. Texto livre busca por palavra.
    const field = H.$('#bRef'), hint = H.$('#bHint'), suggest = H.$('#bSuggest');
    let typing = 0, preparedKey = '', projectedAt = 0, projectedKey = '';
    const say = (text, bad = false) => { hint.textContent = text; hint.classList.toggle('bad', bad); };
    const refLabel = (ref) => `${BOOKS[ref.bi][0]} ${ref.ch}` + (ref.v1 ? ':' + ref.v1 + (ref.v2 ? '–' + ref.v2 : '') : '');
    function classify(value) {
      const t = value.trim();
      if (!t) return { kind: 'empty' };
      const ref = H.parseRef(t);
      if (!ref) return t.length >= 2 ? { kind: 'words', text: t } : { kind: 'empty' };
      if (!ref.hasCh) return { kind: 'book', ref, label: BOOKS[ref.bi][0] };
      if (!S.data) return { kind: 'wait' };
      const chapters = S.data[ref.bi]?.chapters || [];
      const label = refLabel(ref);
      if (ref.ch < 1 || ref.ch > chapters.length) return { kind: 'ref', ok: false, label, why: `${BOOKS[ref.bi][0]} tem ${chapters.length} capítulos.` };
      const count = chapters[ref.ch - 1].length;
      if (ref.v1 === null) return { kind: 'ref', ok: true, scope: 'chapter', ref, label, count };
      const end = ref.v2 ?? ref.v1;
      if (ref.v1 < 1 || end < ref.v1 || end > count) return { kind: 'ref', ok: false, label, why: `${BOOKS[ref.bi][0]} ${ref.ch} tem ${count} versículos.` };
      return { kind: 'ref', ok: true, scope: 'verse', ref, label, count, key: [ref.bi, ref.ch, ref.v1, ref.v2].join('/') };
    }
    const hide = () => { suggest.hidden = true; suggest.replaceChildren(); field.setAttribute('aria-expanded', 'false'); };
    function suggestBooks(value) {
      const t = value.trim();
      const found = t && !/\d/.test(t.replace(/^[1-3]\s*/, '')) ? matchBooks(t).slice(0, 5) : [];
      if (!found.length) { hide(); return; }
      suggest.replaceChildren(...found.map((i) => {
        const li = document.createElement('li'), button = document.createElement('button');
        button.type = 'button'; button.tabIndex = -1; button.textContent = `${BOOKS[i][0]} (${BOOKS[i][2]})`;
        button.onmousedown = (e) => e.preventDefault();
        button.onclick = () => { field.value = BOOKS[i][0] + ' '; field.focus(); update(); };
        li.append(button); return li;
      }));
      suggest.hidden = false; field.setAttribute('aria-expanded', 'true');
    }
    // O que está pendente na Bíblia é mesmo o que foi digitado? (um clique na lista pode ter mudado a seleção)
    const matches = (info) => info.key === preparedKey && H.rail.meta().id === 'bible' && S.bi === info.ref.bi && S.ci === info.ref.ch - 1
      && S.sel[0] === info.ref.v1 - 1 && S.sel[1] === (info.ref.v2 ?? info.ref.v1) - 1;
    async function prepare(info) {
      preparedKey = info.key;
      await H.bible.goto(info.ref, 'arm');
    }
    function update() {
      clearTimeout(typing);
      const info = classify(field.value);
      projectedKey = '';
      suggestBooks(field.value);
      if (info.kind === 'empty') { say(''); preparedKey = ''; return; }
      if (info.kind === 'wait') { say('Carregando a Bíblia…'); return; }
      if (info.kind === 'words') { say('Busca por palavra · Enter para buscar'); return; }
      if (info.kind === 'book') { say(`${info.label} · Enter abre o capítulo 1`); return; }
      if (!info.ok) { say(`Fora dos limites: ${info.why}`, true); return; }
      if (info.scope === 'chapter') { say(`${info.label} · ${info.count} versículos · Enter abre o capítulo`); return; }
      say(`Referência válida: ${info.label}`);
      if (matches(info)) return;
      typing = setTimeout(() => { if (classify(field.value).key === info.key) prepare(info).then(() => say(`Preparado: ${info.label} · Enter projeta`)); }, 280);
    }
    field.oninput = update;
    field.onkeydown = async (e) => {
      if (e.isComposing) return;
      if (e.key === 'Escape' && (field.value || !H.$('#bResults').hidden)) {
        e.preventDefault(); e.stopPropagation();
        field.value = ''; update(); closeSearch();
        return;
      }
      if (e.key !== 'Enter') return;
      e.preventDefault();
      if (e.repeat) return;
      clearTimeout(typing);
      const info = classify(field.value);
      if (info.kind === 'empty') return;
      if (info.kind === 'wait') { H.toast('Aguarde o carregamento da Bíblia.'); return; }
      if (info.kind === 'words') { if (await setVersions()) searchWords(info.text); return; }
      if (info.kind === 'book') { H.bible.goto(info.ref, false); say(`${info.label} aberto`); return; }
      if (!info.ok) { H.toast('A referência está fora dos limites desta edição.'); say(`Fora dos limites: ${info.why}`, true); return; }
      if (info.scope === 'chapter') { H.bible.goto(info.ref, false); say(`${info.label} aberto`); return; }
      if (!matches(info)) { await prepare(info); say(`Preparado: ${info.label} · Enter projeta`); return; }
      if (projectedKey === info.key && Date.now() - projectedAt < 1500) return; // sem disparo duplicado
      projectedKey = info.key; projectedAt = Date.now();
      if (H.commit()) say(`Projetado: ${info.label}`);
    };

    // Captura a primeira letra antes dos atalhos globais: inclusive A, B e W
    // devem iniciar a pesquisa rápida quando o operador está na aba Bíblia.
    if (!quickKeyCaptureInstalled) {
      document.addEventListener('keydown', (e) => {
        if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || H.modal.isOpen()) return;
        const target = e.target;
        const typing = target && (
          /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName) ||
          target.isContentEditable
        );
        if (typing) return;
        const pane = H.$('#pane-biblia');
        if (!pane || !pane.classList.contains('active')) return;
        if (e.key === 'F2' || (e.key.length === 1 && /^[a-zA-Z0-9À-ÿ]$/.test(e.key))) {
          e.preventDefault();
          e.stopImmediatePropagation();
          openQuickModal(e.key === 'F2' ? '' : e.key);
        }
      }, true);
      quickKeyCaptureInstalled = true;
    }

    await refreshAll();
  };
})();
