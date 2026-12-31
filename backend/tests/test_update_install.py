"""Updating by itself: asking a small local server, downloading, checking and calling the installer (a fake one)."""
import hashlib
import http.server
import json
import threading
from pathlib import Path

import pytest
from conftest import wait_for
from fastapi.testclient import TestClient

import main
import paths
import program
import update_install as ui
import updates
from version import VERSION

c = TestClient(main.app, base_url="http://localhost")
SETUP = b"MZ" + b"s" * 400_000
NAME = "AgentsDashboardProva-Setup-99.0.0.exe"
IDLE = {"state": "idle", "step": "", "percent": None, "error": None}


class GitHub:
    """A release and its file. `cuts`: drop the connection after that many bytes, once for each."""
    def __init__(self):
        self.asked, self.cuts, self.body, self.status, self.ranges = [], [], SETUP, None, True
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                rng = self.headers.get("Range")
                outer.asked.append((self.path, rng))
                if outer.status:
                    return self.send_error(outer.status)
                if self.path == "/latest":
                    body, start = json.dumps(outer.release).encode(), 0
                else:
                    body, start = outer.body, int(rng.split("=")[1].rstrip("-")) if rng and outer.ranges else 0
                self.send_response(206 if start else 200)
                self.send_header("Content-Length", str(len(body) - start))
                self.end_headers()
                body = body[start:]
                if outer.cuts and self.path != "/latest":
                    body = body[:outer.cuts.pop(0)]
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.http.serve_forever, args=(0.02,), daemon=True).start()
        self.url = f"http://127.0.0.1:{self.http.server_port}/"
        self.asset = {"name": NAME, "size": len(SETUP), "digest": "sha256:" + hashlib.sha256(SETUP).hexdigest(),
                      "browser_download_url": f"{self.url}releases/download/v99.0.0/{NAME}"}
        self.release = {"tag_name": "v99.0.0", "html_url": self.url + "releases/tag/v99.0.0",
                        "assets": [{"name": "outro.zip"}, self.asset]}

    def files(self):
        return [a for a in self.asked if a[0] != "/latest"]


class Installer:
    """Stands for the running Setup: `code` is what it answers if it gives up with the program still open."""
    def __init__(self):
        self.ran, self.code, self.error, self.pending = [], None, None, None

    def __call__(self, setup, folder):
        if self.error:
            raise self.error
        self.pending = program.settings()["updating"]
        assert setup.read_bytes() == SETUP
        self.ran.append(setup)

        class P:
            def wait(p):
                if self.code is None:
                    threading.Event().wait()  # the program would be closed by now
                return self.code
        return P()


    def called(self, times=1):
        return wait_for(lambda: len(self.ran) == times)


@pytest.fixture
def github(tmp_path, monkeypatch):
    g = GitHub()
    root = tmp_path / "app"
    root.mkdir()
    (root / "PROVA").write_text(g.url)
    monkeypatch.setattr(paths, "ROOT", root)
    monkeypatch.setattr(paths, "PROGRAM", True)
    monkeypatch.setattr(ui, "FOLDER", tmp_path / "atualizacao")
    monkeypatch.setattr(ui, "_job", None)
    monkeypatch.setattr(ui, "_after", None)
    monkeypatch.setattr(ui, "WAITS", (0, 0))
    yield g
    g.http.shutdown()


@pytest.fixture
def installer(monkeypatch):
    i = Installer()
    monkeypatch.setattr(ui, "_run", i)
    return i


def ended():
    return wait_for(lambda: ui.state()["state"] != "downloading")


def left():
    return [f.name for f in ui.FOLDER.iterdir()] if ui.FOLDER.is_dir() else []


# ─── From the click to the installer ──────────────────────────────────────────

def test_downloads_checks_and_calls_the_installer(github, installer):
    assert c.get("/api/app/update").json() == IDLE
    assert c.post("/api/app/update").status_code == 200
    assert ended() and installer.called()
    st = c.get("/api/app/update").json()
    assert set(st) == {"state", "step", "percent", "error"} and st["state"] == "installing" and st["error"] is None
    assert [s.name for s in installer.ran] == [NAME]
    assert installer.pending == {"version": "99.0.0"}  # known before the program is closed


def test_checking_has_no_percentage(github, installer, monkeypatch):
    seen = []
    real = ui.hashlib.file_digest
    monkeypatch.setattr(ui.hashlib, "file_digest", lambda *a: seen.append(ui.state()) or real(*a))
    ui.start()
    assert ended() and [(s["step"], s["percent"]) for s in seen] == [("Conferindo o arquivo", None)]


def test_two_clicks_are_one_update(github, installer):
    for _ in range(3):
        c.post("/api/app/update")
    assert ended() and installer.called() and len(github.files()) == 1


def test_dropped_connection_goes_on_from_where_it_stopped(github, installer):
    github.cuts = [300_000, 50_000, 10_000, 10_000]  # more than the attempts, but it moves forward every time
    ui.start()
    assert ended() and installer.called()
    assert [r for _, r in github.files()][:3] == [None, "bytes=300000-", "bytes=350000-"]


def test_after_giving_up_the_next_click_goes_on(github, installer):
    github.cuts = [300_000, 0, 0, 0]
    ui.start()
    assert ended()
    assert ui.state()["state"] == "error" and "de onde parou" in ui.state()["error"] and not installer.ran
    ui.start()
    assert ended() and installer.called() and github.files()[-1][1] == "bytes=300000-"


def test_server_that_cannot_resume_starts_again(github, installer):
    github.cuts, github.ranges = [300_000], False
    ui.start()
    assert ended() and installer.called()


def test_file_already_downloaded_is_checked_again_and_used(github, installer):
    installer.code = 1
    ui.start()
    assert ended() and wait_for(lambda: ui.state()["state"] == "error")
    ui.start()
    assert ended() and installer.called(2) and len(github.files()) == 1


def test_leftovers_of_other_versions_are_removed(github, installer):
    ui.FOLDER.mkdir()
    (ui.FOLDER / "AgentsDashboardProva-Setup-98.0.0.exe.parte").write_bytes(b"x")
    ui.start()
    assert ended() and installer.called() and left() == [NAME]


# ─── What must never be installed ─────────────────────────────────────────────

def test_changed_file_is_refused_and_not_kept(github, installer):
    github.body = b"MZ" + b"t" * 400_000
    ui.start()
    assert ended()
    assert ui.state()["state"] == "error" and "diferente" in ui.state()["error"]
    assert not installer.ran and left() == [] and program.settings()["updating"] is None


def test_changed_file_on_disk_is_downloaded_again(github, installer):
    ui.FOLDER.mkdir()
    (ui.FOLDER / NAME).write_bytes(b"MZ" + b"t" * 400_000)
    ui.start()
    assert ended() and installer.called() and len(github.files()) == 1  # Installer checks the bytes


def test_page_of_a_filter_instead_of_the_file(github, installer):
    github.body = b"<html>bloqueado</html>"
    ui.start()
    assert ended() and "bloqueou" in ui.state()["error"] and not installer.ran


@pytest.mark.parametrize("change", [
    {"browser_download_url": "https://evil.example/" + NAME}, {"browser_download_url": "http://127.0.0.1:1/x/" + NAME},
    {"digest": None}, {"digest": "md5:abc"}, {"digest": "sha256:" + "g" * 64}, {"size": 0}, {"size": "9"}, {"size": True},
    {"name": "AgentsDashboardProva-Setup-98.0.0.exe"}])
def test_only_the_file_of_our_own_release(github, installer, change):
    github.asset.update(change)
    ui.start()
    assert ended()
    assert ui.state()["state"] == "error" and "GitHub" in ui.state()["error"]
    assert not installer.ran and not github.files()


def test_never_goes_back_to_an_older_version(github, installer, monkeypatch):
    monkeypatch.setattr(updates, "VERSION", "99.0.0")
    ui.start()
    assert ended() and "última versão" in ui.state()["error"] and not installer.ran


# ─── When it goes wrong ───────────────────────────────────────────────────────

def test_without_room_it_says_so_before_downloading(github, installer, monkeypatch):
    monkeypatch.setattr(ui.shutil, "disk_usage", lambda p: type("Uso", (), {"free": 1}))
    ui.start()
    assert ended() and "espaço" in ui.state()["error"] and not github.files()


def test_file_that_cannot_be_written_is_not_blamed_on_github(github, installer):
    (ui.FOLDER / (NAME + ".parte")).mkdir(parents=True)
    ui.start()
    assert ended() and "neste PC" in ui.state()["error"] and not installer.ran


def test_installer_that_does_not_open(github, installer):
    installer.error = PermissionError("bloqueado")
    ui.start()
    assert wait_for(lambda: ui.state()["state"] == "error")
    assert "antivírus" in ui.state()["error"] and program.settings()["updating"] is None


def test_installer_that_gives_up_with_the_program_open(github, installer):
    installer.code = 1
    ui.start()
    assert wait_for(lambda: ui.state()["state"] == "error")
    assert program.settings()["updating"] is None


# ─── Opening again ────────────────────────────────────────────────────────────

def test_after_installing_it_tells_once_and_cleans(github):
    ui.FOLDER.mkdir()
    (ui.FOLDER / f"AgentsDashboardProva-Setup-{VERSION}.exe").touch()
    (ui.FOLDER / "instalacao.log").touch()
    program.update_settings(updating={"version": VERSION})
    ui.resume()
    assert ui.state()["state"] == "done" and VERSION in ui.state()["step"]
    assert wait_for(lambda: not ui.FOLDER.exists())
    assert c.delete("/api/app/update").status_code == 204
    assert ui.state() == IDLE
    ui.resume()
    assert ui.state() == IDLE


def test_installation_that_failed_says_why_and_keeps_the_file(github):
    ui.FOLDER.mkdir()
    (ui.FOLDER / NAME).touch()
    (ui.FOLDER / "motivo.txt").write_text("Um agente ainda está aberto.", "utf-8-sig")
    program.update_settings(updating={"version": "99.0.0"})
    ui.resume()
    assert ui.state()["state"] == "error" and "Um agente ainda está aberto." in ui.state()["error"]
    assert NAME in left() and program.settings()["updating"] is None


def test_installation_that_failed_without_a_reason(github):
    program.update_settings(updating={"version": "99.0.0"})
    ui.resume()
    assert ui.state()["state"] == "error" and VERSION in ui.state()["error"]


def test_full_disk_does_not_keep_the_program_from_opening(github, monkeypatch):
    program.update_settings(updating={"version": "99.0.0"})

    def full(**_):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(program, "update_settings", full)
    ui.resume()
    assert ui.state()["state"] == "error"


def test_normal_opening_keeps_half_a_download_only_if_still_new(github):
    ui.FOLDER.mkdir()
    (ui.FOLDER / (NAME + ".parte")).touch()
    (ui.FOLDER / "AgentsDashboardProva-Setup-1.0.0.exe").touch()
    ui.resume()
    assert ui.state() == IDLE
    assert wait_for(lambda: left() == [NAME + ".parte"])


# ─── The installer's command ──────────────────────────────────────────────────

def test_installer_asks_nothing_and_does_not_hold_the_program_folder(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(ui.subprocess, "Popen", lambda args, **kw: calls.append((args, kw)))
    ui._run(tmp_path / "Setup.exe", tmp_path)
    (args, kw), = calls
    assert args[0] == str(tmp_path / "Setup.exe") and f"/ATUALIZAR={tmp_path}" in args
    assert {"/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL", "/SP-"} <= set(args)
    assert Path(kw["cwd"]) == tmp_path


# ─── Who may ask, and where it asks ───────────────────────────────────────────

def test_browser_mode_never_installs(github, monkeypatch):
    monkeypatch.setattr(paths, "PROGRAM", False)
    assert c.post("/api/app/update").status_code == 404 and c.get("/api/app/update/agents").status_code == 404
    assert c.delete("/api/app/update").status_code == 404 and not github.asked


def test_other_site_cannot_use_it(github):
    for method, url in (("post", "/api/app/update"), ("delete", "/api/app/update"), ("post", "/api/app/update/check")):
        assert getattr(c, method)(url, headers={"Origin": "https://evil.example"}).status_code == 403
    assert not github.asked


REAL = ("https://api.github.com/repos/Delwser/AgentsDashboard/releases/latest", "https://github.com/Delwser/AgentsDashboard/", "AgentsDashboard")


def test_the_real_program_only_talks_to_github(tmp_path, monkeypatch):
    """No setting, variable or file of the person's data changes the address."""
    monkeypatch.setattr(paths, "ROOT", tmp_path)
    for name in ("AGENTS_DASHBOARD_UPDATES", "AGENTS_DASHBOARD_DATA"):
        monkeypatch.setenv(name, "http://127.0.0.1:9/")
    assert tuple(updates.source()) == REAL


@pytest.mark.parametrize("text", ["", "https://evil.example/", "http://127.0.0.1.evil.example:80/", "http://127.0.0.1:80@evil.example/",
                                  "http://192.168.0.9:80/", "http://127.0.0.1:80/\nhttp://evil.example/", "\0", "http://127.0.0.1:80"])
def test_even_the_proof_only_accepts_this_pc(tmp_path, monkeypatch, text):
    (tmp_path / "PROVA").write_text(text)
    monkeypatch.setattr(paths, "ROOT", tmp_path)
    assert tuple(updates.source()) == (*REAL[:2], "AgentsDashboardProva")  # and the real installer is never taken for it


def test_agents_that_would_stop(github, monkeypatch):
    agents = [{"id": "a", "name": "Um", "pid": 1}, {"id": "b", "name": "Dois", "pid": 2}, {"id": "c", "name": "Parado", "pid": None}]
    monkeypatch.setattr(program.am, "list_agents", lambda: agents)
    monkeypatch.setattr(program, "_uses_included_python", lambda pid: pid == 1)
    assert c.get("/api/app/update/agents").json() == ["Um"]
