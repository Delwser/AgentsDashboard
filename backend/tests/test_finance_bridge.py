import json
import os
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import agent_manager as am
import finance_bridge as fb
import main

AGENT_SRC = Path(os.environ.get("FINANCE_AGENT_SRC", Path(__file__).resolve().parents[2] / "modules" / "Finance-Agent"))
pytestmark = pytest.mark.skipif(not (AGENT_SRC / "financecore").is_dir(), reason="sem o Finance-Agent neste PC")


@pytest.fixture
def client():
    yield TestClient(main.app, base_url="http://localhost")  # without "with": no background loops
    fb._reset_import_state()


@pytest.fixture
def agent(tmp_path, client, monkeypatch):
    """A registered agent whose sources know MXRF11 and PETR4 and never touch the network."""
    folder = tmp_path / "financas"
    shutil.copytree(AGENT_SRC / "financecore", folder / "financecore", ignore=shutil.ignore_patterns("__pycache__"))
    (folder / "finance_agent.py").write_text("print('ok')\n", "utf-8")
    (folder / "ativos.json").write_text(json.dumps({"ativos": ["MXRF11"]}), "utf-8")
    am.create_agent("fin1", name="Finanças", folder=str(folder), script="finance_agent.py")
    sources = fb._core(str(folder)).sources
    known = {"MXRF11": 8.88, "PETR4": 41.73}

    def get(url):
        code = url.split("/")[-1]
        if "instrumentQuotation" in url and code in known:
            return {"BizSts": {"cd": "OK"}, "Trad": [{"scty": {"SctyQtn": {"curPrc": known[code], "prcFlcn": -0.45}}}]}
        return {"BizSts": {"cd": "NOK"}} if "b3.com.br" in url else None

    monkeypatch.setattr(sources, "get_json", get)
    for fn in (sources.b3, sources.yahoo):
        monkeypatch.setattr(fn, "__defaults__", (get,))
    return folder


def test_without_the_agent(client):
    assert client.get("/api/finance").json() == {"agent_id": None}
    assert client.post("/api/finance/refresh").status_code == 409
    assert client.post("/api/finance/assets", json={"codigo": "MXRF11"}).status_code == 409


def test_add_refresh_remove(client, agent):
    r = client.post("/api/finance/assets", json={"codigo": " petr4 "})
    assert r.status_code == 201 and {a["codigo"] for a in r.json()["ativos"]} == {"MXRF11", "PETR4"}
    v = client.post("/api/finance/refresh").json()
    assert v["agent_id"] == "fin1" and v["resumo"] == {"subiu": 0, "caiu": 2, "igual": 0}
    assert [a["codigo"] for a in client.delete("/api/finance/assets/MXRF11").json()["ativos"]] == ["PETR4"]
    assert client.delete("/api/finance/assets/MXRF11").status_code == 404


def test_refusals_explain_themselves(client, agent):
    r = client.post("/api/finance/assets", json={"codigo": "XXXX11"})
    assert r.status_code == 400 and "Confira o código" in r.json()["detail"]
    assert client.post("/api/finance/assets", json={"codigo": "nada"}).status_code == 400
    (agent / "ativos.json").write_text("{", "utf-8")
    r = client.post("/api/finance/refresh")
    assert r.status_code == 400 and "erro de escrita" in r.json()["detail"]
    assert "erro de escrita" in client.get("/api/finance").json()["problema"]


def test_offline(client, agent, monkeypatch):
    sources = fb._core(str(agent)).sources

    def down(url):
        raise sources.Offline("x")
    for fn in (sources.b3, sources.yahoo):
        monkeypatch.setattr(fn, "__defaults__", (down,))
    r = client.post("/api/finance/assets", json={"codigo": "PETR4"})
    assert r.status_code == 503 and "Tente de novo" in r.json()["detail"]


def test_another_site_cannot_change_the_list(client, agent):
    r = client.post("/api/finance/refresh", headers={"origin": "https://mal.example"})
    assert r.status_code == 403


def test_quantity(client, agent):
    client.post("/api/finance/refresh")
    v = client.put("/api/finance/assets/MXRF11", json={"quantidade": 100}).json()
    assert v["cotas"] is True and v["ativos"][0]["quantidade"] == 100 and v["total"]["valor"] == 888.0
    assert client.put("/api/finance/assets/MXRF11", json={"quantidade": 0}).json()["total"] is None
    assert client.put("/api/finance/assets/PETR4", json={"quantidade": 1}).status_code == 404
    for bad in (-1, 1.5, "dez", None):
        assert client.put("/api/finance/assets/MXRF11", json={"quantidade": bad}).status_code == 422


def test_an_older_module_goes_on_working(client, agent, monkeypatch):
    monkeypatch.delattr(fb._core(str(agent)).config, "set_quantity")
    assert client.get("/api/finance").json()["cotas"] is False
    r = client.put("/api/finance/assets/MXRF11", json={"quantidade": 100})
    assert r.status_code == 409 and "Atualize o módulo" in r.json()["detail"]
