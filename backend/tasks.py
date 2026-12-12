"""Tasks of the "Tarefas" tab, stored in tasks.json.

Each task may have a date, a time, a repeat rule, a reminder and a priority.
The list view adds what the page needs (group, due moment, reminder moment),
so the page never computes dates itself. The Google Calendar sync reads the
"gcal" part of each record: `dirty` says the event must be sent again, `rev`
lets a sync that raced with an edit notice it lost.
"""
from __future__ import annotations

import copy
import json
import os
import re
import threading
import time
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, Optional

import gcal_events
import task_rules as rules

TASKS_FILE = Path(__file__).resolve().parent / "tasks.json"

PRIORITIES = ("high", "medium", "low", "none")
REMINDS = (None, 0, 10, 60, 1440)
REPEAT_KINDS = ("none", "daily", "weekdays", "weekly", "monthly")
GROUP_ORDER = ("overdue", "today", "tomorrow", "upcoming", "nodate", "done")
EDITABLE = ("title", "note", "date", "time", "repeat", "remind", "priority")
SNOOZE_MODES = ("10m", "1h", "tomorrow")

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

_lock = threading.RLock()


class NotFound(Exception):
    pass


class Invalid(Exception):
    pass


# ── File ─────────────────────────────────────────────────────────────────────

def _empty() -> Dict:
    return {"tasks": {}, "gcal_deletes": []}


_RECORD_KEYS = ("id", "title", "note", "date", "time", "repeat", "remind", "priority", "status",
                "done_at", "series_start", "due_override", "notified_for", "gcal")


def _valid_record(rec) -> bool:
    return (isinstance(rec, dict) and all(k in rec for k in _RECORD_KEYS)
            and isinstance(rec["repeat"], dict) and isinstance(rec["gcal"], dict))


def _keep_aside() -> None:
    """Copy an unreadable tasks.json to tasks.json.bad before it gets overwritten,
    so its tasks can still be recovered by hand."""
    try:
        bad = TASKS_FILE.with_name("tasks.json.bad")
        bad.write_bytes(TASKS_FILE.read_bytes())
        print(f"[tasks] tasks.json com defeito: cópia guardada em {bad.name}")
    except OSError:
        pass


def _load() -> Dict:
    try:
        with open(TASKS_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return _empty()
    except (OSError, ValueError):  # ValueError covers bad JSON and bad UTF-8
        _keep_aside()
        return _empty()
    if not isinstance(data, dict) or not isinstance(data.get("tasks", {}), dict):
        _keep_aside()
        return _empty()
    records = data.get("tasks", {})
    good = {tid: rec for tid, rec in records.items() if _valid_record(rec)}
    if len(good) != len(records):
        _keep_aside()
    deletes = data.get("gcal_deletes", [])
    return {"tasks": good, "gcal_deletes": [e for e in deletes if isinstance(e, str)] if isinstance(deletes, list) else []}


def _save(data: Dict) -> None:
    tmp = TASKS_FILE.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, TASKS_FILE)


def _now_str() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _get(data: Dict, tid: str) -> Dict:
    rec = data["tasks"].get(tid)
    if not rec:
        raise NotFound("Tarefa não encontrada")
    return rec


# ── Validation ───────────────────────────────────────────────────────────────

def _clean_repeat(repeat: Optional[dict]) -> dict:
    repeat = repeat or {}
    kind = repeat.get("kind", "none")
    if kind not in REPEAT_KINDS:
        raise Invalid("Repetição inválida")
    days = sorted({int(d) for d in repeat.get("days", []) or []}) if kind == "weekdays" else []
    if any(d < 0 or d > 6 for d in days):
        raise Invalid("Dia da semana inválido")
    if kind == "weekdays" and not days:
        raise Invalid("Escolha pelo menos um dia da semana")
    return {"kind": kind, "days": days}


def _validate(rec: Dict) -> None:
    rec["title"] = (rec.get("title") or "").strip()
    rec["note"] = rec.get("note") or ""
    if not rec["title"]:
        raise Invalid("Dê um título à tarefa")
    if len(rec["title"]) > 200:
        raise Invalid("O título passa de 200 caracteres")
    if len(rec["note"]) > 5000:
        raise Invalid("A nota passa de 5000 caracteres")
    rec["date"] = rec.get("date") or ""
    rec["time"] = rec.get("time") or ""
    if rec["date"]:
        if not DATE_RE.match(rec["date"]):
            raise Invalid("Data inválida")
        try:
            date.fromisoformat(rec["date"])
        except ValueError:
            raise Invalid("Data inválida") from None
    if rec["time"] and not TIME_RE.match(rec["time"]):
        raise Invalid("Hora inválida")
    rec["repeat"] = _clean_repeat(rec.get("repeat"))
    if rec["time"] and not rec["date"] and rec["repeat"]["kind"] == "none":
        raise Invalid("Escolha a data antes da hora")
    if rec.get("remind") not in REMINDS:
        raise Invalid("Lembrete inválido")
    if rec.get("priority") not in PRIORITIES:
        raise Invalid("Prioridade inválida")


def _set_schedule(rec: Dict) -> None:
    """After a change of date, time or repeat: a repeating task gets a date
    (today if none), moved to the first day its rule allows."""
    rep = rec["repeat"]
    if rep["kind"] != "none":
        start = rules.parse_date(rec["date"]) or date.today()
        d = rules.first_on_or_after(rep, start, start)
        rec["date"] = rec["series_start"] = d.isoformat()
    else:
        rec["series_start"] = ""
    rec["due_override"] = ""


def _touch(rec: Dict, dirty: bool = True) -> None:
    rec["updated_at"] = _now_str()
    if dirty:
        rec["gcal"]["rev"] += 1
        rec["gcal"]["dirty"] = True


def _repeats(rec: Dict) -> bool:
    return rec["repeat"]["kind"] != "none"


# ── Read ─────────────────────────────────────────────────────────────────────

def _view(rec: Dict, now: datetime) -> Dict:
    at = rules.scheduled_at(rec)
    rem = rules.remind_at(rec)
    return {
        **copy.deepcopy(rec),
        "group": rules.group_of(rec, now),
        "due_at": at.isoformat(timespec="minutes") if at else "",
        "remind_at": rem.isoformat(timespec="minutes") if rem else "",
        "gcal_url": gcal_events.template_url(rec),
    }


def _sort_key(item: Dict):
    group = GROUP_ORDER.index(item["group"])
    prio = PRIORITIES.index(item["priority"])
    if item["group"] == "done":  # newest first
        done_at = item.get("done_at") or "1970-01-01T00:00:00"
        return (group, 0, -datetime.fromisoformat(done_at).timestamp())
    if item["group"] == "nodate":
        return (group, prio, item.get("created_at", ""))
    return (group, prio, item["due_at"])


def list_view(now: Optional[datetime] = None) -> Dict:
    now = now or datetime.now()
    with _lock:
        data = _load()
    items = sorted((_view(r, now) for r in data["tasks"].values()), key=_sort_key)
    return {"tasks": items, "counts": {"overdue": sum(1 for t in items if t["group"] == "overdue")}}


def get(tid: str) -> Dict:
    with _lock:
        return copy.deepcopy(_get(_load(), tid))


# ── Write ────────────────────────────────────────────────────────────────────

def create(title: str, note: str = "", date: str = "", time: str = "",  # noqa: A002
           repeat: Optional[dict] = None, remind: Optional[int] = 0, priority: str = "none") -> Dict:
    now = _now_str()
    rec = {
        "id": uuid.uuid4().hex[:8], "title": title, "note": note, "date": date, "time": time,
        "repeat": repeat, "remind": remind, "priority": priority,
        "status": "open", "done_at": "", "created_at": now, "updated_at": now,
        "series_start": "", "due_override": "", "notified_for": "",
        "gcal": {"event_id": "", "dirty": True, "rev": 1},
    }
    _validate(rec)
    _set_schedule(rec)
    with _lock:
        data = _load()
        data["tasks"][rec["id"]] = rec
        _save(data)
    return copy.deepcopy(rec)


def update(tid: str, **fields) -> Dict:
    changes = {k: v for k, v in fields.items() if k in EDITABLE}
    with _lock:
        data = _load()
        rec = _get(data, tid)
        new = {**copy.deepcopy(rec), **changes}
        _validate(new)
        if any(k in changes for k in ("date", "time", "repeat")):
            _set_schedule(new)
        _touch(new)
        data["tasks"][tid] = new
        _save(data)
        return copy.deepcopy(new)


def delete(tid: str) -> None:
    with _lock:
        data = _load()
        rec = _get(data, tid)
        if rec["gcal"]["event_id"]:
            data["gcal_deletes"].append(rec["gcal"]["event_id"])
        del data["tasks"][tid]
        _save(data)


def complete(tid: str, now: Optional[datetime] = None) -> Dict:
    now = now or datetime.now()
    with _lock:
        data = _load()
        rec = _get(data, tid)
        if _repeats(rec):
            # the Google series stays as it is: no need to send it again
            rec["date"], rec["time"] = rules.next_occurrence(rec, now)
            rec["due_override"] = ""
            rec["notified_for"] = ""
            _touch(rec, dirty=False)
        else:
            rec["status"] = "done"
            rec["done_at"] = now.strftime("%Y-%m-%dT%H:%M:%S")
            _touch(rec)
        _save(data)
        return copy.deepcopy(rec)


def reopen(tid: str) -> Dict:
    with _lock:
        data = _load()
        rec = _get(data, tid)
        rec["status"] = "open"
        rec["done_at"] = ""
        _touch(rec)
        _save(data)
        return copy.deepcopy(rec)


def snooze(tid: str, mode: str, now: Optional[datetime] = None) -> Dict:
    if mode not in SNOOZE_MODES:
        raise Invalid("Adiamento inválido")
    now = (now or datetime.now()).replace(second=0, microsecond=0)
    with _lock:
        data = _load()
        rec = _get(data, tid)
        if not rec["date"]:
            raise Invalid("Só dá para adiar tarefas com data")
        if mode == "10m":
            when = now + timedelta(minutes=10)
        elif mode == "1h":
            when = now + timedelta(hours=1)
        else:
            hh, mm = map(int, (rec["time"] or f"{rules.ALL_DAY_HOUR:02d}:00").split(":"))
            when = datetime.combine(now.date() + timedelta(days=1), datetime.min.time()).replace(hour=hh, minute=mm)
        rec["due_override"] = when.strftime("%Y-%m-%dT%H:%M")
        rec["notified_for"] = ""
        _touch(rec, dirty=not _repeats(rec))
        _save(data)
        return copy.deepcopy(rec)


def clear_done() -> int:
    with _lock:
        data = _load()
        done = [tid for tid, r in data["tasks"].items() if r["status"] == "done"]
        for tid in done:
            rec = data["tasks"].pop(tid)
            if rec["gcal"]["event_id"]:
                data["gcal_deletes"].append(rec["gcal"]["event_id"])
        _save(data)
        return len(done)


# ── Reminders ────────────────────────────────────────────────────────────────

def due_reminders(now: datetime) -> list:
    with _lock:
        data = _load()
    out = []
    for rec in data["tasks"].values():
        at = rules.remind_at(rec)
        if at is not None and at <= now and rec.get("notified_for") != rules.occurrence_key(rec):
            out.append(copy.deepcopy(rec))
    return out


def mark_notified(tid: str, key: str) -> None:
    with _lock:
        data = _load()
        rec = data["tasks"].get(tid)
        if rec:
            rec["notified_for"] = key
            _save(data)


# ── Google Calendar sync ─────────────────────────────────────────────────────

def pending_sync() -> list:
    with _lock:
        data = _load()
    return [copy.deepcopy(r) for r in data["tasks"].values() if r["gcal"]["dirty"]]


def mark_synced(tid: str, rev: int, event_id: str) -> None:
    with _lock:
        data = _load()
        rec = data["tasks"].get(tid)
        if rec is None:
            # deleted while its event was being sent: remove that event too
            if event_id:
                data["gcal_deletes"].append(event_id)
        else:
            rec["gcal"]["event_id"] = event_id
            if rec["gcal"]["rev"] == rev:
                rec["gcal"]["dirty"] = False
        _save(data)


def pending_deletes() -> list:
    with _lock:
        return list(_load()["gcal_deletes"])


def ack_delete(event_id: str) -> None:
    with _lock:
        data = _load()
        data["gcal_deletes"] = [e for e in data["gcal_deletes"] if e != event_id]
        _save(data)


def mark_all_dirty() -> None:
    with _lock:
        data = _load()
        for rec in data["tasks"].values():
            _touch(rec)
        _save(data)


def forget_events() -> None:
    """The calendar was wiped: no task has an event any more."""
    with _lock:
        data = _load()
        for rec in data["tasks"].values():
            rec["gcal"]["event_id"] = ""
            _touch(rec)
        data["gcal_deletes"] = []
        _save(data)
