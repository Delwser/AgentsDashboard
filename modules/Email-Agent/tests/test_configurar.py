import pytest

import configurar
from emailcore.config import Account, load_accounts
from tests.test_imap_reader import FakeIMAP


def test_add_account_appends():
    accs = configurar.add_account([], "Pessoal", "a@gmail.com", "#7c9dff")
    assert accs == [Account("Pessoal", "a@gmail.com", "#7c9dff")]


def test_add_account_rejects_duplicate_alias():
    accs = [Account("Pessoal", "a@gmail.com", "#7c9dff")]
    with pytest.raises(ValueError):
        configurar.add_account(accs, "pessoal", "b@gmail.com", "#3dd68c")


@pytest.mark.parametrize("apelido,email", [("", "a@gmail.com"), ("  ", "a@gmail.com"),
                                           ("X" * 21, "a@gmail.com"), ("Ok", "sem-arroba"),
                                           ("Ok", "")])
def test_add_account_rejects_invalid_input(apelido, email):
    with pytest.raises(ValueError):
        configurar.add_account([], apelido, email, "#7c9dff")


def test_remove_account():
    accs = [Account("A", "a@gmail.com", "#1"), Account("B", "b@gmail.com", "#2")]
    assert configurar.remove_account(accs, "A") == [Account("B", "b@gmail.com", "#2")]
    with pytest.raises(ValueError):
        configurar.remove_account(accs, "Z")


def test_test_login_verifies_certificate_and_sets_timeout():
    from tests.test_imap_reader import _assert_verifying_tls_and_timeout
    fake = FakeIMAP({})
    configurar.test_login("a@gmail.com", "pw", imap_factory=fake)
    _assert_verifying_tls_and_timeout(fake.connect_kwargs)


def test_test_login_ok_and_failure():
    assert configurar.test_login("a@gmail.com", "pw", imap_factory=FakeIMAP({})) is None
    msg = configurar.test_login("a@gmail.com", "pw", imap_factory=FakeIMAP({}, fail_login=True))
    assert msg == "Falha de login — confira a senha de app"


def test_main_add_never_prints_password(tmp_path, monkeypatch, capsys):
    vault = {}
    answers = iter(["2", "Pessoal", "a@gmail.com", "", "0"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    monkeypatch.setattr(configurar, "getpass", lambda prompt="": "senha-super-secreta")
    monkeypatch.setattr(configurar, "test_login", lambda email, pw, **k: None)
    monkeypatch.setattr(configurar.credentials, "set_password", lambda e, p: vault.__setitem__(e, p))
    monkeypatch.setattr(configurar.credentials, "get_password", lambda e: vault.get(e))
    monkeypatch.setattr(configurar.credentials, "delete_password", lambda e: vault.pop(e, None))
    configurar.main(base=tmp_path)
    out = capsys.readouterr()
    assert "senha-super-secreta" not in out.out + out.err
    assert vault == {"a@gmail.com": "senha-super-secreta"}
    assert load_accounts(tmp_path) == [Account("Pessoal", "a@gmail.com", "#7c9dff")]


def test_main_add_with_failed_login_saves_nothing(tmp_path, monkeypatch, capsys):
    vault = {}
    answers = iter(["2", "Pessoal", "a@gmail.com", "", "0"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    monkeypatch.setattr(configurar, "getpass", lambda prompt="": "pw")
    monkeypatch.setattr(configurar, "test_login", lambda email, pw, **k: "Falha de login — confira a senha de app")
    monkeypatch.setattr(configurar.credentials, "set_password", lambda e, p: vault.__setitem__(e, p))
    configurar.main(base=tmp_path)
    assert vault == {}
    assert load_accounts(tmp_path) == []
    assert "Falha de login" in capsys.readouterr().out
