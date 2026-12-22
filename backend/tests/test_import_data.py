"""Bringing the data of the browser mode into the installed program."""
import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import agent_manager as am
import commands
import email_bridge as eb
import email_setup
import import_data as imp
import main
import office
import paths
import program
import tasks

c = TestClient(main.app, base_url="http://localhost")


def agent(aid, folder, **f):
    return {aid: {"id": aid, "name": aid, "folder": str(folder), "script": "run.py", "pid": None, "status": "stopped", **f}}


@pytest.fixture
def data(tmp_path, monkeypatch):
    """The program's data folder, with its own e-mail agent already on the list."""
    d = tmp_path / "dados é"
    d.mkdir()
    monkeypatch.setattr(paths, "PROGRAM", True)
    monkeypatch.setattr(paths, "DATA", d)
    for name, (module, attr, _lock) in imp.TARGETS.items():
        monkeypatch.setattr(module, attr, d / name)
    monkeypatch.setattr(program, "SETTINGS_FILE", d / "programa.json")
    source = tmp_path / "programa" / "email-agent"
    (source / "emailcore").mkdir(parents=True)
    (source / "emailcore" / "view.py").touch()
    (source / "email_agent.py").touch()
    email_setup.seed(source)
    return d


@pytest.fixture
def old(tmp_path, argv_agent):
    """A browser-mode folder with everything in it."""
    root = tmp_path / "Meu Painel ç"
    b = root / "backend"
    b.mkdir(parents=True)
    (b / "main.py").touch()
    (b / "agent_manager.py").touch()
    files = {
        "agents.json": {**agent("a1", argv_agent), **agent("a2", argv_agent)},
        "tasks.json": {"tasks": {"t1": {}}, "gcal_deletes": []},
        "commands.json": {"c1": {"id": "c1", "name": "ç"}},
        "office.json": {"a1": {"skin": "#fff"}}, "voice.json": {"name": "Alan"}, "gcal.json": {"enabled": True},
        "email.json": {"agent_id": None}, "google_client.json": {"installed": {}}, "google_token.json": {"token": "x"},
    }
    for name, content in files.items():
        (b / name).write_text(json.dumps(content, ensure_ascii=False), "utf-8")
    return root


def snapshot(folder):
    return {str(p.relative_to(folder)): p.read_bytes() for p in Path(folder).rglob("*") if p.is_file()}


def own_email_agent():
    return [a for a in am.list_agents() if Path(a["folder"]).name == "email-agent"]


def test_look_counts_what_is_there(data, old):
    for folder in (old, old / "backend"):
        assert imp.look(str(folder)) == {"ok": True, "error": None, "agents": 2, "tasks": 1, "commands": 1,
                                         "has_current_data": False}


@pytest.mark.parametrize("make", [lambda t, d: t, lambda t, d: d, lambda t, d: t / "nao existe", lambda t, d: "",
                                  lambda t, d: "relativa", lambda t, d: paths.ROOT])
def test_other_folders_are_refused(data, tmp_path, make):
    r = imp.look(str(make(tmp_path, data)))
    assert r["ok"] is False and r["error"]
    assert c.post("/api/app/import", json={"folder": str(make(tmp_path, data))}).status_code == 400


def test_brings_everything_and_the_source_stays_the_same(data, old):
    before = snapshot(old)
    r = c.post("/api/app/import", json={"folder": str(old)})
    assert r.status_code == 200
    assert snapshot(old) == before
    for name in ("tasks.json", "commands.json", "office.json", "voice.json", "gcal.json", "google_client.json", "google_token.json"):
        assert (data / name).read_bytes() == before[os.path.join("backend", name)]
    assert {"a1", "a2"} < {a["id"] for a in am.list_agents()}
    assert program.settings()["import_offered"] is True


def test_what_the_source_does_not_have_is_kept(data, old):
    tasks.create(title="do programa")
    (old / "backend" / "tasks.json").unlink()
    imp.run(str(old))
    assert [t["title"] for t in tasks._load()["tasks"].values()] == ["do programa"]


@pytest.mark.parametrize("content", [b"{", b"[]", b"\xff\xfe", b""])
def test_corrupt_source_changes_nothing(data, old, content):
    (old / "backend" / "tasks.json").write_bytes(content)
    before = snapshot(data)
    assert "tasks.json" in imp.look(str(old))["error"]
    r = c.post("/api/app/import", json={"folder": str(old)})
    assert r.status_code == 400 and "tasks.json" in r.json()["detail"]
    assert snapshot(data) == before


def test_agent_records_that_are_not_agents_are_refused(data, old):
    (old / "backend" / "agents.json").write_text('{"a": 1}')
    assert "agents.json" in imp.look(str(old))["error"]


def test_failure_halfway_puts_everything_back(data, old, monkeypatch):
    tasks.create(title="minha")
    before = snapshot(data)
    real, done = os.replace, []

    def replace(src, dst):
        if Path(dst).name == "office.json":
            raise PermissionError("em uso")
        done.append(Path(dst).name)
        return real(src, dst)
    monkeypatch.setattr(imp.os, "replace", replace)
    assert c.post("/api/app/import", json={"folder": str(old)}).status_code == 409
    monkeypatch.undo()
    now = {k: v for k, v in snapshot(data).items() if not k.startswith("copia-")}
    assert now == before and "agents.json" in done


def test_current_data_is_copied_before_being_replaced(data, old):
    tasks.create(title="minha")
    assert imp.look(str(old))["has_current_data"] is True
    before = (data / "tasks.json").read_bytes()
    r = c.post("/api/app/import", json={"folder": str(old)}).json()
    copy = Path(r["backup"])
    assert copy.parent == data and copy.name.startswith("copia-")
    assert (copy / "tasks.json").read_bytes() == before


def test_agent_running_in_the_program_stops_it(data, old, tmp_path):
    f = tmp_path / "roda"
    f.mkdir()
    (f / "run.py").write_text("import time; time.sleep(60)")
    am.create_agent("r", "r", str(f), "run.py")
    am.start_agent("r")
    before = snapshot(data)
    try:
        r = c.post("/api/app/import", json={"folder": str(old)})
        assert r.status_code == 409 and r.json()["detail"] == "Pare os agentes antes de trazer os dados."
        assert {k: v for k, v in snapshot(data).items() if "logs" not in k} == before
    finally:
        am.stop_agent("r")


def test_email_agent_of_the_source_replaces_the_bundled_one(data, old, tmp_path):
    folder = tmp_path / "Email de antes"
    (folder / "emailcore").mkdir(parents=True)
    (folder / "emailcore" / "view.py").touch()
    b = old / "backend"
    (b / "agents.json").write_text(json.dumps(agent("mail", folder, start_with_panel=False)), "utf-8")
    (b / "email.json").write_text('{"agent_id": "mail"}')
    imp.run(str(old))
    assert [a["id"] for a in am.list_agents()] == ["mail"]
    assert eb.get_config() == {"agent_id": "mail"}
    # it is the person's agent, with accounts already: a new account must not change how it starts
    assert program.settings()["email_autostart_pending"] is False


@pytest.mark.parametrize("link", ['{"agent_id": null}', '{"agent_id": "sumiu"}', '{"agent_id": "a1"}'])
def test_without_a_working_email_agent_the_bundled_one_stays(data, old, link):
    (old / "backend" / "email.json").write_text(link)
    mine, = own_email_agent()
    imp.run(str(old))
    assert [a["id"] for a in own_email_agent()] == [mine["id"]]
    assert eb.get_config() == {"agent_id": mine["id"]}
    assert program.settings()["email_autostart_pending"] is True


def test_bundled_agent_removed_by_the_person_does_not_come_back(data, old):
    am.delete_agent(own_email_agent()[0]["id"])
    imp.run(str(old))
    assert own_email_agent() == []


def test_importing_twice_works(data, old):
    imp.run(str(old))
    imp.run(str(old))
    assert len(am.list_agents()) == 3


def test_browser_mode_does_not_have_it(old):
    for url in ("/api/app/import/look", "/api/app/import"):
        assert c.post(url, json={"folder": str(old)}).status_code == 404
