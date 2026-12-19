"""Assistente de voz: transcrições e eventos de captura simulados entram pelo mesmo caminho da produção.

O reconhecedor do navegador é substituído por um duplo que só entrega texto (`__sr`). Todo o resto roda
de verdade: o serviço de reconhecimento, o interpretador, a validação, a execução e a janela de projeção.
Isto é teste de transcrição. A captura usa os dispositivos falsos do Chromium, e não o áudio da mesa.
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import random
import unittest
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

from test_operator import QuietServer, Server

ROOT = Path(__file__).resolve().parents[1]

# Reconhecedor simulado: mesma interface da API do navegador (eventos com resultIndex e results).
MOCK = """
(() => {
  const sr = window.__sr = { instances: [], starts: 0, active: 0, maxActive: 0, gum: 0, streams: [], contexts: [], toDestination: 0 };
  class FakeRecognition {
    constructor() { this.running = false; this.results = []; sr.instances.push(this); }
    start() {
      if (this.running) throw new DOMException('já iniciado', 'InvalidStateError');
      this.running = true; sr.starts++; sr.active++; sr.maxActive = Math.max(sr.maxActive, sr.active);
      Promise.resolve().then(() => this.onstart && this.onstart({}));
    }
    stop() { this.end(); }
    abort() { this.end(); }
    end() { if (!this.running) return; this.running = false; sr.active--; Promise.resolve().then(() => this.onend && this.onend({})); }
  }
  window.SpeechRecognition = window.webkitSpeechRecognition = FakeRecognition;
  sr.current = () => sr.instances.filter((i) => i.running).pop();
  // Uma fala = um índice. Parciais atualizam o mesmo índice; o final o fecha.
  sr.say = (text, final = true, index = null) => {
    const inst = sr.current();
    if (!inst) return false;
    const last = inst.results.length - 1;
    const i = index ?? (last >= 0 && !inst.results[last].isFinal ? last : inst.results.length);
    inst.results[i] = Object.assign([{ transcript: text, confidence: 0.9 }], { isFinal: final });
    inst.onresult && inst.onresult({ resultIndex: i, results: inst.results });
    return true;
  };
  sr.fail = (code) => { const inst = sr.current(); if (inst) { inst.onerror && inst.onerror({ error: code }); inst.end(); } };
  sr.drop = () => { const inst = sr.current(); if (inst) inst.end(); };
  // Conta capturas e garante que nenhum nó de áudio vai para as caixas de som.
  const md = navigator.mediaDevices;
  if (md && md.getUserMedia) {
    const original = md.getUserMedia.bind(md);
    md.getUserMedia = async (constraints) => { sr.gum++; const stream = await original(constraints); sr.streams.push(stream); return stream; };
  }
  const connect = AudioNode.prototype.connect;
  AudioNode.prototype.connect = function (target, ...rest) {
    if (target instanceof AudioDestinationNode) sr.toDestination++;
    return connect.call(this, target, ...rest);
  };
  const Original = window.AudioContext;
  window.AudioContext = class extends Original { constructor(...a) { super(...a); sr.contexts.push(this); } };
})();
"""

BIG = {17: {3: 26}, 18: {23: 6}, 41: {12: 59}, 42: {3: 36}, 45: {13: 13}}
CHAPTERS = {17: 42, 18: 150, 41: 24, 42: 21, 45: 16}
WORDS = ['aurora', 'bonanca', 'cascata', 'dadiva', 'esperanca', 'fortaleza', 'gloria', 'harpa']


def tag(v):
    """Sufixo que faz cada versículo de Lucas 12 ter palavras bem diferentes das do vizinho."""
    return ''.join(chr(97 + (v * k) % 26) for k in (1, 5, 11))


def verse_words(v, count=len(WORDS)):
    return ' '.join(f'{w}{tag(v)}' for w in WORDS[:count])


def nvi_words(v):
    """O versículo como a NVI o escreve no teste: três palavras trocadas em relação à ACF."""
    return ' '.join(f'{w}{tag(v)}' if i % 3 else f'nvi{w}{tag(v)}' for i, w in enumerate(WORDS))


def rich_edition(name, overrides=None):
    """Bíblia de teste com Lucas 12 (59 versículos; 40 na NVI), João 3, 1 Coríntios 13 e Salmos 23."""
    overrides = overrides or {}
    books = []
    for b in range(66):
        chapters = []
        for c in range(1, CHAPTERS.get(b, 6) + 1):
            count = BIG.get(b, {}).get(c, 8 if b == 18 else 20)
            if name == 'nvi' and (b, c) == (41, 12):
                count = 40
            verses = []
            for v in range(1, count + 1):
                text = overrides.get((name, b, c, v), overrides.get((b, c, v)))
                if text is None:
                    text = verse_words(v) if (b, c) == (41, 12) else f'{name} livro {b + 1} capítulo {c} verso {v}'
                verses.append(text)
            chapters.append(verses)
        books.append({'chapters': chapters})
    return books


class VoiceCase(unittest.TestCase):
    OVERRIDES = {}

    @classmethod
    def setUpClass(cls):
        cls.server = Server(('127.0.0.1', 0), partial(QuietServer, directory=ROOT.parent))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f'http://127.0.0.1:{cls.server.server_port}/{ROOT.name}/'
        cls.driver = sync_playwright().start()
        cls.browser = cls.driver.chromium.launch(
            executable_path=os.getenv('CHROMIUM_BINARY') or None,
            args=['--no-sandbox', '--disable-dev-shm-usage', '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'])

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.driver.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def make_context(self, width=1366, height=768):
        ctx = self.browser.new_context(viewport={'width': width, 'height': height}, permissions=['microphone'])
        ctx.on('page', lambda p: (p.on('pageerror', lambda err: self.errors.append(str(err))),
                                  p.on('console', lambda m: m.type == 'error' and self.errors.append(m.text))))
        overrides = self.OVERRIDES
        ctx.route('https://cdn.jsdelivr.net/**', lambda r: r.fulfill(
            json=rich_edition(r.request.url.split('/')[-1].split('.')[0], overrides), headers={'access-control-allow-origin': '*'}))
        ctx.route('https://solr.sscdn.co/**', lambda r: r.fulfill(
            body='LetrasSug({"response":{"numFound":0,"docs":[]},"highlighting":{}})',
            headers={'access-control-allow-origin': '*', 'content-type': 'application/json;charset=utf-8'}))
        ctx.add_init_script(MOCK)
        return ctx

    def setUp(self):
        self.errors = []
        self.ctx = self.make_context()
        self.page = self.ctx.new_page()
        self.page.goto(self.url)
        expect(self.page.locator('#bStatus')).to_contain_text('disponível offline')
        expect(self.page.locator('#projStatus')).to_contain_text('conectada')
        expect(self.page.locator('#offlineStatus')).to_contain_text('disponível offline')
        self.screen = next(p for p in self.ctx.pages if p.url.split('#')[0].endswith('/projetor.html'))
        self.page.clock.install()  # os tempos de espera do assistente avançam por aqui, sem esperar de verdade
        # Registro de tudo o que chega ao projetor (e de qualquer slide, em ordem).
        self.page.evaluate("""() => { window.__log = []; H.on('slide', (s) => __log.push(s && s.label)); H.on('clear', () => __log.push('<clear>')); }""")

    def tearDown(self):
        self.ctx.close()
        self.assertEqual(self.errors, [])

    # ----- operação -----
    def open_panel(self):
        if not self.page.locator('#voicePanel').is_visible():
            self.page.click('#btnVoice')
        expect(self.page.locator('#voicePanel')).to_be_visible()
        self.page.evaluate("document.getElementById('vAdvanced').open = true")  # as configurações de áudio ficam recolhidas por padrão

    def listen(self, mode='smart', auto=False):
        """Liga a escuta no modo Inteligente (o único com microfone); os argumentos ficam por compatibilidade."""
        self.open_panel()
        self.page.select_option('#vMode', 'smart')
        self.page.click('#vToggle')
        expect(self.page.locator('#vState')).to_have_attribute('data-state', 'listening')

    def say(self, text, final=True, index=None):
        self.assertTrue(self.page.evaluate('([t, f, i]) => __sr.say(t, f, i)', [text, final, index]), 'nenhuma sessão de reconhecimento ativa')

    def utter(self, text, wait=2000):
        """Diz uma frase completa e deixa passar o tempo de espera por correções."""
        self.say(text)
        self.page.clock.fast_forward(wait)

    def shown(self):
        return self.page.evaluate('H.state.slide && H.state.slide.label')

    def log(self):
        return self.page.evaluate('__log')

    def proposal(self):
        return self.page.evaluate('H.voice.snapshot().proposal')

    def expect_history(self, label):
        expect(self.page.locator('#vHistory')).to_contain_text(label)

    def expect_shown(self, label):
        expect(self.screen.locator('.ref')).to_contain_text(label)

    def expect_nothing(self, before=None):
        """A saída e a seleção ao vivo não mudaram e nenhuma proposta ficou pendente."""
        self.page.wait_for_timeout(150)
        self.assertIsNone(self.proposal())
        self.assertEqual(self.shown(), before)

    def tile(self, n):
        self.page.click('#tabs [data-tab="harpa"]')
        self.page.locator(f'#pane-harpa .tile[data-k="{n}"]').click()


class InterpretationTest(VoiceCase):
    """Interpretação do português, sem microfone."""

    def parse(self, text, **options):
        return self.page.evaluate('([t, o]) => H.nlu.parse(t, o)', [text, options])

    def ref(self, text):
        intent = self.parse(text)
        self.assertEqual(intent['type'], 'bible', (text, intent))
        r = intent['ref']
        return (r['bi'], r['ch'], r['v1'], r['v2'])

    def test_bible_references(self):
        cases = {
            'Irmãos, vamos abrir em Lucas doze, versículo seis': (41, 12, 6, None),
            'Evangelho de João capítulo três verso dezesseis': (42, 3, 16, None),
            'Primeira carta aos Coríntios, capítulo treze, do quatro ao sete': (45, 13, 4, 7),
            'Salmo vinte e três, versículo primeiro': (18, 23, 1, None),
            'Lucas 12:6': (41, 12, 6, None),
            'Mateus 5:3-12': (39, 5, 3, 12),
            'Apocalipse vinte e dois dezessete': (65, 22, 17, None),
            'Salmos cento e dezenove versículo cento e cinco': (18, 119, 105, None),
        }
        for text, expected in cases.items():
            with self.subTest(text):
                self.assertEqual(self.ref(text), expected)

    def test_spoken_references_the_recognizer_phrases_loosely(self):
        cases = {
            'João capítulo três e versículo dezesseis': (42, 3, 16, None),
            'Hebreus onze e verso um': (57, 11, 1, None),
            'Judas 24': (64, 1, 24, None),
            'Judas versículo vinte e quatro': (64, 1, 24, None),
            'Filemom seis': (56, 1, 6, None),
            'Obadias 3': (30, 1, 3, None),
            'Terceira João 4': (63, 1, 4, None),
            'Judas capítulo um versículo três': (64, 1, 3, None),
            'ebreus 10 19': (57, 10, 19, None),
            'Efésio 2 8': (48, 2, 8, None),
            'Filipense 4 13': (49, 4, 13, None),
            'Coríntio 13 4': None,
            'Primeiro Coríntio 13 4': (45, 13, 4, None),
        }
        for text, expected in cases.items():
            with self.subTest(text):
                if expected is None:
                    self.assertIn(self.parse(text)['type'], ('none', 'incomplete'))
                else:
                    self.assertEqual(self.ref(text), expected)

    def test_similar_books_are_told_apart(self):
        cases = {
            'Jó capítulo três verso dezesseis': (17, 3, 16, None),
            'João capítulo três verso dezesseis': (42, 3, 16, None),
            'Primeira de João capítulo quatro verso oito': (61, 4, 8, None),
            'Segunda João capítulo um verso cinco': (62, 1, 5, None),
            'Terceira carta de João capítulo um verso dois': (63, 1, 2, None),
            'Evangelho segundo João capítulo um versículo um': (42, 1, 1, None),
            'Segundo Samuel capítulo sete versículo dois': (9, 7, 2, None),
            'Primeiro Reis capítulo três versículo cinco': (10, 3, 5, None),
            'Segunda carta aos Coríntios capítulo cinco versículo dezessete': (46, 5, 17, None),
            'Tiago capítulo um verso cinco': (58, 1, 5, None),
            'Tito capítulo dois verso onze': (55, 2, 11, None),
        }
        for text, expected in cases.items():
            with self.subTest(text):
                self.assertEqual(self.ref(text), expected)
        # Livro numerado sem o número e "jo" solto não identificam o livro.
        for text in ['Pedro capítulo dois', 'Coríntios capítulo treze', 'Amor de Deus quinze', 'o coro de jovens é bonito']:
            with self.subTest(text):
                self.assertIn(self.parse(text)['type'], ('none', 'incomplete'))
        # "jo" sem acento não é livro: sobra só "capítulo … versículo …", que depende do que já está aberto.
        self.assertNotEqual(self.parse('jo capítulo três verso dezesseis')['type'], 'bible')

    def test_hymns_stanzas_and_follow_commands(self):
        self.assertEqual(self.parse('Vamos louvar com o hino de número quinze da Harpa Cristã')['number'], 15)
        self.assertEqual(self.parse('Harpa Cristã, trezentos e cinco')['number'], 305)
        self.assertEqual(self.parse('hino 20')['number'], 20)
        self.assertEqual(self.parse('Segunda estrofe')['n'], 2)
        self.assertEqual(self.parse('repita o coro')['which'], 'chorus')
        self.assertEqual(self.parse('última estrofe')['which'], 'last')
        self.assertTrue(self.parse('vamos acompanhar a leitura')['on'])
        self.assertFalse(self.parse('pare de acompanhar a leitura')['on'])
        for text in ['temos quinze irmãos', 'às doze e seis', 'vamos à segunda reunião', 'o coro de jovens é bonito']:
            with self.subTest(text):
                self.assertEqual(self.parse(text)['type'], 'none')

    def test_refused_commands(self):
        for text in ['não abram em Lucas 12:6', 'nunca abra Lucas 12:6', 'sem abrir João 3:16']:
            with self.subTest(text):
                self.assertEqual(self.parse(text)['type'], 'none')

    def test_corrections_replace_the_wrong_number(self):
        cases = {
            'Lucas doze, versículo seis... desculpa, oito': (41, 12, 8, None),
            'Lucas 12:6 não oito': (41, 12, 8, None),
            'João três dezesseis, quer dizer, quinze': (42, 3, 15, None),
            'Lucas doze versículo seis, ou melhor, capítulo treze versículo dois': (41, 13, 2, None),
        }
        for text, expected in cases.items():
            with self.subTest(text):
                self.assertEqual(self.ref(text), expected)

    def test_titles_need_an_unambiguous_match(self):
        titles = {'chuvas de graca': [1], 'vem a cristo': [3, 9]}
        one = self.page.evaluate("t => H.nlu.parse('vamos cantar chuvas de graça', {titles: new Map(Object.entries(t))})", titles)
        self.assertEqual((one['type'], one['number'], one['via']), ('harpa', 1, 'title'))
        two = self.page.evaluate("t => H.nlu.parse('vamos cantar vem a cristo', {titles: new Map(Object.entries(t))})", titles)
        self.assertEqual(two['type'], 'none')


class VoiceFlowTest(VoiceCase):
    def test_manual_mode_never_asks_for_the_microphone(self):
        self.open_panel()
        expect(self.page.locator('#vMode')).to_have_value('manual')
        expect(self.page.locator('#vToggle')).to_be_disabled()
        expect(self.page.locator('#vTest')).to_be_disabled()
        self.page.click('#tabs [data-tab="harpa"]')
        self.page.click('#tabs [data-tab="config"]')
        self.page.click('#btnVoice')
        self.page.click('#btnVoice')
        self.assertEqual(self.page.evaluate('[__sr.starts, __sr.gum, __sr.instances.length]'), [0, 0, 0])
        # Mudar de modo e voltar ao manual também não abre o microfone.
        self.page.select_option('#vMode', 'smart')
        self.page.select_option('#vMode', 'manual')
        self.assertEqual(self.page.evaluate('[__sr.starts, __sr.gum, __sr.instances.length]'), [0, 0, 0])
        # Manual → operação tradicional segue disponível.
        self.page.click('#tabs [data-tab="biblia"]')
        self.page.keyboard.press('F2')
        expect(self.page.locator('#bqmIn')).to_be_visible()

    def test_listening_needs_an_operator_action_and_is_announced(self):
        self.open_panel()
        self.page.select_option('#vMode', 'smart')
        self.assertEqual(self.page.evaluate('__sr.starts'), 0)
        expect(self.page.locator('#vNotice')).to_be_visible()
        expect(self.page.locator('#vNotice')).to_contain_text('serviço online')
        self.page.click('#vToggle')
        expect(self.page.locator('#vState')).to_have_attribute('data-state', 'listening')
        expect(self.page.locator('#vStateText')).to_have_text('Ouvindo')
        self.assertEqual(self.page.evaluate('__sr.starts'), 1)

    def test_smart_mode_projects_by_itself_and_has_no_confirmation_step(self):
        self.listen()
        for gone in ['#vDest', '#vProposal', '#vConfirm', '#vCancel', '#vProfile', '#vTrain', '#vRead', '#vSing']:
            self.assertEqual(self.page.locator(gone).count(), 0, gone)
        self.assertEqual(self.page.eval_on_selector_all('#vMode option', 'o => o.map(x => x.value)'), ['manual', 'smart'])
        self.utter('Irmãos, vamos abrir em Lucas doze, versículo seis')
        self.expect_shown('Lucas 12:6 – ACF')
        expect(self.page.locator('#railHead .rail-title')).to_have_text('Lucas 12')
        expect(self.page.locator('#vStateText')).to_have_text('Ouvindo')
        self.assertEqual(self.page.evaluate('H.voice.snapshot().history'), ['Lucas 12:6'])

    def test_acceptance_table_in_automatic_mode(self):
        self.listen(auto=True)
        cases = [
            ('Irmãos, vamos abrir em Lucas doze, versículo seis', 'Lucas 12:6 – ACF'),
            ('Evangelho de João capítulo três verso dezesseis', 'João 3:16 – ACF'),
            ('Primeira carta aos Coríntios, capítulo treze, do quatro ao sete', '1 Coríntios 13:4-7 – ACF'),
            ('Salmo vinte e três, versículo primeiro', 'Salmos 23:1 – ACF'),
        ]
        for text, expected in cases:
            with self.subTest(text):
                self.utter(text)
                self.expect_shown(expected)

    def test_chapter_alone_goes_to_the_first_verse(self):
        self.listen(auto=True)
        self.say('Lucas capítulo doze')
        self.page.clock.fast_forward(1000)  # a pausa ainda pode trazer o versículo
        self.page.wait_for_timeout(100)
        self.assertIsNone(self.shown())
        self.page.clock.fast_forward(1500)
        self.expect_shown('Lucas 12:1 – ACF')

    def test_chapter_then_verse_in_the_same_breath_does_not_flash_the_first(self):
        self.listen(auto=True)
        self.say('Lucas capítulo doze')
        self.page.clock.fast_forward(1000)
        self.say('versículo seis')
        self.page.clock.fast_forward(3000)
        self.expect_shown('Lucas 12:6 – ACF')
        self.assertNotIn('Lucas 12:1', self.log())

    def test_spoken_chapter_without_verse_in_a_short_form(self):
        self.listen(auto=True)
        self.utter('Lucas doze', 4000)
        self.expect_shown('Lucas 12:1 – ACF')

    def test_context_commands_follow_the_last_selection(self):
        self.listen(auto=True)
        self.utter('Lucas doze versículo seis')
        self.expect_shown('Lucas 12:6 – ACF')
        self.utter('Agora o versículo oito')
        self.expect_shown('Lucas 12:8 – ACF')
        self.utter('Voltemos ao anterior')
        self.expect_shown('Lucas 12:7 – ACF')
        self.utter('Vamos ler do dez ao quinze')
        expect(self.screen.locator('.ref')).to_contain_text('Lucas 12:10-15 – ACF')
        self.assertEqual(self.log()[-1], 'Lucas 12:10-15')

    def test_manual_selection_updates_the_context(self):
        self.listen(auto=True)
        self.utter('João três dezesseis')
        self.expect_shown('João 3:16 – ACF')
        # O operador escolhe outro versículo; "o seguinte" parte dele.
        self.page.locator('#bVerses .num').nth(4).click()
        self.page.locator('#bVerses .num').nth(4).click()
        self.expect_shown('João 3:5 – ACF')
        self.utter('Vamos para o próximo versículo')
        self.expect_shown('João 3:6 – ACF')

    def test_context_is_dropped_when_the_content_changes(self):
        self.listen(auto=True)
        self.utter('Lucas doze versículo seis')
        self.expect_shown('Lucas 12:6 – ACF')
        self.tile(9)  # o operador passa a outro item: o hino 9 está em preparação
        self.page.evaluate('__log.length = 0')
        self.utter('Agora o versículo oito', 6000)
        self.page.wait_for_timeout(150)
        self.assertEqual(self.log(), [])
        self.assertIsNone(self.proposal())
        self.assertEqual(self.shown(), 'Lucas 12:6')

    def test_partial_text_is_shown_only_in_the_panel(self):
        self.listen()
        self.say('Lucas doze', final=False)
        expect(self.page.locator('#vHeard')).to_have_text('Lucas doze')
        self.assertEqual(self.screen.evaluate("document.body.innerText.includes('Lucas doze')"), False)
        self.assertIsNone(self.proposal())  # parcial nunca vira ação

    def test_a_doubtful_relative_verse_keeps_the_screen_and_keeps_listening(self):
        self.listen()
        self.utter('Lucas doze versículo seis')
        self.expect_shown('Lucas 12:6 – ACF')
        # Sem palavra de comando a leitura é duvidosa: nada muda no telão, mas a fala segue sendo analisada.
        self.say('no versículo nove vemos isso')
        self.page.clock.fast_forward(5000)
        self.assertEqual(self.shown(), 'Lucas 12:6')
        expect(self.page.locator('#vNote')).to_contain_text('Aguardando mais informações')
        self.page.clock.fast_forward(15000)
        self.assertEqual(self.shown(), 'Lucas 12:6')
        self.assertEqual(self.log(), ['Lucas 12:6'])
        expect(self.page.locator('#vNote')).to_contain_text('Possível referência não entendida')

    def test_invalid_commands_change_nothing(self):
        self.listen(auto=True)
        for text in ['Versículo oito', 'Agora o versículo oito', 'João 99:200', 'Lucas 12:9 a 4', 'Lucas 12:70',
                     'Hino 9999', 'temos quinze irmãos', 'às doze e seis', 'não abram em Lucas 12:6',
                     'Pedro capítulo dois', 'vamos cantar a segunda estrofe']:
            with self.subTest(text):
                self.utter(text, 8000)
                self.expect_nothing()
        expect(self.screen.locator('.content .txt')).to_have_count(0)

    def test_hymn_announcement_and_stanza_commands(self):
        self.listen(auto=True)
        self.utter('Vamos louvar com o hino de número quinze da Harpa Cristã')
        self.expect_shown('Harpa Cristã 15 ')
        self.assertEqual(self.shown(), 'Estrofe 1 de 4')
        self.utter('Harpa Cristã, trezentos e cinco')
        self.expect_shown('Harpa Cristã 305 ')
        self.utter('segunda estrofe')
        self.assertEqual(self.shown(), 'Estrofe 2 de 3')
        self.utter('repita o coro')
        self.assertEqual(self.shown(), 'Coro')
        self.utter('última estrofe')
        self.assertEqual(self.shown(), 'Estrofe 3 de 3')
        self.page.evaluate('__log.length = 0')
        self.utter('quarta estrofe')  # o hino 305 só tem três
        self.assertEqual(self.log(), [])
        self.assertEqual(self.shown(), 'Estrofe 3 de 3')

    def test_lyrics_sung_during_a_hymn_are_not_commands(self):
        self.listen(auto=True)
        self.utter('Harpa Cristã quinze')
        self.assertEqual(self.shown(), 'Estrofe 1 de 4')
        stanza = self.page.evaluate("H.rail.meta().slides[0].blocks[0].text").replace('\n', ' ')
        uid = self.page.evaluate('H.rail.meta().uid')
        # A congregação canta a letra e o ouvido reconhece algo que parece um anúncio: nada muda.
        self.utter(stanza + ' hino quarenta', 6000)
        self.page.wait_for_timeout(150)
        self.assertEqual(self.page.evaluate('H.rail.meta().uid'), uid)  # o acompanhamento do canto pode passar o slide, mas o hino 40 não abre
        self.assertNotIn('Harpa Cristã 40', self.page.locator('#vHistory').text_content())
        # Já o dirigente anunciando o hino 40 sem cantar é um comando.
        self.utter('hino quarenta')
        self.expect_shown('Harpa Cristã 40 ')

    def test_hymn_without_chorus_keeps_the_output(self):
        numero = self.page.evaluate("H.harpa.all().find((h) => !h.coro && h.estrofes.length > 1).numero")
        self.listen(auto=True)
        self.utter(f'Harpa Cristã {numero}')
        self.expect_shown(f'Harpa Cristã {numero} ')
        before = self.shown()
        self.utter('repita o coro')
        self.assertEqual(self.shown(), before)
        self.assertIn('não tem coro', self.page.locator('#vNote').text_content())

    def test_hymn_by_an_unambiguous_title_is_projected(self):
        self.listen()
        self.utter('vamos cantar Chuvas de Graça')
        self.expect_shown('Harpa Cristã 1 ')

    def test_repeated_results_trigger_a_single_action(self):
        self.listen(auto=True)
        for _ in range(3):
            self.say('Lucas doze versículo seis', final=False)
        for _ in range(3):
            self.say('Lucas doze versículo seis', final=True, index=0)
        self.page.clock.fast_forward(3000)
        self.expect_shown('Lucas 12:6 – ACF')
        self.assertEqual(self.log(), ['Lucas 12:6'])
        # Outro índice com o mesmo texto logo depois (reenvio após reconexão) também não repete.
        self.say('Lucas doze versículo seis', final=True, index=5)
        self.page.clock.fast_forward(3000)
        self.assertEqual(self.log(), ['Lucas 12:6'])
        self.assertEqual(self.page.evaluate('H.voice.snapshot().history.length'), 1)

    def test_a_correction_before_execution_discards_the_wrong_number(self):
        self.listen(auto=True)
        self.say('Lucas doze, versículo seis')
        self.page.clock.fast_forward(900)
        self.say('desculpa, oito')
        self.page.clock.fast_forward(2500)
        self.expect_shown('Lucas 12:8 – ACF')
        self.assertEqual(self.log(), ['Lucas 12:8'])

    def test_a_sentence_split_across_final_results(self):
        self.listen(auto=True)
        self.say('Irmãos, vamos abrir em Lucas')
        self.page.clock.fast_forward(1800)
        self.assertIsNone(self.shown())
        self.say('doze versículo seis')
        self.page.clock.fast_forward(2500)
        self.expect_shown('Lucas 12:6 – ACF')
        self.assertEqual(self.log(), ['Lucas 12:6'])
        self.say('Harpa Cristã')
        self.page.clock.fast_forward(1800)
        self.say('número quinze')
        self.page.clock.fast_forward(2500)
        self.expect_shown('Harpa Cristã 15 ')

    def late_command_after(self, act, wallpaper=False):
        """A fala começou, o operador agiu e só então a resposta do reconhecedor chega."""
        self.listen(auto=True)
        self.say('Lucas doze versículo seis', final=False)
        act()
        before = self.shown()
        # A resposta chega atrasada (com a escuta pausada o navegador já não entrega mais nada).
        self.page.evaluate('__sr.say("Lucas doze versículo seis", true, 0)')
        self.page.clock.fast_forward(4000)
        self.page.wait_for_timeout(150)
        self.assertIsNone(self.proposal())
        self.assertEqual(self.shown(), before)
        self.assertNotIn('Lucas 12:6', self.log())
        if wallpaper:
            expect(self.screen.locator('.content .txt')).to_have_count(0)  # o papel de parede segue

    def test_late_command_after_esc_keeps_the_wallpaper(self):
        self.late_command_after(lambda: self.page.keyboard.press('Escape'), wallpaper=True)

    def test_late_command_after_black_screen(self):
        def black():
            self.screen.keyboard.press('b')
            expect(self.screen.locator('.cover')).to_have_class('cover on')  # a ação chegou ao painel
        self.late_command_after(black)
        expect(self.screen.locator('.cover')).to_have_class('cover on')

    def test_late_command_after_white_screen(self):
        def white():
            self.screen.keyboard.press('w')
            expect(self.screen.locator('.cover')).to_have_class('cover on white')
        self.late_command_after(white)
        expect(self.screen.locator('.cover')).to_have_class('cover on white')

    def test_late_command_after_choosing_another_item(self):
        self.late_command_after(lambda: self.tile(9))

    def test_late_command_after_pausing(self):
        self.late_command_after(lambda: self.page.click('#vPause'))
        self.assertEqual(self.page.evaluate('__sr.active'), 0)

    def test_commands_waiting_to_settle_are_dropped_too(self):
        self.listen(auto=True)
        self.say('Lucas doze versículo seis')
        self.screen.keyboard.press('b')
        self.page.clock.fast_forward(4000)
        self.page.wait_for_timeout(150)
        self.assertNotIn('Lucas 12:6', self.log())
        expect(self.screen.locator('.cover')).to_have_class('cover on')

    def test_a_reference_spoken_over_a_waiting_screen_is_projected(self):
        self.listen()
        self.screen.keyboard.press('b')
        expect(self.screen.locator('.cover')).to_have_class('cover on')
        self.utter('Lucas doze versículo seis')
        self.expect_shown('Lucas 12:6 – ACF')
        expect(self.screen.locator('.cover')).to_have_class('cover')

    def test_closed_projection_only_prepares_the_item(self):
        self.screen.close()
        expect(self.page.locator('#projStatus')).to_contain_text('fechada')
        self.listen(auto=True)
        self.utter('Lucas doze versículo seis')
        expect(self.page.locator('#railHead .rail-title')).to_have_text('Lucas 12')
        expect(self.page.locator('#vNote')).to_contain_text('projeção está fechada')
        self.assertIsNone(self.shown())
        expect(self.page.locator('#railList .slide.on')).to_have_count(1)
        self.assertEqual(self.page.evaluate('H.projWin'), None)  # nenhuma janela foi aberta pela fala

    def test_version_change_validates_against_the_new_edition(self):
        self.listen()
        self.utter('Lucas doze versículo cinquenta')
        self.expect_shown('Lucas 12:50 – ACF')
        self.page.click('#bVerBtn')
        self.page.click('#bVers [data-v="nvi"]')
        expect(self.page.locator('#bStatus')).to_contain_text('NVI ·')  # edição carregada
        # Na NVI de teste o capítulo tem 40 versículos: o 50 não existe, e o 30 existe nas duas edições.
        self.page.evaluate('__log.length = 0')
        self.utter('Lucas doze versículo cinquenta', 9000)
        expect(self.page.locator('#vNote')).to_contain_text('não existe')
        self.assertEqual(self.log(), [])
        self.page.click('#bCmp')
        expect(self.page.locator('#bStatus')).to_contain_text('+ ')
        expect(self.page.locator('#bStatus')).to_contain_text(' · ')
        self.utter('Lucas doze versículo trinta')
        expect(self.screen.locator('.block')).to_have_count(2)
        expect(self.screen.locator('.ref').first).to_contain_text('NVI')
        self.assertEqual(self.shown(), 'Lucas 12:30')


class FollowTest(VoiceCase):
    # O versículo 11 de Lucas 12 começa como o 1 de Lucas 13 (citação paralela).
    OVERRIDES = {(41, 13, 1): verse_words(11, 6) + ' paralelo'}

    def start_reading(self):
        self.listen()
        self.utter('Lucas doze versículo seis')
        self.expect_shown('Lucas 12:6 – ACF')
        expect(self.page.locator('#vReadState')).to_contain_text('Acompanhando')  # automático ao projetar o versículo

    def test_reading_follows_the_text_and_never_the_clock(self):
        self.start_reading()
        self.page.clock.fast_forward(60000)
        self.assertEqual(self.shown(), 'Lucas 12:6')  # silêncio não avança nada
        self.say(verse_words(7, 3), final=False)
        expect(self.screen.locator('.ref')).to_contain_text('Lucas 12:7 – ACF')
        self.say(verse_words(7), final=True)  # terminou de ler o 7: passa para o 8 sem esperar o 9 começar
        expect(self.screen.locator('.ref')).to_contain_text('Lucas 12:8 – ACF')
        self.say(verse_words(10, 4), final=False)  # pular o 9 exige um trecho longo (5 palavras)
        self.page.wait_for_timeout(100)
        self.assertEqual(self.shown(), 'Lucas 12:8')

    def test_comments_silence_and_parallel_quotes_pause_the_follow(self):
        self.start_reading()
        self.say('bom irmãos vamos pensar um pouco nisso agora')
        self.say('isso é muito importante para todos nós')
        expect(self.page.locator('#vReadState')).to_contain_text('não corresponde')
        self.assertEqual(self.shown(), 'Lucas 12:6')
        self.say(verse_words(7, 3), final=False)  # a leitura volta: retoma e avança
        expect(self.screen.locator('.ref')).to_contain_text('Lucas 12:7 – ACF')
        self.page.clock.fast_forward(20000)
        expect(self.page.locator('#vReadState')).to_contain_text('sem fala')
        # O operador escolhe o versículo 10. Sem leitura em andamento, um trecho que também existe em
        # Lucas 13:1 pode ser uma citação paralela: não avança.
        self.page.locator('#bVerses .num').nth(9).click()
        self.page.locator('#bVerses .num').nth(9).click()
        self.expect_shown('Lucas 12:10 – ACF')
        self.say(verse_words(11, 4), final=False)
        expect(self.page.locator('#vReadState')).to_contain_text('parecido com outro texto')
        self.assertEqual(self.shown(), 'Lucas 12:10')

    def test_following_needs_a_confirmed_reading(self):
        self.listen()
        self.utter('vamos acompanhar a leitura')
        expect(self.page.locator('#vNote')).to_contain_text('Nenhuma leitura bíblica confirmada')
        expect(self.page.locator('#vReadState')).to_have_text('')
        # Confirmada a leitura, ela é acompanhada sozinha; o pedido falado desliga e religa.
        self.utter('Lucas doze versículo seis')
        self.expect_shown('Lucas 12:6 – ACF')
        expect(self.page.locator('#vReadState')).to_contain_text('Acompanhando')
        self.utter('pare de acompanhar a leitura')
        expect(self.page.locator('#vReadState')).to_have_text('')
        self.utter('vamos acompanhar a leitura')
        expect(self.page.locator('#vReadState')).to_contain_text('Acompanhando')

    def test_manual_verse_change_resets_what_was_heard(self):
        self.start_reading()
        self.say(verse_words(7, 2), final=False)
        self.page.locator('#bVerses .num').nth(9).click()
        self.page.locator('#bVerses .num').nth(9).click()
        self.expect_shown('Lucas 12:10 – ACF')
        self.say(verse_words(7, 3), final=False)  # a sobra de antes não conta para o novo versículo
        self.page.wait_for_timeout(150)
        self.assertEqual(self.shown(), 'Lucas 12:10')


JOAO_3 = [
    'Havia, entretanto, um homem dentre os fariseus, chamado Nicodemos, príncipe dos judeus.',
    'Este foi ter de noite com Jesus, e disse-lhe: Rabi, bem sabemos que és mestre vindo de Deus; porque ninguém pode fazer estes sinais que tu fazes, se Deus não for com ele.',
    'Jesus respondeu, e disse-lhe: Na verdade, na verdade te digo que aquele que não nascer de novo não pode ver o reino de Deus.',
    'Disse-lhe Nicodemos: Como pode um homem nascer, sendo velho? Porventura pode tornar a entrar no ventre de sua mãe, e nascer?',
    'Jesus respondeu: Na verdade, na verdade te digo que aquele que não nascer da água e do Espírito não pode entrar no reino de Deus.',
    'O que é nascido da carne é carne, e o que é nascido do Espírito é espírito.',
    'Não te admires de eu te dizer: Necessário vos é nascer de novo.',
    'O vento assopra onde quer, e ouves a sua voz, mas não sabes de onde vem, nem para onde vai; assim é todo aquele que é nascido do Espírito.',
    'Nicodemos respondeu, e disse-lhe: Como pode isso fazer-se?',
    'Jesus respondeu, e disse-lhe: Tu és mestre de Israel, e não sabes isto?',
    'Na verdade, na verdade te digo que nós dizemos o que sabemos, e testificamos o que temos visto; e não aceitais o nosso testemunho.',
    'Se vos falei de coisas terrestres, e não crestes, como crereis, se vos falar das celestiais?',
    'Ora ninguém subiu ao céu, senão o que desceu do céu, o Filho do homem, que está no céu.',
    'E, como Moisés levantou a serpente no deserto, assim importa que o Filho do homem seja levantado;',
    'Para que todo aquele que nele crê não pereça, mas tenha a vida eterna.',
    'Porque Deus amou o mundo de tal maneira que deu o seu Filho unigênito, para que todo aquele que nele crê não pereça, mas tenha a vida eterna.',
]


class RealTextFollowTest(VoiceCase):
    """Texto bíblico de verdade: versículos quase iguais (3 e 5) e o final repetindo a frase inteira."""
    OVERRIDES = {(42, 3, i + 1): text for i, text in enumerate(JOAO_3)}

    def start_reading(self):
        self.listen()
        self.utter('João três versículo um')
        self.expect_shown('João 3:1')

    def read(self, k, rate=0.0, seed=0):
        words = garble(JOAO_3[k].split(), rate, seed) if rate else JOAO_3[k].split()
        for n in range(4, len(words), 4):
            self.say(' '.join(words[:n]), final=False)
        self.say(' '.join(words))
        self.page.clock.fast_forward(2500)

    def verse(self):
        return int(self.shown().split(':')[-1])

    def test_every_verse_is_followed_one_by_one_without_skipping(self):
        # Antes: ler o 3 pulava para o 5 (trechos iguais) e o final repetido contava de novo para o versículo seguinte.
        self.start_reading()
        for k in range(len(JOAO_3) - 1):
            self.read(k)
            self.page.wait_for_function('([want]) => H.state.slide && H.state.slide.label === want', arg=[f'João 3:{k + 2}'])

    def test_the_screen_stays_within_one_verse_of_the_reading_despite_misheard_words(self):
        self.start_reading()
        for k in range(len(JOAO_3) - 1):
            self.read(k, rate=0.10, seed=k + 7)
            self.assertLessEqual(abs(self.verse() - (k + 2)), 1, f'leu o {k + 1}, tela em {self.shown()}')

    def test_reading_that_moved_on_while_paused_finds_its_place_again(self):
        self.start_reading()
        self.say('bom irmãos vamos pensar um pouco nisso agora')
        self.say('isso é muito importante para todos nós')
        expect(self.page.locator('#vReadState')).to_contain_text('não corresponde')
        # O pregador segue lendo do versículo 7 enquanto a tela ficou no 1.
        self.read(6)
        self.page.wait_for_function('() => H.state.slide && Number(H.state.slide.label.split(":").pop()) >= 7')
        self.read(7)
        self.page.wait_for_function('() => H.state.slide && H.state.slide.label === "João 3:9"')


def garble(words, rate, seed):
    """O que o reconhecedor entende de verdade: algumas palavras engolidas e outras trocadas (determinístico)."""
    rnd = random.Random(seed)
    out = []
    for w in words:
        r = rnd.random()
        if r < rate / 2:
            continue
        out.append(w[:-1] + 'x' if r < rate and len(w) > 3 else (w + 'a' if r < rate else w))
    return out


class HymnFollowTest(VoiceCase):
    """Acompanhamento do canto: usa a mesma sessão de reconhecimento do painel."""

    def sing(self, slide_text):
        self.say(slide_text.replace('\n', ' '))

    def slide_texts(self):
        return self.page.evaluate("H.rail.meta().slides.map((s) => s.blocks[0].text)")

    def start_singing(self):
        self.listen('harpa', auto=True)
        self.utter('Harpa Cristã quinze')
        self.assertEqual(self.shown(), 'Estrofe 1 de 4')
        expect(self.page.locator('#autoStatus')).to_contain_text('Ouvindo')  # o canto é acompanhado sozinho
        self.assertEqual(self.page.evaluate('[__sr.starts, __sr.maxActive]'), [1, 1])
        return self.slide_texts()

    def test_a_whole_hymn_is_followed_even_when_words_are_misheard(self):
        # Antes: a última palavra do slide era obrigatória e a cobertura se perdia com uma palavra engolida; com
        # 10% de erro o acompanhamento parava no primeiro refrão e nunca mais voltava.
        # Agora a última palavra continua sendo exigida: se o reconhecedor a perde, a tela fica no slide atual e a
        # congregação, que segue cantando, a libera ao começar o próximo (recuperação por evidência nova).
        for rate, seed in [(0.10, 2), (0.15, 4)]:
            with self.subTest(rate=rate, seed=seed):
                self.page.reload()
                expect(self.page.locator('#projStatus')).to_contain_text('conectada')
                self.page.clock.install()
                texts = self.start_singing()
                labels = self.page.evaluate("H.rail.meta().slides.map((s) => s.label)")
                for i, text in enumerate(texts):
                    original = text.replace('\n', ' ').split()
                    words = garble(original, rate, seed * 100 + i)
                    for n in range(3, len(words), 3):
                        self.say(' '.join(words[:n]), final=False)
                    self.say(' '.join(words))
                    self.page.clock.fast_forward(3000)
                    expected = labels[i + 1] if i + 1 < len(labels) else None
                    if expected:
                        lost = self.page.evaluate('H.state.slide && H.state.slide.label')
                        if lost != expected:  # fim sem prova (última palavra ou linha perdida): o telão espera o começo do próximo
                            self.assertEqual(lost, labels[i])
                            following = garble(texts[i + 1].replace('\n', ' ').split(), rate, seed * 100 + i + 50)
                            for n in range(1, 9):
                                self.say(' '.join(following[:n]), final=False)
                                self.page.clock.run_for(200)
                    self.page.wait_for_function('([want]) => (H.state.slide && H.state.slide.label) === want || (!want && !H.state.slide)', arg=[expected])

    def test_a_long_unrelated_speech_never_moves_the_lyrics(self):
        texts = self.start_singing()
        base = self.shown()
        sermon = ('irmãos a paz do senhor esteja com todos vocês hoje nós queremos falar sobre a graça de deus que é maior do que '
                  'todos os nossos pecados e que nos alcança em todo lugar porque o senhor é bom e a sua misericórdia dura para sempre '
                  'então vamos pensar um pouco no que o apóstolo paulo disse quando estava na prisão e mesmo assim louvava a deus').split()
        for k in range(0, len(sermon), 10):
            self.say(' '.join(sermon[k:k + 10]))
            self.page.clock.fast_forward(1500)
        self.assertEqual(self.shown(), base)

    def test_follows_the_song_without_jumping_on_repeated_chorus_silence_or_noise(self):
        texts = self.start_singing()
        labels = self.page.evaluate("H.rail.meta().slides.map((s) => s.label)")
        self.assertEqual(labels[:5], ['Estrofe 1 de 4', 'Coro', 'Estrofe 2 de 4', 'Coro', 'Estrofe 3 de 4'])
        self.sing(texts[0])
        self.assertEqual(self.wait_label(), 'Coro')
        self.sing(texts[1])
        self.assertEqual(self.wait_label('Estrofe 2 de 4'), 'Estrofe 2 de 4')
        # O refrão volta a ser cantado antes da estrofe 2: não é um salto.
        self.sing(texts[1])
        self.page.clock.fast_forward(5000)
        self.assertEqual(self.shown(), 'Estrofe 2 de 4')
        # Silêncio, instrumental e fala sem correspondência não movem a letra.
        self.page.clock.fast_forward(90000)
        self.say('bom dia irmãos que a paz do senhor esteja com todos')
        self.say('palavra isolada')
        self.assertEqual(self.shown(), 'Estrofe 2 de 4')
        # Só uma palavra do fim da estrofe não basta.
        self.say(texts[2].split()[-1])
        self.assertEqual(self.shown(), 'Estrofe 2 de 4')
        self.sing(texts[2])
        self.assertEqual(self.wait_label('Coro'), 'Coro')

    def wait_label(self, label=None):
        if label:
            self.page.wait_for_function('l => H.state.slide && H.state.slide.label === l', arg=label)
        else:
            self.page.wait_for_function('() => H.state.slide && H.state.slide.label !== "Estrofe 1 de 4"')
        return self.shown()

    def test_pause_resume_and_manual_correction_need_new_evidence(self):
        texts = self.start_singing()
        self.sing(texts[0])
        self.wait_label('Coro')
        self.page.click('#vPause')
        expect(self.page.locator('#vStateText')).to_have_text('Pausado')
        self.assertEqual(self.page.evaluate('__sr.active'), 0)
        self.page.click('#vPause')
        expect(self.page.locator('#vStateText')).to_have_text('Ouvindo')
        self.sing(texts[0])  # a estrofe anterior já passou: nada acontece
        self.page.wait_for_timeout(150)
        self.assertEqual(self.shown(), 'Coro')
        # Correção manual: o operador volta uma estrofe e o acompanhamento recomeça dali.
        self.page.click('#cPrev')
        self.assertEqual(self.shown(), 'Estrofe 1 de 4')
        self.sing(texts[0])
        self.wait_label('Coro')

    def test_turning_the_panel_off_ends_the_follow_it_started(self):
        self.start_singing()
        self.page.click('#vToggle')
        expect(self.page.locator('#vState')).to_have_attribute('data-state', 'off')
        self.assertEqual(self.page.evaluate('[__sr.active, H.speech.owners(), H.auto.voiceFollowing]'), [0, [], False])

    def test_one_recognition_session_serves_panel_and_follow(self):
        # O acompanhamento começa pelo cartão do automático; o painel liga a escuta depois.
        self.tile(15)
        self.page.locator('#pane-harpa .tile[data-k="15"]').click()
        self.page.click('#autoMode [data-m="voice"]')
        self.page.click('#autoBtn')
        expect(self.page.locator('#autoStatus')).to_contain_text('Ouvindo')
        self.listen('harpa')
        self.assertEqual(self.page.evaluate('[H.speech.owners(), __sr.starts, __sr.maxActive, __sr.active]'), [['auto', 'voice'], 1, 1, 1])
        self.page.click('#vToggle')  # desliga o painel; o canto continua com a mesma sessão
        self.assertEqual(self.page.evaluate('[H.speech.owners(), __sr.starts, __sr.active]'), [['auto'], 1, 1])
        self.page.keyboard.press('a')  # pausa o automático: ninguém mais precisa da sessão
        expect(self.page.locator('#autoStatus')).to_contain_text('Pausado')
        self.assertEqual(self.page.evaluate('[__sr.active, H.speech.owners()]'), [0, []])

    def test_existing_voice_button_uses_the_shared_service(self):
        self.tile(15)
        self.page.locator('#pane-harpa .tile[data-k="15"]').click()
        self.page.click('#autoMode [data-m="voice"]')
        self.page.click('#autoBtn')
        expect(self.page.locator('#autoStatus')).to_contain_text('Ouvindo')
        self.assertEqual(self.page.evaluate('[__sr.starts, __sr.maxActive, H.speech.owners()]'), [1, 1, ['auto']])
        self.page.click('#autoBtn')
        self.assertEqual(self.page.evaluate('[__sr.active, H.speech.owners()]'), [0, []])


class SessionTest(VoiceCase):
    def test_start_stop_cycles_release_everything(self):
        self.open_panel()
        self.page.select_option('#vMode', 'smart')
        for _ in range(4):
            self.page.click('#vToggle')
            expect(self.page.locator('#vState')).to_have_attribute('data-state', 'listening')
            expect(self.page.locator('#vLevel')).not_to_have_text('Medidor desligado')
            self.page.click('#vToggle')
            expect(self.page.locator('#vState')).to_have_attribute('data-state', 'off')
        stats = self.page.evaluate("""() => ({
          maxActive: __sr.maxActive, active: __sr.active, starts: __sr.starts, owners: H.speech.owners(),
          tracks: __sr.streams.flatMap((s) => s.getTracks()).map((t) => t.readyState),
          contexts: __sr.contexts.map((c) => c.state), meter: H.voiceAudio.running })""")
        self.assertEqual(stats['maxActive'], 1)
        self.assertEqual((stats['active'], stats['starts'], stats['owners'], stats['meter']), (0, 4, [], False))
        self.assertTrue(stats['tracks'] and all(state == 'ended' for state in stats['tracks']), stats)
        self.assertTrue(all(state == 'closed' for state in stats['contexts']), stats)
        # Depois de desligar, um resultado atrasado e o tempo que passa não fazem nada.
        self.page.clock.fast_forward(60000)
        self.assertIsNone(self.proposal())
        self.assertFalse(self.page.evaluate('__sr.say("Lucas doze versículo seis")'))

    def test_the_browser_ending_the_session_restarts_it_within_a_limit(self):
        self.listen()
        self.page.evaluate('__sr.drop()')
        self.page.clock.fast_forward(1000)
        self.assertEqual(self.page.evaluate('[__sr.starts, __sr.active]'), [2, 1])
        # Quedas seguidas sem fala esgotam as tentativas: o painel avisa e não insiste.
        for _ in range(10):
            self.page.evaluate('__sr.drop()')
            self.page.clock.fast_forward(4000)
        expect(self.page.locator('#vState')).to_have_attribute('data-state', 'offline')
        expect(self.page.locator('#vStateText')).to_have_text('Sem conexão')
        starts = self.page.evaluate('__sr.starts')
        self.assertLessEqual(starts, 8)
        self.page.clock.fast_forward(30000)
        self.assertEqual(self.page.evaluate('__sr.starts'), starts)
        self.assertEqual(self.page.evaluate('__sr.active'), 0)

    def test_silence_endings_of_a_healthy_session_never_exhaust_the_retries(self):
        self.listen()
        # O Chrome encerra a sessão após alguns segundos de silêncio (hino instrumental, oração): isso é normal.
        for _ in range(15):
            self.page.clock.fast_forward(7000)
            self.page.evaluate('__sr.drop()')
            self.page.clock.fast_forward(500)
        expect(self.page.locator('#vState')).to_have_attribute('data-state', 'listening')
        self.assertEqual(self.page.evaluate('__sr.active'), 1)
        self.assertGreaterEqual(self.page.evaluate('__sr.starts'), 15)

    def test_an_explicit_stop_is_never_restarted(self):
        self.listen()
        self.page.click('#vToggle')
        self.page.evaluate('__sr.instances.forEach((i) => i.onend && i.onend({}))')  # evento de fim atrasado
        self.page.clock.fast_forward(10000)
        self.assertEqual(self.page.evaluate('[__sr.starts, __sr.active]'), [1, 0])

    def test_denied_permission_and_network_loss_leave_the_manual_panel_working(self):
        self.listen()
        self.page.evaluate("__sr.fail('not-allowed')")
        expect(self.page.locator('#vStateText')).to_have_text('Indisponível')
        expect(self.page.locator('#vStateDetail')).to_contain_text('Permissão do microfone negada')
        self.assertEqual(self.page.evaluate('[__sr.active, H.speech.owners()]'), [0, []])
        self.tile(1)
        self.page.locator('#pane-harpa .tile[data-k="1"]').click()
        self.expect_shown('Harpa Cristã 1 ')
        # Rede: reconecta e informa; sem rede o estado é "Sem conexão".
        self.page.select_option('#vMode', 'smart')
        self.page.click('#vToggle')
        expect(self.page.locator('#vState')).to_have_attribute('data-state', 'listening')
        self.page.evaluate("__sr.fail('network')")
        expect(self.page.locator('#vStateText')).to_have_text('Sem conexão')
        self.page.clock.fast_forward(1000)
        expect(self.page.locator('#vState')).to_have_attribute('data-state', 'listening')

    def test_unsupported_browser(self):
        ctx = self.make_context()
        ctx.add_init_script('delete window.SpeechRecognition; delete window.webkitSpeechRecognition;')
        page = ctx.new_page()
        page.goto(self.url)
        page.click('#btnVoice')
        page.select_option('#vMode', 'smart')
        page.click('#vToggle')
        expect(page.locator('#vStateText')).to_have_text('Indisponível')
        expect(page.locator('#vStateDetail')).to_contain_text('Chrome ou o Edge')
        self.assertEqual(page.evaluate('__sr.gum'), 0)
        ctx.close()


class AudioTest(VoiceCase):
    def test_input_test_measures_without_recognition_or_speakers(self):
        self.open_panel()
        self.page.select_option('#vMode', 'smart')
        self.page.click('#vTest')
        expect(self.page.locator('#vTest')).to_have_text('Parar teste')
        self.page.wait_for_function('H.voiceAudio.running')
        self.page.clock.run_for(1500)
        expect(self.page.locator('#vLevel')).not_to_have_text('Medidor desligado')
        self.assertEqual(self.page.evaluate('[__sr.gum, __sr.starts, __sr.toDestination]'), [1, 0, 0])
        self.assertEqual(self.page.evaluate("[...document.querySelectorAll('audio, video')].filter((m) => m.srcObject).length"), 0)
        self.page.click('#vTest')
        expect(self.page.locator('#vLevel')).to_have_text('Medidor desligado')
        self.assertEqual(self.page.evaluate("__sr.streams.flatMap((s) => s.getTracks()).every((t) => t.readyState === 'ended')"), True)

    def test_levels_report_silence_clipping_and_stereo(self):
        self.open_panel()
        self.page.select_option('#vMode', 'smart')
        # Entrada estéreo simulada: esquerdo alto e saturado, direito em silêncio.
        self.page.evaluate("""() => {
          navigator.mediaDevices.getUserMedia = async () => {
            const ctx = new AudioContext(); window.__fake = ctx;
            const merger = ctx.createChannelMerger(2), osc = ctx.createOscillator(), gain = ctx.createGain();
            gain.gain.value = 3; osc.connect(gain); gain.connect(merger, 0, 0); osc.start();
            const dest = ctx.createMediaStreamDestination(); dest.channelCount = 2; merger.connect(dest);
            return dest.stream;
          };
        }""")
        self.page.click('#vTest')
        self.page.wait_for_function('H.voiceAudio.running')
        self.page.wait_for_timeout(600)
        self.page.clock.run_for(1500)
        state = self.page.evaluate('({s: H.voiceAudio.last.state, st: H.voiceAudio.last.stereo, db: H.voiceAudio.last.db})')
        self.assertTrue(state['st'], state)
        self.assertEqual(len(state['db']), 2)
        self.assertGreater(state['db'][0], state['db'][1] + 30, state)  # esquerdo alto, direito em silêncio
        expect(self.page.locator('#vMeterTitle')).to_have_text('Níveis esquerdo (L) e direito (R)')
        expect(self.page.locator('#vMeter .bar').nth(1)).to_be_visible()  # a barra do canal direito só aparece em estéreo
        self.page.click('#vTest')

    def test_clipping_warns_only_when_sustained(self):
        self.open_panel()
        self.page.select_option('#vMode', 'smart')
        self.page.evaluate("""() => {
          navigator.mediaDevices.getUserMedia = async () => {
            const ctx = new AudioContext(), osc = ctx.createOscillator(), gain = ctx.createGain();
            window.__gain = gain; gain.gain.value = 3; osc.connect(gain); osc.start();
            const dest = ctx.createMediaStreamDestination(); gain.connect(dest);
            return dest.stream;
          };
        }""")
        self.page.click('#vTest')
        self.page.wait_for_function('H.voiceAudio.running')
        self.page.wait_for_function("H.voiceAudio.last.state === 'clip'")
        # Um pico curto, com o resto do sinal normal, não acende o aviso.
        self.page.evaluate("__gain.gain.value = 0.3")
        self.page.wait_for_function("H.voiceAudio.last.state !== 'clip'")
        self.page.evaluate("() => { __gain.gain.value = 3; setTimeout(() => { __gain.gain.value = 0.3; }, 150); }")
        self.page.wait_for_timeout(1200)
        self.assertNotEqual(self.page.evaluate('H.voiceAudio.last.state'), 'clip')
        self.page.click('#vTest')

    def test_usb_loss_stops_listening_without_switching_microphones(self):
        self.listen()
        self.page.wait_for_function('H.voiceAudio.running')
        self.page.evaluate("__sr.streams.at(-1).getAudioTracks()[0].dispatchEvent(new Event('ended'))")
        expect(self.page.locator('#vStateText')).to_have_text('Sem conexão')
        expect(self.page.locator('#vStateDetail')).to_contain_text('desconectada')
        self.assertEqual(self.page.evaluate('[__sr.active, __sr.starts, H.voiceAudio.running]'), [0, 1, False])
        # A operação manual continua e nada é reiniciado sozinho com o microfone interno.
        self.tile(1)
        self.page.locator('#pane-harpa .tile[data-k="1"]').click()
        self.expect_shown('Harpa Cristã 1 ')
        self.page.clock.fast_forward(20000)
        self.assertEqual(self.page.evaluate('__sr.starts'), 1)

    def test_changing_the_device_while_listening_keeps_listening_and_says_what_changed(self):
        self.listen()
        self.page.wait_for_function('H.voiceAudio.running')
        self.page.wait_for_function("document.querySelectorAll('#vDevice option').length > 1")
        before = self.page.evaluate('__sr.starts')
        self.page.select_option('#vDevice', index=1)
        expect(self.page.locator('#vRoute')).to_contain_text('só alimenta o medidor')
        self.page.wait_for_function('H.voiceAudio.running')
        expect(self.page.locator('#vState')).to_have_attribute('data-state', 'listening')
        # O reconhecedor não é reiniciado nem trocado em silêncio por outro microfone.
        self.assertEqual(self.page.evaluate('[__sr.starts, __sr.active]'), [before, 1])
        self.page.select_option('#vDevice', index=0)
        self.assertEqual(self.page.evaluate('__sr.maxActive'), 1)

    def test_device_choice_explains_what_reaches_the_recognizer(self):
        self.open_panel()
        self.page.select_option('#vMode', 'smart')
        self.page.click('#vTest')
        self.page.wait_for_function('H.voiceAudio.running')
        self.page.wait_for_function("document.querySelectorAll('#vDevice option').length > 1")
        expect(self.page.locator('#vChannel')).to_be_disabled()
        options = self.page.locator('#vDevice option')
        self.page.select_option('#vDevice', index=1)
        expect(self.page.locator('#vRoute')).to_contain_text('continua usando a entrada padrão')
        self.page.select_option('#vDevice', index=0)
        expect(self.page.locator('#vRoute')).to_have_text('')
        self.assertGreater(options.count(), 1)
        self.page.click('#vTest')


class PanelTest(VoiceCase):
    def test_states_are_told_apart_by_text_and_icon(self):
        self.open_panel()
        seen = {}

        def note(label):
            seen[label] = (self.page.locator('#vStateText').text_content(), self.page.locator('#vStateIcon use').get_attribute('href'))
        note('desligado')
        self.page.select_option('#vMode', 'smart')
        self.page.click('#vToggle')
        expect(self.page.locator('#vState')).to_have_attribute('data-state', 'listening')
        note('ouvindo')
        self.page.click('#vPause')
        note('pausado')
        self.page.click('#vPause')
        self.page.evaluate("__sr.fail('audio-capture')")
        expect(self.page.locator('#vStateText')).to_have_text('Sem conexão')
        note('sem conexão')
        self.assertEqual({k: v[0] for k, v in seen.items()}, {
            'desligado': 'Desligado', 'ouvindo': 'Ouvindo', 'pausado': 'Pausado', 'sem conexão': 'Sem conexão'})
        self.assertEqual(len({v[1] for v in seen.values()}), 4)

    def test_panel_can_be_collapsed_while_listening(self):
        self.listen()
        self.page.click('#vCollapse')
        expect(self.page.locator('#voicePanel')).to_be_hidden()
        expect(self.page.locator('#btnVoice')).to_have_attribute('aria-expanded', 'false')
        self.utter('Lucas doze versículo seis')
        self.expect_shown('Lucas 12:6 – ACF')
        expect(self.page.locator('#voicePanel')).to_be_hidden()

    def test_main_area_has_only_the_essentials_and_audio_settings_are_collapsed(self):
        self.listen()
        panel = self.page.locator('#voicePanel')
        for visible in ['#vStateText', '#vMode', '#vToggle', '#vPause', '#vMeter', '#vHeardBox', '#vHistory', '#vFixOpen']:
            expect(panel.locator(visible)).to_be_visible()
        details = panel.locator('#vAdvanced')
        details.evaluate('d => { d.open = false; }')
        for hidden in ['#vDevice', '#vChannel', '#vTest']:
            expect(panel.locator(hidden)).to_be_hidden()
        details.locator('summary').click()
        expect(panel.locator('#vDevice')).to_be_visible()

    def test_history_is_short_session_only_and_can_be_cleared(self):
        self.listen(auto=True)
        for text in ['Lucas doze versículo seis', 'João três dezesseis', 'Harpa Cristã quinze']:
            self.utter(text)
        expect(self.page.locator('#vHistory')).to_contain_text('Harpa Cristã 15')
        self.assertEqual(self.page.evaluate('H.voice.snapshot().history.length'), 3)
        # Nada do que foi dito é guardado no navegador.
        stored = self.page.evaluate("JSON.stringify(Object.entries(localStorage))")
        self.assertNotIn('versículo seis', stored)
        self.page.click('#vHistoryClear')
        self.assertEqual(self.page.evaluate('H.voice.snapshot().history.length'), 0)

    def test_sensitivity_is_automatic_and_there_is_nothing_to_regulate(self):
        self.page.click('#tabs [data-tab="config"]')
        section = self.page.locator('#voiceSettings')
        expect(section).to_contain_text('Sensibilidade automática')
        for gone in ['#vSens', '#vSensValue', '#vSensReset']:
            self.assertEqual(self.page.locator(gone).count(), 0, gone)
        self.assertEqual(section.locator('input[type=range]').count(), 0)
        expect(section.locator('#vLearnClear')).to_be_visible()  # apagar o aprendizado coletivo continua lá
        self.assertEqual(self.page.evaluate("[typeof H.auto.setSens, 'voiceSens' in H.auto.cfg, 'DEFAULT_SENS' in H.auto]"), ['undefined', False, False])
        self.assertNotIn('voiceSens', json.loads(self.page.evaluate("localStorage.getItem('hw_auto') || '{}'")))

    def test_existing_installations_with_a_saved_level_adapt_all_the_same(self):
        """Perfis com a sensibilidade 1 (cobertura 0,80) e 9 (0,40) perdem o valor e mantêm todo o resto."""
        learned = {'phrases': [{'tokens': ['luca', 'dose', 'quatro'], 'target': {'type': 'bible', 'ref': {'bi': 41, 'ch': 12, 'v1': 4, 'v2': None}}, 'count': 2}], 'pairs': []}
        for level, coverage in [(1, 0.8), (9, 0.4)]:
            with self.subTest(level=level):
                ctx = self.make_context()
                ctx.add_init_script("""(() => { if (!location.protocol.startsWith('http') || localStorage.getItem('hw_marcador')) return; localStorage.setItem('hw_marcador', '1');
                  localStorage.setItem('hw_auto', JSON.stringify({ mode: 'voice', speed: 80, finishSong: 'stay', keep: true, showHeard: false, voiceSens: %s }));
                  localStorage.setItem('hw_voiceLearn', %s); })()""" % (coverage, json.dumps(json.dumps(learned))))
                page = ctx.new_page()
                page.goto(self.url)
                expect(page.locator('#projStatus')).to_contain_text('conectada')
                saved = page.evaluate("H.ls.get('auto')")
                self.assertNotIn('voiceSens', saved)
                self.assertEqual({k: saved[k] for k in ('mode', 'speed', 'finishSong', 'keep', 'showHeard')}, {'mode': 'voice', 'speed': 80, 'finishSong': 'stay', 'keep': True, 'showHeard': False})
                self.assertEqual(page.evaluate("'voiceSens' in H.auto.cfg"), False)
                self.assertEqual(json.loads(page.evaluate("localStorage.getItem('hw_voiceLearn')")), learned)  # o aprendizado coletivo fica
                ctx.close()

    def test_old_level_never_blocks_the_follow_and_manual_mode_never_opens_the_microphone(self):
        """Mesmo com o valor legado gravado, abrir o hino pelo cartão Automático em modo voz acompanha o canto."""
        ctx = self.make_context()
        ctx.add_init_script("""(() => { if (!location.protocol.startsWith('http') || localStorage.getItem('hw_marcador')) return; localStorage.setItem('hw_marcador', '1');
          localStorage.setItem('hw_auto', JSON.stringify({ mode: 'voice', voiceSens: 0.8 })); })()""")
        page = ctx.new_page()
        page.goto(self.url)
        expect(page.locator('#projStatus')).to_contain_text('conectada')
        self.assertEqual(page.evaluate('__sr.starts'), 0)  # nada de microfone sem a ação do operador
        page.click('#tabs [data-tab="harpa"]')
        page.locator('#pane-harpa .tile[data-k="15"]').click()
        page.locator('#pane-harpa .tile[data-k="15"]').click()
        page.click('#autoBtn')
        expect(page.locator('#autoStatus')).to_contain_text('Ouvindo')
        texts = page.evaluate("H.rail.meta().slides.map((s) => s.blocks[0].text.replace(/\\n/g, ' '))")
        lines = page.evaluate("H.rail.meta().slides[0].blocks[0].text.split('\\n')")
        page.evaluate("(t) => __sr.say(t, false)", ' '.join(lines[:-1]))
        page.wait_for_timeout(150)
        self.assertEqual(page.evaluate('H.state.slide.label'), 'Estrofe 1 de 4')  # com 0,80 salvo ou não, falta a última linha
        page.evaluate("(t) => __sr.say(t, true)", texts[0])
        page.wait_for_function("H.state.slide.label === 'Coro'")
        ctx.close()

    def test_manual_mode_never_opens_the_microphone_even_after_the_migration(self):
        self.open_panel()
        self.assertEqual(self.page.evaluate('H.voice.snapshot().mode'), 'manual')
        self.assertEqual(self.page.evaluate('[__sr.starts, __sr.active]'), [0, 0])
        self.assertTrue(self.page.locator('#vToggle').is_disabled())

    def test_layout_fits_common_screens(self):
        for width, height in [(1366, 768), (1920, 1080)]:
            with self.subTest(f'{width}x{height}'):
                ctx = self.make_context(width, height)
                page = ctx.new_page()
                page.goto(self.url)
                expect(page.locator('#bStatus')).to_contain_text('disponível offline')
                page.click('#btnVoice')
                page.select_option('#vMode', 'smart')
                page.click('#vToggle')
                expect(page.locator('#vState')).to_have_attribute('data-state', 'listening')
                page.evaluate("__sr.say('Lucas doze versículo seis'); setTimeout(() => {}, 0)")
                page.wait_for_timeout(2300)
                page.click('#vFixOpen')
                expect(page.locator('#vFixApply')).to_be_visible()
                box = page.evaluate("""() => {
                  const rect = (s) => document.querySelector(s).getBoundingClientRect();
                  const panel = rect('#voicePanel'), main = rect('.app-main');
                  return { scrollW: document.documentElement.scrollWidth, innerW: innerWidth, panelBottom: panel.bottom, panelH: panel.height,
                           mainH: main.height, confirmRight: rect('#vFixApply').right, confirmBottom: rect('#vFixApply').bottom,
                           toggleRight: rect('#vToggle').right, innerH: innerHeight };
                }""")
                self.assertLessEqual(box['scrollW'], box['innerW'])
                self.assertLessEqual(box['confirmRight'], box['innerW'])
                self.assertLessEqual(box['confirmBottom'], box['innerH'])
                self.assertLessEqual(box['toggleRight'], box['innerW'])
                self.assertGreaterEqual(box['mainH'], box['innerH'] * 0.5, box)
                # Nada do painel aparece na saída da igreja.
                self.assertEqual(page.evaluate("document.querySelector('.stage')?.textContent.includes('Ouvindo') || false"), False)
                ctx.close()

    def test_nothing_of_the_panel_reaches_the_church_screen(self):
        self.listen()
        self.say('Lucas doze versículo seis', final=False)
        self.screen.wait_for_timeout(100)
        text = self.screen.evaluate('document.body.innerText')
        for word in ['Ouvindo', 'Ouvido', 'Lucas doze', 'Sinal', 'Conferir', 'voz']:
            self.assertNotIn(word, text)
        self.assertEqual(self.screen.locator('#voicePanel, #btnVoice, #vMeter').count(), 0)

    def test_keyboard_reaches_every_voice_control(self):
        self.open_panel()
        self.page.select_option('#vMode', 'smart')
        for selector in ['#btnVoice', '#vMode', '#vToggle', '#vAdvanced summary', '#vDevice', '#vTest', '#vCollapse']:
            with self.subTest(selector):
                self.page.focus(selector)
                self.assertTrue(self.page.evaluate('s => document.activeElement === document.querySelector(s)', selector))
        for selector in ['#btnVoice', '#vToggle', '#vPause', '#vFixOpen', '#vMode', '#vDevice']:
            self.assertTrue(self.page.evaluate('s => !!document.querySelector(s).getAttribute("aria-label") || !!document.querySelector(s).textContent.trim() || !!document.querySelector("label[for=" + (document.querySelector(s).id || "x") + "]") || document.querySelector(s).closest("label") !== null', selector), selector)


class SourceIntegrityTest(unittest.TestCase):
    def test_web_sources_have_no_stray_control_characters(self):
        """Escapes de regex (barra-b, barra-1) já viraram bytes de controle ao passar por um shell."""
        allowed = {9, 10, 13}
        for path in [*ROOT.glob('js/*.js'), *ROOT.glob('css/*.css'), ROOT / 'index.html', ROOT / 'projetor.html']:
            stray = {ord(c) for c in path.read_text('utf-8') if ord(c) < 32 and ord(c) not in allowed}
            self.assertFalse(stray, f'{path.name}: {sorted(map(hex, stray))}')


class ReleaseTest(unittest.TestCase):
    def test_package_has_the_voice_files_and_not_the_instruction_document(self):
        with tempfile.TemporaryDirectory() as out:
            subprocess.run([sys.executable, str(ROOT / 'tools/release.py'), '--out', out], check=True, cwd=ROOT)
            for edition in ('Igreja', 'Distribuicao'):
                archive = Path(out) / f'AD-Kasper-11-{edition}.zip'
                self.assertTrue(archive.exists(), archive)
                names = zipfile.ZipFile(archive).namelist()
                for required in ['js/voice.js', 'js/voice-nlu.js', 'js/voice-speech.js', 'js/voice-audio.js', 'js/voice-follow.js', 'js/voice-adapt.js', 'css/voice.css']:
                    self.assertIn(required, names)
                self.assertFalse([n for n in names if 'claude' in n.lower() or 'kasper-11-claude' in n.lower()], names)
        # O cache gerado continua consistente.
        subprocess.run([sys.executable, str(ROOT / 'tools/release.py'), '--check'], check=True, cwd=ROOT)


class UpdateTest(unittest.TestCase):
    """Uma instalação existente (a versão anterior) recebe esta versão sem perder os dados locais."""

    def test_existing_installation_keeps_its_data_after_updating(self):
        with tempfile.TemporaryDirectory() as directory:
            site = Path(directory) / ROOT.name
            site.mkdir()
            # A instalação anterior é o último commit sem o painel de voz (o que veio antes de js/voice.js).
            added = subprocess.run(['git', 'log', '--diff-filter=A', '--format=%H', '--', 'js/voice.js'], cwd=ROOT, check=True, capture_output=True, text=True).stdout.split()[-1]
            archive = subprocess.run(['git', 'archive', added + '~1'], cwd=ROOT, check=True, capture_output=True).stdout
            subprocess.run(['tar', '-x', '-C', str(site)], input=archive, check=True)
            # O sw.js commitado na versão anterior não confere com os arquivos (cache desatualizado):
            # a instalação de comparação precisa ser uma instalação que funcionava.
            subprocess.run([sys.executable, str(site / 'tools/release.py')], check=True, cwd=site)

            class Handler(QuietServer):
                def __init__(self, *args, **kwargs):
                    super().__init__(*args, directory=directory, **kwargs)

            server = Server(('127.0.0.1', 0), Handler)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            url = f'http://127.0.0.1:{server.server_port}/{ROOT.name}/'
            driver = sync_playwright().start()
            browser = driver.chromium.launch(executable_path=os.getenv('CHROMIUM_BINARY') or None, args=['--no-sandbox'])
            try:
                ctx = browser.new_context(viewport={'width': 1366, 'height': 768})
                ctx.route('https://cdn.jsdelivr.net/**', lambda r: r.fulfill(
                    json=rich_edition(r.request.url.split('/')[-1].split('.')[0]), headers={'access-control-allow-origin': '*'}))
                errors = []
                ctx.on('page', lambda p: p.on('pageerror', lambda e: errors.append(str(e))))
                page = ctx.new_page()
                page.goto(url)
                expect(page.locator('#offlineStatus')).to_contain_text('disponível offline')
                self.assertEqual(page.locator('#btnVoice').count(), 0)  # a instalação antiga não tem o painel
                old_version = page.evaluate('H.VERSION')
                page.evaluate("""async () => {
                  H.ls.set('style', {...H.state.style, size: 6.3});
                  H.ls.set('harpaFav', [15, 305]);
                  await H.idb.set('instalacao_marcador', {mantido: true});
                }""")
                # Publica esta versão no mesmo endereço (sem os testes nem o documento de instruções).
                listing = subprocess.run(['git', 'ls-files', '-co', '--exclude-standard'], cwd=ROOT, capture_output=True, text=True, check=True).stdout
                for rel in listing.splitlines():
                    if not rel or rel.startswith(('Claude.md/', 'tests/', '.git')) or rel.endswith('.exe') or not (ROOT / rel).is_file():
                        continue
                    (site / rel).parent.mkdir(parents=True, exist_ok=True)
                    (site / rel).write_bytes((ROOT / rel).read_bytes())
                page.evaluate("navigator.serviceWorker.getRegistration().then((r) => r.update())")
                # Como no culto: a atualização baixa e verifica tudo, mas só vale depois de reabrir.
                page.wait_for_function("navigator.serviceWorker.getRegistration().then((r) => !!r.waiting)")
                # A página aberta ainda roda o código da versão antiga, cujo aviso depende do tempo da instalação:
                # aqui só se confere o estado real (versão esperando). O aviso desta versão é testado mais abaixo.
                self.assertEqual(page.evaluate('H.VERSION'), old_version)
                for opened in ctx.pages:
                    opened.close()
                time.sleep(1.5)  # a nova versão assume só depois que a última aba antiga terminou de fechar
                fresh = ctx.new_page()
                fresh.on('pageerror', lambda e: errors.append(str(e)))
                fresh.goto(url)
                fresh.wait_for_function("window.H && H.VERSION")
                expect(fresh.locator('#btnVoice')).to_have_count(1)
                self.assertEqual(fresh.evaluate('H.VERSION'), '11.0.0-rc.1')
                expect(fresh.locator('#offlineStatus')).to_contain_text('disponível offline')
                # Os dados locais da instalação anterior continuam lá.
                self.assertEqual(fresh.evaluate("H.ls.get('harpaFav')"), [15, 305])
                self.assertEqual(fresh.evaluate("H.ls.get('style').size"), 6.3)
                self.assertEqual(fresh.evaluate("H.idb.get('instalacao_marcador')"), {'mantido': True})
                self.assertEqual(fresh.evaluate("caches.keys().then((k) => k.filter((n) => n.startsWith('ad-kasper-shell:')).length)"), 1)
                # Uma segunda atualização, já com o código desta versão: o aviso aparece e sobrevive à oscilação da rede.
                (site / 'sw.js').write_bytes((site / 'sw.js').read_bytes() + b'\n// segunda atualizacao\n')
                fresh.evaluate("navigator.serviceWorker.getRegistration().then((r) => r.update())")
                fresh.wait_for_function("navigator.serviceWorker.getRegistration().then((r) => !!r.waiting)")
                expect(fresh.locator('#offlineStatus')).to_contain_text('Atualização pronta')
                fresh.evaluate("() => { dispatchEvent(new Event('offline')); dispatchEvent(new Event('online')); }")
                expect(fresh.locator('#offlineStatus')).to_contain_text('Atualização pronta')
                # Sem internet: a versão nova abre do cache e o painel de voz continua lá, em modo manual.
                ctx.set_offline(True)
                fresh.reload()
                expect(fresh.locator('#btnVoice')).to_have_count(1)
                fresh.click('#btnVoice')
                expect(fresh.locator('#vMode')).to_have_value('manual')
                self.assertEqual(errors, [])
                ctx.close()
            finally:
                browser.close()
                driver.stop()
                server.shutdown()
                server.server_close()


if __name__ == '__main__':
    unittest.main()


class ReaderToleranceTest(VoiceCase):
    """Quem lê gagueja, hesita e o reconhecedor troca palavras: o telão tem de seguir."""

    def start_reading(self):
        self.listen()
        self.utter('Lucas doze versículo seis')
        self.expect_shown('Lucas 12:6 – ACF')
        expect(self.page.locator('#vReadState')).to_contain_text('Acompanhando')  # ligado sozinho ao projetar o versículo

    def test_reading_is_followed_automatically_and_can_be_turned_off(self):
        self.start_reading()
        self.utter('pare de acompanhar a leitura')
        expect(self.page.locator('#vReadState')).to_have_text('')
        self.utter('Lucas doze versículo oito')
        self.expect_shown('Lucas 12:8 – ACF')
        expect(self.page.locator('#vReadState')).to_have_text('')  # quem mandou parar não é religado

    def test_stutter_and_hesitation_do_not_stop_the_follow(self):
        self.start_reading()
        w = WORDS
        stutter = f'{w[0]}{tag(6)} {w[0]}{tag(6)} ahn {w[1]}{tag(6)} {w[2]}{tag(6)} {w[3]}{tag(6)}'
        self.say(stutter, final=False)
        self.page.wait_for_timeout(100)
        self.assertEqual(self.shown(), 'Lucas 12:6')
        self.say(verse_words(7, 3), final=False)
        expect(self.screen.locator('.ref')).to_contain_text('Lucas 12:7 – ACF')

    def test_a_swallowed_or_swapped_word_still_finishes_the_verse(self):
        self.start_reading()
        words = verse_words(6).split()
        heard = words[:3] + ['xxxxxx'] + words[4:]  # uma palavra trocada pelo reconhecedor
        self.say(' '.join(heard), final=False)
        expect(self.screen.locator('.ref')).to_contain_text('Lucas 12:7 – ACF')

    def test_the_slide_changes_as_the_last_word_of_the_verse_is_read(self):
        self.start_reading()
        words = verse_words(6).split()
        self.say(' '.join(words[:-3]), final=False)
        self.page.wait_for_timeout(100)
        self.assertEqual(self.shown(), 'Lucas 12:6')
        self.say(' '.join(words), final=False)  # ainda é resultado parcial: sem esperar o final da frase
        expect(self.screen.locator('.ref')).to_contain_text('Lucas 12:7 – ACF')


class EditionDetectionTest(VoiceCase):
    """O orador pode ler de outra edição: o telão troca para ela assim que as palavras diferentes são ouvidas."""

    OVERRIDES = {('nvi', 41, 12, v): nvi_words(v) for v in (6, 7)}

    def test_reading_another_edition_switches_to_it_immediately(self):
        self.listen('sermon', auto=True)
        self.utter('Lucas doze versículo seis')
        self.expect_shown('Lucas 12:6 – ACF')
        self.page.evaluate("H.bible.prepare('nvi')")
        self.say(' '.join(nvi_words(6).split()[:6]), final=False)  # ainda é resultado parcial
        expect(self.screen.locator('.ref')).to_contain_text('Lucas 12:6 – NVI')
        self.assertEqual(self.page.evaluate("H.bible.current().version"), 'nvi')
        expect(self.page.locator('#vNote')).to_contain_text('NVI')
        # E a leitura continua sendo acompanhada na edição nova.
        self.say(nvi_words(7), final=False)
        expect(self.screen.locator('.ref')).to_contain_text('Lucas 12:7 – NVI')

    def test_reading_the_active_edition_never_switches(self):
        self.listen('sermon', auto=True)
        self.utter('Lucas doze versículo seis')
        self.expect_shown('Lucas 12:6 – ACF')
        self.page.evaluate("H.bible.prepare('nvi')")
        self.say(verse_words(6), final=False)
        expect(self.screen.locator('.ref')).to_contain_text('Lucas 12:7 – ACF')
        self.assertEqual(self.page.evaluate("H.bible.current().version"), 'acf')


    def test_the_spoken_edition_name_is_understood(self):
        parse = lambda text: self.page.evaluate('(t) => H.nlu.parse(t)', text)
        self.assertEqual(parse('Lucas doze versículo seis na NVI')['version'], 'nvi')
        self.assertEqual(parse('Lucas doze seis na versão Almeida Corrigida Fiel')['version'], 'acf')
        self.assertEqual(parse('mude para a nova versão internacional')['type'], 'edition')
        self.assertEqual(parse('vamos usar a AA')['version'], 'aa')
        self.assertEqual(parse('o aa do coro')['type'], 'none')  # sigla curta sem palavra de apoio não conta

    def test_saying_the_edition_with_the_verse_projects_it_in_that_edition(self):
        self.listen('sermon', auto=True)
        self.utter('Agora Lucas doze versículo seis na NVI')
        self.expect_shown('Lucas 12:6 – NVI')
        self.assertEqual(self.page.evaluate('H.bible.current().version'), 'nvi')

    def test_saying_only_the_edition_changes_it_and_keeps_the_verse(self):
        self.listen('sermon', auto=True)
        self.utter('Lucas doze versículo seis')
        self.expect_shown('Lucas 12:6 – ACF')
        self.utter('Agora vamos usar a NVI')
        self.expect_shown('Lucas 12:6 – NVI')


class CollectiveLearningTest(VoiceCase):
    """Aprendizado coletivo: só texto, compartilhado por todas as vozes, ensinado pelas correções do operador."""

    def fix(self, reference):
        self.page.click('#vFixOpen')
        expect(self.page.locator('#vFix')).to_be_visible()
        self.page.fill('#vFixInput', reference)
        self.page.click('#vFixApply')

    def test_the_old_individual_training_is_gone(self):
        self.open_panel()
        for gone in ['#vProfile', '#vProfNew', '#vTrain', '#vProfDel', '#vTraining']:
            self.assertEqual(self.page.locator(gone).count(), 0, gone)
        self.assertEqual(self.page.evaluate('typeof H.voiceProfile'), 'undefined')

    def test_an_unrecognised_reference_can_be_corrected_and_is_then_learned(self):
        self.listen()
        self.say('Lúcas dose quatro')
        self.page.clock.fast_forward(9000)
        expect(self.page.locator('#vNote')).to_contain_text('Possível referência não entendida')
        self.assertIsNone(self.shown())
        self.fix('Lucas 12:4')
        self.expect_shown('Lucas 12:4 – ACF')
        expect(self.page.locator('#vHistory')).to_contain_text('Lucas 12:4 (corrigido)')
        self.assertEqual(self.page.evaluate('H.voiceLearn.stats().phrases'), 1)
        # Outra pessoa, outra frase em volta, a mesma pronúncia: agora é reconhecida sozinha.
        self.page.keyboard.press('Escape')
        self.page.clock.fast_forward(9000)
        self.page.evaluate('__log.length = 0')
        self.utter('irmãos abram em lúcas dose quatro por favor', 3000)
        self.expect_shown('Lucas 12:4 – ACF')
        self.assertEqual(self.log(), ['Lucas 12:4'])

    def test_what_was_learned_survives_a_restart_and_stores_no_audio_or_voice_profile(self):
        self.listen()
        self.say('Lúcas dose quatro')
        self.page.clock.fast_forward(9000)
        self.fix('Lucas 12:4')
        stored = self.page.evaluate("localStorage.getItem('hw_voiceLearn')")
        data = json.loads(stored)
        self.assertEqual(sorted(data), ['pairs', 'phrases'])
        self.assertEqual(data['phrases'][0]['tokens'], ['luca', 'dose', 'quatro'])
        self.assertNotIn('audio', stored.lower())
        self.page.evaluate('H.voiceLearn.reload()')  # relê do armazenamento, como depois de reiniciar
        match = self.page.evaluate("H.voiceLearn.match(['lúcas dose quatro'])")
        self.assertEqual((match['type'], match['ref']['bi'], match['ref']['ch'], match['ref']['v1']), ('bible', 41, 12, 4))

    def test_a_new_correction_replaces_the_old_one_and_a_safe_reading_is_never_overridden(self):
        self.listen()
        self.say('Lúcas dose quatro')
        self.page.clock.fast_forward(9000)
        self.fix('Lucas 12:4')
        self.page.keyboard.press('Escape')
        self.page.clock.fast_forward(9000)
        self.say('Lúcas dose quatro')
        self.page.clock.fast_forward(3000)
        self.expect_shown('Lucas 12:4 – ACF')
        self.fix('Lucas 12:5')  # o operador desfaz a leitura aprendida
        self.expect_shown('Lucas 12:5 – ACF')
        self.page.keyboard.press('Escape')
        self.page.clock.fast_forward(9000)
        self.say('Lúcas dose quatro')
        self.page.clock.fast_forward(3000)
        self.expect_shown('Lucas 12:5 – ACF')
        self.assertEqual(self.page.evaluate('H.voiceLearn.stats().phrases'), 1)
        # Uma referência dita com clareza vale mais que qualquer memória.
        self.utter('Lucas doze versículo oito')
        self.expect_shown('Lucas 12:8 – ACF')

    def test_opening_the_verse_by_hand_right_after_a_miss_teaches_it(self):
        self.listen()
        self.say('Lúcas dose quatro')
        self.page.clock.fast_forward(9000)
        self.assertEqual(self.page.evaluate('H.voiceLearn.stats().phrases'), 0)
        self.page.evaluate("H.bible.goto({ bi: 41, ch: 12, v1: 4, v2: null, hasCh: true }, true)")
        self.expect_shown('Lucas 12:4 – ACF')
        self.assertEqual(self.page.evaluate('H.voiceLearn.stats().phrases'), 1)

    def test_a_bad_correction_is_refused_and_small_talk_teaches_nothing(self):
        self.listen()
        self.say('Lúcas dose quatro')
        self.page.clock.fast_forward(9000)
        self.fix('qualquer coisa')
        expect(self.page.locator('#vNote')).to_contain_text('Não entendi a correção')
        self.assertEqual(self.page.evaluate('H.voiceLearn.stats().phrases'), 0)
        self.page.click('#vFixCancel')
        self.utter('a paz do senhor irmãos hoje está bonito o dia', 9000)
        self.expect_nothing()

    def test_a_doubtful_name_is_held_and_not_projected(self):
        self.listen()
        self.utter('Lukas capítulo doze versículo quatro', 14000)
        self.assertIsNone(self.shown())
        expect(self.page.locator('#vNote')).to_contain_text('Possível referência não entendida')


class AdaptiveHymnTest(VoiceCase):
    """Sensibilidade automática do canto: nenhuma regulagem, uma única escuta, e a tela só muda com o fim do texto.

    Tudo com transcrições simuladas e relógio controlado: mede a decisão do aplicativo, não o áudio da igreja.
    """

    def start(self):
        self.listen()
        self.utter('Harpa Cristã quinze')
        self.assertEqual(self.shown(), 'Estrofe 1 de 4')
        self.raw = self.page.evaluate("H.rail.meta().slides.map((s) => s.blocks[0].text)")
        self.labels = self.page.evaluate("H.rail.meta().slides.map((s) => s.label)")
        self.page.evaluate("window.__moves = []; H.on('slide', (s) => __moves.push(s && s.label)); H.on('clear', () => __moves.push('<clear>'))")
        return [text.replace('\n', ' ') for text in self.raw]

    def params(self):
        return self.page.evaluate("H.voiceAdapt.snapshot().song")

    def words_of(self, i):
        return self.raw[i].replace('\n', ' ').split()

    def last_line_start(self, i):
        lines = [line for line in self.raw[i].split('\n') if line.strip()]
        return sum(len(line.split()) for line in lines[:-1])

    def sing(self, i, step, pause_before_last=0, revise=0, words=None, expect_hold=True):
        """Canta o slide i palavra por palavra e confere que a tela só muda quando o texto acaba."""
        words = words or self.words_of(i)
        last_line = self.last_line_start(i)
        for n in range(1, len(words)):
            heard = words[:n]
            if revise and n > 4 and n % revise == 0:  # o reconhecedor troca uma palavra já dita e depois a corrige
                wrong = list(heard)
                wrong[-3] = wrong[-3] + 'x'
                self.say(' '.join(wrong), final=False)
                self.page.clock.run_for(step // 2)
            self.say(' '.join(heard), final=False)
            self.page.clock.run_for(step)
            if n == last_line and pause_before_last:
                self.page.clock.run_for(pause_before_last)
            if expect_hold:
                self.assertEqual(self.shown(), self.labels[i], f'antecipou no slide {i} após {n}/{len(words)} palavras')
        self.say(' '.join(words), final=True)
        self.page.clock.run_for(100)

    def assert_advanced_to(self, i):
        expected = self.labels[i] if i < len(self.labels) else None
        self.page.wait_for_function('([want]) => (H.state.slide && H.state.slide.label) === want || (!want && !H.state.slide)', arg=[expected])

    def test_one_listening_session_follows_fast_slow_a_pause_and_a_new_rhythm(self):
        self.start()
        self.assertEqual(self.page.evaluate('__sr.starts'), 1)
        self.sing(0, 140)                               # canto rápido
        self.assert_advanced_to(1)
        self.sing(1, 1100, revise=4)                    # lento e com correções do reconhecedor
        self.assert_advanced_to(2)
        self.sing(2, 400, pause_before_last=9000)       # pausa antes da última linha, depois retoma
        self.assert_advanced_to(3)
        self.sing(3, 120)                               # volta a outro ritmo
        self.assert_advanced_to(4)
        self.assertEqual(self.page.evaluate('[__sr.starts, __moves]'), [1, ['Coro', 'Estrofe 2 de 4', 'Coro', 'Estrofe 3 de 4']])
        self.assertEqual(self.page.evaluate('H.voice.snapshot().state'), 'listening')  # a escuta nunca foi religada nem calibrada

    def test_the_reverse_order_slow_first_then_fast_is_followed_too(self):
        self.start()
        self.sing(0, 1300, revise=3)
        self.assert_advanced_to(1)
        self.sing(1, 150)
        self.assert_advanced_to(2)
        self.sing(2, 1000, pause_before_last=6000)
        self.assert_advanced_to(3)
        self.sing(3, 100)
        self.assert_advanced_to(4)
        self.assertEqual(self.page.evaluate('__moves'), ['Coro', 'Estrofe 2 de 4', 'Coro', 'Estrofe 3 de 4'])

    def test_the_parameters_follow_a_sustained_change_of_rhythm_and_come_back(self):
        self.start()
        initial = self.params()
        self.assertEqual((initial['confirm'], round(initial['tol'], 2)), (2, 0.2))  # partida conservadora
        self.sing(0, 140); self.sing(1, 140)
        fast = self.params()
        self.sing(2, 1400, revise=3)                    # outra pessoa: lenta e instável
        slow = self.params()
        self.sing(3, 130); self.sing(4, 130)            # e de novo rápida e estável
        again = self.params()
        self.assertGreater(fast['pace'], 3.0)
        self.assertLess(slow['pace'], fast['pace'] / 2)
        self.assertGreater(slow['instab'], fast['instab'] + 0.2)
        self.assertEqual(fast['confirm'], 1)
        self.assertGreaterEqual(slow['confirm'], 2)
        self.assertGreater(slow['confirm'] + slow['recover'], fast['confirm'] + fast['recover'])
        self.assertEqual(again['confirm'], 1)
        self.assertGreater(again['pace'], slow['pace'] * 2)
        for snap in (initial, fast, slow, again):  # sempre limitados
            self.assertTrue(0.12 <= snap['tol'] <= 0.35 and 2.5 <= snap['look'] <= 6 and snap['confirm'] in (1, 2, 3) and 3 <= snap['recover'] <= 5, snap)
        print('\nparâmetros do canto (partida, rápido, lento, rápido de novo):',
              [(round(s['pace'], 1), round(s['instab'], 2), s['confirm'], s['recover']) for s in (initial, fast, slow, again)])

    def ambiguous_events_needed(self, history):
        """Quantos reenvios do mesmo parcial ambíguo (estrofe completa, última palavra só aproximada) o telão pede."""
        self.page.reload()
        expect(self.page.locator('#projStatus')).to_contain_text('conectada')
        self.page.clock.install()
        texts = self.start()
        if history == 'fixed':
            self.page.evaluate("H.voiceAdapt.freeze('song', H.voiceAdapt.tracker('song').params())")
            self.page.evaluate('H.rail.go(4)')           # sem histórico: mesmo slide, parâmetros de partida congelados
        else:
            for i in range(4):
                self.sing(i, 130 if history == 'fast' else 1300, revise=0 if history == 'fast' else 3)
                self.assert_advanced_to(i + 1)
        words = self.words_of(4)
        words[-1] = words[-1].rstrip('.,;:!?') + 'a'    # "achei" ouvido como "acheia"
        self.assertEqual(self.shown(), self.labels[4])
        fillers = ['ahn', 'hum', 'eh', 'ahn', 'hum', 'eh']
        for distinct in range(1, 8):                    # cada variante muda o parcial sem mudar a prova; cada uma é enviada 3 vezes
            text = ' '.join(words + fillers[:distinct - 1])
            for resend in range(3):
                self.say(text, final=False)
                self.page.clock.run_for(60)
                if self.shown() != self.labels[4]:
                    return distinct, resend
        return None

    def test_the_same_ambiguous_evidence_waits_longer_for_a_slow_unstable_singer(self):
        fast, slow, fixed = (self.ambiguous_events_needed(h) for h in ('fast', 'slow', 'fixed'))
        print('\nparciais DIFERENTES até avançar (ritmo rápido, lento e instável, parâmetros fixos):', fast, slow, fixed)
        # Sempre na primeira vez que um parcial novo chega (resend 0): reenviar o mesmo parcial nunca decide.
        self.assertEqual((fast, slow, fixed), ((2, 0), (4, 0), (3, 0)))

    def test_resending_the_same_partial_never_confirms_an_ambiguous_transition(self):
        self.start()
        self.page.evaluate("H.voiceAdapt.freeze('song', { ...H.voiceAdapt.tracker('song').params(), confirm: 1 })")  # o mais ágil possível
        self.sing(0, 130); self.assert_advanced_to(1)
        self.sing(1, 130); self.assert_advanced_to(2)
        words = self.words_of(2)                          # estrofe 2: termina em "cruz."
        approx = list(words); approx[-1] = 'cruzes'      # última palavra só aproximada: ambíguo
        self.say(' '.join(approx), final=False)
        for _ in range(40):                               # o mesmo parcial, de novo e de novo, por 1 minuto
            self.say(' '.join(approx), final=False)
            self.page.clock.run_for(1500)
            self.assertEqual(self.shown(), self.labels[2], 'o reenvio idêntico confirmou a transição')
        self.say(' '.join(approx), final=True)            # o resultado final do reconhecedor, sim, fecha a prova
        self.assert_advanced_to(3)
        # E o parcial incompleto reenviado também nunca avança nada.
        self.page.evaluate('H.rail.go(4)')
        short = self.words_of(4)[:-2]
        for _ in range(40):
            self.say(' '.join(short), final=False)
            self.page.clock.run_for(1500)
        self.assertEqual(self.shown(), self.labels[4])

    def noisy_run(self, adaptive):
        """Estrofes cantadas com uma de cada quatro palavras perdidas fora da última linha."""
        self.page.reload()
        expect(self.page.locator('#projStatus')).to_contain_text('conectada')
        self.page.clock.install()
        self.start()
        if not adaptive:
            self.page.evaluate("H.voiceAdapt.freeze('song', H.voiceAdapt.tracker('song').params())")
        outcomes = []
        for i in range(3):
            words = self.words_of(i)
            cut = self.last_line_start(i)
            heard = [w for k, w in enumerate(words) if k >= cut or k % 4 != 1]
            self.sing(i, 300, words=heard, expect_hold=False)
            self.page.clock.run_for(2500)
            outcomes.append(self.shown() != self.labels[i])
            if not outcomes[-1]:
                break
        return outcomes, self.params()

    def test_recurrent_omissions_widen_the_tolerance_in_the_middle_only(self):
        fixed, _ = self.noisy_run(False)
        adaptive, snap = self.noisy_run(True)
        print('\nomissões de 25%: parâmetros fixos avançaram', fixed, '| adaptativo avançou', adaptive, '| tol', round(snap['tol'], 2))
        self.assertEqual(fixed, [False])                # com a tolerância de partida, 25% perdidos no meio seguram o slide
        self.assertEqual(adaptive, [True, True, True])  # e depois de omissões recorrentes, o mesmo texto é aceito
        self.assertGreater(snap['tol'], 0.3)
        self.assertLessEqual(snap['tol'], 0.35)

    def test_the_tolerance_never_lets_the_last_line_or_last_word_go(self):
        self.start()
        self.sing(0, 200, words=[w for k, w in enumerate(self.words_of(0)) if k % 4 != 1], expect_hold=False)
        self.assert_advanced_to(1)                      # a tolerância ficou larga
        self.assertGreater(self.params()['tol'], 0.25)
        for i in (1, 2):                                # com ela larga: estrofe sem a última palavra, sem a última linha
            words = self.words_of(i)
            self.say(' '.join(words[:-1]), final=True)
            self.page.clock.run_for(8000)
            self.assertEqual(self.shown(), self.labels[i], 'sem a última palavra')
            self.say(' '.join(words[:self.last_line_start(i)]), final=True)
            self.page.clock.run_for(8000)
            self.assertEqual(self.shown(), self.labels[i], 'sem a última linha')
            self.say(' '.join(words), final=True)
            self.assert_advanced_to(i + 1)

    def test_a_long_pause_and_the_passing_of_time_bring_the_estimates_back_to_the_default(self):
        self.start()
        self.sing(0, 130); self.sing(1, 130)
        self.assertEqual(self.params()['confirm'], 1)
        self.page.clock.fast_forward(400000)            # sem nenhuma evidência: volta sozinho, devagar
        self.assertEqual(self.params()['confirm'], 2)
        self.sing(2, 130)                               # e a próxima fala já recomeça do padrão (pausa longa descarta os dados)
        self.page.clock.fast_forward(100000)
        self.say('irmãos a paz do senhor', final=False)
        snap = self.page.evaluate("H.voiceAdapt.snapshot().song")
        self.assertEqual(snap['samples']['pace'], 0)
        self.assertEqual(snap['confirm'], 2)

    def test_manual_click_then_a_late_final_does_not_count_for_the_next_slide(self):
        self.start()
        words = self.words_of(0)
        cut = self.last_line_start(0)
        self.say(' '.join(words[:cut]), final=False)
        self.page.click('#cNext')
        self.assertEqual(self.shown(), 'Coro')
        self.say(' '.join(words), final=True)           # o final da mesma fala chega depois do clique
        self.page.clock.run_for(5000)
        self.assertEqual(self.shown(), 'Coro')
        self.assertEqual(self.page.evaluate('__moves'), ['Coro'])

    def test_a_result_that_crosses_the_transition_keeps_only_the_new_part_for_the_next_slide(self):
        self.start()
        first, second = self.words_of(0), self.words_of(1)
        self.say(' '.join(first[:-1]), final=False)
        self.page.clock.run_for(200)
        self.say(' '.join(first + second[:6]), final=False)      # a mesma fala segue para o coro
        self.assertEqual(self.shown(), 'Coro')
        self.say(' '.join(first + second[:-1]), final=False)
        self.page.clock.run_for(400)
        self.assertEqual(self.shown(), 'Coro')                    # o que valeu para a estrofe não vale de novo
        self.say(' '.join(first + second), final=True)
        self.assert_advanced_to(2)
        self.assertEqual(self.page.evaluate('__moves'), ['Coro', 'Estrofe 2 de 4'])

    def test_revisions_shrinking_partials_and_a_duplicated_final_move_the_screen_once(self):
        self.start()
        words = self.words_of(0)
        self.say(' '.join(words[:12]), final=False)
        self.say(' '.join(words[:9]), final=False)                # o parcial encolhe
        self.say(' '.join(words[:10] + ['zzzz']), final=False)    # e uma palavra é corrigida depois
        self.say(' '.join(words), final=False)
        self.assert_advanced_to(1)
        self.say(' '.join(words), final=True)                     # o final repete o parcial
        self.say(' '.join(words), final=True, index=0)            # e é reenviado no mesmo índice
        self.page.clock.run_for(3000)
        self.assertEqual(self.page.evaluate('__moves'), ['Coro'])

    def test_the_chorus_sung_again_is_not_blocked_and_never_skips_a_slide(self):
        self.start()
        self.sing(0, 200); self.assert_advanced_to(1)
        chorus = self.words_of(1)
        self.say(' '.join(chorus), final=True)                    # coro cantado: vai para a estrofe 2
        self.assert_advanced_to(2)
        self.say(' '.join(chorus), final=True)                    # e cantado de novo, antes da estrofe 2
        self.page.clock.run_for(6000)
        self.assertEqual(self.shown(), 'Estrofe 2 de 4')
        self.sing(2, 200); self.assert_advanced_to(3)
        self.assertEqual(self.page.evaluate('__moves'), ['Coro', 'Estrofe 2 de 4', 'Coro'])

    def test_an_omitted_ending_is_recovered_only_by_a_new_distinctive_start(self):
        self.start()
        words = self.words_of(0)
        self.say(' '.join(words[:-1]), final=True)                # a última palavra se perdeu
        self.page.clock.run_for(15000)
        self.assertEqual(self.shown(), 'Estrofe 1 de 4')
        self.say('palavras sem relação com o hino que estão sendo ditas', final=True)
        self.page.clock.run_for(5000)
        self.assertEqual(self.shown(), 'Estrofe 1 de 4')
        start = self.words_of(1)
        self.say(' '.join(start[:5]), final=False)               # o coro começa: prova nova e distintiva...
        self.page.clock.run_for(100)
        self.assertEqual(self.shown(), 'Estrofe 1 de 4')         # ...mas um único parcial ainda não basta
        self.say(' '.join(start[:5]), final=False)
        self.page.clock.run_for(100)
        self.assertEqual(self.shown(), 'Estrofe 1 de 4')         # e repetir o mesmo parcial também não
        self.say(' '.join(start[:7]), final=False)
        self.page.clock.run_for(100)
        self.say(' '.join(start[:9]), final=False)               # parciais diferentes que mantêm a prova confirmam
        self.assert_advanced_to(1)
        self.assertEqual(self.page.evaluate('__moves'), ['Coro'])

    def test_only_one_step_forward_even_when_a_later_slide_is_sung(self):
        self.start()
        later = self.words_of(2)                                   # a segunda estrofe cantada com a primeira na tela
        self.say(' '.join(later[:-1]), final=False)
        self.page.clock.run_for(500)
        self.assertEqual(self.shown(), 'Estrofe 1 de 4')           # nunca para i+1 por coincidir com um slide futuro
        self.say(' '.join(later), final=True)
        self.page.clock.run_for(2000)
        self.assertIn(self.shown(), ('Estrofe 1 de 4', 'Coro'))    # no máximo o passo único; reposicionar exige estrofe completa, exata e incompatível
        self.assertNotIn('Estrofe 2 de 4', self.page.evaluate('__moves'))

    def test_the_end_of_the_song_follows_the_configured_finish(self):
        self.start()
        n = len(self.labels)
        self.page.evaluate(f"H.rail.go({n - 1})")
        words = self.words_of(n - 1)
        self.say(' '.join(words[:-1]), final=True)
        self.page.clock.run_for(5000)
        self.assertEqual(self.shown(), self.labels[n - 1])          # o último slide também espera a última palavra
        self.say(' '.join(words), final=True)
        self.page.wait_for_function('() => !H.state.slide')         # finalização padrão: papel de parede

    def test_silence_loudness_and_the_meter_never_move_the_screen_but_text_alone_does(self):
        self.start()
        self.page.clock.fast_forward(60000)                         # silêncio longo, com o medidor ligado
        self.assertEqual(self.shown(), 'Estrofe 1 de 4')
        self.page.clock.run_for(5000)
        self.assertEqual(self.shown(), 'Estrofe 1 de 4')
        self.say(self.raw[0].replace('\n', ' '), final=True)         # sem nenhum campo de confiança nem de áudio
        self.assert_advanced_to(1)

    def test_audio_is_not_an_input_of_the_follow_code(self):
        for name in ('auto.js', 'voice-adapt.js', 'voice-follow.js'):
            source = (ROOT / 'js' / name).read_text('utf-8')
            for forbidden in ('voiceAudio', 'getFloatTimeDomainData', 'AnalyserNode', 'peak', 'confidence'):
                self.assertNotIn(forbidden, source, f'{name} usa {forbidden}')

    def test_reconnection_drops_the_unfinished_partial_but_keeps_confirmed_text(self):
        self.start()
        words = self.words_of(0)
        cut = self.last_line_start(0)
        # Parcial de uma sessão que cai: não vale na sessão nova.
        self.say(' '.join(words[:cut]), final=False)
        self.page.evaluate('__sr.drop()')
        self.page.clock.run_for(1500)
        self.assertTrue(self.page.evaluate('__sr.active') >= 1)
        self.say(' '.join(words[cut:]), final=True)
        self.page.clock.run_for(3000)
        self.assertEqual(self.shown(), 'Estrofe 1 de 4')
        # O que o reconhecedor já confirmou (final) antes de cair continua valendo: pausa antes da última linha.
        self.page.evaluate('H.rail.go(0)')
        self.say(' '.join(words[:cut]), final=True)
        self.page.evaluate('__sr.drop()')
        self.page.clock.run_for(1500)
        self.say(' '.join(words[cut:]), final=True)
        self.assert_advanced_to(1)

    def test_changing_the_listening_session_or_the_input_restarts_the_estimates(self):
        self.start()
        self.sing(0, 130); self.sing(1, 130)
        self.assertEqual(self.params()['confirm'], 1)
        self.page.evaluate('H.voiceAdapt.reset()')                  # troca de entrada
        snap = self.params()
        self.assertEqual((snap['confirm'], snap['samples']['pace']), (2, 0))
        self.sing(2, 130)
        self.page.click('#vToggle')                                  # desliga a escuta: nova escuta, nova base
        expect(self.page.locator('#vState')).to_have_attribute('data-state', 'off')
        self.assertEqual(self.params()['samples']['pace'], 0)

    def test_the_full_catalog_ends_only_with_the_last_word_and_advances_once_with_the_whole_text(self):
        result = self.page.evaluate("""() => {
          const words = (s) => H.norm(s).split(/[^a-z]+/).filter(Boolean);
          const P = H.voiceAdapt.tracker('song').params();
          const out = { cases: 0, early: 0, skipped: 0, full: 0, replay: 0, replayEarly: 0, noWordLine: 0 };
          const slidesOf = (h) => {                               // as mesmas estrofes e o mesmo gerador de slides do aplicativo
            const stanzas = [];
            (h.estrofes || []).forEach((e, i) => { stanzas.push({ text: e }); if (i === 0 && h.coro) stanzas.push({ text: h.coro, coro: true }); });
            if (!stanzas.length && h.coro) stanzas.push({ text: h.coro, coro: true });
            return H.buildSlides(stanzas, 'Harpa Cristã ' + h.numero, H.state.style.repeatChorus);
          };
          for (const hymn of H.harpa.all()) {
            const slides = slidesOf(hymn);
            for (let i = 0; i + 1 < slides.length; i++) {
              const lines = H.auto.lyricLines(slides[i].blocks[0].text);  // só o que é cantado: sem ponto isolado nem crédito
              if (slides[i].label === 'Coro' || lines.length < 2) continue;
              out.cases++;
              const prefix = lines.slice(0, -1).flat(), all = lines.flat();
              const early = H.auto.judge(slides, i, prefix, P).verdict;
              if (early) { out.early++; if (early.to !== i + 1) out.skipped++; }
              const full = H.auto.judge(slides, i, all, P).verdict;
              if (full && full.to === i + 1 && full.kind === 'clean') out.full++;
              if (out.cases % 5 === 0) {                      // um replay palavra por palavra em uma de cada cinco estrofes
                out.replay++;
                for (let n = 2; n < all.length; n++) { if (H.auto.judge(slides, i, all.slice(0, n), P).verdict) { out.replayEarly++; break; } }
              }
            }
          }
          return out;
        }""")
        print('\nacervo (juiz, texto exato):', result)
        self.assertGreater(result['cases'], 2000)
        self.assertEqual(result['early'], 0)
        self.assertEqual(result['skipped'], 0)
        self.assertEqual(result['replayEarly'], 0)
        self.assertEqual(result['full'], result['cases'])

    def test_hesitations_widen_the_alignment_window_and_clean_singing_narrows_it_again(self):
        self.start()
        base = self.params()['look']
        for i in (0, 1):                                  # muitas palavras a mais: "ahn", repetições
            noisy = []
            for k, w in enumerate(self.words_of(i)):
                noisy.append(w)
                if k % 2:
                    noisy.append('ahn')
            self.sing(i, 300, words=noisy, expect_hold=False)
            self.page.clock.run_for(1500)
        wide = self.params()['look']
        self.assertGreater(wide, base + 0.4)
        self.assertLessEqual(wide, 6)
        for i in (2, 3, 4):
            self.sing(i, 200)
            self.assert_advanced_to(i + 1)
        self.assertLess(self.params()['look'], wide - 0.3)

    def test_the_served_files_are_the_ones_loaded_and_match_the_offline_cache(self):
        got = self.page.evaluate("""async () => {
          const sw = await (await fetch('sw.js', { cache: 'no-store' })).text();
          const listed = JSON.parse(sw.slice(sw.indexOf('{'), sw.indexOf('};') + 1));
          const out = {};
          for (const name of ['js/voice-adapt.js', 'js/auto.js', 'js/voice-follow.js', 'js/voice.js']) {
            const bytes = await (await fetch(name, { cache: 'no-store' })).arrayBuffer();
            const digest = await crypto.subtle.digest('SHA-256', bytes);
            out[name] = [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('') === listed[name];
          }
          out.loaded = [typeof H.voiceAdapt, typeof H.auto.judge, typeof H.auto.setSens, [...document.scripts].some((s) => s.src.endsWith('js/voice-adapt.js'))];
          return out;
        }""")
        self.assertEqual(got.pop('loaded'), ['object', 'function', 'undefined', True])
        self.assertTrue(all(got.values()), got)


class AdaptiveReadingTest(VoiceCase):
    """Leitura bíblica: o versículo só passa depois da última palavra, a qualquer ritmo."""

    OVERRIDES = {(42, 3, i + 1): text for i, text in enumerate(JOAO_3)}

    def start_reading(self):
        self.listen()
        self.utter('João três versículo um')
        self.expect_shown('João 3:1')

    def verse(self):
        return int(self.shown().split(':')[-1])

    def read(self, k, step, words=None, stutter=False):
        words = words or JOAO_3[k].split()
        for n in range(1, len(words)):
            heard = words[:n]
            if stutter and n > 3 and n % 5 == 0:
                heard = heard + [heard[-1]]                         # gagueira: a última palavra se repete
            self.say(' '.join(heard), final=False)
            self.page.clock.run_for(step)
            self.assertEqual(self.verse(), k + 1, f'antecipou no versículo {k + 1} com {n}/{len(words)} palavras')
        self.say(' '.join(words), final=True)
        self.page.wait_for_function('([want]) => H.state.slide && H.state.slide.label === want', arg=[f'João 3:{k + 2}'])

    def test_slow_then_fast_reading_never_runs_ahead_even_in_similar_verses(self):
        self.start_reading()
        for k, step in enumerate([900, 1100, 250, 130, 130, 1200, 150, 150]):  # os versículos 3 e 5 são quase iguais
            self.read(k, step, stutter=(k % 2 == 1))

    def test_a_prefix_of_all_but_the_last_word_stays_and_the_next_verse_start_recovers(self):
        self.start_reading()
        words = JOAO_3[0].split()
        self.say(' '.join(words[:-1]), final=True)
        self.page.clock.run_for(20000)
        self.assertEqual(self.verse(), 1)
        self.say(' '.join(JOAO_3[1].split()[:4]), final=False)       # o versículo seguinte começa: prova nova
        self.page.wait_for_function('() => H.state.slide.label === "João 3:2"')

    def test_the_reading_parameters_respond_to_the_pace(self):
        self.start_reading()
        for k in range(3):
            self.read(k, 140)
        fast = self.page.evaluate('H.voiceAdapt.snapshot().read')
        for k in range(3, 6):
            self.read(k, 1500, stutter=True)
        slow = self.page.evaluate('H.voiceAdapt.snapshot().read')
        print('\nleitura (rápido, lento):', [(round(s['pace'], 1), round(s['instab'], 2), s['confirm']) for s in (fast, slow)])
        self.assertGreater(fast['pace'], slow['pace'] * 2)
        self.assertGreaterEqual(slow['confirm'], fast['confirm'])

    def test_the_end_of_a_verse_needs_the_last_word_in_the_synthetic_case_too(self):
        self.listen()
        self.utter('Lucas doze versículo seis')
        self.expect_shown('Lucas 12:6 – ACF')
        words = verse_words(6).split()
        self.say(' '.join(words[:-1]), final=False)                  # 7 de 8 palavras: continua no atual
        self.page.clock.run_for(5000)
        self.assertEqual(self.shown(), 'Lucas 12:6')
        self.say(' '.join(words[:-1]), final=True)
        self.page.clock.run_for(5000)
        self.assertEqual(self.shown(), 'Lucas 12:6')
        self.say(' '.join(words), final=True)
        self.expect_shown('Lucas 12:7 – ACF')

    def test_bible_hymn_bible_does_not_carry_the_progress_from_one_text_to_the_other(self):
        self.listen()
        self.utter('Lucas doze versículo seis')
        self.expect_shown('Lucas 12:6 – ACF')
        words = verse_words(6).split()
        self.say(' '.join(words[:-1]), final=False)                  # sete palavras do versículo 6
        self.page.clock.run_for(300)
        self.utter('Harpa Cristã quinze')
        self.assertEqual(self.shown(), 'Estrofe 1 de 4')
        lines = self.page.evaluate("H.rail.meta().slides[0].blocks[0].text.split('\\n')")
        self.say(' '.join(lines[:-1]).replace('\n', ' '), final=False)  # a estrofe sem a última linha
        self.page.clock.run_for(300)
        self.assertEqual(self.shown(), 'Estrofe 1 de 4')
        self.utter('Lucas doze versículo seis')
        self.expect_shown('Lucas 12:6 – ACF')
        self.say(words[-1], final=False)                              # só a última palavra do versículo
        self.page.clock.run_for(3000)
        self.assertEqual(self.shown(), 'Lucas 12:6')                  # a sobra de antes não conta
        self.utter('Harpa Cristã quinze')
        self.say(lines[-1], final=False)                              # só a última linha da estrofe
        self.page.clock.run_for(3000)
        self.assertEqual(self.shown(), 'Estrofe 1 de 4')


class AdaptiveLedgerTest(VoiceCase):
    """O razão de resultados: revisão, reenvio e fala nova são coisas diferentes."""

    def test_revisions_repeats_and_new_speech_are_told_apart(self):
        got = self.page.evaluate("""() => {
          const ledger = H.voiceAdapt.ledger((t) => t.split(' ').filter(Boolean));
          const feed = (type, text, key) => { const u = ledger.feed({ type, text, key }); return [u.isNew, u.grown, u.revised, u.shrank, u.duplicate]; };
          const out = {};
          out.first = feed('interim', 'a b c', '1:0');
          out.grow = feed('interim', 'a b c d', '1:0');
          out.repeat = feed('interim', 'a b c d', '1:0');
          out.fix = feed('interim', 'a x c d e', '1:0');
          out.shrink = feed('interim', 'a x c', '1:0');
          out.final = feed('final', 'a x c d e f', '1:0');
          out.words = ledger.words().join(' ');
          ledger.consumeTo(4);
          out.afterUse = ledger.words().join(' ');
          out.sameKeyAgain = feed('interim', 'a x c d e f g', '1:0'); // a mesma fala cresce depois do que já valeu
          out.fresh = ledger.words().join(' ');
          out.again = feed('final', 'a b c', '1:1');                   // o mesmo texto em outro índice é fala nova
          out.newWords = ledger.words().join(' ');
          out.settledFinal = ledger.settled(6);                         // tudo isso veio de resultados finais
          feed('interim', 'p q', '1:2');
          out.settledPartial = ledger.settled(8);                       // 'p q' ainda é parcial
          feed('interim', 'x y', '2:0');                               // sessão nova: o parcial antigo sai, o final fica
          out.reconnect = ledger.words().join(' ');
          return out;
        }""")
        self.assertEqual(got['first'], [True, 3, False, False, False])
        self.assertEqual(got['grow'], [False, 1, False, False, False])
        self.assertEqual(got['repeat'], [False, 0, False, False, True])
        self.assertEqual(got['fix'], [False, 1, True, False, False])
        self.assertEqual(got['shrink'], [False, 0, False, True, False])
        self.assertEqual(got['words'], 'a x c d e f')
        self.assertEqual(got['afterUse'], 'e f')
        self.assertEqual(got['fresh'], 'e f g')
        self.assertEqual(got['again'], [True, 3, False, False, False])
        self.assertEqual(got['newWords'], 'e f g a b c')
        self.assertEqual((got['settledFinal'], got['settledPartial']), (True, False))
        self.assertEqual(got['reconnect'], 'e f g a b c x y')

    def test_estimator_is_bounded_smooth_and_needs_recent_consistent_data(self):
        got = self.page.evaluate("""() => {
          const t = H.voiceAdapt.tracker('song'); t.reset();
          const out = { steps: [], sparse: null, varied: null, bad: [] };
          const update = (grown, revised = false) => ({ key: 'k', isNew: false, final: false, grown, revised, shrank: false, duplicate: false });
          let now = 1000;
          t.observe({ key: 'k', isNew: true, final: false, grown: 1, revised: false, shrank: false, duplicate: false }, now);
          // dado escasso: uma amostra mal move a estimativa
          now += 400; t.observe(update(1), now);
          out.sparse = t.snapshot(now).pace;
          // dados consistentes: 2,5 palavras/s por muito tempo
          for (let i = 0; i < 40; i++) { now += 400; t.observe(update(1), now); }
          out.consistent = t.snapshot(now).pace;
          // dados variados: alterna 0,4 e 4 palavras/s; a estimativa fica entre os dois
          for (let i = 0; i < 40; i++) { now += i % 2 ? 250 : 1000; t.observe(update(1), now); }
          out.varied = t.snapshot(now).pace;
          // atrasos anormais e pausas não viram amostra
          t.reset();
          t.observe({ key: 'k', isNew: true, final: false, grown: 1, revised: false, shrank: false, duplicate: false }, 0);
          t.observe(update(1), 400);
          const before = t.snapshot(400).samples.pace;
          t.observe(update(3), 30400); t.observe(update(3), 38400);
          out.ignored = t.snapshot(38400).samples.pace - before;
          t.reset(); now = 100000;
          t.observe({ key: 'k', isNew: true, final: false, grown: 1, revised: false, shrank: false, duplicate: false }, now);
          // entregas agrupadas (menos de 300 ms) não inflam o ritmo
          now += 400; t.observe(update(1), now);
          for (let i = 0; i < 5; i++) { now += 20; t.observe(update(1), now); }
          out.batched = t.snapshot(now).pace;
          // muda para uma voz muito mais lenta: segue a mudança sem ficar presa à primeira
          for (let i = 0; i < 30; i++) { now += 1800; t.observe(update(1), now); }
          out.changed = t.snapshot(now).pace;
          for (const s of [out.sparse, out.consistent, out.varied, out.batched, out.changed]) if (!(s > 0.05 && s < 12)) out.bad.push(s);
          return out;
        }""")
        self.assertEqual(got['bad'], [])
        self.assertGreater(got['sparse'], 1.3)                  # com uma amostra, continua perto da partida (1,6)
        self.assertLess(got['sparse'], 1.9)
        self.assertGreater(got['consistent'], 2.2)              # com dados consistentes, vai para onde eles estão
        self.assertTrue(0.6 < got['varied'] < 3.5, got['varied'])
        self.assertEqual(got['ignored'], 0)                     # 30 s e 8 s sem fala (atraso anormal, pausa) não viram amostra de ritmo
        self.assertLess(got['batched'], 4)
        self.assertLess(got['changed'], 1.0)                    # acompanha a troca de pessoa


class CatalogNormalizationTest(VoiceCase):
    """Auditoria do acervo (640 hinos): o que não é cantado não pode virar palavra obrigatória.

    A letra projetada não muda (o ponto isolado e o crédito de autoria continuam no telão); só o modelo do
    acompanhamento ignora a pontuação sozinha, os créditos e a marcação "(bis)", e repete a linha marcada.
    """

    def follow(self, number, label):
        self.listen()
        self.page.evaluate(f"H.harpa.lib.select({number}, true)")
        self.assertTrue(self.page.evaluate('H.auto.follow(true)'))
        self.labels = self.page.evaluate("H.rail.meta().slides.map((s) => s.label)")
        self.raw = self.page.evaluate("H.rail.meta().slides.map((s) => s.blocks[0].text)")
        self.index = self.labels.index(label)
        self.page.evaluate(f'H.rail.go({self.index})')
        self.assertEqual(self.shown(), label)

    def real_lines(self, credit_prefixes=('Autor:',)):
        return [line for line in self.raw[self.index].split('\n')
                if any(ch.isalpha() for ch in line) and not line.startswith(credit_prefixes)]

    def assert_text_is_preserved(self, fragment):
        self.assertIn(fragment, self.page.evaluate('H.state.slide.blocks[0].text'))
        self.assertIn(fragment, self.raw[self.index])

    def sing_lines(self, lines, final=True):
        self.say(' '.join(lines), final=final)
        self.page.clock.run_for(3000)

    def check_stanza(self, number, label, preserved, expected_next):
        self.follow(number, label)
        lines = self.real_lines()
        self.assert_text_is_preserved(preserved)
        self.sing_lines(lines[:-1])                       # falta a última linha cantável
        self.assertEqual(self.shown(), label)
        self.sing_lines(lines[-1:])                       # agora está completa: avança uma vez, sem esperar crédito nem ponto
        if expected_next is None:
            self.page.wait_for_function('() => !H.state.slide')
        else:
            self.assertEqual(self.shown(), expected_next)

    def test_hymn_295_stanza_2_last_line_is_only_a_period(self):
        self.check_stanza(295, 'Estrofe 2 de 5', '\n.', 'Coro')

    def test_hymn_380_stanza_4_last_line_is_only_a_period(self):
        self.check_stanza(380, 'Estrofe 4 de 7', '\n.', 'Estrofe 5 de 7')

    def test_hymn_15_stanza_4_credit_is_inside_the_lyrics(self):
        self.check_stanza(15, 'Estrofe 4 de 4', 'Autor: D.I.W Dr Isaac Watts', 'Coro')

    def test_hymn_33_last_stanza_credit_is_inside_the_lyrics_and_the_song_ends(self):
        self.check_stanza(33, 'Estrofe 5 de 5', 'Autor: F.C Fanny Crosby', None)

    def test_the_credit_alone_never_moves_the_screen_and_is_not_required(self):
        self.follow(15, 'Estrofe 4 de 4')
        self.sing_lines(['Autor', 'D.I.W', 'Dr', 'Isaac', 'Watts'])
        self.assertEqual(self.shown(), 'Estrofe 4 de 4')
        lines = self.real_lines()
        self.sing_lines(lines[:-1] + ['Autor: D.I.W Dr Isaac Watts'])   # a última linha cantável continua faltando
        self.assertEqual(self.shown(), 'Estrofe 4 de 4')

    def test_a_marked_repetition_is_sung_twice_before_the_chorus_passes(self):
        self.follow(620, 'Coro')                          # "Eu vou chegar à Glória (bis)"
        once = [line.replace('(bis)', '').strip() for line in self.raw[self.index].split('\n')]
        self.sing_lines(once)
        self.assertEqual(self.shown(), 'Coro')            # cantada uma vez só: ainda falta a repetição
        twice = once[:3] + [once[2]] + once[3:]
        self.page.evaluate(f'H.rail.go({self.index})')
        self.sing_lines(twice)
        self.assertEqual(self.shown(), self.labels[self.index + 1])

    def test_the_normalization_keeps_the_original_text_and_drops_only_what_is_not_sung(self):
        got = self.page.evaluate(r"""() => H.auto.lyricLines(['Autor: Fulano', '.', 'Linha um', '2 Linha dois (bis)', 'Letra: Beltrano',
          'Autor da vida. Cristo, Deus!', 'Verso final (2x)', '- “Fala do diálogo”', '   ', 'Música: X'].join('\n')).map((l) => l.join(' '))""")
        self.assertEqual(got, ['linha um', 'linha dois', 'linha dois', 'autor da vida cristo deus', 'verso final', 'verso final', 'fala do dialogo'])

    def test_audit_of_the_640_hymns_finds_exactly_the_known_problems(self):
        audit = self.page.evaluate(r"""() => {
          const out = { hymns: H.harpa.all().length, noWords: [], credits: [], repeats: [], emptyLast: 0, creditsLeft: 0, units: 0 };
          const CREDIT = /^\s*(autor|autora|autores|letra|musica|traducao|versao|compositor|compositora|fonte)\s*:/;
          const parts = (h) => [...(h.estrofes || []).map((e, i) => ['Estrofe ' + (i + 1), e]), ...(h.coro ? [['Coro', h.coro]] : [])];
          for (const h of H.harpa.all()) for (const [name, text] of parts(h)) {
            const unit = H.auto.unit({ blocks: [{ text }] });
            out.units++;
            if (!unit.exp.length) out.emptyLast++;
            const raw = text.split(/\r?\n/);
            const sung = H.auto.lyricLines(text);
            if (raw.some((l) => l.trim() && !/[A-Za-zÀ-ÿ]/.test(l))) out.noWords.push(h.numero + ' ' + name);
            if (raw.some((l) => CREDIT.test(H.norm(l)))) out.credits.push(h.numero + ' ' + name);
            if (raw.some((l) => /\(\s*(bis|\d\s*x|x\s*\d)\s*\)\s*$|\s\bbis\b\s*$/i.test(l))) out.repeats.push(h.numero + ' ' + name);
            if (sung.some((words) => words.includes('autor') && words.length > 3 && /^autor$/.test(words[0]) && raw.some((l) => CREDIT.test(H.norm(l))))) out.creditsLeft++;
          }
          return out;
        }""")
        print('\nauditoria do acervo:', audit)
        self.assertEqual(audit['hymns'], 640)
        self.assertEqual(sorted(audit['noWords']), ['295 Estrofe 2', '380 Estrofe 4'])
        self.assertEqual(sorted(audit['credits']), ['15 Estrofe 4', '33 Estrofe 5'])
        self.assertEqual(audit['repeats'], ['620 Coro'])
        self.assertEqual(audit['emptyLast'], 0)
        self.assertEqual(audit['creditsLeft'], 0)


class ReconnectionTest(VoiceCase):
    """Depois de uma reconexão o que o reconhecedor já confirmou continua valendo, mas não vale duas vezes."""

    def setup_hymn_4(self):
        self.listen()
        self.page.evaluate("H.harpa.lib.select(4, true)")   # estrofe 1: a última linha repete a segunda ("Deus velará por ti")
        self.assertTrue(self.page.evaluate('H.auto.follow(true)'))
        raw = self.page.evaluate("H.rail.meta().slides[0].blocks[0].text")
        self.lines = [line for line in raw.split('\n') if any(ch.isalpha() for ch in line)]
        self.assertEqual(self.lines[-1].lower().rstrip('.;,'), self.lines[1].lower().rstrip('.;,'))
        self.assertEqual(self.shown(), 'Estrofe 1 de 5')

    def reconnect(self):
        self.page.evaluate('__sr.drop()')
        self.page.clock.run_for(1500)
        self.assertGreaterEqual(self.page.evaluate('__sr.active'), 1)

    def test_a_replayed_final_after_reconnecting_is_not_counted_twice(self):
        self.setup_hymn_4()
        before = ' '.join(self.lines[:3])
        self.say(before, final=True)                       # sessão 1: três linhas, o telão espera a última
        self.page.clock.run_for(3000)
        self.assertEqual(self.shown(), 'Estrofe 1 de 5')
        words = self.page.evaluate('H.auto.heard().length')
        self.reconnect()
        self.say(before, final=True)                       # sessão 2: o reconhecedor repete o mesmo final
        self.page.clock.run_for(3000)
        self.assertEqual(self.page.evaluate('H.auto.heard().length'), words)          # não dobrou
        self.assertEqual(self.shown(), 'Estrofe 1 de 5')   # sem ele, a repetição emprestava a última linha (igual à segunda)
        self.say(self.lines[3], final=True)                # a última linha de verdade vale
        self.page.wait_for_function('() => H.state.slide.label !== "Estrofe 1 de 5"')

    def test_the_same_text_sung_again_later_in_the_new_session_does_count(self):
        self.setup_hymn_4()
        before = ' '.join(self.lines[:3])
        self.say(before, final=True)
        self.page.clock.run_for(3000)
        self.reconnect()
        self.say('a paz do Senhor irmãos', final=True)     # a sessão nova começa com outra fala
        self.page.clock.run_for(6000)                      # e só muito depois o coral volta a cantar as mesmas linhas
        self.say(before, final=True)
        self.page.wait_for_function('() => H.state.slide.label !== "Estrofe 1 de 5"')

    def test_an_unfinished_partial_does_not_survive_the_reconnection(self):
        self.setup_hymn_4()
        self.say(' '.join(self.lines[:3]), final=False)
        self.reconnect()
        self.assertEqual(self.page.evaluate('H.auto.heard().length'), 0)

    def test_the_ledger_replay_rules(self):
        got = self.page.evaluate(r"""() => {
          const ledger = H.voiceAdapt.ledger((t) => t.split(' ').filter(Boolean));
          const feed = (type, text, key) => ledger.feed({ type, text, key });
          feed('final', 'um dois tres quatro cinco', '1:0');
          const out = {};
          feed('final', 'um dois tres quatro cinco', '2:0');           // sessão nova repete o final inteiro
          out.replayed = ledger.words().join(' ');
          feed('final', 'um dois tres quatro cinco seis sete', '2:1');   // a repetição seguida de fala nova: só a nova vale
          out.extra = ledger.words().join(' ');
          feed('final', 'um dois', '3:0');                             // menos de 4 palavras iguais: fala nova, não reenvio
          out.short = ledger.words().slice(-2).join(' ');
          return out;
        }""")
        self.assertEqual(got['replayed'], 'um dois tres quatro cinco')
        self.assertEqual(got['extra'], 'um dois tres quatro cinco seis sete')
        self.assertEqual(got['short'], 'um dois')


class IndependenceTest(VoiceCase):
    """Canto e leitura se adaptam cada um com as próprias medidas."""

    def snap(self):
        return self.page.evaluate('H.voiceAdapt.snapshot()')

    def test_reading_and_singing_do_not_feed_each_others_estimates(self):
        self.listen()
        self.utter('Lucas doze versículo seis')
        self.expect_shown('Lucas 12:6 – ACF')
        for v in (6, 7, 8):                               # leitura lenta
            words = verse_words(v).split()
            for n in range(1, len(words)):
                self.say(' '.join(words[:n]), final=False)
                self.page.clock.run_for(1500)
            self.say(' '.join(words), final=True)
            self.page.clock.run_for(100)
        reading = self.snap()
        self.assertEqual(reading['song']['samples']['pace'], 0)            # o canto não ouviu nada
        self.assertLess(reading['read']['pace'], 1.6)   # bem abaixo da partida (2,6)
        self.utter('Harpa Cristã quinze')                                  # canto rápido, sem nenhum versículo no ar
        text = self.page.evaluate("H.rail.meta().slides[0].blocks[0].text").replace('\n', ' ').split()
        for n in range(1, len(text)):
            self.say(' '.join(text[:n]), final=False)
            self.page.clock.run_for(120)
        singing = self.snap()
        self.assertGreater(singing['song']['pace'], 3)
        self.assertEqual(singing['read']['samples'], reading['read']['samples'])  # a leitura não ouviu o canto
        self.assertAlmostEqual(singing['read']['pace'], reading['read']['pace'], delta=0.4)


class SuddenChangeTest(VoiceCase):
    def test_a_sudden_sustained_change_replaces_the_past_within_a_few_samples(self):
        got = self.page.evaluate(r"""() => {
          const t = H.voiceAdapt.tracker('song'); t.reset();
          const u = (grown) => ({ key: 'k', isNew: false, final: false, grown, revised: false, shrank: false, duplicate: false });
          let now = 1000; t.observe({ key: 'k', isNew: true, final: false, grown: 1, revised: false, shrank: false, duplicate: false }, now);
          for (let i = 0; i < 16; i++) { now += 250; t.observe(u(1), now); }    // 4 palavras por segundo
          const fast = t.snapshot(now).pace;
          const trail = [];
          for (let i = 0; i < 6; i++) { now += 1700; t.observe(u(1), now); trail.push(+t.snapshot(now).pace.toFixed(2)); }  // outra pessoa: 0,6 por segundo
          return { fast, trail };
        }""")
        self.assertGreater(got['fast'], 3)
        self.assertLess(got['trail'][-1], got['fast'] / 3)                  # em 6 amostras já está perto do novo ritmo
        self.assertTrue(all(b <= a + 0.05 for a, b in zip(got['trail'], got['trail'][1:])), got['trail'])  # sem oscilar
