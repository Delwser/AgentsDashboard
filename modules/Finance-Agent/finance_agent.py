"""Acompanha os ativos de ativos.json e guarda as cotações para a página Finanças do AgentsDashboard.

Uso:
  python finance_agent.py              fica rodando: a cada 5 min no pregão, e quando a lista muda
  python finance_agent.py --uma-vez    busca agora, mostra e termina
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

from financecore import clock, config, store, view
from financecore.refresh import refresh

TICK_S = 2
ARROW = {"subiu": "▲", "caiu": "▼", "igual": "="}


def _say(text: str) -> None:
    print(text, flush=True)


def brl(value: float) -> str:
    return "R$ " + f"{value:,.2f}".translate(str.maketrans(",.", ".,"))


def percent(value: float) -> str:
    return f"{value:+.2f}%".replace(".", ",")


def report(base: Path, at: datetime, said: dict) -> None:
    """Uma linha de resumo e uma por ativo que mudou desde a última vez."""
    v = view.build(base, at)
    r = v["resumo"]
    _say(f"{at:%H:%M}  {r['subiu']} subiu, {r['caiu']} caiu, {r['igual']} igual")
    for a in v["ativos"]:
        line = a["erro"] or ""
        if a["preco"]:
            line = f"{brl(a['preco'])}  {ARROW[a['sentido']]} {percent(a['percentual'])}" + (f"  ({line})" if line else "")
        if said.get(a["codigo"]) != line:
            said[a["codigo"]] = line
            _say(f"  {a['codigo']:<7} {line}")
    if v["problema"]:
        _say(f"  Aviso: {v['problema']}")


def _mark(base: Path):
    try:
        return config.path(base).stat().st_mtime_ns
    except OSError:
        return None


def oldest_ok(base: Path) -> datetime | None:
    """A busca boa mais antiga entre os ativos da lista; None se algum nunca teve."""
    saved = store.load(base)["ativos"]
    times = [store.when(saved.get(c, {}).get("buscado")) for c in config.load(base).ativos]
    return None if None in times else min(times, default=None)


def loop(base: Path = config.BASE, now=clock.now, sleep=time.sleep, refresh=refresh, forever=lambda: True) -> None:
    said, seen, last_try, problem = {}, object(), None, None
    while forever():
        try:
            mark, at = _mark(base), now()
            settings = config.load(base)
            problem = None
            if mark != seen or (settings.ativos and clock.due(at, oldest_ok(base), last_try, settings.intervalo)):
                last_try = at
                refresh(base, at=at)
                seen = mark
                report(base, at, said)
        except config.ConfigError as e:
            if str(e) != problem:  # uma vez só; a página mostra o mesmo aviso
                problem = str(e)
                _say(f"Aviso: {e}")
        except OSError as e:  # disco cheio, arquivo preso: tenta de novo na próxima volta
            _say(f"Aviso: não deu para gravar as cotações ({e.__class__.__name__}).")
            sleep(30)
        sleep(TICK_S)


def main(argv: list[str], base: Path = config.BASE) -> int:
    p = argparse.ArgumentParser(description="Cotações dos ativos de ativos.json")
    p.add_argument("--uma-vez", action="store_true", help="busca agora, mostra e termina")
    a = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    config.ensure(base)
    if a.uma_vez:
        try:
            refresh(base)
        except config.ConfigError as e:
            _say(str(e))
            return 1
        report(base, clock.now(), {})
        return 0
    _say(f"Acompanhando os ativos de {config.path(base)}")
    loop(base)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(0)
