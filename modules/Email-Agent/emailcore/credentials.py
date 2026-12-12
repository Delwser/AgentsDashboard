"""Senhas de app no Cofre de Credenciais do Windows (via keyring). Nunca em arquivo."""
from __future__ import annotations

SERVICE = "email-agent"


def _keyring():
    import keyring  # imported lazily: the dashboard imports emailcore without keyring installed
    return keyring


def get_password(email: str) -> str | None:
    return _keyring().get_password(SERVICE, email)


def set_password(email: str, password: str) -> None:
    _keyring().set_password(SERVICE, email, password)


def delete_password(email: str) -> None:
    kr = _keyring()
    try:
        kr.delete_password(SERVICE, email)
    except kr.errors.PasswordDeleteError:
        pass
