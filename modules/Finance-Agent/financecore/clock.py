"""Quando a bolsa está aberta e quando vale a pena buscar de novo. Sempre no horário de Brasília."""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone

BRT = timezone(timedelta(hours=-3))  # sem horário de verão desde 2019
OPEN, CLOSE = time(10, 0), time(18, 30)
RETRY = 10  # minutos, depois de uma busca que falhou


def now() -> datetime:
    return datetime.now(BRT)


def is_open(at: datetime) -> bool:
    """Dia útil no horário do pregão. Feriado conta como aberto: buscar à toa não faz mal."""
    return at.weekday() < 5 and OPEN <= at.time() < CLOSE


def last_close(at: datetime) -> datetime:
    day = at.replace(hour=CLOSE.hour, minute=CLOSE.minute, second=0, microsecond=0)
    if day > at:
        day -= timedelta(days=1)
    while day.weekday() > 4:
        day -= timedelta(days=1)
    return day


def due(at: datetime, last_ok: datetime | None, last_try: datetime | None, minutes: int) -> bool:
    failed = last_try and (last_ok is None or last_ok < last_try.replace(microsecond=0))
    if last_try and at - last_try < timedelta(minutes=min(minutes, RETRY) if failed else minutes):
        return False
    return is_open(at) or last_ok is None or last_ok < last_close(at)


def stale(at: datetime, last_ok: datetime | None, minutes: int) -> bool:
    """O valor guardado é mais velho do que deveria."""
    if last_ok is None:
        return True
    slack = timedelta(minutes=minutes * 2 + 1)
    if is_open(at):
        start = at.replace(hour=OPEN.hour, minute=OPEN.minute, second=0, microsecond=0)
        return at - max(last_ok, start) > slack
    closed = last_close(at)
    return last_ok < closed and at - closed > slack
