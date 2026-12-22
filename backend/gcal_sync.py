"""One-way sync of tasks to Google Calendar (panel → Agenda).

Tasks with a date become events in a calendar of their own, "Tarefas do
painel". Saving a task never waits for Google: tasks.py marks it dirty and the
loop here sends it a few seconds later, retrying while there is no internet.

Local files, all kept out of git:
  google_client.json  OAuth client the user downloads from Google Cloud
  google_token.json   the login token (never logged, never sent to the page)
  gcal.json           on/off switch, calendar id, last sync time
"""
from __future__ import annotations

import asyncio
import json
import os
import threading
import time

import paths
import tasks
from gcal_events import TIMEZONE, event_body, should_have_event

CONFIG_FILE = paths.DATA / "gcal.json"
TOKEN_FILE = paths.DATA / "google_token.json"
CLIENT_FILE = paths.DATA / "google_client.json"

SCOPES = ["https://www.googleapis.com/auth/calendar.app.created"]
CALENDAR_NAME = "Tarefas do painel"
HTTP_TIMEOUT = 20
LOOP_SECONDS = 5
MAX_BACKOFF = 300

_lock = threading.RLock()
# Not saved: worked out again after a restart
_runtime = {"connecting": False, "offline": False, "reauth": False, "error": ""}


class Offline(Exception):
    """No internet or Google is having trouble: try again later."""


class Reauth(Exception):
    """The login is missing, expired or revoked: the user must connect again."""


class Invalid(Exception):
    pass


class CalendarGone(Exception):
    """The calendar was deleted on Google's side."""


class Rejected(Exception):
    """Google refused this one event (bad request): retrying won't help."""


class _Gone(Exception):
    pass


# ── Config ───────────────────────────────────────────────────────────────────

def _load_config() -> dict:
    cfg = {"enabled": False, "calendar_id": "", "last_sync": ""}
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):  # missing, bad JSON or bad UTF-8: defaults
        return cfg
    if isinstance(saved, dict):
        cfg.update({k: saved[k] for k in cfg if k in saved})
        cfg["enabled"] = cfg["enabled"] is True
    return cfg


def _update_config(**changes) -> dict:
    with _lock:
        cfg = _load_config()
        cfg.update(changes)
        tmp = CONFIG_FILE.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        os.replace(tmp, CONFIG_FILE)
        return cfg


def _client_file() -> str:
    return str(CLIENT_FILE) if paths.PROGRAM else "backend/google_client.json"


def _guide() -> str:
    """The program does not bring the docs folder."""
    doc = "docs/google-agenda.md"
    return f"https://github.com/Delwser/AgentsDashboard/blob/main/{doc}" if paths.PROGRAM else doc


def status() -> dict:
    cfg = _load_config()
    configured, connected = CLIENT_FILE.exists(), TOKEN_FILE.exists()
    pending = len(tasks.pending_sync()) + len(tasks.pending_deletes())
    if _runtime["connecting"]:
        state = "connecting"
    elif not configured:
        state = "no_client"
    elif not connected:
        state = "disconnected"
    elif _runtime["reauth"]:
        state = "reauth"
    elif not cfg["enabled"]:
        state = "off"
    elif _runtime["offline"]:
        state = "offline"
    elif pending:
        state = "syncing"
    else:
        state = "ok"
    return {"configured": configured, "connected": connected, "enabled": bool(cfg["enabled"]),
            "state": state, "last_sync": cfg["last_sync"], "error": _runtime["error"], "pending": pending,
            "client_file": _client_file(), "guide": _guide()}


def set_enabled(on: bool) -> dict:
    _update_config(enabled=bool(on))
    if on:
        tasks.mark_all_dirty()  # also sends what changed while sync was off
    return status()


# ── Login ────────────────────────────────────────────────────────────────────

def start_connect() -> dict:
    if not CLIENT_FILE.exists():
        raise Invalid(f"Falta o arquivo {_client_file()} (veja {_guide()})")
    with _lock:
        if not _runtime["connecting"]:
            _runtime.update(connecting=True, error="")
            threading.Thread(target=_connect_worker, daemon=True).start()
    return status()


def _connect_worker() -> None:
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow

        flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), SCOPES)
        creds = flow.run_local_server(
            port=0, open_browser=True, timeout_seconds=300,
            success_message="Conta Google conectada ao painel. Pode fechar esta aba.")
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
        _runtime.update(reauth=False, offline=False, error="")
        set_enabled(True)  # connecting means the user wants the sync on
    except Exception as e:  # noqa: BLE001
        _runtime["error"] = f"Não deu para conectar: {e}"
        print(f"[gcal] conectar: {e}")
    finally:
        _runtime["connecting"] = False


# ── Google client ────────────────────────────────────────────────────────────

def _call(fn):
    """Run one API request, turning Google's errors into ours."""
    import httplib2
    from google.auth.exceptions import RefreshError, TransportError
    from googleapiclient.errors import HttpError

    try:
        return fn()
    except HttpError as e:
        code = e.resp.status
        if code in (404, 410):
            raise _Gone() from e
        if code == 429 or code >= 500 or (code == 403 and b"ateLimit" in (e.content or b"")):
            raise Offline(f"Google respondeu {code}") from e
        if code in (401, 403):
            raise Reauth(f"Google respondeu {code}") from e
        raise Rejected(f"Google recusou ({code})") from e
    except RefreshError as e:
        raise Reauth(str(e)) from e
    except (TransportError, httplib2.HttpLib2Error, OSError, TimeoutError) as e:
        raise Offline(str(e)) from e


class GoogleCalendar:
    def __init__(self, creds):
        import httplib2
        from google_auth_httplib2 import AuthorizedHttp
        from googleapiclient.discovery import build

        http = AuthorizedHttp(creds, http=httplib2.Http(timeout=HTTP_TIMEOUT))
        self.svc = build("calendar", "v3", http=http, cache_discovery=False)

    def create_calendar(self, name: str, tz: str) -> str:
        body = {"summary": name, "timeZone": tz}
        return _call(lambda: self.svc.calendars().insert(body=body).execute())["id"]

    def upsert_event(self, cal_id: str, event_id: str, body: dict) -> str:
        if event_id:
            try:
                return _call(lambda: self.svc.events().update(
                    calendarId=cal_id, eventId=event_id, body=body).execute())["id"]
            except _Gone:
                pass  # deleted on Google's side: create it again
        try:
            return _call(lambda: self.svc.events().insert(calendarId=cal_id, body=body).execute())["id"]
        except _Gone as e:
            raise CalendarGone() from e

    def delete_event(self, cal_id: str, event_id: str) -> None:
        try:
            _call(lambda: self.svc.events().delete(calendarId=cal_id, eventId=event_id).execute())
        except _Gone:
            pass

    def delete_calendar(self, cal_id: str) -> None:
        try:
            _call(lambda: self.svc.calendars().delete(calendarId=cal_id).execute())
        except _Gone:
            pass


def load_client() -> GoogleCalendar:
    if not TOKEN_FILE.exists():
        raise Reauth("Conta Google não conectada")
    from google.auth.exceptions import RefreshError, TransportError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if not creds.valid:
        if not (creds.expired and creds.refresh_token):
            raise Reauth("Login do Google inválido")
        try:
            creds.refresh(Request())
        except RefreshError as e:
            raise Reauth(str(e)) from e
        except TransportError as e:
            raise Offline(str(e)) from e
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    return GoogleCalendar(creds)


# ── Sync ─────────────────────────────────────────────────────────────────────

def sync_once(client) -> int:
    """Send every pending change. Offline/Reauth propagate; whatever was not
    sent stays pending for the next try."""
    ops = 0
    cal = _load_config()["calendar_id"]
    if not cal:
        cal = client.create_calendar(CALENDAR_NAME, TIMEZONE)
        _update_config(calendar_id=cal)
    for eid in tasks.pending_deletes():
        client.delete_event(cal, eid)
        tasks.ack_delete(eid)
        ops += 1
    for t in tasks.pending_sync():
        rev, eid = t["gcal"]["rev"], t["gcal"]["event_id"]
        if should_have_event(t):
            try:
                new_id = client.upsert_event(cal, eid, event_body(t))
            except CalendarGone:
                # someone deleted the calendar on Google: start over next time
                _update_config(calendar_id="")
                tasks.forget_events()
                return ops
            except Rejected as e:
                print(f"[gcal] {t['title']!r}: {e}")
                _runtime["error"] = f"O Google recusou a tarefa \"{t['title']}\""
                tasks.mark_synced(t["id"], rev, eid)  # don't retry it forever
                continue
            tasks.mark_synced(t["id"], rev, new_id)
            ops += 1
        elif eid:
            client.delete_event(cal, eid)
            tasks.mark_synced(t["id"], rev, "")
            ops += 1
        else:
            tasks.mark_synced(t["id"], rev, "")
    _update_config(last_sync=time.strftime("%Y-%m-%dT%H:%M:%S"))
    return ops


def clear_calendar(client) -> None:
    """Delete the panel's calendar on Google and turn the sync off."""
    cal = _load_config()["calendar_id"]
    if cal and client is not None:
        client.delete_calendar(cal)
    _update_config(calendar_id="", enabled=False)
    tasks.forget_events()


def _has_work(cfg: dict) -> bool:
    return not cfg["calendar_id"] or bool(tasks.pending_sync()) or bool(tasks.pending_deletes())


async def _sync_step(delay: float) -> float:
    """One pass of the sync loop. Returns the wait before the next pass. Never raises."""
    try:
        cfg = _load_config()
        if (not cfg["enabled"] or not TOKEN_FILE.exists() or _runtime["reauth"]
                or _runtime["connecting"] or not _has_work(cfg)):
            return 0
        _runtime["error"] = ""  # sync_once may set a new one (a refused event)
        await asyncio.to_thread(lambda: sync_once(load_client()))
        _runtime["offline"] = False
        return 0
    except Offline as e:
        _runtime.update(offline=True, error="Sem internet — tentando de novo")
        print(f"[gcal] offline: {e}")
    except Reauth as e:
        _runtime.update(reauth=True, error="Reconecte a conta Google")
        print(f"[gcal] login: {e}")
        return 0
    except Exception as e:  # keep the loop alive no matter what
        _runtime["error"] = f"Erro na sincronização: {e}"
        print(f"[gcal] {e}")
    return min(MAX_BACKOFF, max(30, delay * 2))


async def sync_loop() -> None:
    delay = 0
    while True:
        await asyncio.sleep(max(LOOP_SECONDS, delay))
        delay = await _sync_step(delay)
