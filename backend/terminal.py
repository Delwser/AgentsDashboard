"""Interactive terminals (PowerShell, cmd, Git Bash, Python) served over WebSocket.

Each terminal is a real pseudo-console (ConPTY via pywinpty), so colors,
input(), Ctrl+C, progress bars and full-screen programs work like in a normal
window. Sessions live on the server: closing or reloading the page keeps them
running, and reopening replays the recent output.
"""
from __future__ import annotations

import asyncio
import os
import shutil
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Dict, Optional, Set

from winpty import PtyProcess

import agent_manager as am

MAX_SESSIONS = 12
SCROLLBACK_CHARS = 300_000  # replayed when a page (re)attaches

_loop: Optional[asyncio.AbstractEventLoop] = None
_sessions: Dict[str, "Session"] = {}
_lock = threading.Lock()


class TerminalError(Exception):
    pass


def _enable_ctrl_c() -> None:
    """Let Ctrl+C reach the programs run inside the terminals.

    `start /B` (used by start.bat) launches the dashboard with Ctrl+C ignored,
    and every child process inherits that flag, so Ctrl+C in a terminal would
    never stop `ping` or a Python script. Clearing it here makes the shells we
    spawn start with normal Ctrl+C handling. The dashboard itself has no
    console of its own to receive one.
    """
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)
    except Exception:  # noqa: BLE001
        pass


_enable_ctrl_c()


# ─── Available shells ─────────────────────────────────────────────────────────

def _find(*candidates: str) -> Optional[str]:
    for c in candidates:
        if os.path.isabs(c):
            if os.path.isfile(c):
                return c
        else:
            found = shutil.which(c)
            if found:
                return found
    return None


def available_shells() -> list:
    shells = []
    pwsh = _find("pwsh.exe", r"C:\Program Files\PowerShell\7\pwsh.exe")
    if pwsh:
        shells.append({"id": "pwsh", "name": "PowerShell 7", "argv": [pwsh, "-NoLogo"]})
    ps = _find("powershell.exe")
    if ps:
        shells.append({"id": "powershell", "name": "PowerShell", "argv": [ps, "-NoLogo"]})
    cmd = _find("cmd.exe")
    if cmd:
        shells.append({"id": "cmd", "name": "Prompt de Comando", "argv": [cmd]})
    bash = _find(r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files (x86)\Git\bin\bash.exe")
    if bash:
        shells.append({"id": "bash", "name": "Git Bash", "argv": [bash, "--login", "-i"]})
    shells.append({"id": "python", "name": "Python", "argv": [sys.executable, "-q"]})
    return shells


def _shell(shell_id: str) -> dict:
    for s in available_shells():
        if s["id"] == shell_id:
            return s
    raise TerminalError(f"Shell indisponível: {shell_id}")


def default_cwd() -> str:
    # The folder that holds the dashboard (e.g. C:\Projetos), where the projects live.
    return str(Path(__file__).resolve().parent.parent.parent)


# ─── Session ──────────────────────────────────────────────────────────────────

class Session:
    def __init__(self, shell: dict, cwd: str, title: str, env: dict,
                 agent_id: Optional[str], cols: int, rows: int):
        self.id = uuid.uuid4().hex[:8]
        self.shell_id = shell["id"]
        self.title = title
        self.cwd = cwd
        self.agent_id = agent_id
        self.created_at = time.strftime("%Y-%m-%dT%H:%M:%S")
        self.exit_code: Optional[int] = None
        self.alive = True
        self.buffer = ""
        self.subscribers: Set[asyncio.Queue] = set()
        self._buf_lock = threading.Lock()
        self.pty = PtyProcess.spawn(shell["argv"], cwd=cwd, env=env, dimensions=(rows, cols))
        self.pid = self.pty.pid
        threading.Thread(target=self._reader, daemon=True).start()

    def info(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "shell": self.shell_id,
            "cwd": self.cwd,
            "agent_id": self.agent_id,
            "pid": self.pid,
            "alive": self.alive,
            "exit_code": self.exit_code,
            "created_at": self.created_at,
        }

    # Output: PTY thread -> buffer + every attached page
    def _reader(self) -> None:
        while True:
            try:
                data = self.pty.read(8192)
            except EOFError:
                break
            except Exception:  # noqa: BLE001 - PTY closed underneath us
                break
            if data:
                self._emit({"t": "o", "d": data}, data)
        self.alive = False
        try:
            self.pty.wait()
        except Exception:  # noqa: BLE001
            pass
        self.exit_code = self.pty.exitstatus
        note = f"\r\n\x1b[90m[processo encerrado, código {self.exit_code}]\x1b[0m\r\n"
        self._emit({"t": "x", "code": self.exit_code, "d": note}, note)

    def _emit(self, msg: dict, text: str) -> None:
        with self._buf_lock:
            self.buffer = (self.buffer + text)[-SCROLLBACK_CHARS:]
            subs = list(self.subscribers)
        if _loop:
            for q in subs:
                _loop.call_soon_threadsafe(q.put_nowait, msg)

    def attach(self) -> tuple:
        q: asyncio.Queue = asyncio.Queue()
        with self._buf_lock:
            self.subscribers.add(q)
            replay = self.buffer
        return q, replay

    def detach(self, q: asyncio.Queue) -> None:
        with self._buf_lock:
            self.subscribers.discard(q)

    # Input
    def write(self, data: str) -> None:
        if self.alive:
            self.pty.write(data)

    def resize(self, cols: int, rows: int) -> None:
        if self.alive and cols > 0 and rows > 0:
            try:
                self.pty.setwinsize(rows, cols)
            except Exception:  # noqa: BLE001
                pass

    def kill(self) -> None:
        if self.alive:
            try:
                am._kill_tree(self.pid, timeout=2)  # shell and whatever it started
            except Exception:  # noqa: BLE001
                pass
            try:
                self.pty.terminate(force=True)
            except Exception:  # noqa: BLE001
                pass


# ─── Public API ───────────────────────────────────────────────────────────────

def set_loop(loop: asyncio.AbstractEventLoop) -> None:
    global _loop
    _loop = loop


def list_sessions() -> list:
    with _lock:
        return [s.info() for s in _sessions.values()]


def get(session_id: str) -> Session:
    s = _sessions.get(session_id)
    if not s:
        raise TerminalError("Terminal não encontrado")
    return s


def create(shell_id: str = "powershell", cwd: str = "", agent_id: str = "",
           command: str = "", title: str = "", cols: int = 120, rows: int = 30) -> dict:
    with _lock:
        if sum(1 for s in _sessions.values() if s.alive) >= MAX_SESSIONS:
            raise TerminalError(f"Limite de {MAX_SESSIONS} terminais abertos")

    shell = _shell(shell_id)
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["TERM"] = "xterm-256color"
    env["COLORTERM"] = "truecolor"
    banner = ""

    agent = None
    if agent_id:
        agent = am.get_agent(agent_id)
        cwd = cwd or agent["folder"]
        title = title or agent["name"]
        # Put the interpreter the dashboard uses for this agent first on PATH,
        # so `python`/`pip` here behave exactly like the Start button. No
        # Activate.ps1 needed (it is often blocked by the execution policy).
        python = am.find_agent_python(agent["folder"], fresh=True)
        scripts = Path(python).parent
        env["PATH"] = str(scripts) + os.pathsep + env.get("PATH", "")
        env["VIRTUAL_ENV"] = str(scripts.parent)
        if python != sys.executable:
            banner = f"\x1b[90m[venv do agente ativo: {scripts.parent}]\x1b[0m\r\n"
        else:
            broken = am.broken_venv(agent["folder"])
            if broken:
                banner = (f"\x1b[33m[aviso: o venv {broken['path']} está quebrado (o Python base "
                          f"{broken['home']} não existe); usando o Python do dashboard]\x1b[0m\r\n")
            else:
                banner = "\x1b[90m[sem venv na pasta; usando o Python do dashboard]\x1b[0m\r\n"

    cwd = os.path.normpath(cwd) if cwd else default_cwd()
    if not os.path.isdir(cwd):
        raise TerminalError(f"Pasta não encontrada: {cwd}")

    with _lock:
        n = sum(1 for s in _sessions.values() if s.shell_id == shell_id) + 1
    title = title or (shell["name"] if n == 1 else f"{shell['name']} {n}")

    try:
        session = Session(shell, cwd, title, env, agent_id or None, cols, rows)
    except Exception as e:  # noqa: BLE001
        raise TerminalError(f"Não foi possível abrir o terminal: {e}")

    if banner:
        session._emit({"t": "o", "d": banner}, banner)
    with _lock:
        _sessions[session.id] = session

    if command:
        # Give the shell a moment to draw its prompt, then type the command.
        def _type():
            time.sleep(0.8 if shell_id != "bash" else 1.5)
            # Each line is typed and run in turn, like pasting a script.
            lines = command.replace("\r\n", "\n").rstrip("\n").split("\n")
            session.write("\r".join(lines) + "\r")
        threading.Thread(target=_type, daemon=True).start()

    return session.info()


def rename(session_id: str, title: str) -> dict:
    s = get(session_id)
    s.title = title.strip()[:60] or s.title
    return s.info()


def close(session_id: str) -> None:
    with _lock:
        s = _sessions.pop(session_id, None)
    if not s:
        raise TerminalError("Terminal não encontrado")
    s.kill()


def close_all() -> None:
    with _lock:
        sessions = list(_sessions.values())
        _sessions.clear()
    for s in sessions:
        s.kill()


def run_command_for_agent(agent: dict) -> str:
    """The command line that runs an agent's script, for the 'run in terminal' button."""
    script = agent["script"]
    args = agent.get("args") or ""
    quoted = f'"{script}"' if " " in script else script
    return f"python {quoted} {args}".strip()
