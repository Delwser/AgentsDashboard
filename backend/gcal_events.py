"""Turn a task into a Google Calendar event (and into a "create event" link).

Pure functions: gcal_sync.py sends what event_body() builds, and the page's
"Colocar na Agenda" button opens template_url().
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Optional
from urllib.parse import urlencode

import task_rules as rules

TIMEZONE = "America/Sao_Paulo"
EVENT_MINUTES = 30
COLORS = {"high": "11", "medium": "5", "low": "9"}  # Tomate, Banana, Mirtilo
FOOTER = "Criada pelo AgentsDashboard"
WEEKDAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
TEMPLATE_BASE = "https://calendar.google.com/calendar/render?"


def should_have_event(task: dict) -> bool:
    return task.get("status") == "open" and bool(task.get("date"))


def rrule(repeat: dict, series_start: date) -> Optional[str]:
    kind = repeat.get("kind", "none")
    if kind == "daily":
        return "RRULE:FREQ=DAILY"
    if kind == "weekly":
        return "RRULE:FREQ=WEEKLY"
    if kind == "weekdays":
        return "RRULE:FREQ=WEEKLY;BYDAY=" + ",".join(WEEKDAYS[d] for d in sorted(repeat["days"]))
    if kind == "monthly":
        day = series_start.day
        if day <= 28:
            return f"RRULE:FREQ=MONTHLY;BYMONTHDAY={day}"
        # months without that day fall back to their last day, as in the panel
        days = ",".join(str(d) for d in range(28, day + 1))
        return f"RRULE:FREQ=MONTHLY;BYMONTHDAY={days};BYSETPOS=-1"
    return None


def _repeats(task: dict) -> bool:
    return task["repeat"].get("kind", "none") != "none"


def _start(task: dict) -> tuple[Optional[datetime], date]:
    """(start moment or None for all-day, start day)."""
    if _repeats(task):
        day = rules.parse_date(task.get("series_start") or task["date"])
        if task.get("time"):
            hh, mm = map(int, task["time"].split(":"))
            return datetime.combine(day, datetime.min.time()).replace(hour=hh, minute=mm), day
        return None, day
    if rules.is_all_day(task):
        return None, rules.parse_date(task["date"])
    at = rules.scheduled_at(task)
    return at, at.date()


def _description(task: dict) -> str:
    note = (task.get("note") or "").strip()
    return f"{note}\n\n{FOOTER}" if note else FOOTER


def event_body(task: dict) -> dict:
    at, day = _start(task)
    no_reminder = {"useDefault": False, "overrides": []}
    if at is not None:
        end = at + timedelta(minutes=EVENT_MINUTES)
        body = {
            "start": {"dateTime": at.strftime("%Y-%m-%dT%H:%M:00"), "timeZone": TIMEZONE},
            "end": {"dateTime": end.strftime("%Y-%m-%dT%H:%M:00"), "timeZone": TIMEZONE},
            "reminders": no_reminder if task.get("remind") is None else
            {"useDefault": False, "overrides": [{"method": "popup", "minutes": task["remind"]}]},
        }
    else:
        body = {
            "start": {"date": day.isoformat()},
            "end": {"date": (day + timedelta(days=1)).isoformat()},
            "reminders": no_reminder if task.get("remind") is None else {"useDefault": True},
        }
    body["summary"] = task["title"]
    body["description"] = _description(task)
    if task.get("priority") in COLORS:
        body["colorId"] = COLORS[task["priority"]]
    rule = rrule(task["repeat"], day) if _repeats(task) else None
    if rule:
        body["recurrence"] = [rule]
    body["extendedProperties"] = {"private": {"task_id": task["id"]}}
    return body


def template_url(task: dict) -> str:
    if not task.get("date"):
        return ""
    at, day = _start(task)
    if at is not None:
        end = at + timedelta(minutes=EVENT_MINUTES)
        dates = f"{at:%Y%m%dT%H%M%S}/{end:%Y%m%dT%H%M%S}"
    else:
        dates = f"{day:%Y%m%d}/{day + timedelta(days=1):%Y%m%d}"
    params = {"action": "TEMPLATE", "text": task["title"], "dates": dates,
              "details": _description(task), "ctz": TIMEZONE}
    if _repeats(task):
        params["recur"] = rrule(task["repeat"], day)
    return TEMPLATE_BASE + urlencode(params)
