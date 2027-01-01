"""Which speech model hears, and where it runs."""
import hashlib
import io
import zipfile

import pytest
from conftest import wait_for
from fastapi.testclient import TestClient

import downloads
import main
import voice
import voice_config
import voice_models as vm
import voice_worker as vw
from test_voice import Rig
from test_voice_natural import Server

c = TestClient(main.app, base_url="http://localhost")


@pytest.fixture
def rig(monkeypatch):
    return Rig(monkeypatch)


@pytest.fixture
def pc(monkeypatch):
    """A PC with a card and everything downloaded."""
    monkeypatch.setattr(vm, "card", lambda: "NVIDIA GeForce RTX 3060 Ti")
    for pack in (vm.PRECISE, vm.GPU):
        monkeypatch.setattr(pack, "ready", lambda: True)


@pytest.fixture
def site(monkeypatch):
    """PRECISE and GPU, tiny, in a local server."""
    s, whl = Server(), io.BytesIO()
    with zipfile.ZipFile(whl, "w") as z:
        z.writestr("nvidia/cublas/bin/cublas64_12.dll", b"d" * 5000)
        z.writestr("nvidia/cublas/include/cublas.h", b"nada")
    s.bodies = {"model.bin": b"m" * 3000, "cublas.whl": whl.getvalue()}
    for pack, name in ((vm.PRECISE, "model.bin"), (vm.GPU, "cublas.whl")):
        body = s.bodies[name]
        monkeypatch.setattr(pack, "source", s.url)
        monkeypatch.setattr(pack, "files", [(name, len(body), hashlib.sha256(body).hexdigest())])
        monkeypatch.setattr(pack, "_job", None)
    monkeypatch.setattr(vm.GPU, "inside", [("nvidia/cublas/bin/cublas64_12.dll", 5000)])
    monkeypatch.setattr(downloads, "WAITS", (0,))
    yield s
    s.http.shutdown()


def test_as_it_always_was_until_someone_chooses():
    assert voice_config.load()["model"] == "leve" and voice_config.load()["device"] == "cpu"
    assert vm.chosen("leve", "cpu") == vm.LIGHT == vm.Choice("leve", "cpu")


@pytest.mark.parametrize("field, value", [("model", "enorme"), ("device", "tpu"), ("model", 1)])
def test_only_what_exists_can_be_chosen(field, value):
    with pytest.raises(voice_config.Invalid):
        voice_config.update(**{field: value})


def test_what_is_missing_waits_with_what_works(monkeypatch):
    assert vm.chosen("preciso", "gpu") == vm.LIGHT
    monkeypatch.setattr(vm.GPU, "ready", lambda: True)
    assert vm.chosen("leve", "gpu") == vm.LIGHT  # the files came, but this PC has no card
    monkeypatch.setattr(vm, "card", lambda: "NVIDIA")
    assert vm.chosen("preciso", "gpu") == vm.Choice("leve", "gpu")
    monkeypatch.setattr(vm.PRECISE, "ready", lambda: True)
    assert vm.chosen("preciso", "gpu") == vm.Choice("preciso", "gpu") and vm.chosen("preciso", "cpu") == vm.Choice("preciso", "cpu")


def test_choosing_opens_another_process_and_the_rest_does_not(rig, pc):
    rig.on()
    first = rig.worker
    assert first.choice == vm.LIGHT
    rig.on(volume=50)
    assert rig.worker is first
    rig.on(model="preciso", device="gpu")
    assert first.stopped and rig.worker.choice == vm.Choice("preciso", "gpu") and len(rig.workers) == 2


def test_a_card_that_kills_the_process_is_left_aside(rig, pc):
    """Without one of its files, the library ends the process without an exception."""
    voice_config.update(enabled=True, model="preciso", device="gpu")
    rig.svc.refresh()
    rig.worker.on_exit(3221226505)
    assert rig.timers[-1][0] <= 2
    rig.timers[-1][1]()
    assert rig.worker.choice == vm.LIGHT
    rig.worker.on_event({"ev": "ready", "mics": [], "voices": [], "model": "leve", "device": "cpu"})
    snap = rig.svc.snapshot()
    assert snap["using"] == {"model": "leve", "device": "cpu"} and "placa de vídeo" in snap["model_problem"]
    rig.on(device="cpu")
    assert rig.worker.choice == vm.Choice("preciso", "cpu") and not rig.svc.snapshot()["model_problem"]


def test_a_crash_after_it_was_working_does_not_blame_the_card(rig, pc):
    rig.on(device="gpu")
    rig.worker.on_exit(1)
    rig.timers[-1][1]()
    assert rig.worker.choice == vm.Choice("leve", "gpu") and not rig.svc.snapshot()["model_problem"]


def test_the_worker_falls_back_by_itself(monkeypatch):
    opened = []

    def recognizer(choice):
        opened.append(choice)
        if choice.device == "gpu":
            raise RuntimeError("CUDA out of memory")
        return "ok"
    monkeypatch.setattr(vw, "Recognizer", recognizer)
    assert vw.open_recognizer(vm.Choice("preciso", "gpu")) == ("ok", vm.LIGHT)
    assert opened == [vm.Choice("preciso", "gpu"), vm.LIGHT]


def test_the_worker_knows_what_to_open_from_its_arguments():
    assert vm.from_args(["preciso", "gpu"]) == vm.Choice("preciso", "gpu")
    assert vm.from_args([]) == vm.from_args(["x", "y"]) == vm.LIGHT


def test_downloads_and_then_uses(rig, site, monkeypatch):
    monkeypatch.setattr(vm, "card", lambda: "NVIDIA")
    rig.on(model="preciso", device="gpu")
    assert rig.worker.choice == vm.LIGHT
    rig.svc.download("preciso")
    assert wait_for(lambda: rig.worker.choice == vm.Choice("preciso", "cpu") or rig.worker.choice == vm.Choice("preciso", "gpu"))
    rig.svc.download("placa")
    assert wait_for(lambda: rig.worker.choice == vm.Choice("preciso", "gpu"))
    assert [f.name for f in vm.GPU.folder.iterdir()] == ["cublas64_12.dll"]  # the package it came in is gone
    assert rig.svc.snapshot()["packs"]["placa"]["state"] == "ready"


def test_a_package_without_the_file_is_refused(site, monkeypatch):
    monkeypatch.setattr(vm.GPU, "inside", [("nvidia/cublas/bin/outra.dll", 10)])
    vm.GPU.install()
    assert wait_for(lambda: vm.GPU.state()["state"] == "error") and not vm.GPU.ready()


def test_the_room_counts_what_comes_out_of_the_package(site, monkeypatch):
    monkeypatch.setattr(downloads.shutil, "disk_usage", lambda p: type("Uso", (), {"free": downloads.SPARE + vm.GPU.files[0][1] + 10}))
    vm.GPU.install()
    assert wait_for(lambda: vm.GPU.state()["state"] == "error") and "espaço" in vm.GPU.state()["error"]


def test_routes(monkeypatch):
    asked = []
    monkeypatch.setattr(main.voice_service, "download", asked.append)
    assert c.post("/api/voice/download/placa").status_code == 200 and c.post("/api/voice/download/tudo").status_code == 404
    assert c.post("/api/voice/download/placa", headers={"Origin": "https://evil.example"}).status_code == 403
    assert asked == ["placa"]
    d = c.put("/api/voice", json={"model": "preciso"}).json()
    assert d["model"] == "preciso" and d["device"] == "cpu" and d["card"] is None and set(d["packs"]) == {"leve", "preciso", "placa"}


# ─── The light one is downloaded too, so the installer stays small ────────────

@pytest.fixture
def no_light(monkeypatch, tmp_path):
    """A program just installed: the libraries came with it, the model did not."""
    s, body = Server(), b"l" * 4000
    s.bodies = {"model.bin": body}
    monkeypatch.setattr(vm.LEVE, "folder", tmp_path / "voz-leve")
    monkeypatch.setattr(vm.LEVE, "source", s.url)
    monkeypatch.setattr(vm.LEVE, "files", [("model.bin", len(body), hashlib.sha256(body).hexdigest())])
    monkeypatch.setattr(vm.LEVE, "_job", None)
    monkeypatch.setattr(voice, "libraries", lambda: True)
    yield s
    s.http.shutdown()


def test_without_the_model_the_voice_is_not_installed_and_one_click_brings_it(no_light):
    v = c.get("/api/voice").json()
    assert v["installed"] is False and v["libraries"] is True and v["packs"]["leve"]["state"] == "missing"
    with pytest.raises(voice.Unavailable, match="página Voz"):
        main.voice_service.listen()
    assert c.post("/api/voice/download/leve").status_code == 200
    assert wait_for(lambda: c.get("/api/voice").json()["installed"])


def test_without_the_libraries_the_model_is_not_enough(no_light, monkeypatch):
    monkeypatch.setattr(vm.LEVE, "ready", lambda: True)
    monkeypatch.setattr(voice, "libraries", lambda: False)
    v = c.get("/api/voice").json()
    assert v["installed"] is False and v["libraries"] is False
    with pytest.raises(voice.Unavailable, match="instalar_voz.bat"):
        main.voice_service.listen()


def test_the_worker_reads_the_light_model_from_where_it_was_downloaded():
    assert vm.LIGHT.folder == vm.LEVE.folder
