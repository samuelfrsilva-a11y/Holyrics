// Gerado por tools/release.py a partir dos arquivos reais da edição.
const FILES = {
  "index.html": "20a04fbd878cc5160bb8c857509c158fa481f6fc0604d1610d41d1cf6ca1582b",
  "projetor.html": "3ffa0b15ab4c96c9dd8c8f53323d8ef651ef690e4ab08f8f24315eab612fd20a",
  "config.js": "1ddb426f277fe256c6e58ec526d988d0c2221c4dd502b4698aa45239f6278f58",
  "style.css": "4f41771a91b5a61f4572fae2f9ae15e61f9858b44428285263015912ef2cf772",
  "departamentos.css": "033f62899b7ebf8d052fb288c1c5b7a42ce6224bb8647d1eedaabe1e5d383b4a",
  "dados/harpa.js": "2e26aafae74c4958221bbbe204f49caef5b61e231b59515d2b99e1fd24ed7e9c",
  "dados/harpa-modelo.json": "96006bb6f7d788a0683ee8a69ca1fe25189015e732cf9439d725d90f148f1e15",
  "dados/fundos.js": "b49663a96dcbcee9c9d0dca1765c28334c0f0cea5fc69c4f30fc2fe86709b541",
  "css/design.css": "a7fefb1140604a5005a1d167cd14bc519a69dd7141f098b9dbe42663e1a21656",
  "css/operator.css": "ca0c70974de8d07eaf8ab27b60ecb6a06e3c8f676ac079da886eaf4c3d6902df",
  "css/stage.css": "b1b8618b7e0683cb0abbfff19c2e63d742f50f31f351c251dd7137bbdc2a7c93",
  "css/voice.css": "493124a5e5f7b6412b9b3ddc1dada573d77f7c13ab73897ddd9460a457d418bb",
  "js/app.js": "9e2c7a52e41a9cfc43a94db73f5630a90fe0b321a3d324f41d28d85437110324",
  "js/auto.js": "3cb7f33be442bf465135def91eaa162c1ce96be5f81abbf6d1bfcb77f6738ad6",
  "js/bible.js": "c4903fd32f2a352dc9d4a0b2ba0f8b62d90793124c7891f2c7a2aa55bd68ea74",
  "js/catalog.js": "7ee4242f9962cbb8fbe2f32288b78441f46456414ec63cb1fc9dad4989ad988b",
  "js/departamentos.js": "00deb689e252de79550a38f6543fe1f7d01bf6793a2837d165bbeef177722f29",
  "js/desktop-link.js": "1a774670f54358b6467fd4d1239a5702a604c83a38ca78736ab135ed0244435b",
  "js/display.js": "c893089a481600694d3351a5df6bcd4d6739c15205b3e4afa9ee2fd03949ca82",
  "js/harpa.js": "b56b2f5ed7bad783b972e1ef7dfa6d6d247fbcd6ea77fdf0763d8ea589aafc3c",
  "js/internet.js": "c9f691ee3ee853927a83e642d5ab3a10b4938464abce392e2742cc12904591c1",
  "js/layout.js": "d501cb4c895d8acdb7dc36b0ae42c14892c8c57c31ee24facaca1030e4835212",
  "js/library.js": "dd26a7edc661f5f2c58bf5ccd8c760536da8850b8412c977ffefba4b24f5967d",
  "js/offline.js": "5a134f0e23aad9c2699e937d0d50c2e787ec181a31a8acc70050ca236edca07a",
  "js/projection.js": "3e5304b317177ba0bb37bf2a8c1c57e60bd276f589500f0395812c86086f019a",
  "js/projetor.js": "89bcfacf67e7e8bf477a9d9355e86aba066c4b06ee1db9bbe58b445e57e42e0e",
  "js/render.js": "384bb2d7a2263b7553058fcee11fb27a18e544f961b6a5c778e98ee8112243bb",
  "js/repertoire.js": "aafcff9a6c36777c0d643b9d078a8ba0f514a74dd76f6e6b4cd2c42d56bcdec4",
  "js/songs.js": "9fc118fbb0e86bf466d4253261b4ffd89d4648098f64940697f704a6c4ecd917",
  "js/storage.js": "6904464291beba28c0daa20eb76afb54ce1b6520458ca77b230c74490000e3d6",
  "js/voice-adapt.js": "46feaa3600067de3dd49482bd99b04a8c84279e89357c1b08f3512de29b48d4a",
  "js/voice-audio.js": "19bd6c552f0c90ea8bbaa541ff151a12390e839cb664ea81fe5c5a73a0296d5b",
  "js/voice-follow.js": "445db73132c5b394f5a156ae2fd9f634d100a5807e65a008049c3ad65afebe01",
  "js/voice-learn.js": "98fca098253f8503abedf438bf63163e9a555a2138d27730ca1cba1acb951c68",
  "js/voice-nlu.js": "adff815cf2550989996cd79e42757c3de6324978aa1019e622923b2d51b5fc57",
  "js/voice-speech.js": "64dcb93911bac552d9cbea83f5c72e49a28822a40e11ae8b3fbffe3cd514dafc",
  "js/voice.js": "9a2aef9dd0dcbadbad31714d80608e08696e25985d91aa6459537a3fa6cd7a0f",
  "js/wallpaper.js": "b7750db14f80804913f7c0f7db0c1423d8782807f7696fa07df342d7b8faf1c1"
};
const PREFIX = 'ad-kasper-shell:' + self.registration.scope + ':';
const CACHE = PREFIX + 'e2f5f4f0c63ec594cb';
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
// Só o iniciador do Windows pede isto (página /atualizar), no começo da sessão, quando o cache do navegador é de outra
// versão: ele atualiza o registro e ativa a versão nova na hora, em vez de esperar as páginas antigas se fecharem (com o
// Chrome fechado por inteiro elas nunca "se fechavam"). O aplicativo em si nunca manda esta mensagem.
self.addEventListener('message', event => {
  if (event.data === 'ad-kasper:ativar') self.skipWaiting();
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
