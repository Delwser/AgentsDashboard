"""Opening the program: one window, the right port, and a trace when something goes wrong."""
import json
import os
import shutil
import socket
import subprocess
import sys
import urllib.error
import urllib.request

import pytest

import porta
import programa
from conftest import ROOT, wait_for
from porta import Dono


# ── the port ──

class Desk:
    """Records what the person would see; `yes` is what they answer."""
    def __init__(self, *owners, yes=False):
        self.owners, self.yes, self.said, self.asked, self.closed, self.shown = list(owners), yes, [], [], [], []

    def dono(self, _port):
        return self.owners.pop(0) if len(self.owners) > 1 else self.owners[0]

    def prepare(self):
        return programa.preparar_porta(
            51555, dono=self.dono, perguntar=lambda t: self.asked.append(t) or self.yes, avisar=self.said.append,
            encerrar=self.closed.append, mostrar=lambda: self.shown.append(1))


def test_free_port_opens():
    d = Desk(Dono("livre", None))
    assert d.prepare() is None and not (d.said or d.asked or d.closed)


def test_already_open_shows_the_window_and_leaves():
    d = Desk(Dono("programa", 5))
    assert d.prepare() == 0 and d.shown and not d.closed


def test_browser_mode_is_closed_only_with_a_yes():
    d = Desk(Dono("navegador", 7), yes=False)
    assert d.prepare() == 0 and d.asked and d.closed == []
    d = Desk(Dono("navegador", 7), Dono("navegador", 7), Dono("livre", None), yes=True)
    assert d.prepare() is None and d.closed == [7]


def test_the_owner_changed_while_the_question_was_open():
    d = Desk(Dono("navegador", 7), Dono("outro", 9), yes=True)
    assert d.prepare() == 1 and d.closed == [] and d.said


def test_another_program_is_never_closed():
    d = Desk(Dono("outro", 9), yes=True)
    assert d.prepare() == 1 and d.said and not (d.asked or d.closed)


# ── arguments ──

@pytest.mark.parametrize("arg,route", [
    ("agentsdashboard:#/tarefas/ab12", "#/tarefas/ab12"), ("agentsdashboard:/#/tarefas", "#/tarefas"),
    ("agentsdashboard:#/<script>", ""), ("agentsdashboard:http://x", ""), ("agentsdashboard:", ""),
])
def test_link_from_a_reminder(arg, route):
    assert programa.opcoes([arg]).rota == route


def test_options():
    o = programa.opcoes(["--relogio"])
    assert (o.relogio, o.sair, o.apagar_dados, o.rota) == (True, False, False, "")


# ── the window ──

SCREENS = [(0, 0, 1920, 1080), (1920, 0, 1280, 1024)]


@pytest.mark.parametrize("saved,ok", [
    ([100, 100, 1280, 800], True), ([2000, 50, 1100, 700], True), ([-32000, -32000, 160, 28], False),
    ([5000, 100, 1280, 800], False), ([100, 1070, 1280, 800], False), ([1, 2, 3], False), (None, False),
    ([100, 100, "x", 800], False),
])
def test_position_is_restored_only_where_it_can_be_seen(saved, ok):
    assert programa.cabe(saved, SCREENS) is ok


def test_x_hides_but_never_holds_the_shutdown_of_windows():
    calls = []
    deps = dict(esconder=lambda: calls.append("hide"), desligando=lambda: False)
    assert programa.ao_fechar(saindo=False, **deps) is False and calls == ["hide"]
    assert programa.ao_fechar(saindo=True, **deps) is True
    assert programa.ao_fechar(saindo=False, esconder=deps["esconder"], desligando=lambda: True) is True
    assert calls == ["hide"]


@pytest.mark.parametrize("before,after", [
    ([], ["--apagar-dados", "--porta", "51555"]), ([], ["--apagar"]), ([], ["--sair"]), (["--sem-janela"], ["--apagar-dados"])])
@pytest.mark.parametrize("scheme", ["agentsdashboard:", "AgentsDashboard:"])
def test_a_link_never_brings_other_options(before, after, scheme):
    """Any page can open our links, and a badly quoted one would arrive here as several arguments."""
    o = programa.opcoes([*before, scheme + "x", *after])
    assert not o.apagar_dados and not o.sair and o.porta == porta.PORT and o.sem_janela == bool(before)
    assert programa.opcoes([scheme + "#/tarefas/ab", *after]).rota == "#/tarefas/ab"


def test_options_must_be_written_in_full():
    with pytest.raises(SystemExit):
        programa.opcoes(["--apagar"])


def test_sair_stops_agents_left_running_after_the_program_was_closed(monkeypatch):
    import program
    asked = []
    monkeypatch.setattr(program, "request_quit", asked.append)
    assert programa.sair(51997) == 0
    assert asked == ["bundled"]


def test_window_position_that_cannot_be_saved_does_not_hold_the_exit(monkeypatch):
    def full(**_):
        raise PermissionError("em uso")
    j = object.__new__(programa.Janela)
    j._program = type("P", (), {"update_settings": staticmethod(full), "settings": staticmethod(lambda: {"tray_notice_shown": False})})
    gone = []
    j._w = type("W", (), {"destroy": lambda s: gone.append("destroy"), "hide": lambda s: gone.append("hide")})()
    j._icone = type("I", (), {"avisar": lambda s, t: gone.append("aviso")})()
    j._saindo = False
    monkeypatch.setattr(j, "_hwnd", lambda: 0, raising=False)
    monkeypatch.setattr(programa, "user32", type("U", (), dict(
        IsWindowVisible=lambda h: True, IsIconic=lambda h: False, IsZoomed=lambda h: False, GetWindowRect=lambda h, r: True)))
    j._esconder()
    j.encerrar()
    assert gone == ["hide", "aviso", "destroy"]


def test_leaving_before_the_window_exists_still_leaves():
    """--sair right after opening: there is no position to keep yet."""
    gone = []
    j = object.__new__(programa.Janela)
    j._w, j._saindo = type("W", (), {"native": None, "destroy": lambda s: gone.append("destroy")})(), False
    j.encerrar()
    assert gone == ["destroy"]


def test_opening_right_after_sair_waits_and_opens(monkeypatch):
    """The first program still holds the name while it closes; it no longer shows its window."""
    trava = programa.Trava(51996)
    asked = []

    def closing(*a):
        asked.append(a)
        trava.soltar()
        raise urllib.error.HTTPError("u", 409, "fechando", {}, None)
    monkeypatch.setattr(porta, "dono", lambda p: porta.Dono("programa", 0))
    monkeypatch.setattr(programa, "pedir", closing)
    assert programa.mostrar_aberto(51996, "") is None and len(asked) == 1


def test_log_that_cannot_be_opened_is_said(monkeypatch):
    said = []
    monkeypatch.setattr(programa, "avisar", said.append)
    monkeypatch.setattr(programa.paths, "PROGRAM", True)

    def fails(_):
        raise PermissionError("negado")
    monkeypatch.setattr(programa, "preparar_log", fails)
    assert programa.main([]) == 1 and "negado" in said[0]


# ── for real, without a window ──

@pytest.fixture
def installed(tmp_path):
    """A copy laid out like the installed program, in a folder with a space and an accent."""
    root = tmp_path / "João Silva" / "Agents Dashboard"
    skip = shutil.ignore_patterns("tests", "__pycache__", "*.json", "*.log")
    for name in ("backend", "desktop"):
        shutil.copytree(ROOT / name, root / name, ignore=skip)
    (root / "frontend" / "static").mkdir(parents=True)
    shutil.copy(ROOT / "frontend" / "index.html", root / "frontend")
    (root / "PROGRAMA").touch()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    data = tmp_path / "dados é"
    env = {**os.environ, "AGENTS_DASHBOARD_DATA": str(data)}
    procs = []

    def run(*args, before="", **kw):
        cmd = [sys.executable, str(root / "desktop" / "programa.py"), "--sem-janela", "--porta", str(port), *args]
        procs.append(subprocess.Popen(cmd, env=env, **kw))
        return procs[-1]
    run.port, run.data, run.root, run.env = port, data, root, env
    yield run
    who = porta.dono(port)
    if who.pid:
        porta.psutil.Process(who.pid).kill()
    for p in procs:
        p.kill()
        p.wait(5)


def get(port, path="/api/app"):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as r:
        return json.load(r)


def test_two_quick_starts_show_one_window(installed):
    first, second = installed(), installed("agentsdashboard:#/tarefas")
    done = lambda: [p for p in (first, second) if p.poll() is not None]  # noqa: E731
    assert wait_for(done, 20)
    assert [p.returncode for p in done()] == [0]
    assert porta.dono(installed.port).tipo == "programa" and get(installed.port)["program"] is True
    log = (installed.data / "programa.log").read_text("utf-8")
    assert log.count("[programa] pronto") == 1 and log.count("[programa] mostrar") == 1


def test_everything_that_changes_goes_to_the_data_folder(installed):
    installed()
    assert wait_for(lambda: porta.dono(installed.port).tipo == "programa", 20)
    body = json.dumps({"title": "x"}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{installed.port}/api/tasks", body, {"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=5).close()
    assert (installed.data / "tasks.json").is_file()
    assert not [p for p in installed.root.rglob("*.json")]


def test_sair_closes_the_running_program(installed):
    running = installed()
    assert wait_for(lambda: porta.dono(installed.port).tipo == "programa", 20)
    assert installed("--sair").wait(20) == 0
    assert porta.dono(installed.port).tipo == "livre" and running.wait(5) == 0
    assert installed("--sair").wait(20) == 0  # nothing running is fine too


def test_apagar_dados_only_in_the_program_and_only_when_closed(installed):
    installed()
    assert wait_for(lambda: porta.dono(installed.port).tipo == "programa", 20)
    assert installed("--apagar-dados").wait(20) == 1 and installed.data.is_dir()
    installed("--sair").wait(20)
    assert installed("--apagar-dados").wait(20) == 0 and not installed.data.exists()
    out = subprocess.run([sys.executable, str(ROOT / "desktop" / "programa.py"), "--apagar-dados", "--sem-janela"])
    assert out.returncode == 1 and (ROOT / "backend" / "main.py").is_file()


def test_missing_part_of_the_program_is_said(installed):
    os.remove(installed.root / "backend" / "paths.py")
    p = installed(stdout=subprocess.PIPE)
    out = p.communicate(timeout=20)[0].decode(errors="replace")
    assert p.returncode == 1 and "[programa]" in out and "paths" in out


def test_apagar_dados_takes_the_passwords_out_of_the_vault_first(tmp_path, monkeypatch):
    import email_setup
    data = tmp_path / "dados"
    data.mkdir()
    monkeypatch.setattr(programa.paths, "PROGRAM", True)
    monkeypatch.setattr(programa.paths, "DATA", data)
    monkeypatch.setattr(programa, "_sem_janela", True)
    seen = []
    monkeypatch.setattr(email_setup, "forget_passwords", lambda: seen.append(data.is_dir()))
    assert programa.apagar_dados(51999) == 0
    assert seen == [True] and not data.exists()  # the accounts file is still needed to know which ones

    def fails():
        raise RuntimeError("cofre")
    monkeypatch.setattr(email_setup, "forget_passwords", fails)
    data.mkdir()
    assert programa.apagar_dados(51999) == 0 and not data.exists()

    data.mkdir()
    seen.clear()
    monkeypatch.setattr(email_setup, "forget_passwords", lambda: seen.append(1))
    trava = programa.Trava(51999)
    try:
        assert programa.apagar_dados(51999) == 1 and not seen  # still open
    finally:
        trava.soltar()


@pytest.mark.parametrize("versions,ok", [
    ({}, False), ({"HKLM": "0.0.0.0"}, False), ({"HKLM": ""}, False), ({"HKLM": "159.0.1"}, True), ({"HKCU": "159.0.1"}, True)])
def test_missing_webview2_is_explained_instead_of_opening_a_broken_window(monkeypatch, versions, ok):
    def read(root, _path):
        if root not in versions:
            raise FileNotFoundError
        return versions[root]
    monkeypatch.setattr(programa, "_versao_webview2", read)
    said = []
    monkeypatch.setattr(programa, "avisar", said.append)
    assert programa.tem_webview2() is ok
    assert ok or "WebView2" in said[0]


@pytest.mark.parametrize("option", ["--sair", "--apagar-dados"])
def test_what_the_installer_calls_never_opens_a_box(monkeypatch, option):
    """It would wait for a click with the installer stuck behind it."""
    boxes = []
    monkeypatch.setattr(programa, "user32", type("U", (), {"MessageBoxW": lambda *a: boxes.append(a)}))
    monkeypatch.setattr(programa, "_sem_janela", False)
    monkeypatch.setattr(programa.paths, "PROGRAM", False)
    assert programa.main([option, "--porta", "51998"]) == 1  # not the installed program: refused
    assert boxes == []


def test_output_goes_to_the_log_without_a_console(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    programa.preparar_log(tmp_path / "programa.log")
    print("olá ç")
    sys.stdout.flush()
    assert "olá ç" in (tmp_path / "programa.log").read_text("utf-8")
    sys.stdout.close()


def test_failure_to_start_tells_where_the_log_is(monkeypatch):
    said = []
    monkeypatch.setattr(programa, "avisar", said.append)
    monkeypatch.setattr(programa, "abrir", lambda o: 1 / 0)
    assert programa.main([]) == 1 and str(programa.LOG) in said[0]


# ── leaving ──

@pytest.mark.parametrize("agents,on_screen,box,expected", [
    ([], True, None, ["quit"]),                      # nothing running: no question
    (["A"], True, "x", []),                          # the dashboard asks; its answer comes through the API
    (["A"], False, True, ["stop", "quit"]), (["A"], False, False, ["quit"]), (["A"], False, None, []),
])
def test_sair_asks_about_running_agents(agents, on_screen, box, expected):
    did, asked = [], []
    programa.pedir_saida(agents, na_tela=lambda names: on_screen, caixa=lambda t: asked.append(t) or box,
                         parar=lambda: did.append("stop"), encerrar=lambda: did.append("quit"))
    assert did == expected
    assert bool(asked) is (bool(agents) and not on_screen) and all("A" in t for t in asked)


def test_browser_task_notice_only_once():
    said = []
    for _ in range(2):
        programa.avisar_tarefa(existe=lambda: True, dizer=said.append)
    assert len(said) == 1 and "remover_tarefa.bat" in said[0]


def test_no_notice_without_the_task():
    import program
    said = []
    programa.avisar_tarefa(existe=lambda: False, dizer=said.append)
    assert said == [] and program.settings()["task_notice_shown"] is False
