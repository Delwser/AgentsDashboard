import json
import pytest
import shutil

import agent_manager as am
from conftest import wait_for


def _argv(folder):
    path = folder / "argv.txt"
    return json.loads(path.read_text()) if path.exists() else None


def test_start_with_panel_defaults_false_and_is_editable(argv_agent):
    a = am.create_agent("a1", "A", str(argv_agent), "run.py")
    assert a["start_with_panel"] is False
    b = am.update_agent("a1", start_with_panel=True)
    assert b["start_with_panel"] is True
    assert am.get_agent("a1")["start_with_panel"] is True


def test_create_with_start_with_panel(argv_agent):
    a = am.create_agent("a1", "A", str(argv_agent), "run.py", start_with_panel=True)
    assert a["start_with_panel"] is True


def test_extra_args_used_once_not_saved(argv_agent):
    am.create_agent("a1", "A", str(argv_agent), "run.py", args="--base")
    am.start_agent("a1", extra_args="--forcar")
    assert wait_for(lambda: _argv(argv_agent) is not None)
    assert _argv(argv_agent) == ["--base", "--forcar"]
    assert am.get_agent("a1")["args"] == "--base"


def test_extra_args_without_base_args(argv_agent):
    am.create_agent("a1", "A", str(argv_agent), "run.py")
    am.start_agent("a1", extra_args="--reavaliar sem-nota")
    assert wait_for(lambda: _argv(argv_agent) is not None)
    assert _argv(argv_agent) == ["--reavaliar", "sem-nota"]


def test_autostart_starts_only_flagged_and_stopped(argv_agent, tmp_path):
    other = tmp_path / "other"
    shutil.copytree(argv_agent, other)
    am.create_agent("yes", "Yes", str(argv_agent), "run.py", start_with_panel=True)
    am.create_agent("no", "No", str(other), "run.py")
    started = am.autostart_agents()
    assert started == ["yes"]
    assert wait_for(lambda: _argv(argv_agent) is not None)
    assert _argv(other) is None


def test_autostart_failure_in_one_does_not_stop_others(argv_agent, tmp_path):
    broken = tmp_path / "broken"
    shutil.copytree(argv_agent, broken)
    am.create_agent("bad", "Bad", str(broken), "run.py", start_with_panel=True)
    am.create_agent("good", "Good", str(argv_agent), "run.py", start_with_panel=True)
    shutil.rmtree(broken)
    started = am.autostart_agents()
    assert started == ["good"]
    log = am.log_path("bad").read_text(encoding="utf-8")
    assert "início automático" in log


# ─── Início avançado ──────────────────────────────────────────────────────────

def test_advanced_start_defaults_and_is_editable(argv_agent):
    a = am.create_agent("a1", "A", str(argv_agent), "run.py")
    assert a["advanced_args"] == "" and a["default_start"] == "normal"
    b = am.update_agent("a1", advanced_args="--resumo", default_start="avancado")
    assert b["advanced_args"] == "--resumo" and b["default_start"] == "avancado"
    assert am.get_agent("a1")["default_start"] == "avancado"


def test_advanced_start_uses_its_own_args_instead_of_the_normal_ones(argv_agent):
    am.create_agent("a1", "A", str(argv_agent), "run.py", args="--base", advanced_args="--resumo --x 1")
    am.start_agent("a1", mode="avancado")
    assert wait_for(lambda: _argv(argv_agent) is not None)
    assert _argv(argv_agent) == ["--resumo", "--x", "1"]


def test_advanced_start_without_args_is_refused(argv_agent):
    am.create_agent("a1", "A", str(argv_agent), "run.py")
    with pytest.raises(am.Invalid):
        am.start_agent("a1", mode="avancado")
    assert _argv(argv_agent) is None


def test_advanced_default_needs_advanced_args(argv_agent):
    am.create_agent("a1", "A", str(argv_agent), "run.py")
    with pytest.raises(am.Invalid):
        am.update_agent("a1", default_start="avancado")
    am.update_agent("a1", advanced_args="--resumo", default_start="avancado")
    with pytest.raises(am.Invalid):
        am.update_agent("a1", advanced_args="")


def test_autostart_uses_the_default_start(argv_agent):
    am.create_agent("a1", "A", str(argv_agent), "run.py", args="--base", advanced_args="--resumo",
                    default_start="avancado", start_with_panel=True)
    assert am.autostart_agents() == ["a1"]
    assert wait_for(lambda: _argv(argv_agent) is not None)
    assert _argv(argv_agent) == ["--resumo"]


def _finished(agent_id):
    return wait_for(lambda: am.get_agent(agent_id)["status"] != "running")


def test_restart_and_auto_restart_repeat_the_last_mode(argv_agent):
    am.create_agent("a1", "A", str(argv_agent), "run.py", args="--base", advanced_args="--resumo")
    am.start_agent("a1", mode="avancado")
    assert wait_for(lambda: _argv(argv_agent) is not None) and _finished("a1")
    (argv_agent / "argv.txt").unlink()
    am.restart_agent("a1")
    assert wait_for(lambda: _argv(argv_agent) is not None) and _finished("a1")
    assert _argv(argv_agent) == ["--resumo"]

    (argv_agent / "argv.txt").unlink()
    agents = am._load()
    agents["a1"]["status"] = "crashed"
    am._save(agents)
    am._auto_restart("a1")
    assert wait_for(lambda: _argv(argv_agent) is not None)
    assert _argv(argv_agent) == ["--resumo"]


def test_normal_start_still_uses_normal_args(argv_agent):
    am.create_agent("a1", "A", str(argv_agent), "run.py", args="--base", advanced_args="--resumo",
                    default_start="avancado")
    am.start_agent("a1", extra_args="--forcar")
    assert wait_for(lambda: _argv(argv_agent) is not None)
    assert _argv(argv_agent) == ["--base", "--forcar"]


def test_api_start_advanced_and_bulk_use_the_right_mode(argv_agent, tmp_path):
    from fastapi.testclient import TestClient
    import main
    client = TestClient(main.app, base_url="http://localhost")
    am.create_agent("a1", "A", str(argv_agent), "run.py", args="--base", advanced_args="--resumo")
    assert client.post("/api/agents/a1/action", json={"action": "start_advanced"}).status_code == 200
    assert wait_for(lambda: _argv(argv_agent) is not None) and _finished("a1")
    assert _argv(argv_agent) == ["--resumo"]

    (argv_agent / "argv.txt").unlink()
    assert client.patch("/api/agents/a1", json={"default_start": "avancado"}).status_code == 200
    assert client.post("/api/agents/bulk", json={"action": "start"}).json()["done"] == 1
    assert wait_for(lambda: _argv(argv_agent) is not None)
    assert _argv(argv_agent) == ["--resumo"]
    assert client.patch("/api/agents/a1", json={"default_start": "outro"}).status_code == 422


def test_agent_says_whether_it_has_its_own_environment(argv_agent, tmp_path, monkeypatch):
    import paths
    a = am.create_agent("a1", "A", str(argv_agent), "run.py")
    assert a["own_env"] is False
    monkeypatch.setattr(am, "find_agent_python", lambda folder, fresh=False: str(tmp_path / "v" / "python.exe"))
    assert am.get_agent("a1")["own_env"] is True
    monkeypatch.setattr(am, "find_agent_python", lambda folder, fresh=False: paths.PYTHON)
    assert am.get_agent("a1")["own_env"] is False
