"""Task reminders as Windows notifications, sent by the dashboard itself.

The dashboard starts with Windows, so reminders arrive with the browser closed.
Clicking one opens the Tarefas tab on that task. Reminders missed while the PC
was off are sent at startup; more than three become a single notification.
"""
from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Callable

import paths
import task_rules as rules
import tasks

PANEL_URL = "http://localhost:51555"
MISSED_LIMIT = 3
spoken: Callable = lambda tasks, now: None  # the voice assistant, when it is there


def link(task_id: str = "") -> str:
    """Address of the Tarefas page; the installed program opens its own window, not the browser."""
    base = "agentsdashboard:" if paths.PROGRAM else f"{PANEL_URL}/"
    return f"{base}#/tarefas/{task_id}".rstrip("/")


def notify(title: str, body: str, url: str) -> None:
    from winotify import Notification, audio  # Windows only; imported late for tests elsewhere

    toast = Notification(app_id="AgentsDashboard", title=title, msg=body, launch=url)
    toast.set_audio(audio.Reminder, loop=False)
    toast.show()


def when_text(task: dict, now: datetime) -> str:
    at = rules.scheduled_at(task)
    days = (at.date() - now.date()).days
    day = {0: "Hoje", 1: "Amanhã", -1: "Ontem"}.get(days, at.strftime("%d/%m"))
    if rules.is_all_day(task):
        return f"{day} (dia inteiro)"
    return f"{day} às {at.strftime('%H:%M')}"


def _body(task: dict, now: datetime) -> str:
    text = when_text(task, now)
    note = (task.get("note") or "").strip().splitlines()
    return f"{text}\n{note[0][:120]}" if note else text


def check(now: datetime, first_run: bool, send=notify) -> int:
    """Send the reminders that are due. Returns how many notifications went out."""
    due = tasks.due_reminders(now)
    if not due:
        return 0
    if first_run and len(due) > MISSED_LIMIT:
        messages = [("Lembretes perdidos", f"Você tem {len(due)} lembretes perdidos", link())]
    else:
        messages = [(t["title"], _body(t, now), link(t["id"])) for t in due]
    # Marked first: a broken notification must not repeat every few seconds
    for t in due:
        tasks.mark_notified(t["id"], rules.occurrence_key(t))
    for msg in messages:
        try:
            send(*msg)
        except Exception as e:  # noqa: BLE001
            print(f"[reminders] {e}")
    try:
        spoken(due, now)
    except Exception as e:  # noqa: BLE001
        print(f"[reminders] voz: {e}")
    return len(messages)


async def reminder_loop(interval: float = 20) -> None:
    first = True
    while True:
        try:
            await asyncio.to_thread(check, datetime.now(), first)
            first = False
        except Exception as e:  # keep the loop alive no matter what
            print(f"[reminders] {e}")
        await asyncio.sleep(interval)
