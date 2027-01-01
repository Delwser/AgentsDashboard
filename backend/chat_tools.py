"""The AI tools the Conversa page can use, what of them is on this PC, and signing in to them."""
from __future__ import annotations

import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Dict, List

import chat_claude
from chat_provider import Problem, Provider, clean_env

# in the order they are tried the first time
ALL: Dict[str, Provider] = {p.id: p for p in (chat_claude.Claude(),)}
FRESH_S = 60

_lock = threading.Lock()
_seen: List[Dict] = []
_seen_at = 0.0


def missing(p: Provider) -> str:
    return f"Não achei {p.name} neste PC. Instale e toque em Verificar de novo."


def _look(p: Provider) -> Dict:
    state = "missing"
    try:
        exe = p.find()
        if exe:
            state = "ready" if p.login_state(exe) == "ok" else "out"
    except Exception as e:  # noqa: BLE001 - whatever one of them does, the others still have to be shown
        print(f"[conversa] {p.id}: {type(e).__name__}", flush=True)
        state = "out"  # it is there, but did not answer
    return {"id": p.id, "name": p.name, "state": state, "levels": list(p.levels), "site": p.site, "note": p.note}


def look(fresh: bool = False) -> List[Dict]:
    """What is on this PC. Asks the tools themselves; their login files are never opened."""
    global _seen, _seen_at
    with _lock:
        if fresh or not _seen or time.monotonic() - _seen_at > FRESH_S:
            with ThreadPoolExecutor(max(1, len(ALL))) as pool:
                _seen = list(pool.map(_look, ALL.values()))
            _seen_at = time.monotonic()
        return [dict(i) for i in _seen]


def forget() -> None:
    global _seen
    with _lock:
        _seen = []


def open_login(p: Provider, done: Callable[[], None]) -> None:
    """The tool's own sign-in, in its own window. `done` when the window closes."""
    exe = p.find()
    if not exe:
        raise Problem(missing(p))
    try:
        window = subprocess.Popen(p.login_argv(exe), env=clean_env(os.environ),
                                  creationflags=subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0)
    except OSError as e:
        raise Problem(f"Não consegui abrir o login de {p.name} ({type(e).__name__}).") from None

    def wait() -> None:
        window.wait()
        done()
    threading.Thread(target=wait, daemon=True, name="chat-login").start()
