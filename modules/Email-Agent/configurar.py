"""Cadastro das contas Gmail. A senha de app vai direto para o Cofre do Windows.

Uso: venv\\Scripts\\python configurar.py
"""
from __future__ import annotations

import imaplib
import sys
from getpass import getpass
from pathlib import Path

from emailcore import credentials
from emailcore.config import BASE, Account, load_accounts, save_accounts
from emailcore.imap_reader import LoginError, connect

CORES = ["#7c9dff", "#3dd68c", "#f2b84b", "#ff6b6b", "#c792ea", "#5ccfe6"]
MAX_APELIDO = 20


def add_account(accounts: list[Account], apelido: str, email: str, cor: str) -> list[Account]:
    apelido, email = apelido.strip(), email.strip().lower()
    if not apelido:
        raise ValueError("O apelido não pode ficar vazio.")
    if len(apelido) > MAX_APELIDO:
        raise ValueError(f"O apelido pode ter no máximo {MAX_APELIDO} caracteres.")
    if any(a.apelido.casefold() == apelido.casefold() for a in accounts):
        raise ValueError(f"Já existe uma conta com o apelido {apelido!r}.")
    if "@" not in email or email.startswith("@") or email.endswith("@"):
        raise ValueError("E-mail inválido.")
    if any(a.email == email for a in accounts):
        raise ValueError(f"A conta {email} já está cadastrada.")
    return accounts + [Account(apelido, email, cor)]


def remove_account(accounts: list[Account], apelido: str) -> list[Account]:
    rest = [a for a in accounts if a.apelido.casefold() != apelido.strip().casefold()]
    if len(rest) == len(accounts):
        raise ValueError(f"Nenhuma conta com o apelido {apelido!r}.")
    return rest


def test_login(email: str, password: str, imap_factory=imaplib.IMAP4_SSL) -> str | None:
    """None when the login works; otherwise a message for the user."""
    try:
        conn = connect(imap_factory)
    except OSError as e:
        return f"Sem conexão com o Gmail ({e.__class__.__name__})."
    try:
        conn.login(email, password)
        return None
    except imaplib.IMAP4.error:
        return str(LoginError("Falha de login — confira a senha de app"))
    finally:
        try:
            conn.logout()
        except Exception:
            pass


test_login.__test__ = False  # not a pytest test, despite the name


def _list(accounts: list[Account]) -> None:
    if not accounts:
        print("Nenhuma conta cadastrada.")
    for a in accounts:
        status = "senha salva" if credentials.get_password(a.email) else "SEM SENHA"
        print(f"  {a.apelido:<{MAX_APELIDO}} {a.email:<35} {a.cor}  ({status})")


def _add(accounts: list[Account], base: Path) -> list[Account]:
    apelido = input("Apelido (ex.: Pessoal): ")
    email = input("E-mail Gmail: ")
    sugestao = CORES[len(accounts) % len(CORES)]
    cor = input(f"Cor [{sugestao}]: ").strip() or sugestao
    try:
        updated = add_account(accounts, apelido, email, cor)
    except ValueError as e:
        print(f"Erro: {e}")
        return accounts
    account = updated[-1]
    password = getpass("Senha de app (16 letras, não aparece na tela): ").replace(" ", "")
    print("Testando login…")
    problem = test_login(account.email, password)
    if problem:
        print(f"Não foi possível entrar: {problem}. Nada foi salvo.")
        return accounts
    credentials.set_password(account.email, password)
    save_accounts(updated, base)
    print(f"Conta {account.apelido} salva. A senha ficou no Cofre de Credenciais do Windows.")
    return updated


def _remove(accounts: list[Account], base: Path) -> list[Account]:
    apelido = input("Apelido da conta a remover: ")
    try:
        target = next(a for a in accounts if a.apelido.casefold() == apelido.strip().casefold())
        updated = remove_account(accounts, apelido)
    except (StopIteration, ValueError):
        print(f"Nenhuma conta com o apelido {apelido!r}.")
        return accounts
    credentials.delete_password(target.email)
    save_accounts(updated, base)
    print(f"Conta {target.apelido} removida (e a senha apagada do Cofre).")
    return updated


def _test_all(accounts: list[Account]) -> None:
    for a in accounts:
        password = credentials.get_password(a.email)
        if not password:
            print(f"  {a.apelido}: sem senha salva")
            continue
        problem = test_login(a.email, password)
        print(f"  {a.apelido}: {'ok' if problem is None else problem}")


def main(base: Path = BASE) -> None:
    accounts = load_accounts(base)
    actions = {"1": "Listar contas", "2": "Adicionar conta", "3": "Remover conta", "4": "Testar login de todas",
               "0": "Sair"}
    while True:
        print("\n== Email-Agent: contas ==")
        for key, label in actions.items():
            print(f"  {key}) {label}")
        choice = input("Escolha: ").strip()
        if choice == "1":
            _list(accounts)
        elif choice == "2":
            accounts = _add(accounts, base)
        elif choice == "3":
            accounts = _remove(accounts, base)
        elif choice == "4":
            _test_all(accounts)
        elif choice == "0":
            return
        else:
            print("Opção inválida.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print()
        sys.exit(0)
