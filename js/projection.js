// O painel é a autoridade da saída. Só a janela que ele abriu recebe os slides.
(() => {
  'use strict';
  const H = window.H;
  const hooks = new Map();
  H.on = (event, handler) => {
    if (!hooks.has(event)) hooks.set(event, new Set());
    hooks.get(event).add(handler);
    return () => hooks.get(event).delete(handler);
  };
  H.emit = (event, ...args) => {
    for (const handler of hooks.get(event) || []) {
      try { handler(...args); } catch (error) { console.error(event, error); }
    }
  };

  const fx = H.ls.get('wpfx', {});
  H.state = {
    screen: 'normal', slide: null, idle: null, wallpaper: H.WALLS[0],
    dim: fx.dim ?? 35, blur: fx.blur ?? 0,
    style: { ...H.DEFAULT_STYLE, ...H.ls.get('style', {}) }
  };
  const token = () => globalThis.crypto?.randomUUID?.() || Math.random().toString(36).slice(2);
  let session = token();
  try {
    session = sessionStorage.getItem('kasper.output') || session;
    sessionStorage.setItem('kasper.output', session);
  } catch { /* A sessão continua na memória. */ }
  if (H.desktop) session = H.desktop.session;
  const target = location.protocol === 'file:' ? '*' : location.origin;
  const preview = H.$('#preview');
  const previewButton = H.$('#togglePreview');
  // A prévia mostra o que o próximo "Projetar" enviaria (seleção pendente e fundo em preparação).
  // Ela nunca altera o estado ao vivo: só o renderizador compartilhado recebe uma cópia derivada.
  let stagedWall = null;
  const liveName = () => H.state.screen === 'black' ? 'tela preta' : H.state.screen === 'white' ? 'tela branca'
    : H.state.slide ? H.state.slide.label : 'papel de parede';
  H.refreshPreview = () => {
    const slide = H.rail?.staged?.() || null;
    const differs = !!slide || !!stagedWall;
    const view = differs ? { ...H.state, slide: slide || H.state.slide, screen: slide ? 'normal' : H.state.screen, wallpaper: stagedWall || H.state.wallpaper } : H.state;
    if (!preview.hidden) H.renderStage(preview, view);
    const tag = H.$('#onAir');
    if (tag) { tag.hidden = !differs || preview.hidden; tag.textContent = 'No telão · ' + liveName(); }
  };
  H.preview = {
    get wall() { return stagedWall; },
    setWall(wall) { stagedWall = wall && wall.id !== H.state.wallpaper?.id ? wall : null; H.refreshPreview(); },
  };
  H.on('preview', () => H.refreshPreview());
  function showPreview(visible) {
    preview.hidden = !visible;
    previewButton.setAttribute('aria-expanded', String(visible));
    previewButton.textContent = visible ? 'Ocultar prévia' : 'Mostrar prévia';
    H.$('#previewOff').hidden = visible;
    if (visible) H.refreshPreview();
    else { for (const video of preview.querySelectorAll('video')) video.pause(); }
  }
  showPreview(H.ls.get('showPreview', true));
  H.$('#expandPreview').onclick = () => {
    if (preview.hidden) showPreview(true);
    (preview.requestFullscreen || (() => Promise.reject()))
      .call(preview).catch(() => H.toast('Não foi possível ampliar a prévia neste navegador.'));
  };
  previewButton.onclick = () => {
    showPreview(preview.hidden);
    if (!preview.hidden) for (const video of preview.querySelectorAll('video[src]')) video.play().catch(() => {});
    H.ls.set('showPreview', !preview.hidden);
  };
  let ready = false;
  let sentDeck;
  let nativeOutput = false, lastContact = 0;
  let waitingForState = true;
  // Tela cheia da saída no projetor, como no Holyrics: sem levar o mouse até a segunda tela.
  let outputFullscreen = false;
  let autoFullscreen = true;
  let screenDetails = null;
  H.projWin = null;
  H.live = null;
  // A saída está aberta e respondendo? O assistente de voz só projeta nesse caso.
  H.outputOpen = () => ready && (nativeOutput || (!!H.projWin && !H.projWin.closed));

  // Quatro estados reais: janela fechada, em espera, ao vivo e tela coberta.
  let linked = false;
  function paintStatus() {
    const pill = H.$('#projStatus'), { screen: cover, slide } = H.state;
    pill.dataset.mode = !linked ? 'closed' : cover !== 'normal' ? 'cover' : slide ? 'live' : 'idle';
    H.$('#outputMode').textContent = !linked ? '' : cover !== 'normal' ? ' · coberta' : slide ? ' · ao vivo' : ' · em espera';
  }
  function status(label, connected = false) {
    const pill = H.$('#projStatus');
    linked = connected;
    pill.classList.toggle('on', connected);
    pill.title = connected && !outputFullscreen && screen.isExtended
      ? label + '. Clique em qualquer lugar do painel para a projeção ocupar o projetor.' : label;
    pill.querySelector('span').textContent = label;
    H.$('#btnProj .btn-label').textContent = connected ? 'Ver projeção' : 'Abrir projeção';
    paintStatus();
  }

  // ---------- Segunda tela ----------
  // Com a permissão "gerenciar janelas" (Window Management API), a saída abre direto no projetor.
  let askedScreens = false;
  async function loadScreens(ask) {
    if (screenDetails) return screenDetails;
    if (!window.getScreenDetails || !screen.isExtended) return null;
    try {
      const { state } = await navigator.permissions.query({ name: 'window-management' });
      // O navegador pergunta uma única vez por abertura do painel, mesmo se o aviso for fechado.
      if (state !== 'granted' && !(ask && state === 'prompt' && !askedScreens)) return null;
      askedScreens = true;
      screenDetails = await window.getScreenDetails();
    } catch { return null; }
    return screenDetails;
  }
  // Tela do projetor: outra tela que não a do painel, de preferência externa.
  function outputScreen() {
    if (!screenDetails) return null;
    const others = screenDetails.screens.filter(s => s !== screenDetails.currentScreen);
    return others.find(s => !s.isInternal) || others.find(s => !s.isPrimary) || others[0] || null;
  }
  function outputBounds(target) {
    return `left=${target.availLeft},top=${target.availTop},width=${target.availWidth},height=${target.availHeight}`;
  }
  // A saída está em outra tela quando o centro da janela fica fora da tela do painel.
  function outputOnOtherScreen() {
    const output = H.projWin;
    if (nativeOutput || !output || output.closed || screen.isExtended === false) return false;
    try {
      const own = screenDetails?.currentScreen;
      const left = own ? own.left : (screen.availLeft ?? 0), top = own ? own.top : (screen.availTop ?? 0);
      const width = own ? own.width : screen.width, height = own ? own.height : screen.height;
      const x = output.screenX + output.outerWidth / 2, y = output.screenY + output.outerHeight / 2;
      return x < left || x >= left + width || y < top || y >= top + height;
    } catch { return false; }
  }
  function placeOutput() {
    const target = outputScreen(), output = H.projWin;
    if (!target || !output || output.closed) return false;
    try {
      output.moveTo(target.availLeft, target.availTop);
      output.resizeTo(target.availWidth, target.availHeight);
      return true;
    } catch { return false; }
  }
  // Espera o sistema concluir a mudança de tela antes de pedir a tela cheia.
  async function settled() {
    for (let i = 0; i < 12; i++) {
      if (outputOnOtherScreen()) return true;
      await new Promise(resolve => setTimeout(resolve, 100));
    }
    return false;
  }
  // Nunca cobre a tela do painel. Com um clique recente no painel, o Chrome e o Edge transferem
  // a permissão de tela cheia para a janela de projeção (Capability Delegation). Sem clique,
  // o pedido só funciona quando o navegador libera a tela cheia automática para o site.
  function askFullscreen() {
    const output = H.projWin;
    if (!ready || outputFullscreen || !outputOnOtherScreen()) return false;
    const message = { app: 'ad-kasper', session, type: 'fullscreen' };
    if (navigator.userActivation?.isActive && target !== '*') {
      try { output.postMessage(message, { targetOrigin: target, delegate: 'fullscreen' }); return true; }
      catch { /* Sem clique válido ou sem suporte à delegação. */ }
    }
    output.postMessage(message, target);
    return true;
  }
  async function fillProjector(ask) {
    if (!ready || nativeOutput || outputFullscreen || !H.projWin || H.projWin.closed) return false;
    if (!outputOnOtherScreen()) {
      if (!(await loadScreens(ask)) || !placeOutput() || !(await settled())) return false;
    }
    return askFullscreen();
  }
  let gestureBusy = false;
  async function afterGesture() {
    if (gestureBusy || !autoFullscreen || !navigator.userActivation?.isActive) return;
    gestureBusy = true;
    try { await fillProjector(true); } finally { gestureBusy = false; }
  }
  function setOutputFullscreen(value) {
    if (outputFullscreen && !value) autoFullscreen = false; // O operador saiu da tela cheia de propósito.
    outputFullscreen = value;
    if (ready) status('Projeção conectada', true);
  }

  function sendFrame() {
    if (ready && (nativeOutput || (H.projWin && !H.projWin.closed))) {
      const deck = H.live;
      const changed = sentDeck !== deck?.slides;
      const cursor = deck ? { idx: deck.idx, end: deck.end } : null;
      const frame = { app: 'ad-kasper', session, type: 'state', state: H.state,
        ...(changed ? { deck } : {}), cursor };
      if (nativeOutput) H.desktop.send(frame); else H.projWin.postMessage(frame,target);
      sentDeck = deck?.slides;
    }
  }
  H.send = () => {
    H.refreshPreview();
    sendFrame();
    const { screen } = H.state;
    paintStatus();
    for (const [id, mode] of [['cBlack','black'], ['cWhite','white']]) {
      H.$('#' + id).setAttribute('aria-pressed', String(screen === mode));
    }
  };

  H.project = (slide, live = null) => {
    waitingForState = false;
    H.live = live;
    Object.assign(H.state, { slide, screen: 'normal' });
    H.send();
    H.emit('slide', slide);
  };
  H.clear = () => {
    waitingForState = false;
    H.live = null;
    Object.assign(H.state, { slide: null, screen: 'normal' });
    H.send();
    H.emit('clear');
  };
  H.toggleScreen = (kind) => {
    waitingForState = false;
    H.state.screen = H.state.screen === kind ? 'normal' : kind;
    H.emit('cover');
    H.send();
  };
  H.step = (direction) => {
    const live = H.live;
    // Anterior e Próximo andam a partir do que está no telão; uma seleção preparada espera pelo Projetar.
    if (!live || (live.uid === H.rail.meta().uid && !H.rail.hasPending())) return H.rail.step(direction);
    const index = direction > 0 ? live.end + 1 : live.idx - 1;
    if (live.slides[index]) H.project(live.slides[index], { ...live, idx: index, end: index });
  };

  function receive(m, source, native) {
    if (m?.app !== 'ad-kasper' || m.session !== session) return;
    if (native && H.projWin && !H.projWin.closed) return;
    if (native) lastContact = Date.now();
    if (m.type === 'hello') {
      H.projWin = source; nativeOutput = native;
      ready = true; sentDeck = undefined;
      if (waitingForState && m.frame) {
        Object.assign(H.state, { slide: m.frame.slide, screen: m.frame.screen });
        H.live = m.frame.deck || null;
        waitingForState = false;
      }
      outputFullscreen = !!m.fullscreen;
      autoFullscreen = true;
      status('Projeção conectada', true); H.send();
      if (!native) fillProjector(false);
    } else if (m.type === 'screen' && ready) setOutputFullscreen(!!m.fullscreen);
    else if (m.type === 'key' && ready) H.remoteKey?.(m.key);
    else if (m.type === 'tick' && ready) H.emit('tick');
    else if (m.type === 'bye' && native) {
      nativeOutput = ready = false; status('Projeção fechada');
    } else if (m.type === 'probe' && !ready) {
      const reply = {app:'ad-kasper',session,type:'identify'};
      if (native) H.desktop.send(reply); else source.postMessage(reply,target);
    }
  }
  window.addEventListener('message', event => {
    if (!H.isProjectionOrigin(event.origin) || event.data?.app !== 'ad-kasper' || event.data.session !== session) return;
    if (!event.source || (event.source !== H.projWin && (H.projWin || event.source.opener !== window))) return;
    receive(event.data,event.source,false);
  });
  H.desktop?.receive(message => receive(message,null,true));
  setInterval(() => {
    if (H.projWin?.closed || (nativeOutput && Date.now() - lastContact > 15000)) {
      nativeOutput = false;
      ready = false;
      outputFullscreen = false;
      H.projWin = null;
      status('Projeção fechada');
    }
  }, 750);

  let blocked = false;
  H.openProjection = async (automatic = false) => {
    if (nativeOutput && ready) {
      if (!automatic) H.desktop.send({app:'ad-kasper',session,type:'focus'});
      return;
    }
    // No aplicativo do Windows, o iniciador abre a saída no monitor certo, em tela cheia.
    if (!automatic && H.desktop && H.display?.available) { H.display.open(); return; }
    if (H.projWin && !H.projWin.closed) {
      if (automatic) return;
      // "Ver projeção": leva a saída para o projetor em tela cheia; já em tela cheia, só a mostra.
      if (outputFullscreen || !ready) H.projWin.focus();
      else if (outputOnOtherScreen()) askFullscreen();
      else if (!(await fillProjector(true)) && !H.projWin.closed) H.projWin.focus();
      return;
    }
    const url = new URL('projetor.html', location.href);
    url.hash = session;
    // Já autorizado: a janela nasce na tela do projetor (sem pedir nada antes do window.open).
    const placed = (await loadScreens(false)) && outputScreen();
    const output = window.open(url.href, '_blank', 'popup,' + (placed ? outputBounds(placed) : 'width=1280,height=720'));
    if (!output) {
      blocked = true;
      status('Aguardando interação');
      if (!automatic) H.toast('Permita pop-ups para este site e tente novamente.');
      return;
    }
    blocked = false;
    H.projWin = output;
    ready = false;
    outputFullscreen = false;
    status('Conectando…');
    // Pelo botão, pede a permissão de janelas uma vez e move a saída para o projetor.
    if (!placed && !automatic && (await loadScreens(true)) && !output.closed) placeOutput();
  };
  H.startOutput = () => {
    if (H.desktop) return; // O iniciador abre diretamente a janela de saída.
    const reload = performance.getEntriesByType('navigation')[0]?.type === 'reload';
    if (reload) setTimeout(() => { if (!ready && !H.projWin) H.openProjection(true); }, 1800);
    else H.openProjection(true);
    function gesture(event) {
      if (!event.isTrusted || event.target.closest?.('#btnProj')) return;
      if (blocked) {
        if (!navigator.userActivation?.isActive) return;
        blocked = false;
        H.openProjection(true);
        return;
      }
      // Depois das ações do próprio clique: o primeiro clique ou tecla no painel põe a saída em tela cheia.
      if (ready && !outputFullscreen && autoFullscreen) setTimeout(afterGesture, 0);
    }
    document.addEventListener('click', gesture, {capture:true});
    document.addEventListener('keydown', gesture, {capture:true});
  };
})();
