"""Assembling the program folder. Python, model and libraries are fake here: the real ones take minutes."""
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "installer"))

import construir as k  # noqa: E402

EMAIL = "pessoa.teste@exemplo.com"


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "core.autocrlf=false", *args], check=True, capture_output=True)


def repo(folder, files):
    folder.mkdir(parents=True)
    for name, content in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(content, "utf-8")
    git(folder, "init", "-q")
    git(folder, "config", "user.email", EMAIL)
    git(folder, "config", "user.name", "Teste")
    git(folder, "add", "-A")
    git(folder, "commit", "-qm", "x")
    return folder


@pytest.fixture
def panel(tmp_path):
    return repo(tmp_path / "Painel é", {
        "backend/main.py": "a = 1\n", "backend/version.py": 'VERSION = "2.1.0"\n', "backend/tests/test_x.py": "",
        "frontend/index.html": "<html>", "frontend/tests/a.test.mjs": "", "desktop/programa.py": "", "desktop/iniciador.cs": "",
        "desktop/tests/t.py": "", "desktop/icones/AgentsDashboard.ico": "", "start.bat": "", "docs/x.md": "", "README.md": "",
        "installer/requisitos-programa.txt": "x==1\n",
    })


@pytest.fixture
def mail(tmp_path):
    return repo(tmp_path / "Email Agente", {"email_agent.py": "", "emailcore/view.py": "", "tests/test_a.py": "",
                                            "docs/plano.md": "", "requirements.txt": "", ".gitignore": "accounts.json\n"})


@pytest.fixture(autouse=True)
def fakes(tmp_path, monkeypatch):
    """Quick stand-ins for the heavy parts."""
    def python(requisitos):
        d = tmp_path / "pronto" / "python"
        (d / "Lib").mkdir(parents=True, exist_ok=True)
        (d / "python.exe").write_bytes(b"MZ")
        (d / "Lib" / "config.json").write_text("{}")  # libraries may have files with these names
        return d

    monkeypatch.setattr(k, "python_incluido", python)
    monkeypatch.setattr(k, "iniciador", lambda fonte, versao, exe: exe.write_bytes(b"MZ"))
    monkeypatch.setattr(k, "licencas", lambda python, destino: destino.mkdir())
    monkeypatch.setattr(k, "compilar", lambda python, raiz, *pastas: None)


def files(folder):
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}


# ─── What goes in ─────────────────────────────────────────────────────────────

def test_only_what_is_in_git_and_no_tests(tmp_path, panel, mail):
    (panel / "backend" / "agents.json").write_text("{}")
    (panel / "backend" / "main.py").write_text("mudado")
    (mail / "accounts.json").write_text("[]")
    out = k.montar(tmp_path / "saida", panel, mail)
    assert out == tmp_path / "saida" / "programa"
    assert files(out) == {
        "PROGRAMA", "AgentsDashboard.exe", "backend/main.py", "backend/version.py", "frontend/index.html", "desktop/programa.py",
        "desktop/icones/AgentsDashboard.ico", "email-agent/email_agent.py", "email-agent/emailcore/view.py",
        "python/python.exe", "python/Lib/config.json"}
    assert (out / "backend" / "main.py").read_text() == "a = 1\n"


def test_assembling_again_replaces_the_old_one(tmp_path, panel, mail):
    out = k.montar(tmp_path / "saida", panel, mail)
    (out / "sobra.txt").touch()
    assert "sobra.txt" not in files(k.montar(tmp_path / "saida", panel, mail))


def test_a_folder_that_is_not_ours_is_not_erased(tmp_path, panel, mail):
    other = tmp_path / "saida" / "programa"
    other.mkdir(parents=True)
    (other / "foto.jpg").touch()
    with pytest.raises(RuntimeError, match="programa"):
        k.montar(tmp_path / "saida", panel, mail)
    assert (other / "foto.jpg").exists()


def test_email_agent_inside_the_public_copy(tmp_path, panel, mail, monkeypatch):
    (panel / "modules" / "Email-Agent" / "emailcore").mkdir(parents=True)
    (panel / "modules" / "Email-Agent" / "emailcore" / "view.py").write_text("daqui")
    git(panel, "add", "-A")
    git(panel, "commit", "-qm", "y")
    monkeypatch.setattr(k, "find_email_repo", lambda: mail)
    folder = k.pasta_email(panel)
    assert folder == panel / "modules" / "Email-Agent"
    out = k.montar(tmp_path / "saida", panel, folder)
    assert (out / "email-agent" / "emailcore" / "view.py").read_text() == "daqui"


def test_without_the_module_the_linked_agent_is_used(panel, mail, monkeypatch):
    monkeypatch.setattr(k, "find_email_repo", lambda: mail)
    assert k.pasta_email(panel) == mail


def test_uncommitted_changes_ask_first(tmp_path, panel, mail, capsys):
    (panel / "backend" / "main.py").write_text("mudado")
    args = ["--painel", str(panel), "--email", str(mail), "--saida", str(tmp_path / "saida")]
    assert k.main(args, ask=lambda _: "n") == 1
    assert "backend/main.py" in capsys.readouterr().out
    assert not (tmp_path / "saida" / "programa").exists()
    assert k.main([*args, "--so-pasta"], ask=lambda _: "s") == 0


def test_installer_is_made_from_the_checked_folder(tmp_path, panel, mail, monkeypatch, capsys):
    asked = []

    def instalador(pasta, versao, destino):
        asked.append((pasta, versao, destino))
        return destino / "x.exe"
    monkeypatch.setattr(k, "instalador", instalador)
    args = ["--painel", str(panel), "--email", str(mail), "--saida", str(tmp_path / "saida")]
    assert k.main(args) == 0
    assert asked == [(tmp_path / "saida" / "programa", "2.1.0", panel / "dist")]
    assert "x.exe" in capsys.readouterr().out


# ─── Nothing personal ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", ["backend/agents.json", "email-agent/accounts.json", "email-agent/dados/x.txt",
                                  "backend/google_token.json", "x.log"])
def test_personal_file_names(tmp_path, name):
    f = tmp_path / name
    f.parent.mkdir(parents=True, exist_ok=True)
    f.touch()
    assert k.pessoais(tmp_path) == [f"{name}: arquivo pessoal"]


@pytest.mark.parametrize("make", [
    lambda s: s.encode(), lambda s: b"\0\xff" + s.encode("utf-16-le") + b"\0\0", lambda s: json.dumps(s).encode(),
    lambda s: s.replace("\\", "/").upper().encode(), lambda s: b"MZ\0" + s.encode() + b"\0"])
@pytest.mark.parametrize("what", ["perfil", "email", "pasta"])
def test_personal_text_inside_files(tmp_path, monkeypatch, make, what):
    monkeypatch.setenv("USERPROFILE", r"C:\Users\João")
    monkeypatch.setattr(k, "PAINEL", Path(r"D:\Coisas\Painel"))
    text = {"perfil": r"C:\Users\João\x", "email": EMAIL, "pasta": r"D:\Coisas\Painel\backend"}[what]
    (tmp_path / "python").mkdir()
    (tmp_path / "python" / "lib.bin").write_bytes(b"antes " + make(text))
    assert [l.split(":")[0] for l in k.pessoais(tmp_path, [EMAIL])] == ["python/lib.bin"]


def test_someone_elses_folder_is_not_personal(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", r"C:\Users\Fulano")
    (tmp_path / "doc.txt").write_text(r"C:\Users\Victor\x e C:\Users\Public")
    assert k.pessoais(tmp_path, [EMAIL]) == []


@pytest.mark.parametrize("name,content", [("backend/tasks.json", "{}"), ("backend/nota.py", f"# {EMAIL}")])
def test_personal_things_in_git_stop_everything(tmp_path, panel, mail, capsys, name, content):
    (panel / name).write_text(content)
    git(panel, "add", "-A")
    git(panel, "commit", "-qm", "y")
    args = ["--painel", str(panel), "--email", str(mail), "--saida", str(tmp_path / "saida"), "--so-pasta"]
    assert k.main(args) == 1
    assert name in capsys.readouterr().out
    assert not (tmp_path / "saida" / "programa").exists()


# ─── Downloads ────────────────────────────────────────────────────────────────

def test_download_is_checked_and_reused(tmp_path, monkeypatch):
    monkeypatch.setattr(k, "BAIXADOS", tmp_path / "baixados")
    src = tmp_path / "a.bin"
    src.write_bytes(b"certo")
    sha = hashlib.sha256(b"certo").hexdigest()
    f = k.baixar(src.as_uri(), sha, "a.bin")
    assert f.read_bytes() == b"certo"
    src.unlink()
    assert k.baixar(src.as_uri(), sha, "a.bin") == f


def test_wrong_fingerprint_stops_and_leaves_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(k, "BAIXADOS", tmp_path / "baixados")
    src = tmp_path / "a.bin"
    src.write_bytes(b"trocado")
    with pytest.raises(RuntimeError, match="a.bin"):
        k.baixar(src.as_uri(), "0" * 64, "a.bin")
    assert files(tmp_path / "baixados") == set()


def test_damaged_file_from_before_is_downloaded_again(tmp_path, monkeypatch):
    monkeypatch.setattr(k, "BAIXADOS", tmp_path / "baixados")
    (tmp_path / "baixados").mkdir()
    (tmp_path / "baixados" / "a.bin").write_bytes(b"pela metade")
    src = tmp_path / "a.bin"
    src.write_bytes(b"certo")
    assert k.baixar(src.as_uri(), hashlib.sha256(b"certo").hexdigest(), "a.bin").read_bytes() == b"certo"


def test_webview2_must_be_signed_by_microsoft(tmp_path, monkeypatch):
    """It has no fixed fingerprint (Microsoft updates the file), so the signature is what is checked."""
    monkeypatch.setattr(k, "BAIXADOS", tmp_path / "baixados")
    signed = Path(os.environ["WINDIR"]) / "System32" / "WindowsPowerShell" / "v1.0" / "Modules" / "PSDiagnostics" / "PSDiagnostics.psm1"
    fake = tmp_path / "falso.exe"
    fake.write_bytes(b"MZ")
    monkeypatch.setattr(k, "WEBVIEW2_URL", fake.as_uri())
    with pytest.raises(RuntimeError, match="Microsoft"):
        k.webview2()
    assert files(tmp_path / "baixados") == set()
    assert k.da_microsoft(signed)
    monkeypatch.setattr(k, "da_microsoft", lambda f: True)
    assert k.webview2().read_bytes() == b"MZ"


def test_library_list_matches_the_browser_mode():
    text = (ROOT / "installer" / "requisitos-programa.txt").read_text("utf-8")
    exact = {re.sub(r"[-_.]+", "-", n).lower(): v for n, v in re.findall(r"^([\w.-]+)==(\S+) --hash=sha256:[0-9a-f]{64}$", text, re.M)}
    lines = [l for l in text.splitlines() if l and l[0] not in "#-"]
    assert len(exact) == len(lines) > 60 and not {"av", "hf-xet"} & set(exact)
    for f in ("requirements.txt", "requirements-voice.txt"):
        for n, v in re.findall(r"^([\w.-]+)(?:\[\w+\])?==(\S+)", (ROOT / "backend" / f).read_text("utf-8"), re.M):
            assert exact[re.sub(r"[-_.]+", "-", n).lower()] == v


def test_only_the_libraries_left_out_on_purpose_may_be_missing():
    known = "faster-whisper 1.2.1 requires av, which is not installed.\nhuggingface-hub 2.8.0 requires hf-xet, which is not installed.\n"
    assert k.faltando(known) == []
    assert k.faltando("No broken requirements found.\r\n") == []
    bad = "uvicorn 1 requires h11, which is not installed."
    other = "x 1 has requirement av>=99, but you have av 1."
    assert k.faltando(f"{known}{bad}\n{other}\n") == [bad, other]


# ─── Licences and launcher (the real functions) ───────────────────────────────

REAL = {n: getattr(k, n) for n in ("licencas", "iniciador", "compilar")}


def test_compiled_files_do_not_carry_this_pc(tmp_path, monkeypatch):
    base = Path(sys.base_prefix)
    d = tmp_path / "programa" / "backend"
    d.mkdir(parents=True)
    (d / "a.py").write_text("def f(): pass\n")
    REAL["compilar"](base, d.parent, d)
    REAL["compilar"](base, d.parent, d)  # again over the ones that are there
    pyc, = d.rglob("*.pyc")
    data = pyc.read_bytes()
    assert data[4:8] == b"\x01\0\0\0"  # never checked against the .py
    assert str(tmp_path).encode() not in data and b"a.py" in data


def dist(site, name, version, lic=None):
    d = site / f"{name}-{version}.dist-info"
    d.mkdir(parents=True)
    (d / "METADATA").write_text(f"Name: {name}\nVersion: {version}\n")
    if lic:
        (d / lic).parent.mkdir(exist_ok=True)
        (d / lic).write_text("texto da licença", "utf-8")


def test_every_library_brings_its_licence(tmp_path):
    py = tmp_path / "python"
    site = py / "Lib" / "site-packages"
    dist(site, "um", "1.0", "licenses/LICENSE.md")
    dist(site, "dois", "2.0", "COPYING")
    dist(site, "ctranslate2", "4.9.4")  # its package has none: ours is used
    (py / "LICENSE.txt").write_text("PSF")
    REAL["licencas"](py, tmp_path / "licencas")
    got = files(tmp_path / "licencas")
    assert "supertonic.txt" in got  # its code is in voice_synth.py
    assert {"python/LICENSE.txt", "um-1.0/LICENSE.md", "dois-2.0/COPYING", "ctranslate2-4.9.4/ctranslate2.txt",
            "modelo-de-voz.txt"} <= got
    dist(site, "tres", "3.0")
    with pytest.raises(RuntimeError, match="tres"):
        REAL["licencas"](py, tmp_path / "outra")


ECHO = r"""using System; using System.IO; using System.Text;
class E { static int Main(string[] a) {
  File.WriteAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "args.txt"), string.Join("\n", a), new UTF8Encoding(false));
  return 7; } }"""


@pytest.fixture
def installed(tmp_path):
    root = tmp_path / "João da Silva" / "app"
    (root / "python").mkdir(parents=True)
    (root / "desktop").mkdir()
    exe = root / "AgentsDashboard.exe"
    REAL["iniciador"](ROOT / "desktop", "2.1.0", exe)
    (tmp_path / "e.cs").write_text(ECHO)
    subprocess.run([str(k.CSC), "/nologo", "/target:winexe", f"/out:{root / 'python' / 'pythonw.exe'}", str(tmp_path / "e.cs")],
                   check=True, capture_output=True)
    (root / "desktop" / "programa.py").touch()
    return exe


def test_launcher_starts_the_included_python(installed):
    args = ["--sair", "agentsdashboard:#/tarefas/ação", 'com "aspas" e fim\\', ""]
    assert subprocess.run([str(installed), *args], timeout=20).returncode == 7  # waits for --sair
    got = (installed.parent / "python" / "args.txt").read_text("utf-8").split("\n")
    assert got == ["-I", str(installed.parent / "desktop" / "programa.py"), *args]


def test_launcher_does_not_wait_because_of_a_link(installed):
    # 7 is what the fake Python answers: only seen by a launcher that waited for it
    assert subprocess.run([str(installed), "agentsdashboard:x", "--sair"], timeout=20).returncode == 0


def test_launcher_without_its_files_says_so(installed):
    os.remove(installed.parent / "desktop" / "programa.py")
    # the installer calls these two and does the talking: a box here would wait forever for a click
    for option in ("--sem-janela", "--sair", "--apagar-dados"):
        assert subprocess.run([str(installed), option], timeout=20).returncode == 2


def half_updated(root):
    """What a power cut in the middle of an update leaves: the old version in anterior/, half of the new one."""
    old = root / "anterior"
    old.mkdir()
    for name in ("python", "desktop"):
        os.rename(root / name, old / name)
    (old / "AgentsDashboard.exe").write_bytes(b"MZ antigo")
    (old / "desktop" / "programa.py").write_text("antigo")
    (root / "desktop").mkdir()
    (root / "desktop" / "programa.py").write_text("novo")
    return old


def test_launcher_brings_back_the_version_an_interrupted_update_put_aside(installed):
    root = installed.parent
    old = half_updated(root)
    assert subprocess.run([str(installed), "--sem-janela"], timeout=20).returncode == 0
    assert (root / "desktop" / "programa.py").read_text() == "antigo" and (root / "python" / "pythonw.exe").is_file()
    assert not old.exists() and installed.is_file()


def test_launcher_leaves_an_update_in_progress_alone(installed):
    import ctypes
    old = half_updated(installed.parent)
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    held = ctypes.c_void_p(kernel32.CreateMutexW(None, False, "AgentsDashboardSetup"))  # SetupMutex of programa.iss
    try:
        assert subprocess.run([str(installed), "--sem-janela"], timeout=20).returncode == 2
        assert (old / "python").is_dir() and (installed.parent / "desktop" / "programa.py").read_text() == "novo"
    finally:
        kernel32.CloseHandle(held)


def test_launcher_and_installer_agree_on_the_names():
    iss = (ROOT / "installer" / "programa.iss").read_text("utf-8-sig")
    launcher = (ROOT / "desktop" / "iniciador.cs").read_text("utf-8")
    assert "SetupMutex=AgentsDashboardSetup" in iss and '"AgentsDashboardSetup"' in launcher
    assert "\\anterior" in iss and '"anterior"' in launcher


def test_installer_puts_aside_everything_that_is_replaced(tmp_path, panel, mail):
    """A folder of the program missing from the list would mix the old version with the new one."""
    iss = (ROOT / "installer" / "programa.iss").read_text("utf-8-sig")
    listed = set(re.search(r"PARTES = '([^']+)'", iss).group(1).split("|"))
    top = {p.name for p in k.montar(tmp_path / "saida", panel, mail).iterdir()}
    assert top | {"licencas", "PROVA", "models"} == listed  # models/ came with the versions until 2.5


def test_an_update_keeps_the_voice_that_came_with_the_old_version():
    """Until 2.5 the model was inside the program. It is moved, not thrown away: nobody downloads it again."""
    iss = (ROOT / "installer" / "programa.iss").read_text("utf-8-sig")
    step = iss[iss.index("procedure CurStepChanged"):iss.index("procedure DeinitializeSetup")]
    assert step.index("models\\voz-small") < step.index("lixo")
    assert "\\voz-leve" in step and "{#Id}\\voz-leve" in iss[iss.index("[UninstallDelete]"):iss.index("[Code]")]


def test_launcher_has_the_version(installed):
    out = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-Item -LiteralPath $env:ALVO).VersionInfo | % { $_.ProductName + '|' + $_.FileVersion }"],
                         env={**os.environ, "ALVO": str(installed)}, capture_output=True, text=True, timeout=30).stdout
    assert out.strip() == "Agents Dashboard|2.1.0.0"


def test_every_way_of_opening_the_proof_uses_its_own_port():
    """Without it the proof's icon would open the real program."""
    iss = (ROOT / "installer" / "programa.iss").read_text("utf-8-sig")
    ways = [line for line in iss.splitlines() if "{app}\\{#Exe}" in line and re.match(r"(Name|Root|Filename): ", line) and "DefaultIcon" not in line]
    assert len(ways) == 5
    for line in ways:
        assert "{#Porta}" in line, line
