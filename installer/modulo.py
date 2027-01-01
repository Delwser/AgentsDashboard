"""Monta o arquivo de um módulo, que vai anexado à release do painel no GitHub.

Uso: python installer/modulo.py financas <pasta do agente>
Sai em dist/modulo-<id>-<versão>.zip, com o tamanho e o SHA-256 para o catálogo de backend/modules.py.
Só entra o que está no último commit, e o mesmo commit dá sempre o mesmo arquivo.
"""
from __future__ import annotations

import hashlib
import io
import subprocess
import sys
import zipfile
from pathlib import Path

PAINEL = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(PAINEL / "backend"), str(PAINEL / "installer")]

# What the module starts with, in files that are the person's from then on
COMECO = {"financas": {"ativos.json": '{\n  "ativos": [],\n  "intervalo_minutos": 60\n}\n'}, "conversa": {}}


def pacote(pasta: Path, modulo) -> bytes:
    r = subprocess.run(["git", "-C", str(pasta), "archive", "--format=zip", "HEAD", "."], capture_output=True)
    if r.returncode:
        raise RuntimeError(f"git falhou em {pasta}: {r.stderr.decode('utf-8', 'replace').strip()}")
    arquivos = {}
    with zipfile.ZipFile(io.BytesIO(r.stdout)) as z:
        for info in z.infolist():
            partes = info.filename.split("/")
            if not info.is_dir() and "tests" not in partes and not partes[-1].startswith(".") and partes[0] not in modulo.personal:
                arquivos[info.filename] = z.read(info).replace(b"\r\n", b"\n")
    arquivos.update({nome: texto.encode() for nome, texto in COMECO[modulo.id].items()})
    saida = io.BytesIO()
    # stored, with a fixed date: the result does not depend on this PC nor on the version of zlib
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_STORED) as z:
        for nome in sorted(arquivos):
            info = zipfile.ZipInfo(nome, (2020, 1, 1, 0, 0, 0))
            info.create_system = 0
            z.writestr(info, arquivos[nome])
    return saida.getvalue()


def main(argv) -> int:
    from construir import _emails_do_git, _formas
    from modules import CATALOG
    if len(argv) != 2 or argv[0] not in CATALOG:
        print(__doc__)
        return 1
    modulo, pasta = CATALOG[argv[0]], Path(argv[1]).resolve()
    dados = pacote(pasta, modulo)
    if any(f in dados.lower() for t in (str(Path.home()), str(PAINEL.parent), *_emails_do_git(pasta)) for f in _formas(t)):
        print("[ERRO] Há um caminho deste computador ou o e-mail do git dentro do módulo. Nada foi gerado.")
        return 1
    destino = PAINEL / "dist" / modulo.file
    destino.parent.mkdir(exist_ok=True)
    destino.write_bytes(dados)
    sha = hashlib.sha256(dados).hexdigest()
    print(f"{destino}\nsize {len(dados)}\nsha  {sha}")
    if (modulo.size, modulo.sha) != (len(dados), sha):
        print("[AVISO] O catálogo em backend/modules.py tem outro tamanho ou SHA-256: atualize antes de publicar.")
        return 2
    print("[OK] Igual ao catálogo.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
