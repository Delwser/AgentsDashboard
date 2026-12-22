import json
import os
import shutil
import sys
import textwrap
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import agent_manager as am
import email_bridge as eb
import main

AGENT_SRC = Path(os.environ.get("EMAIL_AGENT_SRC", Path(__file__).resolve().parents[2] / "modules" / "Email-Agent"))


def _day(today):
    return {"versao": 1, "data": today, "inicio": f"{today}T08:00:00", "fim": f"{today}T08:01:00", "ia": True,
            "contas": [{"apelido": "P", "email": "p@gmail.com", "cor": "#7c9dff", "status": "ok",
                        "erro": None, "total": 2}],
            "emails": [
                {"id": "P:1", "conta": "P", "uid": "1", "message_id": "<1@m>", "de_nome": "Ana",
                 "de_email": "ana@x.com", "assunto": "Reunião", "data": f"{today}T07:00:00",
                 "categoria": "principal", "trecho": "t", "nota": 80, "etiqueta": "trabalho"},
                {"id": "P:2", "conta": "P", "uid": "2", "message_id": "<2@m>", "de_nome": "Loja",
                 "de_email": "promo@loja.com", "assunto": "Oferta", "data": f"{today}T06:00:00",
                 "categoria": "promocoes", "trecho": "t", "nota": 70, "etiqueta": "propaganda"},
            ],
            "resumos": {}}


def _make_agent_folder(root: Path, resumo_code: str) -> Path:
    folder = root / "email_agent"
    shutil.copytree(AGENT_SRC / "emailcore", folder / "emailcore",
                    ignore=shutil.ignore_patterns("__pycache__"))
    (folder / "email_agent.py").write_text("print('ok')\n", encoding="utf-8")
    (folder / "resumo.py").write_text(textwrap.dedent(resumo_code), encoding="utf-8")
    (folder / "accounts.json").write_text(json.dumps([{"apelido": "P", "email": "p@gmail.com", "cor": "#7c9dff"}]),
                                          encoding="utf-8")
    (folder / "dados").mkdir()
    today = date.today().isoformat()
    (folder / "dados" / f"{today}.json").write_text(json.dumps(_day(today)), encoding="utf-8")
    return folder


OK_RESUMO = """
    import sys
    sys.stdout.write("linha 1\\n")
    sys.stdout.flush()
    sys.stdout.write("linha 2\\n")
"""

FAIL_RESUMO = """
    import sys
    sys.stderr.write("Nenhuma leitura disponível. Clique em Atualizar.")
    sys.exit(2)
"""


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(eb, "CONFIG_FILE", tmp_path / "email.json")
    eb._reset_import_state()
    folder = _make_agent_folder(tmp_path, OK_RESUMO)
    am.create_agent("mail", "E-mails", str(folder), "email_agent.py")
    client = TestClient(main.app, base_url="http://localhost")
    yield client, folder
    eb._reset_import_state()


def _configured(env):
    client, folder = env
    assert client.put("/api/email/config", json={"agent_id": "mail"}).status_code == 200
    return client, folder


def test_view_requires_config_409(env):
    client, _ = env
    r = client.get("/api/email/view")
    assert r.status_code == 409
    assert r.json()["detail"] == "Escolha qual agente é o agente de e-mail."


def test_set_agent_rejects_folder_without_emailcore(env, tmp_path, argv_agent):
    client, _ = env
    am.create_agent("other", "Other", str(argv_agent), "run.py")
    assert client.put("/api/email/config", json={"agent_id": "other"}).status_code == 400
    assert client.put("/api/email/config", json={"agent_id": "nope"}).status_code == 404


def test_view_returns_sections_and_accounts(env):
    client, _ = _configured(env)
    v = client.get("/api/email/view").json()
    assert [m["id"] for m in v["relevantes"]] == ["P:1", "P:2"]
    assert v["contas_cadastradas"] == [{"apelido": "P", "email": "p@gmail.com", "cor": "#7c9dff"}]
    assert client.get("/api/email/config").json() == {"agent_id": "mail", "accounts_ui": False}


def test_view_applies_filters_immediately(env):
    client, _ = _configured(env)
    r = client.post("/api/email/filters/rules",
                    json={"tipo": "bloqueio", "alvo": "remetente", "valor": "@loja.com", "conta": None})
    assert r.status_code == 200
    rule = r.json()
    assert len(rule["id"]) == 6
    v = client.get("/api/email/view").json()
    assert [m["id"] for m in v["bloqueados"]] == ["P:2"]
    assert client.delete(f"/api/email/filters/rules/{rule['id']}").status_code == 204
    assert client.get("/api/email/view").json()["bloqueados"] == []


def test_view_lists_mail_already_read_apart(env):
    client, folder = _configured(env)
    day_file = folder / "dados" / f"{date.today().isoformat()}.json"
    day = json.loads(day_file.read_text(encoding="utf-8"))
    day["emails"][1]["lido"] = True
    day["resumos"] = {"todas": {"texto": "x", "gerado_em": "g", "ids": ["<1@m>"]}}
    day_file.write_text(json.dumps(day), encoding="utf-8")
    v = client.get("/api/email/view").json()
    assert [m["id"] for m in v["relevantes"]] == ["P:1"]
    assert [m["id"] for m in v["lidos"]] == ["P:2"]
    assert v["resumos"] == {"todas": {"texto": "x", "gerado_em": "g"}}


def test_view_by_account(env):
    client, _ = _configured(env)
    assert client.get("/api/email/view?conta=P").json()["contas"][0]["apelido"] == "P"


def test_add_rule_empty_value_400(env):
    client, _ = _configured(env)
    r = client.post("/api/email/filters/rules", json={"tipo": "bloqueio", "alvo": "palavra", "valor": "  "})
    assert r.status_code == 400


def test_add_rule_bad_type_422(env):
    client, _ = _configured(env)
    r = client.post("/api/email/filters/rules", json={"tipo": "x", "alvo": "palavra", "valor": "a"})
    assert r.status_code == 422


def test_delete_unknown_rule_404(env):
    client, _ = _configured(env)
    assert client.delete("/api/email/filters/rules/abcdef").status_code == 404


def test_limit_roundtrip_and_out_of_range(env):
    client, _ = _configured(env)
    assert client.put("/api/email/filters/limit", json={"limite": 75}).json()["limite"] == 75
    assert client.get("/api/email/view").json()["limite"] == 75
    assert client.put("/api/email/filters/limit", json={"limite": 101}).status_code == 422


def test_profile_roundtrip(env):
    client, folder = _configured(env)
    assert client.get("/api/email/profile").json() == {"texto": ""}
    assert client.put("/api/email/profile", json={"texto": "me importam prazos"}).status_code == 200
    assert client.get("/api/email/profile").json() == {"texto": "me importam prazos"}
    assert (folder / "perfil.txt").read_text(encoding="utf-8") == "me importam prazos"


def test_profile_too_long_422(env):
    client, _ = _configured(env)
    assert client.put("/api/email/profile", json={"texto": "x" * 4001}).status_code == 422


def test_refresh_passes_forcar(env, monkeypatch):
    client, _ = _configured(env)
    calls = []
    monkeypatch.setattr(am, "start_agent", lambda agent_id, auto=False, extra_args="": calls.append(
        (agent_id, extra_args)) or {"id": agent_id})
    assert client.post("/api/email/refresh").status_code == 200
    assert calls == [("mail", "--forcar")]


def test_rescore_passes_mode(env, monkeypatch):
    client, _ = _configured(env)
    calls = []
    monkeypatch.setattr(am, "start_agent", lambda agent_id, auto=False, extra_args="": calls.append(
        (agent_id, extra_args)) or {"id": agent_id})
    assert client.post("/api/email/rescore", json={"modo": "sem-nota"}).status_code == 200
    assert client.post("/api/email/rescore", json={"modo": "x"}).status_code == 422
    assert calls == [("mail", "--reavaliar sem-nota")]


def test_summary_streams_stdout(env):
    client, _ = _configured(env)
    r = client.post("/api/email/summary", json={"conta": "todas"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/plain")
    assert r.text.replace("\r\n", "\n") == "linha 1\nlinha 2\n"


def test_summary_reports_stderr_on_failure(env):
    client, folder = _configured(env)
    (folder / "resumo.py").write_text(textwrap.dedent(FAIL_RESUMO), encoding="utf-8")
    r = client.post("/api/email/summary", json={"conta": "todas"})
    assert "[erro] Nenhuma leitura disponível. Clique em Atualizar." in r.text


def test_unknown_format_409(env):
    client, folder = _configured(env)
    today = date.today().isoformat()
    day = _day(today)
    day["versao"] = 2
    (folder / "dados" / f"{today}.json").write_text(json.dumps(day), encoding="utf-8")
    r = client.get("/api/email/view")
    assert r.status_code == 409
    assert "Formato do arquivo de e-mails desconhecido" in r.json()["detail"]


def test_switching_agent_folder_reloads_emailcore(env, tmp_path):
    client, folder = _configured(env)
    client.get("/api/email/view")
    second_root = tmp_path / "second"
    second_root.mkdir()
    folder2 = _make_agent_folder(second_root, OK_RESUMO)
    (folder2 / "emailcore" / "view.py").write_text(
        (folder2 / "emailcore" / "view.py").read_text(encoding="utf-8") + "\nMARKER = 'second'\n",
        encoding="utf-8")
    am.create_agent("mail2", "E-mails 2", str(folder2), "email_agent.py")
    client.put("/api/email/config", json={"agent_id": "mail2"})
    client.get("/api/email/view")
    assert getattr(sys.modules["emailcore.view"], "MARKER", None) == "second"
