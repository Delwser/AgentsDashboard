"""Monta a lista exibida na aba E-mails a partir do arquivo do dia e dos filtros."""
from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import quote

from .filters import classify

VIEW_VERSION = 1


class UnknownFormat(ValueError):
    pass


def gmail_link(account_email: str, message_id: str | None) -> str | None:
    if not message_id:
        return None
    return (f"https://mail.google.com/mail/?authuser={quote(account_email, safe='')}"
            f"#search/rfc822msgid%3A{quote(message_id, safe='')}")


def _empty(filters: dict) -> dict:
    return {"vazio": True, "data": None, "inicio": None, "fim": None, "ia": False, "contas": [],
            "limite": filters.get("limite", 60), "prioridade": [], "relevantes": [], "outros": [],
            "lidos": [], "bloqueados": [], "resumos": {}, "sem_nota": 0}


def _date_key(m: dict) -> float:
    """Seconds since the epoch, so dates with different UTC offsets sort correctly."""
    value = m.get("data")
    if not value:
        return float("-inf")
    try:
        d = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return float("-inf")
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


GMAIL_PREFIX = "https://mail.google.com/"


def _summary_for_view(summary: dict) -> dict:
    """Text, time and the Gmail link of each listed e-mail; the reported ids stay in the file."""
    out = {"texto": summary.get("texto"), "gerado_em": summary.get("gerado_em")}
    if "itens" in summary:
        out["itens"] = [{"n": i["n"], "link": i["link"]} for i in summary.get("itens") or []
                        if isinstance(i, dict) and isinstance(i.get("n"), int)
                        and isinstance(i.get("link"), str) and i["link"].startswith(GMAIL_PREFIX)]
    return out


def build_view(day: dict | None, filters: dict, conta: str | None = None) -> dict:
    if day is None:
        return _empty(filters)
    if day.get("versao") != VIEW_VERSION:
        raise UnknownFormat(f"versão {day.get('versao')!r}")

    limite = filters.get("limite", 60)
    rules = filters.get("regras", [])
    contas = [c for c in day.get("contas", []) if conta is None or c.get("apelido") == conta]
    by_alias = {c.get("apelido"): c for c in day.get("contas", [])}

    prioridade, relevantes, outros, lidos, bloqueados = [], [], [], [], []
    sem_nota = 0
    for original in day.get("emails", []):
        if conta is not None and original.get("conta") != conta:
            continue
        acc = by_alias.get(original.get("conta"), {})
        m = {**original, "cor": acc.get("cor"),
             "link": gmail_link(acc.get("email", ""), original.get("message_id"))}
        kind = classify(m, rules)
        if kind == "bloqueio":
            bloqueados.append(m)
            continue
        if m.get("lido"):  # already read in Gmail: listed apart, never scored or summarized
            lidos.append(m)
            continue
        if m.get("nota") is None:
            sem_nota += 1
        if kind == "prioridade":
            prioridade.append(m)
        elif m.get("nota") is not None and m["nota"] >= limite:
            relevantes.append(m)
        else:
            outros.append(m)

    prioridade.sort(key=_date_key, reverse=True)
    bloqueados.sort(key=_date_key, reverse=True)
    lidos.sort(key=_date_key, reverse=True)
    relevantes.sort(key=_date_key, reverse=True)
    relevantes.sort(key=lambda m: m["nota"], reverse=True)  # stable: date desc within same score
    outros.sort(key=_date_key, reverse=True)
    outros.sort(key=lambda m: (m.get("nota") is not None, m.get("nota") or 0), reverse=True)

    # Only the text goes to the dashboard; the list of reported e-mails stays in the file.
    resumos = {k: _summary_for_view(v) for k, v in (day.get("resumos") or {}).items()
               if isinstance(v, dict) and (conta is None or k == conta)}

    return {"vazio": False, "data": day.get("data"), "inicio": day.get("inicio"), "fim": day.get("fim"),
            "ia": day.get("ia", False), "contas": contas, "limite": limite, "prioridade": prioridade,
            "relevantes": relevantes, "outros": outros, "lidos": lidos, "bloqueados": bloqueados,
            "resumos": resumos,
            "sem_nota": sem_nota}
