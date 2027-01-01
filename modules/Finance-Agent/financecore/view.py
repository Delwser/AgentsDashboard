"""O que a página Finanças mostra, pronto: lista em ordem, contagem, o que a pessoa tem e avisos.

Os proventos são uma estimativa: o que cada cota pagou × as cotas de hoje. A data é a "ex" (quem compra
a partir dela não recebe aquele provento), não a do pagamento, e o valor é bruto.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from . import clock, config, store


def _owned(row: dict, amount: int, paid, at: datetime) -> dict:
    """Cotas, valor e proventos. None = não dá para saber; 0 = não pagou no período."""
    if paid is not None:
        year_ago = (at.date() - timedelta(days=365)).isoformat()
        paid = [p for p in paid if p[0] > year_ago]
    last, year = (paid[-1] if paid else None), (sum(p[1] for p in paid) if paid is not None else None)

    def times(value):
        return None if value is None or not amount else round(value * amount, 2)

    return {"quantidade": amount or None, "valor": times(row["preco"]), "valor_dia": times(row["mudanca"]),
            "provento_cota": last and last[1], "provento_em": last and last[0], "provento_12m_cota": None if year is None else round(year, 6),
            "provento": times(0 if last is None and paid is not None else last and last[1]), "provento_12m": times(year)}


def _total(rows: list[dict]) -> dict | None:
    """Soma do que a pessoa tem; None se ela ainda não pôs nenhuma quantidade."""
    own = [r for r in rows if r["quantidade"]]
    if not own:
        return None
    out = {k: round(sum(r[k] or 0 for r in own), 2) for k in ("valor", "valor_dia", "provento", "provento_12m")}
    return {**out, "ativos": len(own), "sem_quantidade": len(rows) - len(own),
            "sem_preco": sum(r["valor"] is None for r in own), "sem_proventos": sum(r["provento_12m"] is None for r in own)}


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
    if settings.sem_quantidade:
        problem = " ".join(filter(None, [problem, "A quantidade precisa ser um número inteiro em: "
                                         + ", ".join(settings.sem_quantidade) + "."]))
    rows = [_row(c, saved.get(c, {}), at, settings.intervalo) for c in settings.ativos]
    for row in rows:
        row.update(_owned(row, settings.quantidades.get(row["codigo"], 0), saved.get(row["codigo"], {}).get("proventos"), at))
    rows.sort(key=lambda r: (r["percentual"] is None, -(r["percentual"] or 0), r["codigo"]))
    count = {k: sum(r["sentido"] == k for r in rows) for k in ("subiu", "caiu", "igual")}
    return {"ativos": rows, "resumo": count, "total": _total(rows), "problema": problem, "aberto": clock.is_open(at),
            "atualizado": max((r["buscado"] for r in rows if r["preco"]), default=None),
            "pregao": max((r["pregao"] for r in rows if r["pregao"]), default=None),
            "hoje": at.date().isoformat(), "intervalo": settings.intervalo, "arquivo": str(config.path(base))}
