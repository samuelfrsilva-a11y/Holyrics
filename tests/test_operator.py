"""Regressão do palco, do acervo e dos roteiros em duas janelas Chromium reais."""
import json
import re
import os
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]


class QuietServer(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.endswith("/index.html"):
            self.send_response(301)
            self.send_header("Location", "./")
            self.end_headers()
            return
        super().do_GET()

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    # O service worker baixa todos os arquivos de uma vez: a fila padrão (5) derruba conexões.
    request_queue_size = 128


def edition(name):
    return [{"chapters": [[f"{name} livro {book} capítulo {ch} verso {v}" for v in range(1, 21)]
                          for ch in range(1, 5)]} for book in range(1, 67)]


class OperatorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = Server(("127.0.0.1", 0), partial(QuietServer, directory=ROOT.parent))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/{ROOT.name}/"
        cls.driver = sync_playwright().start()
        cls.browser = cls.driver.chromium.launch(executable_path=os.getenv("CHROMIUM_BINARY") or None,
                                                 args=["--no-sandbox","--disable-dev-shm-usage"])

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.driver.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.ctx = self.browser.new_context(viewport={"width": 1366, "height": 768})
        self.errors = []
        self.ctx.on('page', lambda p: p.on('pageerror', lambda err: self.errors.append(str(err))))
        self.ctx.route('https://cdn.jsdelivr.net/**', lambda r: r.fulfill(
            json=edition(r.request.url.split('/')[-1][:3]), headers={'access-control-allow-origin':'*'}))
        # Busca por trecho (Letras.mus.br) sem rede nos testes; cada teste pode substituir.
        self.letras([], {})
        self.page = self.ctx.new_page()
        self.page.goto(self.url)
        expect(self.page.locator('#bStatus')).to_contain_text('disponível offline')

    def tearDown(self):
        self.ctx.close()
        self.assertEqual(self.errors, [])

    def tab(self, name):
        self.page.locator(f'#tabs [data-tab="{name}"]').click()

    def letras(self, docs, highlighting):
        """Simula o autocompletar do Letras.mus.br, que responde em JSONP."""
        body = json.dumps({'response': {'numFound': len(docs), 'docs': docs}, 'highlighting': highlighting})
        self.ctx.route('https://solr.sscdn.co/**', lambda r: r.fulfill(
            body='LetrasSug(' + body + ')',
            headers={'access-control-allow-origin': '*', 'content-type': 'application/json;charset=utf-8'}))

    def output(self, panel=None):
        panel = panel or self.page
        expect(panel.locator('#projStatus')).to_contain_text('conectada')
        for page in self.ctx.pages:
            if page.url.split('#')[0].endswith('/projetor.html') and page.opener() == panel:
                return page
        self.fail('Projeção não foi aberta ao entrar no site.')


    def hymn(self, n, live=False):
        self.tab('harpa')
        button = self.page.locator(f'#pane-harpa .tile[data-k="{n}"]')
        button.click()
        if live: self.page.locator('[data-a="proj"]').click()

    def test_preparation_and_reconnect(self):
        screen = self.output()
        self.hymn(1, True)
        live_text = screen.locator('.content .txt')
        expect(screen.locator('.ref')).to_contain_text('Harpa Cristã 1 ')
        first = live_text.text_content()
        self.page.locator('#pane-harpa .tile[data-k="2"]').click(modifiers=['Shift'])
        expect(live_text).to_have_text(first)
        self.page.locator('#cNext').click()
        expect(live_text).not_to_have_text(first)
        expect(screen.locator('.ref')).to_contain_text('Harpa Cristã 1 ')
        live = live_text.text_content()
        self.page.reload()
        expect(self.page.locator('#projStatus')).to_contain_text('conectada')
        expect(self.page.locator('#preview .txt')).to_have_text(live)
        self.page.locator('#cPrev').click()
        expect(live_text).to_have_text(first)
        screen.keyboard.press('b')
        expect(screen.locator('.cover')).to_have_class('cover on')
        screen.keyboard.press('Escape')
        expect(live_text).to_have_count(0)

    def test_separate_operators(self):
        first = self.output()
        self.hymn(1, True)
        second = self.ctx.new_page()
        second.goto(self.url)
        second.evaluate("H.toggleScreen('white')")
        other = self.output(second)
        expect(other.locator('.cover')).to_have_class('cover on white')
        expect(first.locator('.cover')).to_have_class('cover')
        expect(first.locator('.ref')).to_contain_text('Harpa Cristã 1 ')

    def test_bible_keyboard_range_and_invalid_reference(self):
        self.page.keyboard.press('F2')
        book = self.page.locator('#bqmIn')
        book.fill('s')
        expect(self.page.locator('#kqOptions button[aria-pressed="true"]')).to_have_text('Salmos (Sl)')
        # ↓ escolhe o livro destacado e passa ao capítulo.
        book.press('ArrowDown')
        inputs = self.page.locator('.kq-fields input')
        expect(inputs.nth(1)).to_be_focused()
        expect(book).to_have_value('Salmos')
        # Sem capítulo, ↓ não avança nem inventa um número.
        self.page.keyboard.press('ArrowDown')
        expect(inputs.nth(1)).to_be_focused()
        expect(inputs.nth(1)).to_have_value('')
        expect(self.page.locator('#kqHint')).to_contain_text('Escolha um capítulo')
        inputs.nth(1).fill('1')
        inputs.nth(1).press('Enter')
        expect(self.page.locator('#preview .txt')).to_have_count(0)
        inputs.nth(2).fill('2-3')
        inputs.nth(2).press('Enter')
        expect(self.page.locator('#kqPreview')).to_contain_text('Salmos 1:2-3')
        expect(self.output().locator('.txt')).to_have_count(0)
        inputs.nth(2).press('Enter')
        expect(self.page.locator('#preview .ref')).to_contain_text('Salmos 1:2-3')
        ref = self.page.locator('#bRef')
        ref.fill('Jo 3:999')
        ref.press('Enter')
        expect(self.page.locator('#preview .ref')).to_contain_text('Salmos 1:2-3')
        self.page.locator('#bCmp').click()
        expect(self.page.locator('#preview .block')).to_have_count(2)

    def test_song_editor_and_repertoire_file(self):
        self.tab('louvores')
        self.page.locator('[data-t="new"]').click()
        self.page.locator('#sT').fill('Ensaio')
        self.page.locator('#sL').fill('Primeira estrofe\n\nSegunda estrofe')
        self.page.locator('#sSave').click()
        expect(self.page.locator('#autoCard')).to_be_hidden()
        self.page.locator('[data-a="dep-add"]').click()
        self.page.locator('[data-dest="culto"]').click()
        self.tab('departamentos')
        expect(self.page.locator('.dep-item-label strong')).to_have_text('Ensaio')
        with self.page.expect_download() as download:
            self.page.locator('[data-file="export"]').click()
        data = json.loads(Path(download.value.path()).read_text('utf8'))
        self.assertEqual(len(data['groups']['culto']), 1)
        def load(payload):
            with self.page.expect_file_chooser() as chooser:
                self.page.locator('[data-file="import"]').click()
            chooser.value.set_files({'name':'roteiro.json', 'mimeType':'application/json',
                                     'buffer':json.dumps(payload).encode()})
        self.page.once('dialog',lambda dialog: dialog.accept())
        self.page.locator('[data-act="remove"]').click()
        expect(self.page.locator('.dep-item')).to_have_count(0)
        load(data)
        expect(self.page.locator('.dep-item')).to_have_count(1)
        load(data)
        expect(self.page.locator('#toast')).to_contain_text('importados')
        broken = json.loads(json.dumps(data))
        broken['groups']['culto'][0]['slides'] = []
        load(broken)
        expect(self.page.locator('#toast')).to_contain_text('Faltam slides')
        expect(self.page.locator('.dep-item')).to_have_count(1)
        self.page.reload()
        self.tab('departamentos')
        self.page.locator('[data-act="project"]').click()
        expect(self.page.locator('#preview .txt')).to_have_text('Primeira estrofe')

    def test_offline_cold_start_and_projector(self):
        self.page.wait_for_function('!!navigator.serviceWorker.controller')
        self.ctx.set_offline(True)
        self.page.reload()
        # O texto vem de navigator.onLine. Alguns Chromium sem interface (o do GitHub Actions) não o atualizam
        # com set_offline: nesse caso o texto de "Operando offline" não pode ser exigido; o resto do teste continua valendo.
        if self.page.evaluate('!navigator.onLine'):
            expect(self.page.locator('#offlineStatus')).to_contain_text('Operando offline')
        else:
            expect(self.page.locator('#offlineStatus')).to_contain_text('disponível offline')
        expect(self.page.locator('#bStatus')).to_contain_text('disponível offline')
        screen = self.output()
        self.hymn(1, True)
        expect(screen.locator('.ref')).to_contain_text('Harpa Cristã 1 ')

    def test_small_harpa_survives_reload(self):
        self.tab('harpa')
        with self.page.expect_file_chooser() as chooser:
            self.page.locator('#pane-harpa [data-t="imp"]').click()
        chooser.value.set_files(str(ROOT / 'dados' / 'harpa-modelo.json'))
        expect(self.page.locator('#pane-harpa .tile')).to_have_count(1)
        self.page.reload()
        self.tab('harpa')
        expect(self.page.locator('#pane-harpa .tile')).to_have_count(1)
        expect(self.page.locator('#pane-harpa .tile')).to_contain_text('exemplo')

    def test_v9_repertoire_migration(self):
        old = self.browser.new_context()
        try:
            old.add_init_script("""localStorage.setItem('ad-kasper:departamentos:v1', JSON.stringify({
              jovens: [{id:'antigo', type:'song', title:'Acervo v9', sourceId:'song:42',
                        slides:[{label:'Estrofe 1',blocks:[{text:'Conteúdo anterior'}]}]}]}));""")
            panel = old.new_page()
            panel.goto(self.url)
            panel.locator('[data-tab="departamentos"]').click()
            panel.locator('[data-group="jovens"]').click()
            expect(panel.locator('.dep-item-label strong')).to_have_text('Acervo v9')
            panel.locator('[data-act="project"]').click()
            expect(panel.locator('#preview .txt')).to_have_text('Conteúdo anterior')
        finally:
            old.close()

    def test_failed_song_write_keeps_editor(self):
        self.tab('louvores')
        self.page.locator('[data-t="new"]').click()
        self.page.locator('#sT').fill('Rascunho')
        self.page.locator('#sL').fill('Letra a recuperar')
        self.page.evaluate("""() => { Storage.prototype.setItem = () => { throw new DOMException('Limite','QuotaExceededError'); }; }""")
        self.page.locator('#sSave').click()
        expect(self.page.locator('#toast')).to_contain_text('Espaço insuficiente')
        expect(self.page.locator('#sL')).to_have_value('Letra a recuperar')

    def test_internet_lookup_and_save(self):
        song = {'id':42, 'trackName':'Cântico de ensaio','artistName':'Grupo de ensaio',
                'plainLyrics':'Aleluia, Jesus é o Senhor\nDois\nTrês\nQuatro\nCinco', 'duration':100}
        self.ctx.route('https://lrclib.net/**', lambda r: r.fulfill(json=[song],
                       headers={'access-control-allow-origin':'*'}))
        self.ctx.route('https://www.karalyr.com/**', lambda r: r.fulfill(json=[],
                       headers={'access-control-allow-origin':'*'}))
        self.ctx.route('https://api.lyrics.ovh/**', lambda r: r.fulfill(json={'data':[]},
                       headers={'access-control-allow-origin':'*'}))
        self.letras([], {})
        self.tab('internet')
        self.page.locator('#iQuery').fill('grupo cânti')
        self.page.locator('#iGo').click()
        self.page.locator('#iList .tile').first.click()
        expect(self.page.locator('#iPreview pre')).to_have_text(song['plainLyrics'])
        expect(self.output().locator('.txt')).to_have_count(0)
        expect(self.page.locator('#autoCard')).to_be_visible()
        self.page.locator('[data-a="save"]').click()
        self.tab('louvores')
        tile = self.page.locator('#pane-louvores .tile')
        expect(tile).to_contain_text('Cântico de ensaio')
        tile.click()
        expect(self.page.locator('#autoCard')).to_be_visible()
        expect(self.page.locator('#railList .slide')).to_have_count(2)

    def test_missing_record_offers_explicit_verified_alternative(self):
        from urllib.parse import parse_qs, urlsplit
        headers = {'access-control-allow-origin':'*'}
        song = {'trackName':'Aos Pés da Cruz','artistName':'Kleber Lucas','plainLyrics':'Aleluia ao Senhor Jesus'}
        def lrc(route):
            q = parse_qs(urlsplit(route.request.url).query)
            # A consulta ampla falha. A pesquisa por título encontra outra gravação.
            rows = [song] if q.get('track_name') == ['aos pes da cruz'] else []
            route.fulfill(json=rows, headers=headers)
        self.ctx.route('https://lrclib.net/**', lrc)
        self.ctx.route('https://www.karalyr.com/**',lambda r:r.fulfill(json=[],headers=headers))
        self.ctx.route('https://api.lyrics.ovh/**',lambda r:r.fulfill(json=(
            {'data':[{'title':'Aos Pés da Cruz','artist':{'name':'Baden Powell'}}]}
            if '/suggest/' in r.request.url else {}),headers=headers))
        self.letras([{'t':'1', 'id':'art1', 'txt':'Baden Powell', 'art':'Baden Powell', 'g':'Gospel/Religioso'}], {})
        self.tab('internet')
        self.page.locator('#iQuery').fill('aos pes da cruz')
        self.page.locator('#iGo').click()
        expect(self.page.locator('#iList > .tile')).to_contain_text('Kleber Lucas')
        self.page.locator('#iList summary').click()
        self.page.locator('#iList details .tile').click()
        expect(self.page.locator('#iPreview [data-send]')).to_be_disabled()
        self.page.locator('#iAlternatives button').click()
        expect(self.page.locator('#iPreview small')).to_have_text('Kleber Lucas')
        expect(self.page.locator('#iPreview pre')).to_have_text('Aleluia ao Senhor Jesus')
        expect(self.output().locator('.txt')).to_have_count(0)

    def test_internet_recovers_selected_record_as_sources_arrive(self):
        pending = []
        attempts = []
        headers = {'access-control-allow-origin':'*'}
        def lrclib(route):
            if 'track_name=' in route.request.url:
                route.fulfill(json=[], headers=headers)
            elif not attempts:
                attempts.append(1)
                route.abort('connectionreset')
            else:
                pending.append(route)
        self.ctx.route('https://lrclib.net/**', lrclib)
        self.ctx.route('https://www.karalyr.com/**', lambda r:r.fulfill(json=[], headers=headers))
        self.ctx.route('https://api.lyrics.ovh/**', lambda r:r.fulfill(
            json={'data':[{'title':'Ensaio', 'artist':{'name':'Grupo & Coral'}}]}
            if '/suggest/' in r.request.url else {}, headers=headers))
        self.letras([{'t':'1', 'id':'art2', 'txt':'Grupo & Coral', 'art':'Grupo & Coral', 'g':'Gospel/Religioso'}], {})
        self.tab('internet')
        self.page.locator('#iQuery').fill('ensaio')
        self.page.locator('#iGo').click()
        self.page.locator('#iList summary').click()
        self.page.locator('#iList .tile').first.click()
        expect(self.page.locator('#iPreview [data-send]')).to_be_disabled()
        self.assertTrue(pending)
        pending[0].fulfill(json=[{'trackName':'Ensaio','artistName':'Grupo e Coral',
                                 'plainLyrics':'Primeira linha'}],headers=headers)
        expect(self.page.locator('#iPreview pre')).to_have_text('Primeira linha')
        expect(self.output().locator('.txt')).to_have_count(0)
        self.page.locator('#iPreview [data-send]').click()
        expect(self.output().locator('.txt')).to_have_text('Primeira linha')

    def test_automatic_starts_pauses_and_clears(self):
        self.hymn(1, True)
        self.page.locator('#autoBtn').click()
        self.page.wait_for_function('H.auto.running')
        original = self.page.locator('#preview .txt').text_content()
        self.page.evaluate("H.toggleScreen('black')")
        self.page.locator('#autoBtn').click()
        self.page.evaluate("H.toggleScreen('black')")
        expect(self.page.locator('#preview .txt')).to_have_text(original)
        self.page.evaluate('H.clear()')
        self.assertFalse(self.page.evaluate('H.auto.running'))
    def test_internet_only_lists_gospel_recordings(self):
        headers = {'access-control-allow-origin':'*'}
        def lrc(route):
            route.fulfill(json=[
                {'id':1, 'trackName':'Quero Amar Você', 'artistName':'Cantor Sertanejo', 'plainLyrics':'Quero amar você\nSem medo de errar'},
                {'id':2, 'trackName':'Quero Amar Você (Clipe Oficial)', 'artistName':'Ministério Vida',
                 'plainLyrics':'Aleluia, Jesus é o Senhor\nQuero amar você'},
                {'id':3, 'trackName':'Quero Amar Você', 'artistName':'Ministério Vida',
                 'plainLyrics':'Aleluia, Jesus é o Senhor\nQuero amar você'},
            ], headers=headers)
        self.ctx.route('https://lrclib.net/**', lrc)
        self.ctx.route('https://api.lyrics.ovh/**', lambda r: r.fulfill(json={'data':[
            {'title':'Quero Amar Você', 'artist':{'name':'Banda Pop'}}]}, headers=headers))
        self.letras([
            {'t':'2', 'g':'Sertanejo', 'id':'mus1', 'txt':'Quero Amar Você', 'art':'Cantor Sertanejo', 'h':900},
            {'t':'2', 'g':'Gospel/Religioso', 'id':'mus2', 'txt':'Quero Amar Você', 'art':'Ministério Vida', 'h':100},
            {'t':'1', 'id':'art1', 'txt':'Banda Pop', 'art':'Banda Pop', 'g':'Pop,Rock'},
        ], {})
        self.tab('internet')
        self.page.locator('#iQuery').fill('quero amar você')
        self.page.locator('#iGo').click()
        lead = self.page.locator('#iLead')
        expect(lead).not_to_contain_text('consultando')
        expect(self.page.locator('#iList .tile')).to_have_count(1)
        expect(self.page.locator('#iList')).to_contain_text('Ministério Vida')
        for other in ('Sertanejo', 'Banda Pop', 'Clipe'):
            expect(self.page.locator('#iList')).not_to_contain_text(other)

    def test_slide_times_follow_the_recording(self):
        self.tab('internet')
        slides = [{'label':'Estrofe 1 de 2', 'blocks':[{'text':'Pai, eu quero te amar\nTocar o teu coração'}]},
                  {'label':'Estrofe 2 de 2', 'blocks':[{'text':'Quando lutas vierem\nFirmado em ti eu estarei'}]}]
        synced = {'lines':[{'t':7.65,'n':'pai eu quero te amar'}, {'t':11.64,'n':'tocar o teu coracao'},
                           {'t':63.5,'n':'quando lutas vierem'}, {'t':67.4,'n':'firmado em ti eu estarei'}], 'duration':211}
        durs = self.page.evaluate('([s, t]) => H.internet.slideDurations(s, t)', [slides, synced])
        # A pausa entre as estrofes entra na conta; a última vai até o fim da gravação.
        self.assertEqual(durs[0], 55.9)
        self.assertGreater(durs[1], 10)
        # Sem letra sincronizada, a duração da gravação é repartida entre os slides.
        total = self.page.evaluate('([s, t]) => H.internet.slideDurations(s, t).reduce((a, b) => a + b, 0)',
                                   [slides, {'lines':[], 'duration':240}])
        self.assertAlmostEqual(total, 240 * 0.93, delta=1)
        self.assertIsNone(self.page.evaluate('([s]) => H.internet.slideDurations(s, null)', [slides]))

    def test_harpa_estimate_is_a_realistic_hymn_length(self):
        self.hymn(1)
        total = self.page.evaluate('H.rail.meta().slides.reduce((sum, s) => sum + H.auto.estimate(s), 0)')
        self.assertGreater(total, 150)
        self.assertLess(total, 360)
        self.page.evaluate('H.auto.cfg.speed = 80')
        slower = self.page.evaluate('H.rail.meta().slides.reduce((sum, s) => sum + H.auto.estimate(s), 0)')
        self.assertGreater(slower, total)
        # Cada slide ganha tempo próprio, proporcional ao que se canta, e a barra mostra o total.
        expect(self.page.locator('#railHead .rail-total')).to_contain_text('min')

    def test_screen_buttons_and_shortcuts_work(self):
        screen = self.output()
        for button in ('#cBlack', '#cClear'):
            expect(self.page.locator(button)).to_be_visible()
        expect(self.page.locator('#cWhite')).to_be_hidden()  # tela branca fica em "Mais controles"
        screen.keyboard.press('b')
        expect(screen.locator('.cover')).to_have_class('cover on')
        self.page.locator('#cBlack').click()  # o botão faz o mesmo que a tecla B
        expect(screen.locator('.cover')).to_have_class('cover')
        self.page.locator('#btnMore').click()
        self.page.locator('#cWhite').click()
        expect(screen.locator('.cover')).to_have_class('cover on white')
        self.page.keyboard.press('Escape')  # fecha o menu sem mexer na saída
        expect(self.page.locator('#moreMenu')).to_be_hidden()
        expect(screen.locator('.cover')).to_have_class('cover on white')

    def test_hymn_lines_are_not_broken_on_the_projector(self):
        screen = self.output()
        for number in (2, 5, 100):
            self.hymn(number, True)
            self.page.locator('#railList .slide').first.click()
            expect(screen.locator('.ref')).to_contain_text(f'Harpa Cristã {number} ')
            screen.wait_for_timeout(600)
            rows = screen.evaluate("""() => {
              const t = document.querySelector('.txt');
              const lines = t.innerHTML.split('<br>').length;
              const rects = [...new Set([...t.getClientRects()].map(r => Math.round(r.top)))];
              const range = document.createRange(); range.selectNodeContents(t);
              const tops = new Set([...range.getClientRects()].map(r => Math.round(r.top / 4)));
              return [lines, tops.size];
            }""")
            self.assertEqual(rows[0], rows[1], f'hino {number}: versos quebrados em mais de uma linha')

    def test_output_preview_toggle_persists(self):
        screen = self.output()
        self.page.locator('#btnMore').click()
        self.page.locator('#togglePreview').click()
        expect(self.page.locator('#preview')).to_be_hidden()
        self.hymn(1, True)
        expect(screen.locator('.ref')).to_contain_text('Harpa Cristã 1 ')
        self.page.reload()
        expect(self.page.locator('#preview')).to_be_hidden()
        expect(self.page.locator('#projStatus')).to_contain_text('conectada')
        self.page.locator('#btnMore').click()
        self.page.locator('#togglePreview').click()
        expect(self.page.locator('#preview .ref')).to_contain_text('Harpa Cristã 1 ')

    def test_speed_and_bible_stop(self):
        expect(self.page.locator('#autoCard')).to_be_hidden()
        self.hymn(1,True)
        self.page.locator('#autoTempo [data-speed="80"]').click()
        expect(self.page.locator('#autoSpeed')).to_have_text('80%')
        slow = self.page.evaluate('H.auto.estimate(H.rail.meta().slides[0])')
        self.page.locator('#autoTempo [data-speed="130"]').click()
        expect(self.page.locator('#autoSpeed')).to_have_text('130%')
        self.assertLess(self.page.evaluate('H.auto.estimate(H.rail.meta().slides[0])'), slow)
        self.page.locator('#autoBtn').click()
        expect(self.page.locator('#autoStatus')).to_contain_text('Slide 1 de')
        expect(self.page.locator('#autoStatus')).to_contain_text('próximo em')
        self.tab('biblia')
        self.page.locator('#bRef').fill('Jo 3:16')
        expect(self.page.locator('#bHint')).to_contain_text('Preparado')  # prepara sozinho, sem enviar
        expect(self.page.locator('#preview .ref')).to_contain_text('João 3:16')
        expect(self.page.locator('#onAir')).to_contain_text('No telão')
        expect(self.output().locator('.ref')).to_contain_text('Harpa Cristã')
        self.page.locator('#bRef').press('Enter')
        expect(self.output().locator('.ref')).to_contain_text('João 3:16')
        expect(self.page.locator('#preview .ref')).to_contain_text('João 3:16')
        expect(self.page.locator('#autoCard')).to_be_hidden()
        self.output().keyboard.press('a')
        self.assertFalse(self.page.evaluate('H.auto.running'))

    def test_quick_arrows_switch_between_fields(self):
        screen = self.output()
        self.hymn(1,True)
        keys = self.page.keyboard
        book, chapter, verse = (self.page.locator(s) for s in ('#bqmIn', '#kqChapter', '#kqVerse'))
        keys.press('F2')
        expect(book).to_be_focused()
        keys.type('sa')
        expect(chapter).to_be_focused()
        keys.type('2')
        keys.press('ArrowDown')
        expect(verse).to_be_focused()
        keys.type('3')
        # ↑ volta campo a campo até o livro e para no topo, sem apagar nada.
        keys.press('ArrowUp')
        expect(chapter).to_be_focused()
        keys.press('ArrowUp')
        expect(book).to_be_focused()
        keys.press('ArrowUp')
        expect(book).to_be_focused()
        expect(book).to_have_value('Salmos')
        expect(chapter).to_have_value('2')
        expect(verse).to_have_value('3')
        # ↓ desce até o versículo e para no último campo, sem mudar o número.
        keys.press('ArrowDown')
        expect(chapter).to_be_focused()
        keys.press('ArrowDown')
        expect(verse).to_be_focused()
        keys.press('ArrowDown')
        expect(verse).to_be_focused()
        expect(verse).to_have_value('3')
        expect(chapter).to_have_value('2')
        keys.press('Enter')
        expect(self.page.locator('#kqPreview')).to_contain_text('Salmos 2:3')
        # Navegar entre os campos mantém a conferência preparada.
        keys.press('ArrowUp')
        keys.press('ArrowDown')
        expect(self.page.locator('#kqPreview')).to_be_visible()
        expect(screen.locator('.ref')).to_contain_text('Harpa Cristã 1 ')
        keys.press('Enter')
        expect(screen.locator('.ref')).to_contain_text('Salmos 2:3')

    def test_internet_finds_song_by_lyric_excerpt(self):
        from urllib.parse import parse_qs, urlsplit
        headers = {'access-control-allow-origin':'*'}
        lyrics = 'Mestre, eu preciso de um milagre\nTransforma minha vida\n\nSegunda estrofe'
        def lrc(route):
            q = parse_qs(urlsplit(route.request.url).query)
            exact = q.get('track_name') == ['Ressuscita-me'] and q.get('artist_name') == ['Aline Barros']
            route.fulfill(json=[{'id':7, 'trackName':'Ressuscita-me', 'artistName':'Aline Barros',
                                 'plainLyrics':lyrics}] if exact else [], headers=headers)
        self.ctx.route('https://lrclib.net/**', lrc)
        self.ctx.route('https://api.lyrics.ovh/**', lambda r: r.fulfill(json={'data':[]}, headers=headers))
        self.letras([
            {'t':'2', 'g':'Gospel/Religioso', 'id':'mus1', 'txt':'Ressuscita-me', 'art':'Aline Barros', 'h':900},
            {'t':'2', 'g':'Gospel/Religioso', 'id':'mus2', 'txt':'Eu Quero Ver o Seu Milagre', 'art':'Damares', 'h':50},
            {'t':'3', 'id':'alb1', 'txt':'Ressuscita-me', 'art':'Coletânea'},
        ], {'mus1': {'letra': ['<b>Mestre</b>, <b>eu</b> <b>preciso</b> <b>de</b> <b>um</b> <b>milagre</b>\nTransforma minha']},
            'mus2': {'letra': [' quero ver o Seu <b>milagre</b>, Filho <b>de</b> Davi']}})
        self.tab('internet')
        self.page.locator('#iQuery').fill('mestre eu preciso de um milagre')
        self.page.locator('#iGo').click()
        ready = self.page.locator('#iList > .tile')
        expect(ready).to_have_count(1)
        expect(ready).to_contain_text('Ressuscita-me')
        expect(ready).to_contain_text('“Mestre, eu preciso de um milagre”')
        # Música que só tem uma palavra em comum com o trecho não aparece.
        expect(self.page.locator('#iList')).not_to_contain_text('Damares')
        expect(self.page.locator('#iList')).not_to_contain_text('Coletânea')
        ready.click()
        expect(self.page.locator('#iPreview pre')).to_have_text(lyrics)
        expect(self.output().locator('.txt')).to_have_count(0)

    def test_lrclib_limit_is_respected_and_retried(self):
        import time
        headers = {'access-control-allow-origin':'*', 'access-control-expose-headers':'Retry-After'}
        calls = []
        def lrc(route):
            calls.append((time.monotonic(), route.request.url))
            if len(calls) == 1:
                # O primeiro pedido recebe "limite atingido"; o app espera e repete o mesmo pedido.
                route.fulfill(status=429, json={'message':'Too Many Requests'}, headers={**headers, 'retry-after':'0'})
            else:
                route.fulfill(json=[], headers=headers)
        self.ctx.route('https://lrclib.net/**', lrc)
        self.ctx.route('https://api.lyrics.ovh/**', lambda r: r.fulfill(json={'data':[]}, headers=headers))
        self.letras([{'t':'2', 'g':'Gospel/Religioso', 'id':f'm{i}', 'txt':f'Cântico de ensaio {i}', 'art':f'Grupo {i}', 'h':10}
                     for i in range(5)], {})
        self.tab('internet')
        self.page.locator('#iQuery').fill('cântico de ensaio')
        self.page.locator('#iGo').click()
        lead = self.page.locator('#iLead')
        # O Letras entra com no máximo 4 candidatos por busca.
        expect(lead).to_contain_text('4 resultados', timeout=20000)
        expect(lead).not_to_contain_text('consultando', timeout=20000)
        expect(lead).not_to_contain_text('indisponível')
        urls = [url for _, url in calls]
        # A consulta recusada foi repetida, e a busca inteira ficou no orçamento:
        # direta + repetição + título + 2 variações + letra de 3 candidatos.
        self.assertEqual(urls.count(urls[0]), 2)
        self.assertLessEqual(len(calls), 8)
        # Depois do 429, as consultas seguem no ritmo de ~1 por segundo em vez de serem recusadas.
        after = [t for t, _ in calls[1:]]
        self.assertGreaterEqual(after[-1] - after[0], 0.9 * (len(after) - 1))

    def test_excerpt_without_full_lyrics_stays_unconfirmed(self):
        headers = {'access-control-allow-origin':'*'}
        self.ctx.route('https://lrclib.net/**', lambda r: r.fulfill(json=[], headers=headers))
        self.ctx.route('https://api.lyrics.ovh/**', lambda r: r.fulfill(
            json={'data':[]} if '/suggest/' in r.request.url else {'error':'No lyrics found'},
            status=200 if '/suggest/' in r.request.url else 404, headers=headers))
        self.letras([{'t':'2', 'g':'Gospel/Religioso', 'id':'mus9', 'txt':'Lugar Secreto', 'art':'Gabriela Rocha', 'h':10}],
                    {'mus9': {'letra': ['<b>Tu</b> <b>és</b> <b>tudo</b> <b>o</b> <b>que</b> <b>eu</b> <b>mais</b> <b>quero</b>\nO meu fôlego']}})
        self.tab('internet')
        self.page.locator('#iQuery').fill('tu és tudo o que eu mais quero')
        self.page.locator('#iQuery').press('Enter')
        expect(self.page.locator('#iLead')).to_contain_text('0 com letra disponível')
        expect(self.page.locator('#iLead')).not_to_contain_text('consultando')
        self.page.locator('#iList summary').click()
        unconfirmed = self.page.locator('#iList details .tile')
        expect(unconfirmed).to_contain_text('Lugar Secreto')
        expect(unconfirmed).to_contain_text('“Tu és tudo o que eu mais quero”')
        unconfirmed.click()
        expect(self.page.locator('#iPreview [data-send]')).to_be_disabled()
        expect(self.page.locator('#iPreview pre')).to_have_text('A fonte não forneceu a letra desta gravação.')

    def test_excerpt_cut_short_by_the_source_still_matches(self):
        headers = {'access-control-allow-origin':'*'}
        self.ctx.route('https://lrclib.net/**', lambda r: r.fulfill(json=[], headers=headers))
        self.ctx.route('https://api.lyrics.ovh/**', lambda r: r.fulfill(
            json={'data':[]} if '/suggest/' in r.request.url else {'error':'No lyrics found'},
            status=200 if '/suggest/' in r.request.url else 404, headers=headers))
        # O trecho devolvido pelo Letras termina antes de "mandar", a última palavra digitada.
        self.letras([
            {'t':'2', 'g':'Gospel/Religioso', 'id':'mus1', 'txt':'Chuvas de Graça - 1', 'art':'Harpa Cristã', 'h':500},
            {'t':'2', 'g':'Gospel/Religioso', 'id':'mus2', 'txt':'Outro Louvor', 'art':'Outro Grupo', 'h':900},
        ], {'mus1': {'letra': ['<b>Deus</b> <b>prometeu</b>, <b>com</b> <b>certeza</b>\r\n<b>Chuvas</b> <b>de</b> <b>graça</b>']},
            'mus2': {'letra': ['Hoje <b>Deus</b> mandou <b>chuvas</b> no sertão']}})
        self.tab('internet')
        self.page.locator('#iQuery').fill('deus prometeu com certeza chuvas de graça mandar')
        self.page.locator('#iGo').click()
        lead = self.page.locator('#iLead')
        expect(lead).to_contain_text('1 resultado')
        expect(lead).not_to_contain_text('consultando')
        self.page.locator('#iList summary').click()
        tile = self.page.locator('#iList details .tile')
        expect(tile).to_have_count(1)
        expect(tile).to_contain_text('Chuvas de Graça - 1')
        expect(tile).to_contain_text('“Deus prometeu, com certeza”')

    def test_harpa_and_songs_search_lyrics_excerpt(self):
        self.tab('harpa')
        search = self.page.locator('#pane-harpa .lib-q')
        tiles = self.page.locator('#pane-harpa .tile')
        # Trecho do coro do hino 1 ("Chuvas pedimos, Senhor;"), sem a pontuação.
        search.fill('chuvas pedimos senhor')
        expect(tiles.first).to_have_attribute('data-k', '1')
        # O número continua tendo prioridade sobre a letra.
        search.fill('15')
        expect(tiles.first).to_have_attribute('data-k', '15')
        search.fill('deus prometeu com certeza')
        search.press('Enter')
        expect(self.page.locator('#preview .ref')).to_contain_text('Harpa Cristã 1 ')
        self.tab('louvores')
        self.page.locator('[data-t="new"]').click()
        self.page.locator('#sT').fill('Cântico de ensaio')
        self.page.locator('#sL').fill('Primeira linha, com vírgula\nSegunda linha\n\nOutra estrofe')
        self.page.locator('#sSave').click()
        songs = self.page.locator('#pane-louvores .lib-q')
        songs.fill('com virgula segunda linha')
        expect(self.page.locator('#pane-louvores .tile')).to_have_count(1)
        expect(self.page.locator('#pane-louvores .tile')).to_contain_text('Cântico de ensaio')
        songs.fill('linha que nao existe')
        expect(self.page.locator('#pane-louvores .tile')).to_have_count(0)

    def test_popup_retry_and_fullscreen_button(self):
        panel = self.ctx.new_page()
        panel.add_init_script("""(() => {
          const open = window.open.bind(window);
          window.open = (...args) => navigator.userActivation.isActive ? open(...args) : null;
        })();""")
        panel.goto(self.url)
        expect(panel.locator('#projStatus')).to_contain_text('Aguardando interação')
        panel.locator('[data-tab=harpa]').click()
        screen = self.output(panel)
        screen.bring_to_front()
        if not screen.evaluate('!!document.fullscreenElement'):
            screen.locator('#enterFullscreen').click()
        screen.wait_for_function('!!document.fullscreenElement')

    def test_desktop_pair_without_opener(self):
        token = '1234567890abcdef' * 2
        panel = self.ctx.new_page()
        panel.goto(self.url + '#desk=' + token)
        screen = self.ctx.new_page()
        screen.goto(self.url + 'projetor.html#desk=' + token)
        expect(panel.locator('#projStatus')).to_contain_text('conectada')
        panel.evaluate("H.toggleScreen('white')")
        expect(screen.locator('.cover')).to_have_class('cover on white')
        expect(self.output().locator('.cover')).to_have_class('cover')

    def test_file_output_verse_and_hymn_need_two_clicks(self):
        panel = self.ctx.new_page()
        panel.goto((ROOT / 'index.html').as_uri())
        screen = self.output(panel)
        panel.locator('#bVerses .num').first.click()
        expect(screen.locator('.txt')).to_have_count(0)
        panel.locator('#bVerses .num').first.click()
        expect(screen.locator('.ref')).to_contain_text('1:1')
        panel.locator('#tabs [data-tab=harpa]').click()
        panel.locator('#pane-harpa .tile[data-k="2"]').click()
        expect(screen.locator('.ref')).not_to_contain_text('Harpa Cristã 2 ')
        panel.locator('#pane-harpa .tile[data-k="2"]').click()
        expect(screen.locator('.ref')).to_contain_text('Harpa Cristã 2 ')
        panel.reload()
        expect(panel.locator('#projStatus')).to_contain_text('conectada')
        panel.evaluate("H.toggleScreen('black')")
        expect(screen.locator('.cover')).to_have_class('cover on')

    def test_mobile_navigation(self):
        self.page.set_viewport_size({"width":390, "height":844})
        self.page.locator('#btnMenu').click()
        expect(self.page.locator('#side')).to_have_class('side open')
        self.page.locator('#btnMenuClose').click()
        expect(self.page.locator('#side')).to_have_class('side')
        self.page.locator('#viewSwitch [data-view="preview"]').click()
        expect(self.page.locator('#preview')).to_be_visible()
        expect(self.page.locator('#cProject')).to_be_visible()
        self.page.locator('#viewSwitch [data-view="read"]').click()
        expect(self.page.locator('#bVerses')).to_be_visible()
        self.page.locator('#btnMenu').click()
        self.tab('departamentos')
        expect(self.page.locator('.dep-heading')).to_be_visible()
        self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth <= innerWidth'))

SCREENS = "{0,0 1366x768 label='Notebook'}{1366,0 1280x720 label='Projetor'}"
# As consultas do Playwright contam como interação do usuário. Aqui só cliques e teclas de verdade
# valem como interação no painel, como acontece no navegador do operador.
REAL_ACTIVATION = """(() => {
  const real = navigator.userActivation;
  if (!real) return;
  let last = -Infinity;
  const mark = event => { if (event.isTrusted) last = performance.now(); };
  addEventListener('pointerdown', mark, true);
  addEventListener('keydown', mark, true);
  Object.defineProperty(navigator, 'userActivation', { configurable: true, get: () => ({
    get isActive() { return real.isActive && performance.now() - last < 5000; },
    get hasBeenActive() { return real.hasBeenActive; }
  }) });
})();"""


class TwoScreensTest(unittest.TestCase):
    """Projetor em Win + P → Estender: o Chromium emula o notebook e o projetor à direita."""

    @classmethod
    def setUpClass(cls):
        cls.server = Server(("127.0.0.1", 0), partial(QuietServer, directory=ROOT.parent))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.origin = f"http://127.0.0.1:{cls.server.server_port}"
        cls.url = f"{cls.origin}/{ROOT.name}/"
        cls.driver = sync_playwright().start()
        args = ["--no-sandbox", "--disable-dev-shm-usage", "--screen-info=" + SCREENS]
        binary = os.getenv("CHROMIUM_BINARY")
        try:
            # O modo headless novo do Chromium emula várias telas; o "headless shell" pode não emular.
            cls.browser = (cls.driver.chromium.launch(executable_path=binary, args=args) if binary
                           else cls.driver.chromium.launch(channel="chromium", args=args))
        except Exception:
            cls.browser = cls.driver.chromium.launch(args=args)
        # Sem viewport emulado (ele esconde a segunda tela) e em página segura, onde a API existe.
        probe = cls.browser.new_page(no_viewport=True)
        probe.goto(cls.origin + "/")
        extended = probe.evaluate("screen.isExtended === true")
        probe.close()
        if not extended:
            cls.tearDownClass()
            raise unittest.SkipTest("Este Chromium não emula duas telas (--screen-info).")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.driver.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.ctx = self.browser.new_context(viewport=None)
        self.ctx.add_init_script(REAL_ACTIVATION)
        self.errors = []
        self.ctx.on('page', lambda p: p.on('pageerror', lambda err: self.errors.append(str(err))))
        self.ctx.route('https://cdn.jsdelivr.net/**', lambda r: r.fulfill(
            json=edition(r.request.url.split('/')[-1][:3]), headers={'access-control-allow-origin':'*'}))

    def tearDown(self):
        self.ctx.close()
        self.assertEqual(self.errors, [])

    def open_panel(self, *permissions):
        """Abre o painel; 'janelas' e 'tela-cheia' simulam as permissões dadas pelo navegador."""
        panel = self.ctx.new_page()
        context_id = self.ctx.new_cdp_session(panel).send('Target.getTargetInfo')['targetInfo']['browserContextId']
        cdp = self.browser.new_browser_cdp_session()
        if 'janelas' in permissions:
            cdp.send('Browser.grantPermissions', {'permissions': ['windowManagement'], 'origin': self.origin,
                                                  'browserContextId': context_id})
        if 'tela-cheia' in permissions:
            cdp.send('Browser.setPermission', {'permission': {'name': 'fullscreen', 'allowWithoutGesture': True},
                                               'setting': 'granted', 'origin': self.origin,
                                               'browserContextId': context_id})
        panel.goto(self.url)
        expect(panel.locator('#projStatus')).to_contain_text('conectada')
        output = next(p for p in self.ctx.pages if p.url.split('#')[0].endswith('/projetor.html'))
        return panel, output

    @staticmethod
    def window(page):
        return page.evaluate("({x: screenX, w: outerWidth, h: outerHeight, full: !!document.fullscreenElement})")

    def test_output_opens_on_projector_and_first_click_fills_it(self):
        panel, output = self.open_panel('janelas')
        self.assertEqual(self.window(output), {'x': 1366, 'w': 1280, 'h': 720, 'full': False})
        # Um clique comum no painel, sem levar o mouse até o projetor.
        panel.locator('#tabs [data-tab=harpa]').click()
        output.wait_for_function('!!document.fullscreenElement')
        self.assertEqual(self.window(output)['x'], 1366)
        self.assertFalse(panel.evaluate('!!document.fullscreenElement'))
        expect(panel.locator('#projStatus')).to_have_attribute('title', 'Projeção conectada')
        panel.locator('#pane-harpa .tile[data-k="1"]').dblclick()
        expect(output.locator('.ref')).to_contain_text('Harpa Cristã 1 ')

    def test_automatic_fullscreen_permission_needs_no_click(self):
        panel, output = self.open_panel('janelas', 'tela-cheia')
        output.wait_for_function('!!document.fullscreenElement')
        self.assertEqual(self.window(output)['x'], 1366)
        expect(output.locator('#stage')).to_be_visible()
        self.assertFalse(panel.evaluate('!!document.fullscreenElement'))

    def test_output_never_covers_the_panel_screen(self):
        panel, output = self.open_panel('tela-cheia')
        # Sem a permissão de janelas, a saída abre na tela do notebook e continua em janela.
        self.assertLess(self.window(output)['x'], 1366)
        panel.locator('#tabs [data-tab=harpa]').click()
        panel.wait_for_timeout(800)
        self.assertFalse(self.window(output)['full'])
        # O operador arrasta a janela até o projetor: o próximo clique no painel completa a tela cheia.
        session = self.ctx.new_cdp_session(output)
        window_id = session.send('Browser.getWindowForTarget')['windowId']
        session.send('Browser.setWindowBounds', {'windowId': window_id,
                                                  'bounds': {'left': 1500, 'top': 80, 'width': 800, 'height': 500}})
        panel.wait_for_timeout(300)
        panel.locator('#tabs [data-tab=biblia]').click()
        output.wait_for_function('!!document.fullscreenElement')
        self.assertGreaterEqual(self.window(output)['x'], 1366)

    def test_permission_granted_later_moves_output_on_click(self):
        panel, output = self.open_panel()
        self.assertLess(self.window(output)['x'], 1366)
        # Primeiro uso: o operador aceita "gerenciar janelas" depois de o painel abrir.
        context_id = self.ctx.new_cdp_session(panel).send('Target.getTargetInfo')['targetInfo']['browserContextId']
        self.browser.new_browser_cdp_session().send('Browser.grantPermissions', {
            'permissions': ['windowManagement'], 'origin': self.origin, 'browserContextId': context_id})
        panel.locator('#tabs [data-tab=harpa]').click()
        output.wait_for_function('!!document.fullscreenElement')
        self.assertEqual(self.window(output)['x'], 1366)
        self.assertFalse(panel.evaluate('!!document.fullscreenElement'))

    def test_operator_exit_is_respected_and_button_restores(self):
        panel, output = self.open_panel('janelas')
        panel.locator('#tabs [data-tab=harpa]').click()
        output.wait_for_function('!!document.fullscreenElement')
        # O painel só sabe o estado da saída por mensagens: espera ele registrar cada mudança antes do passo seguinte.
        # Sem isso, o clique seguinte pode chegar antes de ele saber que a saída entrou (ou saiu) da tela cheia.
        expect(panel.locator('#projStatus')).to_have_attribute('title', 'Projeção conectada')
        output.evaluate('document.exitFullscreen()')
        output.wait_for_function('!document.fullscreenElement')
        expect(panel.locator('#projStatus')).to_have_attribute('title', re.compile('Clique em qualquer lugar do painel'))
        panel.locator('#tabs [data-tab=louvores]').click()
        panel.wait_for_timeout(800)
        self.assertFalse(self.window(output)['full'])
        panel.locator('#btnProj').click()
        output.wait_for_function('!!document.fullscreenElement')
        self.assertEqual(self.window(output)['x'], 1366)


if __name__ == '__main__':
    unittest.main()
