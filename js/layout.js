// Moldura do painel: paisagem de fundo, menu recolhível, alternância leitura/prévia, "Mais controles",
// cartão do roteiro e o botão Projetar. Não conhece Bíblia, Harpa nem projeção: só chama os módulos.
(function () {
  const H = (window.H = window.H || {});
  const body = document.body;

  // ---------- Paisagem e modo leve ----------
  // O desfoque das superfícies pesa em máquinas simples: o modo leve usa preenchimento quase opaco.
  const detectLite = () => matchMedia('(prefers-reduced-transparency: reduce)').matches
    || (navigator.deviceMemory > 0 && navigator.deviceMemory <= 4) || (navigator.hardwareConcurrency > 0 && navigator.hardwareConcurrency <= 2);
  const lite = { get on() { return body.classList.contains('lite'); } };
  function setLite(on, save = true) {
    body.classList.toggle('lite', !!on);
    if (save) { try { H.ls.set('lite', !!on); } catch { /* A escolha vale só nesta sessão. */ } }
  }

  // ---------- Menu e alternância leitura/prévia (telas estreitas) ----------
  function setMenu(open) {
    H.$('#side').classList.toggle('open', open);
    H.$('#menuBackdrop').hidden = !open;
    H.$('#btnMenu').setAttribute('aria-expanded', String(open));
  }
  function setView(view) {
    body.dataset.view = view;
    H.$$('#viewSwitch button').forEach((button) => button.setAttribute('aria-pressed', String(button.dataset.view === view)));
    if (view === 'preview') H.refreshPreview?.();
  }

  // ---------- Mais controles ----------
  function closeMore() {
    const menu = H.$('#moreMenu');
    if (menu.hidden) return false;
    menu.hidden = true;
    H.$('#btnMore').setAttribute('aria-expanded', 'false');
    return true;
  }
  function toggleMore() {
    const menu = H.$('#moreMenu');
    menu.hidden = !menu.hidden;
    H.$('#btnMore').setAttribute('aria-expanded', String(!menu.hidden));
  }

  // ---------- Projetar ----------
  // Envia uma única vez o que estava em preparação: a seleção pendente e o fundo escolhido.
  H.commit = () => {
    const wall = H.wallpaper && H.wallpaper.commitStaged();
    if (H.rail.project()) return true;
    if (wall) { H.send(); return true; }
    H.toast('Escolha um versículo, hino ou louvor para projetar.');
    return false;
  };
  // Inclui no roteiro o que está preparado, sem mexer na saída.
  H.addToRoteiro = () => {
    if (H.$('#pane-biblia').classList.contains('active') && H.bible) return H.bible.addToRoteiro();
    if (H.rail.runAction('dep-add')) return true;
    H.toast('Escolha um versículo, hino ou louvor para adicionar ao roteiro.');
    return false;
  };

  // ---------- Cartão do roteiro ----------
  function paintRoteiro() {
    const box = H.$('#roteiroList'), info = H.departamentos && H.departamentos.summary();
    if (!info) { box.innerHTML = '<p class="rempty">Carregando roteiros…</p>'; return; }
    box.setAttribute('aria-label', 'Itens de ' + info.name);
    if (!info.items.length) {
      box.innerHTML = `<div class="rempty"><p>${H.esc(info.short)} sem itens.</p>
        <button type="button" data-go="departamentos">Escolher ou criar roteiro</button></div>`;
      return;
    }
    box.innerHTML = info.items.map((item) => {
      const icon = (H.repertoire.types[item.type] || [, 'list'])[1];
      return `<div class="ritem"><button type="button" class="rname" data-id="${H.esc(item.id)}" title="Preparar ${H.esc(item.title)}">${H.ico(icon)}<span>${H.esc(item.title)}</span></button>
        <button type="button" class="rplay" data-id="${H.esc(item.id)}" data-project aria-label="Projetar ${H.esc(item.title)}" title="Projetar">${H.ico('play')}</button></div>`;
    }).join('') + '<button type="button" class="rall" data-go="departamentos">Abrir lista completa</button>';
  }

  // O acionador da voz mora no campo de busca da aba aberta; sem campo, fica ao lado de Busca e Ajuda.
  function placeVoice(name) {
    const button = H.$('#btnVoice');
    const field = name === 'biblia' ? H.$('#pane-biblia .qfield') : H.$('#pane-' + name + ' .field');
    if (field && field.closest('.pane')) field.append(button);
    else H.$('.side-util-btns').prepend(button);
  }

  H.layout = {
    lite, setLite, closeMore, closeMenu: () => setMenu(false), setView,
    init() {
      const wall = H.asset('lago');
      if (wall) document.documentElement.style.setProperty('--paisagem', `url("${wall}")`);
      const saved = H.ls.get('lite', null);
      setLite(saved === null ? detectLite() : saved, false);

      H.$('#btnMenu').onclick = () => setMenu(!H.$('#side').classList.contains('open'));
      H.$('#btnMenuClose').onclick = () => setMenu(false);
      H.$('#menuBackdrop').onclick = () => setMenu(false);
      H.$('#viewSwitch').onclick = (e) => { const button = e.target.closest('[data-view]'); if (button) setView(button.dataset.view); };

      H.$('#btnMore').onclick = toggleMore;
      document.addEventListener('click', (e) => { if (!e.target.closest('.pv-bar')) closeMore(); });

      H.$('#cProject').onclick = () => H.commit();
      H.$('#roteiroAdd').onclick = () => H.addToRoteiro();
      H.$('#roteiroList').onclick = (e) => {
        const go = e.target.closest('[data-go]');
        if (go) { H.tab(go.dataset.go); return; }
        const button = e.target.closest('[data-id]');
        if (button && H.departamentos) H.departamentos.show(button.dataset.id, button.hasAttribute('data-project'));
      };
      // O painel de slides só aparece quando há um hino, louvor ou item de roteiro preparado.
      const railState = () => { const meta = H.rail.meta(); body.dataset.rail = meta.id === 'bible' ? 'bible' : meta.count ? 'item' : 'none'; };
      H.on('rail', railState);
      railState();
      H.on('tab', placeVoice);
      H.on('roteiro', paintRoteiro);
      paintRoteiro();
    },
  };
})();
