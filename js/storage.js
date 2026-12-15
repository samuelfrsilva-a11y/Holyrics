// Utilitários, armazenamento (localStorage + IndexedDB), toast e modal.
(function () {
  const H = (window.H = window.H || {});

  H.isProjectionOrigin = origin => origin === location.origin ||
    (location.protocol === 'file:' && origin === 'null');
  H.VERSION = '11.0.0-rc.1';
  H.$ = (s, r = document) => r.querySelector(s);
  H.$$ = (s, r = document) => [...r.querySelectorAll(s)];
  H.esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  // Normaliza para busca: minúsculas, sem acentos.
  H.norm = (s) => String(s ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

  H.ico = (n, c = '') => `<svg class="ico ${c}" aria-hidden="true"><use href="#i-${n}"/></svg>`;

  function storageError(error) {
    const message = error?.name === 'QuotaExceededError'
      ? 'Espaço insuficiente no navegador. Exporte seus dados e libere espaço.'
      : 'Falha ao acessar os dados locais. Confira o armazenamento do navegador.';
    H.toast?.(message);
    return new Error(message, { cause: error });
  }

  H.ls = {
    get(key, fallback, strict = false) {
      try {
        const value = localStorage.getItem('hw_' + key);
        return value === null ? fallback : JSON.parse(value);
      } catch (error) {
        if (strict) throw storageError(error);
        console.warn('Leitura local', key, error);
        return fallback;
      }
    },
    set(key, value) {
      try { localStorage.setItem('hw_' + key, JSON.stringify(value)); }
      catch (error) { throw storageError(error); }
    }
  };

  // O nome e a versão do banco mantêm os dados das instalações anteriores.
  let connection;
  function openDatabase() {
    if (!connection) connection = new Promise((resolve, reject) => {
      const request = indexedDB.open('holyrics-web', 1);
      request.onupgradeneeded = () => request.result.createObjectStore('kv');
      request.onerror = () => reject(request.error);
      request.onsuccess = () => {
        const db = request.result;
        db.onversionchange = () => { db.close(); connection = undefined; };
        resolve(db);
      };
    }).catch(error => { connection = undefined; throw error; });
    return connection;
  }

  async function transaction(mode, work) {
    try {
      const db = await openDatabase();
      return await new Promise((resolve, reject) => {
        const tx = db.transaction('kv', mode);
        let result;
        tx.oncomplete = () => resolve(result);
        tx.onabort = () => reject(tx.error || new Error('Gravação interrompida.'));
        work(tx.objectStore('kv'), value => { result = value; }, error => { tx.abort(); reject(error); });
      });
    } catch (error) {
      if (error instanceof TypeError || error.name === 'ValidationError') throw error;
      throw storageError(error);
    }
  }

  H.idb = {
    get(key) {
      return transaction('readonly', (store, done) => {
        const req = store.get(key);
        req.onsuccess = () => done(req.result);
      });
    },
    set(key, value) { return transaction('readwrite', store => store.put(value, key)); },
    del(key) { return transaction('readwrite', store => store.delete(key)); },
    update(key, change) {
      return transaction('readwrite', (store, done, fail) => {
        const req = store.get(key);
        req.onsuccess = () => {
          try {
            const value = change(req.result);
            store.put(value, key);
            done(value);
          } catch (error) { fail(error); }
        };
      });
    }
  };

  let tt;
  H.toast = (msg) => {
    const t = H.$('#toast');
    if (!t) return;
    t.textContent = msg;
    t.classList.add('on');
    clearTimeout(tt);
    tt = setTimeout(() => t.classList.remove('on'), 1800);
  };

  H.modal = {
    open(html) {
      const m = H.$('#modal');
      if (!m.classList.contains('on')) m.returnFocus = document.activeElement;
      m.innerHTML = `<div class="box" role="dialog" aria-modal="true" aria-label="Janela do operador" tabindex="-1">${html}</div>`;
      m.classList.add('on');
      m.onmousedown = (e) => { if (e.target === m) H.modal.close(); };
      document.querySelector('.app-main').inert = true;
      document.querySelector('.top').inert = true;
      document.querySelector('#tabs').inert = true;
      m.firstChild.focus();
      return m.firstChild;
    },
    close() { const m = H.$('#modal'); m.classList.remove('on'); m.innerHTML = ''; document.querySelectorAll('.app-main,.top,#tabs').forEach(el => { el.inert = false; }); m.returnFocus?.focus?.({preventScroll:true}); },
    isOpen() { return H.$('#modal').classList.contains('on'); },
  };

  H.download = (name, text) => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([text], { type: 'application/json' }));
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  };
  H.pickFile = (accept, cb) => {
    const i = document.createElement('input');
    i.type = 'file'; i.accept = accept;
    i.onchange = () => i.files[0] && cb(i.files[0]);
    i.click();
  };
})();
