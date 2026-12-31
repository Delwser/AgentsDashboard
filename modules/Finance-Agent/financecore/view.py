"""O que a página Finanças mostra, pronto: lista em ordem, contagem e avisos."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from . import clock, config, store


def _row(code: str, r: dict, at: datetime, minutes: int) -> dict:
    price, percent = r.get("preco"), r.get("percentual")
    row = {"codigo": code, "nome": r.get("nome") or "", "preco": price, "erro": r.get("erro"), "fonte": r.get("fonte"),
           "pregao": r.get("pregao"), "buscado": r.get("buscado"), "mudanca": None, "percentual": None, "sentido": None,
           "percentual_30d": None, "historico": [], "desatualizado": False}
    if not price:
        return row
    change = round(price - r["anterior"], 2)
    row.update(mudanca=change, percentual=round(percent, 2), sentido=direction(change),
               desatualizado=clock.stale(at, store.when(r.get("buscado")), minutes))
    points = [p[1] for p in r.get("historico") or [] if p[0] < (r.get("pregao") or "9999")] + [price]
    if len(points) >= 2:
        row.update(historico=points, percentual_30d=round((price / points[0] - 1) * 100, 2))
    return row


def direction(change: float) -> str:
    return "subiu" if change > 0 else "caiu" if change < 0 else "igual"


def build(base: Path = config.BASE, at: datetime | None = None) -> dict:
    at = at or clock.now()
    saved = store.load(base)["ativos"]
    try:
        settings, problem = config.load(base), None
    except config.ConfigError as e:
        # arquivo com erro de escrita: mostra o que já se sabia e diz o que consertar
        settings, problem = config.Settings(list(saved), config.DEFAULT["intervalo_minutos"], []), str(e)
    if settings.ignorados:
        problem = "Não parecem códigos da B3 e foram ignorados: " + ", ".join(settings.ignorados) + "."
    rows = [_row(c, saved.get(c, {}), at, settings.intervalo) for c in settings.ativos]
    rows.sort(key=lambda r: (r["percentual"] is None, -(r["percentual"] or 0), r["codigo"]))
    count = {k: sum(r["sentido"] == k for r in rows) for k in ("subiu", "caiu", "igual")}
    return {"ativos": rows, "resumo": count, "problema": problem, "aberto": clock.is_open(at),
            "atualizado": max((r["buscado"] for r in rows if r["preco"]), default=None),
            "pregao": max((r["pregao"] for r in rows if r["pregao"]), default=None),
            "hoje": at.date().isoformat(), "intervalo": settings.intervalo, "arquivo": str(config.path(base))}
