"""Ativação da versão nova depois de uma atualização, com o servidor real do iniciador (Go) e o Chrome de verdade.

Problema: o service worker de uma versão antiga atende a primeira navegação com o cache dele e a versão nova fica em
espera até todas as páginas antigas se fecharem. Com o Chrome fechado por inteiro isso nunca acontece e o operador via
a versão antiga para sempre. O iniciador abre todas as janelas por /atualizar, que confere o cache do navegador e, só se
ele não for o desta versão, cancela o registro e apaga os caches "ad-kasper-shell:" antigos antes de seguir.

Cada teste monta uma instalação ANTIGA (o commit anterior ao acompanhamento adaptativo), grava dados no perfil do
Chrome, troca os arquivos pelos desta versão, sobe o iniciador de novo e abre as janelas como o iniciador faz.
Precisa do Go (para compilar launcher.go + display.go para este sistema) e do Chrome; sem eles, os testes são pulados.
"""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SERVED = ['index.html', 'projetor.html', 'config.js', 'style.css', 'departamentos.css', 'sw.js']
SERVED_DIRS = ['dados', 'js', 'css']
GO = shutil.which('go') or next((p for p in (r'C:\Program Files\Go\bin\go.exe', '/usr/local/go/bin/go') if os.path.exists(p)), None)
CHROME = os.getenv('CHROMIUM_BINARY') or None


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def old_commit():
    """O commit anterior ao que trouxe js/voice-adapt.js: a instalação que a igreja tinha."""
    try:
        added = subprocess.run(['git', 'log', '--diff-filter=A', '--format=%H', '--', 'js/voice-adapt.js'], cwd=ROOT, check=True,
                               capture_output=True, text=True).stdout.split()
        return added[-1] + '~1' if added else None
    except Exception:
        return None


@unittest.skipUnless(GO, 'precisa do Go para compilar o iniciador')
@unittest.skipUnless(old_commit(), 'precisa do histórico do git')
class ActivationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='adk'))   # curto de propósito: o Windows limita o caminho a 260 caracteres
        cls.count = 0
        cls.port = free_port()
        cls.base = f'http://127.0.0.1:{cls.port}/'
        build = cls.tmp / 'build'
        build.mkdir()
        for name in ('launcher.go', 'display.go'):  # a parte portátil do iniciador: o servidor e a página /atualizar
            shutil.copy2(ROOT / 'tools' / name, build / name)
        (build / 'go.mod').write_text('module launcher\n\ngo 1.21\n')
        cls.exe = cls.tmp / ('launcher.exe' if os.name == 'nt' else 'launcher')
        subprocess.run([GO, 'build', '-trimpath', '-ldflags', f'-s -w -X main.port={cls.port}', '-o', str(cls.exe), '.'], cwd=build, check=True,
                       env={**os.environ, 'CGO_ENABLED': '0'})
        # Instalação antiga: git archive do commit anterior, com o sw.js regenerado (o commitado pode não conferir).
        cls.old = cls.tmp / 'antiga'
        cls.old.mkdir()
        archive = subprocess.run(['git', 'archive', old_commit()], cwd=ROOT, check=True, capture_output=True).stdout
        subprocess.run(['tar', '-x', '-C', str(cls.old)], input=archive, check=True)
        subprocess.run([sys.executable, str(cls.old / 'tools/release.py')], check=True, cwd=cls.old, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # ----- instalação e servidor -----
    def setUp(self):
        type(self).count += 1
        self.install = self.tmp / f'i{self.count}'
        shutil.rmtree(self.install, ignore_errors=True)
        self.install.mkdir()
        self.copy_tree(self.old, self.install)
        shutil.copy2(self.exe, self.install / self.exe.name)
        self.profile = self.tmp / f'p{self.count}'
        shutil.rmtree(self.profile, ignore_errors=True)
        self.server = None
        self.start_server()
        self.addCleanup(self.stop_server)

    def copy_tree(self, source, dest):
        for name in SERVED:
            shutil.copy2(source / name, dest / name)
        for directory in SERVED_DIRS:
            shutil.rmtree(dest / directory, ignore_errors=True)
            shutil.copytree(source / directory, dest / directory)

    def start_server(self):
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        self.server = subprocess.Popen([str(self.install / self.exe.name), '-no-open'], cwd=self.install, creationflags=flags,
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            try:
                urllib.request.urlopen(self.base, timeout=1).read(10)
                return
            except Exception:
                time.sleep(0.2)
        self.fail('o iniciador não subiu')

    def stop_server(self):
        if self.server and self.server.poll() is None:
            self.server.kill()
            self.server.wait()
        time.sleep(0.4)

    def update_files(self):
        """O que Atualizar-AD-Kasper faz: troca os arquivos pelos desta versão, com o iniciador fechado."""
        self.stop_server()
        self.copy_tree(ROOT, self.install)
        self.start_server()

    # ----- navegador -----
    def chrome(self, pw):
        ctx = pw.chromium.launch_persistent_context(
            str(self.profile), executable_path=CHROME, headless=True, viewport={'width': 1280, 'height': 720},
            args=['--no-sandbox', '--disable-dev-shm-usage'])
        ctx.route('**/*', lambda route: route.continue_() if route.request.url.startswith(self.base) or route.request.url.startswith('data:')
                  else route.abort())
        self.errors = []
        ctx.on('page', lambda p: p.on('pageerror', lambda e: self.errors.append(str(e))))
        return ctx

    READY = r"""(async () => {
      const sw = await (await fetch('/sw.js', { cache: 'no-store' })).text();
      const expected = Object.keys(JSON.parse(sw.slice(sw.indexOf('{', sw.indexOf('FILES')), sw.indexOf('};') + 1))).length;
      const revision = /PREFIX \+ '([0-9a-f]+)'/.exec(sw)[1];
      const name = (await caches.keys()).find((k) => k.endsWith(':' + revision));
      if (!name) return false;
      const reg = await navigator.serviceWorker.getRegistration();
      // O service worker DESTA revisão terminou de instalar (cache completo) e é o ativo. Com o Chrome vivo, o registro antigo
      // pode ficar ativo por alguns segundos, e "navigator.serviceWorker.ready" já vale para ele: não serve de critério.
      return (await (await caches.open(name)).keys()).length >= expected && !!reg && !!reg.active && !reg.installing && !reg.waiting;
    })()"""

    def ready(self, page):
        # wait_for_function não espera uma Promise: confere de verdade, de tempos em tempos.
        deadline = time.time() + 60
        while not page.evaluate(self.READY):
            self.assertLess(time.time(), deadline, 'o service worker desta versão não terminou de instalar')
            time.sleep(0.25)

    def write_data(self, page):
        page.evaluate("""async () => {
          H.ls.set('harpaFav', [15, 305]); H.ls.set('style', { ...H.state.style, size: 6.3 });
          H.ls.set('auto', { ...H.ls.get('auto'), speed: 80, voiceSens: 0.4 });
          localStorage.setItem('hw_voiceLearn', JSON.stringify({ phrases: [{ tokens: ['luca', 'dose', 'quatro'], target: { type: 'bible', ref: { bi: 41, ch: 12, v1: 4, v2: null } }, count: 2 }], pairs: [] }));
          await H.idb.set('instalacao_marcador', { mantido: true });
          const other = await caches.open('outro-aplicativo');                                   // cache que não é do AD Kasper
          await other.delete('/x'); await other.put('/x', new Response('nao mexer'));
        }""")

    def read_state(self, page):
        return page.evaluate("""async () => {
          const keys = await caches.keys();
          const shell = keys.filter((k) => k.startsWith('ad-kasper-shell:'));
          const entries = shell.length ? (await (await caches.open(shell[0])).keys()).map((r) => new URL(r.url).pathname) : [];
          const reg = await navigator.serviceWorker.getRegistration();
          const other = await caches.has('outro-aplicativo');
          return {
            voiceAdapt: typeof H.voiceAdapt, judge: typeof H.auto.judge, setSens: typeof H.auto.setSens,
            scriptTag: [...document.scripts].some((s) => s.src.endsWith('js/voice-adapt.js')),
            caches: shell.length, adaptInCache: entries.includes('/js/voice-adapt.js'), otherCache: other,
            waiting: !!(reg && reg.waiting), controlled: !!navigator.serviceWorker.controller,
            fav: H.ls.get('harpaFav'), size: (H.ls.get('style') || {}).size, speed: (H.ls.get('auto') || {}).speed, hasSens: 'voiceSens' in (H.ls.get('auto') || {}),
            learned: (JSON.parse(localStorage.getItem('hw_voiceLearn') || '{}').phrases || []).length, idb: await H.idb.get('instalacao_marcador'),
          };
        }""")

    def close_app_windows(self, ctx, keep=None):
        """O operador fecha o painel e a projeção; o Chrome fica vivo (outra aba, ou ainda encerrando em segundo plano)."""
        for page in list(ctx.pages):
            if page is not keep:
                page.close()
        time.sleep(1)

    def launch_windows(self, ctx):
        """Abre o painel e a projeção ao mesmo tempo, pelas mesmas entradas que o iniciador usa."""
        panel, projector = ctx.new_page(), ctx.new_page()
        panel.goto(self.base + 'atualizar', wait_until='commit')
        projector.goto(self.base + 'atualizar?p=projetor#desk=0123abcd', wait_until='commit')
        panel.wait_for_url(self.base, timeout=30000)
        projector.wait_for_url(self.base + 'projetor.html#desk=0123abcd', timeout=30000)
        return panel, projector

    def assert_new_version(self, panel, projector):
        self.ready(panel)
        state = self.read_state(panel)
        self.assertEqual((state['voiceAdapt'], state['judge'], state['setSens'], state['scriptTag']), ('object', 'function', 'undefined', True), state)
        self.assertEqual((state['caches'], state['adaptInCache'], state['waiting']), (1, True, False), state)  # só o cache novo, completo
        self.assertEqual((state['fav'], state['size'], state['speed'], state['hasSens'], state['learned'], state['idb'], state['otherCache']),
                         ([15, 305], 6.3, 80, False, 1, {'mantido': True}, True), state)  # os dados ficam; só o voiceSens antigo sai
        self.assertTrue(projector.evaluate("!!document.getElementById('stage') && typeof H === 'object'"))
        self.assertEqual(projector.evaluate("document.title"), 'Projeção')   # a página de verdade, não a de atualização
        self.assertEqual(self.errors, [])
        return state

    # ----- cenários -----
    def old_session(self, ctx):
        page = ctx.new_page()
        page.goto(self.base)
        self.ready(page)
        before = self.read_state(page)
        self.assertEqual((before['voiceAdapt'], before['setSens']), ('undefined', 'function'), 'a instalação de partida precisa ser a antiga')
        self.write_data(page)
        return page

    def test_chrome_completely_closed_goes_straight_to_the_new_version(self):
        with sync_playwright() as pw:
            ctx = self.chrome(pw)
            self.old_session(ctx)
            ctx.close()                                           # o Chrome fecha por inteiro
            self.update_files()
            ctx = self.chrome(pw)                                 # e abre de novo, pelo iniciador novo
            try:
                self.assert_new_version(*self.launch_windows(ctx))
            finally:
                ctx.close()
            # Nas aberturas seguintes (Chrome fechado de novo) continua a versão nova e o cache não é refeito à toa.
            for _ in range(2):
                ctx = self.chrome(pw)
                try:
                    panel, projector = self.launch_windows(ctx)
                    self.assert_new_version(panel, projector)
                finally:
                    ctx.close()

    def test_chrome_running_in_the_background_goes_straight_to_the_new_version(self):
        with sync_playwright() as pw:
            ctx = self.chrome(pw)
            try:
                keep = ctx.new_page()                             # o Chrome continua vivo (outra aba, ou na bandeja)
                keep.goto('about:blank')
                self.old_session(ctx)
                self.close_app_windows(ctx, keep)
                self.update_files()
                self.assert_new_version(*self.launch_windows(ctx))
            finally:
                ctx.close()

    def test_control_without_the_update_page_chrome_keeps_serving_the_old_version(self):
        """A causa do problema: abrindo "/" direto (como o iniciador antigo fazia) a versão antiga continua para sempre."""
        with sync_playwright() as pw:
            ctx = self.chrome(pw)
            self.old_session(ctx)
            ctx.close()
            self.update_files()
            for _ in range(3):                                    # três aberturas seguidas, com o Chrome fechado entre elas
                ctx = self.chrome(pw)
                try:
                    page = ctx.new_page()
                    page.goto(self.base)
                    page.wait_for_function("typeof H === 'object'", timeout=30000)
                    time.sleep(3)                                 # tempo de sobra para a versão nova baixar e tentar assumir
                    state = self.read_state(page)
                    self.assertEqual((state['voiceAdapt'], state['setSens']), ('undefined', 'function'), state)   # ainda a versão antiga
                finally:
                    ctx.close()

    def test_a_launch_with_the_cache_up_to_date_touches_nothing(self):
        with sync_playwright() as pw:
            ctx = self.chrome(pw)
            try:
                keep = ctx.new_page(); keep.goto('about:blank')
                self.old_session(ctx)
                self.close_app_windows(ctx, keep)
                self.update_files()
                panel, projector = self.launch_windows(ctx)
                self.assert_new_version(panel, projector)
                names = panel.evaluate("caches.keys()")
                self.close_app_windows(ctx, keep)
                panel, projector = self.launch_windows(ctx)       # mais uma abertura pelo iniciador
                self.assert_new_version(panel, projector)
                self.assertEqual(panel.evaluate("caches.keys()"), names)
                self.assertTrue(panel.evaluate("!!navigator.serviceWorker.controller"))   # já abriu controlado: nada foi desfeito
            finally:
                ctx.close()

    def test_an_update_launch_never_interrupts_a_projection_that_is_already_on_screen(self):
        with sync_playwright() as pw:
            ctx = self.chrome(pw)
            try:
                old = self.old_session(ctx)
                old.wait_for_function("H.outputOpen()", timeout=30000)           # o painel abre a projeção sozinho
                screen = next(p for p in ctx.pages if p.url.split('#')[0].endswith('/projetor.html'))
                old.evaluate("H.harpa.lib.select(15, true)")                      # uma estrofe no telão
                first = old.evaluate("H.rail.meta().slides[0].blocks[0].text.split(String.fromCharCode(10))[0]")
                screen.wait_for_function("(t) => document.body.innerText.includes(t)", arg=first, timeout=15000)
                marks = [old.evaluate('performance.timeOrigin'), screen.evaluate('performance.timeOrigin')]
                self.update_files()                               # os arquivos mudam e o iniciador reinicia com as janelas abertas
                new_panel, new_projector = self.launch_windows(ctx)   # a janela nova faz a limpeza do cache antigo
                new_panel.wait_for_function("typeof H === 'object' && typeof H.voiceAdapt === 'object'", timeout=30000)
                self.assertEqual(new_panel.evaluate("typeof H.auto.setSens"), 'undefined')       # arquivos novos, vindos do servidor
                self.assertTrue(new_projector.evaluate("!!document.getElementById('stage')"))
                # As janelas antigas continuam as mesmas (nenhuma foi recarregada) e a projeção segue no ar e obedece ao painel.
                self.assertEqual([old.evaluate('performance.timeOrigin'), screen.evaluate('performance.timeOrigin')], marks)
                self.assertIn(first, screen.evaluate('document.body.innerText'))
                old.evaluate("H.rail.go(1)")
                second = old.evaluate("H.rail.meta().slides[1].blocks[0].text.split(String.fromCharCode(10))[0]")
                screen.wait_for_function("(t) => document.body.innerText.includes(t)", arg=second, timeout=15000)
                self.assertEqual(self.errors, [])
            finally:
                ctx.close()

    def test_the_updated_app_works_offline_from_its_own_cache(self):
        with sync_playwright() as pw:
            ctx = self.chrome(pw)
            try:
                keep = ctx.new_page(); keep.goto('about:blank')
                self.old_session(ctx)
                self.close_app_windows(ctx, keep)
                self.update_files()
                panel, projector = self.launch_windows(ctx)
                self.assert_new_version(panel, projector)
                self.close_app_windows(ctx, keep)
                self.stop_server()                                # sem servidor: só o service worker pode responder
                page = ctx.new_page()
                page.goto(self.base)
                page.wait_for_function("typeof H === 'object' && typeof H.voiceAdapt === 'object'", timeout=20000)
                self.assertEqual(page.evaluate("typeof H.auto.judge"), 'function')
            finally:
                ctx.close()

    def test_the_server_never_answers_not_modified_to_a_file_with_an_old_date(self):
        """O sw.js novo pode chegar com uma data mais antiga que a do antigo (cópia, ZIP, pendrive): sem isto o Chrome via 304 e nunca atualizava."""
        future = 'Fri, 01 Jan 2100 00:00:00 GMT'
        for path in ('sw.js', 'index.html', 'js/auto.js', 'css/stage.css'):
            request = urllib.request.Request(self.base + path, headers={'If-Modified-Since': future, 'If-None-Match': '"qualquer"'})
            with urllib.request.urlopen(request, timeout=5) as response:
                self.assertEqual(response.status, 200, path)
                self.assertGreater(len(response.read()), 100, path)
                self.assertEqual(response.headers['Cache-Control'], 'no-cache', path)

    def test_the_update_page_keeps_going_when_nothing_can_be_checked(self):
        # Sem serviço de cache (ou com falha na conferência) a abertura continua do mesmo jeito.
        with sync_playwright() as pw:
            ctx = self.chrome(pw)
            try:
                self.update_files()
                page = ctx.new_page()
                page.add_init_script("Object.defineProperty(navigator, 'locks', { value: { request: () => Promise.reject(new Error('sem locks')) } });")
                page.goto(self.base + 'atualizar', wait_until='commit')
                page.wait_for_url(self.base, timeout=30000)
                page.wait_for_function("typeof H === 'object' && typeof H.voiceAdapt === 'object'", timeout=20000)
            finally:
                ctx.close()


if __name__ == '__main__':
    unittest.main()
