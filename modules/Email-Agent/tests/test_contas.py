import io
import json
import subprocess
import sys

import pytest

import configurar
import contas
from emailcore import credentials
from emailcore.config import BASE, load_accounts

SENHA = "abcd efgh ijkl mnop"
CONTA = {"acao": "adicionar", "apelido": "Pessoal", "email": "A@gmail.com", "cor": "#3dd68c", "senha": SENHA}


@pytest.fixture
def cofre(monkeypatch):
    """Cofre e Gmail falsos: nada sai daqui."""
    guardadas, tentativas = {}, []
    monkeypatch.setattr(credentials, "set_password", guardadas.__setitem__)
    monkeypatch.setattr(credentials, "get_password", guardadas.get)
    monkeypatch.setattr(credentials, "delete_password", lambda e: guardadas.pop(e, None))
    monkeypatch.setattr(configurar, "test_login", lambda e, s: tentativas.append((e, s)))
    guardadas_e_tentativas = type("C", (), {"senhas": guardadas, "tentativas": tentativas})
    return guardadas_e_tentativas


def test_add_checks_the_login_and_saves(cofre, tmp_path):
    assert contas.executar(CONTA, tmp_path) == {"ok": True}
    assert cofre.tentativas == [("a@gmail.com", "abcdefghijklmnop")]
    assert cofre.senhas == {"a@gmail.com": "abcdefghijklmnop"}
    assert [(a.apelido, a.email, a.cor) for a in load_accounts(tmp_path)] == [("Pessoal", "a@gmail.com", "#3dd68c")]
    assert "abcd" not in (tmp_path / "accounts.json").read_text("utf-8")


def test_bad_login_saves_nothing(cofre, tmp_path, monkeypatch):
    monkeypatch.setattr(configurar, "test_login", lambda e, s: "Falha de login — confira a senha de app")
    r = contas.executar(CONTA, tmp_path)
    assert r == {"ok": False, "erro": "Falha de login — confira a senha de app"}
    assert cofre.senhas == {} and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("mudanca,trecho", [
    ({"apelido": "PESSOAL", "email": "b@gmail.com"}, "apelido"), ({"apelido": "Outra"}, "cadastrada"),
    ({"apelido": " "}, "vazio"), ({"apelido": "Outra", "email": "x"}, "inválido"),
    ({"apelido": "Outra", "email": "b@gmail.com", "senha": "  "}, "senha"),
    ({"apelido": "Outra", "email": "b@gmail.com", "cor": "red;x"}, "Cor"),
])
def test_refused_before_trying_to_log_in(cofre, tmp_path, mudanca, trecho):
    contas.executar(CONTA, tmp_path)
    cofre.tentativas.clear()
    r = contas.executar({**CONTA, **mudanca}, tmp_path)
    assert not r["ok"] and trecho in r["erro"] and SENHA not in r["erro"]
    assert cofre.tentativas == [] and len(load_accounts(tmp_path)) == 1


def test_no_color_gets_one(cofre, tmp_path):
    contas.executar({**CONTA, "cor": ""}, tmp_path)
    assert load_accounts(tmp_path)[0].cor == configurar.CORES[0]


def test_remove(cofre, tmp_path):
    contas.executar(CONTA, tmp_path)
    assert contas.executar({"acao": "remover", "apelido": "pessoal"}, tmp_path) == {"ok": True}
    assert cofre.senhas == {} and load_accounts(tmp_path) == []
    assert not contas.executar({"acao": "remover", "apelido": "pessoal"}, tmp_path)["ok"]


def test_damaged_accounts_file_is_not_overwritten(cofre, tmp_path):
    (tmp_path / "accounts.json").write_text("[{", "utf-8")
    r = contas.executar(CONTA, tmp_path)
    assert not r["ok"] and "accounts.json" in r["erro"]
    assert (tmp_path / "accounts.json").read_text("utf-8") == "[{" and cofre.senhas == {}


def test_password_does_not_stay_behind_if_the_file_can_not_be_saved(cofre, tmp_path, monkeypatch):
    monkeypatch.setattr(contas, "save_accounts", lambda *a: (_ for _ in ()).throw(PermissionError("x")))
    r = contas.executar(CONTA, tmp_path)
    assert not r["ok"] and cofre.senhas == {}


@pytest.mark.parametrize("entrada", ["", "não é json", "[]", '{"acao": "outra"}', '{"acao": "adicionar"}',
                                     '{"acao": "adicionar", "apelido": 3, "email": null, "senha": "segredo"}'])
def test_invalid_input_through_the_real_program(entrada):
    r = subprocess.run([sys.executable, str(BASE / "contas.py")], input=entrada.encode("utf-8"), capture_output=True)
    resposta = json.loads(r.stdout)
    assert resposta["ok"] is False and resposta["erro"]
    assert b"segredo" not in r.stdout + r.stderr


def test_accents_survive_whatever_the_console_encoding(cofre, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(contas, "BASE", tmp_path)
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(json.dumps({**CONTA, "apelido": "João"},
                                                                              ensure_ascii=False).encode("utf-8")), "cp850"))
    contas.main()
    assert json.loads(capsys.readouterr().out) == {"ok": True}
    assert load_accounts(tmp_path)[0].apelido == "João"
