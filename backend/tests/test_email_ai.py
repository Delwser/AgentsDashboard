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
REAL_METER = ai._meter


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
    monkeypatch.setattr(ai, "_meter", lambda pid: None)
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


# ── What the screen says while it installs ──

def script(path, text):
    path.write_text(text, "utf-8")
    return [sys.executable, "-u", str(path)]


@pytest.fixture
def installing(ollama, pc, monkeypatch, tmp_path):
    """winget and the Windows download counter, moving only when the test creates the files a, b, installed."""
    down(pc)
    exe = tmp_path / "ollama.exe"
    wait = textwrap.dedent(f"""
        import pathlib, time
        def wait(name):
            while not (pathlib.Path({str(tmp_path)!r}) / name).exists(): time.sleep(.02)
    """)
    monkeypatch.setattr(ai, "find_ollama", lambda: str(exe) if exe.exists() else None)
    monkeypatch.setattr(ai, "_serve", lambda _exe: pc.update(ollama_url=f"http://127.0.0.1:{ollama.port}"))
    winget = script(tmp_path / "winget.py", f"{wait}\nwait('installed'); pathlib.Path({str(exe)!r}).touch()")
    monkeypatch.setattr(ai, "find_winget", lambda: winget)

    def begin(meter=None):
        if meter is not None:
            cmd = script(tmp_path / "meter.py", wait + meter)
            monkeypatch.setattr(ai, "_meter", lambda pid: cmd)
        ai.install()
        return lambda name: (tmp_path / name).touch()
    yield begin
    for name in ("a", "b", "installed"):
        (tmp_path / name).touch()


def showing(step, percent):
    return wait_for(lambda: (ai.state()["step"], ai.state()["percent"]) == (step, percent), 15)


def test_the_part_of_ollama_already_downloaded_is_shown(installing, ollama):
    ollama.gate.clear()
    go = installing("""
print("50 200 Downloading"); wait("a"); print("150 200 Downloading"); wait("b"); print("200 200 Complete"); wait("installed")
""")
    assert showing("Baixando o Ollama", 25)
    assert (ai.state()["stage"], ai.state()["stages"]) == (1, 2)
    go("a")
    assert showing("Baixando o Ollama", 75)
    go("b")
    assert showing("Instalando o Ollama", None)  # nothing measures this part
    go("installed")
    assert showing("Baixando o modelo", 25)
    assert (ai.state()["stage"], ai.state()["stages"]) == (2, 2)
    ollama.gate.set()
    assert finish()["state"] == "ready"


@pytest.mark.parametrize("meter", [None, "pass", "print('0 0 Downloading'); print('oi'); print('200 200 Caching')",
                                   "raise SystemExit(1)"])
def test_without_a_real_number_there_is_no_percentage(installing, meter):
    go = installing(meter)
    assert showing("Baixando e instalando o Ollama", None)
    assert not wait_for(lambda: ai.state()["percent"] is not None, 0.6)
    go("installed")
    assert finish()["state"] == "ready"


def test_time_passed_is_told(installing, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(ai, "_clock", lambda: now[0])
    installing()
    now[0] += 75
    assert ai.state()["elapsed"] == 75


def test_only_the_model_missing_has_no_stages(ollama):
    ollama.gate.clear()
    ai.install()
    assert showing("Baixando o modelo", 25)
    assert ai.state()["stage"] is None
    ollama.gate.set()


def test_model_being_checked_does_not_stay_at_100(ollama):
    ollama.lines = [ollama.lines[2], {"status": "verifying sha256 digest"}, {"status": "success"}]
    ollama.gate.clear()
    ai.install()
    assert showing("Conferindo o modelo", None)
    ollama.gate.set()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows")
def test_the_real_counter_ends_with_winget():
    winget = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    meter = subprocess.Popen(REAL_METER(winget.pid), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             creationflags=ai.NO_WINDOW)
    try:
        assert not wait_for(lambda: meter.poll() is not None, 2)
        winget.communicate(b"\n")
        assert meter.wait(30) == 0
    finally:
        winget.kill()
        meter.kill()
