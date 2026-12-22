"""Who is using the dashboard's port: nothing is ever closed on a guess."""
import socket
import subprocess
import sys
import textwrap

import pytest

import porta
from conftest import ROOT, wait_for

SERVER = textwrap.dedent("""
    import socket, sys, time
    s = socket.socket(); s.bind(("127.0.0.1", int(sys.argv[1]))); s.listen(); time.sleep(60)
""")


@pytest.fixture
def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def run(port, tmp_path):
    procs = []

    def go(relative, beside=(), cwd=None, arg=None):
        script = tmp_path / "João Silva" / relative
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text(SERVER)
        for name in beside:
            (script.parent / name).touch()
        procs.append(subprocess.Popen([sys.executable, arg or str(script), str(port)], cwd=cwd and script.parents[cwd - 1]))
        assert wait_for(lambda: porta.dono(port).tipo != "livre")
        return porta.dono(port)
    yield go
    for p in procs:
        for child in porta.psutil.Process(p.pid).children(recursive=True):
            child.kill()
        p.kill()


def test_free(port):
    assert porta.dono(port) == ("livre", None)


def test_another_program(run):
    assert run("servidor.py").tipo == "outro"


def test_browser_mode(run):
    who = run("backend/main.py", beside=["agent_manager.py"])
    assert who.tipo == "navegador" and porta.psutil.pid_exists(who.pid)


def test_browser_mode_started_with_a_relative_path(run):
    assert run("backend/main.py", beside=["agent_manager.py"], cwd=2, arg="backend/main.py").tipo == "navegador"


def test_same_name_but_not_ours(run):
    assert run("backend/main.py").tipo == "outro"


def test_the_program(run):
    assert run("desktop/programa.py", beside=["bandeja.py"]).tipo == "programa"


def test_command_line(port):
    out = subprocess.run([sys.executable, str(ROOT / "desktop" / "porta.py"), str(port)], capture_output=True, text=True)
    assert (out.stdout.strip(), out.returncode) == ("livre", 0)
