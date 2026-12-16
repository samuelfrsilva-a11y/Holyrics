// AD Kasper — repertórios locais, sem alterar a projeção ao adicionar.
(function () {
  'use strict';
  const H = window.H;
  const root = document.getElementById('pane-departamentos');
  if (!root || !H || !H.rail || typeof H.rail.show !== 'function') return;
  const { groups, types } = H.repertoire;
  const esc = H.esc,
    ico = H.ico,
    notify = H.toast;
  let db,
    active = 'culto',
    pending = null,
    selected = null,
    filter = 'all',
    modal = null;
  async function reload() {
    try {
      db = await H.repertoire.read();
      render();
    } catch (error) {
      root.textContent = 'Falha ao abrir os roteiros. ' + error.message;
    }
  }
  const group = (id) => groups.find((g) => g[0] === id);
  function tab(name) {
    if (typeof H.tab === 'function') H.tab(name);
    else document.querySelector(`#tabs [data-tab="${name}"]`)?.click();
  }
  async function add(id, content) {
    const entry = H.repertoire.item(content);
    db = await H.repertoire.update((current) => {
      if (
        current[id].some((x) => x.sourceId && x.sourceId === entry.sourceId && x.type === entry.type)
      ) {
        H.catalog.invalid('Este item já está no roteiro.');
      }
      current[id].push(entry);
      return current;
    });
    active = id;
    filter = 'all';
    selected = entry.id;
    render();
    notify('Adicionado ao roteiro.');
    return true;
  }
  function showItem(item, project = false) {
    if (!item) return;
    selected = item.id;
    render();
    const slides = JSON.parse(JSON.stringify(item.slides));
    const opts = {
      title: item.title,
      sub: item.sub || types[item.type][0],
      slides,
      kind: item.type === 'bible' ? 'bible' : 'song',
      source: item.type,
      id: 'dep:' + item.id,
    };
    if (item.type === 'bible')
      opts.range = (a, b) => {
        if (a === b) return slides[a];
        const chosen = slides.slice(a, b + 1);
        return {
          label: slides[a].label + ' – ' + slides[b].label,
          blocks: slides[a].blocks.map((block, i) => ({
            text: chosen.map((s) => s.blocks[i]?.text || '').join(' '),
            ref: block.ref + ' – ' + slides[b].blocks[i]?.ref,
          })),
        };
      };
    H.rail.show(opts);
    if (project) H.rail.go(0);
  }
  function render() {
    if (!db) return;
    H.emit('roteiro');
    const g = group(active),
      items = db[active],
      shown = items.filter((x) => filter === 'all' || x.type === filter);
    root.innerHTML = `<div class="dep-heading"><div><h1>Roteiros de culto</h1><p>Prepare a ordem dos versículos, hinos e louvores.</p></div><div class="dep-actions"><button data-file="export">${ico('download')} Exportar roteiros</button><button data-file="import">${ico('upload')} Importar roteiros</button></div></div>

      <div class="dep-groups" role="group" aria-label="Departamentos">${groups.map(([id, name, short, color]) => `<button type="button" data-group="${id}" class="dep-group ${id === active ? 'is-active' : ''}" aria-pressed="${id === active}" style="--dep-color:${color}"><span class="dep-group-mark">${ico(id === 'louvor' ? 'music' : id === 'oracao' ? 'book' : 'list')}</span><span><strong>${esc(short)}</strong><small>${db[id].length} ${db[id].length === 1 ? 'item' : 'itens'}</small></span></button>`).join('')}</div>
      <section class="dep-panel"><header class="dep-panel-head"><div><h2>${esc(g[1])}</h2><p>${items.length} ${items.length === 1 ? 'conteúdo preparado' : 'conteúdos preparados'} para o culto</p></div></header>
      <div class="dep-adds"><button type="button" class="primary" data-add="bible">${ico('plus')} Versículo</button><button type="button" data-add="harpa">${ico('plus')} Hino da Harpa</button><button type="button" data-add="internet">${ico('plus')} Louvor da internet</button><button type="button" data-add="song">${ico('plus')} Louvor salvo</button></div>
      <div class="dep-filter"><span>Repertório</span><select aria-label="Filtrar repertório" id="depFilter"><option value="all">Todos os conteúdos</option>${Object.entries(
        types,
      )
        .map(([id, t]) => `<option value="${id}" ${filter === id ? 'selected' : ''}>${t[0]}</option>`)
        .join('')}</select></div>
      <div class="dep-items">${
        shown.length
          ? shown
              .map((x) => {
                const i = items.indexOf(x),
                  t = types[x.type];
                return `<div class="dep-item ${selected === x.id ? 'is-selected' : ''}" data-item="${esc(x.id)}"><button class="dep-select" type="button" data-act="select"><span class="dep-order">${String(i + 1).padStart(2, '0')}</span><span class="dep-item-icon dep-${x.type}">${ico(t[1])}</span><span class="dep-item-label"><strong>${esc(x.title)}</strong><small>${esc(t[0])}${x.sub ? ' · ' + esc(x.sub) : ''} · ${x.slides.length} ${x.slides.length === 1 ? 'slide' : 'slides'}</small></span></button><div class="dep-actions"><button type="button" data-act="up" title="Mover para cima" aria-label="Mover para cima" ${i === 0 ? 'disabled' : ''}>↑</button><button type="button" data-act="down" title="Mover para baixo" aria-label="Mover para baixo" ${i === items.length - 1 ? 'disabled' : ''}>↓</button><button type="button" class="primary" data-act="project">${ico('play')} Projetar</button><button type="button" class="dep-remove" data-act="remove" title="Remover do repertório" aria-label="Remover do repertório">${ico('trash')}</button></div></div>`;
              })
              .join('')
          : `<div class="dep-empty">${ico('list')}<strong>${items.length ? 'Nenhum resultado neste filtro' : 'Seu repertório está vazio'}</strong><p>${items.length ? 'Escolha outro tipo de conteúdo.' : 'Adicione um versículo ou louvor para preparar o culto.'}</p></div>`
      }</div></section>`;
  }
  function closeDialog() {
    if (modal) {
      modal.remove();
      modal = null;
    }
  }
  function dialog(title, html) {
    closeDialog();
    const el = document.createElement('dialog');
    el.className = 'dep-dialog';
    el.innerHTML = `<div class="dep-dialog-head"><h3>${esc(title)}</h3><button type="button" data-close aria-label="Fechar">${ico('x')}</button></div>${html}`;
    document.body.append(el);
    modal = el;
    el.querySelector('[data-close]').onclick = closeDialog;
    el.addEventListener('cancel', (e) => {
      e.preventDefault();
      closeDialog();
    });
    el.addEventListener('click', (e) => {
      if (e.target === el) closeDialog();
    });
    el.showModal();
    return el;
  }
  function askGroup(content) {
    const el = dialog(
      'Adicionar ao roteiro',
      `<p class="dep-dialog-note">${esc(content.title)}</p><div class="dep-group-choices">${groups.map(([id, name]) => `<button type="button" data-dest="${id}">${ico('list')} ${esc(name)} <small>${db[id].length} itens</small></button>`).join('')}</div>`,
    );
    el.onclick = async (e) => {
      const b = e.target.closest('[data-dest]');
      if (!b) return;
      try {
        await add(b.dataset.dest, content);
        closeDialog();
      } catch (error) {
        notify(error.message);
      }
    };
  }
  function bibleDialog() {
    const destination = active;
    const el = dialog(
      'Adicionar versículo',
      `<form id="depBibleForm"><label>Referência bíblica<input id="depRef" placeholder="Ex.: João 3:16-18" autocomplete="off" required></label><label>Versão<select id="depVersion"><option value="acf">ACF</option><option value="aa">AA</option><option value="nvi">NVI</option></select></label><p class="dep-dialog-note">O texto será salvo no repertório sem alterar a projeção.</p><p class="dep-error" role="alert" hidden></p><div class="dep-dialog-foot"><button type="button" data-cancel>Cancelar</button><button type="submit" class="primary">${ico('plus')} Adicionar</button></div></form>`,
    );
    el.querySelector('[data-cancel]').onclick = closeDialog;
    el.querySelector('#depBibleForm').onsubmit = async (e) => {
      e.preventDefault();
      const button = el.querySelector('[type=submit]'),
        err = el.querySelector('.dep-error');
      button.disabled = true;
      err.hidden = true;
      try {
        const entry = await H.bible.departmentReference(
          el.querySelector('#depRef').value,
          el.querySelector('#depVersion').value,
        );
        if (modal === el && (await add(destination, entry))) closeDialog();
      } catch (error) {
        err.textContent = error.message || 'Não foi possível consultar a Bíblia.';
        err.hidden = false;
      } finally {
        button.disabled = false;
      }
    };
    try {
      const v = H.ls?.get('bver', 'acf');
      if (['acf', 'aa', 'nvi'].includes(v)) el.querySelector('#depVersion').value = v;
    } catch (_) {}
    el.querySelector('#depRef').focus();
  }
  function clearGuide() {
    document.getElementById('depGuide')?.remove();
    pending = null;
  }
  function source(type) {
    clearGuide();
    const target = { harpa: 'harpa', internet: 'internet', song: 'louvores' }[type];
    pending = { id: active, type };
    tab(target);
    const pane = document.getElementById('pane-' + target);
    if (!pane) {
      clearGuide();
      return;
    }
    const guide = document.createElement('div');
    guide.id = 'depGuide';
    guide.className = 'dep-guide';
    guide.innerHTML = `<div><strong>Adicionar a ${esc(group(active)[2])}</strong><span>Selecione um hino com letra disponível e clique em “Adicionar ao roteiro” no painel lateral.</span></div><button type="button" data-back>Voltar</button>`;
    guide.querySelector('[data-back]').onclick = () => {
      clearGuide();
      tab('departamentos');
    };
    pane.prepend(guide);
  }
  async function changeRow(groupId, id, action) {
    db = await H.repertoire.update((current) => {
      const items = current[groupId];
      const index = items.findIndex((x) => x.id === id);
      if (index < 0) return current;
      if (action === 'remove') items.splice(index, 1);
      else {
        const to = index + (action === 'up' ? -1 : 1);
        if (to >= 0 && to < items.length) [items[index], items[to]] = [items[to], items[index]];
      }
      return current;
    });
    render();
  }
  async function handleAction(button) {
    if (button.dataset.file === 'export') {
      const file = await H.repertoire.exportFile();
      H.download('ad-kasper-roteiros.json', JSON.stringify(file, null, 2));
      return;
    }
    if (button.dataset.file === 'import') {
      H.pickFile('.json,application/json', async (file) => {
        try {
          db = await H.repertoire.importFile(JSON.parse(await file.text()));
          render();
          notify('Roteiros importados. Itens repetidos foram preservados uma única vez.');
        } catch (error) {
          notify(error.message);
        }
      });
      return;
    }
    if (button.dataset.group) {
      active = button.dataset.group;
      selected = null;
      filter = 'all';
      render();
      return;
    }
    if (button.dataset.add) {
      if (button.dataset.add === 'bible') bibleDialog();
      else source(button.dataset.add);
      return;
    }
    const id = button.closest('[data-item]')?.dataset.item;
    const entry = db[active].find((x) => x.id === id);
    if (!entry) return;
    const action = button.dataset.act;
    if (action === 'select' || action === 'project') return showItem(entry, action === 'project');
    if (action === 'remove' && !confirm('Remover “' + entry.title + '” deste roteiro?')) return;
    await changeRow(active, id, action);
  }
  root.addEventListener('click', (event) => {
    const button = event.target.closest('button');
    if (button) handleAction(button).catch((error) => notify(error.message));
  });
  root.addEventListener('change', (e) => {
    if (e.target.id === 'depFilter') {
      filter = e.target.value;
      render();
    }
  });
  document.getElementById('tabs')?.addEventListener('click', (e) => {
    const b = e.target.closest('[data-tab]');
    if (!b) return;
    const target = { harpa: 'harpa', internet: 'internet', song: 'louvores' }[pending?.type];
    if (pending && b.dataset.tab !== target) clearGuide();
    if (b.dataset.tab === 'departamentos') render();
  });
  H.rail.registerAction('dep-add', {
    label: 'Adicionar ao roteiro',
    available: (options) => options.slides?.length && H.repertoire.typeOf(options),
    async run(options) {
      try {
        const type = options.source === 'internet' ? 'internet' : H.repertoire.typeOf(options);
        const content =
          type === 'bible'
            ? H.bible.departmentSelection()
            : {
                type,
                title: options.title,
                sub: options.sub,
                slides: options.slides,
                sourceId: options.id,
              };
        if (!db) {
          notify('Os roteiros ainda estão carregando.');
          return;
        }
        if (pending?.type !== type) {
          askGroup(content);
          return;
        }
        await add(pending.id, content);
        clearGuide();
        tab('departamentos');
      } catch (error) {
        notify(error.message);
      }
    },
  });
  // Os atalhos globais (inclusive ESC) não podem mudar a saída enquanto o formulário está aberto.
  document.addEventListener(
    'keydown',
    (e) => {
      if (!modal) return;
      e.stopImmediatePropagation();
      if (e.key === 'Escape') {
        e.preventDefault();
        closeDialog();
      }
    },
    true,
  );
  H.repertoire.onExternalChange(reload);
  reload();
  // Resumo para o cartão "Roteiro" do painel: itens reais do roteiro ativo.
  H.departamentos = {
    render, add,
    summary() { return db ? { id: active, name: group(active)[1], short: group(active)[2], items: db[active].map((x) => ({ id: x.id, title: x.title, type: x.type })) } : null; },
    show(id, project = false) { const entry = db && db[active].find((x) => x.id === id); if (entry) showItem(entry, project); },
  };
})();
