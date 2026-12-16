// Coluna lateral de slides (H.rail) e biblioteca em grade (H.library).
(function () {
  const H = (window.H = window.H || {});

  // Letra "crua" -> estrofes. Blocos separados por linha em branco; [CORO] marca refrão.
  H.parseLyrics = (raw) => String(raw || '').replace(/\r/g, '').split(/\n\s*\n/).map((b) => b.trim()).filter(Boolean).map((b) => {
    const m = /^\[coro\]\s*\n?/i.exec(b);
    return m ? { text: b.slice(m[0].length).trim(), coro: true } : { text: b };
  }).filter((s) => s.text);

  H.songStanzas = song => {
    const stanzas = H.parseLyrics(song.lyrics);
    if (song.source !== 'internet') return stanzas;
    return stanzas.flatMap(stanza => {
      const lines = stanza.text.split('\n');
      const parts = [];
      for (let i = 0; i < lines.length; i += 4) {
        parts.push({...stanza, text: lines.slice(i, i + 4).join('\n')});
      }
      return parts;
    });
  };

  // Estrofes ordenadas -> slides (com rótulo e, opcionalmente, coro repetido).
  H.buildSlides = (stanzas, ref, repeat) => {
    const firstCoro = stanzas.find((s) => s.coro);
    const out = [];
    stanzas.forEach((s, i) => {
      out.push(s);
      const next = stanzas[i + 1];
      if (repeat && firstCoro && !s.coro && !(next && next.coro)) out.push(firstCoro);
    });
    const total = stanzas.filter((s) => !s.coro).length;
    let n = 0;
    return out.map((s) => ({
      label: s.coro ? 'Coro' : `Estrofe ${++n} de ${total}`,
      blocks: [{ text: s.text, ref }],
    }));
  };

  // ---------- Coluna lateral: lista de slides do item atual (versículos, estrofes…) ----------
  function makeRail() {
    const head = H.$('#railHead'), list = H.$('#railList');
    let o = {}, slides = [], idx = -1, sel = [-1, -1], uid = 0, pending = false;
    const panelId = Math.random().toString(36).slice(2);
    const clamp = (i) => Math.max(0, Math.min(slides.length - 1, i));
    const paint = () => {
      H.$$('.slide', list).forEach((r, j) => r.classList.toggle('on', j >= sel[0] && j <= sel[1]));
      const c = H.$('.slide.on', list);
      if (c) c.scrollIntoView({ block: 'nearest' });
    };
    const fire = () => { if (o.onGo) o.onGo(sel[0], sel[1]); };
    // A prévia mostra o que o próximo "Projetar" enviaria: a seleção pendente ou o primeiro slide do item.
    const touch = () => H.emit('preview');
    const chosen = () => (sel[0] === sel[1] || !o.range ? slides[sel[0]] : o.range(sel[0], sel[1]));

    const extraActions = new Map();
    const api = {
      registerAction(name, action) { extraActions.set(name, action); },
      get index() { return idx; },
      show(opts) {
        o = opts; slides = opts.slides || []; idx = -1; sel = [-1, -1]; uid++; pending = false;
        const buttons = [...extraActions].filter(([, action]) => action.available(o)).map(([id, action]) =>
          `<button type="button" data-a="${H.esc(id)}">${H.ico('plus')}${H.esc(action.label)}</button>`).join('');
        head.innerHTML = `<div class="rail-title">${H.esc(o.title)}</div><div class="rail-sub"><span>${H.esc(o.sub || '')}</span><span class="rail-total"></span></div>
          <div class="rail-actions"><button class="primary" data-a="proj" ${slides.length ? '' : 'disabled'}>${H.ico('play')}Projetar</button>${o.actions || ''}${buttons}</div>`;
        list.innerHTML = slides.map((s, i) => {
          const t = H.esc(s.blocks[0].text);
          return s.rail != null
            ? `<div class="slide num" role="button" tabindex="0" data-i="${i}"><b>${H.esc(s.rail)}</b><span>${t}</span><em class="dur"></em></div>`
            : `<div class="slide" role="button" tabindex="0" data-i="${i}"><small>${H.esc(s.label || '')}</small><div>${t}</div><em class="dur"></em></div>`;
        }).join('') || '<div class="empty"><p>Sem conteúdo.</p></div>';
        list.scrollTop = 0;
        api.durations();
        H.emit('rail');
        touch();
      },
      hasPending: () => pending,
      // Slide que o "Projetar" enviaria agora, ou null quando a saída já mostra a seleção.
      staged() {
        if (!slides.length) return null;
        if (pending) return chosen() || null;
        // Na Bíblia, abrir um capítulo não escolhe versículo: só a seleção explícita vira prévia.
        return idx < 0 && o.id !== 'bible' ? slides[0] : null;
      },
      // Mesmo comportamento do botão Projetar do cabeçalho: devolve false se não há item preparado.
      project() {
        if (!slides.length || (idx < 0 && !pending && o.id === 'bible')) return false;
        if (pending) api.step(1); else api.go(idx < 0 ? 0 : idx);
        return true;
      },
      runAction(name) {
        const action = extraActions.get(name);
        if (!action || !slides.length || !action.available(o)) return false;
        action.run(o);
        return true;
      },
      // Dados do item atual (usados pela projeção automática). uid muda a cada show().
      meta() { return { uid: panelId + ':' + uid, id: o.id, kind: o.kind || 'song', source: o.source || String(o.id || '').split(':')[0], title: o.title || '', slides, count: slides.length, idx, end: sel[1] }; },
      // Mostra a estimativa de tempo de cada slide e o total.
      durations() {
        if (!H.auto || !H.auto.eligible(api.meta())) return;
        const kind = o.kind || 'song';
        let total = 0;
        slides.forEach((s, i) => {
          const d = H.auto.estimate(s, kind, o.id);
          total += d;
          const el = H.$(`.slide[data-i="${i}"] .dur`, list);
          if (el) el.textContent = Math.round(d) + ' s';
        });
        const t = H.$('.rail-total', head);
        if (t) t.textContent = slides.length ? '~' + H.auto.fmt(total) : '';
      },
      go(i) {
        if (!slides.length) return;
        idx = clamp(i); sel = [idx, idx]; pending = false; paint();
        H.project(slides[idx], api.meta()); fire();
      },
      goRange(a, b) {
        if (!slides.length) return;
        a = clamp(a); b = clamp(b); idx = a; sel = [a, b]; pending = false; paint();
        H.project(a === b || !o.range ? slides[a] : o.range(a, b), api.meta()); fire();
      },
      mark(a, b = a) { idx = a; sel = [a, b]; paint(); },
      // Seleciona sem projetar: o próximo "Próximo" ou "Projetar" mostra a seleção.
      arm(a, b = a) { a = clamp(a); b = clamp(b); idx = a; sel = [a, b]; pending = true; paint(); touch(); },
      step(d) {
        if (!slides.length) return;
        if (pending) { if (sel[0] === sel[1]) api.go(sel[0]); else api.goRange(sel[0], sel[1]); return; }
        if (idx < 0) { if (d > 0) api.go(0); return; }
        const n = d > 0 ? sel[1] + 1 : sel[0] - 1;
        if (n >= 0 && n < slides.length) api.go(n); else if (o.edge) o.edge(d);
      },
      clear() {
        o = {}; slides = []; idx = -1; sel = [-1, -1]; uid++; pending = false;
        head.innerHTML = '<div class="rail-title">Slides</div><div class="rail-sub">Versículos e estrofes do item escolhido</div>';
        list.innerHTML = `<div class="empty">${H.ico('book')}<p>Escolha um versículo, hino ou louvor.</p></div>`;
        if (H.emit) { H.emit('rail'); touch(); }
      },
    };

    list.onkeydown = (e) => {
      if (e.target.matches('.slide') && ['Enter', ' '].includes(e.key)) { e.preventDefault(); e.target.click(); }
    };
    list.onclick = (e) => {
      const r = e.target.closest('.slide'); if (!r) return;
      const i = +r.dataset.i;
      if (e.shiftKey && o.range && idx >= 0) api.goRange(Math.min(idx, i), Math.max(idx, i)); else api.go(i);
    };
    head.onclick = (e) => {
      const b = e.target.closest('button'); if (!b) return;
      if (b.dataset.a === 'proj') api.project();
      else if (extraActions.has(b.dataset.a)) extraActions.get(b.dataset.a).run(o);
      else if (o.onAction) o.onAction(b.dataset.a);
    };
    api.clear();
    return api;
  }
  H.rail = makeRail();

  // ---------- Busca da biblioteca ----------
  // Ignora acentos, pontuação e quebras de linha: "meu jesus maravilhoso" acha "Meu Jesus, maravilhoso".
  const searchKey = (s) => H.norm(s).replace(/[^a-z0-9]+/g, ' ').trim();
  // A letra normalizada fica guardada por item para não refazer o trabalho a cada tecla.
  const textKeys = new WeakMap();
  const textKey = (i) => {
    if (!i.text) return '';
    const owner = i.data && typeof i.data === 'object' ? i.data : null;
    const hit = owner && textKeys.get(owner);
    if (hit && hit.raw === i.text) return hit.key;
    const key = searchKey(i.text);
    if (owner) textKeys.set(owner, { raw: i.text, key });
    return key;
  };

  // ---------- Biblioteca em grade (Harpa, Louvores) ----------
  // o = { placeholder, min, items(), tile(item), chips:[{id,label,pick(items)}], toSlides(data),
  //       actions(it), onAction(a,it), onSelect(it), tools(el) }
  H.library = (root, o) => {
    root.innerHTML = `<div class="toolbar"><label class="field grow">${H.ico('search')}<input class="lib-q" placeholder="${H.esc(o.placeholder)}" autocomplete="off"></label><div class="lib-tools"></div></div>
      <div class="chipbar"></div><div class="tiles lib-list" style="--tw:${o.min || 132}px"></div>`;
    const q = H.$('.lib-q', root), list = H.$('.lib-list', root), tools = H.$('.lib-tools', root), bar = H.$('.chipbar', root);
    let sel = null, chip = o.chips ? o.chips[0].id : null;
    if (o.tools) o.tools(tools);

    const view = () => {
      const all = o.items(), t = searchKey(q.value);
      if (t) {
        // Primeiro número, título ou autor; depois os itens que têm o trecho na letra.
        const items = [], byText = [];
        for (const i of all) {
          if (searchKey(i.search || i.label).includes(t)) items.push(i);
          else if (textKey(i).includes(t)) byText.push(i);
        }
        items.sort((a, b) => (String(a.key) === t ? -1 : 0) - (String(b.key) === t ? -1 : 0));
        return { items: items.concat(byText), searching: true, total: all.length };
      }
      const c = o.chips && o.chips.find((x) => x.id === chip);
      return { items: c ? c.pick(all) : all, searching: false, total: all.length };
    };
    const paintSel = () => H.$$('.tile', list).forEach((t) => t.classList.toggle('sel', !!sel && t.dataset.k === String(sel.key)));
    const refresh = () => {
      const v = view();
      bar.innerHTML = (o.chips || []).map((c) => `<button class="chip ${c.id === chip && !v.searching ? 'on' : ''} ${v.searching ? 'dim' : ''}" data-c="${c.id}">${c.label}</button>`).join('') +
        `<span class="count">${v.items.length}${v.searching ? ' resultado(s)' : ''} · ${v.total} no total</span>`;
      list.innerHTML = v.items.map((i) => `<button class="tile ${sel && sel.key === i.key ? 'sel' : ''}" data-k="${H.esc(i.key)}" style="--tc:${i.color || '#3a4558'}" title="${H.esc(i.label)}">${o.tile(i)}</button>`).join('') ||
        (v.total === 0 && o.empty ? `<div class="empty">${H.ico('list')}<p>${o.empty}</p></div>` : `<div class="empty">${H.ico('search')}<p>Nada encontrado.</p></div>`);
    };
    const select = (key, project) => {
      const all = o.items();
      const it = all.find((i) => String(i.key) === String(key));
      if (!it) return;
      // Se o item não está na aba atual, troca para a aba que o contém.
      if (o.chips && !q.value.trim()) {
        const cur = o.chips.find((c) => c.id === chip);
        if (!cur || !cur.pick(all).includes(it)) {
          const c = o.chips.find((x) => x.pick(all).includes(it));
          if (c) { chip = c.id; refresh(); }
        }
      }
      sel = it;
      H.rail.show({
        title: it.label, sub: it.sub, slides: o.toSlides(it.data),
        source: it.data.source === 'internet' ? 'internet' : o.idPrefix, kind: o.kind || 'song', id: (o.idPrefix || 'item') + ':' + it.key,
        actions: o.actions ? o.actions(it) : '', onAction: (a) => o.onAction && o.onAction(a, sel),
      });
      if (o.onSelect) o.onSelect(it);
      paintSel();
      const el = H.$('.tile.sel', list); if (el) el.scrollIntoView({ block: 'nearest' });
      if (project) H.rail.go(0);
    };

    // Primeiro clique seleciona e prepara na coluna lateral; o segundo, no mesmo item, projeta.
    const armed = (key) => !!sel && String(sel.key) === String(key) &&
      H.rail.meta().id === (o.idPrefix || 'item') + ':' + key;
    list.onclick = (e) => { const t = e.target.closest('.tile'); if (t) select(t.dataset.k, !e.shiftKey && armed(t.dataset.k)); };
    bar.onclick = (e) => { const b = e.target.closest('[data-c]'); if (b) { chip = b.dataset.c; q.value = ''; refresh(); } };
    q.oninput = refresh;
    q.onkeydown = (e) => { if (e.key === 'Enter') { const f = view().items[0]; if (f) select(f.key, true); } };
    refresh();
    return {
      refresh, select,
      reselect() { if (sel) select(sel.key); else refresh(); },
      clearSel() { sel = null; H.rail.clear(); refresh(); },
      focus() { q.focus(); },
    };
  };
})();
