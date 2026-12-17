// Serviço único de reconhecimento de voz. Há no máximo uma sessão do navegador por vez, compartilhada
// pelo painel de voz e pelo acompanhamento de hinos. Nada é gravado: só o texto reconhecido circula.
(function () {
  const H = (window.H = window.H || {});
  const Recognition = () => window.SpeechRecognition || window.webkitSpeechRecognition;

  const MAX_RESTARTS = 6, RESTART_WINDOW = 60000, DUPLICATE_MS = 2500, HEALTHY_MS = 5000;
  const listeners = new Set(), owners = new Set();
  let rec = null, session = 0, want = false, retryTimer = null;
  let status = { state: 'off', code: '', message: '' };
  let restarts = [];
  let recentFinals = new Map();

  const emit = (event) => { for (const fn of [...listeners]) { try { fn(event); } catch (error) { console.error('speech', error); } } };
  function set(state, code = '', message = '') {
    status = { state, code, message };
    emit({ type: 'state', state, code, message });
  }

  function detach() {
    if (retryTimer) { clearTimeout(retryTimer); retryTimer = null; }
    const old = rec; rec = null; session++;
    if (old) { old.onstart = old.onresult = old.onerror = old.onend = null; try { old.abort(); } catch { /* já encerrada */ } }
  }
  // Parada que o operador não pediu: não reinicia sozinha.
  function halt(code, message) { want = false; detach(); set('error', code, message); }

  const MESSAGES = {
    unsupported: 'Este navegador não reconhece voz. Use o Chrome ou o Edge.',
    denied: 'Permissão do microfone negada. Libere o microfone para este site no ícone ao lado do endereço.',
    audio: 'Microfone não encontrado ou desconectado. Confira o cabo USB e a entrada padrão do Windows.',
    offline: 'O reconhecimento de voz precisa de internet e a conexão falhou.',
    retries: 'A escuta caiu várias vezes seguidas e foi interrompida. Toque em Tentar novamente.',
    language: 'O português do Brasil não está disponível no reconhecedor deste navegador.',
  };

  function begin() {
    const SR = Recognition();
    if (!SR) { halt('unsupported', MESSAGES.unsupported); return; }
    detach();
    want = true;
    const mine = ++session, finished = new Set();
    let startedAt = 0;
    const instance = new SR();
    instance.lang = 'pt-BR'; instance.continuous = true; instance.interimResults = true; instance.maxAlternatives = 1;
    const current = () => rec === instance && session === mine;
    instance.onstart = () => { if (current()) { startedAt = Date.now(); set('listening'); } };
    instance.onresult = (event) => {
      if (!current()) return;
      restarts = []; // houve fala: as reconexões anteriores deixam de contar
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const result = event.results[i], text = String(result[0]?.transcript || '').trim();
        if (!text) continue;
        const key = mine + ':' + i;
        if (result.isFinal) {
          if (finished.has(i)) continue;
          finished.add(i);
          const norm = H.norm(text), now = Date.now();
          for (const [seen, last] of recentFinals) if (now - last.at > DUPLICATE_MS) recentFinals.delete(seen);
          // O mesmo final reenviado por outra sessão (após uma reconexão) não é uma fala nova.
          // Na mesma sessão, cada índice é uma fala: repetir uma frase é um pedido legítimo.
          const earlier = recentFinals.get(norm);
          if (earlier && earlier.session !== mine) continue;
          recentFinals.set(norm, { at: now, session: mine });
          emit({ type: 'final', text, key });
        } else emit({ type: 'interim', text, key });
      }
    };
    instance.onerror = (event) => {
      if (!current()) return;
      const code = event && event.error;
      if (code === 'no-speech' || code === 'aborted') return; // onend decide se reinicia
      if (code === 'not-allowed' || code === 'service-not-allowed') halt('denied', MESSAGES.denied);
      else if (code === 'audio-capture') halt('audio', MESSAGES.audio);
      else if (code === 'language-not-supported') halt('language', MESSAGES.language);
      else if (code === 'network') set('retrying', 'offline', MESSAGES.offline);
      else set('retrying', code || 'error', 'Erro no reconhecimento de voz' + (code ? ': ' + code : '') + '.');
    };
    instance.onend = () => {
      if (!current() || !want) return;
      const now = Date.now();
      // O Chrome encerra a sessão sozinho após alguns segundos de silêncio: uma sessão que ouviu normalmente
      // prova que a conexão está boa, e só quedas rápidas e repetidas esgotam as tentativas.
      if (startedAt && now - startedAt >= HEALTHY_MS) restarts = [];
      restarts = restarts.filter((at) => now - at < RESTART_WINDOW);
      if (restarts.length >= MAX_RESTARTS) { halt(status.code === 'offline' ? 'offline' : 'retries', status.code === 'offline' ? MESSAGES.offline : MESSAGES.retries); return; }
      restarts.push(now);
      const wait = Math.min(250 * 2 ** (restarts.length - 1), 3000);
      if (status.state === 'listening') set('retrying', 'restart', 'Reconectando…');
      retryTimer = setTimeout(() => { retryTimer = null; if (want && current()) begin(); }, wait);
    };
    rec = instance;
    set('starting');
    try { instance.start(); } catch { halt('audio', 'Não foi possível iniciar o microfone.'); }
  }

  H.speech = {
    supported: () => !!Recognition(),
    get status() { return status; },
    get active() { return !!rec; },
    // Quem precisa do reconhecimento pede e devolve; a sessão existe enquanto houver quem peça.
    acquire(owner) {
      owners.add(owner);
      if (!rec && !retryTimer) { restarts = []; begin(); }
    },
    release(owner) {
      owners.delete(owner);
      if (!owners.size) { want = false; detach(); recentFinals = new Map(); restarts = []; set('off'); }
    },
    retry() { if (owners.size && !rec) { restarts = []; begin(); } },
    subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn); },
    owners: () => [...owners],
  };
})();
