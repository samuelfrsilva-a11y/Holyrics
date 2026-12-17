// Medidor da entrada de áudio (mesa USB ou microfone do notebook). Só mede: o sinal nunca é gravado
// nem ligado às caixas de som. O reconhecimento de voz do navegador usa a entrada padrão do sistema.
(function () {
  const H = (window.H = window.H || {});

  const TICK_MS = 100, SILENT_DB = -60, LOW_DB = -42, SILENT_AFTER = 3000, CLIP_PEAK = 0.999, CLIP_WINDOW = 10, CLIP_MIN = 6;
  const listeners = new Set();
  let stream = null, context = null, timer = null, analysers = [], buffers = [], deviceId = '';
  let clipFrames = [], quietSince = 0, running = false, token = 0;
  let last = { state: 'idle', db: [], peak: [], stereo: false, message: '' };

  const emit = (event) => { for (const fn of [...listeners]) { try { fn(event); } catch (error) { console.error('audio', error); } } };
  const db = (value) => (value > 0 ? 20 * Math.log10(value) : -120);

  function publish(patch) {
    last = { ...last, ...patch };
    emit({ type: 'level', ...last });
  }

  function measure() {
    if (!running) return;
    const now = performance.now();
    const rms = [], peak = [];
    analysers.forEach((node, i) => {
      node.getFloatTimeDomainData(buffers[i]);
      let sum = 0, top = 0;
      for (const sample of buffers[i]) { sum += sample * sample; top = Math.max(top, Math.abs(sample)); }
      rms.push(Math.sqrt(sum / buffers[i].length)); peak.push(top);
    });
    const loud = Math.max(...rms), top = Math.max(...peak);
    clipFrames.push(top >= CLIP_PEAK); if (clipFrames.length > CLIP_WINDOW) clipFrames.shift();
    if (db(loud) > SILENT_DB) quietSince = now; else if (!quietSince) quietSince = now;
    let state = 'ok', message = 'Sinal bom';
    // Só avisa quando o pico encosta no limite de forma sustentada (6 de 10 leituras, cerca de 0,6 s): um estalo isolado não conta.
    if (clipFrames.filter(Boolean).length >= CLIP_MIN) { state = 'clip'; message = 'Saturando: baixe o ganho do canal ou do volume USB.'; }
    else if (now - quietSince >= SILENT_AFTER) { state = 'silent'; message = 'Silêncio: nenhum sinal chegando. Confira o cabo, o canal e a entrada selecionada.'; }
    else if (db(loud) < LOW_DB) { state = 'low'; message = 'Sinal baixo.'; }
    publish({ state, message, db: rms.map(db), peak, stereo: analysers.length > 1 });
  }

  function teardown() {
    running = false;
    if (timer) { clearInterval(timer); timer = null; }
    if (stream) { stream.getTracks().forEach((track) => { track.onended = null; track.stop(); }); stream = null; }
    if (context) { context.close().catch(() => {}); context = null; }
    analysers = []; buffers = []; clipFrames = []; quietSince = 0;
  }

  async function devices() {
    try {
      const all = await navigator.mediaDevices.enumerateDevices();
      return all.filter((device) => device.kind === 'audioinput');
    } catch { return []; }
  }

  H.voiceAudio = {
    supported: () => !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && (window.AudioContext || window.webkitAudioContext)),
    // A API de reconhecimento do navegador não aceita uma faixa escolhida: só a entrada padrão.
    recognizerFollowsSelection: false,
    get last() { return last; },
    get running() { return running; },
    get deviceId() { return deviceId; },
    devices,
    // A entrada escolhida é a entrada padrão do navegador? (null quando o navegador não informa)
    async isDefault(id) {
      if (!id || id === 'default') return true;
      const list = await devices();
      const standard = list.find((device) => device.deviceId === 'default');
      const chosen = list.find((device) => device.deviceId === id);
      if (!standard || !chosen || !standard.groupId || !chosen.groupId) return null;
      return standard.groupId === chosen.groupId;
    },
    async start(id = '') {
      this.stop();
      if (!this.supported()) { publish({ state: 'error', message: 'Este navegador não permite medir a entrada de áudio.' }); return false; }
      const mine = ++token;
      deviceId = id;
      publish({ state: 'starting', message: 'Abrindo a entrada…', db: [], peak: [] });
      try {
        const audio = { echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: { ideal: 2 } };
        if (id && id !== 'default') audio.deviceId = { exact: id };
        const media = await navigator.mediaDevices.getUserMedia({ audio });
        if (mine !== token) { media.getTracks().forEach((track) => track.stop()); return false; }
        stream = media;
        const Context = window.AudioContext || window.webkitAudioContext;
        context = new Context();
        const source = context.createMediaStreamSource(media);
        const channels = media.getAudioTracks()[0]?.getSettings?.().channelCount || 1;
        // Os nós de análise não são ligados à saída: nada do que entra é reproduzido.
        if (channels >= 2) {
          const split = context.createChannelSplitter(2);
          source.connect(split);
          analysers = [0, 1].map((channel) => { const node = context.createAnalyser(); node.fftSize = 1024; split.connect(node, channel); return node; });
        } else {
          const node = context.createAnalyser(); node.fftSize = 1024; source.connect(node); analysers = [node];
        }
        buffers = analysers.map((node) => new Float32Array(node.fftSize));
        media.getAudioTracks().forEach((track) => { track.onended = () => { if (mine === token) this.lost(); }; });
        await context.resume().catch(() => {});
        running = true; quietSince = performance.now();
        timer = setInterval(measure, TICK_MS);
        publish({ state: 'starting', message: 'Medindo…', stereo: analysers.length > 1 });
        refreshLabels();
        return true;
      } catch (error) {
        if (mine !== token) return false;
        teardown();
        const denied = error && (error.name === 'NotAllowedError' || error.name === 'SecurityError');
        const missing = error && (error.name === 'NotFoundError' || error.name === 'OverconstrainedError');
        publish({
          state: denied ? 'denied' : 'error', db: [], peak: [],
          message: denied ? 'Permissão do microfone negada. Libere o microfone para este site.'
            : missing ? 'A entrada escolhida não está disponível. Confira o cabo USB e selecione outra.' : 'Não foi possível abrir a entrada de áudio.',
        });
        return false;
      }
    },
    stop() {
      token++;
      const wasRunning = running || !!stream;
      teardown();
      if (wasRunning || last.state !== 'idle') publish({ state: 'idle', message: '', db: [], peak: [] });
    },
    lost() {
      if (!running && !stream) return;
      teardown();
      publish({ state: 'lost', message: 'Entrada desconectada. Nada será ouvido até você escolher uma entrada e ligar de novo.', db: [], peak: [] });
    },
    subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn); },
  };

  // Entrada que sumiu (cabo USB solto) ou lista que mudou.
  async function refreshLabels() { emit({ type: 'devices', list: await devices() }); }
  if (navigator.mediaDevices && navigator.mediaDevices.addEventListener) {
    navigator.mediaDevices.addEventListener('devicechange', async () => {
      const list = await devices();
      emit({ type: 'devices', list });
      if (running && deviceId && deviceId !== 'default' && !list.some((device) => device.deviceId === deviceId)) H.voiceAudio.lost();
    });
  }
})();
