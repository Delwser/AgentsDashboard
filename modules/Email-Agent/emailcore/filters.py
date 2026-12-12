"""Regras de prioridade e bloqueio. Uma única implementação, usada pelo agente e pelo painel."""
from __future__ import annotations

import unicodedata


def normalize(s: str | None) -> str:
    if not s:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(s).casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c)).strip()


def _sender_matches(value: str, sender: str) -> bool:
    if not sender:
        return False
    if value.startswith("@"):
        domain = value[1:]
        sender_domain = sender.rpartition("@")[2]
        return bool(domain) and (sender_domain == domain or sender_domain.endswith("." + domain))
    return sender == value


def match_rule(rule: dict, mail: dict) -> bool:
    if rule.get("conta") not in (None, "") and rule.get("conta") != mail.get("conta"):
        return False
    value = normalize(rule.get("valor"))
    if not value:
        return False
    if rule.get("alvo") == "remetente":
        return _sender_matches(value, normalize(mail.get("de_email")))
    if rule.get("alvo") == "palavra":
        return value in normalize(mail.get("assunto")) or value in normalize(mail.get("de_nome"))
    return False


def classify(mail: dict, rules: list[dict]) -> str | None:
    """'bloqueio' wins over 'prioridade'; None when no rule matches."""
    matched = {r.get("tipo") for r in rules if match_rule(r, mail)}
    if "bloqueio" in matched:
        return "bloqueio"
    if "prioridade" in matched:
        return "prioridade"
    return None
