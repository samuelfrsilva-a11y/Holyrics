// VERSÃO CORRIGIDA de verificar-voz.cjs (o original continua intacto ao lado). Única mudança: a definição de "linha" mais abaixo.
// AD Kasper 11 | Teste de regressão sem microfone. Requer Node.js 18 ou mais recente.
// Execute na raiz de uma cópia de confiança do projeto, com o acervo da igreja.
// node caminho/verificar-voz.cjs [caminho-da-raiz] [--acervo]
// Saída 0 = cenários passaram, 1 = violação, 2 = ambiente/estrutura incompatível.
// O script não altera o projeto. Mede as decisões de navegação com transcrições e relógio simulados. Não testa a
// interface gráfica, a acústica, o interpretador de comandos ou a latência de um serviço de voz.

'use strict';
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const args = process.argv.slice(2);
const root = path.resolve(args.find(a => !a.startsWith('--')) || '.');
const nothing = () => {};
const H = {};
const ui = {};
let mic;
class TestSpeech {
  constructor() { this.results = []; }
  start() { mic = this; this.onstart?.(); }
  abort() { if (mic === this) mic = undefined; }
}
// Relógio determinístico para pausas, fala lenta e entrega irregular de resultados.
// A frequência de entrega é simulada. O teste não gera som nem identifica quem fala.
let nowMs = 100000, serial = 0;
const timers = new Map();
function schedule(cb, ms, period, args) {
  const id = ++serial;
  timers.set(id, {cb, due: nowMs + Math.max(0, Number(ms) || 0), period, args});
  return id;
}
function wait(ms) {
  const end = nowMs + ms;
  let calls = 0;
  while (true) {
    let selected = null, at = Infinity;
    for (const [key, task] of timers) {
      if (task.due <= end && task.due < at) { selected = key; at = task.due; }
    }
    if (selected === null) break;
    assert.ok(++calls < 20000, 'Excesso de callbacks no relógio de teste');
    nowMs = at;
    const task = timers.get(selected);
    if (task.period) task.due += task.period;
    else timers.delete(selected);
    task.cb(...task.args);
  }
  nowMs = end;
}
class SimDate extends Date {
  constructor(...a) { super(...(a.length ? a : [SimDate.now()])); }
  static now() { return 1800000000000 + nowMs; }
}
const clock = {
  performance: { now: () => nowMs }, Date: SimDate,
  setTimeout: (cb, ms, ...args) => schedule(cb, ms, 0, args),
  clearTimeout: id => timers.delete(id),
  setInterval: (cb, ms, ...args) => schedule(cb, ms, Math.max(1, Number(ms) || 1), args),
  clearInterval: id => timers.delete(id)
};
const ctx = vm.createContext({
  window: { ...clock, H, SpeechRecognition: TestSpeech, webkitSpeechRecognition: TestSpeech },
  console: { ...console, error: (...a) => { throw new Error(a.join(' ')); } },
  navigator: {}, ...clock,
  document: {
    addEventListener: nothing, querySelectorAll: () => [],
    querySelector: q => ['#railHead', '#railList'].includes(q) ? ui : null
  },
  localStorage: { getItem: () => null, setItem: nothing },

});
function load(name) {
  const source = fs.readFileSync(path.join(root, name), 'utf8');
  vm.runInContext(source, ctx, { filename: name });
}

let slides, uid = 0, song, idx, actions;
const listeners = new Map();
async function init() {
  for (const f of ['dados/harpa.js', 'js/storage.js', 'js/library.js', 'js/harpa.js']) load(f);
  // Preserva o conversor real de hinos e H.buildSlides. Substitui a montagem do DOM.
  H.idb.get = async () => null;
  H.library = (_, opts) => opts;
  H.state = { style: { repeatChorus: true }, screen: 'normal', slide: null };
  H.on = (name, callback) => {
    if (!listeners.has(name)) listeners.set(name, new Set());
    listeners.get(name).add(callback);
  };
  H.emit = (name, ...a) => { for (const fn of listeners.get(name) || []) fn(...a); };
  H.toast = nothing;
  H.rail = {
    meta: () => ({ uid, idx, end: idx, id: 'harpa:' + song, source: 'harpa', kind: 'song', count: slides.length, slides }),
    go(i) {
      assert.ok(slides[i], 'Índice fora do hino');
      idx = i;
      actions.push(i);
      H.state.slide = slides[i];
      H.live = H.rail.meta();
      H.emit('slide', H.state.slide);
    }
  };
  H.clear = () => { H.state.slide = null; actions.push('fim'); H.emit('clear'); };
  for (const f of ['js/voice-adapt.js', 'js/voice-speech.js', 'js/auto.js', 'js/voice-learn.js', 'js/voice-follow.js']) load(f);
  await H.harpa.init();
  assert.ok(H.harpa.find(315), 'Use a edição com o catálogo da igreja.');
}
function open(h, at = 0) {
  H.auto.stop();
  uid++;
  song = h.numero;
  slides = H.harpa.lib.toSlides(h);
  actions = [];
  H.rail.go(at);
  actions.length = 0;
  assert.ok(H.auto.follow(true), 'Falha ao ativar o acompanhamento');
  assert.equal(actions.length, 0, 'O início já mudou a tela');
}
function say(text, final = false, repeatIndex, confidence = 0.9) {
  const results = mic.results;
  const last = results.length - 1;
  const i = repeatIndex ?? (last >= 0 && !results[last].isFinal ? last : results.length);
  results[i] = Object.assign([{ transcript: text, confidence }], { isFinal: final });
  mic.onresult({ resultIndex: i, results });
}
// CORREÇÃO DO VERIFICADOR: uma "linha" só vale se tiver uma palavra para cantar. Linhas só com pontuação (hinos 295 e 380) e
// créditos de autoria dentro da letra (hinos 15 e 33, "Autor: ...") não são cantadas, então não podem ser "a última linha".
const lines = s => s.blocks[0].text.split(/\r?\n/).filter(l => /[A-Za-zÀ-ÿ]/.test(l) && !/^\s*Autor\s*:/i.test(l));
let failures = 0;
function verify(test, ok, detail = '') {
  if (!ok) failures++;
  console.log((ok ? 'OK   ' : 'FALHA') + ' | ' + test + (detail ? ' | ' + detail : ''));
}
function want(test, expected) {
  const ok = actions.length === expected.length && expected.every((i, k) => actions[k] === i);
  verify(test, ok, 'esperado ' + JSON.stringify(expected) + ', obtido ' + JSON.stringify(actions));
}
function probe(number, count, final) {
  const h = H.harpa.find(number);
  open(h);
  const ll = lines(slides[0]);
  assert.ok(count < ll.length);
  say(ll.slice(0, count).join(' '), final);
  want('Harpa ' + number + ', ' + count + '/' + ll.length + ' linhas, ' + (final ? 'final' : 'parcial'), []);
}
function incremental(number) {
  open(H.harpa.find(number));
  const ll = lines(slides[0]);
  for (let n = 1; n < ll.length; n++) say(ll.slice(0, n).join(' '));
  want('Harpa ' + number + ', parciais até a penúltima linha', []);
  say(ll.join(' '), true);
  say(ll.join(' '), true, 0);
  want('Harpa ' + number + ', final completo e reenvio do mesmo índice', [1]);
}
function bible(final, complete) {
  H.auto.stop();
  // Mesmo padrão de palavras sintéticas usado em tests/test_voice.py, sem usar uma tradução real.
  const verse = v => {
    const tag = [1, 5, 11].map(k => String.fromCharCode(97 + (v * k) % 26)).join('');
    return 'aurora bonanca cascata dadiva esperanca fortaleza gloria harpa'.split(' ').map(w => w + tag).join(' ');
  };
  const verses = [verse(6), verse(7), verse(8)];
  let last = 0;
  actions = [];
  const reader = H.readAlong({
    snapshot: () => ({ last, verses, version: 'acf' }),
    advance(i) { actions.push(i); last = i; }, countElsewhere: () => 0, onChange: nothing
  });
  const sub = H.speech.subscribe(e => { if (e.type !== 'state') reader.feed(e); });
  H.speech.acquire('voice');
  reader.start();
  say(complete ? verses[0] : verses[0].split(' ').slice(0, -1).join(' '), final);
  want('Leitura sintética, ' + (complete ? '8/8' : '7/8') + ' palavras, ' + (final ? 'final' : 'parcial'), complete ? [1] : []);
  reader.stop();
  sub();
  H.speech.release('voice');
}
function rhythm() {
  console.log('Cenários com tempo simulado, sem ajustar a sensibilidade entre trechos');
  open(H.harpa.find(15));
  // Uma sessão inteira em andamento. Uma linha parcial pode sofrer revisão.
  const tempos = [110, 700, 200, 950];
  for (let slide = 0; slide < tempos.length; slide++) {
    const step = tempos[slide];
    const label = 'Harpa 15, posição ' + slide + ', intervalo ' + step + ' ms';
    const words = lines(slides[slide]).join(' ').trim().split(/\s+/);
    const prev = Array.from({length: slide}, (_, k) => k + 1);
    const penultimate = lines(slides[slide]).slice(0, -1).join(' ').trim().split(/\s+/).length;
    for (let n = 1; n < words.length; n++) {
      wait(step);
      if (n === 5) {
        say(words.slice(0, 3).join(' ') + ' exemplo provisório', false, undefined, 0.25);
        wait(80);
        say(words.slice(0, 3).join(' '));
      }
      say(words.slice(0, n).join(' '));
      if (n === penultimate) wait(3200);
    }
    wait(1800);
    want(label + ', sem a última palavra', prev);
    say(words.join(' '), true);
    wait(1000);
    want(label + ', concluído', [...prev, slide + 1]);
  }
  open(H.harpa.find(315));
  const verse = lines(slides[0]);
  say(verse.slice(0, 2).join(' '), true);
  wait(6000);
  want('Harpa 315, começo igual ao coro e pausa de 6 s', []);
  say(verse.slice(2).join(' '), true);
  wait(1000);
  want('Harpa 315, estrofe concluída em dois resultados', [1]);
  say(lines(slides[1]).join(' '), true);
  wait(1000);
  want('Harpa 315, coro realmente cantado após a estrofe', [1, 2]);
  H.auto.stop();
}
function catalog() {
  // Um ensaio independente por prefixo. Sem coros e sem o último slide, que tem regra de encerramento.
  let count = 0, early = 0, skipped = 0, full = 0;
  const hymns = new Set();
  for (const h of H.harpa.all()) {
    const list = H.harpa.lib.toSlides(h);
    for (let i = 0; i + 1 < list.length; i++) {
      const ll = lines(list[i]);
      if (list[i].label === 'Coro' || ll.length < 2) continue;
      count++;
      open(h, i);
      say(ll.slice(0, -1).join(' '));
      if (actions.length) {
        early++;
        hymns.add(h.numero);
        if (actions.length > 1 || actions[0] !== i + 1) skipped++;
      }
      open(h, i);
      say(ll.join(' '), true);
      if (actions.length === 1 && actions[0] === i + 1) full++;
    }
  }
  verify('Acervo com casos elegíveis', count > 0, H.harpa.all().length + ' hinos, ' + count + ' estrofes com slide seguinte');
  verify('Sem a última linha, nenhuma mudança', early === 0, early + '/' + count + ' antecipações em ' + hymns.size + ' hinos');
  verify('Sem pular o slide seguinte', skipped === 0, 'desvios entre as antecipações: ' + skipped);
  verify('Controle com estrofe completa', full === count, full + '/' + count + ' avanços unitários');
}
(async () => {
  await init();
  console.log('AD Kasper ' + H.VERSION + ' | índices a partir de zero | transcrições simuladas');
  console.log('Parâmetro antigo voiceSens = ' + (H.auto.cfg?.voiceSens ?? 'ausente') + ' | repetir coro ativado');
  for (const final of [false, true]) {
    probe(9, 3, final);
    probe(110, 3, final);
    probe(315, 2, final);
    bible(final, false);
  }
  bible(true, true);
  incremental(9);
  incremental(315);
  open(H.harpa.find(15));
  say(lines(slides[0]).join(' '), true);
  say(lines(slides[1]).join(' '), true);
  want('Controle da Harpa 15, primeira estrofe e coro completos', [1, 2]);
  rhythm();
  if (args.includes('--acervo')) catalog();
  H.auto.stop();
  if (typeof H.auto.setSens === 'function') {
    H.auto.setSens(0.80);
    console.log('Compatibilidade com o antigo ajuste de cobertura 0.80');
    probe(9, 3, false);
    probe(315, 2, false);
  } else {
    console.log('A API antiga de ajuste foi retirada. Valide a migração das preferências na suíte do navegador.');
  }
  H.auto.stop();
  console.log('Verificações com falha: ' + failures);
  process.exitCode = failures ? 1 : 0;
})().catch(err => { console.error(err); process.exitCode = 2; });
