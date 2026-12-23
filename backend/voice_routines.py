"""Routines: a phrase of the person's own that does several things, also at a set time. Pure."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Dict, List, Sequence

from voice_commands import COMMANDS, PAGE_TITLES, Routine
from voice_text import norm

STEPS = frozenset(c.id for c in COMMANDS if c.step) | {"say", "start", "stop", "goto"}
EMAIL_STEPS = ("email_total", "email_summary", "email_priority")
LATE = timedelta(hours=1)  # the PC was off at the time: still worth it for this long
DEFAULT = [{"id": "bom-dia", "phrases": ["bom dia"], "at": "", "days": [],
            "steps": [{"do": s, "arg": ""} for s in ("time", "overview", "tasks_today", "email_total")]}]


class Bad(ValueError):
    """The message is shown to the person."""


def _step(raw) -> Dict:
    if not isinstance(raw, dict) or raw.get("do") not in STEPS or not isinstance(raw.get("arg", ""), str):
        raise Bad("Passo desconhecido")
    do, arg = raw["do"], raw.get("arg", "").strip()
    if do == "say" and not 0 < len(arg) <= 300:
        raise Bad("Escreva o texto que ele deve falar, com até 300 letras")
    if do == "goto" and arg not in PAGE_TITLES:
        raise Bad("Escolha a aba que ele deve abrir")
    if do in ("start", "stop") and not 0 < len(arg) <= 60:
        raise Bad("Escolha o agente do passo")
    return {"do": do, "arg": arg if do in ("say", "goto", "start", "stop") else ""}


def check(value) -> List[Dict]:
    """Ready to be saved, or Bad."""
    if not isinstance(value, list) or len(value) > 30:
        raise Bad("São no máximo 30 rotinas")
    out, used, ids = [], {}, set()
    for raw in value:
        if not isinstance(raw, dict):
            raise Bad("Rotina inválida")
        rid, phrases, steps = raw.get("id"), raw.get("phrases"), raw.get("steps")
        at, days = raw.get("at", ""), raw.get("days", [])
        if not isinstance(rid, str) or not re.fullmatch(r"[\w-]{1,40}", rid) or rid in ids:
            raise Bad("Rotina inválida")
        ids.add(rid)
        if not isinstance(phrases, list) or not all(isinstance(p, str) for p in phrases):
            raise Bad("Escreva a frase da rotina")
        phrases = [p.strip() for p in phrases if p.strip()]
        if not phrases or len(phrases) > 8 or any(not norm(p) or len(p) > 60 for p in phrases):
            raise Bad("Escreva a frase que chama a rotina, com até 60 letras")
        for p in phrases:
            said = "".join(norm(p))
            if used.setdefault(said, rid) != rid:
                raise Bad(f"“{p}” está em duas rotinas")
        if not isinstance(steps, list) or not 0 < len(steps) <= 20:
            raise Bad("Escolha pelo menos um passo, e no máximo 20")
        if not isinstance(at, str) or at and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at):
            raise Bad("Horário inválido")
        if not isinstance(days, list) or any(isinstance(d, bool) or d not in range(7) for d in days):
            raise Bad("Dia da semana inválido")
        if at and not days:
            raise Bad("Escolha em que dias a rotina roda sozinha")
        out.append({"id": rid, "phrases": phrases, "steps": [_step(s) for s in steps], "at": at, "days": sorted(set(days))})
    return out


def spoken(routines: Sequence[Dict]) -> List[Routine]:
    return [Routine(r["id"], tuple(r["phrases"])) for r in routines]


def _since(routine: Dict, now: datetime) -> timedelta:
    hour, minute = map(int, routine["at"].split(":"))
    return now - now.replace(hour=hour, minute=minute, second=0, microsecond=0)


def due(routines: Sequence[Dict], ran: Dict[str, str], now: datetime) -> List[Dict]:
    return [r for r in routines if r["at"] and now.weekday() in r["days"] and ran.get(r["id"]) != now.date().isoformat()
            and timedelta(0) <= _since(r, now) <= LATE]


def passed(before: Sequence[Dict], after: Sequence[Dict], now: datetime) -> List[str]:
    """Routines just scheduled for a time already gone today: they start tomorrow, not right now."""
    old = {r["id"]: (r["at"], r["days"]) for r in before}
    return [r["id"] for r in after if r["at"] and old.get(r["id"]) != (r["at"], r["days"]) and _since(r, now) >= timedelta(0)]


def is_quiet(alerts: Dict, now: datetime) -> bool:
    start, end, at = alerts["quiet_from"], alerts["quiet_to"], now.strftime("%H:%M")
    if not start or not end or start == end:
        return False
    return start <= at < end if start < end else at >= start or at < end
