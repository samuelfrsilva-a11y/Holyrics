// Assistente de voz do operador: junta as frases ouvidas, valida o comando e o envia pelos mesmos
// caminhos da interface manual. Captura (H.speech, H.voiceAudio), interpretação (H.nlu) e execução
// ficam separadas. Nada é gravado: a transcrição vive só na memória desta janela.
(function () {
  const H = (window.H = window.H || {});

  // Tempos em ms. São públicos para que os testes possam avançar o relógio sem esperar.
  const timing = { settle: 1600, chapterWait: 2000, incompleteWait: 7000, proposal: 45000, testMeter: 30000 };
  const MODES = { manual: 'Manual', smart: 'Inteligente', sermon: 'Pregação', harpa: 'Harpa Cristã' };
  const HISTORY = 8, DUPLICATE_MS = 8000;

  const S = {
    mode: 'manual', dest: 'confirm', listening: false, paused: false, error: null, speech: 'off', heard: '', note: '',
    proposal: null, history: [], training: null, readOptOut: false, readAlong: false, singAlong: false, reading: { state: 'idle', reason: '' },
    open: !!H.ls.get('voicePanel', false), testing: false, deviceId: '', sameAsDefault: null, audio: H.voiceAudio.last,
  };
  let epoch = 0, invalidAt = 0, internal = 0;
  let parts = [], partsAt = 0, settleTimer = null, proposalTimer = null, testTimer = null;
  let lastRun = { key: '', at: 0 };
  let chapterOnly = null; // livro e capítulo abertos pela voz sem versículo: o versículo pode vir na fala seguinte
  const CHAPTER_MEMORY_MS = 15000;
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
    if (proposalTimer) { clearTimeout(proposalTimer); proposalTimer = null; }
    S.proposal = null;
    reader.reset();
    render();
  }
  const manual = () => { if (!internal && !H.auto.internal) invalidate(); };
  async function inside(work) {
    internal++;
    try { return await work(); } finally { internal--; }
  }

  // ---------- Contexto ----------
  function bibleContext() {
    const pending = S.proposal && S.proposal.plan.context;
    if (pending) return pending;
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
  async function bibleRef(wanted, { certain, why, version }) {
    // Só livro e capítulo: começa pelo versículo 1.
    const ref = wanted.v1 == null ? { ...wanted, v1: 1, v2: null } : wanted;
    chapterOnly = wanted.v1 == null ? { bi: wanted.bi, ch: wanted.ch, at: now(), epoch } : null;
    const check = await H.bible.validate(ref, version || undefined);
    if (!check.ok) { note(`Ignorado: ${check.label || 'referência'} não existe${check.error ? ' (' + check.error.toLowerCase() + ')' : ''}.`); return null; }
    const plan = {
      label: check.label + (version ? ' – ' + version.toUpperCase() : ''), detail: check.text,
      key: 'bible:' + [ref.bi, ref.ch, ref.v1, ref.v2].join('/') + (version ? '/' + version : ''), certain, why,
      context: { bi: ref.bi, ch: ref.ch, v1: ref.v1, v2: ref.v2 },
      async run(mode) {
        H.tab('biblia');
        if (version) await H.bible.useEdition(version);
        await H.bible.goto(ref, mode === 'project' ? true : mode === 'arm' ? 'arm' : false);
      },
      // Antes de confirmar, confere de novo: a edição pode ter mudado.
      async refresh() { const again = await H.bible.validate(ref, version || undefined); return again.ok ? plan : null; },
    };
    return plan;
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
        return bibleRef(ref, { certain: intent.cue && !intent.uncertain, why: intent.cue ? '' : 'sem-comando', version: intent.version });
      }
      case 'step': {
        const context = bibleContext();
        if (!context || context.v1 == null) { note('Sem versículo aberto para avançar ou voltar.'); return null; }
        const verse = intent.dir < 0 ? context.v1 - 1 : (context.v2 || context.v1) + 1;
        if (verse < 1) { note('Já está no primeiro versículo.'); return null; }
        return bibleRef({ bi: context.bi, ch: context.ch, v1: verse, v2: null }, { certain: intent.cue, why: intent.cue ? '' : 'sem-comando', version: intent.version });
      }
      case 'edition': {
        if (intent.version === H.bible.current()?.version) { note(`A edição ${intent.version.toUpperCase()} já está ativa.`); return null; }
        return {
          label: `Edição ${intent.version.toUpperCase()}`, detail: 'Troca a edição da Bíblia mantendo o versículo no telão.',
          key: 'edition:' + intent.version, certain: intent.cue && !intent.uncertain, why: intent.cue ? '' : 'sem-comando',
          async run() { await H.bible.useEdition(intent.version); },
        };
      }
      case 'harpa': {
        const hymn = H.harpa.find(intent.number);
        if (!hymn) { note(`Ignorado: o hino ${intent.number} não existe no acervo.`); return null; }
        const first = String(hymn.estrofes?.[0] || hymn.coro || '');
        return {
          label: `Harpa Cristã ${hymn.numero} – ${hymn.titulo}`, detail: first.split('\n').slice(0, 2).join(' / '),
          key: 'harpa:' + hymn.numero, certain: intent.via === 'number' && !intent.uncertain, why: intent.via === 'title' ? 'titulo' : '',
          async run(mode) {
            H.tab('harpa');
            H.harpa.lib.select(hymn.numero, mode === 'project');
            if (mode === 'project' && S.singAlong) H.auto.follow(true);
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
      label: `${name} · ${hymn.meta.title}`, detail: slides[target].blocks[0].text.split('\n').slice(0, 2).join(' / '),
      key: 'stanza:' + hymn.meta.uid + ':' + target, certain: hymn.live, why: hymn.live ? '' : 'hino-preparado',
      async run(mode) {
        if (H.rail.meta().uid !== hymn.meta.uid) return;
        if (mode === 'project') H.rail.go(target); else H.rail.arm(target);
      },
    };
  }

  // ---------- Executar ----------
  async function execute(plan, mode) {
    const key = plan.key + ':' + mode;
    if (lastRun.key === key && now() - lastRun.at < DUPLICATE_MS) return;
    lastRun = { key, at: now() };
    await inside(() => plan.run(mode));
    const closed = mode === 'arm';
    remember(plan.label, mode === 'project' ? 'projetado' : 'preparado');
    // Versículo no telão: a leitura passa a ser acompanhada, a menos que o operador tenha desligado.
    if (mode === 'project' && plan.key.startsWith('bible:') && S.listening && !S.paused && S.mode !== 'harpa' && !S.readAlong && !S.readOptOut && H.bible.reading()) {
      S.readAlong = true; H.bible.preloadEditions(); reader.start();
    }
    S.note = closed ? 'A projeção está fechada: o item foi preparado. Use “Abrir projeção” e depois Projetar.' : '';
    render();
  }

  async function dispatch(plan) {
    const auto = S.dest === 'auto';
    if (auto && plan.certain && H.state.screen === 'normal') { await execute(plan, H.outputOpen() ? 'project' : 'arm'); return; }
    propose(plan, auto ? (H.state.screen !== 'normal' ? 'cobertura' : plan.why || 'duvida') : '');
  }

  function propose(plan, why) {
    if (S.proposal && S.proposal.plan.key === plan.key) return;
    S.proposal = { plan, why, epoch };
    S.open = true; // uma proposta ou um erro nunca ficam escondidos no painel recolhido
    if (proposalTimer) clearTimeout(proposalTimer);
    const mine = epoch;
    proposalTimer = setTimeout(() => { proposalTimer = null; if (mine === epoch && S.proposal) { S.proposal = null; S.note = 'A proposta expirou sem confirmação; a saída não foi alterada.'; render(); } }, timing.proposal);
    S.note = why === 'cobertura' ? 'Há uma tela de espera ativa (preta, branca ou parede): confirme para projetar.' : '';
    render();
    focusProposal();
  }
  function focusProposal() {
    const active = document.activeElement;
    if (H.modal.isOpen() || (active && /^(INPUT|TEXTAREA|SELECT)$/.test(active.tagName))) return;
    if (el.proposal && !el.proposal.hidden) el.proposal.focus({ preventScroll: true });
  }

  async function confirm() {
    const pending = S.proposal;
    if (!pending || pending.epoch !== epoch) return;
    const mine = epoch;
    if (proposalTimer) { clearTimeout(proposalTimer); proposalTimer = null; }
    S.proposal = null; render();
    const plan = pending.plan.refresh ? await pending.plan.refresh() : pending.plan;
    if (mine !== epoch) return;
    if (!plan) { note('A referência não existe mais na edição ativa. Nada foi alterado.'); return; }
    await execute(plan, H.outputOpen() ? 'project' : 'arm');
  }
  function cancel() {
    if (!S.proposal) return;
    remember(S.proposal.plan.label, 'cancelado');
    invalidate();
    note('Proposta cancelada. A saída continua como estava.');
  }

  // ---------- Frases ouvidas ----------
  function schedule(delay) {
    if (settleTimer) clearTimeout(settleTimer);
    const mine = epoch;
    settleTimer = setTimeout(() => { settleTimer = null; commit(mine); }, delay);
  }
  function filterByMode(intent) {
    const sermon = S.mode === 'sermon', harpa = S.mode === 'harpa';
    if (intent.type === 'stanza' && sermon) return { type: 'none', reason: 'mode' };
    if ((intent.type === 'part' || intent.type === 'step') && harpa) return { type: 'none', reason: 'mode' };
    if (intent.type === 'follow') {
      if ((intent.scope === 'reading' && harpa) || (intent.scope === 'singing' && sermon)) return { type: 'none', reason: 'mode' };
    }
    return intent;
  }

  async function commit(mine) {
    if (mine !== epoch || !S.listening || S.paused || !parts.length) return;
    const text = parts.join(' ');
    let intent = filterByMode(H.nlu.parse(text, { titles: titles(), bible: S.mode !== 'harpa', harpa: S.mode !== 'sermon' }));
    // "João, capítulo três" (projetado) e, segundos depois, só "dezesseis": completa o versículo que faltava.
    const memory = chapterOnly && chapterOnly.epoch === epoch && now() - chapterOnly.at < CHAPTER_MEMORY_MS ? chapterOnly : null;
    const follow = memory && S.mode !== 'harpa' && intent.type === 'none' ? H.nlu.bareVerse(text) : null;
    if (follow) intent = { type: 'bible', ref: { bi: memory.bi, ch: memory.ch, v1: follow.v1, v2: follow.v2, hasCh: true }, scope: 'verse', cue: false, uncertain: true };
    const waited = now() - partsAt;
    const onlyChapter = (intent.type === 'bible' && intent.scope === 'chapter') || (intent.type === 'part' && intent.v1 == null);
    if (intent.type === 'incomplete' && waited < timing.incompleteWait) { schedule(timing.incompleteWait - waited); return; }
    if (onlyChapter && waited < timing.chapterWait) { schedule(timing.chapterWait - waited); return; }
    parts = []; partsAt = 0;
    if (intent.type === 'none' || intent.type === 'incomplete') return;
    if (intent.type !== 'stanza' && intent.type !== 'follow' && looksLikeLyrics(text)) return;
    if (intent.type === 'follow') { applyFollow(intent); return; }
    const plan = await resolveIntent(intent);
    if (mine !== epoch || !plan) return;
    await dispatch(plan);
  }

  function onSpeech(event) {
    if (event.type === 'state') { speechState(event); return; }
    if (!S.listening || S.paused) return;
    if (!seen.has(event.key)) { seen.set(event.key, now()); if (seen.size > 60) seen.delete(seen.keys().next().value); }
    S.heard = event.text.slice(-140);
    if (S.training) { trainFeed(event); return; }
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

  // ---------- Acompanhar leitura e canto ----------
  const reader = H.readAlong({
    snapshot: () => H.bible.reading(),
    countElsewhere: (phrase) => H.bible.countElsewhere(phrase),
    learn: (heard, verse, same) => H.voiceProfile.learn(heard, verse, 1, same),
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
  function setSingAlong(on) {
    if (on && !S.listening) { note('Ligue a escuta antes de acompanhar o canto.'); return false; }
    S.singAlong = on;
    if (on) {
      const hymn = hymnState();
      if (hymn && hymn.live) { if (!H.auto.follow(true)) note('O acompanhamento do canto não está disponível neste hino.'); }
      else note('O canto será acompanhado assim que o hino for projetado.');
    } else H.auto.follow(false);
    render(); return true;
  }

  // ---------- Perfis de voz ----------
  const profileWords = H.voiceProfile.words;
  function newProfile() {
    const box = H.modal.open(`<h3>Novo perfil de voz</h3>
      <p>O perfil guarda apenas pares de palavras (o que o reconhecedor entendeu e a palavra certa do texto). Nenhum áudio é gravado e nada sai deste computador.</p>
      <div class="fx"><label for="pfName">Nome de quem lê</label><input id="pfName" maxlength="40" autocomplete="off"></div>
      <label class="ck"><input type="checkbox" id="pfOk"> A pessoa autorizou o uso da voz para melhorar o reconhecimento.</label>
      <div class="row-actions"><button type="button" id="pfCreate" class="primary" disabled>Criar perfil</button><button type="button" id="pfCancel">Cancelar</button></div>`);
    const name = box.querySelector('#pfName'), ok = box.querySelector('#pfOk'), create = box.querySelector('#pfCreate');
    const sync = () => { create.disabled = !(name.value.trim() && ok.checked); };
    name.oninput = sync; ok.onchange = sync;
    box.querySelector('#pfCancel').onclick = () => H.modal.close();
    create.onclick = () => { H.voiceProfile.create(name.value); H.modal.close(); S.note = 'Perfil criado. Ligue a escuta e use Treinar para ensinar a voz.'; render(); };
    name.focus();
  }
  function deleteProfile() {
    const profile = H.voiceProfile.active;
    if (!profile) return;
    const box = H.modal.open(`<h3>Apagar o perfil de ${profile.name.replace(/[<>&]/g, '')}?</h3>
      <p>As correções aprendidas para esta voz serão apagadas e não podem ser recuperadas.</p>
      <div class="row-actions"><button type="button" id="pfDel" class="primary">Apagar</button><button type="button" id="pfKeep">Manter</button></div>`);
    box.querySelector('#pfKeep').onclick = () => H.modal.close();
    box.querySelector('#pfDel').onclick = () => { H.voiceProfile.remove(profile.id); H.modal.close(); S.training = null; S.note = 'Perfil apagado.'; render(); };
  }
  async function startTraining() {
    if (!H.voiceProfile.active) { note('Escolha ou crie um perfil antes de treinar.'); return; }
    if (!S.listening || S.paused) { note('Ligue a escuta para treinar a voz.'); return; }
    // Salmo 23 é curto e conhecido; o texto vem da edição ativa, que é a que será lida.
    const check = await H.bible.validate({ bi: 18, ch: 23, v1: 1, v2: 6 });
    if (!check.ok || !check.text) { note('Não foi possível carregar o texto de treino na edição ativa.'); return; }
    invalidate();
    S.training = { text: check.text, words: profileWords(check.text), heard: [], interim: '' };
    render();
  }
  function trainFeed(event) {
    if (event.type === 'final') { S.training.heard.push(...profileWords(event.text)); S.training.interim = ''; }
    else S.training.interim = event.text;
    renderTraining();
  }
  function finishTraining() {
    const t = S.training;
    S.training = null;
    if (!t) return;
    const learned = H.voiceProfile.learn(t.heard, t.words, 2, H.readAlong.near);
    S.note = learned ? `Treino concluído: ${learned} ${learned === 1 ? 'palavra aprendida' : 'palavras aprendidas'}.` : 'Treino concluído: o reconhecedor já entende esta voz bem, nada a corrigir.';
    render();
  }
  function renderProfile() {
    const list = H.voiceProfile.list(), active = H.voiceProfile.active;
    const key = JSON.stringify(list.map((p) => [p.id, p.name]));
    if (el.profile.dataset.key !== key) {
      el.profile.dataset.key = key;
      el.profile.replaceChildren(...[['', 'Voz padrão']].concat(list.map((p) => [p.id, p.name])).map(([value, label]) => { const o = document.createElement('option'); o.value = value; o.textContent = label; return o; }));
    }
    el.profile.value = active ? active.id : '';
    el.train.disabled = !active || !S.listening || S.paused || !!S.training;
    el.profDel.disabled = !active;
    const pairs = active ? (list.find((p) => p.id === active.id) || {}).pairs : 0;
    set(el.profNote, active ? `${pairs} ${pairs === 1 ? 'correção aprendida' : 'correções aprendidas'} nesta voz. Nenhum áudio é gravado.` : 'O perfil guarda só palavras que o reconhecedor costuma errar com esta voz. Nenhum áudio é gravado.');
    el.training.hidden = !S.training;
    renderTraining();
  }
  function renderTraining() {
    if (!S.training || !el.training) return;
    set(el.trainText, S.training.text);
    set(el.trainHeard, S.training.interim || S.training.heard.slice(-12).join(' '));
  }

  // ---------- Ciclo de vida ----------
  function shutdown() {
    // Só encerra o acompanhamento do canto que o próprio painel ligou; o do cartão do automático segue.
    const ownFollow = S.singAlong && H.auto.voiceFollowing;
    S.listening = false; S.paused = false; S.dest = 'confirm'; S.readAlong = false; S.singAlong = false; S.training = null; S.readOptOut = false;
    invalidate();
    reader.stop();
    if (ownFollow) H.auto.follow(false);
    if (unsubscribeSpeech) { unsubscribeSpeech(); unsubscribeSpeech = null; }
    H.speech.release('voice');
    stopMeter();
    render();
  }

  async function start() {
    if (S.mode === 'manual') { note('Escolha um modo de escuta antes de ligar.'); return; }
    if (S.listening) return;
    S.error = null; S.heard = ''; S.note = '';
    S.listening = true; S.paused = false; S.dest = 'confirm';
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
    S.paused = true; S.training = null; invalidate();
    reader.stop();
    if (S.singAlong && H.auto.voiceFollowing && !H.auto.paused) H.auto.toggle();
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
    if (S.singAlong) H.auto.follow(true);
    render();
  }

  function setMode(mode) {
    if (!MODES[mode] || mode === S.mode) return;
    S.mode = mode;
    if (mode === 'manual') { shutdown(); S.error = null; S.note = 'Modo manual: o microfone está desligado.'; }
    else {
      invalidate();
      if (mode === 'sermon' && S.singAlong) setSingAlong(false);
      if (mode === 'harpa' && S.readAlong) setReadAlong(false);
    }
    render();
  }
  function setDest(dest) {
    if (dest === 'auto' && !S.listening) return;
    S.dest = dest === 'auto' ? 'auto' : 'confirm';
    invalidate();
    S.note = dest === 'auto' ? 'Projeção automática: só comandos completos e válidos vão direto ao telão.' : '';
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
    off: ['Desligado', 'mic-off'], listening: ['Ouvindo', 'mic'], starting: ['Iniciando…', 'mic'], await: ['Aguardando confirmação', 'clock'],
    paused: ['Pausado', 'pause'], offline: ['Sem conexão', 'wifi-off'], blocked: ['Indisponível', 'mic-off'],
  };
  function stateKey() {
    if (S.error) return ['denied', 'unsupported', 'language'].includes(S.error.code) ? 'blocked' : 'offline';
    if (!S.listening) return 'off';
    if (S.paused) return 'paused';
    if (S.speech === 'retrying') return 'offline';
    if (S.proposal) return 'await';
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
    el.destButtons.forEach((b) => {
      b.setAttribute('aria-pressed', String(b.dataset.d === S.dest));
      b.disabled = b.dataset.d === 'auto' && !S.listening;
    });
    el.readLabel.hidden = S.mode === 'harpa' || manualMode; el.singLabel.hidden = S.mode === 'sermon' || manualMode;
    el.read.checked = S.readAlong; el.sing.checked = S.singAlong;
    el.read.disabled = !S.listening; el.sing.disabled = !S.listening;
    set(el.readState, S.readAlong ? READING[S.reading.reason] || 'Acompanhando a leitura.' : '');
    el.notice.hidden = S.listening || manualMode;
    el.heardBox.hidden = !S.listening;
    el.test.disabled = manualMode || S.listening;
    el.test.textContent = S.testing ? 'Parar teste' : 'Testar entrada';
    el.channel.disabled = true;
    el.device.disabled = !H.voiceAudio.supported();
    set(el.route, S.sameAsDefault === false
      ? 'O reconhecimento de voz continua usando a entrada padrão do navegador e do Windows. Esta escolha só alimenta o medidor: para ouvir a mesa, defina-a como entrada padrão.'
      : '');
    renderMeter(); renderHeard(); renderProposal(); renderHistory(); renderProfile();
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
  function renderProposal() {
    const p = S.proposal;
    el.proposal.hidden = !p;
    if (!p) return;
    set(el.proposalLabel, p.plan.label);
    set(el.proposalDetail, p.plan.detail || '');
    const why = { duvida: 'Pedido sem certeza total: confira antes de projetar.', 'sem-comando': 'Sem palavra de comando (“agora”, “vamos”…): confira antes.',
      titulo: 'Hino identificado só pelo título: confira antes.', cobertura: 'Há uma tela de espera ativa: confira antes.', 'hino-preparado': 'O hino ainda não está no telão: confira antes.' }[p.why] || '';
    set(el.proposalWhy, why);
    el.proposalWhy.hidden = !why;
    el.confirm.textContent = 'Projetar';
  }
  function renderHistory() {
    const text = S.history.map((item) => `${item.label} (${item.result})`).join(' · ');
    set(el.historyText, text || 'Nenhum comando nesta sessão.');
    el.historyClear.hidden = !S.history.length;
  }

  function bind() {
    const get = (id) => document.getElementById(id);
    Object.assign(el, {
      panel: get('voicePanel'), button: get('btnVoice'), state: get('vState'), stateText: get('vStateText'), stateIcon: get('vStateIcon'), stateDetail: get('vStateDetail'),
      mode: get('vMode'), toggle: get('vToggle'), pause: get('vPause'), collapse: get('vCollapse'), notice: get('vNotice'),
      read: get('vRead'), sing: get('vSing'), readLabel: get('vReadLabel'), singLabel: get('vSingLabel'), readState: get('vReadState'),
      device: get('vDevice'), channel: get('vChannel'), test: get('vTest'), meter: get('vMeter'), meterTitle: get('vMeterTitle'),
      barL: get('vBarL'), barR: get('vBarR'), level: get('vLevel'), route: get('vRoute'), heard: get('vHeard'), note: get('vNote'),
      heardBox: get('vHeardBox'), proposal: get('vProposal'), proposalLabel: get('vProposalLabel'), proposalDetail: get('vProposalDetail'), proposalWhy: get('vProposalWhy'),
      profile: get('vProfile'), profNew: get('vProfNew'), train: get('vTrain'), profDel: get('vProfDel'), profNote: get('vProfNote'),
      training: get('vTraining'), trainText: get('vTrainText'), trainHeard: get('vTrainHeard'), trainDone: get('vTrainDone'), trainCancel: get('vTrainCancel'),
      confirm: get('vConfirm'), cancel: get('vCancel'), historyText: get('vHistory'), historyClear: get('vHistoryClear'),
    });
    el.destButtons = [...el.panel.querySelectorAll('#vDest button')];
    el.button.onclick = () => { S.open = !S.open; H.ls.set('voicePanel', S.open); render(); };
    el.collapse.onclick = () => { S.open = false; H.ls.set('voicePanel', false); render(); el.button.focus(); };
    el.mode.onchange = () => setMode(el.mode.value);
    el.toggle.onclick = () => { if (S.listening) stop(); else start(); };
    el.pause.onclick = () => { if (S.paused) resume(); else pause(); };
    el.destButtons.forEach((b) => { b.onclick = () => setDest(b.dataset.d); });
    el.read.onchange = () => { if (!setReadAlong(el.read.checked)) el.read.checked = false; };
    el.sing.onchange = () => { if (!setSingAlong(el.sing.checked)) el.sing.checked = false; };
    el.test.onclick = testInput;
    el.profile.onchange = () => { H.voiceProfile.select(el.profile.value); S.training = null; render(); };
    el.profNew.onclick = newProfile;
    el.profDel.onclick = deleteProfile;
    el.train.onclick = startTraining;
    el.trainDone.onclick = finishTraining;
    el.trainCancel.onclick = () => { S.training = null; render(); };
    el.device.onchange = () => chooseDevice(el.device.value);
    el.confirm.onclick = confirm;
    el.cancel.onclick = cancel;
    el.historyClear.onclick = () => { S.history = []; render(); };
    // Enter e Esc só agem com a proposta em foco; o Esc de sempre (voltar ao papel de parede) fica intacto.
    el.proposal.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && e.target === el.proposal) { e.preventDefault(); confirm(); }
      else if (e.key === 'Escape') { e.preventDefault(); cancel(); }
    });
  }

  function mountSettings(box) {
    const level = () => Math.round((0.8 - H.auto.cfg.voiceSens) / 0.05) + 1;
    box.innerHTML = `<h3>Assistente de voz</h3>
      <p class="lead">O assistente ouve pelo reconhecimento de voz do navegador, só depois que você liga a escuta, e não grava áudio nem guarda o que foi dito. Só os perfis de voz, se você criar algum, guardam neste computador pares de palavras que o reconhecedor errou. Em Chrome e Edge o áudio pode ser enviado a um serviço online.</p>
      <div class="fx"><label for="vSens">Sensibilidade do acompanhamento: <b id="vSensValue">${level()}</b> de 9</label>
      <input type="range" id="vSens" min="1" max="9" step="1" value="${level()}"></div>
      <small>Maior sensibilidade avança o hino com menos palavras reconhecidas; menor exige mais certeza. O padrão é 6.</small>
      <div class="row-actions"><button type="button" id="vSensReset">Restaurar padrão</button></div>`;
    const slider = box.querySelector('#vSens'), value = box.querySelector('#vSensValue');
    slider.oninput = () => { value.textContent = slider.value; H.auto.setSens(Math.round((0.8 - (Number(slider.value) - 1) * 0.05) * 100) / 100); };
    box.querySelector('#vSensReset').onclick = () => { H.auto.setSens(H.auto.DEFAULT_SENS); slider.value = level(); value.textContent = level(); };
  }

  // ---------- Início ----------
  H.voice = {
    timing, start, stop, pause, resume, setMode, setDest, confirm, cancel, mountSettings,
    snapshot: () => ({ mode: S.mode, dest: S.dest, listening: S.listening, paused: S.paused, state: stateKey(), error: S.error, heard: S.heard,
      proposal: S.proposal && S.proposal.plan.label, history: S.history.map((item) => item.label), reading: S.reading.state }),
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
