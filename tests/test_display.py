"""Tela de projeção: seção de configurações e ponte com a API local do iniciador (simulada aqui).

A escolha do monitor, a tela cheia e a reconexão acontecem no iniciador do Windows e só podem ser vistas
com dois monitores físicos; estes testes cobrem a interface e o contrato HTTP com o iniciador.
"""
import json
import unittest

from playwright.sync_api import expect

from test_voice import VoiceCase

TOKEN = 'ab' * 16
MAIN = {'id': 'DISPLAY1', 'label': 'Tela 1 (principal) · 1920×1080 · 125%', 'x': 0, 'y': 0, 'w': 1920, 'h': 1080, 'primary': True, 'scale': 125, 'orientation': 'paisagem'}
RIGHT = {'id': 'DISPLAY2', 'label': 'Tela 2 · 1280×720 · 100%', 'x': 1920, 'y': 0, 'w': 1280, 'h': 720, 'primary': False, 'scale': 100, 'orientation': 'paisagem'}
LEFT = {'id': 'DISPLAY3', 'label': 'Tela 3 · 1920×1080 · 100%', 'x': -1920, 'y': 0, 'w': 1920, 'h': 1080, 'primary': False, 'scale': 100, 'orientation': 'paisagem'}


class Launcher:
    """Duplo do iniciador: guarda a configuração e registra os pedidos."""

    def __init__(self, monitors, topology='extend'):
        self.monitors, self.topology, self.calls = monitors, topology, []
        self.config = {'monitor': '', 'autoOpen': True, 'fullscreen': True, 'reconnect': True}

    def state(self):
        others = [m for m in self.monitors if not m['primary']]
        target = next((m['id'] for m in others if m['id'] == self.config['monitor']), others[0]['id'] if others else '')
        return {'available': True, 'config': self.config, 'monitors': self.monitors, 'topology': self.topology, 'target': target, 'open': False}

    def handle(self, route):
        request = route.request
        path = request.url.split('/api/display')[1]
        if request.method == 'POST':
            body = json.loads(request.post_data or '{}')
            self.calls.append((path, body))
            if path == '':
                self.config.update(body)
            elif path == '/open':
                return route.fulfill(json={'ok': True, 'mode': 'monitor' if len(self.monitors) > 1 else 'window'})
            elif path in ('/identify', '/extend'):
                return route.fulfill(json={'ok': True})
        route.fulfill(json=self.state())


class DisplaySettingsTest(VoiceCase):
    launcher = None

    def setUp(self):
        self.errors = []
        self.ctx = self.page = None

    def open(self, monitors=None, topology='extend', desk=True):
        self.launcher = Launcher(monitors, topology) if monitors else None
        self.ctx = self.make_context()
        if self.launcher:
            self.ctx.route('**/api/display**', self.launcher.handle)
        self.page = self.ctx.new_page()
        self.page.goto(self.url + ('#desk=' + TOKEN if desk else ''))
        expect(self.page.locator('#projStatus')).to_be_visible()
        self.page.click('#tabs [data-tab="config"]')

    def tearDown(self):
        if self.ctx:
            self.ctx.close()
        self.assertEqual(self.errors, [])

    def test_section_is_hidden_outside_the_launcher(self):
        self.open(desk=False)
        expect(self.page.locator('#displaySettings')).to_be_hidden()

    def test_options_are_on_by_default_and_changes_are_saved_by_the_launcher(self):
        self.open([MAIN, RIGHT])
        section = self.page.locator('#displaySettings')
        expect(section).to_be_visible()
        expect(section.locator('h3')).to_have_text('Tela de projeção')
        for box in ('#dpAuto', '#dpFull', '#dpRe'):
            expect(section.locator(box)).to_be_checked()
        expect(section.locator('#dpMon')).to_be_disabled()  # um monitor secundário só: nada a escolher
        section.locator('#dpFull').uncheck()
        self.page.wait_for_function('() => !document.querySelector("#dpFull").checked')
        self.assertEqual(self.launcher.config['fullscreen'], False)
        self.assertTrue(self.launcher.config['autoOpen'])

    def test_three_monitors_can_choose_the_projection_one(self):
        self.open([MAIN, RIGHT, LEFT])
        select = self.page.locator('#dpMon')
        expect(select).to_be_enabled()
        self.assertEqual(self.page.eval_on_selector_all('#dpMon option', 'o => o.map(x => x.value)'), [RIGHT['id'], LEFT['id']])
        select.select_option(LEFT['id'])
        self.page.wait_for_function('() => true')
        self.assertEqual(self.launcher.config['monitor'], LEFT['id'])

    def test_duplicate_mode_offers_to_extend(self):
        self.open([MAIN], topology='clone')
        expect(self.page.locator('#dpClone')).to_be_visible()
        expect(self.page.locator('#dpInfo')).to_contain_text('um monitor só')
        self.page.click('#dpExtend')
        self.page.wait_for_function('() => true')
        self.assertIn(('/extend', {}), self.launcher.calls)

    def test_identify_and_test_projection(self):
        self.open([MAIN, RIGHT])
        self.page.click('#dpId')
        self.page.click('#dpTest')
        expect(self.page.locator('#preview .txt')).to_contain_text('Teste de projeção')
        paths = [c[0] for c in self.launcher.calls]
        self.assertIn('/identify', paths)
        self.assertIn('/open', paths)

    def test_see_projection_button_asks_the_launcher(self):
        self.open([MAIN, RIGHT])
        expect(self.page.locator('#displaySettings')).to_be_visible()
        self.page.evaluate('H.openProjection()')
        self.page.wait_for_function('() => true')
        self.assertIn('/open', [c[0] for c in self.launcher.calls])
        self.assertEqual(self.page.evaluate('!!H.projWin'), False)  # nenhuma janela extra aberta pelo navegador


class LauncherOutputTest(VoiceCase):
    def setUp(self):
        self.errors = []
        self.ctx = self.make_context()
        self.page = self.ctx.new_page()
        self.page.goto(self.url)

    def test_output_started_by_the_launcher_waits_black_and_without_controls(self):
        page = self.ctx.new_page()
        page.goto(self.url + 'projetor.html#desk=' + TOKEN)
        expect(page.locator('.cover.on')).to_have_count(1)
        expect(page.locator('#hint')).to_have_class('off')
        self.assertEqual(page.evaluate('getComputedStyle(document.body).backgroundColor'), 'rgb(0, 0, 0)')
        page.mouse.move(10, 10)
        page.wait_for_timeout(2300)
        self.assertEqual(page.evaluate('getComputedStyle(document.body).cursor'), 'none')


if __name__ == '__main__':
    unittest.main()


class TextColorTest(VoiceCase):
    def color(self, page, selector='.content'):
        return page.evaluate('(s) => getComputedStyle(document.querySelector(s)).color', selector)

    def test_letter_color_reaches_preview_and_projection_and_survives_restart(self):
        self.page.click('#tabs [data-tab="parede"]')
        self.page.evaluate("H.project({label:'Teste', blocks:[{text:'Senhor, tu és a luz', ref:'T'}]})")
        expect(self.screen.locator('.content .txt')).to_have_count(1)
        self.assertEqual(self.color(self.screen), 'rgb(255, 255, 255)')
        self.page.click('.swatch[data-color="#ffe14d"]')
        self.page.wait_for_function('() => getComputedStyle(document.querySelector("#preview .content")).color === "rgb(255, 225, 77)"')
        self.screen.wait_for_function('() => getComputedStyle(document.querySelector(".content")).color === "rgb(255, 225, 77)"')
        # HEX digitado e seletor de cores (qualquer cor), no mesmo controle.
        self.page.fill('#wHex', '#1e90ff')
        self.screen.wait_for_function('() => getComputedStyle(document.querySelector(".content")).color === "rgb(30, 144, 255)"')
        self.page.fill('#wHex', 'zzz')
        self.assertEqual(self.page.input_value('#wColor'), '#1e90ff')
        self.page.fill('#wHex', '#f0a')
        self.assertEqual(self.page.input_value('#wColor'), '#ff00aa')
        # Independente do fundo: trocar o fundo não muda a letra.
        self.page.click('.gal .thumb >> nth=2')
        self.assertEqual(self.page.evaluate('H.state.style.color'), '#ff00aa')
        # Persistência.
        self.page.reload()
        expect(self.page.locator('#projStatus')).to_contain_text('conectada')
        self.assertEqual(self.page.evaluate('H.state.style.color'), '#ff00aa')
        self.page.click('#tabs [data-tab="parede"]')
        self.assertEqual(self.page.input_value('#wHex'), '#ff00aa')
        # Restaurar o padrão (branco), refletido também em Configurações.
        self.page.click('#wColorReset')
        self.assertEqual(self.page.evaluate('H.state.style.color'), '#ffffff')
        self.page.click('#tabs [data-tab="config"]')
        self.assertEqual(self.page.input_value('#cColor'), '#ffffff')
