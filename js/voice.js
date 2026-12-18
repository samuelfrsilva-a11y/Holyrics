// Assistente de voz do operador: junta as frases ouvidas, valida o comando e o projeta sozinho. Captura
// (H.speech, H.voiceAudio), interpretação (H.nlu), memória (H.voiceLearn) e execução ficam separadas.
// Nada é gravado: a transcrição vive só na memória desta janela.
(function () {
  const H = (window.H = window.H || {});

  // Tempos em ms. São públicos para que os testes possam avançar o relógio sem esperar.
  // hold: quanto tempo uma fala duvidosa continua sendo analisada, à espera de mais informação, antes de ser descartada.
  const timing = { settle: 1600, chapterWait: 2000, incompleteWait: 7000, hold: 12000, holdStep: 1500, testMeter: 30000 };
  const MODES = { manual: 'Manual', smart: 'Inteligente' };
  const HISTORY = 8, DUPLICATE_MS = 8000, CONTEXT_MS = 20000, IMPLICIT_MS = 25000, CHAPTER_MEMORY_MS = 15000;

  const S = {
    mode: 'manual', listening: false, paused: false, error: null, speech: 'off', heard: '', note: '',
    history: [], readOptOut: false, readAlong: false, singAlong: false, reading: { state: 'idle', reason: '' },
    last: null, fixing: false, recent: [],
    open: !!H.ls.get('voicePanel', false), testing: false, deviceId: '', sameAsDefault: null, audio: H.voiceAudio.last,
  };
  let epoch = 0, invalidAt = 0, internal = 0;
  let parts = [], partsAt = 0, settleTimer = null, testTimer = null;
  let lastRun = { key: '', at: 0 };
  let unresolved = null; // última fala que parecia uma referência e não foi entendida: o que o operador fizer a seguir a ensina
  let chapterOnly = null; // livro e capítulo abertos pela voz sem versículo: o versículo pode vir na fala seguinte
  let unsubscribeSpeech = null, unsubscribeAudio = null, titleCache = { source: null, map: null };
  const seen = new Map();
  const now = () => performance.now();
  const el = {};

  const titles = () => {
    const source = H.harpa.all();
    if (titleCache.source !== source) titleCache = { source, map: H.nlu.titleIndex(source) };
    return titleCache.map;
  };
  const tokens = (text) => H.norm(text).split(/[^a-z0-9]+/).filter(Boolean);

  function note(text) { S.note = text; render(); }
  function remember(label, result) {
    S.history.unshift({ label, result });
    S.history.length = Math.min(S.history.length, HISTORY);
  }

  // ---------- Prioridade das ações manuais ----------
  // Qualquer ação do operador cancela o que estava pendente. Respostas atrasadas são descartadas.
  function invalidate() {
    epoch++; invalidAt = now();
    parts = []; partsAt = 0;
    if (settleTimer) { clearTimeout(settleTimer); settleTimer = null; }
    reader.reset();
    render();
  }
  // Ação do operador na tela: cancela o que estava pendente e, se logo antes uma fala não foi entendida,
  // aprende que ela significava o versículo que ele abriu.
  function manual() {
    if (internal || H.auto.internal) return;
    const pending = unresolved && now() - unresolved.at < IMPLICIT_MS ? unresolved : null;
    invalidate();
    if (!pending) return;
    const current = H.bible.current();
    if (current && current.active && current.v1 != null) {
      H.voiceLearn.learnPhrase(pending.text, { type: 'bible', ref: { bi: current.bi, ch: current.ch, v1: current.v1, v2: current.v2 ?? null } }, 1);
    }
    unresolved = null;
  }
  async function inside(work) {
    internal++;
    try { return await work(); } finally { internal--; }
  }

  // ---------- Contexto ----------
  function bibleContext() {
    const current = H.bible.current();
    return current && current.active ? current : null;
  }
  function hymnState() {
    const meta = H.rail.meta();
    if (meta.kind !== 'song' || !meta.slides.some((slide) => /^(Estrofe|Coro)/.test(slide.label || ''))) return null;
    return { meta, live: !!H.live && H.live.uid === meta.uid, index: meta.idx };
  }
  // Durante o canto, a letra não pode virar comando: texto muito parecido com o hino projetado é ignorado.
  function looksLikeLyrics(text) {
    const hymn = hymnState();
    if (!hymn || !hymn.live) return false;
    const heard = tokens(text);
    if (heard.length < 4) return false;
    const sung = new Set();
    for (let i = Math.max(0, hymn.index - 1); i <= Math.min(hymn.meta.slides.length - 1, hymn.index + 1); i++) {
      tokens(hymn.meta.slides[i].blocks[0].text).forEach((word) => sung.add(word));
    }
    return heard.filter((word) => sung.has(word)).length / heard.length >= 0.7;
  }

  // ---------- Planos: o que o comando faria, já validado ----------
  async function bibleRef(wanted, { certain, version }) {
    // Só livro e capítulo: começa pelo versículo 1.
    const ref = wanted.v1 == null ? { ...wanted, v1: 1, v2: null } : wanted;
    const check = await H.bible.validate(ref, version || undefined);
    if (!check.ok) { note(`Ignorado: ${check.label || 'referência'} não existe${check.error ? ' (' + check.error.toLowerCase() + ')' : ''}.`); return null; }
    return {
      label: check.label + (version ? ' – ' + version.toUpperCase() : ''),
      key: 'bible:' + [ref.bi, ref.ch, ref.v1, ref.v2].join('/') + (version ? '/' + version : ''), certain,
      chapterOnly: wanted.v1 == null ? { bi: wanted.bi, ch: wanted.ch } : null,
      async run(mode) {
        H.tab('biblia');
        if (version) await H.bible.useEdition(version);
        await H.bible.goto(ref, mode === 'project' ? true : mode === 'arm' ? 'arm' : false);
      },
    };
  }

  async function resolveIntent(intent) {
    switch (intent.type) {
      case 'bible': {
        const { ref } = intent;
        if (ref.v2 != null && ref.v1 != null && ref.v2 < ref.v1) { note(`Ignorado: intervalo invertido em ${H.bible.bookName(ref.bi)} ${ref.ch}:${ref.v1}–${ref.v2}.`); return null; }
        return bibleRef(ref, { certain: !intent.uncertain, version: intent.version });
      }
      case 'part': {
        const context = bibleContext();
        if (!context) { note('Sem referência aberta: diga o livro, o capítulo e o versículo.'); return null; }
        const ref = { bi: context.bi, ch: intent.ch ?? context.ch, v1: intent.v1 ?? null, v2: intent.v2 ?? null };
        if (ref.v2 != null && ref.v1 != null && ref.v2 < ref.v1) { note('Ignorado: intervalo de versículos invertido.'); return null; }
        return bibleRef(ref, { certain: intent.cue && !intent.uncertain, version: intent.version });
      }
      case 'step': {
        const context = bibleContext();
        if (!context || context.v1 == null) { note('Sem versículo aberto para avançar ou voltar.'); return null; }
        const verse = intent.dir < 0 ? context.v1 - 1 : (context.v2 || context.v1) + 1;
        if (verse < 1) { note('Já está no primeiro versículo.'); return null; }
        return bibleRef({ bi: context.bi, ch: context.ch, v1: verse, v2: null }, { certain: intent.cue, version: intent.version });
      }
      case 'edition': {
        if (intent.version === H.bible.current()?.version) { note(`A edição ${intent.version.toUpperCase()} já está ativa.`); return null; }
        return {
          label: `Edição ${intent.version.toUpperCase()}`, key: 'edition:' + intent.version, certain: intent.cue && !intent.uncertain,
          async run() { await H.bible.useEdition(intent.version); },
        };
      }
      case 'harpa': {
        const hymn = H.harpa.find(intent.number);
        if (!hymn) { note(`Ignorado: o hino ${intent.number} não existe no acervo.`); return null; }
        return {
          label: `Harpa Cristã ${hymn.numero} – ${hymn.titulo}`, key: 'harpa:' + hymn.numero, certain: !intent.uncertain,
          async run(mode) {
            H.tab('harpa');
            H.harpa.lib.select(hymn.numero, mode === 'project');
            if (mode === 'project' && S.singAlong) startFollow();
          },
        };
      }
      case 'stanza': return resolveStanza(intent);
      default: return null;
    }
  }

  function resolveStanza(intent) {
    const hymn = hymnState();
    if (!hymn) { note('Nenhum hino aberto para essa estrofe.'); return null; }
    const { slides } = hymn.meta, labels = slides.map((slide) => slide.label || '');
    let target = -1, name = '';
    if (intent.which === 'chorus') {
      target = labels.findIndex((label, i) => label === 'Coro' && i > hymn.index);
      if (target < 0) target = labels.indexOf('Coro');
      name = 'Coro';
    } else if (intent.which === 'last') {
      target = labels.map((label) => /^Estrofe/.test(label)).lastIndexOf(true); name = 'Última estrofe';
    } else if (intent.which === 'number') {
      target = labels.findIndex((label) => new RegExp(`^Estrofe ${intent.n} de`).test(label)); name = `Estrofe ${intent.n}`;
    } else if (intent.which === 'next' || intent.which === 'prev') {
      target = hymn.index + (intent.which === 'next' ? 1 : -1); name = intent.which === 'next' ? 'Próxima estrofe' : 'Estrofe anterior';
      if (target < 0 || target >= slides.length) target = -1;
    }
    if (target < 0) { note(intent.which === 'chorus' ? 'Este hino não tem coro: a saída foi mantida.' : 'Essa estrofe não existe neste hino.'); return null; }
    return {
      label: `${name} · ${hymn.meta.title}`, key: 'stanza:' + hymn.meta.uid + ':' + target, certain: hymn.live,
      async run(mode) {
        if (H.rail.meta().uid !== hymn.meta.uid) return;
        if (mode === 'project') H.rail.go(target); else H.rail.arm(target);
      },
    };
  }

  // ---------- Executar ----------
  async function execute(plan, mode, result) {
    const key = plan.key + ':' + mode;
    if (lastRun.key === key && now() - lastRun.at < DUPLICATE_MS) return;
    lastRun = { key, at: now() };
    await inside(() => plan.run(mode));
    chapterOnly = plan.chapterOnly ? { ...plan.chapterOnly, at: now(), epoch } : null;
    remember(plan.label, result || (mode === 'project' ? 'projetado' : 'preparado'));
    // Versículo no telão: a leitura passa a ser acompanhada, a menos que o operador tenha mandado parar.
    if (mode === 'project' && plan.key.startsWith('bible:') && S.listening && !S.paused && !S.readAlong && !S.readOptOut && H.bible.reading()) {
      S.readAlong = true; H.bible.preloadEditions(); reader.start();
    }
    S.note = mode === 'arm' ? 'A projeção está fechada: o item foi preparado. Use “Abrir projeção” e depois Projetar.' : '';
    render();
  }
  const dispatch = (plan) => execute(plan, H.outputOpen() ? 'project' : 'arm');

  // ---------- Frases ouvidas ----------
  function schedule(delay) {
    if (settleTimer) clearTimeout(settleTimer);
    const mine = epoch;
    settleTimer = setTimeout(() => { settleTimer = null; commit(mine); }, delay);
  }

  // O que a fala quer dizer: o interpretador primeiro; o que o operador já corrigiu antes só entra quando a leitura é
  // duvidosa, e nunca contra uma leitura segura.
  function understand(text) {
    const intent = H.nlu.parse(text, { titles: titles() });
    const sure = (intent.type === 'bible' || intent.type === 'harpa') && !intent.uncertain;
    if (sure || ['stanza', 'follow', 'edition'].includes(intent.type)) return intent;
    const before = S.recent.filter((r) => now() - r.at < CONTEXT_MS).map((r) => r.text);
    const learned = H.voiceLearn.match([text, ...(before.length ? [before[before.length - 1] + ' ' + text] : [])]);
    return learned || intent;
  }
  const rememberText = (text) => { S.recent.push({ text, at: now() }); S.recent = S.recent.slice(-3); };

  function giveUp(text, intent) {
    parts = []; partsAt = 0;
    if (intent.type === 'incomplete' || H.nlu.looksLikeReference(text)) {
      unresolved = { text, at: now() };
      S.last = { text, at: now() };
      S.note = `Possível referência não entendida: “${text.slice(-60)}”. Use Corrigir para ensinar.`;
    }
    render();
  }

  async function commit(mine) {
    if (mine !== epoch || !S.listening || S.paused || !parts.length) return;
    const text = parts.join(' ');
    let intent = understand(text);
    // "João, capítulo três" (projetado) e, segundos depois, só "dezesseis": completa o versículo que faltava.
    const memory = chapterOnly && chapterOnly.epoch === epoch && now() - chapterOnly.at < CHAPTER_MEMORY_MS ? chapterOnly : null;
    const follow = memory && (intent.type === 'none' || (intent.type === 'part' && !intent.cue)) ? H.nlu.bareVerse(text) : null;
    if (follow) intent = { type: 'bible', ref: { bi: memory.bi, ch: memory.ch, v1: follow.v1, v2: follow.v2, hasCh: true }, scope: 'verse', cue: false, uncertain: false };
    const waited = now() - partsAt;
    const onlyChapter = (intent.type === 'bible' && intent.scope === 'chapter') || (intent.type === 'part' && intent.v1 == null);
    if (intent.type === 'incomplete' && waited < timing.incompleteWait) { schedule(timing.incompleteWait - waited); return; }
    if (onlyChapter && waited < timing.chapterWait) { schedule(timing.chapterWait - waited); return; }
    if (intent.type === 'none' || intent.type === 'incomplete') { rememberText(text); giveUp(text, intent); return; }
    if (intent.type !== 'stanza' && intent.type !== 'follow' && looksLikeLyrics(text)) { parts = []; partsAt = 0; return; }
    if (intent.type === 'follow') { parts = []; partsAt = 0; applyFollow(intent); return; }
    const plan = await resolveIntent(intent);
    if (mine !== epoch) return;
    if (!plan) { parts = []; partsAt = 0; rememberText(text); return; }
    // Baixa confiança: nada muda no telão e a fala segue sendo analisada junto com o que vier depois.
    if (!plan.certain) {
      if (waited < timing.hold) { S.note = 'Aguardando mais informações para ter certeza…'; schedule(timing.holdStep); render(); return; }
      rememberText(text); giveUp(text, { type: 'incomplete' });
      return;
    }
    parts = []; partsAt = 0; unresolved = null;
    rememberText(text);
    S.last = { text, at: now() };
    await dispatch(plan);
  }

  function onSpeech(event) {
    if (event.type === 'state') { speechState(event); return; }
    if (!S.listening || S.paused) return;
    if (!seen.has(event.key)) { seen.set(event.key, now()); if (seen.size > 60) seen.delete(seen.keys().next().value); }
    S.heard = event.text.slice(-140);
    if (event.type === 'final') {
      const first = seen.get(event.key); seen.delete(event.key);
      reader.feed(event);
      if (first < invalidAt) { render(); return; } // a fala começou antes de uma ação manual: atrasada
      if (!parts.length) partsAt = now();
      parts.push(event.text);
      schedule(timing.settle);
    } else {
      reader.feed(event);
      if (parts.length) schedule(timing.settle);
    }
    renderHeard();
  }

  function speechState(event) {
    S.speech = event.state;
    if (event.state === 'error' && S.listening) { S.open = true; S.error = { code: event.code, message: event.message }; shutdown(); }
    else if (event.state === 'listening') S.error = null;
    render();
  }

  // ---------- Acompanhar leitura e canto (automático conforme o conteúdo identificado) ----------
  const reader = H.readAlong({
    snapshot: () => H.bible.reading(),
    countElsewhere: (phrase) => H.bible.countElsewhere(phrase),
    learn: (heard, verse, same) => H.voiceLearn.learn(heard, verse, 1, same),
    editions: () => H.bible.editions(),
    switchEdition: (version) => inside(() => H.bible.useEdition(version)),
    onEdition: (from, to) => { S.note = `Edição trocada de ${from.toUpperCase()} para ${to.toUpperCase()}: é a que está sendo lida.`; render(); },
    onChange: (state, reason) => { S.reading = { state, reason }; render(); },
    advance: (index) => { inside(async () => { H.rail.go(index); }); },
  });
  function applyFollow(intent) {
    if (intent.scope === 'reading') setReadAlong(intent.on);
    else setSingAlong(intent.on);
  }
  function setReadAlong(on) {
    S.readOptOut = !on;
    if (on && !S.listening) { note('Ligue a escuta antes de acompanhar a leitura.'); return false; }
    if (on && !H.bible.reading()) { note('Nenhuma leitura bíblica confirmada para acompanhar. Projete o versículo e peça de novo.'); return false; }
    S.readAlong = on;
    if (on) { H.bible.preloadEditions(); reader.start(); } else reader.stop();
    render(); return true;
  }
  // O canto só é desligado pelo painel se foi o painel que o ligou; o do cartão do automático segue.
  function startFollow() {
    const already = H.auto.voiceFollowing;
    const ok = H.auto.follow(true);
    if (ok && !already) S.ownFollow = true;
    return ok;
  }
  function setSingAlong(on) {
    if (on && !S.listening) { note('Ligue a escuta antes de acompanhar o canto.'); return false; }
    S.singAlong = on;
    if (on) {
      const hymn = hymnState();
      if (hymn && hymn.live && !startFollow()) note('O acompanhamento do canto não está disponível neste hino.');
    } else { H.auto.follow(false); S.ownFollow = false; }
    render(); return true;
  }

  // ---------- Correção pelo operador ----------
  function openFix() {
    if (!S.listening && !S.last) return;
    S.fixing = true; render();
    el.fixInput.value = '';
    el.fixInput.focus();
  }
  function closeFix() { S.fixing = false; render(); }
  // "Lúcas dose quatro" → Lucas 12:4: projeta a referência certa e guarda que essa fala significa isso.
  async function applyFix() {
    const typed = el.fixInput.value.trim();
    const intent = H.nlu.parse(typed, { titles: titles() });
    if (intent.type !== 'bible' && intent.type !== 'harpa') { note('Não entendi a correção. Escreva, por exemplo, Lucas 12:4 ou Harpa 15.'); return; }
    const plan = await resolveIntent({ ...intent, uncertain: false, cue: true });
    if (!plan) return;
    const heard = (S.last && S.last.text) || S.heard;
    invalidate();
    lastRun = { key: '', at: 0 };
    await execute(plan, H.outputOpen() ? 'project' : 'arm', 'corrigido');
    H.voiceLearn.learnPhrase(heard, intent, 2);
    unresolved = null;
    S.fixing = false;
    S.note = `Corrigido para ${plan.label}. A fala “${heard.slice(-50)}” será reconhecida assim da próxima vez.`;
    render();
  }

  // ---------- Ciclo de vida ----------
  function shutdown() {
    // Só encerra o acompanhamento do canto que o próprio painel ligou; o do cartão do automático segue.
    const ownFollow = S.ownFollow && H.auto.voiceFollowing;
    S.listening = false; S.paused = false; S.readAlong = false; S.singAlong = false; S.readOptOut = false; S.fixing = false; S.ownFollow = false;
    unresolved = null; chapterOnly = null; S.recent = [];
    invalidate();
    reader.stop();
    if (ownFollow) H.auto.follow(false);
    if (unsubscribeSpeech) { unsubscribeSpeech(); unsubscribeSpeech = null; }
    H.speech.release('voice');
    stopMeter();
    render();
  }

  async function start() {
    if (S.mode === 'manual') { note('Escolha o modo Inteligente antes de ligar.'); return; }
    if (S.listening) return;
    S.error = null; S.heard = ''; S.note = '';
    S.listening = true; S.paused = false; S.singAlong = true; // o canto é acompanhado assim que o hino for projetado
    invalidate();
    unsubscribeSpeech = H.speech.subscribe(onSpeech);
    S.speech = H.speech.active ? H.speech.status.state : 'off'; // o acompanhamento do canto pode já ter aberto a sessão
    H.speech.acquire('voice');
    if (S.listening) startMeter();
    render();
  }
  function stop() { if (S.listening) shutdown(); else { stopMeter(); render(); } }

  function pause() {
    if (!S.listening || S.paused) return;
    S.paused = true; invalidate();
    reader.stop();
    if (S.ownFollow && H.auto.voiceFollowing && !H.auto.paused) H.auto.toggle();
    H.speech.release('voice');
    stopMeter();
    render();
  }
  function resume() {
    if (!S.listening || !S.paused) return;
    S.paused = false; S.error = null;
    H.speech.acquire('voice');
    startMeter();
    if (S.readAlong) { H.bible.preloadEditions(); reader.start(); }
    if (S.ownFollow) H.auto.follow(true);
    render();
  }

  function setMode(mode) {
    if (!MODES[mode] || mode === S.mode) return;
    S.mode = mode;
    if (mode === 'manual') { shutdown(); S.error = null; S.note = 'Modo manual: o microfone está desligado.'; }
    else invalidate();
    render();
  }

  // ---------- Medidor de entrada ----------
  async function startMeter() {
    if (!H.voiceAudio.supported()) { render(); return; }
    if (!unsubscribeAudio) unsubscribeAudio = H.voiceAudio.subscribe(onAudio);
    await H.voiceAudio.start(S.deviceId);
    S.sameAsDefault = await H.voiceAudio.isDefault(S.deviceId);
    await refreshDevices();
    render();
  }
  function stopMeter() {
    if (testTimer) { clearTimeout(testTimer); testTimer = null; }
    S.testing = false;
    H.voiceAudio.stop();
    if (unsubscribeAudio) { unsubscribeAudio(); unsubscribeAudio = null; }
  }
  function onAudio(event) {
    if (event.type === 'devices') { fillDevices(event.list); return; }
    S.audio = H.voiceAudio.last;
    if (event.state === 'lost' && S.listening) {
      S.open = true; S.error = { code: 'disconnected', message: event.message };
      shutdown();
    }
    renderMeter();
  }
  function testInput() {
    if (S.mode === 'manual') return;
    if (S.testing) { stopMeter(); render(); return; }
    if (S.listening) return;
    S.testing = true;
    startMeter();
    testTimer = setTimeout(() => { testTimer = null; if (S.testing) { stopMeter(); render(); } }, timing.testMeter);
    render();
  }
  async function refreshDevices() { fillDevices(await H.voiceAudio.devices()); }
  function fillDevices(list) {
    if (!el.device) return;
    const options = [['', 'Entrada padrão do navegador']].concat(list.filter((d) => d.deviceId && d.deviceId !== 'default' && d.deviceId !== 'communications')
      .map((d, i) => [d.deviceId, d.label || `Entrada ${i + 1}`]));
    const key = JSON.stringify(options);
    if (el.device.dataset.key === key) return;
    el.device.dataset.key = key;
    el.device.replaceChildren(...options.map(([value, label]) => { const o = document.createElement('option'); o.value = value; o.textContent = label; return o; }));
    el.device.value = options.some(([value]) => value === S.deviceId) ? S.deviceId : '';
  }
  async function chooseDevice(id) {
    S.deviceId = id;
    S.sameAsDefault = await H.voiceAudio.isDefault(id);
    if (H.voiceAudio.running || S.listening || S.testing) await H.voiceAudio.start(id);
    render();
  }

  // ---------- Painel ----------
  const STATES = {
    off: ['Desligado', 'mic-off'], listening: ['Ouvindo', 'mic'], starting: ['Iniciando…', 'mic'],
    paused: ['Pausado', 'pause'], offline: ['Sem conexão', 'wifi-off'], blocked: ['Indisponível', 'mic-off'],
  };
  function stateKey() {
    if (S.error) return ['denied', 'unsupported', 'language'].includes(S.error.code) ? 'blocked' : 'offline';
    if (!S.listening) return 'off';
    if (S.paused) return 'paused';
    if (S.speech === 'retrying') return 'offline';
    return S.speech === 'listening' ? 'listening' : 'starting';
  }
  const READING = { silence: 'Pausado: sem fala há alguns segundos.', comment: 'Pausado: o que foi dito não corresponde ao texto.',
    parallel: 'Pausado: trecho parecido com outro texto da Bíblia.', 'not-live': 'Aguardando um versículo projetado.' };
  const set = (node, text) => { if (node && node.textContent !== text) node.textContent = text; };

  function render() {
    if (!el.panel) return;
    const key = stateKey(), [label, icon] = STATES[key];
    el.panel.dataset.state = key;
    el.state.dataset.state = key;
    set(el.stateText, label);
    const use = el.stateIcon.querySelector('use'); if (use) use.setAttribute('href', '#i-' + icon);
    set(el.stateDetail, S.error ? S.error.message : S.speech === 'retrying' && S.listening ? 'Reconectando o reconhecimento de voz…' : '');
    el.panel.hidden = !S.open;
    el.button.setAttribute('aria-expanded', String(S.open));
    el.button.dataset.state = key;
    el.button.title = `Assistente de voz — ${label}`;
    el.mode.value = S.mode;
    const manualMode = S.mode === 'manual';
    el.toggle.disabled = manualMode && !S.listening;
    el.toggle.textContent = S.listening ? 'Desligar escuta' : S.error && S.error.code === 'retries' ? 'Tentar novamente' : 'Ligar escuta';
    el.toggle.classList.toggle('primary', !S.listening);
    el.pause.disabled = !S.listening;
    el.pause.textContent = S.paused ? 'Continuar' : 'Pausar';
    set(el.readState, S.readAlong ? READING[S.reading.reason] || 'Acompanhando a leitura.' : '');
    el.notice.hidden = S.listening || manualMode;
    el.heardBox.hidden = !S.listening;
    el.fixOpen.hidden = !S.listening && !S.last;
    el.fix.hidden = !S.fixing;
    set(el.fixHeard, (S.last && S.last.text) || S.heard || '—');
    el.test.disabled = manualMode || S.listening;
    el.test.textContent = S.testing ? 'Parar teste' : 'Testar entrada';
    el.channel.disabled = true;
    el.device.disabled = !H.voiceAudio.supported();
    set(el.route, S.sameAsDefault === false
      ? 'O reconhecimento de voz continua usando a entrada padrão do navegador e do Windows. Esta escolha só alimenta o medidor: para ouvir a mesa, defina-a como entrada padrão.'
      : '');
    renderMeter(); renderHeard(); renderHistory();
    set(el.note, S.note);
  }

  function renderMeter() {
    if (!el.panel) return;
    const audio = S.audio || { state: 'idle', db: [] };
    el.meter.dataset.state = audio.state;
    const pct = (db) => Math.max(0, Math.min(100, ((db ?? -120) + 60) / 60 * 100));
    const l = audio.db[0], r = audio.stereo ? audio.db[1] : audio.db[0];
    el.barL.style.width = pct(l).toFixed(0) + '%';
    el.barR.style.width = pct(r).toFixed(0) + '%';
    el.barR.parentElement.hidden = !audio.stereo;
    el.meterTitle.textContent = audio.stereo ? 'Níveis esquerdo (L) e direito (R)' : 'Nível de entrada (mono)';
    const text = { idle: 'Medidor desligado', starting: 'Medindo…', ok: 'Sinal bom', low: 'Sinal baixo', silent: 'Silêncio', clip: 'Saturando', denied: 'Sem permissão', lost: 'Desconectada', error: 'Falha na entrada' }[audio.state] || '';
    set(el.level, (text || '') + (audio.message && ['silent', 'clip', 'denied', 'lost', 'error'].includes(audio.state) ? ': ' + audio.message.replace(/^(Silêncio|Saturando): /, '') : ''));
    el.level.dataset.state = audio.state;
  }
  function renderHeard() { if (el.heard) set(el.heard, S.heard || '—'); }
  function renderHistory() {
    const text = S.history.map((item) => `${item.label} (${item.result})`).join(' · ');
    set(el.historyText, text || 'Nenhuma identificação nesta sessão.');
    el.historyClear.hidden = !S.history.length;
  }

  function bind() {
    const get = (id) => document.getElementById(id);
    Object.assign(el, {
      panel: get('voicePanel'), button: get('btnVoice'), state: get('vState'), stateText: get('vStateText'), stateIcon: get('vStateIcon'), stateDetail: get('vStateDetail'),
      mode: get('vMode'), toggle: get('vToggle'), pause: get('vPause'), collapse: get('vCollapse'), notice: get('vNotice'), readState: get('vReadState'),
      device: get('vDevice'), channel: get('vChannel'), test: get('vTest'), meter: get('vMeter'), meterTitle: get('vMeterTitle'),
      barL: get('vBarL'), barR: get('vBarR'), level: get('vLevel'), route: get('vRoute'), heard: get('vHeard'), note: get('vNote'), heardBox: get('vHeardBox'),
      fixOpen: get('vFixOpen'), fix: get('vFix'), fixHeard: get('vFixHeard'), fixInput: get('vFixInput'), fixCancel: get('vFixCancel'),
      historyText: get('vHistory'), historyClear: get('vHistoryClear'),
    });
    el.button.onclick = () => { S.open = !S.open; H.ls.set('voicePanel', S.open); render(); };
    el.collapse.onclick = () => { S.open = false; H.ls.set('voicePanel', false); render(); el.button.focus(); };
    el.mode.onchange = () => setMode(el.mode.value);
    el.toggle.onclick = () => { if (S.listening) stop(); else start(); };
    el.pause.onclick = () => { if (S.paused) resume(); else pause(); };
    el.test.onclick = testInput;
    el.device.onchange = () => chooseDevice(el.device.value);
    el.historyClear.onclick = () => { S.history = []; render(); };
    el.fixOpen.onclick = openFix;
    el.fixCancel.onclick = closeFix;
    el.fix.onsubmit = (e) => { e.preventDefault(); applyFix(); };
    el.fix.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); closeFix(); } });
  }

  function mountSettings(box) {
    const level = () => Math.round((0.8 - H.auto.cfg.voiceSens) / 0.05) + 1;
    box.innerHTML = `<h3>Assistente de voz</h3>
      <p class="lead">O assistente ouve pelo reconhecimento de voz do navegador, só depois que você liga a escuta, e não grava áudio. Ele aprende com as correções do operador, para todas as vozes, guardando neste computador só o texto que foi ouvido e a referência certa. Em Chrome e Edge o áudio pode ser enviado a um serviço online.</p>
      <div class="fx"><label for="vSens">Sensibilidade do acompanhamento: <b id="vSensValue">${level()}</b> de 9</label>
      <input type="range" id="vSens" min="1" max="9" step="1" value="${level()}"></div>
      <small>Maior sensibilidade avança o hino com menos palavras reconhecidas; menor exige mais certeza. O padrão é 6.</small>
      <div class="row-actions"><button type="button" id="vSensReset">Restaurar padrão</button><button type="button" id="vLearnClear">Esquecer o que foi aprendido</button></div>`;
    const slider = box.querySelector('#vSens'), value = box.querySelector('#vSensValue');
    slider.oninput = () => { value.textContent = slider.value; H.auto.setSens(Math.round((0.8 - (Number(slider.value) - 1) * 0.05) * 100) / 100); };
    box.querySelector('#vSensReset').onclick = () => { H.auto.setSens(H.auto.DEFAULT_SENS); slider.value = level(); value.textContent = level(); };
    box.querySelector('#vLearnClear').onclick = () => { if (confirm('Apagar tudo o que o assistente aprendeu com as correções?')) { H.voiceLearn.clear(); H.toast('Aprendizado apagado.'); } };
  }

  // ---------- Início ----------
  H.voice = {
    timing, start, stop, pause, resume, setMode, mountSettings,
    snapshot: () => ({ mode: S.mode, listening: S.listening, paused: S.paused, state: stateKey(), error: S.error, heard: S.heard,
      history: S.history.map((item) => item.label), reading: S.reading.state }),
    init() {
      bind();
      fillDevices([]);
      H.on('slide', manual); H.on('clear', manual); H.on('cover', manual); H.on('rail', manual); H.on('autopause', manual);
      navigator.mediaDevices?.addEventListener?.('devicechange', () => { if (S.open) refreshDevices(); });
      if (!H.speech.supported()) set(el.stateDetail, 'Este navegador não reconhece voz. Use o Chrome ou o Edge para o modo de voz.');
      render();
    },
  };
})();
