"""Gera o instalador do programa para Windows, com Python, bibliotecas e modelo de voz dentro.

Primeiro monta a pasta build/programa, depois o dist/AgentsDashboard-Setup-<versão>.exe.

Só entra o que está no git, como no exportar.py. Nada pessoal: a pasta pronta é conferida antes de valer.
Uso: construir.bat  [--email <pasta do Email-Agent>] [--saida <pasta>]
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from exportar import DASHBOARD as PAINEL, PERSONAL, PersonalFiles, _git, find_email_repo, uncommitted  # noqa: E402

BUILD = PAINEL / "build"
BAIXADOS = BUILD / "baixados"
LICENCAS = PAINEL / "installer" / "licencas"
CSC = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"

PYTHON_ARQUIVO = "cpython-3.14.11+20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
PYTHON_URL = "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/" + PYTHON_ARQUIVO.replace("+", "%2B")
PYTHON_SHA = "2f672c11688b2da2978d8cdad544ae6b8260e015a913f0890b57855da0d7a69d"

VOZ_URL = "https://huggingface.co/Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120/"
VOZ = {
    "model.bin": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
    "config.json": "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828",
    "tokenizer.json": "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
    "vocabulary.txt": "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
}
INNO_ARQUIVO = "innosetup-6.7.3.exe"
INNO_URL = "https://github.com/jrsoftware/issrc/releases/download/is-6_7_3/" + INNO_ARQUIVO
INNO_SHA = "9c73c3bae7ed48d44112a0f48e66742c00090bdb5bef71d9d3c056c66e97b732"
WEBVIEW2_URL = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
# of the e-mail agent: its libraries are already in the program, and a requirements.txt would offer to install them again
NAO_VAI = (".gitignore", "requirements.txt", "requirements-dev.txt")
RECEITA = 2  # changes when python_incluido() does something new, so an old copy is not reused


# ─── Downloads ────────────────────────────────────────────────────────────────

def _sha256(arquivo: Path) -> str:
    with open(arquivo, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def baixar(url: str, sha256: str, nome: str) -> Path:
    """The file in build/baixados, downloaded if needed. It is only used if the fingerprint matches."""
    destino = BAIXADOS / nome
    if destino.is_file() and _sha256(destino) == sha256:
        return destino
    destino.parent.mkdir(parents=True, exist_ok=True)
    parte = destino.with_name(destino.name + ".parte")
    print(f"Baixando {nome}...")
    try:
        with urllib.request.urlopen(url, timeout=60) as r, open(parte, "wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
        if _sha256(parte) != sha256:
            raise RuntimeError(f"{nome}: o arquivo baixado não é o esperado (impressão digital diferente). Nada foi usado.")
        os.replace(parte, destino)
    finally:
        parte.unlink(missing_ok=True)
    return destino


def da_microsoft(arquivo: Path) -> bool:
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "$a = Get-AuthenticodeSignature -LiteralPath $env:ALVO; if ($a.Status -eq 'Valid') { $a.SignerCertificate.Subject }"],
                       env={**os.environ, "ALVO": str(arquivo)}, capture_output=True, text=True)
    return "O=Microsoft Corporation," in r.stdout


def webview2() -> Path:
    """Microsoft's small installer of WebView2. It has no fixed fingerprint, so its signature is checked."""
    destino = BAIXADOS / "webview2.exe"
    if not destino.is_file():
        destino.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(WEBVIEW2_URL, timeout=60) as r:
            destino.write_bytes(r.read())
    if not da_microsoft(destino):
        destino.unlink()
        raise RuntimeError("O instalador do WebView2 baixado não tem a assinatura da Microsoft. Nada foi usado.")
    return destino


def inno_setup() -> Path:
    """The program that makes installers, as a portable copy in build/: nothing is installed on this PC."""
    pasta = BUILD / "inno-6.7.3"
    if not (pasta / "ISCC.exe").is_file():
        exe = baixar(INNO_URL, INNO_SHA, INNO_ARQUIVO)
        subprocess.run([str(exe), "/PORTABLE=1", "/CURRENTUSER", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NOICONS", f"/DIR={pasta}"],
                       check=True, timeout=300)
    return pasta


def modelo_de_voz() -> Path:
    for nome, sha in VOZ.items():
        baixar(VOZ_URL + nome, sha, f"voz-small/{nome}")
    return BAIXADOS / "voz-small"


# ─── Python and libraries ─────────────────────────────────────────────────────

def python_incluido(requisitos: str) -> Path:
    """Portable Python with the libraries, ready to be copied. Kept in build/ until the list changes."""
    marca = hashlib.sha256(f"{RECEITA}|{PYTHON_SHA}|{requisitos}".encode()).hexdigest()[:12]
    pronto = BUILD / f"python-{marca}"
    if pronto.is_dir():
        return pronto / "python"
    pacote = baixar(PYTHON_URL, PYTHON_SHA, PYTHON_ARQUIVO)
    BUILD.mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="python-tmp-", dir=BUILD))
    try:
        _preparar(tmp, pacote, requisitos)
        os.replace(tmp, pronto)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)  # only still there if something failed
    return pronto / "python"


def _preparar(tmp: Path, pacote: Path, requisitos: str) -> None:
    print("Preparando o Python e as bibliotecas (alguns minutos)...")
    with tarfile.open(pacote) as t:
        t.extractall(tmp, filter="data")
    python = tmp / "python"
    lista = tmp / "requisitos.txt"
    lista.write_text(requisitos, "utf-8")
    _python(python, "-m", "pip", "install", "--no-deps", "--require-hashes", "--no-compile", "--disable-pip-version-check",
            "--no-warn-script-location", "-q", "-r", str(lista))
    falta = faltando(_python(python, "-m", "pip", "check", "--disable-pip-version-check", pode_falhar=True))
    if falta:
        raise RuntimeError("Bibliotecas que não combinam:\n" + "\n".join(falta))
    enxugar(python)
    compilar(python, tmp, python / "Lib")


def faltando(pip_check: str) -> list:
    """What "pip check" complains about, except the two libraries left out on purpose."""
    return [l for l in pip_check.splitlines() if l.strip() and l != "No broken requirements found."
            and not re.fullmatch(r"\S+ \S+ requires (av|hf-xet), which is not installed\.", l)]


def _python(python: Path, *args: str, pode_falhar: bool = False) -> str:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "PIP_"))}
    r = subprocess.run([str(python / "python.exe"), "-I", "-B", *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env)
    if r.returncode and not pode_falhar:
        raise RuntimeError(f"O Python incluído falhou em {' '.join(args[:3])}:\n{(r.stdout + r.stderr).strip()[-2000:]}")
    return r.stdout


def enxugar(python: Path) -> None:
    site = python / "Lib" / "site-packages"
    shutil.rmtree(python / "Scripts", ignore_errors=True)  # shortcuts with the folder of whoever built it inside; none is used
    for doc in (site / "googleapiclient" / "discovery_cache" / "documents").glob("*.json"):
        if doc.name != "calendar.v3.json":
            doc.unlink()
    (site / "ctranslate2" / "cudnn64_9.dll").unlink(missing_ok=True)  # NVIDIA's, only for video cards


def compilar(python: Path, raiz: Path, *pastas: Path) -> None:
    """.pyc files without the path of this PC. They are not checked against the .py again, so the
    program's folder is never written to while in use."""
    for cache in (c for p in pastas for c in list(p.rglob("__pycache__"))):
        shutil.rmtree(cache)
    _python(python, "-m", "compileall", "-q", "-f", "-j", "0", "--invalidation-mode", "unchecked-hash",
            "-s", str(raiz), *map(str, pastas))


# ─── What comes from git ──────────────────────────────────────────────────────

def do_git(pasta: Path, destino: Path, entra) -> None:
    """Copies the last commit of a repository (or of a folder inside one)."""
    dentro = _git(pasta, "rev-parse", "--show-prefix").strip()
    topo = Path(_git(pasta, "rev-parse", "--show-toplevel").strip())
    r = subprocess.run(["git", "-C", str(topo), "archive", "--format=zip", f"HEAD:{dentro}"], capture_output=True)
    if r.returncode:
        raise RuntimeError(f"git falhou em {pasta}: {r.stderr.decode('utf-8', 'replace').strip()}")
    with zipfile.ZipFile(io.BytesIO(r.stdout)) as z:
        for info in z.infolist():
            partes = info.filename.split("/")
            if not info.is_dir() and "tests" not in partes and entra(partes):
                z.extract(info, destino)


def pasta_email(painel: Path):
    modulo = painel / "modules" / "Email-Agent"
    return modulo if modulo.is_dir() else find_email_repo()


def _emails_do_git(*repos: Path) -> list:
    achados = set()
    for repo in repos:
        for args in (("config", "user.email"), ("log", "-1", "--format=%ae")):
            try:
                achados.add(_git(repo, *args).strip())
            except RuntimeError:
                pass  # not configured
    return sorted(achados - {""})


# ─── Nothing personal ─────────────────────────────────────────────────────────

def _formas(texto: str) -> set:
    """How a text may be written inside a file, to look for in the lowercased bytes."""
    formas = {texto, texto.replace("\\", "/"), texto.replace("\\", "\\\\"), json.dumps(texto)[1:-1]}
    return {v.encode(c).lower() for f in formas for v in (f.lower(), f.upper(), f) for c in ("utf-8", "utf-16-le")}


def pessoais(pasta: Path, emails=()) -> list:
    """Files with a personal name, or with this PC's folders or the git e-mail inside, text or binary."""
    procura = {"caminho deste computador": [os.environ.get("USERPROFILE", ""), str(PAINEL)], "e-mail do git": list(emails)}
    agulhas = [(motivo, f) for motivo, textos in procura.items() for t in textos if t for f in _formas(t)]
    achados = []
    for arquivo in sorted(p for p in pasta.rglob("*") if p.is_file()):
        nome = arquivo.relative_to(pasta).as_posix()
        if not nome.startswith(("python/", "models/")) and PERSONAL.search(nome):
            achados.append(f"{nome}: arquivo pessoal")
            continue
        dados = arquivo.read_bytes().lower()
        motivos = {motivo for motivo, f in agulhas if f in dados and _inteiro(dados, f)}
        achados += [f"{nome}: {motivo}" for motivo in sorted(motivos)]
    return achados


def _inteiro(dados: bytes, f: bytes) -> bool:
    """C:\\Users\\Ana must not match C:\\Users\\Anabela."""
    return re.search(re.escape(f) + rb"(?![a-z0-9_-])", dados) is not None


# ─── Launcher and licences ────────────────────────────────────────────────────

def iniciador(fonte: Path, versao: str, exe: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        info = Path(tmp) / "versao.cs"
        info.write_text(f'''using System.Reflection;
[assembly: AssemblyTitle("Agents Dashboard")]
[assembly: AssemblyProduct("Agents Dashboard")]
[assembly: AssemblyVersion("{versao}.0")]
[assembly: AssemblyFileVersion("{versao}.0")]
''', "utf-8")
        r = subprocess.run([str(CSC), "/nologo", "/target:winexe", "/platform:x64", "/optimize+", "/codepage:65001",
                            f"/win32icon:{fonte / 'icones' / 'AgentsDashboard.ico'}", f"/out:{exe}",
                            str(fonte / "iniciador.cs"), str(info)], capture_output=True)
    if r.returncode:
        raise RuntimeError(f"O iniciador não compilou:\n{r.stdout.decode('mbcs', 'replace')}")


def licencas(python: Path, destino: Path) -> None:
    """One folder per library with its licence. A library without one stops everything."""
    site = python / "Lib" / "site-packages"
    linhas, faltam = [], []
    (destino / "python").mkdir(parents=True)
    shutil.copy2(python / "LICENSE.txt", destino / "python")
    for info in sorted(site.glob("*.dist-info"), key=lambda p: p.name.lower()):
        nome, versao = info.name.removesuffix(".dist-info").rsplit("-", 1)
        achadas = [f for base in (info, site / nome) for f in base.rglob("*") if f.is_file()
                   and re.match(r"(licen[cs]e|copying|notice|thirdpartynotices)", f.name, re.I) and f.suffix.lower() not in (".py", ".pyc")]
        achadas = achadas or [f for f in [LICENCAS / f"{nome}.txt"] if f.is_file()]
        if not achadas:
            faltam.append(nome)
            continue
        pasta = destino / f"{nome}-{versao}"
        pasta.mkdir()
        for n, f in enumerate(achadas):
            alvo = pasta / f.name
            shutil.copy2(f, alvo if not alvo.exists() else pasta / f"{n}-{f.name}")
        linhas.append(f"{nome} {versao}")
    if faltam:
        raise RuntimeError(f"Sem o texto da licença de: {', '.join(faltam)}. Ponha em installer/licencas/<nome>.txt.")
    shutil.copy2(LICENCAS / "modelo-de-voz.txt", destino)
    shutil.copy2(LICENCAS / "supertonic.txt", destino)
    shutil.copy2(LICENCAS / "inno-setup.txt", destino)
    (destino / "LEIA.txt").write_text(
        "O Agents Dashboard leva junto o Python, um modelo de reconhecimento de voz e as bibliotecas abaixo.\n"
        "Cada pasta tem a licença de uma delas.\n\n" + "\n".join(linhas) + "\n", "utf-8")


def instalador(pasta: Path, versao: str, destino: Path, *opcoes: str) -> Path:
    r = subprocess.run([str(inno_setup() / "ISCC.exe"), "/Qp", f"/DVersao={versao}", f"/DPasta={pasta}", f"/DWebView2={webview2()}",
                        f"/O{destino}", *opcoes, str(PAINEL / "installer" / "programa.iss")], capture_output=True)
    if r.returncode:
        raise RuntimeError("O Inno Setup falhou:\n" + (r.stdout + r.stderr).decode("mbcs", "replace").strip()[-2000:])
    nome = "AgentsDashboardProva" if "/DTeste" in opcoes else "AgentsDashboard"
    return destino / f"{nome}-Setup-{versao}.exe"


def _versao(pasta: Path) -> str:
    return re.search(r'VERSION = "([\d.]+)"', (pasta / "backend" / "version.py").read_text("utf-8")).group(1)


# ─── Assembly ─────────────────────────────────────────────────────────────────

def _limpar(pasta: Path) -> None:
    if not pasta.exists():
        return
    if not (pasta / "PROGRAMA").is_file():
        raise RuntimeError(f"A pasta {pasta} já existe e não foi feita por este script. Tire-a de lá ou use --saida.")
    shutil.rmtree(pasta)


def montar(saida: Path, painel: Path, email: Path) -> Path:
    """The folder saida/programa, complete. The old one is only replaced by a new one that passed every check."""
    pronto, tmp = Path(saida) / "programa", Path(saida) / "programa-tmp"
    if pronto.exists() and not (pronto / "PROGRAMA").is_file():
        _limpar(pronto)  # raises
    _limpar(tmp)
    tmp.mkdir(parents=True)
    (tmp / "PROGRAMA").write_text("Este arquivo diz ao painel que ele está rodando como programa.\n", "utf-8")
    emails = _emails_do_git(painel, email)

    def conferir():
        achados = pessoais(tmp, emails)
        if achados:
            raise PersonalFiles("\n".join(achados))

    do_git(painel, tmp, lambda p: p[0] in ("backend", "frontend", "desktop") and len(p) > 1 and not p[-1].endswith(".cs"))
    do_git(email, tmp / "email-agent", lambda p: p[0] != "docs" and p[-1] not in NAO_VAI)
    conferir()  # before the slow part

    python = python_incluido(_git(painel, "show", "HEAD:./installer/requisitos-programa.txt"))
    print("Juntando tudo...")
    shutil.copytree(python, tmp / "python")
    shutil.copytree(modelo_de_voz(), tmp / "models" / "voz-small")
    with tempfile.TemporaryDirectory() as fonte:
        do_git(painel, Path(fonte), lambda p: p[0] == "desktop")
        iniciador(Path(fonte) / "desktop", _versao(tmp), tmp / "AgentsDashboard.exe")
    licencas(tmp / "python", tmp / "licencas")
    compilar(tmp / "python", tmp, tmp / "backend", tmp / "desktop")
    print("Conferindo se não há nada pessoal...")
    conferir()
    _limpar(pronto)
    os.replace(tmp, pronto)
    return pronto


def main(argv=None, ask=input) -> int:
    p = argparse.ArgumentParser(description="Monta o programa para Windows.")
    p.add_argument("--email", help="pasta do Email-Agent (padrão: modules/Email-Agent ou a ligada na aba E-mails)")
    p.add_argument("--saida", default=str(BUILD), help="onde criar a pasta programa/")
    p.add_argument("--so-pasta", action="store_true", help="monta a pasta e não gera o instalador")
    p.add_argument("--painel", default=str(PAINEL), help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    painel = Path(a.painel).resolve()
    email = Path(a.email).resolve() if a.email else pasta_email(painel)
    if email is None or not email.is_dir():
        print("Não achei a pasta do Email-Agent. Ligue o agente na aba E-mails ou use --email <pasta>.")
        return 1
    sujo = {nome: uncommitted(repo) for nome, repo in (("AgentsDashboard", painel), ("Email-Agent", email))}
    if any(sujo.values()):
        print("Há mudanças não commitadas. Elas NÃO entram no programa (só o último commit entra):")
        for nome, linhas in sujo.items():
            for linha in linhas:
                print(f"  {nome}: {linha}")
        if ask("Continuar mesmo assim? (s/N) ").strip().lower() not in ("s", "sim"):
            print("Cancelado.")
            return 1
    try:
        pronto = montar(Path(a.saida).resolve(), painel, email)
        if not a.so_pasta:
            print("Gerando o instalador (alguns minutos)...")
            pronto = instalador(pronto, _versao(pronto), painel / "dist")
    except PersonalFiles as e:
        print("[ERRO] Isto é pessoal e iria junto com o programa. Nada foi gerado:")
        for linha in str(e).splitlines():
            print(f"  {linha}")
        return 1
    except (RuntimeError, OSError) as e:
        print(f"[ERRO] Não deu para montar o programa: {e}")
        return 1
    print(f"[OK] {pronto}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
