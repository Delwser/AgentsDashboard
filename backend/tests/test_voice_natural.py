"""The natural voices: downloading them from a small local server and speaking with a fake model."""
import hashlib
import http.server
import io
import json
import ssl
import threading
import wave

import pytest
from conftest import wait_for
from fastapi.testclient import TestClient

import downloads
import main
import voice_config
import voice_models
import voice_natural as vn

c = TestClient(main.app, base_url="http://localhost")
BODIES = {"onnx/a.onnx": b"a" * 300_000, "voz.json": b"{}"}


class Server:
    """Serves BODIES; `cuts` = drop the connection after that many bytes of the big file, once for each."""
    def __init__(self):
        self.asked, self.cuts, self.bodies, self.ranges, self.status = [], [], dict(BODIES), True, None
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                name, rng = self.path.lstrip("/"), self.headers.get("Range")
                outer.asked.append((name, rng))
                if outer.status:
                    return self.send_error(outer.status)
                body = outer.bodies[name]
                start = int(rng.split("=")[1].rstrip("-")) if rng and outer.ranges else 0
                self.send_response(206 if start else 200)
                self.send_header("Content-Length", str(len(body) - start))
                self.end_headers()
                body = body[start:]
                if outer.cuts and name.endswith("a.onnx"):
                    body = body[:outer.cuts.pop(0)]
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.http.server_port}/"


@pytest.fixture
def server(tmp_path, monkeypatch):
    s = Server()
    monkeypatch.setattr(vn.PACK, "source", s.url)
    monkeypatch.setattr(vn.PACK, "folder", tmp_path / "voz-natural")
    monkeypatch.setattr(vn.PACK, "files", [(n, len(b), hashlib.sha256(b).hexdigest()) for n, b in BODIES.items()])
    monkeypatch.setattr(vn.PACK, "_job", None)
    monkeypatch.setattr(downloads, "WAITS", (0, 0))
    yield s
    s.http.shutdown()


def finished():
    return wait_for(lambda: vn.state()["state"] != "downloading")


def test_download_puts_everything_in_place_and_tells(server):
    assert vn.state() == {"state": "missing", "step": "", "percent": None, "error": None} and not vn.ready()
    seen, done = [], []
    vn.install(changed=lambda: seen.append(vn.state()["percent"]), done=lambda: done.append(vn.ready()))
    assert finished() and vn.state()["state"] == "ready" and done == [True]
    assert {f.relative_to(vn.PACK.folder).as_posix(): f.read_bytes() for f in vn.PACK.folder.rglob("*") if f.is_file()} == BODIES
    assert 100 in seen and seen.count(100) <= 2  # one message per percent, not per block


def test_dropped_connection_goes_on_by_itself(server):
    server.cuts = [200_000, 50_000, 10_000, 10_000]  # more than the attempts, but it moves forward every time
    seen = []
    vn.install(changed=lambda: seen.append(vn.state()["step"]))
    assert finished() and vn.ready()
    assert server.asked[1] == ("onnx/a.onnx", "bytes=200000-") and server.asked[2] == ("onnx/a.onnx", "bytes=250000-")
    assert any("Tentando de novo" in s for s in seen)


def test_connection_that_never_moves_forward_gives_up_and_says_so(server):
    server.cuts = [200_000, 0, 0, 0]
    vn.install()
    assert finished()
    st = vn.state()
    assert st["state"] == "error" and "de onde parou" in st["error"] and not vn.ready()
    vn.install()
    assert finished() and vn.ready()


def test_server_that_cannot_resume_starts_the_file_again(server):
    server.cuts, server.ranges = [200_000], False
    vn.install()
    assert finished() and vn.ready()


@pytest.mark.parametrize("status,said,times", [(403, "bloqueou", 1), (503, "não respondeu", 3)])
def test_site_that_refuses(server, status, said, times):
    server.status = status
    vn.install()
    assert finished()
    assert said in vn.state()["error"] and len(server.asked) == times


def test_reason_is_told_even_with_part_already_downloaded(server, monkeypatch):
    monkeypatch.setattr(vn.PACK, "files", vn.PACK.files[::-1])
    real = downloads.net.urlopen
    monkeypatch.setattr(downloads.net, "urlopen", lambda url, *a, **k: real(url, *a, **k) if url.endswith("json") else real(server.url + "nada"))
    server.bodies["nada"] = b""
    vn.install()
    assert finished()
    assert "bloqueou" in vn.state()["error"]


def test_page_of_a_filter_instead_of_the_file(server):
    """Some networks answer every address with a page saying it is blocked."""
    server.bodies["onnx/a.onnx"] = b"<html>bloqueado</html>"
    vn.install()
    assert finished()
    assert "bloqueou" in vn.state()["error"] and not [f for f in vn.PACK.folder.rglob("*") if f.is_file()]


def test_certificate_problem_is_explained(server, monkeypatch):
    def fail(*_a, **_k):
        raise downloads.urllib.error.URLError(ssl.SSLCertVerificationError("x"))
    monkeypatch.setattr(downloads.net, "urlopen", fail)
    vn.install()
    assert finished()
    assert "certificado" in vn.state()["error"] and "antivírus" in vn.state()["error"]


def test_changed_file_is_refused_and_not_kept(server):
    server.bodies["onnx/a.onnx"] = b"b" * 300_000
    vn.install()
    assert finished()
    assert vn.state()["state"] == "error" and not vn.ready()
    assert not [f for f in vn.PACK.folder.rglob("*") if f.is_file()]


def test_without_room_it_says_so_before_downloading(server, monkeypatch):
    monkeypatch.setattr(downloads.shutil, "disk_usage", lambda p: type("Uso", (), {"free": 1}))
    vn.install()
    assert finished()
    assert "espaço" in vn.state()["error"] and server.asked == []


def test_ready_needs_every_file_whole(server):
    vn.install()
    assert finished() and vn.ready()
    (vn.PACK.folder / "voz.json").write_bytes(b"{")
    assert not vn.ready() and vn.state()["state"] == "missing"


def test_route_downloads_and_chooses_the_voice(server):
    assert c.get("/api/voice").json()["natural"]["state"] == "missing"
    assert c.post("/api/voice/natural").status_code == 200
    assert wait_for(lambda: voice_config.load()["voice"] == vn.VOICES[0].name)
    assert c.get("/api/voice").json()["natural"]["state"] == "ready"
    assert c.post("/api/voice/natural", headers={"Origin": "https://evil.example"}).status_code == 403


def test_real_list_is_pinned():
    assert len(vn.REVISION) == 40 and vn.REVISION in vn.PACK.source
    for pack in (vn.PACK, *voice_models.PACKS.values()):
        assert pack.source.startswith(f"https://{pack.site}/") and pack.files
        assert all(len(sha) == 64 and size > 0 for _, size, sha in pack.files)
    names = [n for n, _, _ in vn.PACK.files]
    assert all(f"voice_styles/{v.style}.json" in names for v in vn.VOICES)


# ── speaking ──

np = pytest.importorskip("numpy")
import voice_synth as vs  # noqa: E402


class FakeModel:
    """Stands for the four ONNX parts; remembers what it was given."""
    def __init__(self):
        self.calls = []

    def session(self, name):
        outer = self

        class S:
            def run(self, _out, given):
                outer.calls.append((name, given))
                if name == "duration_predictor":
                    return [np.array([1.05], np.float32)]
                if name == "vocoder":
                    return [np.full((1, 60000), 0.5, np.float32)]
                return [given.get("noisy_latent", np.zeros((1, 4, 4), np.float32))]
        return S()


@pytest.fixture
def synth(tmp_path, monkeypatch):
    (tmp_path / "onnx").mkdir()
    (tmp_path / "voice_styles").mkdir()
    (tmp_path / "onnx" / "tts.json").write_text(json.dumps(
        {"ae": {"sample_rate": 44100, "base_chunk_size": 512}, "ttl": {"chunk_compress_factor": 6, "latent_dim": 24}}))
    (tmp_path / "onnx" / "unicode_indexer.json").write_text(json.dumps([i if i < 256 or i == 0x303 else -1 for i in range(0x400)]))
    style = {"dims": [1, 1, 2], "data": [[[0.1, 0.2]]]}
    (tmp_path / "voice_styles" / "M5.json").write_text(json.dumps({"style_ttl": style, "style_dp": style}))
    model = FakeModel()
    monkeypatch.setattr(vs, "_session", lambda path: model.session(path.stem))
    return vs.Synth(tmp_path), model


def test_synth_makes_a_wav_as_long_as_the_speech(synth):
    s, model = synth
    with wave.open(io.BytesIO(s.wav("Olá", "M5"))) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()) == (1, 2, 44100, 44100)
    assert [n for n, _ in model.calls].count("vector_estimator") == vs.STEPS


def said(model):
    ids = next(g for n, g in model.calls if n == "duration_predictor")["text_ids"][0]
    return "".join(chr(i) for i in ids)


@pytest.mark.parametrize("text,expected", [
    ("Não entendi", "<pt>Na\u0303o entendi.</pt>"), ("Iniciar X, confirma?", "<pt>Iniciar X, confirma?</pt>"),
    ("Executando meu_agente/v2", "<pt>Executando meu agente v2.</pt>"), ("Olá 🤖 日本 <pt>", "<pt>Ola\u0301 pt.</pt>".replace("\u0301", ""))])
def test_synth_text(synth, text, expected):
    s, model = synth
    s.wav(text, "M5")
    assert said(model) == expected


def test_same_sentence_always_sounds_the_same(synth):
    s, model = synth
    s.wav("Oi", "M5")
    s.wav("Oi", "M5")
    noise = [g["noisy_latent"] for n, g in model.calls if n == "vector_estimator"]
    assert (noise[0] == noise[vs.STEPS]).all()
