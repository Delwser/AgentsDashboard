"""Dates, times and numbers, as people say them in Portuguese. Pure functions."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Optional

UNITS = ("zero um dois tres quatro cinco seis sete oito nove dez onze doze treze quatorze quinze dezesseis "
         "dezessete dezoito dezenove").split()
TENS = "vinte trinta quarenta cinquenta".split()
WORDS = {**{w: i for i, w in enumerate(UNITS)}, **{w: 20 + 10 * i for i, w in enumerate(TENS)},
         "uma": 1, "duas": 2, "catorze": 14}
WORDS.update({f"{t} e {u}": 20 + 10 * i + n for i, t in enumerate(TENS)
              for u, n in [(x, WORDS[x]) for x in (*UNITS[1:10], "uma", "duas")]})
NUM = r"(?:\d{1,2}|" + "|".join(sorted(WORDS, key=len, reverse=True)) + ")"
MONTHS = "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split()
DAYS = "segunda terca quarta quinta sexta sabado domingo".split()

PERIOD = r"(?:\s+(?:da|de|a)\s+(?P<period>manha|tarde|noite|madrugada))?"
AT = r"(?:(?:para|pra|pras|pelas|a partir das)\s+)?"
TIMES = [
    rf"\b{AT}(?:(?:ao|a|as)\s+)?(?P<name>meio[ -]dia|meia[ -]noite)(?:\s+e\s+(?P<half>meia))?\b",
    rf"\b{AT}(?:as?\s+)?(?P<h>\d{{1,2}}):(?P<m>\d{{2}})(?:\s*h(?:oras)?)?\b{PERIOD}",
    rf"\b{AT}(?:as?\s+)?(?P<h>\d{{1,2}})\s*h\s*(?P<m>\d{{2}})\b{PERIOD}",
    rf"\b{AT}(?:as?\s+)?(?P<h>{NUM})\s*(?:h|hs|horas?)(?:\s+e\s+(?P<m>meia|{NUM})(?:\s+minutos)?)?\b{PERIOD}",
    rf"\b(?:{AT}as|pras|pelas)\s+(?P<h>{NUM})(?:\s+e\s+(?P<m>meia|{NUM}))?\b{PERIOD}",
]
DATES = [
    (r"\b(?:para\s+|pra\s+)?depois\s+de\s+amanha\b", "after"),
    (r"\b(?:para\s+|pra\s+|de\s+)?amanha\b", "tomorrow"),
    (r"\b(?:para\s+|pra\s+|de\s+)?hoje\b", "today"),
    (r"\b(?:para\s+|pra\s+)?(?:a\s+|na\s+)?semana\s+que\s+vem\b", "week"),
    (rf"\b(?:(?:para|pra|ate|no|em)\s+)?(?:o\s+)?(?:dia\s+)?(?P<d>{NUM}|primeiro)\s+de\s+(?P<mon>{'|'.join(MONTHS)})\b", "day"),
    (r"\b(?:(?:para|pra|ate|no|em)\s+)?(?:o\s+)?(?:dia\s+)?(?P<d>\d{1,2})/(?P<nmon>\d{1,2})\b", "day"),
    (rf"\b(?:(?:para|pra|ate|no|em)\s+)?(?:o\s+)?dia\s+(?P<d>{NUM}|primeiro)\b(?!\s+de\s+(?:{'|'.join(MONTHS)}))", "day"),
    # "segunda" alone may be part of the title ("segunda via"): it needs a sign that it is a day
    (rf"\b(?:para\s+(?:a\s+|o\s+)?|pra\s+|pro\s+|n[ao]\s+|nest[ae]\s+|ate\s+)?(?:proxim[ao]\s+)?(?P<w>{'|'.join(DAYS)})[ -]feira\b(?:\s+que\s+vem)?", "weekday"),
    (rf"\b(?:para\s+(?:a\s+|o\s+)?|pra\s+|pro\s+|n[ao]\s+|nest[ae]\s+|ate\s+|proxim[ao]\s+)(?:proxim[ao]\s+)?(?P<w>{'|'.join(DAYS)})\b(?:\s+que\s+vem)?(?!\s+via)", "weekday"),
    (r"\b(?P<w>sabado|domingo)\b", "weekday"),
    (rf"\b(?P<w>{'|'.join(DAYS)})$", "weekday"),
]
RELATIVE = rf"\b(?:daqui\s+(?:a|ha)|dentro\s+de|em)\s+(?P<n>{NUM}|meia)\s+(?P<unit>minutos?|horas?|dias?|semanas?)\b"
EDGES = "para pra pro com de da do em no na as a o e que ate ao".split()


@dataclass(frozen=True)
class When:
    date: Optional[str]  # "YYYY-MM-DD"
    time: Optional[str]  # "HH:MM"
    left: str            # the sentence without them
    dated: bool = True   # the day was said, not guessed from the time


def flat(text: str) -> str:
    """Lower case and no accents, letter by letter: positions stay the same as in `text`."""
    return "".join(unicodedata.normalize("NFD", ch)[0].lower()[:1] or " " for ch in text)


def number(word: str) -> int:
    return int(word) if word.isdigit() else 1 if word == "primeiro" else WORDS[word]


def cut(text: str, start: int, end: int) -> str:
    return f"{text[:start].rstrip()} {text[end:].lstrip()}".strip()


def tidy(text: str) -> str:
    """Without the loose words left at the ends once a date was taken out."""
    text = re.sub(r"\s+", " ", re.sub(r"\s+([,.;:!?])", r"\1", text)).strip(" ,.;:!?-")
    while text and flat(text).split()[-1] in EDGES:
        text = " ".join(text.split()[:-1]).rstrip(" ,.;:")
    return text


def _time(m: re.Match) -> Optional[str]:
    g = m.groupdict()
    if g.get("name"):
        hour, minute = (12 if "dia" in g["name"] else 0), 30 if g.get("half") else 0
    else:
        hour = number(g["h"])
        minute = 30 if g.get("m") == "meia" else number(g["m"]) if g.get("m") else 0
        period = g.get("period")
        if period in ("tarde", "noite") and hour < 12:
            hour += 12
        elif not period and 1 <= hour <= 6 and not (g["h"].isdigit() and len(g["h"]) == 2):
            hour += 12  # "às 3" is in the afternoon
    return f"{hour:02d}:{minute:02d}" if hour <= 23 and minute <= 59 else None


def _date(kind: str, m: re.Match, today: date) -> Optional[date]:
    if kind in ("today", "tomorrow", "after", "week"):
        return today + timedelta(days={"today": 0, "tomorrow": 1, "after": 2, "week": 7}[kind])
    if kind == "weekday":
        return today + timedelta(days=(DAYS.index(m["w"]) - today.weekday() - 1) % 7 + 1)
    g, day = m.groupdict(), number(m["d"])
    month = MONTHS.index(g["mon"]) + 1 if g.get("mon") else int(g["nmon"]) if g.get("nmon") else None
    year, mon = today.year, month or today.month
    for _ in range(13):
        try:
            d = date(year, mon, day)
            if d >= today:
                return d
        except ValueError:
            if month:
                return None
        if month:
            year += 1
            if year > today.year + 1:
                return None
        else:
            year, mon = (year + 1, 1) if mon == 12 else (year, mon + 1)
    return None


def find_when(text: str, now: datetime) -> When:
    text = unicodedata.normalize("NFC", text).strip().rstrip(".!?, ")
    m = re.search(RELATIVE, flat(text))
    if m:
        unit = m["unit"].rstrip("s")
        n = 0.5 if m["n"] == "meia" else number(m["n"])
        at = now + {"minuto": timedelta(minutes=n), "hora": timedelta(hours=n), "dia": timedelta(days=n),
                    "semana": timedelta(weeks=n)}[unit]
        left = tidy(cut(text, *m.span()))
        return When(at.date().isoformat(), at.strftime("%H:%M") if unit in ("minuto", "hora") else None, left)
    day = time = None
    for pattern in TIMES:
        m = re.search(pattern, flat(text))
        if m and _time(m):
            time, text = _time(m), cut(text, *m.span())
            break
    for pattern, kind in DATES:
        m = re.search(pattern, flat(text).rstrip(" ,.;"))
        if m and _date(kind, m, now.date()):
            day, text = _date(kind, m, now.date()), cut(text, *m.span())
            break
    dated = day is not None
    if time and not day:
        day = now.date() + timedelta(days=0 if time > now.strftime("%H:%M") else 1)
    return When(day.isoformat() if day else None, time, tidy(text) if day or time else text, dated)


# ── the other way round: to be spoken ──

HUNDREDS = "cento duzentos trezentos quatrocentos quinhentos seiscentos setecentos oitocentos novecentos".split()
ALL_TENS = "vinte trinta quarenta cinquenta sessenta setenta oitenta noventa".split()
SPOKEN = [w.replace("tres", "três") for w in UNITS]
FEMININE = ("tarefa", "hora", "falha", "conta", "linha", "vez", "semana", "rotina", "aba")


def _say(n: int, she: bool) -> str:
    if n < 20:
        return {1: "uma", 2: "duas"}.get(n, SPOKEN[n]) if she else SPOKEN[n]
    if n < 100:
        return ALL_TENS[n // 10 - 2] + (f" e {_say(n % 10, she)}" if n % 10 else "")
    if n == 100:
        return "cem"
    if n < 1000:
        word = HUNDREDS[n // 100 - 1]
        word = word[:-2] + "as" if she and word != "cento" else word
        return word + (f" e {_say(n % 100, she)}" if n % 100 else "")
    head = "mil" if n < 2000 else f"{_say(n // 1000, she)} mil"
    rest = n % 1000
    return head + ("" if not rest else f" e {_say(rest, she)}" if rest <= 100 or rest % 100 == 0 else f" {_say(rest, she)}")


def in_words(text: str) -> str:
    """Whole numbers written out: the natural voice trips over digits."""
    def swap(m: re.Match) -> str:
        return _say(int(m[1]), m[2].strip().lower().startswith(FEMININE)) + m[2]
    return re.sub(r"(?<![\w.,:/-])(\d{1,6})(?![\w:/-]|[.,]\d)((?:\s+[^\W\d_]+)?)", swap, text)


def clock(hour: int, minute: int) -> str:
    said = {0: "meia-noite", 12: "meio-dia"}.get(hour) or plural(hour, "hora")
    return said + (f" e {plural(minute, 'minuto')}" if minute else "")


def plural(n: int, word: str, many: str = "") -> str:
    return f"{n} {word if n == 1 else many or word + 's'}"
