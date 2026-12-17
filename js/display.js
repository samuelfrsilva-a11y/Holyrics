// Tela de projeção: o iniciador do Windows escolhe o monitor, abre a saída em tela cheia e a reconecta.
// Aqui fica só a ponte com a API local dele e a seção de configurações; fora do iniciador nada aparece.
(function () {
  const H = (window.H = window.H || {});
  const call = async (path, body) => {
    const response = await fetch('/api/display' + path, body === undefined ? { cache: 'no-store' }
      : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    return response.json();
  };
  const display = { available: false, state: null };
  let box = null, timer = null;

  display.probe = async () => {
    if (!H.desktop) return false;
    try {
      display.state = await call('');
      display.available = !!display.state.available;
    } catch { display.available = false; }
    return display.available;
  };

  // "Ver projeção": o iniciador abre a saída no monitor secundário (ou numa janela comum se houver um só).
  display.open = async () => {
    try {
      const result = await call('/open', {});
      if (!result.ok) H.toast('Não foi possível abrir a projeção: ' + (result.error || 'erro desconhecido') + '.');
      return result;
    } catch { H.toast('O iniciador não respondeu. Abra a projeção pelo navegador.'); return { ok: false }; }
  };

  const secondary = (state) => state.monitors.filter((m) => !m.primary);
  function paint() {
    if (!box || !display.state) return;
    const { state } = display, { config } = state, others = secondary(state);
    const select = box.querySelector('#dpMon');
    const options = others.map((m, i) => `<option value="${H.esc(m.id)}">${H.esc(m.label)}</option>`).join('');
    if (select.dataset.options !== options) { select.innerHTML = options || '<option value="">Nenhum monitor secundário</option>'; select.dataset.options = options; }
    select.value = state.target || '';
    select.disabled = others.length < 2;
    box.querySelector('#dpInfo').textContent = state.monitors.length < 2
      ? 'Há um monitor só. Conecte o projetor em Win + P → Estender: a projeção abre nele sozinha.'
      : `${state.monitors.length} monitores conectados. O painel fica no principal e a projeção, em tela cheia, no escolhido.`;
    box.querySelector('#dpClone').hidden = state.topology !== 'clone';
    box.querySelector('#dpAuto').checked = config.autoOpen;
    box.querySelector('#dpFull').checked = config.fullscreen;
    box.querySelector('#dpRe').checked = config.reconnect;
    box.querySelector('#dpTest').disabled = false;
  }
  async function save(change) {
    try { display.state = await call('', { ...display.state.config, ...change }); } catch { /* mantém o que está na tela */ }
    paint();
  }

  display.mountSettings = async (section) => {
    box = section; clearInterval(timer);
    if (!(await display.probe())) { box.hidden = true; return; }
    box.hidden = false;
    box.innerHTML = `<h3>Tela de projeção</h3><p class="lead" id="dpInfo"></p>
      <p id="dpClone" class="lead" hidden role="status">O Windows está em modo Duplicar: o painel apareceria no projetor.
        <button type="button" id="dpExtend">Alterar para Estender</button></p>
      <div class="fx"><label for="dpMon">Monitor de projeção</label><select id="dpMon"></select></div>
      <label class="ck"><input type="checkbox" id="dpAuto"> Abrir projeção automaticamente</label>
      <label class="ck"><input type="checkbox" id="dpFull"> Iniciar em tela cheia</label>
      <label class="ck"><input type="checkbox" id="dpRe"> Reconectar automaticamente (monitor desconectado e conectado de novo)</label>
      <div class="row-actions"><button type="button" id="dpId">Identificar monitores</button><button type="button" id="dpTest">Testar projeção</button></div>`;
    box.querySelector('#dpMon').onchange = (e) => save({ monitor: e.target.value });
    box.querySelector('#dpAuto').onchange = (e) => save({ autoOpen: e.target.checked });
    box.querySelector('#dpFull').onchange = (e) => save({ fullscreen: e.target.checked });
    box.querySelector('#dpRe').onchange = (e) => save({ reconnect: e.target.checked });
    box.querySelector('#dpId').onclick = () => call('/identify', {});
    box.querySelector('#dpExtend').onclick = () => call('/extend', {}).then(() => H.toast('Alterando para Estender…'));
    box.querySelector('#dpTest').onclick = async () => {
      const result = await display.open();
      if (result.ok) H.project({ label: 'Teste', blocks: [{ text: 'Teste de projeção', ref: result.mode === 'monitor' ? 'Monitor de projeção' : 'Janela de projeção' }] });
    };
    paint();
    timer = setInterval(async () => {
      if (!box.isConnected) { clearInterval(timer); return; }
      if (await display.probe()) paint();
    }, 4000);
  };

  H.display = display;
})();
