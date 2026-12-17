(() => {
  const label = document.getElementById('offlineStatus');
  if (!('serviceWorker' in navigator) || !/^https?:$/.test(location.protocol)) {
    label.textContent = 'Offline via HTTPS ou localhost';
    return;
  }
  const UPDATE = 'Atualização pronta · reabra após o culto';
  let registration = null;
  // Uma versão nova baixada e verificada espera a página ser reaberta. Esse aviso vale até lá: nem uma
  // instalação rápida demais para o evento nem uma oscilação da rede podem apagá-lo.
  const pending = () => !!(registration && registration.waiting && navigator.serviceWorker.controller);
  const showPending = () => { if (pending()) label.textContent = UPDATE; };
  const report = () => { label.textContent = pending() ? UPDATE : navigator.onLine ? 'Aplicativo disponível offline' : 'Operando offline'; };
  navigator.serviceWorker.register('./sw.js', { updateViaCache: 'none' }).then(reg => {
    registration = reg;
    const watch = worker => {
      worker?.addEventListener('statechange', () => {
        if (worker.state === 'redundant' && !reg.active) label.textContent = 'Offline indisponível. Reabra com internet.';
        if (worker.state === 'installed') showPending();
      });
    };
    watch(reg.installing);
    reg.addEventListener('updatefound', () => { watch(reg.installing); showPending(); });
    return navigator.serviceWorker.ready;
  }).then(() => {
    report();
    addEventListener('online', report);
    addEventListener('offline', report);
  }).catch(() => { label.textContent = 'Aplicativo offline indisponível'; });
})();
