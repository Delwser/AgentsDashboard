"""Installing the local AI that scores e-mails, with a fake Ollama and a fake winget."""
import json
import subprocess
import sys
import textwrap
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

import email_ai as ai
import main
from conftest import wait_for

c = TestClient(main.app, base_url="http://localhost")
MODEL = "qwen2.5:3b"
REAL_MODELS = ai._models


class FakeOllama:
    """models: what /api/tags lists; pull: lines /api/pull sends; cut: drops the connection after them."""
    def __init__(self, port=0):
        me = self
        self.models, self.pulled, self.cut, self.gate = [], [], False, threading.Event()
        self.gate.set()
        self.lines = [{"status": "pulling manifest"}, {"status": "pulling", "digest": "a", "total": 200, "completed": 50},
                      {"status": "pulling", "digest": "a", "total": 200, "completed": 200}, {"status": "success"}]

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                body = json.dumps({"models": [{"name": m} for m in me.models]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                me.pulled.append(asked)
                self.send_response(200)
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                for i, line in enumerate(me.lines):
                    data = json.dumps(line).encode() + b"\n"
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data))
                    self.wfile.flush()
                    if i == 1:
                        me.gate.wait(10)
                if me.cut:
                    return self.connection.close()
                if me.lines[-1].get("status") == "success":
                    me.models.append(asked["model"])
                self.wfile.write(b"0\r\n\r\n")
        self.server = ThreadingHTTPServer(("127.0.0.1", port), H)
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.gate.set()
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def ollama():
    o = FakeOllama()
    yield o
    o.close()


@pytest.fixture(autouse=True)
def pc(ollama, monkeypatch, tmp_path):
    """A PC without anything: each test puts back what it needs."""
    conf = {"ollama_url": f"http://127.0.0.1:{ollama.port}", "modelo": MODEL}
    monkeypatch.setattr(ai, "_settings", lambda: conf)
    monkeypatch.setattr(ai, "find_ollama", lambda: None)
    monkeypatch.setattr(ai, "find_winget", lambda: None)
    monkeypatch.setattr(ai, "WAIT_AFTER_INSTALL", 0.3)
    monkeypatch.setattr(ai, "WAIT_AFTER_START", 5)
    # Windows takes 2 s to refuse a connection: only test_nobody_answering waits for that.
    monkeypatch.setattr(ai, "_models", lambda: None if conf["ollama_url"].endswith(":9") else REAL_MODELS())
    yield conf
    assert wait_for(lambda: not (ai._job and ai._job.running))
    ai._job = None


def finish():
    assert wait_for(lambda: ai.state()["state"] != "installing", 20)
    return ai.state()


def down(conf):
    conf["ollama_url"] = "http://127.0.0.1:9"  # nobody listens there


def test_nobody_answering(pc):
    down(pc)
    assert REAL_MODELS() is None


def test_states(ollama, pc, monkeypatch):
    assert ai.state()["state"] == "no_model"
    ollama.models = [MODEL]
    assert c.get("/api/email/ai").json() == {"state": "ready", "step": "", "percent": None, "error": None,
                                             "installable": True, "model": MODEL}
    down(pc)
    assert ai.state()["state"] == "missing"
    monkeypatch.setattr(ai, "find_ollama", lambda: "ollama.exe")
    assert ai.state()["state"] == "stopped"


def test_model_without_a_tag_means_latest(ollama, pc):
    pc["modelo"] = "llama3"
    ollama.models = ["llama3:latest"]
    assert ai.state()["state"] == "ready"


def test_missing_model_is_only_downloaded(ollama, monkeypatch):
    monkeypatch.setattr(ai, "find_winget", lambda: pytest.fail("não era para instalar nada"))
    ollama.gate.clear()
    assert c.post("/api/email/ai").json()["state"] == "installing"
    assert wait_for(lambda: ai.state()["percent"] == 25)
    ai.install()  # second click
    ollama.gate.set()
    assert finish()["state"] == "ready"
    assert ollama.pulled == [{"model": MODEL, "stream": True}]


def test_missing_ollama_is_installed_started_and_gets_the_model(ollama, pc, monkeypatch, tmp_path):
    down(pc)
    exe = tmp_path / "ollama.exe"
    seen = tmp_path / "winget.txt"
    fake = tmp_path / "winget.py"
    fake.write_text(f"import sys, pathlib; pathlib.Path({str(seen)!r}).write_text(' '.join(sys.argv[1:]));"
                    f"pathlib.Path({str(exe)!r}).touch()", "utf-8")
    monkeypatch.setattr(ai, "find_winget", lambda: [sys.executable, str(fake)])
    monkeypatch.setattr(ai, "find_ollama", lambda: str(exe) if exe.exists() else None)
    started = []

    def start(path):
        started.append(path)
        pc["ollama_url"] = f"http://127.0.0.1:{ollama.port}"
    monkeypatch.setattr(ai, "_serve", start)
    ai.install()
    assert finish()["state"] == "ready"
    args = seen.read_text()
    assert "install -e --id Ollama.Ollama" in args
    assert "--accept-package-agreements --accept-source-agreements" in args
    assert started == [str(exe)] and len(ollama.pulled) == 1


def test_without_winget_the_person_gets_the_address(pc):
    down(pc)
    ai.install()
    s = finish()
    assert s["state"] == "error" and "https://ollama.com/download" in s["error"]


def test_failed_installer(pc, monkeypatch, tmp_path):
    down(pc)
    fake = tmp_path / "w.py"
    fake.write_text("raise SystemExit(7)")
    monkeypatch.setattr(ai, "find_winget", lambda: [sys.executable, str(fake)])
    ai.install()
    assert "7" in finish()["error"]


def test_internet_drops_and_trying_again_goes_on(ollama):
    ollama.cut, ollama.lines = True, ollama.lines[:2]
    ai.install()
    s = finish()
    assert s["state"] == "error" and s["error"] and s["installable"]
    ollama.cut, ollama.lines = False, ollama.lines + [{"status": "success"}]
    ai.install()
    assert finish()["state"] == "ready"


def test_error_told_by_ollama(ollama):
    ollama.lines = [{"status": "pulling manifest"}, {"error": "no space left on device"}]
    ai.install()
    assert "no space left on device" in finish()["error"]


def test_stopped_is_only_started(ollama, pc, monkeypatch):
    ollama.models = [MODEL]
    down(pc)
    monkeypatch.setattr(ai, "find_ollama", lambda: "ollama.exe")
    monkeypatch.setattr(ai, "_serve", lambda exe: pc.update(ollama_url=f"http://127.0.0.1:{ollama.port}"))
    ai.install()
    assert finish()["state"] == "ready" and ollama.pulled == []


@pytest.mark.parametrize("url", ["http://192.0.2.1:11434", "http://outro-pc:11434"])
def test_ollama_on_another_computer_is_never_touched(pc, monkeypatch, url):
    pc["ollama_url"] = url
    monkeypatch.setattr(ai, "_models", lambda: None)
    monkeypatch.setattr(ai, "find_winget", lambda: pytest.fail("não"))
    s = ai.state()
    assert s["state"] == "error" and s["installable"] is False and "outro computador" in s["error"]
    assert c.post("/api/email/ai").status_code == 409


def test_serve_opens_no_window(monkeypatch):
    calls = []
    monkeypatch.setattr(ai.subprocess, "Popen", lambda cmd, **kw: calls.append((cmd, kw)))
    ai._serve("C:/x/ollama.exe")
    (cmd, kw), = calls
    assert cmd == ["C:/x/ollama.exe", "serve"] and kw["creationflags"] & subprocess.CREATE_NO_WINDOW
