// Janela de projeção: só mostra o conteúdo recebido do painel.
(function () {
  const H = window.H;
  const stage = H.$('#stage');
  const session = H.desktop?.session || location.hash.slice(1);
  if (H.desktop) document.title = 'AD Kasper • ' + session;
  const target = location.protocol === 'file:' ? '*' : location.origin;
  const tell = (type, data = {}) => {
    if (H.desktop) H.desktop.send({app:'ad-kasper',session,type,...data});
    else if (window.opener && !window.opener.closed) {
      window.opener.postMessage({ app: 'ad-kasper', session, type, ...data }, target);
    }
  };
  let deck = null;
  // Pelo iniciador a saída nasce preta e só mostra algo quando o painel responde.
  let state = { screen: H.desktop ? 'black' : 'normal', slide: null, wallpaper: H.WALLS[0], dim: 35, blur: 0, style: { ...H.DEFAULT_STYLE, ...H.ls.get('style', {}) } };
  const fx = H.ls.get('wpfx', null);
  if (fx) { state.dim = fx.dim; state.blur = fx.blur; }

  const draw = () => H.renderStage(stage, state);
  draw();
  // Estado inicial local (caso o painel ainda não tenha respondido).
  H.idb.get('wp_current').then((w) => { if (w && !state._fromPanel && !/^img-(arco|lago|nuvens)$/.test(w.id)) { state.wallpaper = w; draw(); } });
  H.idb.get('idle_current').then((w) => { if (w && !state._fromPanel) { state.idle = w; draw(); } });

  function identify() {
    const frame = state._fromPanel ? { slide: state.slide, screen: state.screen, deck } : null;
    tell('hello', { frame, fullscreen: !!document.fullscreenElement });
  }
  function receive(m) {
    if (m?.app !== 'ad-kasper' || m.session !== session) return;
    if (m.type === 'focus') window.focus();
    if (m.type === 'identify') identify();
    // O painel só pede quando esta janela está no projetor. A chamada precisa ser imediata
    // para aproveitar a permissão de tela cheia que o clique no painel transferiu.
    if (m.type === 'fullscreen') enterFullscreen(false);
    if (m.type === 'state') {
      if (Object.hasOwn(m, 'deck')) deck = m.deck;
      if (!m.cursor) deck = null;
      else if (deck) Object.assign(deck, m.cursor);
      state = { ...m.state, _fromPanel: true }; draw();
    }
  }
  addEventListener('message', e => {
    if (e.source === window.opener && H.isProjectionOrigin(e.origin)) receive(e.data);
  });
  H.desktop?.receive(receive);
  if (H.desktop) addEventListener('pagehide', () => tell('bye'));
  identify();
  setInterval(() => tell('probe'), 1000);
  setInterval(() => tell('tick'), 250);
  addEventListener('resize', draw);

  const hint = H.$('#hint');
  const fullscreenButton = H.$('#enterFullscreen');
  const fullscreenNote = H.$('#fullscreenNote');
  const hideHint = () => hint.classList.add('off');
  async function enterFullscreen(explicit) {
    if (document.fullscreenElement) return;
    try {
      if (explicit) window.focus();
      await document.documentElement.requestFullscreen();
      fullscreenNote.textContent = '';
      hideHint();
    } catch {
      if (explicit) {
        fullscreenNote.textContent = 'Selecione esta janela do projetor e clique novamente para entrar em tela cheia.';
        hint.classList.remove('off');
      }
    }
  }
  const toggleFs = () => {
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    else enterFullscreen(true);
  };
  fullscreenButton.onclick = () => enterFullscreen(true);
  addEventListener('dblclick', event => { if (!hint.contains(event.target)) toggleFs(); });

  addEventListener('keydown', (e) => {
    const k = e.key;
    if (k === 'f' || k === 'F') { toggleFs(); return; }
    if (k === 'Escape') { state.slide = null; state.screen = 'normal'; draw(); } // volta ao papel de parede já
    if (['Escape', 'ArrowLeft', 'ArrowRight', 'PageUp', 'PageDown', 'b', 'B', 'w', 'W', 'a', 'A', '+', '-'].includes(k)) {
      e.preventDefault();
      tell('key', { key: k });
    }
  });

  // Esconde o cursor após 2s parado; oculta a dica durante a apresentação.
  let t;
  const wake = () => { document.body.classList.remove('nocursor'); clearTimeout(t); t = setTimeout(() => document.body.classList.add('nocursor'), 2000); };
  addEventListener('mousemove', wake); wake();
  let hintTimer;
  const reveal = () => {
    if (document.fullscreenElement || (H.desktop && outerWidth >= screen.width && outerHeight >= screen.height)) return;
    hint.classList.remove('off');
    clearTimeout(hintTimer);
    hintTimer = setTimeout(hideHint, 4500);
  };
  // A tela cheia automática é decidida pelo painel, que sabe se esta janela está no projetor
  // ou na mesma tela do operador (onde ela cobriria o painel).
  if (H.desktop) hideHint();
  else reveal();
  addEventListener('pointermove', reveal);
  document.addEventListener('fullscreenchange', () => {
    if (document.fullscreenElement) hideHint(); else reveal();
    tell('screen', { fullscreen: !!document.fullscreenElement });
  });
})();
