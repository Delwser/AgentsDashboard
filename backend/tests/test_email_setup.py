"""Gmail accounts from the screen, and the e-mail agent that comes with the program.
The agent here is a fake one that only records what it receives: no account, no vault, no internet."""
import json
import textwrap

import pytest
from fastapi.testclient import TestClient

import agent_manager as am
import email_bridge as eb
import email_setup as es
import main
import paths
import program

c = TestClient(main.app, base_url="http://localhost")
SENHA = "segredo-da-pessoa"
CONTA = {"apelido": "João", "email": "a@gmail.com", "cor": "#3dd68c", "senha": SENHA}

FAKE = textwrap.dedent("""
    import json, sys
    from pathlib import Path
    here = Path(__file__).parent
    raw = sys.stdin.buffer.read().decode("utf-8")
    (here / "argv.txt").write_text(repr(sys.argv), "utf-8")
    (here / "stdin.txt").write_text(raw, "utf-8")
    p = json.loads(raw)
    if p["apelido"] == "quebra":
        raise RuntimeError("deu ruim com " + p["senha"])
    if p["apelido"] == "ruim":
        print(json.dumps({"ok": False, "erro": "Falha de login — confira a senha de app"})); sys.exit()
    f = here / "accounts.json"
    contas = json.loads(f.read_text("utf-8")) if f.exists() else []
    if p["acao"] == "adicionar":
        contas.append({k: p[k] for k in ("apelido", "email", "cor")})
    else:
        contas = [x for x in contas if x["apelido"] != p["apelido"]]
    f.write_text(json.dumps(contas), "utf-8")
    print(json.dumps({"ok": True}))
""")


def make_agent(folder, accounts_script=True):
    (folder / "emailcore").mkdir(parents=True)
    (folder / "emailcore" / "view.py").write_text("V = 1\n", "utf-8")
    (folder / "email_agent.py").write_text("print('li')\n", "utf-8")
    if accounts_script:
        (folder / "contas.py").write_text(FAKE, "utf-8")
    return folder


@pytest.fixture
def data(tmp_path, monkeypatch):
    d = tmp_path / "dados é"
    d.mkdir()
    monkeypatch.setattr(paths, "DATA", d)
    monkeypatch.setattr(eb, "CONFIG_FILE", tmp_path / "email.json")
    return d


@pytest.fixture
def agent(tmp_path, data):
    folder = make_agent(tmp_path / "Email Agent ç")
    aid, _ = es.register(folder, start_with_panel=False)
    return folder, aid


# ── accounts ──

def test_password_only_travels_through_stdin(agent, capfd):
    folder, _ = agent
    r = c.post("/api/email/accounts", json=CONTA)
    assert r.status_code == 201
    assert json.loads((folder / "stdin.txt").read_text("utf-8")) == {"acao": "adicionar", **CONTA}
    for f in folder.iterdir():
        if f.is_file() and f.name != "stdin.txt":
            assert SENHA not in f.read_text("utf-8", errors="replace"), f.name
    out, err = capfd.readouterr()
    assert SENHA not in out + err + r.text


def test_problem_told_by_the_agent_reaches_the_person(agent):
    r = c.post("/api/email/accounts", json={**CONTA, "apelido": "ruim"})
    assert r.status_code == 400 and r.json()["detail"] == "Falha de login — confira a senha de app"


def test_agent_that_breaks_does_not_leak_the_password(agent, capfd):
    r = c.post("/api/email/accounts", json={**CONTA, "apelido": "quebra"})
    out, err = capfd.readouterr()
    assert r.status_code == 400 and SENHA not in r.text + out + err


@pytest.mark.parametrize("body", [
    {**CONTA, "apelido": ""}, {k: v for k, v in CONTA.items() if k != "email"}, {**CONTA, "senha": [SENHA]},
    {**CONTA, "cor": 3}, {"tudo": CONTA}, {**CONTA, "apelido": "x" * 500}, {**CONTA, "senha": SENHA * 50},
])
def test_invalid_field_does_not_echo_the_password(agent, body):
    r = c.post("/api/email/accounts", json=body)
    assert 400 <= r.status_code < 500 and SENHA not in r.text
    assert not (agent[0] / "accounts.json").exists()


def test_broken_body_does_not_echo_the_password(agent):
    r = c.post("/api/email/accounts", content='{"senha": "' + SENHA, headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and SENHA not in r.text


def test_other_validation_errors_still_say_what_is_wrong():
    r = c.post("/api/tasks", json={})
    assert r.status_code == 422 and r.json()["detail"][0]["msg"] and r.json()["detail"][0]["loc"] == ["body", "title"]


def test_remove(agent):
    folder, _ = agent
    c.post("/api/email/accounts", json={**CONTA, "apelido": "a/b ç"})
    assert c.delete("/api/email/accounts/a%2Fb%20%C3%A7").status_code == 204
    assert json.loads((folder / "accounts.json").read_text("utf-8")) == []


def test_old_agent_folder_shows_the_old_way(tmp_path, data):
    assert c.get("/api/email/config").json() == {"agent_id": None, "accounts_ui": False}
    aid, _ = es.register(make_agent(tmp_path / "antigo", accounts_script=False))
    assert c.get("/api/email/config").json() == {"agent_id": aid, "accounts_ui": False}
    assert c.post("/api/email/accounts", json=CONTA).status_code == 409


def test_config_says_when_accounts_can_be_managed(agent):
    assert c.get("/api/email/config").json()["accounts_ui"] is True


# ── the agent that comes with the program ──

@pytest.fixture
def source(tmp_path):
    return make_agent(tmp_path / "programa" / "email-agent")


def test_seed_registers_once(source, data):
    es.seed(source)
    (a,) = am.list_agents()
    assert (a["name"], a["start_with_panel"], a["folder"]) == ("Email-agent", False, str(data / "email-agent"))
    assert eb.get_config()["agent_id"] == a["id"]
    am.delete_agent(a["id"])
    es.seed(source)
    assert am.list_agents() == []


def test_seed_updates_code_and_keeps_user_files(source, data):
    es.seed(source)
    folder = data / "email-agent"
    mine = {"accounts.json": "[1]", "filtros.json": "{2}", "perfil.txt": "ç", "config.json": "{}", "dados/2026-12-22.json": "3"}
    (folder / "dados").mkdir()
    for name, text in mine.items():
        (folder / name).write_text(text, "utf-8")
        (source / name).parent.mkdir(exist_ok=True)
        (source / name).write_text("de outra pessoa", "utf-8")
    (source / "emailcore" / "view.py").write_text("V = 2\n", "utf-8")
    untouched = (folder / "email_agent.py").stat().st_mtime_ns
    es.seed(source)
    assert {n: (folder / n).read_text("utf-8") for n in mine} == mine
    assert (folder / "emailcore" / "view.py").read_text() == "V = 2\n"
    assert (folder / "email_agent.py").stat().st_mtime_ns == untouched


def test_seed_does_not_replace_an_agent_already_chosen(source, tmp_path, data):
    aid, _ = es.register(make_agent(tmp_path / "meu"))
    es.seed(source)
    assert eb.get_config()["agent_id"] == aid


def test_seed_without_the_folder_does_nothing(tmp_path, data):
    es.seed(tmp_path / "nada")
    assert am.list_agents() == [] and not program.settings()["email_seeded"]


def test_first_account_turns_autostart_on(source, data):
    es.seed(source)
    aid = eb.get_config()["agent_id"]
    c.post("/api/email/accounts", json={**CONTA, "apelido": "ruim"})
    assert am.get_agent(aid)["start_with_panel"] is False  # it did not get in
    c.post("/api/email/accounts", json=CONTA)
    assert am.get_agent(aid)["start_with_panel"] is True
    am.update_agent(aid, start_with_panel=False)  # the person's choice from now on
    c.post("/api/email/accounts", json={**CONTA, "apelido": "Outra"})
    assert am.get_agent(aid)["start_with_panel"] is False


def test_browser_mode_never_changes_autostart(agent):
    c.post("/api/email/accounts", json=CONTA)
    assert am.get_agent(agent[1])["start_with_panel"] is False


def test_forget_passwords_only_of_the_programs_own_agent(source, data, tmp_path):
    other = make_agent(tmp_path / "do navegador")
    (other / "accounts.json").write_text(json.dumps([CONTA]), "utf-8")
    es.register(other)
    es.seed(source)
    folder = data / "email-agent"
    (folder / "accounts.json").write_text(json.dumps([{**CONTA, "apelido": n} for n in ("A", "B")]), "utf-8")
    es.forget_passwords()
    assert json.loads((folder / "accounts.json").read_text("utf-8")) == []
    assert not (other / "stdin.txt").exists()


def test_forget_passwords_without_accounts(data):
    es.forget_passwords()
