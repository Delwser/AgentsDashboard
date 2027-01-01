"""Where things live, in the browser mode and in the installed program."""
from pathlib import Path

import pytest

import paths

BACKEND = Path(__file__).resolve().parent.parent
HOME = r"C:\Users\João Silva"
ENV = {"LOCALAPPDATA": HOME + r"\AppData\Local", "USERPROFILE": HOME}


def test_browser_mode_is_exactly_as_before(tmp_path):
    p = paths.resolve(tmp_path, ENV, r"C:\x\venv\Scripts\python.exe")
    assert (p.PROGRAM, p.DATA, p.LOGS, p.MODELS) == (
        False, tmp_path / "backend", tmp_path / "logs", tmp_path / "models")
    assert (p.PYTHON, p.DEFAULT_CWD) == (r"C:\x\venv\Scripts\python.exe", str(tmp_path.parent))


def test_program_mode(tmp_path):
    (tmp_path / "PROGRAMA").touch()
    p = paths.resolve(tmp_path, ENV, str(tmp_path / "python" / "pythonw.exe"))
    data = Path(HOME + r"\AppData\Local\AgentsDashboard")
    assert (p.PROGRAM, p.DATA, p.LOGS, p.MODELS) == (True, data, data / "logs", tmp_path / "models")
    assert (p.PYTHON, p.DEFAULT_CWD) == (str(tmp_path / "python" / "python.exe"), HOME)


def test_the_program_can_use_another_data_folder_for_tests(tmp_path):
    (tmp_path / "PROGRAMA").touch()
    p = paths.resolve(tmp_path, {**ENV, "AGENTS_DASHBOARD_DATA": str(tmp_path / "d")}, "python.exe")
    assert p.DATA == tmp_path / "d"


def test_environment_never_turns_browser_mode_into_the_program(tmp_path):
    # start.bat run from a terminal inside the program inherits its variables
    p = paths.resolve(tmp_path, {**ENV, "AGENTS_DASHBOARD_DATA": r"C:\outra"}, r"C:\x\python.exe")
    assert p.DATA == tmp_path / "backend"


def test_this_checkout_is_in_browser_mode():
    assert not paths.PROGRAM and paths.DATA == BACKEND


@pytest.mark.parametrize("path", sorted(BACKEND.glob("*.py")), ids=lambda p: p.name)
def test_no_module_decides_paths_or_python_on_its_own(path):
    if path.name != "paths.py":
        text = path.read_text("utf-8")
        assert "sys.executable" not in text
        assert "resolve().parent" not in text and "(__file__).parent" not in text


def test_every_data_file_is_in_the_data_folder():
    # in a new process, because conftest points these at the test's folder
    import json
    import subprocess
    import sys
    code = ("import json,sys; sys.path.insert(0, sys.argv[1]);"
            "import agent_manager as a, commands as c, tasks as t, office as o, voice_config as v, email_bridge as e, gcal_sync as g, chat_config as h;"
            "print(json.dumps([str(x) for x in (a.AGENTS_FILE, c.COMMANDS_FILE, t.TASKS_FILE, o.OFFICE_FILE, v.VOICE_FILE,"
            "e.CONFIG_FILE, g.CONFIG_FILE, g.TOKEN_FILE, g.CLIENT_FILE, h.CONFIG_FILE)]))")
    out = subprocess.run([sys.executable, "-c", code, str(BACKEND)], capture_output=True, text=True, check=True).stdout
    files = [Path(f) for f in json.loads(out)]
    assert [f.name for f in files] == ["agents.json", "commands.json", "tasks.json", "office.json", "voice.json",
                                       "email.json", "gcal.json", "google_token.json", "google_client.json", "conversa.json"]
    assert {f.parent for f in files} == {BACKEND}


def test_proof_installer_has_data_of_its_own(tmp_path):
    """Uninstalling the proof with "apagar os dados" must not reach the real program's data."""
    (tmp_path / "PROGRAMA").touch()
    env = {"LOCALAPPDATA": str(tmp_path / "Local")}
    assert paths.resolve(tmp_path, env, "python.exe").DATA == tmp_path / "Local" / "AgentsDashboard"
    (tmp_path / "PROVA").touch()
    assert paths.resolve(tmp_path, env, "python.exe").DATA == tmp_path / "Local" / "AgentsDashboardProva"
