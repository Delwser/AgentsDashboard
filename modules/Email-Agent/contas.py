"""Adiciona ou remove uma conta sem perguntas no console: quem chama é a tela do painel.

Entrada (stdin, JSON): {"acao": "adicionar", "apelido", "email", "cor", "senha"} ou {"acao": "remover", "apelido"}
Saída (stdout, JSON):  {"ok": true} ou {"ok": false, "erro": "..."}

A senha só chega pela entrada e só vai para o Cofre do Windows: nunca por argumento, arquivo ou mensagem.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import configurar
from emailcore import credentials
from emailcore.config import BASE, load_accounts, save_accounts


def _contas(base: Path) -> list:
    arquivo = Path(base) / "accounts.json"
    if arquivo.exists():
        try:
            json.loads(arquivo.read_text("utf-8"))
        except ValueError:  # load_accounts would call it empty, and saving would lose the others
            raise ValueError("O arquivo accounts.json está danificado. Nada foi mudado.") from None
    return load_accounts(base)


def _texto(pedido: dict, campo: str) -> str:
    valor = pedido.get(campo, "")
    if not isinstance(valor, str):
        raise ValueError(f"Campo inválido: {campo}.")
    return valor


def _adicionar(pedido: dict, base: Path) -> None:
    contas = _contas(base)
    cor = _texto(pedido, "cor").strip() or configurar.CORES[len(contas) % len(configurar.CORES)]
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", cor):
        raise ValueError("Cor inválida.")
    novas = configurar.add_account(contas, _texto(pedido, "apelido"), _texto(pedido, "email"), cor)
    senha = "".join(_texto(pedido, "senha").split())  # o Google mostra a senha de app em 4 grupos
    if not senha:
        raise ValueError("Informe a senha de app.")
    email = novas[-1].email
    problema = configurar.test_login(email, senha)
    if problema:
        raise ValueError(problema)
    credentials.set_password(email, senha)
    try:
        save_accounts(novas, base)
    except OSError:
        credentials.delete_password(email)
        raise


def _remover(pedido: dict, base: Path) -> None:
    contas, apelido = _contas(base), _texto(pedido, "apelido")
    restantes = configurar.remove_account(contas, apelido)
    alvo = next(a for a in contas if a not in restantes)
    credentials.delete_password(alvo.email)
    save_accounts(restantes, base)


def executar(pedido, base: Path = BASE) -> dict:
    acao = {"adicionar": _adicionar, "remover": _remover}.get(pedido.get("acao") if isinstance(pedido, dict) else None)
    if not acao:
        return {"ok": False, "erro": "Pedido inválido."}
    try:
        acao(pedido, base)
    except ValueError as e:
        return {"ok": False, "erro": str(e)}
    except Exception as e:  # noqa: BLE001 - only the kind of error: its text could carry what was typed
        return {"ok": False, "erro": f"Não foi possível salvar ({type(e).__name__})."}
    return {"ok": True}


def main() -> None:
    try:
        pedido = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except ValueError:
        pedido = None
    print(json.dumps(executar(pedido, BASE)))  # plain ASCII: survives any console encoding


if __name__ == "__main__":
    main()
