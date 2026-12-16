// Renderização do "palco": usado na janela de projeção e na prévia do painel.
(function () {
  const H = (window.H = window.H || {});

  // As imagens vêm de dados/fundos.js; só o nome do recurso viaja no estado enviado ao projetor.
  H.asset = (name) => (window.KASPER_FUNDOS && window.KASPER_FUNDOS[name]) || '';
  const imageSrc = (w) => (w.asset ? H.asset(w.asset) : w.value);

  H.WALLS = [
    { id: 'img-arco', kind: 'image', name: 'Arco', asset: 'arco', theme: 'arco' },
    { id: 'img-lago', kind: 'image', name: 'Lago', asset: 'lago', minDim: 40 },
    { id: 'img-nuvens', kind: 'image', name: 'Nuvens', asset: 'nuvens', minDim: 45 },
    { id: 'css-0', kind: 'css', name: 'Azul noturno', value: 'radial-gradient(circle at 30% 20%,#2b4c8c,#0b1630 70%)' },
    { id: 'css-1', kind: 'css', name: 'Ametista', value: 'linear-gradient(135deg,#42275a,#734b6d)' },
    { id: 'css-2', kind: 'css', name: 'Floresta', value: 'linear-gradient(160deg,#134e5e,#71b280)' },
    { id: 'css-3', kind: 'css', name: 'Pôr do sol', value: 'linear-gradient(135deg,#ff7e5f,#6a1b4d)' },
    { id: 'css-4', kind: 'css', name: 'Grafite', value: 'radial-gradient(circle at 70% 30%,#3a3a3a,#050505 75%)' },
    { id: 'css-5', kind: 'css', name: 'Oceano', value: 'linear-gradient(180deg,#0f2027,#203a43 50%,#2c5364)' },
  ];

  H.DEFAULT_STYLE = {
    font: 'Arial, Helvetica, sans-serif', size: 5.2, color: '#ffffff', shadow: true,
    align: 'center', upper: false, fade: true, showRef: true, repeatChorus: true,
  };

  H.buildStage = (el) => {
    el.classList.add('stage');
    el.innerHTML = '<div class="bg"></div><video class="bgv" muted loop playsinline></video><div class="shade"></div><div class="content"></div><div class="idle"></div><div class="cover"></div>';
    el.querySelector('video').muted = true;
  };

  // Papel de parede (ex.: logo da igreja): tela cheia mostrada quando não há texto (após ESC).
  function setIdle(stage, w) {
    const key = w ? [w.id, w.fit, w.color].join('|') : '';
    if (stage._iid === key) return;
    stage._iid = key;
    const el = stage.querySelector('.idle');
    if (stage._iurl) { URL.revokeObjectURL(stage._iurl); stage._iurl = null; }
    el.innerHTML = '';
    el.style.background = '';
    if (!w) return;
    el.style.background = w.color || '#000';
    let src = w.value;
    if (w.blob) src = stage._iurl = URL.createObjectURL(w.blob);
    const m = document.createElement(w.kind === 'video' ? 'video' : 'img');
    m.src = src;
    m.style.cssText = `width:100%;height:100%;object-fit:${w.fit === 'cover' ? 'cover' : 'contain'};display:block`;
    if (w.kind === 'video') { m.muted = true; m.loop = true; m.autoplay = true; m.playsInline = true; m.play().catch(() => {}); }
    el.appendChild(m);
  }

  function setBg(stage, w) {
    if (stage._wid === w.id) return;
    stage._wid = w.id;
    if (stage._url) { URL.revokeObjectURL(stage._url); stage._url = null; }
    const bg = stage.querySelector('.bg'), v = stage.querySelector('video');
    v.pause(); v.removeAttribute('src'); v.style.display = 'none'; bg.style.background = '';
    let src = imageSrc(w);
    if (w.blob) src = stage._url = URL.createObjectURL(w.blob);
    if (w.kind === 'css') bg.style.background = w.value;
    else if (w.kind === 'image') bg.style.background = `center/cover no-repeat url("${src}")`;
    else if (w.kind === 'video') { v.src = src; v.style.display = 'block'; v.play().catch(() => {}); }
  }

  // Reduz a fonte até o texto caber, sem rolagem. Em hinos e louvores cada verso fica numa só linha
  // (a fonte diminui até caber); só quando o verso exigiria uma fonte pequena demais ele quebra.
  function fit(c, size, song) {
    const blocks = c.firstElementChild;
    c.style.fontSize = size + 'cqw';
    c.classList.toggle('lines', !!song);
    if (!blocks || !c.clientWidth) return Number(size);
    const fits = () => blocks.scrollHeight <= c.clientHeight + 1 && blocks.scrollWidth <= c.clientWidth + 1;
    const shrink = () => {
      c.style.fontSize = size + 'cqw';
      if (fits()) return Number(size);
      let low = 0.1, high = Number(size);
      for (let i = 0; i < 10; i++) {
        const mid = (low + high) / 2;
        c.style.fontSize = mid + 'cqw';
        if (fits()) low = mid; else high = mid;
      }
      c.style.fontSize = low + 'cqw';
      return low;
    };
    const best = shrink();
    if (song && best < size * 0.6) {
      c.classList.remove('lines');
      return shrink();
    }
    return best;
  }

  // Tema do arco: parede clara à esquerda, janela livre à direita. Só vale para as propriedades
  // que o operador não personalizou (fonte, cor e alinhamento padrão).
  const ARCO = { font: 'Georgia, "Times New Roman", serif', color: '#3a2b1a', align: 'left' };

  H.renderStage = (stage, st) => {
    if (!stage.firstChild) H.buildStage(stage);
    const s = { ...H.DEFAULT_STYLE, ...(st.style || {}) };
    setBg(stage, st.wallpaper || H.WALLS[0]);
    const wall = st.wallpaper || H.WALLS[0];
    const arco = wall.theme === 'arco' && !!st.slide;
    stage.classList.toggle('theme-arco', arco);
    const dim = Math.max(st.dim ?? 35, wall.minDim || 0) / 100, blur = st.blur ?? 0;
    stage.querySelector('.shade').style.opacity = arco ? 0 : dim;
    stage.querySelector('.bg').style.filter = stage.querySelector('video').style.filter = blur ? `blur(${blur / 4}cqw)` : '';

    setIdle(stage, st.idle);
    stage.querySelector('.idle').classList.toggle('on', !!st.idle && !st.slide);

    const cover = stage.querySelector('.cover');
    cover.className = 'cover' + (st.screen === 'black' ? ' on' : st.screen === 'white' ? ' on white' : '');

    const c = stage.querySelector('.content');
    // showRef também precisa participar da chave: mudar essa opção deve atualizar o slide atual.
    const key = JSON.stringify([st.slide, s.fade, s.showRef]);
    if (stage._skey !== key) {
      stage._skey = key;
      const blocks = st.slide ? st.slide.blocks : [];
      c.innerHTML = blocks.length
        ? `<div class="blocks">${blocks.map((b) => `<div class="block"><div class="txt">${H.esc(b.text).replace(/\n/g, '<br>')}</div>${s.showRef && b.ref ? `<div class="ref">${H.esc(b.ref)}</div>` : ''}</div>`).join('')}</div>`
        : '';
      if (s.fade && blocks.length) { c.classList.remove('fadein'); void c.offsetWidth; c.classList.add('fadein'); }
    }
    const plain = (key) => s[key] === H.DEFAULT_STYLE[key];
    const song = !!st.slide && /^(Estrofe|Coro)\b/.test(st.slide.label || '');
    // Música, comparação ou passagem longa ganham a faixa larga com superfície de contraste.
    const crowded = song || !!(st.slide && st.slide.blocks.length > 1);
    stage.classList.toggle('wide', arco && crowded);
    // Versos de hino precisam caber numa linha: ficam na fonte e no alinhamento padrão, só a cor muda.
    c.style.color = arco && plain('color') ? ARCO.color : s.color;
    c.style.fontFamily = arco && plain('font') && !song ? ARCO.font : s.font;
    c.style.textAlign = arco && plain('align') && !song ? ARCO.align : s.align;
    c.style.textTransform = s.upper ? 'uppercase' : 'none';
    c.style.textShadow = arco && plain('color') ? 'none' : s.shadow ? '0 .06em .18em rgba(0,0,0,.9),0 0 .5em rgba(0,0,0,.55)' : 'none';
    // No arco o texto padrão ganha corpo: a parede clara aguenta letras maiores.
    const size = arco && !crowded && plain('size') ? s.size * 1.12 : s.size;
    const used = fit(c, size, song);
    if (arco && !crowded && used < size * 0.7) { stage.classList.add('wide'); fit(c, size, song); }
  };
})();
