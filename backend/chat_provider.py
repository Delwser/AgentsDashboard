"""What every AI tool of the Conversa page offers, whatever its program is like.

The person installed the tool and signed in to it. The dashboard only runs that program: it never opens
its login files, and never uses its login anywhere else.

Events, the same for all: {"kind": "session", "id"}, {"kind": "start"} (a new text begins; what came before
it was not the answer), {"kind": "delta", "text"}, {"kind": "done", "text"},
{"kind": "login"} (it has to sign in again) and {"kind": "failed", "text"}.
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
from typing import Callable, Dict, List, Mapping, Optional, Tuple

import psutil

import paths

FOLDER = paths.DATA / "conversa"
EMPTY = FOLDER / "vazia"      # where every tool runs: nothing in it, and the same always, or conversations can't go on
# With these the tool would charge by use, or talk to someone else, instead of using the person's plan
KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDECODE",
        "OPENAI_API_KEY", "OPENAI_BASE_URL", "CODEX_API_KEY",
        "GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GEMINI_BASE_URL", "AGY_ADC_AUTH")


class Problem(Exception):
    """A message for the person."""


class Running:
    """A tool's program, open, talking in JSON lines."""
    token = ""      # what the bridge shows when it asks for a permission, if that is how this tool asks

    def __init__(self, argv: List[str], env: Mapping[str, str], on_exit: Callable[[str], None]):
        self._lines: queue.Queue = queue.Queue()  # to its input; None = it ended
        self._errors = ""
        self._proc = subprocess.Popen(argv, cwd=EMPTY, env=dict(env), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        self._drain = threading.Thread(target=self._read_errors, daemon=True, name="chat-errors")
        self._drain.start()
        threading.Thread(target=self._write, daemon=True, name="chat-writer").start()
        threading.Thread(target=self._read, args=(on_exit,), daemon=True, name="chat-reader").start()

    def _read_errors(self) -> None:
        for line in self._proc.stderr:
            self._errors = (self._errors + line.decode("utf-8", "replace"))[-500:]

    def _read(self, on_exit: Callable[[str], None]) -> None:
        for line in self._proc.stdout:
            try:
                message = json.loads(line.decode("utf-8", "replace"))
            except ValueError:
                continue
            if isinstance(message, dict):
                try:
                    self.receive(message)
                except Exception as e:  # noqa: BLE001 - one odd line must not end the conversation
                    print(f"[conversa] {type(e).__name__}", flush=True)
        self._proc.wait()
        self._lines.put(None)
        self._drain.join(1)
        self.closed()
        on_exit(self._errors.strip())

    def write(self, message: Dict) -> None:
        """Never waits: a program that isn't reading must not hold whoever is sending."""
        self._lines.put((json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8"))

    def _write(self) -> None:
        while (line := self._lines.get()) is not None:
            try:
                self._proc.stdin.write(line)
                self._proc.stdin.flush()
            except (OSError, ValueError):
                return  # it died; on_exit takes care

    def stop(self) -> None:
        """At once, with everything it opened."""
        try:
            me = psutil.Process(self._proc.pid)
            family = [*me.children(recursive=True), me]
        except psutil.Error:
            return
        for p in family:
            try:
                p.kill()
            except psutil.Error:
                pass

    # ── each tool's own ──
    def send(self, text: str) -> None:
        raise NotImplementedError

    def receive(self, message: Dict) -> None:
        raise NotImplementedError

    def closed(self) -> None:
        """The program ended: clean up."""


class Provider:
    id: str
    name: str
    levels: Tuple[str, ...]
    site: str
    note: str

    def find(self) -> Optional[str]:
        raise NotImplementedError

    def login_state(self, exe: str) -> str:
        """"ok" or "out"."""
        raise NotImplementedError

    def login_argv(self, exe: str) -> List[str]:
        raise NotImplementedError

    def open(self, exe: str, cfg: Dict, session: Optional[str], on_event: Callable, on_ask: Callable,
             on_exit: Callable) -> Running:
        """`cfg`: level, folders, and the bridge's file and address. OSError or Problem if it does not open."""
        raise NotImplementedError


def clean_env(env: Mapping[str, str]) -> Dict[str, str]:
    return {k: v for k, v in env.items() if k.upper() not in KEYS}
