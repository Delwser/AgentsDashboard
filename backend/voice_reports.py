"""What the assistant says about agents, tasks and e-mails: data in, sentences out. Pure."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional, Sequence, Tuple

from voice_tasks import day, describe
from voice_when import clock, plural

RELEVANT_MAX = 10


@dataclass(frozen=True)
class Tell:
    """`items` are said a few at a time."""
    text: str
    items: Tuple[str, ...] = ()


def names(items: Sequence[str], last: str = "e") -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} {last} {items[-1]}" if items else ""


def clean(text: str, limit: int = 160) -> str:
    """Something written by others, ready to be read aloud."""
    text = re.sub(r"https?://\S+|www\.\S+", "", text)
    text = re.sub(r"\([^()]*\)|\[[^\[\]]*\]", "", text) if re.sub(r"\([^()]*\)|\[[^\[\]]*\]|\W", "", text) else text
    text = "".join(c for c in text if unicodedata.category(c) not in ("So", "Cs", "Cf", "Cc") or c in "\n\t")
    text = re.sub(r"\s+([,.;:!?])", r"\1", re.sub(r"\s+", " ", text)).strip(" .;:-")
    return text if len(text) <= limit else text[:limit + 1].rsplit(" ", 1)[0].rstrip(" ,.;:-")


def _at(stamp: str, now: datetime) -> str:
    try:
        at = datetime.fromisoformat(stamp)
    except ValueError:
        return ""
    return f"{day(at.date(), now.date())} às {clock(at.hour, at.minute)}".replace("às meia-noite", "à meia-noite").replace("às meio-dia", "ao meio-dia")


# ── agents ──

def _is(agent: Dict) -> str:
    return "running" if agent["pid"] is not None else "crashed" if agent["status"] == "crashed" else "stopped"


def _those(agents: Sequence[Dict], state: str) -> List[str]:
    return [a["name"] for a in agents if _is(a) == state]


def overview(agents: Sequence[Dict]) -> Tell:
    if not agents:
        return Tell("Nenhum agente cadastrado.")
    on, bad, off = (_those(agents, s) for s in ("running", "crashed", "stopped"))
    return Tell(" ".join(x for x in (
        f"Você tem {plural(len(agents), 'agente')}.",
        f"{len(on)} rodando: {names(on)}." if on else "Nenhum rodando.",
        f"{len(bad)} com falha: {names(bad)}." if bad else "Nenhuma falha.",
        f"{plural(len(off), 'parado')}: {names(off)}." if off else "") if x))


def _for(agent: Dict, now: datetime) -> str:
    try:
        minutes = int((now - datetime.fromisoformat(agent["started_at"])).total_seconds() // 60)
    except (ValueError, TypeError):
        return ""
    if minutes < 1:
        return ", desde agora"
    return f", há {plural(minutes, 'minuto') if minutes < 60 else plural(minutes // 60, 'hora') if minutes < 2880 else plural(minutes // 1440, 'dia')}"


def running(agents: Sequence[Dict], now: Optional[datetime] = None) -> Tell:
    on = [a for a in agents if _is(a) == "running"]
    now = now or datetime.now()
    if not on:
        return Tell("Nenhum agente rodando.")
    return Tell(f"{plural(len(on), 'agente')} rodando: {names([a['name'] + _for(a, now) for a in on])}.")


def stopped(agents: Sequence[Dict]) -> Tell:
    off = _those(agents, "stopped")
    return Tell(f"{plural(len(off), 'agente')} {'parado' if len(off) == 1 else 'parados'}: {names(off)}." if off else "Nenhum agente parado.")


def agents(all_of_them: Sequence[Dict]) -> Tell:
    said = {"running": "rodando", "crashed": "com falha", "stopped": "parado"}
    if not all_of_them:
        return Tell("Nenhum agente cadastrado.")
    return Tell(f"Você tem {plural(len(all_of_them), 'agente')}.", tuple(f"{a['name']}, {said[_is(a)]}." for a in all_of_them))


def failures(agents: Sequence[Dict], now: datetime) -> Tell:
    bad = [a for a in agents if _is(a) == "crashed"]
    if not bad:
        return Tell("Nenhum agente com falha.")
    return Tell(f"{plural(len(bad), 'agente')} com falha.", tuple(f"{a['name']}, {_at(a['stopped_at'], now)}." for a in bad))


def reason(lines: Sequence[str]) -> Optional[str]:
    """Why it stopped, from the end of its log."""
    own = [x.strip() for x in lines if x.strip() and not x.startswith("[dashboard]")]
    if not own:
        return None
    line = next((x for x in reversed(own) if re.search(r"(?i)(error|exception|erro|falha|fatal)\b[^:]{0,20}:", x)), own[-1])
    m = re.search(r"ModuleNotFoundError: No module named '([^']+)'", line)
    if m:
        return f"falta a biblioteca {m[1].split('.')[0]}. Dá para instalar na página do agente"
    m = re.search(r"required: (.+)$", line)
    if m:
        return f"falta informar {m[1]} nos argumentos"
    if "FileNotFoundError" in line:
        m = re.search(r"'([^']+)'\s*$", line)
        return f"não achou o arquivo {re.split(r'[\\/]+', m[1])[-1]}" if m else "não achou um arquivo"
    if "PermissionError" in line:
        return "ficou sem permissão para abrir um arquivo"
    if re.search(r"ConnectionError|Timeout|gaierror|URLError|ConnectError", line):
        return "não conseguiu se conectar"
    if "SyntaxError" in line or "IndentationError" in line:
        return "o código do agente tem um erro de escrita"
    return clean(re.sub(r"(?i)^.*?(error|exception|erro|falha|fatal)\b[^:]{0,20}:\s*", "", line)) or clean(line) or None


def why(agent: Dict, lines: Sequence[str], now: datetime) -> Tell:
    if _is(agent) != "crashed":
        return Tell(f"{agent['name']} não falhou na última vez que rodou.")
    said, when = reason(lines), _at(agent["stopped_at"], now)
    if said:
        return Tell(f"{agent['name']} falhou {when}. O motivo: {said}.")
    return Tell(f"{agent['name']} falhou {when}, com código {agent['exit_code']}, sem dizer o motivo.")


# ── tasks ──

RANK = ("high", "medium", "low", "none")


def tasks_today(tasks: Sequence[Dict], now: datetime) -> Tell:
    by = {g: sorted((t for t in tasks if t["group"] == g), key=lambda t: RANK.index(t["priority"])) for g in ("overdue", "today")}
    late, today = by["overdue"], by["today"]
    if not late and not today:
        return Tell("Nenhuma tarefa para hoje.")
    said = f"Você tem {plural(len(today), 'tarefa')} para hoje" if today else "Nenhuma tarefa para hoje"
    if late:
        said += f"{' e' if today else ', mas'} {plural(len(late), 'atrasada')}"
    first = next((t for t in [*late, *today] if t["priority"] == "high"), None)
    said += "." + (f" Comece por {first['title']}, que tem prioridade alta." if first and len(late) + len(today) > 1 else "")
    return Tell(said, (*(f"Atrasada: {describe(t, now)}." for t in late), *(f"{describe(t, now)}." for t in today)))


def tasks_all(tasks: Sequence[Dict], now: datetime) -> Tell:
    open_ = [t for t in tasks if t["group"] != "done"]
    if not open_:
        return Tell("Nenhuma tarefa aberta.")
    return Tell(f"Você tem {plural(len(open_), 'tarefa aberta', 'tarefas abertas')}.", tuple(f"{describe(t, now)}." for t in open_))


# ── e-mails ──

NOTHING_NEW = "Nenhum e-mail novo desde o último resumo."


def _who(m: Dict) -> str:
    return clean(m.get("de_nome") or m.get("de_email") or "Sem remetente", 40)


def _line(who: str, what: str) -> str:
    return f"{who}: {what or 'sem assunto'}."


def _mail(m: Dict) -> str:
    return _line(_who(m), clean(m.get("assunto") or "", 90))


def _told(summary: str) -> Dict[Tuple[str, str], str]:
    """The sentence written for each e-mail, by sender and subject."""
    out, lines = {}, summary.splitlines()
    for head, said in zip(lines, [*lines[1:], ""]):
        m = re.match(r"\d+\. \[[^\]]*\] (.*?) — (.*) \([^()]*\)$", head)
        if m:
            who, subject, said = clean(m[1], 40), clean(m[2], 90), said.strip()
            out[who, subject] = _line(who, subject if said.startswith("(") else clean(said))
    return out


def _counts(view: Dict) -> str:
    return (f"{plural(len(view['prioridade']), 'e-mail')} de prioridade e "
            f"{plural(len(view['relevantes']), 'relevante')}.")


def email_priority(view: Dict) -> Tell:
    mails = view["prioridade"]
    return Tell(f"{plural(len(mails), 'e-mail')} de prioridade.", tuple(map(_mail, mails))) if mails else Tell("Nenhum e-mail de prioridade.")


def email_summary(view: Dict, summary: str) -> Tell:
    told = _told(summary)
    if told:
        return Tell(f"Resumo dos e-mails novos. {plural(len(told), 'merece', 'merecem')} atenção.", tuple(told.values()))
    if "[erro]" in summary:
        both = view["prioridade"] + view["relevantes"][:RELEVANT_MAX]
        return Tell(f"A IA não respondeu, então vou ler só os assuntos. {_counts(view)}", tuple(map(_mail, both)))
    return Tell(NOTHING_NEW if summary.startswith("Nenhum e-mail novo desde") else "Nenhum e-mail novo de prioridade.")


def email_total(view: Dict, summary: str) -> Tell:
    if not view["prioridade"] and not view["relevantes"]:
        return Tell("Nenhum e-mail importante.")
    told = _told(summary)

    def summed(m: Dict) -> Optional[str]:
        return told.get((_who(m), clean(m.get("assunto") or "", 90)))
    relevant = sorted(view["relevantes"], key=lambda m: summed(m) is None)[:RELEVANT_MAX]  # summed up ones first
    return Tell(_counts(view), tuple(summed(m) or _mail(m) for m in view["prioridade"] + relevant))


def time_now(now: datetime) -> str:
    said = clock(now.hour, now.minute)
    return f"{'São' if now.hour not in (0, 1, 12) else 'É'} {said}."
