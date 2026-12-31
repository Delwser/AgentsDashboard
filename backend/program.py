"""What only the installed program has: its settings, and the link between the server and the window.

The window (desktop/programa.py) attaches itself here; in the browser mode nobody does.
"""
from __future__ import annotations

import json
import os
import threading
from typing import Callable, Dict, List, Optional

import psutil

import agent_manager as am
import paths

SETTINGS_FILE = paths.DATA / "programa.json"
DEFAULTS: Dict = {
    "check_updates": True,
    "tray_notice_shown": False,      # "it goes on running here", only the first time
    "task_notice_shown": False,      # "the browser mode also starts with Windows", only once
    "import_offered": False,
    "email_seeded": False,           # the bundled e-mail agent was put on the list once
    "email_autostart_pending": False,  # it starts with the program after the first account
    "window": None,                  # [x, y, width, height]
    "last_update_check": 0,
    "latest": None,                  # {"version", "url"} seen on GitHub
    "updating": None,                # {"version"} the installer was called for, until the program opens again
}
_TYPES = {"window": list, "latest": dict, "updating": dict, "last_update_check": (int, float)}

_lock = threading.RLock()
_show: Optional[Callable[[str], None]] = None
_quit: Optional[Callable[[], None]] = None
_closed = False                              # the window came and went
_pending: List[Callable[[], None]] = []      # asked before there was a window
_asking = threading.Lock()
_voice: Optional[Callable[[Dict], None]] = None


# ─── Settings ─────────────────────────────────────────────────────────────────

def _valid(key: str, value) -> bool:
    if value is None:
        return DEFAULTS[key] is None
    kind = _TYPES.get(key, bool)
    return isinstance(value, kind) and (kind is bool or not isinstance(value, bool))


def settings() -> Dict:
    with _lock:
        try:
            saved = json.loads(SETTINGS_FILE.read_text("utf-8"))
        except (OSError, ValueError):
            saved = {}
        if not isinstance(saved, dict):
            saved = {}
        return {k: saved[k] if k in saved and _valid(k, saved[k]) else v for k, v in DEFAULTS.items()}


def update_settings(**fields) -> Dict:
    for key in fields:
        DEFAULTS[key]  # KeyError: a typo here must not be saved in silence
    with _lock:
        data = {**settings(), **fields}
        tmp = SETTINGS_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), "utf-8")
        os.replace(tmp, SETTINGS_FILE)
        return data


# ─── Window ───────────────────────────────────────────────────────────────────

def attach(show: Optional[Callable[[str], None]], quit: Optional[Callable[[], None]]) -> None:  # noqa: A002
    """The window is ready (or, with None, gone). What was asked while it was opening happens now."""
    global _show, _quit, _closed
    with _asking:
        _show, _quit, _closed = show, quit, show is None
        asked = [] if _closed else list(_pending)
        _pending.clear()
    for ask in asked:
        ask()


def _reset() -> None:
    """Back to "still opening" (tests)."""
    global _closed
    attach(None, None)
    _closed = False


def _when_ready(ask: Callable[[], None]) -> bool:
    """Keeps a request that came before the window. False if there is a window to do it now."""
    with _asking:
        if _show is None and not _closed:
            _pending.append(ask)
            return True
    return False


def show(route: str = "") -> None:
    if _when_ready(lambda: show(route)):
        return
    if _show is None:
        raise am.Conflict("O programa está fechando.")
    _show(route)


def on_voice(fn: Optional[Callable[[Dict], None]]) -> None:
    global _voice
    _voice = fn


def voice_changed(snap: Dict) -> None:
    if _voice:
        _voice(snap)


def _uses_included_python(pid: int) -> bool:
    """An environment's python.exe only launches the one it was made from, so look at the children too."""
    try:
        proc = psutil.Process(pid)
        family = [proc, *proc.children(recursive=True)]
    except psutil.Error:
        return False
    root = os.path.normcase(str(paths.ROOT)) + os.sep
    for p in family:
        try:
            if os.path.normcase(p.exe()).startswith(root):
                return True
        except psutil.Error:
            pass
    return False


def stopped_by_update() -> List[str]:
    """Names of the agents running now that an update has to stop."""
    return [a["name"] for a in am.list_agents() if a["pid"] and _uses_included_python(a["pid"])]


def request_quit(agents: str) -> None:
    """agents: "stop" all, "keep" them running, or stop only the "bundled" ones, whose files an
    update is about to replace."""
    if agents != "keep":
        for a in am.list_agents():
            if a["pid"] and (agents == "stop" or _uses_included_python(a["pid"])):
                try:
                    am.stop_agent(a["id"])
                except Exception as e:  # noqa: BLE001 - one stubborn agent must not hold the exit
                    print(f"[programa] não parou {a['id']}: {e}")
    if not _when_ready(lambda: _quit()) and _quit:
        _quit()
