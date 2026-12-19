"""Ensaio manual (Windows): Abrir-AD-Kasper.exe REAL + Chrome REAL (janelas visíveis) num perfil descartável.

    python tools/atualizacao/validar_no_chrome_real.py [caminho/do/AD-Kasper-Atualizacao-*.zip]

Fase 1: instalação ANTIGA (o commit anterior ao js/voice-adapt.js) com o iniciador do pacote; o Chrome é fechado.
Fase 2: os arquivos são trocados pelos desta árvore e o iniciador abre de novo. Fase 3: abre mais uma vez sem mudar nada.
Depois de cada fase confere, no disco do perfil descartável, os caches do service worker. Resultado esperado: fase 1 com o cache
antigo, fases 2 e 3 com UM cache, o novo (com voice-adapt.js), e a inspeção final com o registro ativo e nenhum worker esperando.
O Chrome do perfil descartável abre com LOCALAPPDATA redirecionado só para este processo: o seu Chrome e os seus dados não são tocados.
Abre janelas de verdade por alguns minutos. Não faz parte da suíte automática.
"""
import ctypes
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from ctypes import wintypes

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PACKAGE = sys.argv[1] if len(sys.argv) > 1 else sorted(glob.glob(os.path.join(ROOT, 'dist', 'AD-Kasper-Atualizacao-*.zip')), key=os.path.getmtime)[-1]
CHROME = r'C:\Program Files\Google\Chrome\Application\chrome.exe'
BASE = tempfile.mkdtemp(prefix='adr')           # curto: o Windows limita o caminho a 260 caracteres
INSTALL = os.path.join(BASE, 'i')
LOCAL = os.path.join(BASE, 'l')
PROFILE = os.path.join(LOCAL, 'Google', 'Chrome', 'User Data')
os.makedirs(PROFILE)
open(os.path.join(PROFILE, 'First Run'), 'w').close()      # sem a tela de primeira execução do Chrome
SERVED = ['index.html', 'projetor.html', 'config.js', 'style.css', 'departamentos.css', 'sw.js']
DIRS = ['dados', 'js', 'css']
out = {}

# instalação antiga (o commit anterior ao voice-adapt) + o executável novo do pacote
added = subprocess.run(['git', 'log', '--diff-filter=A', '--format=%H', '--', 'js/voice-adapt.js'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()[-1]
os.makedirs(INSTALL)
archive = subprocess.run(['git', 'archive', added + '~1'], cwd=ROOT, check=True, capture_output=True).stdout
subprocess.run(['tar', '-x', '-C', INSTALL], input=archive, check=True)
subprocess.run([sys.executable, os.path.join(INSTALL, 'tools', 'release.py')], cwd=INSTALL, check=True, capture_output=True)
package = zipfile.ZipFile(PACKAGE)
folder = package.namelist()[0].split('/')[0]
with open(os.path.join(INSTALL, 'Abrir-AD-Kasper.exe'), 'wb') as handle:
    handle.write(package.read(folder + '/pacote/Abrir-AD-Kasper.exe'))

user32 = ctypes.windll.user32
EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def chrome_windows(like, close=False):
    found = []

    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            cls = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(hwnd, cls, 128)
            if cls.value == 'Chrome_WidgetWin_1':
                title = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(hwnd, title, 256)
                if like in title.value:
                    found.append(title.value)
                    if close:
                        user32.PostMessageW(hwnd, 0x10, 0, 0)    # WM_CLOSE: fecha a janela, como o operador
        return True
    user32.EnumWindows(EnumProc(visit), 0)
    return found


def profile_caches():
    base = os.path.join(PROFILE, 'Default', 'Service Worker', 'CacheStorage')
    caches = []
    if os.path.isdir(base):
        for origin in os.listdir(base):
            for cache in os.listdir(os.path.join(base, origin)):
                path = os.path.join(base, origin, cache)
                if not os.path.isdir(path):
                    continue
                data = b''
                for name in os.listdir(path):
                    try:
                        data += open(os.path.join(path, name), 'rb').read()
                    except OSError:
                        pass
                caches.append({'arquivos': len(os.listdir(path)), 'voice-adapt': b'voice-adapt.js' in data, 'controle-1-a-9-antigo': b'vSensReset' in data})
    return caches


def run_launcher(seconds):
    env = dict(os.environ, LOCALAPPDATA=LOCAL)
    proc = subprocess.Popen([os.path.join(INSTALL, 'Abrir-AD-Kasper.exe')], cwd=INSTALL, env=env, creationflags=0x08000000,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.time() + seconds
    while time.time() < deadline:                  # perfil novo demora no primeiro start: espera o cache aparecer
        time.sleep(2)
        if any(c['arquivos'] > 30 for c in profile_caches()):
            time.sleep(4)
            break
    return proc, {'iniciador_vivo': proc.poll() is None, 'janelas': chrome_windows('AD Kasper'), 'cache_do_perfil': profile_caches()}


def stop(proc):
    chrome_windows('AD Kasper', close=True)        # fecha as janelas normalmente
    time.sleep(8)                                  # o Chrome do perfil descartável encerra sozinho (ou fica em segundo plano)
    subprocess.run(['taskkill', '/T', '/F', '/PID', str(proc.pid)], capture_output=True)   # só então o iniciador e o que sobrou do Chrome dele
    proc.wait()
    time.sleep(3)


try:
    proc, out['fase1_versao_antiga'] = run_launcher(70)
    stop(proc)
    for name in SERVED:                            # o que Atualizar-AD-Kasper faz: troca os arquivos pelos desta árvore
        shutil.copy2(os.path.join(ROOT, name), os.path.join(INSTALL, name))
    for directory in DIRS:
        shutil.rmtree(os.path.join(INSTALL, directory))
        shutil.copytree(os.path.join(ROOT, directory), os.path.join(INSTALL, directory))
    proc, out['fase2_depois_de_atualizar'] = run_launcher(70)
    stop(proc)
    proc, out['fase3_reabertura_sem_mudar_nada'] = run_launcher(40)
    stop(proc)
    # Estado que ficou no perfil: servidor sem janelas + Chrome (Playwright) no MESMO perfil descartável
    from playwright.sync_api import sync_playwright
    server = subprocess.Popen([os.path.join(INSTALL, 'Abrir-AD-Kasper.exe'), '-no-open'], cwd=INSTALL, creationflags=0x08000000,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(2)
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(PROFILE, executable_path=CHROME, headless=True, args=['--no-sandbox'])
        page = ctx.new_page()
        page.goto('http://127.0.0.1:17358/identificar.html?n=1')
        out['inspecao'] = page.evaluate("""(async () => { const regs = await navigator.serviceWorker.getRegistrations(); const o = {};
          for (const k of await caches.keys()) o[k.slice(-8)] = (await (await caches.open(k)).keys()).length;
          return { regs: regs.map((r) => ({ scope: r.scope, active: r.active && r.active.state, waiting: r.waiting && r.waiting.state, installing: r.installing && r.installing.state })), caches: o }; })()""")
        ctx.close()
    server.kill()
finally:
    subprocess.run(['taskkill', '/F', '/IM', 'Abrir-AD-Kasper.exe'], capture_output=True)
    shutil.rmtree(BASE, ignore_errors=True)
print(json.dumps(out, ensure_ascii=False, indent=1))
