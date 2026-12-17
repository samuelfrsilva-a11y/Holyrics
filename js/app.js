// Painel do operador: abas, atalhos, busca global, configurações e inicialização.
(function () {
  const H = window.H;

  // ---------- Abas ----------
  function tab(name) {
    H.$$('#tabs button').forEach(b => {
      b.classList.toggle('active', b.dataset.tab === name);
      if (b.dataset.tab === name) b.setAttribute('aria-current', 'page');
      else b.removeAttribute('aria-current');
    });
    H.$$('.pane').forEach((p) => p.classList.toggle('active', p.id === 'pane-' + name));
    document.body.dataset.tab = name;
    H.layout.closeMenu();
    H.layout.setView('read');
    H.emit('tab', name);
  }
  H.tab = tab;
  H.$('#tabs').onclick = (e) => { const b = e.target.closest('button'); if (b) tab(b.dataset.tab); };

  // ---------- Pesquisa rápida da Bíblia ----------
  function openBibleQuick(initial = '') {
    tab('biblia');
    if (H.bible && typeof H.bible.openQuick === 'function') {
      H.bible.openQuick(initial);
    } else {
      const btn = H.$('#bQuickOpen');
      if (btn) btn.click();
    }
  }

  // ---------- Teclado ----------
  H.remoteKey = (k) => {
    if (k === 'Escape') H.clear();
    else keyAction(k);
  };
  function keyAction(k) {
    if (k === 'ArrowRight' || k === 'PageDown') H.step(1);
    else if (k === 'ArrowLeft' || k === 'PageUp') H.step(-1);
    else if (k === 'b' || k === 'B') H.toggleScreen('black');
    else if (k === 'w' || k === 'W') H.toggleScreen('white');
    else if (k === 'a' || k === 'A') H.auto.toggle();
    else if (k === '+' || k === '=') H.auto.faster();
    else if (k === '-' || k === '_') H.auto.slower();
  }
  document.addEventListener('keydown', (e) => {
    if (e.defaultPrevented) return;
    const tg = e.target;
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(tg.tagName) && !['checkbox', 'range', 'button'].includes(tg.type);
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && !H.modal.isOpen()) { e.preventDefault(); openSearch(); return; }
    if (e.key === 'F2') {
      e.preventDefault();
      if (!H.modal.isOpen()) openBibleQuick('');
      return;
    }
    if (e.key === 'Escape') {
      if (H.bible && typeof H.bible.isQuickOpen === 'function' && H.bible.isQuickOpen()) {
        H.bible.closeQuick();
        return;
      }
      if (H.modal.isOpen()) { H.modal.close(); return; }
      if (H.bible && H.bible.pickerOpen && H.bible.pickerOpen()) { H.bible.closePicker(); return; }
      if (H.layout.closeMore()) return;
      if (H.$('#side').classList.contains('open')) { H.layout.closeMenu(); return; }
      H.clear(); // ESC: sai do hino/versículo e volta ao papel de parede
      H.toast('Voltou ao papel de parede');
      return;
    }
    if (typing || H.modal.isOpen()) return;
    if (H.bible && typeof H.bible.isQuickOpen === 'function' && H.bible.isQuickOpen()) return;
    // Enter projeta o que está preparado, só quando nenhum controle tem o foco (o botão já trata o próprio Enter).
    // Sem nada preparado, o Enter não faz nada (não reprojeta o slide atual nem cancela uma proposta de voz).
    if (e.key === 'Enter' && !e.repeat && tg === document.body && !e.ctrlKey && !e.metaKey && !e.altKey && (H.rail.staged() || H.preview.wall)) { e.preventDefault(); H.commit(); return; }
    if (e.key === '?') { help(); return; }
    if (['ArrowRight', 'ArrowLeft', 'PageDown', 'PageUp', 'b', 'B', 'w', 'W', 'a', 'A', '+', '=', '-', '_'].includes(e.key) && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault();
      keyAction(e.key);
      return;
    }
    const inBible = H.$('#pane-biblia') && H.$('#pane-biblia').classList.contains('active');
    if (inBible && !e.ctrlKey && !e.metaKey && !e.altKey && e.key.length === 1 && /^[a-zA-Z0-9À-ÿ]$/.test(e.key)) {
      e.preventDefault();
      openBibleQuick(e.key);
    }
  });

  // ---------- Barra lateral / cabeçalho ----------
  H.$('#cPrev').onclick = () => H.step(-1);
  H.$('#cNext').onclick = () => H.step(1);
  H.$('#cBlack').onclick = () => H.toggleScreen('black');
  H.$('#cWhite').onclick = () => H.toggleScreen('white');
  H.$('#cClear').onclick = () => { H.clear(); H.toast('Voltou ao papel de parede'); };
  H.$('#btnProj').onclick = () => H.openProjection();
  H.$('#btnHelp').onclick = help;
  H.$('#btnSearch').onclick = openSearch;

  // ---------- Ajuda ----------
  function help() {
    H.modal.open(`<h3>Atalhos de teclado</h3><div class="kbd">
      <kbd>ESC</kbd><span>Sai do hino/versículo e mostra o papel de parede (também na janela de projeção)</span>
      <kbd>← →</kbd><span>Slide / versículo anterior e próximo (também PageUp / PageDown)</span>
      <kbd>F2</kbd><span>Pesquisa rápida de versículos na Bíblia (ou digite diretamente na aba Bíblia)</span>
      <kbd>A</kbd><span>Projeção automática: iniciar / pausar (por tempo ou acompanhando a voz)</span>
      <kbd>+ / −</kbd><span>Deixa o automático mais rápido / mais lento</span>
      <kbd>B</kbd><span>Tela preta</span><kbd>W</kbd><span>Tela branca</span>
      <kbd>F</kbd><span>Tela cheia na janela de projeção (ou clique duas vezes nela). Com o projetor em Estender, o primeiro clique no painel já põe a projeção em tela cheia.</span>
      <kbd>Ctrl + K</kbd><span>Busca rápida (Bíblia, Harpa, Louvores)</span>
      <kbd>↑ ↓ ← →</kbd><span>Na pesquisa bíblica, alternam entre livro, capítulo e versículo. ↑ e ← voltam; ↓ e → avançam.</span>
      <kbd>Enter</kbd><span>Projeta o que está preparado na prévia. No campo da Bíblia, o primeiro Enter prepara a referência e o segundo projeta; na pesquisa rápida (F2), o mesmo.</span>
      <kbd>Shift + clique</kbd><span>Na Bíblia, estende a seleção a um intervalo de versículos.</span>
      <kbd>2 cliques</kbd><span>Em hino, louvor ou versículo: o primeiro seleciona, o segundo projeta</span>
      <kbd>Enter / Esc</kbd><span>Assistente de voz: com a proposta em foco, Enter projeta e Esc cancela</span>
      <kbd>?</kbd><span>Esta ajuda</span></div>
      <div class="actions"><button class="primary" onclick="H.modal.close()">Fechar</button></div>`);
  }

  // ---------- Busca global (Ctrl+K) ----------
  function openSearch() {
    H.modal.open(`<h3>Busca rápida</h3><label class="field">${H.ico('search')}<input id="gq" placeholder="jo 3:16 · número/título de hino · louvor" autocomplete="off"></label><div class="gr-list" id="gr"></div>`);
    const q = H.$('#gq'), gr = H.$('#gr');
    let acts = [];
    const run = () => {
      const t = q.value.trim(), n = H.norm(t);
      acts = [];
      const ref = t && H.parseRef(t);
      if (ref) acts.push({ k: 'Bíblia', l: t, go: () => { tab('biblia'); H.bible.goto(ref, !!ref.v1); } });
      if (n) {
        H.harpa.all().filter((h) => H.norm(h.numero + ' ' + h.titulo).includes(n)).slice(0, 8)
          .forEach((h) => acts.push({ k: 'Harpa Cristã', l: `${h.numero}. ${h.titulo}`, go: () => { tab('harpa'); H.harpa.lib.select(h.numero, true); } }));
        H.songs.all().filter((s) => H.norm(s.title + ' ' + s.author).includes(n)).slice(0, 8)
          .forEach((s) => acts.push({ k: 'Louvor', l: s.title, go: () => { tab('louvores'); H.songs.lib.select(s.id, true); } }));
      }
      gr.innerHTML = acts.map((a, i) => `<div class="row" data-i="${i}"><small>${a.k}</small><b>${H.esc(a.l)}</b></div>`).join('') || '<div class="empty"><p>Digite para buscar.</p></div>';
    };
    const fire = (i) => { const a = acts[i]; if (a) { H.modal.close(); a.go(); } };
    q.oninput = run;
    q.onkeydown = (e) => { if (e.key === 'Enter') fire(0); };
    gr.onclick = (e) => { const r = e.target.closest('[data-i]'); if (r) fire(+r.dataset.i); };
    run(); q.focus();
  }

  // ---------- Configurações ----------
  function settings() {
    const s = H.state.style;
    const root = H.$('#pane-config');
    root.innerHTML = `<div class="cards">
      <section class="card"><h3>Aparência da projeção</h3>
        <div class="fx">
          <label>Fonte</label><select id="cFont">
            <option value="Arial, Helvetica, sans-serif">Arial</option>
            <option value="'Segoe UI', Tahoma, sans-serif">Segoe UI</option>
            <option value="Georgia, serif">Georgia (serifada)</option>
            <option value="'Trebuchet MS', sans-serif">Trebuchet</option>
            <option value="Impact, Haettenschweiler, sans-serif">Impact</option></select>
          <label>Tamanho: <b id="cSizeV">${s.size}</b></label><input type="range" id="cSize" min="2" max="9" step="0.1" value="${s.size}">
          <label>Cor do texto</label><input type="color" id="cColor" value="${s.color}">
          <label>Alinhamento</label><select id="cAlign"><option value="center">Centro</option><option value="left">Esquerda</option><option value="right">Direita</option></select>
        </div>
        <label class="ck"><input type="checkbox" id="cShadow"> Sombra no texto</label>
        <label class="ck"><input type="checkbox" id="cUpper"> Caixa alta</label>
        <small>O texto se ajusta sozinho para caber na tela, sem rolagem.</small>
      </section>
      <section class="card"><h3>Comportamento</h3>
        <label class="ck"><input type="checkbox" id="cFade"> Transição suave (fade) entre slides</label>
        <label class="ck"><input type="checkbox" id="cRef"> Mostrar referência / título no rodapé</label>
        <label class="ck"><input type="checkbox" id="cCoro"> Repetir o coro depois de cada estrofe</label>
        <small>"Repetir coro" vale na próxima vez que você abrir o hino.</small>
        <div class="row-actions"><button id="cTest">${H.ico('play')}Projetar texto de teste</button><button id="cReset" class="danger">Restaurar padrão</button></div>
      </section>
      <section class="card"><h3>Biblioteca bíblica offline</h3>
        <p class="lead">Escolha a edição correspondente ao arquivo. Importe uma Bíblia em JSON com 66 livros e seus capítulos.</p>
        <div class="restore-row"><select id="edition" aria-label="Edição bíblica"><option value="acf">ACF</option><option value="aa">AA</option><option value="nvi">NVI</option></select>
        <button id="importEdition">Importar Bíblia</button></div></section>
      <section class="card"><h3>Painel</h3>
        <label class="ck"><input type="checkbox" id="cLite"> Modo leve: sem desfoque e com superfícies opacas</label>
        <small>Use em computadores com pouca memória ou quando a interface ficar lenta. Em máquinas simples ele já inicia ligado.</small></section>
      <section class="card" id="autoSettings"></section>
      <section class="card" id="displaySettings" hidden></section>
      <section class="card" id="voiceSettings"></section></div>`;
    H.$('#cFont').value = s.font; H.$('#cAlign').value = s.align;
    H.$('#cShadow').checked = s.shadow; H.$('#cUpper').checked = s.upper; H.$('#cFade').checked = s.fade; H.$('#cRef').checked = s.showRef; H.$('#cCoro').checked = s.repeatChorus;
    const upd = () => {
      Object.assign(H.state.style, {
        font: H.$('#cFont').value, size: +H.$('#cSize').value, color: H.$('#cColor').value, align: H.$('#cAlign').value,
        shadow: H.$('#cShadow').checked, upper: H.$('#cUpper').checked, fade: H.$('#cFade').checked, showRef: H.$('#cRef').checked, repeatChorus: H.$('#cCoro').checked,
      });
      H.$('#cSizeV').textContent = H.state.style.size;
      H.emit('textcolor');
      H.ls.set('style', H.state.style);
      H.send();
    };
    H.$$('#cFont,#cSize,#cColor,#cAlign,#cShadow,#cUpper,#cFade,#cRef,#cCoro').forEach((i) => { i.oninput = upd; i.onchange = upd; });
    H.$('#cLite').checked = H.layout.lite.on;
    H.$('#cLite').onchange = (e) => H.layout.setLite(e.target.checked);
    H.$('#cTest').onclick = () => H.project({ label: 'Teste', blocks: [{ text: 'Senhor, tu és a minha luz\ne a minha salvação', ref: 'Texto de teste' }] });
    H.$('#cReset').onclick = () => { H.state.style = { ...H.DEFAULT_STYLE }; H.ls.set('style', H.state.style); settings(); H.send(); };
    H.$('#importEdition').onclick = () => {
      const version = H.$('#edition').value;
      H.pickFile('.json,application/json', async file => {
        try {
          if (!confirm('Usar este arquivo como edição ' + version.toUpperCase() + ' neste navegador?')) return;
          await H.bible.importEdition(version, JSON.parse((await file.text()).replace(/^\uFEFF/, '')));
          H.toast('Edição importada e disponível offline.');
        } catch (error) { H.toast(error.message); }
      });
    };
    H.auto.mountSettings(); // monta depois, para não receber o handler genérico acima
    H.voice.mountSettings(H.$('#voiceSettings'));
    H.display.mountSettings(H.$('#displaySettings'));
  }

  // ---------- Inicialização ----------
  function heading(pane, title) {
    const head = document.createElement('header');
    head.className = 'workspace-head';
    const label = document.createElement('h1');
    label.textContent = title;
    head.append(label); H.$('#pane-' + pane).prepend(head);
  }
  function startModule(label, start) {
    return Promise.resolve().then(start).catch(error => {
      console.error(label, error);
      H.toast('Falha em ' + label + '. ' + error.message);
    });
  }
  H.layout.init();
  H.auto.init();
  H.voice.init();
  settings();
  startModule('Louvores', () => { H.songs.init(); heading('louvores','Louvores'); });
  if (window.KASPER_CONFIG.onlineLyrics) H.internet.init();
  else {
    H.$('[data-tab="internet"]').hidden = true;
    document.body.classList.add('local-catalogs');
  }
  tab('biblia');
  H.send();
  H.startOutput();
  heading('internet','Pesquisa de letras');
  startModule('Harpa', async () => { await H.harpa.init(); heading('harpa','Harpa Cristã'); });
  startModule('Papel de parede', () => H.wallpaper.init());
  startModule('Bíblia', () => H.bible.init());
})();
