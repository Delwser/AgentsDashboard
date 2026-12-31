"""The "Instalar bibliotecas" button. Everything here runs without internet."""
import os
import subprocess
import threading
import zipfile

import pytest
from fastapi.testclient import TestClient

import agent_libs as libs
import agent_manager as am
import main
import paths
from conftest import wait_for

c = TestClient(main.app, base_url="http://localhost")
WHEEL = "meupacote-1.0-py3-none-any.whl"


@pytest.fixture(autouse=True)
def nothing_left_running():
    yield
    libs.stop_all()
    libs._jobs.clear()


@pytest.fixture
def folder(tmp_path):
    """An agent that needs a library, in a folder with a space and an accent, with a file that
    has the name of a standard module (which must not get in pip's way)."""
    f = tmp_path / "João Silva" / "meu agente"
    f.mkdir(parents=True)
    (f / "run.py").write_text("import meupacote; print(meupacote.OI)")
    (f / "logging.py").write_text("raise SystemExit('o pip pegou o arquivo do agente')")
    with zipfile.ZipFile(f / WHEEL, "w") as z:
        z.writestr("meupacote.py", "OI = 'olá'")
        z.writestr("meupacote-1.0.dist-info/METADATA", "Metadata-Version: 2.1\nName: meupacote\nVersion: 1.0\n")
        z.writestr("meupacote-1.0.dist-info/WHEEL", "Wheel-Version: 1.0\nGenerator: x\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
        z.writestr("meupacote-1.0.dist-info/RECORD", "")
    (f / "requirements.txt").write_text(f"./{WHEEL}\n")
    return f


def env(folder, name=".venv", home=None):
    d = folder / name
    (d / "Scripts").mkdir(parents=True)
    (d / "Scripts" / "python.exe").touch()
    (d / "pyvenv.cfg").write_text(f"home = {home or folder}\n", "utf-8")
    return d


GONE = r"C:\nao\existe\Python"


def state(folder):
    return libs.state(str(folder))["state"]


def finish(folder):
    assert wait_for(lambda: state(folder) != "running", 60)
    return libs.state(str(folder))


def test_states(folder):
    assert state(folder) == "needed"
    good = env(folder, "venv")
    assert state(folder) == "none"
    (good / "pyvenv.cfg").write_text(f"home = {GONE}\n")
    assert state(folder) == "needed"  # broken, but .venv is free: goes beside it
    env(folder, home=GONE)
    assert state(folder) == "rebuild"
    (folder / "requirements.txt").unlink()
    assert state(folder) == "none"


def test_folder_that_is_not_an_environment_is_never_touched(folder):
    (folder / ".venv").mkdir()
    (folder / ".venv" / "importante.txt").write_text("meu")
    assert state(folder) == "blocked"
    for rebuild in (False, True):
        assert c.post("/api/libs", json={"folder": str(folder), "rebuild": rebuild}).status_code == 409
    assert (folder / ".venv" / "importante.txt").read_text() == "meu"


def test_a_link_to_another_folder_is_never_touched(folder, tmp_path):
    other = env(tmp_path / "outro", home=GONE)
    subprocess.run(["cmd", "/c", "mklink", "/J", str(folder / ".venv"), str(other)], check=True, capture_output=True)
    assert state(folder) == "blocked"
    with pytest.raises(am.Conflict):
        libs.install(str(folder), rebuild=True)
    assert (other / "pyvenv.cfg").is_file()


def test_install_makes_the_agent_work(folder):
    am.create_agent("a1", "A", str(folder), "run.py")
    am.start_agent("a1")
    assert wait_for(lambda: am.get_agent("a1")["exit_code"] is not None)
    assert "ModuleNotFoundError" in "\n".join(am.get_logs("a1")["lines"])

    assert c.post("/api/libs", json={"folder": str(folder)}).json()["state"] == "running"
    job = libs._jobs[libs._key(str(folder))]
    c.post("/api/libs", json={"folder": str(folder)})  # second click
    assert libs._jobs[libs._key(str(folder))] is job
    assert not am.get_agent("a1")["own_env"]           # not used before it is complete
    done = finish(folder)
    assert done["state"] == "none", done["output"]
    assert "Successfully installed meupacote" in done["output"]
    assert not (folder / ".venv" / libs.MARK).exists()

    am.start_agent("a1")
    assert wait_for(lambda: "olá" in "\n".join(am.get_logs("a1")["lines"]))
    assert am.get_agent("a1")["own_env"]
    assert c.post("/api/libs", json={"folder": str(folder)}).status_code == 409  # already works


def test_failed_install_leaves_no_environment(folder):
    (folder / "requirements.txt").write_text("--no-index\npacote-que-nao-existe\n")
    libs.install(str(folder))
    failed = finish(folder)
    assert failed["state"] == "error" and "pacote-que-nao-existe" in failed["output"]
    assert not (folder / ".venv").exists()
    # the output comes in pieces, from where the page stopped reading
    assert libs.state(str(folder), failed["offset"])["output"] == ""
    assert libs.state(str(folder), 5)["output"] == failed["output"][5:]
    (folder / "requirements.txt").write_text("")
    libs.install(str(folder))
    assert finish(folder)["state"] == "none"


def test_interrupted_install_is_not_used(folder):
    (env(folder) / libs.MARK).touch()
    assert am.find_agent_python(str(folder), fresh=True) == paths.PYTHON
    assert am.broken_venv(str(folder)) is None
    assert state(folder) == "needed"


def test_closing_the_dashboard_stops_and_cleans_up(folder):
    libs.install(str(folder))
    assert wait_for(lambda: (folder / ".venv" / "pyvenv.cfg").exists())
    libs.stop_all()
    assert not (folder / ".venv").exists() and state(folder) == "needed"


def test_rebuild_needs_permission(folder):
    venv = env(folder, home=GONE)
    assert c.post("/api/libs", json={"folder": str(folder)}).status_code == 409
    assert (venv / "pyvenv.cfg").is_file() and state(folder) == "rebuild"
    os.chmod(venv / "pyvenv.cfg", 0o400)  # read-only files inside must not hold it
    (folder / "requirements.txt").write_text("")
    assert c.post("/api/libs", json={"folder": str(folder), "rebuild": True}).status_code == 200
    assert finish(folder)["state"] == "none"
    assert GONE not in (venv / "pyvenv.cfg").read_text("utf-8")


def test_nothing_is_installed_on_create_or_start(folder):
    am.create_agent("a1", "A", str(folder), "run.py")
    am.start_agent("a1")
    assert libs._jobs == {} and not (folder / ".venv").exists()


def test_bad_folder():
    for f in ("", r"C:\nao\existe", "relativa"):
        assert c.get("/api/libs", params={"folder": f}).json()["state"] == "none"
        assert c.post("/api/libs", json={"folder": f}).status_code == 400


def test_cleaning_waits_for_a_file_windows_is_still_holding(folder):
    import threading
    venv = env(folder)
    held = open(venv / "Scripts" / "python.exe")  # like a process that was just closed
    threading.Timer(0.7, held.close).start()
    libs._remove(venv)
    assert not venv.exists()


def test_step_and_time_are_told_while_installing(folder, monkeypatch):
    gate = threading.Event()
    monkeypatch.setattr(libs._Job, "_run", lambda self, cmd, cwd: gate.wait(10))
    now = [10.0]
    monkeypatch.setattr(libs, "_clock", lambda: now[0])
    libs.install(str(folder))
    now[0] += 42
    assert wait_for(lambda: libs.state(str(folder)).get("step") == "Criando o ambiente")
    assert libs.state(str(folder))["elapsed"] == 42
    gate.set()
    finish(folder)
