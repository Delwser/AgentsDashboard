"""The server when it runs inside the installed program (and that it stays out of the way otherwise)."""
import json
import sys

import pytest
from fastapi.testclient import TestClient

import agent_manager as am
import main
import paths
import program
import reminders
from conftest import wait_for
from version import VERSION

c = TestClient(main.app, base_url="http://localhost")
ROUTES = [("post", "/api/app/show", {"route": ""}), ("post", "/api/app/quit", {"agents": "keep"}),
          ("put", "/api/app/settings", {"check_updates": False})]


@pytest.fixture
def window(monkeypatch):
    monkeypatch.setattr(paths, "PROGRAM", True)
    calls = []
    program.attach(show=lambda route: calls.append(("show", route)), quit=lambda: calls.append(("quit",)))
    yield calls
    program.attach(None, None)


@pytest.fixture
def two_running(tmp_path):
    folder = tmp_path / "ag"
    folder.mkdir()
    (folder / "run.py").write_text("import time; time.sleep(60)")
    for i in ("a1", "a2"):
        am.create_agent(i, i, str(folder), "run.py")
        am.start_agent(i)
    yield
    for i in ("a1", "a2"):
        if am.get_agent(i)["pid"]:
            am.stop_agent(i)


def running():
    return [a["id"] for a in am.list_agents() if a["pid"]]


def test_app_routes_are_404_in_browser_mode():
    for method, url, body in ROUTES:
        assert getattr(c, method)(url, json=body).status_code == 404
    assert c.get("/api/app").json() | {"settings": None} == {
        "app": "agents-dashboard", "version": VERSION, "program": False, "settings": None, "update": None}


def test_other_site_cannot_use_them(window):
    for method, url, body in ROUTES:
        assert getattr(c, method)(url, json=body, headers={"Origin": "https://evil.example"}).status_code == 403
    assert window == []


def test_show_passes_the_route(window):
    for route in ("", "#/tarefas/ab12", "#/agent/x_1-2"):
        assert c.post("/api/app/show", json={"route": route}).status_code == 204
    assert window == [("show", ""), ("show", "#/tarefas/ab12"), ("show", "#/agent/x_1-2")]


@pytest.mark.parametrize("route", ["http://x", "#/<script>", "#/a b", "#/" + "a" * 200, "javascript:alert(1)", "#/a\n"])
def test_show_refuses_anything_that_is_not_a_page_of_ours(window, route):
    assert c.post("/api/app/show", json={"route": route}).status_code == 422 and window == []


def test_what_is_asked_while_opening_happens_when_ready():
    calls = []
    program._reset()
    program.show("#/tarefas")
    program.request_quit("keep")
    program.attach(show=lambda r: calls.append(r), quit=lambda: calls.append("quit"))
    assert calls == ["#/tarefas", "quit"]
    program.attach(None, None)


def test_closing_program_says_it_cannot_show(window):
    program.attach(None, None)
    assert c.post("/api/app/show", json={"route": ""}).status_code == 409
    assert window == []


def test_quit_stop_stops_every_agent(window, two_running):
    assert c.post("/api/app/quit", json={"agents": "stop"}).status_code == 204
    assert running() == [] and window == [("quit",)]


def test_quit_keep_leaves_agents_running(window, two_running):
    c.post("/api/app/quit", json={"agents": "keep"})
    assert sorted(running()) == ["a1", "a2"] and window == [("quit",)]


def test_quit_bundled_stops_only_agents_using_the_included_python(window, two_running, monkeypatch):
    # a1 runs directly on it; a2 on an environment whose real interpreter is somewhere else
    pid = {a["id"]: a["pid"] for a in am.list_agents()}
    monkeypatch.setattr(program, "_uses_included_python", lambda p: p == pid["a1"])
    c.post("/api/app/quit", json={"agents": "bundled"})
    assert running() == ["a2"]


def test_an_environment_made_from_the_included_python_counts(two_running, monkeypatch, tmp_path):
    from pathlib import Path
    pid = am.get_agent("a1")["pid"]
    monkeypatch.setattr(paths, "ROOT", Path(sys.base_prefix))  # what the venv launcher really runs
    assert wait_for(lambda: program._uses_included_python(pid))
    monkeypatch.setattr(paths, "ROOT", tmp_path)
    assert not program._uses_included_python(pid)


def test_settings(window):
    assert c.put("/api/app/settings", json={"check_updates": False}).json()["check_updates"] is False
    assert c.get("/api/app").json()["settings"]["check_updates"] is False
    assert program.settings()["tray_notice_shown"] is False
    with pytest.raises(KeyError):
        program.update_settings(nada=1)


@pytest.mark.parametrize("content", ["", "{", "[]", '{"check_updates": "x", "window": 3}'])
def test_broken_settings_file_falls_back_to_defaults(content):
    program.SETTINGS_FILE.write_text(content, "utf-8")
    assert program.settings() == program.DEFAULTS
    program.update_settings(tray_notice_shown=True)
    assert json.loads(program.SETTINGS_FILE.read_text("utf-8"))["tray_notice_shown"] is True


def test_voice_changes_reach_the_program():
    seen = []
    program.on_voice(seen.append)
    program.voice_changed({"state": "idle"})
    program.on_voice(None)
    program.voice_changed({"state": "off"})
    assert seen == [{"state": "idle"}]


def test_reminder_link(monkeypatch):
    assert reminders.link("ab") == "http://localhost:51555/#/tarefas/ab"
    monkeypatch.setattr(paths, "PROGRAM", True)
    assert (reminders.link("ab"), reminders.link()) == ("agentsdashboard:#/tarefas/ab", "agentsdashboard:#/tarefas")
