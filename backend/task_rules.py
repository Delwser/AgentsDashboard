"""Date rules for tasks: when a task is due, which list group it belongs to,
when its reminder fires and where a repeating task goes next.

Pure functions over the task dict stored by tasks.py. Dates are local and
naive: "YYYY-MM-DD", times "HH:MM", a postponed moment "YYYY-MM-DDTHH:MM".
"""
from __future__ import annotations

import calendar
from datetime import date, datetime, time as dtime, timedelta
from typing import Optional

ALL_DAY_HOUR = 9  # reminders of all-day tasks count from 09:00


def parse_date(s: str) -> Optional[date]:
    return date.fromisoformat(s) if s else None


def _parse_time(s: str) -> dtime:
    hh, mm = map(int, s.split(":"))
    return dtime(hh, mm)


def scheduled_at(task: dict) -> Optional[datetime]:
    if task.get("due_override"):
        return datetime.fromisoformat(task["due_override"])
    d = parse_date(task.get("date", ""))
    if d is None:
        return None
    return datetime.combine(d, _parse_time(task["time"]) if task.get("time") else dtime(0, 0))


def is_all_day(task: dict) -> bool:
    return bool(task.get("date")) and not task.get("time") and not task.get("due_override")


def occurrence_key(task: dict) -> str:
    if task.get("due_override"):
        return task["due_override"]
    if not task.get("date"):
        return ""
    return f"{task['date']}T{task.get('time') or 'dia'}"


def remind_at(task: dict) -> Optional[datetime]:
    if task.get("status") == "done" or not task.get("date") or task.get("remind") is None:
        return None
    if task.get("due_override"):
        return datetime.fromisoformat(task["due_override"])
    if is_all_day(task):
        base = datetime.combine(parse_date(task["date"]), dtime(ALL_DAY_HOUR, 0))
    else:
        base = scheduled_at(task)
    return base - timedelta(minutes=task["remind"])


def group_of(task: dict, now: datetime) -> str:
    if task.get("status") == "done":
        return "done"
    at = scheduled_at(task)
    if at is None:
        return "nodate"
    if is_all_day(task):
        if at.date() < now.date():
            return "overdue"
    elif at < now:
        return "overdue"
    days = (at.date() - now.date()).days
    if days <= 0:
        return "today"
    return "tomorrow" if days == 1 else "upcoming"


def matches(repeat: dict, series_start: date, d: date) -> bool:
    kind = repeat.get("kind", "none")
    if kind == "daily":
        return True
    if kind == "weekly":
        return d.weekday() == series_start.weekday()
    if kind == "weekdays":
        return d.weekday() in repeat.get("days", [])
    if kind == "monthly":
        last = calendar.monthrange(d.year, d.month)[1]
        return d.day == min(series_start.day, last)
    return False


def first_on_or_after(repeat: dict, series_start: date, d: date) -> date:
    if repeat.get("kind", "none") == "none":
        return d
    for i in range(400):  # every rule matches at least once a month or week
        cand = d + timedelta(days=i)
        if matches(repeat, series_start, cand):
            return cand
    raise ValueError("repetição sem nenhuma data válida")


def next_occurrence(task: dict, now: datetime) -> tuple[str, str]:
    """Next date of a repeating task once the current one is done: the first
    rule date after the current one that is still ahead of `now`."""
    rep = task["repeat"]
    cur = parse_date(task["date"])
    start = parse_date(task.get("series_start", "")) or cur
    d = first_on_or_after(rep, start, cur + timedelta(days=1))
    if task.get("time"):
        t = _parse_time(task["time"])
        while datetime.combine(d, t) <= now:
            d = first_on_or_after(rep, start, d + timedelta(days=1))
    else:
        while d < now.date():
            d = first_on_or_after(rep, start, d + timedelta(days=1))
    return d.isoformat(), task.get("time", "")
