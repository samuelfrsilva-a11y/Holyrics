"""Atualizar-AD-Kasper.ps1 e Reverter-AD-Kasper.ps1 (tools/atualizacao): backup, conferência, desfazer e reversão.

Roda os scripts de verdade no Windows PowerShell 5.1 (o do Windows, que o notebook da igreja tem) sobre uma
instalação de mentira montada numa pasta temporária. Só no Windows.
"""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools' / 'atualizacao'
POWERSHELL = shutil.which('powershell.exe') if os.name == 'nt' else None
OLD_EXE = b'MZ old launcher 17358 sem conferencia'
NEW_EXE = b'MZ new launcher 17358 /atualizar'


def sha(data):
    return hashlib.sha256(data).hexdigest()


@unittest.skipUnless(POWERSHELL, 'precisa do Windows PowerShell')
class UpdateScriptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='adku'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.install = self.tmp / 'inst'
        self.old = {
            'index.html': '<title>AD Kasper</title> Assembleia de Deus', 'projetor.html': 'p', 'style.css': 's', 'departamentos.css': 'd', 'sw.js': 'old sw',
            'config.js': 'CONFIG DA IGREJA', 'dados/harpa.js': 'HARPA DA IGREJA', 'dados/fundos.js': 'f1',
            'js/auto.js': 'auto antigo', 'js/voice.js': 'voice antigo', 'css/voice.css': 'v', 'README.md': 'r1',
        }
        self.new = dict(self.old, **{'index.html': '<title>AD Kasper</title> Assembleia de Deus novo', 'sw.js': 'new sw',
                                     'config.js': 'config do pacote', 'dados/harpa.js': 'harpa do pacote', 'js/auto.js': 'auto novo',
                                     'js/voice-adapt.js': 'adapt novo', 'README.md': 'r2'})
        for rel, text in self.old.items():
            self.put(self.install / rel, text.encode())
        self.put(self.install / 'Abrir-AD-Kasper.exe', OLD_EXE)
        self.package = self.tmp / 'AD-Kasper-Atualizacao-teste'
        self.package.mkdir()
        for script in ('Atualizar-AD-Kasper.ps1', 'Atualizar-AD-Kasper.bat', 'Reverter-AD-Kasper.ps1', 'Reverter-AD-Kasper.bat'):
            shutil.copy2(TOOLS / script, self.package / script)
        self.make_package()

    @staticmethod
    def put(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def make_package(self, exe=NEW_EXE):
        shutil.rmtree(self.package / 'pacote', ignore_errors=True)
        entries = []
        for rel, text in self.new.items():
            self.put(self.package / 'pacote' / rel, text.encode())
            entries.append({'caminho': rel, 'sha256': sha(text.encode()), 'preservar': rel in ('config.js', 'dados/harpa.js')})
        self.put(self.package / 'pacote' / 'Abrir-AD-Kasper.exe', exe)
        entries.append({'caminho': 'Abrir-AD-Kasper.exe', 'sha256': sha(exe), 'preservar': False})
        (self.package / 'pacote' / 'MANIFEST.json').write_text(json.dumps({'versao': 't', 'commit': 'abc', 'arquivos': entries}), 'utf-8')

    def state(self):
        return {str(p.relative_to(self.install)).replace('\\', '/'): p.read_bytes() for p in self.install.rglob('*')
                if p.is_file() and 'Backup-AD-Kasper' not in p.parts}

    def run_script(self, name, *args, env=None):
        result = subprocess.run([POWERSHELL, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(self.package / name), *args],
                                capture_output=True, env=env, stdin=subprocess.DEVNULL, timeout=180)
        return result.returncode, result.stdout.decode('cp850', 'replace') + result.stderr.decode('cp850', 'replace')

    def update(self, *args, env=None):
        return self.run_script('Atualizar-AD-Kasper.ps1', '-Pasta', str(self.install), '-Sim', *args, env=env)

    def backups(self):
        folder = self.install / 'Backup-AD-Kasper'
        return sorted(p for p in folder.iterdir() if p.is_dir()) if folder.exists() else []

    # ----- atualizar -----
    def test_only_changed_files_are_replaced_with_a_backup_and_the_churchs_own_files_are_kept(self):
        before = self.state()
        code, output = self.update()
        self.assertEqual(code, 0, output)
        after = self.state()
        self.assertEqual(after['js/auto.js'], b'auto novo')
        self.assertEqual(after['js/voice-adapt.js'], b'adapt novo')       # arquivo novo
        self.assertEqual(after['Abrir-AD-Kasper.exe'], NEW_EXE)
        self.assertEqual(after['config.js'], b'CONFIG DA IGREJA')          # da igreja: não sobrescreve
        self.assertEqual(after['dados/harpa.js'], b'HARPA DA IGREJA')
        self.assertEqual(after['js/voice.js'], before['js/voice.js'])      # igual no pacote: não é tocado
        folder = self.backups()[0]
        info = json.loads((folder / 'backup.json').read_text('utf-8-sig'))
        self.assertEqual(sorted(f['caminho'] for f in info['arquivos']), sorted(['index.html', 'sw.js', 'js/auto.js', 'js/voice-adapt.js', 'README.md', 'Abrir-AD-Kasper.exe']))
        self.assertEqual((folder / 'arquivos' / 'js' / 'auto.js').read_bytes(), b'auto antigo')
        self.assertTrue((folder / 'Reverter-AD-Kasper.bat').exists())
        self.assertFalse((folder / 'arquivos' / 'js' / 'voice-adapt.js').exists())

    def test_files_the_install_does_not_have_are_created_even_if_they_are_the_churchs_kind(self):
        (self.install / 'dados' / 'harpa.js').unlink()
        code, output = self.update()
        self.assertEqual(code, 0, output)
        self.assertEqual((self.install / 'dados' / 'harpa.js').read_bytes(), b'harpa do pacote')

    def test_running_it_again_has_nothing_to_do(self):
        self.assertEqual(self.update()[0], 0)
        code, output = self.update()
        self.assertEqual(code, 0, output)
        self.assertIn('Nada a fazer', output)
        self.assertEqual(len(self.backups()), 1)

    def test_it_can_keep_the_old_launcher_and_says_what_that_costs(self):
        code, output = self.update('-SemExe')
        self.assertEqual(code, 0, output)
        self.assertEqual((self.install / 'Abrir-AD-Kasper.exe').read_bytes(), OLD_EXE)
        self.assertIn('antigo', output)

    def test_it_refuses_what_it_should_not_touch_and_changes_nothing(self):
        before = self.state()
        (self.install / 'index.html').write_text('<title>AD Kasper</title> Mesa de projeção', 'utf-8')    # edição Distribuição: sem a identidade da igreja
        before = self.state()
        code, output = self.update()
        self.assertEqual(code, 1, output)
        self.assertEqual(self.state(), before)
        (self.install / 'index.html').write_text('Assembleia de Deus', 'utf-8')
        (self.install / 'Abrir-AD-Kasper.exe').write_bytes(b'MZ launcher 17359')                           # porta da Distribuição
        before = self.state()
        code, output = self.update()
        self.assertEqual(code, 1, output)
        self.assertEqual(self.state(), before)
        code, output = self.run_script('Atualizar-AD-Kasper.ps1', '-Pasta', str(self.tmp), '-Sim')       # nem é uma instalação
        self.assertEqual(code, 1, output)

    def test_a_damaged_package_is_refused_before_anything_changes(self):
        before = self.state()
        with open(self.package / 'pacote' / 'js' / 'auto.js', 'ab') as handle:
            handle.write(b' lixo')
        code, output = self.update()
        self.assertEqual(code, 1, output)
        self.assertEqual(self.state(), before)
        self.assertEqual(self.backups(), [])

    def test_it_will_not_run_while_the_launcher_is_open(self):
        launcher = self.tmp / 'aberto' / 'Abrir-AD-Kasper.exe'
        launcher.parent.mkdir()
        shutil.copy2(Path(os.environ['WINDIR']) / 'System32' / 'ping.exe', launcher)
        process = subprocess.Popen([str(launcher), '-t', '127.0.0.1'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: (process.kill(), process.wait()))
        time.sleep(1)
        before = self.state()
        code, output = self.update()
        self.assertEqual(code, 1, output)
        self.assertEqual(self.state(), before)

    def test_a_failure_halfway_undoes_everything_including_the_launcher(self):
        before = self.state()
        locked = self.install / 'js' / 'voice.js'                   # outro programa segurando um arquivo que seria trocado
        self.new['js/voice.js'] = 'voice novo'
        self.make_package()
        holder = subprocess.Popen([POWERSHELL, '-NoProfile', '-Command', f"$f = [IO.File]::Open('{locked}', 'Open', 'Read', 'Read'); Start-Sleep 40"])
        self.addCleanup(lambda: (holder.kill(), holder.wait()))
        time.sleep(3)
        code, output = self.update()
        holder.kill()
        self.assertEqual(code, 1, output)
        self.assertEqual(self.state(), before)                      # tudo como estava, inclusive o iniciador e o arquivo novo que não existe mais

    def test_it_works_from_a_polluted_powershell_environment(self):
        env = dict(os.environ, PSModulePath=r'C:\Program Files\PowerShell\7\Modules')
        code, output = self.update(env=env)
        self.assertEqual(code, 0, output)

    # ----- reverter -----
    def test_reverting_restores_the_files_and_keeps_the_new_launcher_by_default(self):
        before = self.state()
        self.assertEqual(self.update()[0], 0)
        folder = self.backups()[0]
        code, output = self.run_script('Reverter-AD-Kasper.ps1', '-PastaBackup', str(folder), '-Sim')
        self.assertEqual(code, 0, output)
        after = self.state()
        self.assertEqual(after.pop('Abrir-AD-Kasper.exe'), NEW_EXE)   # o iniciador novo é o que faz o navegador voltar à versão restaurada
        expected = dict(before)
        expected.pop('Abrir-AD-Kasper.exe')
        self.assertEqual(after, expected)
        self.assertNotIn('js/voice-adapt.js', after)

    def test_reverting_with_the_launcher_returns_to_the_exact_previous_state(self):
        before = self.state()
        self.assertEqual(self.update()[0], 0)
        folder = self.backups()[0]
        code, output = self.run_script('Reverter-AD-Kasper.ps1', '-PastaBackup', str(folder), '-Sim', '-ComExe')
        self.assertEqual(code, 0, output)
        self.assertEqual(self.state(), before)

    def test_the_reverter_inside_the_backup_works_on_its_own(self):
        before = self.state()
        self.assertEqual(self.update()[0], 0)
        folder = self.backups()[0]
        shutil.rmtree(self.package)                                 # só a pasta do backup, sem o pacote
        result = subprocess.run([POWERSHELL, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(folder / 'Reverter-AD-Kasper.ps1'), '-Sim', '-ComExe'],
                                capture_output=True, stdin=subprocess.DEVNULL, timeout=180)
        self.assertEqual(result.returncode, 0, result.stdout.decode('cp850', 'replace'))
        self.assertEqual(self.state(), before)

    def test_the_scripts_are_versioned_with_windows_line_endings_and_a_bom(self):
        for name in ('Atualizar-AD-Kasper.ps1', 'Reverter-AD-Kasper.ps1'):
            raw = (TOOLS / name).read_bytes()
            self.assertTrue(raw.startswith(b'\xef\xbb\xbf'), name)  # sem BOM o Windows PowerShell 5.1 lê os acentos errado
            self.assertEqual(raw.count(b'\r\n'), raw.count(b'\n'), name)
        for name in ('Atualizar-AD-Kasper.bat', 'Reverter-AD-Kasper.bat'):
            raw = (TOOLS / name).read_bytes()
            self.assertEqual(raw.count(b'\r\n'), raw.count(b'\n'), name)
            raw.decode('ascii')                                      # o cmd não lê UTF-8 sem chcp


if __name__ == '__main__':
    unittest.main()
