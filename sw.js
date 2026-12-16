// Gerado por tools/release.py a partir dos arquivos reais da edição.
const FILES = {
  "index.html": "43e8358308e018e6fe4fb0d53a79bf14cd7aa516c06e36c5eb5d2a792a5f7e5b",
  "projetor.html": "8c898d40d30c8049a80e56f52cbc076746bc9201dc3b96006a9a57f309768a55",
  "config.js": "1ddb426f277fe256c6e58ec526d988d0c2221c4dd502b4698aa45239f6278f58",
  "style.css": "927a099bcba26772d69da6178be085b8cd143ae50a406325aea37ef4345a75db",
  "departamentos.css": "033f62899b7ebf8d052fb288c1c5b7a42ce6224bb8647d1eedaabe1e5d383b4a",
  "dados/harpa.js": "2e26aafae74c4958221bbbe204f49caef5b61e231b59515d2b99e1fd24ed7e9c",
  "dados/harpa-modelo.json": "96006bb6f7d788a0683ee8a69ca1fe25189015e732cf9439d725d90f148f1e15",
  "css/operator.css": "ca0c70974de8d07eaf8ab27b60ecb6a06e3c8f676ac079da886eaf4c3d6902df",
  "css/stage.css": "b1b8618b7e0683cb0abbfff19c2e63d742f50f31f351c251dd7137bbdc2a7c93",
  "css/voice.css": "612e87f2b188665346f7bb7db72d067c79e2a72f402062f643814955172c143f",
  "js/app.js": "4b3063393a6022a333ddff89e75953e22b0bdc3490a6ba0a502513756693266f",
  "js/auto.js": "9df2e3c5faeb6353341cb6d2dc158ad27b9ebaba24130d6373251f0e8d74580f",
  "js/bible.js": "414d7743af0449ff2ae9b20ef0f287f4a098ec8874abef9aa0b466088379d836",
  "js/catalog.js": "7ee4242f9962cbb8fbe2f32288b78441f46456414ec63cb1fc9dad4989ad988b",
  "js/departamentos.js": "47780f15412ad1102f2dfce2e19240fa1a65a705e0bc4b4f673aead3dc2ed9dc",
  "js/desktop-link.js": "1a774670f54358b6467fd4d1239a5702a604c83a38ca78736ab135ed0244435b",
  "js/harpa.js": "b56b2f5ed7bad783b972e1ef7dfa6d6d247fbcd6ea77fdf0763d8ea589aafc3c",
  "js/internet.js": "c9f691ee3ee853927a83e642d5ab3a10b4938464abce392e2742cc12904591c1",
  "js/library.js": "90c473fea758f470affb96eb0e32fca48ac9c9b3a3e644f7f35ce893e89b88fc",
  "js/offline.js": "54a72f5fed7051f193f45fd16594ecd8fbc082b70b3e314d4ff258a4ce3f41b5",
  "js/projection.js": "5a36d6dbc7f36a5b08d2d97e885eecb85a6eb119cce10564bc60c580a3b5acb6",
  "js/projetor.js": "459703667f57a2327fffb0afd5a5a97c3aee1a30bf65cdae6a01184f90840b09",
  "js/render.js": "98b15eb0d7d8c6a7f48ae5497820c69cd81dec23485e553e5999d74387de39d1",
  "js/repertoire.js": "aafcff9a6c36777c0d643b9d078a8ba0f514a74dd76f6e6b4cd2c42d56bcdec4",
  "js/songs.js": "9fc118fbb0e86bf466d4253261b4ffd89d4648098f64940697f704a6c4ecd917",
  "js/storage.js": "4d7b07fea15aa7cfe2fcaeee28d0ffa890cca8be89694fb3437c13d4a2881ecf",
  "js/voice-audio.js": "1ca1bceb9b109488f8187548ff2be1c0f71f58d05b48ea3c11ac20cbbf6809f9",
  "js/voice-follow.js": "8674cb31473ab32bf7c72293a5440cf9ba734eb02a581d155b2e926e276a3fcf",
  "js/voice-nlu.js": "1cab2c4553cb188e398cf8a175baee075cc5e3b7aca913af985341a71e3e8634",
  "js/voice-profile.js": "27e98fef6fa03a534e5fcd6d127d213c915824941a15bd53cefb10a0ef91e8bd",
  "js/voice-speech.js": "92d5e8ab0e17a94ee4eed46a7b34856fd29ddd328179afe7efacb850b787628b",
  "js/voice.js": "ae42cd464bf49d872d73198f887f65c195fbea61156dd7ae257eb93e387a8451",
  "js/wallpaper.js": "d7cb36140c4108e52ee2c15e91b147384419295abc5e70af613196aae3c72ba7"
};
const PREFIX = 'ad-kasper-shell:' + self.registration.scope + ':';
const CACHE = PREFIX + 'a90b1186f2d2575bfd';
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
