"""Busca as cotações e guarda. Quem falha fica com o último valor e um aviso."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from . import clock, config, sources, store

OFFLINE = "A consulta à B3 falhou. Este é o último valor conhecido."
NOTHING_YET = "A consulta à B3 falhou. O agente tenta de novo em alguns minutos."
UNKNOWN = "Nem a B3 nem o Yahoo têm cotação para este código."


def fetch(code: str, old: dict, at: datetime, b3=sources.b3, yahoo=sources.yahoo) -> dict:
    """O registro novo do ativo. `old` é o guardado ({} se não há)."""
    new = dict(old)
    today, offline = at.date().isoformat(), False
    try:
        quote = b3(code)
    except sources.Offline:
        quote, offline = None, True

    history = None
    if quote is None or old.get("historico_em") != today or "proventos" not in old:  # guardado pela versão 1.0
        try:
            history = yahoo(code)
        except sources.Offline:
            offline = True
    if history and history.pontos:
        new.update(historico=history.pontos, historico_em=today, proventos=history.proventos)
    if quote is None and history and history.quote:
        # O Yahoo pode estar um dia atrás do que a B3 já tinha dito.
        if not old.get("preco") or (old.get("pregao") or "") < history.quote.pregao:
            quote = history.quote

    if quote is not None:
        long_name = history.quote.nome if history and history.quote else old.get("nome")
        new.update(nome=long_name or quote.nome, preco=quote.preco, percentual=quote.percentual,
                   anterior=round(quote.preco / (1 + quote.percentual / 100), 2), fonte=quote.fonte,
                   pregao=quote.pregao or old.get("pregao"), buscado=at.isoformat(timespec="seconds"), erro=None)
    elif offline:
        new["erro"] = OFFLINE if old.get("preco") else NOTHING_YET
    elif old.get("preco"):  # sem negócio novo: o que está guardado continua sendo o último
        new.update(buscado=at.isoformat(timespec="seconds"), erro=None)
    else:
        new.update(buscado=at.isoformat(timespec="seconds"), erro=UNKNOWN)  # respondido: não insiste fora do pregão
    return new


def refresh(base: Path = config.BASE, codes: list[str] | None = None, at: datetime | None = None, fetch=fetch) -> dict:
    """Busca todos os ativos da lista, ou só `codes`. Devolve {código: registro}."""
    at = at or clock.now()
    whole = codes is None
    codes = config.load(base).ativos if whole else codes
    saved = store.load(base)["ativos"]
    with ThreadPoolExecutor(max_workers=6) as pool:
        found = dict(zip(codes, pool.map(lambda c: fetch(c, saved.get(c, {}), at), codes)))

    def change(data: dict) -> None:
        for code, new in found.items():
            # painel e agente podem buscar juntos: vale a resposta mais nova
            before = store.when(data["ativos"].get(code, {}).get("buscado"))
            if not (new.get("erro") and before and before >= at):
                data["ativos"][code] = new
        try:
            keep = set(config.load(base).ativos) | (set() if whole else set(codes))
        except config.ConfigError:
            return
        data["ativos"] = {c: v for c, v in data["ativos"].items() if c in keep}

    store.update(base, change)
    return found


def known(code: str, at: datetime | None = None, fetch=fetch) -> dict:
    """Confere se o código existe, para a página. ConfigError se não; Offline se não deu para saber."""
    record = fetch(code, {}, at or clock.now())
    if record.get("preco"):
        return record
    if record["erro"] == NOTHING_YET:
        raise sources.Offline("Não deu para conferir o código: a B3 e o Yahoo não responderam. Tente de novo.")
    raise config.ConfigError(f"Não há cotação para {code} na B3. Confira o código.")


def include(code: str, base: Path = config.BASE, at: datetime | None = None, fetch=fetch) -> str:
    """Põe um ativo na lista, já com a cotação, depois de conferir se ele existe."""
    code = config.normalize(code)
    if code in config.load(base).ativos:
        raise config.ConfigError(f"{code} já está na lista.")
    record = known(code, at, fetch)
    config.add(code, base)
    store.update(base, lambda data: data["ativos"].__setitem__(code, record))
    return code
