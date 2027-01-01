"""Gera AgentsDashboard-instalador.zip para instalar o painel + Email-Agent em outro PC.

Só entram arquivos versionados no git (git archive HEAD): nada pessoal vai junto.
Uso: exportar.bat  [--email <pasta do Email-Agent>] [--saida <arquivo.zip>]
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DASHBOARD = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DASHBOARD / "backend"))

# Files that hold personal data. They are git-ignored, but if one is ever committed by
# mistake the export refuses instead of shipping it.
PERSONAL = re.compile(r"(^|/)(agents|tasks|commands|email|gcal|office|voice|conversa|accounts|filtros|config)\.json$"
                      r"|(^|/)google_[^/]*\.json$|(^|/)perfil\.txt$|(^|/)dados/|(^|/)venv/"
                      r"|\.log$|\.bad$")


class PersonalFiles(Exception):
    """The archive would contain personal files."""


def _git(repo: Path, *args: str) -> str:
    res = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"git falhou em {repo}: {res.stderr.strip()}")
    return res.stdout


def uncommitted(repo: Path) -> list:
    return [l for l in _git(repo, "status", "--porcelain").splitlines() if l.strip()]


def find_email_repo():
    """Folder of the agent linked in the E-mails tab, or None."""
    import email_bridge as eb
    try:
        folder = eb._folder()
    except Exception:
        return None
    return folder if folder.is_dir() else None


def build(out_zip: Path, dashboard_repo: Path, email_repo: Path) -> list:
    names = []
    out_zip = Path(out_zip)
    partial = out_zip.with_name(out_zip.name + ".tmp")
    try:
        with tempfile.TemporaryDirectory() as tmp, \
                zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as out:
            for repo, prefix in ((dashboard_repo, "AgentsDashboard"), (email_repo, "Email-Agent")):
                part = Path(tmp) / f"{prefix}.zip"
                _git(repo, "archive", "--format=zip", f"--prefix={prefix}/", "-o", str(part), "HEAD")
                with zipfile.ZipFile(part) as src:
                    bad = [i.filename for i in src.infolist() if PERSONAL.search(i.filename)]
                    if bad:
                        raise PersonalFiles("\n".join(bad))
                    for info in src.infolist():
                        if info.is_dir():
                            continue
                        data = src.read(info)
                        out.writestr(info, data)
                        names.append(info.filename)
                        if info.filename == "AgentsDashboard/installer/INSTALAR.bat":
                            out.writestr("INSTALAR.bat", data)
                            names.append("INSTALAR.bat")
        if "INSTALAR.bat" not in names:
            raise RuntimeError("o painel não tem installer/INSTALAR.bat commitado")
        os.replace(partial, out_zip)  # an old ZIP is only replaced by a complete new one
    finally:
        partial.unlink(missing_ok=True)
    return names


def main(argv=None, ask=input) -> int:
    p = argparse.ArgumentParser(description="Gera o ZIP de instalação para outro PC.")
    p.add_argument("--email", help="pasta do Email-Agent (padrão: a ligada na aba E-mails)")
    p.add_argument("--saida", help="arquivo .zip de saída")
    p.add_argument("--painel", default=str(DASHBOARD), help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    dash = Path(a.painel)
    mail = Path(a.email) if a.email else find_email_repo()
    if mail is None or not mail.is_dir():
        print("Não achei a pasta do Email-Agent. Ligue o agente na aba E-mails ou use --email <pasta>.")
        return 1
    out = Path(a.saida) if a.saida else dash / "AgentsDashboard-instalador.zip"
    dirty = {name: uncommitted(repo) for name, repo in (("AgentsDashboard", dash), ("Email-Agent", mail))}
    if any(dirty.values()):
        print("Há mudanças não commitadas — elas NÃO vão no ZIP (só o último commit vai):")
        for name, lines in dirty.items():
            for line in lines:
                print(f"  {name}: {line}")
        if ask("Continuar mesmo assim? (s/N) ").strip().lower() not in ("s", "sim"):
            print("Cancelado.")
            return 1
    try:
        names = build(out, dash, mail)
    except PersonalFiles as e:
        print("[ERRO] Estes arquivos pessoais estão commitados no git e iriam no ZIP:")
        for line in str(e).splitlines():
            print(f"  {line}")
        print("Tire-os do git (git rm --cached <arquivo>), faça um commit e rode de novo.")
        return 1
    except (RuntimeError, OSError) as e:
        print(f"[ERRO] Não deu para gerar o ZIP: {e}")
        return 1
    print(f"[OK] {out}  ({len(names)} arquivos)")
    print("No outro PC: descompacte e dê dois cliques em INSTALAR.bat.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
