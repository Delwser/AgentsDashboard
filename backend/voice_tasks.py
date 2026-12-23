"""Tasks in spoken sentences: what to create, which one is meant, what to change. Pure."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Sequence, Tuple

from voice_text import _ratio, norm
from voice_when import NUM, clock, cut, find_when, flat, number, tidy

PRIORITY = {"alta": "high", "maxima": "high", "urgente": "high", "media": "medium", "normal": "medium", "baixa": "low",
            "nenhuma": "none"}
PRIORITY_SAID = {"high": "prioridade alta", "medium": "prioridade média", "low": "prioridade baixa"}
LEVEL = f"(?P<p>{'|'.join(PRIORITY)})"
WEEKDAYS = "segunda-feira terça-feira quarta-feira quinta-feira sexta-feira sábado domingo".split()
MONTHS = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()
REMIND_SAID = {10: "lembrete 10 minutos antes", 60: "lembrete uma hora antes", 1440: "lembrete um dia antes", None: "sem lembrete"}
AMOUNT = rf"(?:(?P<now>na hora)|(?P<n>{NUM}|meia)\s+(?P<unit>minutos?|horas?|dias?))(?:\s+antes)?"
SMALL = frozenset("a o as os de da do das dos para pra pro com e em no na um uma minha meu tarefa".split())
MATCH, TIE = 0.7, 0.08


def _remind(m: re.Match) -> int:
    if m["now"]:
        return 0
    n = 0.5 if m["n"] == "meia" else number(m["n"])
    minutes = n * {"m": 1, "h": 60, "d": 1440}[m["unit"][0]]
    return min((0, 10, 60, 1440), key=lambda x: abs(x - minutes))


def _take(text: str, pattern: str) -> Tuple[Optional[re.Match], str]:
    m = re.search(pattern, flat(text))
    return (m, cut(text, *m.span())) if m else (None, text)


def _extras(text: str) -> Tuple[Dict, str]:
    """Priority and reminder said along with the rest."""
    out: Dict = {}
    m, text = _take(text, r"[, ]*\b(?:e |com )?sem lembrete\b")
    if m:
        out["remind"] = None
    m, text = _take(text, r"[, ]*\b(?:e |com )?(?:um |o )?(?:lembrete|me avis[ae]r?|me lembr[ae]r?|avis[ae]r?|lembrar)\s+"
                          rf"(?:de |em |para )?{AMOUNT}")
    if m:
        out["remind"] = _remind(m)
    for pattern in (rf"[, ]*\b(?:e |com |de |em )?(?:a )?prioridade (?:e |de |para )?{LEVEL}\b", rf"[, ]*\b(?:com |de )?{LEVEL} prioridade\b",
                    r"[, ]*\b(?P<p>urgente)[.!]?$"):
        m, text = _take(text, pattern)
        if m:
            out["priority"] = PRIORITY[m["p"]]
            break
    return out, text


def new_task(text: str, now: datetime) -> Dict:
    extras, text = _extras(text)
    when = find_when(text, now)
    title = tidy(when.left)
    while title and flat(title).split()[0] in ("para", "pra", "de", "que", "e"):
        title = " ".join(title.split()[1:])
    return {"title": title[:1].upper() + title[1:200], "date": when.date or "", "time": when.time or "",
            "priority": extras.get("priority", "none"), "remind": extras.get("remind", 0)}


def change_of(text: str, now: datetime) -> Tuple[str, Dict]:
    """(which task, what changes); either may be empty."""
    text = tidy(text)
    text = re.sub(r"(?i)\b(segunda|ter[cç]a|quarta|quinta|sexta|s[aá]bado|domingo)s (\d{1,2})$", r"\1 às \2", text)
    m = re.match(r"(?:a |o )?(prioridade|horario|hora|data|lembrete)\b(?:\s+(?:da|de|do)\b(?:\s+tarefa\b)?)?\s*", flat(text))
    field = m[1] if m else ""
    whole, text = text, text[m.end():] if m else text
    change: Dict = {}
    if field == "lembrete":
        m, text = _take(text, rf"\b(?:para |pra |em )?{AMOUNT}$")
        if m:
            change["remind"] = _remind(m)
    else:
        m, text = _take(text, rf"(?:^|\b(?:para|pra|como|em)\s+(?:a\s+)?(?:prioridade\s+)?){LEVEL}$")
        if m:
            change["priority"] = PRIORITY[m["p"]]
        else:
            extras, text = _extras(text)
            change.update(extras)
    if not change:
        when = find_when(text, now)
        text = when.left
        if when.dated:
            change["date"] = when.date
        if when.time:
            change["time"] = when.time
    about = re.sub(r"(?i)^(?:(?:d?as?|d?os?) )?(?:tarefas? )?", "", tidy(text) if text != whole else text)
    return about.strip(), change


def snooze_of(text: str) -> Tuple[str, Optional[str]]:
    lead = r"\b(?:por |em |para |pra |mais |ate |daqui a )?"
    for pattern, mode in ((r"(?:10|dez) min(?:utos?)?", "10m"), (r"(?:1|uma) ?h(?:ora)?", "1h"), (r"(?:amanha|(?:1|um) dia)", "tomorrow")):
        m, left = _take(tidy(text), rf"{lead}{pattern}$")
        if m:
            return tidy(left), mode
    return tidy(text), None


def find(said: str, tasks: Sequence[Dict]) -> List[Dict]:
    """The tasks these words may mean: none, one, or the tied ones."""
    words = [w for w in norm(said) if w not in SMALL]
    if not words:
        return []
    scores = []
    for t in tasks:
        title = norm(t["title"])
        if title:
            covered = sum(max(_ratio(w, x) for x in title) for w in words) / len(words)
            scores.append((max(covered, _ratio("".join(norm(said)), "".join(title))), t))
    best = max((s for s, _ in scores), default=0)
    return [t for s, t in scores if best - s < TIE] if best >= MATCH else []


def day(d: date, today: date) -> str:
    days = (d - today).days
    if days in (-1, 0, 1):
        return {-1: "ontem", 0: "hoje", 1: "amanhã"}[days]
    if 1 < days < 7:
        return WEEKDAYS[d.weekday()]
    return f"dia {d.day} de {MONTHS[d.month - 1]}" + (f" de {d.year}" if abs(days) > 330 else "")


def describe(task: Dict, now: datetime) -> str:
    parts = [task["title"].rstrip(".!?")]
    date_, time_ = task.get("date", ""), task.get("time", "")
    if task.get("due_override"):
        date_, time_ = task["due_override"].split("T")
    if date_:
        at = day(date.fromisoformat(date_), now.date())
        if time_:
            hour, minute = map(int, time_.split(":"))
            at += {0: " à ", 12: " ao "}.get(hour, " às ") + clock(hour, minute)
        parts.append(at)
    if task.get("priority") in PRIORITY_SAID:
        parts.append(PRIORITY_SAID[task["priority"]])
    if task.get("remind") and date_:
        parts.append(REMIND_SAID[task["remind"]])
    return ", ".join(parts)
