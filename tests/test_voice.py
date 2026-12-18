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
        for rate, seed in [(0.10, 2), (0.15, 4)]:
            with self.subTest(rate=rate, seed=seed):
                self.page.reload()
                expect(self.page.locator('#projStatus')).to_contain_text('conectada')
                self.page.clock.install()
                texts = self.start_singing()
                labels = self.page.evaluate("H.rail.meta().slides.map((s) => s.label)")
                for i, text in enumerate(texts):
                    words = garble(text.replace('\n', ' ').split(), rate, seed * 100 + i)
                    for n in range(3, len(words), 3):
                        self.say(' '.join(words[:n]), final=False)
                    self.say(' '.join(words))
                    self.page.clock.fast_forward(3000)
                    expected = labels[i + 1] if i + 1 < len(labels) else None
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

    def test_sensitivity_setting_and_restore(self):
        self.page.click('#tabs [data-tab="config"]')
        slider = self.page.locator('#vSens')
        expect(slider).to_have_value('6')
        slider.fill('9')
        self.assertAlmostEqual(self.page.evaluate('H.auto.cfg.voiceSens'), 0.4)
        self.page.click('#vSensReset')
        expect(slider).to_have_value('6')
        self.assertAlmostEqual(self.page.evaluate('H.auto.cfg.voiceSens'), 0.55)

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
                for required in ['js/voice.js', 'js/voice-nlu.js', 'js/voice-speech.js', 'js/voice-audio.js', 'js/voice-follow.js', 'css/voice.css']:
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
