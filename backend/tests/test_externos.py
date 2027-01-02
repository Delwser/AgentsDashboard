"""Side-load de um módulo externo a partir de um .zip local."""
import io
import zipfile

import pytest

import agent_manager as am
import externos
from externos import instalar_zip, listar, remover


def packed(files: dict) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return out.getvalue()


def _isolar(monkeypatch, tmp_path):
    monkeypatch.setattr(externos, "FOLDER", tmp_path / "modulos")
    monkeypatch.setattr(externos, "REGISTRO", tmp_path / "externos.json")


def _zip(tmp_path, files) -> str:
    z = tmp_path / "m.zip"
    z.write_bytes(packed(files))
    return str(z)


def test_instala_e_registra(tmp_path, monkeypatch):
    _isolar(monkeypatch, tmp_path)
    caminho = _zip(tmp_path, {
        "modulo.json": '{"id":"meu-mod","nome":"Meu","script":"run.py"}',
        "run.py": "print('oi')\n"})
    reg = instalar_zip(caminho)
    assert reg["id"] == "meu-mod"
    assert (externos.FOLDER / "meu-mod" / "run.py").is_file()
    assert any(m["id"] == "meu-mod" for m in listar())


def test_zip_slip_recusado(tmp_path, monkeypatch):
    _isolar(monkeypatch, tmp_path)
    caminho = _zip(tmp_path, {
        "modulo.json": '{"id":"x","nome":"X","script":"run.py"}',
        "run.py": "", "../fora.py": "malicioso"})
    with pytest.raises(am.Invalid):
        instalar_zip(caminho)
    assert not (tmp_path / "fora.py").exists()


def test_manifesto_ausente_recusado(tmp_path, monkeypatch):
    _isolar(monkeypatch, tmp_path)
    caminho = _zip(tmp_path, {"run.py": ""})
    with pytest.raises(am.Invalid):
        instalar_zip(caminho)


def test_script_inexistente_recusado(tmp_path, monkeypatch):
    _isolar(monkeypatch, tmp_path)
    caminho = _zip(tmp_path, {"modulo.json": '{"id":"x","nome":"X","script":"sumido.py"}'})
    with pytest.raises(am.Invalid):
        instalar_zip(caminho)


def test_id_invalido_recusado(tmp_path, monkeypatch):
    _isolar(monkeypatch, tmp_path)
    caminho = _zip(tmp_path, {
        "modulo.json": '{"id":"Meu Mod!","nome":"X","script":"run.py"}', "run.py": ""})
    with pytest.raises(am.Invalid):
        instalar_zip(caminho)


def test_id_do_catalogo_conflita(tmp_path, monkeypatch):
    _isolar(monkeypatch, tmp_path)
    caminho = _zip(tmp_path, {
        "modulo.json": '{"id":"financas","nome":"X","script":"run.py"}', "run.py": ""})
    with pytest.raises(am.Conflict):
        instalar_zip(caminho)


def test_id_repetido_conflita(tmp_path, monkeypatch):
    _isolar(monkeypatch, tmp_path)
    files = {"modulo.json": '{"id":"meu-mod","nome":"Meu","script":"run.py"}', "run.py": ""}
    instalar_zip(_zip(tmp_path, files))
    with pytest.raises(am.Conflict):
        instalar_zip(_zip(tmp_path, files))


def test_remover_apaga_pasta_e_agente(tmp_path, monkeypatch):
    _isolar(monkeypatch, tmp_path)
    caminho = _zip(tmp_path, {
        "modulo.json": '{"id":"meu-mod","nome":"Meu","script":"run.py"}', "run.py": ""})
    reg = instalar_zip(caminho)
    assert am.get_agent(reg["agent_id"])  # foi cadastrado
    remover("meu-mod")
    assert not (externos.FOLDER / "meu-mod").exists()
    assert listar() == []


# ─── API ───────────────────────────────────────────────────────────────────
from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402

c = TestClient(main.app, base_url="http://localhost")


async def _noop(*a, **k):
    return None


def _isolar_api(monkeypatch, tmp_path):
    _isolar(monkeypatch, tmp_path)
    monkeypatch.setattr(main, "broadcast_agents", _noop)
    monkeypatch.setattr(main.voice_service, "refresh", lambda: None)


def test_api_instala_e_lista(tmp_path, monkeypatch):
    _isolar_api(monkeypatch, tmp_path)
    caminho = _zip(tmp_path, {
        "modulo.json": '{"id":"meu-mod","nome":"Meu","script":"run.py"}', "run.py": ""})
    assert c.post("/api/modules/externos", json={"caminho": caminho}).status_code == 200
    assert any(m["id"] == "meu-mod" for m in c.get("/api/modules/externos").json())


def test_api_zip_invalido_400(tmp_path, monkeypatch):
    _isolar_api(monkeypatch, tmp_path)
    caminho = _zip(tmp_path, {"run.py": ""})
    assert c.post("/api/modules/externos", json={"caminho": caminho}).status_code == 400


def test_api_remove_204(tmp_path, monkeypatch):
    _isolar_api(monkeypatch, tmp_path)
    caminho = _zip(tmp_path, {
        "modulo.json": '{"id":"meu-mod","nome":"Meu","script":"run.py"}', "run.py": ""})
    c.post("/api/modules/externos", json={"caminho": caminho})
    assert c.delete("/api/modules/externos/meu-mod").status_code == 204
    assert c.get("/api/modules/externos").json() == []
