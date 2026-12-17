"""Gera o cache verificável e as duas edições do AD Kasper (Python 3.9+)."""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import re
import tempfile
from pathlib import Path
from shutil import copy2
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from ico_para_syso import converter
ASSETS = ["index.html", "projetor.html", "config.js", "style.css", "departamentos.css",
          "dados/harpa.js", "dados/harpa-modelo.json", "dados/fundos.js"]
ASSETS += sorted(p.relative_to(ROOT).as_posix() for pattern in ("js/*.js", "css/*.css")
                 for p in ROOT.glob(pattern))


def worker(base):
    manifest = {p: hashlib.sha256((base / p).read_bytes()).hexdigest() for p in ASSETS}
    encoded = json.dumps(manifest, ensure_ascii=False, indent=2)
    template = (ROOT / "tools/worker-template.js").read_text(encoding="utf8")
    revision = hashlib.sha256((template + encoded).encode()).hexdigest()[:18]
    return template.replace("__FILES__", encoded).replace("__REVISION__", revision)


def package(out, distribution, windows):
    with tempfile.TemporaryDirectory() as directory:
        stage = Path(directory)
        for rel in ASSETS + ["README.md", "LEIA-ME.txt"]:
            (stage / rel).parent.mkdir(parents=True, exist_ok=True)
            copy2(ROOT / rel, stage / rel)
        if distribution:
            (stage / "config.js").write_text(
                "window.KASPER_CONFIG = Object.freeze({onlineBible:false, onlineLyrics:true});\n",
                encoding="utf8")
            (stage / "dados/harpa.js").write_text("window.HARPA = [];\n", encoding="utf8")
            # Identidade neutra para que o cliente use a própria igreja.
            index = (stage / "index.html").read_text(encoding="utf8")
            index = re.sub(r'<span class="ad-emblem".*?</svg>\s*</span>', '',
                           index, flags=re.S)
            index = index.replace("Assembleia de Deus – AD Kasper", "AD Kasper")
            index = index.replace(">Assembleia de Deus</span>", ">Mesa de projeção</span>")
            (stage / "index.html").write_text(index, encoding="utf8")
        else:
            for rel in [".github/workflows/verify.yml", ".gitattributes", ".gitignore"]:
                dest = stage / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                copy2(ROOT / rel, dest)
            for prefix in ["tools", "tests"]:
                for source in (ROOT / prefix).glob("*"):
                    if not source.is_file(): continue
                    dest = stage / prefix / source.name
                    dest.parent.mkdir(exist_ok=True)
                    copy2(source, dest)
        (stage / "sw.js").write_text(worker(stage), encoding="utf8")
        if windows:
            port = "17359" if distribution else "17358"
            # O Go só embute o ícone (.syso) ao compilar um diretório com go.mod.
            with tempfile.TemporaryDirectory() as build:
                build = Path(build)
                for name in ("launcher.go", "desktop_windows.go", "display.go"):
                    copy2(ROOT / "tools" / name, build / name)
                (build / "go.mod").write_text("module launcher\n\ngo 1.21\n", encoding="utf8")
                converter(ROOT / "tools/ad-kasper.ico", build / "rsrc_windows_amd64.syso")
                subprocess.run(["go", "build", "-trimpath", "-buildvcs=false", "-ldflags",
                                "-s -w -X main.port=" + port, "-o", str(stage / "Abrir-AD-Kasper.exe"), "."],
                               env={**os.environ, "GOOS":"windows", "GOARCH":"amd64", "CGO_ENABLED":"0"},
                               cwd=build, check=True)
        suffix = "Distribuicao" if distribution else "Igreja"
        with ZipFile(out / f"AD-Kasper-11-{suffix}.zip", "w", ZIP_DEFLATED) as archive:
            for p in sorted(stage.rglob("*")):
                if p.is_file(): archive.write(p, p.relative_to(stage))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--windows", action="store_true", help="Inclui o iniciador Windows x64 (requer Go).")
    options = parser.parse_args()
    path = ROOT / "sw.js"
    current = worker(ROOT)
    if options.check:
        if not path.exists() or path.read_text(encoding="utf8") != current:
            raise SystemExit("Cache desatualizado. Execute python tools/release.py.")
    else:
        path.write_bytes(current.encode("utf8"))  # sempre LF: o hash precisa ser o mesmo que o GitHub Pages serve
    if options.out:
        options.out.mkdir(parents=True, exist_ok=True)
        for profile in (False, True): package(options.out, profile, options.windows)
