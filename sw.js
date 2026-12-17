// Gerado por tools/release.py a partir dos arquivos reais da edição.
const FILES = {
  "index.html": "22bfee4d413eab06df3a0ea417a8bf52bba9f2d3db74b520fa7c0851f46c3ea6",
  "projetor.html": "3ffa0b15ab4c96c9dd8c8f53323d8ef651ef690e4ab08f8f24315eab612fd20a",
  "config.js": "1ddb426f277fe256c6e58ec526d988d0c2221c4dd502b4698aa45239f6278f58",
  "style.css": "927a099bcba26772d69da6178be085b8cd143ae50a406325aea37ef4345a75db",
  "departamentos.css": "033f62899b7ebf8d052fb288c1c5b7a42ce6224bb8647d1eedaabe1e5d383b4a",
  "dados/harpa.js": "2e26aafae74c4958221bbbe204f49caef5b61e231b59515d2b99e1fd24ed7e9c",
  "dados/harpa-modelo.json": "96006bb6f7d788a0683ee8a69ca1fe25189015e732cf9439d725d90f148f1e15",
  "dados/fundos.js": "b49663a96dcbcee9c9d0dca1765c28334c0f0cea5fc69c4f30fc2fe86709b541",
  "css/design.css": "a7fefb1140604a5005a1d167cd14bc519a69dd7141f098b9dbe42663e1a21656",
  "css/operator.css": "ca0c70974de8d07eaf8ab27b60ecb6a06e3c8f676ac079da886eaf4c3d6902df",
  "css/stage.css": "b1b8618b7e0683cb0abbfff19c2e63d742f50f31f351c251dd7137bbdc2a7c93",
  "css/voice.css": "612e87f2b188665346f7bb7db72d067c79e2a72f402062f643814955172c143f",
  "js/app.js": "a7cf2a0d873e981eb4cc50c9ad8b4911d67f6618cf75f8567b8223e705f59a00",
  "js/auto.js": "9df2e3c5faeb6353341cb6d2dc158ad27b9ebaba24130d6373251f0e8d74580f",
  "js/bible.js": "c4903fd32f2a352dc9d4a0b2ba0f8b62d90793124c7891f2c7a2aa55bd68ea74",
  "js/catalog.js": "7ee4242f9962cbb8fbe2f32288b78441f46456414ec63cb1fc9dad4989ad988b",
  "js/departamentos.js": "00deb689e252de79550a38f6543fe1f7d01bf6793a2837d165bbeef177722f29",
  "js/desktop-link.js": "1a774670f54358b6467fd4d1239a5702a604c83a38ca78736ab135ed0244435b",
  "js/harpa.js": "b56b2f5ed7bad783b972e1ef7dfa6d6d247fbcd6ea77fdf0763d8ea589aafc3c",
  "js/internet.js": "c9f691ee3ee853927a83e642d5ab3a10b4938464abce392e2742cc12904591c1",
  "js/layout.js": "d501cb4c895d8acdb7dc36b0ae42c14892c8c57c31ee24facaca1030e4835212",
  "js/library.js": "dd26a7edc661f5f2c58bf5ccd8c760536da8850b8412c977ffefba4b24f5967d",
  "js/offline.js": "5a134f0e23aad9c2699e937d0d50c2e787ec181a31a8acc70050ca236edca07a",
  "js/projection.js": "f822e3854ae8dd871078371a58e566faeb597c0746cf1d20ff795554d0b016da",
  "js/projetor.js": "1cc36766bd1f5f7319c3811b7502e5648511a25e63c48662132111966658134f",
  "js/render.js": "384bb2d7a2263b7553058fcee11fb27a18e544f961b6a5c778e98ee8112243bb",
  "js/repertoire.js": "aafcff9a6c36777c0d643b9d078a8ba0f514a74dd76f6e6b4cd2c42d56bcdec4",
  "js/songs.js": "9fc118fbb0e86bf466d4253261b4ffd89d4648098f64940697f704a6c4ecd917",
  "js/storage.js": "6904464291beba28c0daa20eb76afb54ce1b6520458ca77b230c74490000e3d6",
  "js/voice-audio.js": "19bd6c552f0c90ea8bbaa541ff151a12390e839cb664ea81fe5c5a73a0296d5b",
  "js/voice-follow.js": "ce91310418968f8f4d4ffb0b4e9e537b19fc2ae680947d16ea1561a984d327ee",
  "js/voice-nlu.js": "4db64b883c94a5107593e137e65aa9c9e84180f088253a6e8a3a800e20374853",
  "js/voice-profile.js": "27e98fef6fa03a534e5fcd6d127d213c915824941a15bd53cefb10a0ef91e8bd",
  "js/voice-speech.js": "64dcb93911bac552d9cbea83f5c72e49a28822a40e11ae8b3fbffe3cd514dafc",
  "js/voice.js": "ce84bee5cce895cfd4160adcd6cab1c4e958bf0c3e599edd986ab68c7c202002",
  "js/wallpaper.js": "ac36f90958336d9b4f1610dd45d285c1947738143a00de1d14a67fb09bf45681"
};
const PREFIX = 'ad-kasper-shell:' + self.registration.scope + ':';
const CACHE = PREFIX + '24fe2fe612121f6a35';
const ROOT = self.registration.scope;
const urls = new Map(Object.entries(FILES).map(([path, hash]) => [new URL(path, ROOT).href, hash]));

self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    await Promise.all([...urls].map(async ([url, hash]) => {
      const response = await fetch(url, {cache:'reload'});
      if (!response.ok) throw new Error('Arquivo indisponível: ' + url);
      const digest = await crypto.subtle.digest('SHA-256', await response.clone().arrayBuffer());
      const actual = Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2,'0')).join('');
      if (actual !== hash) throw new Error('Publicação incompleta: ' + url);
      // Alguns hosts canonizam index.html. Uma navegação offline também precisa
      // poder consumir a resposta com o modo de redirecionamento manual.
      const asset = response.redirected
        ? new Response(response.body, {status: response.status, headers: response.headers})
        : response;
      await cache.put(url, asset);
    }));
  })());
});
self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    const stale = (await caches.keys()).filter(name => name.startsWith(PREFIX) && name !== CACHE);
    await Promise.all(stale.map(name => caches.delete(name)));
    await self.clients.claim();
  })());
});
self.addEventListener('fetch', event => {
  if (event.request.method !== 'GET') return;
  const url = new URL(event.request.url);
  url.search = ''; url.hash = '';
  if (url.href === ROOT) url.pathname += 'index.html';
  if (!urls.has(url.href)) return;
  event.respondWith((async () => {
    const cached = await (await caches.open(CACHE)).match(url.href);
    return cached || fetch(event.request);
  })());
});
