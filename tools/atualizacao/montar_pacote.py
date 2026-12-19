"""Monta o pacote de atualização da instalação Windows (edição Igreja, porta 17358).

    python tools/atualizacao/montar_pacote.py [--out dist] [--sem-exe]

Junta os scripts desta pasta, os arquivos do aplicativo (como estão no disco, que precisam conferir com o sw.js) e o
Abrir-AD-Kasper.exe compilado com tools/release.py (precisa do Go; sem ele, use --sem-exe). O resultado é
AD-Kasper-Atualizacao-<commit>.zip, que o operador extrai no notebook da igreja e executa com Atualizar-AD-Kasper.bat.
"""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import release  # noqa: E402  (a mesma lista de arquivos do cache offline e a mesma receita do executável)

PRESERVAR = {"config.js", "dados/harpa.js"}     # específicos da igreja: nunca sobrescritos se já existirem
SCRIPTS = ["Atualizar-AD-Kasper.ps1", "Atualizar-AD-Kasper.bat", "Reverter-AD-Kasper.ps1", "Reverter-AD-Kasper.bat"]


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument("--sem-exe", action="store_true", help="não inclui o Abrir-AD-Kasper.exe (não compila)")
    options = parser.parse_args()

    subprocess.run([sys.executable, str(ROOT / "tools/release.py"), "--check"], check=True)   # sw.js confere com os arquivos
    runtime = list(release.ASSETS) + ["README.md", "LEIA-ME.txt"]
    commit = git("rev-parse", "--short", "HEAD")
    if git("status", "--porcelain", "--", *runtime):
        commit += "-sujo"      # arquivos do aplicativo com alterações ainda sem commit
    name = f"AD-Kasper-Atualizacao-{commit}"
    version = next(line.split("'")[1] for line in (ROOT / "js/storage.js").read_text("utf8").splitlines() if "H.VERSION" in line)

    files = []
    for rel in runtime:
        data = (ROOT / rel).read_bytes()
        files.append({"caminho": rel, "sha256": hashlib.sha256(data).hexdigest(), "preservar": rel in PRESERVAR, "dados": data})
    if not options.sem_exe:
        with tempfile.TemporaryDirectory() as build:
            release.package(Path(build), False, True)     # compila o executável da edição Igreja (porta 17358)
            exe = zipfile.ZipFile(Path(build) / "AD-Kasper-11-Igreja.zip").read("Abrir-AD-Kasper.exe")
        files.append({"caminho": "Abrir-AD-Kasper.exe", "sha256": hashlib.sha256(exe).hexdigest(), "preservar": False, "dados": exe})

    manifest = {"versao": version, "commit": commit, "edicao": "Igreja", "porta": 17358,
                "arquivos": [{k: v for k, v in f.items() if k != "dados"} for f in files]}
    readme = (HERE / "LEIA-ME-ATUALIZACAO.txt").read_text("utf8").replace("{VERSAO}", version).replace("{COMMIT}", commit)
    options.out.mkdir(parents=True, exist_ok=True)
    target = options.out / f"{name}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for script in SCRIPTS:
            archive.write(HERE / script, f"{name}/{script}")
        archive.writestr(f"{name}/LEIA-ME-ATUALIZACAO.txt", readme.replace("\r\n", "\n").replace("\n", "\r\n"))
        archive.writestr(f"{name}/pacote/MANIFEST.json", json.dumps(manifest, indent=1, ensure_ascii=False))
        for item in files:
            archive.writestr(f"{name}/pacote/{item['caminho']}", item["dados"])
    print(target, target.stat().st_size, "bytes,", len(files), "arquivos no pacote")


if __name__ == "__main__":
    main()
