import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import agent_manager as am  # noqa: E402


REAL_AGENTS_FILE = am.AGENTS_FILE
REAL_LOGS_DIR = am.LOGS_DIR


def _real_files() -> dict:
    files = [REAL_AGENTS_FILE] + (sorted(REAL_LOGS_DIR.iterdir()) if REAL_LOGS_DIR.exists() else [])
    return {str(f): (f.stat().st_mtime_ns, f.stat().st_size) for f in files if f.exists()}


@pytest.fixture(scope="session", autouse=True)
def real_files_untouched():
    """The test run must never write to the user's real agents.json or logs folder."""
    before = _real_files()
    yield
    after = _real_files()
    assert after == before, f"testes mexeram nos arquivos reais: {set(after.items()) ^ set(before.items())}"


@pytest.fixture(autouse=True)
def isolated_manager(tmp_path, monkeypatch):
    """Every test gets its own agents.json and logs folder."""
    monkeypatch.setattr(am, "AGENTS_FILE", tmp_path / "agents.json")
    monkeypatch.setattr(am, "LOGS_DIR", tmp_path / "logs")
    am._processes.clear()
    am._manual_stop.clear()
    yield
    for proc in list(am._processes.values()):
        try:
            proc.kill()
        except OSError:
            pass
    # Let the watcher threads finish while the paths still point at tmp_path;
    # otherwise one may write a log or agents.json into the real folders.
    for t in threading.enumerate():
        if t.name.startswith("agent-watch-"):
            t.join(timeout=10)
    am._processes.clear()


@pytest.fixture
def argv_agent(tmp_path):
    """An agent folder whose script records its argv in argv.txt and exits."""
    folder = tmp_path / "argv_agent"
    folder.mkdir()
    (folder / "run.py").write_text(textwrap.dedent("""
        import json, os, sys, pathlib
        out = pathlib.Path(__file__).with_name("argv.txt")
        out.with_suffix(".tmp").write_text(json.dumps(sys.argv[1:]))
        os.replace(out.with_suffix(".tmp"), out)  # whoever waits for it never sees it half written
    """), encoding="utf-8")
    return folder


def wait_for(predicate, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture(autouse=True)
def isolated_tasks(tmp_path, monkeypatch):
    """Every test gets its own tasks.json."""
    import tasks
    monkeypatch.setattr(tasks, "TASKS_FILE", tmp_path / "tasks.json")
    yield


@pytest.fixture(autouse=True)
def isolated_office(tmp_path, monkeypatch):
    """Every test gets its own office.json."""
    import office
    monkeypatch.setattr(office, "OFFICE_FILE", tmp_path / "office.json")
    yield


@pytest.fixture(autouse=True)
def isolated_gcal(tmp_path, monkeypatch):
    """Google sync files live in the test's folder; no real login, no thread."""
    import gcal_sync
    monkeypatch.setattr(gcal_sync, "CONFIG_FILE", tmp_path / "gcal.json")
    monkeypatch.setattr(gcal_sync, "TOKEN_FILE", tmp_path / "google_token.json")
    monkeypatch.setattr(gcal_sync, "CLIENT_FILE", tmp_path / "google_client.json")
    gcal_sync._runtime.update(connecting=False, offline=False, reauth=False)
    yield


@pytest.fixture(autouse=True)
def isolated_voice(tmp_path, monkeypatch):
    """Every test gets its own voice.json."""
    import voice_config
    import voice_natural
    monkeypatch.setattr(voice_config, "VOICE_FILE", tmp_path / "voice.json")
    import voice_models
    monkeypatch.setattr(voice_natural.PACK, "folder", tmp_path / "voz-natural")
    monkeypatch.setattr(voice_models.PRECISE, "folder", tmp_path / "voz-precisa")
    monkeypatch.setattr(voice_models.GPU, "folder", tmp_path / "voz-placa")
    monkeypatch.setattr(voice_models, "card", lambda: None)
    yield


@pytest.fixture(autouse=True)
def isolated_program(tmp_path, monkeypatch):
    """Every test gets its own programa.json."""
    import program
    monkeypatch.setattr(program, "SETTINGS_FILE", tmp_path / "programa.json")
    yield


@pytest.fixture(autouse=True)
def isolated_chat(tmp_path, monkeypatch):
    """Every test gets its own conversa.json, and no AI tool of this PC is ever opened."""
    import chat_claude
    import chat_config
    import chat_provider
    import chat_tools
    monkeypatch.setattr(chat_config, "CONFIG_FILE", tmp_path / "conversa.json")
    monkeypatch.setattr(chat_provider, "FOLDER", tmp_path / "conversa")
    monkeypatch.setattr(chat_provider, "EMPTY", tmp_path / "conversa" / "vazia")
    monkeypatch.setattr(chat_claude, "find", lambda: None)
    chat_tools.forget()
    yield
