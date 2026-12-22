"""Process management and persistence for the dashboard's agents.

Each agent is a Python script started as a child process. Its stdout/stderr go
to a log file (logs/<id>.log), so:
  * the pipe never fills up and blocks the agent;
  * the output survives a dashboard restart;
  * an agent keeps running if the dashboard is closed, and is picked up
    again (by PID + creation time) when the dashboard comes back.
"""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import threading
import time
from pathlib import Path
from typing import Dict, Optional

import psutil

import paths

AGENTS_FILE = paths.DATA / "agents.json"
LOGS_DIR = paths.LOGS

IS_WINDOWS = os.name == "nt"
CPU_COUNT = psutil.cpu_count() or 1

# Auto-restart policy: up to MAX_CRASH_STREAK restarts in a row, with growing
# delay. A run that lasts STABLE_AFTER_S seconds resets the streak.
MAX_CRASH_STREAK = 5
STABLE_AFTER_S = 60

LOG_TAIL_BYTES = 256 * 1024   # first read of a log: last 256 KB
LOG_CHUNK_BYTES = 512 * 1024  # incremental reads: at most 512 KB per request

_lock = threading.RLock()                    # guards agents.json and the dicts below
_processes: Dict[str, subprocess.Popen] = {}  # agents started by this dashboard run
_manual_stop: set = set()                    # ids being stopped by the user
_ps_cache: Dict[int, psutil.Process] = {}    # keeps cpu_percent() state between calls
_python_cache: Dict[str, tuple] = {}         # folder -> (timestamp, python path)


class NotFound(Exception):
    pass


class Invalid(Exception):
    pass


class Conflict(Exception):
    pass


# ─── Persistence ──────────────────────────────────────────────────────────────

def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _load() -> Dict:
    if AGENTS_FILE.exists():
        try:
            with open(AGENTS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def _save(agents: Dict) -> None:
    tmp = AGENTS_FILE.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(agents, f, indent=2, ensure_ascii=False)
    os.replace(tmp, AGENTS_FILE)  # atomic: never leaves a half-written file


def _get(agents: Dict, agent_id: str) -> Dict:
    data = agents.get(agent_id)
    if data is None:
        raise NotFound("Agente não encontrado")
    return data


# ─── Python interpreter detection ─────────────────────────────────────────────

_VENV_NAMES = ("venv", ".venv", "env", ".env")
VENV_MARK = ".instalando"  # agent_libs is still filling this environment, or was interrupted


def _venv_dirs(folder: str):
    """Venvs (folders with pyvenv.cfg) directly inside `folder`, best first."""
    base = Path(folder)
    candidates = [base / n for n in _VENV_NAMES]
    try:
        candidates += [c for c in sorted(base.iterdir()) if c.is_dir() and c.name not in _VENV_NAMES]
    except OSError:
        pass
    for c in candidates:
        if (c / "pyvenv.cfg").is_file() and not (c / VENV_MARK).exists():
            yield c


def _venv_home(venv_dir: Path) -> Optional[str]:
    """The base interpreter folder a venv was created from (`home` in pyvenv.cfg)."""
    try:
        with open(venv_dir / "pyvenv.cfg", encoding="utf-8", errors="replace") as f:
            for line in f:
                key, _, value = line.partition("=")
                if key.strip().lower() == "home":
                    return value.strip()
    except OSError:
        pass
    return None


def _venv_python(venv_dir: Path) -> Optional[Path]:
    """The venv's interpreter, or None if missing or broken.

    A venv copied from another machine still has its python.exe, but that is
    only a launcher for the base interpreter in `home`; if `home` is gone the
    agent dies at once (exit code 103 on Windows).
    """
    home = _venv_home(venv_dir)
    if home and not os.path.isdir(home):
        return None
    for rel in ("Scripts/python.exe", "bin/python"):
        exe = venv_dir / rel
        if exe.is_file():
            return exe
    return None


def broken_venv(folder: str) -> Optional[dict]:
    """First venv in the folder whose base interpreter no longer exists."""
    for venv in _venv_dirs(folder):
        home = _venv_home(venv)
        if home and not os.path.isdir(home):
            return {"path": str(venv), "home": home}
    return None


def find_agent_python(folder: str, fresh: bool = False) -> str:
    """Interpreter of the agent's own venv, or the dashboard's as a fallback.

    Looks for a working venv directly inside the agent folder: common names
    first, then any other subfolder.
    """
    cached = _python_cache.get(folder)
    if cached and not fresh and time.time() - cached[0] < 10:
        return cached[1]

    result = paths.PYTHON
    for venv in _venv_dirs(folder):
        exe = _venv_python(venv)
        if exe:
            result = str(exe)
            break
    _python_cache[folder] = (time.time(), result)
    return result


def forget_python(folder: str) -> None:
    """The folder's environment changed: look again on the next use."""
    _python_cache.pop(folder, None)


def inspect_folder(folder: str) -> dict:
    """Info shown in the "new agent" form when a folder is picked."""
    if not folder or not os.path.isdir(folder):
        return {"exists": False, "python": None, "venv": False, "scripts": []}
    python = find_agent_python(folder, fresh=True)
    try:
        scripts = sorted(e.name for e in os.scandir(folder)
                         if e.is_file() and e.name.endswith(".py"))
    except OSError:
        scripts = []
    return {
        "exists": True,
        "python": python,
        "venv": python != paths.PYTHON,
        "broken_venv": broken_venv(folder),
        "scripts": scripts,
    }


# ─── Process helpers ──────────────────────────────────────────────────────────

def _ctime(pid: int) -> Optional[float]:
    try:
        return psutil.Process(pid).create_time()
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return None


def _is_alive(data: Dict) -> bool:
    """True if the stored PID is still *this* agent (guards against PID reuse)."""
    pid = data.get("pid")
    if not pid:
        return False
    try:
        proc = psutil.Process(pid)
        if not proc.is_running() or proc.status() == psutil.STATUS_ZOMBIE:
            return False
        stored = data.get("pid_ctime")
        return stored is None or abs(proc.create_time() - stored) < 1.0
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return False


def _ps(pid: int) -> psutil.Process:
    proc = _ps_cache.get(pid)
    if proc is None or not proc.is_running():
        proc = psutil.Process(pid)
        _ps_cache[pid] = proc
    return proc


def _usage(pid: int, seen: set) -> tuple:
    """(cpu % of the whole machine, memory MB, child process count).

    Includes the agent's child processes. cpu_percent(None) is non-blocking:
    it measures since the previous call, which is why processes are cached.
    """
    try:
        root = _ps(pid)
        procs = [root] + root.children(recursive=True)
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return 0.0, 0.0, 0
    cpu = mem = 0.0
    children = 0
    for p in procs:
        try:
            p = _ps(p.pid)
            name = p.name().lower()
            if name == "conhost.exe":
                continue  # Windows console host, not part of the agent
            seen.add(p.pid)
            cpu += p.cpu_percent(None)
            mem += p.memory_info().rss
            # A venv's python.exe on Windows is a launcher that spawns the real
            # interpreter: count that one as the agent itself, not a child.
            if p is not root and not (p.ppid() == root.pid and name.startswith("python")):
                children += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return round(cpu / CPU_COUNT, 1), round(mem / 1048576, 1), children


def _kill_tree(pid: int, timeout: float = 5) -> None:
    try:
        root = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    procs = [root]
    try:
        procs += root.children(recursive=True)
    except psutil.NoSuchProcess:
        pass
    for p in procs:
        try:
            p.terminate()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(procs, timeout=timeout)
    for p in alive:
        try:
            p.kill()
        except psutil.NoSuchProcess:
            pass


def _build_cmd(python: str, script_path: str, args: str):
    if IS_WINDOWS:
        # A string goes straight to CreateProcess, so args keep Windows quoting.
        cmd = subprocess.list2cmdline([python, script_path])
        return f"{cmd} {args}" if args else cmd
    return [python, script_path] + (shlex.split(args) if args else [])


def _fmt_duration(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h{m:02d}m"
    if m:
        return f"{m}m{s:02d}s"
    return f"{s}s"


# ─── Logs ─────────────────────────────────────────────────────────────────────

def log_path(agent_id: str) -> Path:
    return LOGS_DIR / f"{agent_id}.log"


def _append_log(agent_id: str, line: str) -> None:
    try:
        LOGS_DIR.mkdir(exist_ok=True)
        with open(log_path(agent_id), "ab") as f:
            f.write(f"[dashboard] {line}\n".encode("utf-8"))
    except OSError:
        pass


def get_logs(agent_id: str, offset: int = 0) -> dict:
    """Read new log output since `offset` (bytes).

    offset <= 0 (or past the end, i.e. the log was rotated) returns the tail of
    the file with reset=True. While the agent runs, only complete lines are
    returned, so a line is never split between two reads.
    """
    with _lock:
        data = _get(_load(), agent_id)
        running = _is_alive(data)

    path = log_path(agent_id)
    if not path.exists():
        return {"offset": 0, "lines": [], "reset": True, "running": running}

    size = path.stat().st_size
    reset = offset <= 0 or offset > size
    with open(path, "rb") as f:
        if reset:
            start = max(0, size - LOG_TAIL_BYTES)
            f.seek(start)
            chunk = f.read(size - start)
            if start > 0:  # drop the partial first line
                nl = chunk.find(b"\n")
                chunk = chunk[nl + 1:] if nl != -1 else b""
                start = size - len(chunk)
        else:
            start = offset
            f.seek(start)
            chunk = f.read(min(size - start, LOG_CHUNK_BYTES))

    if running or len(chunk) == LOG_CHUNK_BYTES:
        nl = chunk.rfind(b"\n")
        chunk = chunk[:nl + 1] if nl != -1 else b""

    text = chunk.decode("utf-8", errors="replace")
    lines = text.splitlines()
    return {
        "offset": start + len(chunk),
        "lines": lines,
        "reset": reset,
        "running": running,
    }


# ─── Public view ──────────────────────────────────────────────────────────────

def _public(agent_id: str, data: Dict, alive: bool,
            cpu: float = 0.0, mem: float = 0.0, children: int = 0) -> Dict:
    # Interpreter in use while running; otherwise the one a start would pick.
    python = data.get("python") if alive else find_agent_python(data.get("folder", ""))
    return {
        "id": agent_id,
        "name": data.get("name", ""),
        "folder": data.get("folder", ""),
        "script": data.get("script", ""),
        "args": data.get("args", ""),
        "description": data.get("description", ""),
        "auto_restart": bool(data.get("auto_restart", False)),
        "start_with_panel": bool(data.get("start_with_panel", False)),
        "advanced_args": data.get("advanced_args", ""),
        "default_start": data.get("default_start", "normal"),
        "last_mode": data.get("last_mode", "normal"),
        "status": data.get("status", "stopped"),
        "pid": data.get("pid") if alive else None,
        "cpu": cpu,
        "mem": mem,
        "children": children,
        "exit_code": data.get("exit_code"),
        "restarts": data.get("restarts", 0),
        "python": python,
        "own_env": bool(python) and python != paths.PYTHON,
        "created_at": data.get("created_at", ""),
        "started_at": data.get("started_at", ""),
        "stopped_at": data.get("stopped_at", ""),
    }


def list_agents() -> list:
    with _lock:
        agents = _load()
        changed = False
        seen: set = set()
        result = []
        for agent_id, data in agents.items():
            alive = _is_alive(data)
            # Agents started by this run are settled by their watcher thread
            # (which knows the exit code); the rest are reconciled here.
            if not alive and data.get("status") == "running" and agent_id not in _processes:
                data.update(status="stopped", pid=None, stopped_at=_now())
                changed = True
            usage = _usage(data["pid"], seen) if alive else (0.0, 0.0, 0)
            result.append(_public(agent_id, data, alive, *usage))
        for pid in list(_ps_cache):
            if pid not in seen:
                del _ps_cache[pid]
        if changed:
            _save(agents)
        return result


def get_agent(agent_id: str) -> Dict:
    with _lock:
        data = _get(_load(), agent_id)
        return _public(agent_id, data, _is_alive(data))


# ─── CRUD ─────────────────────────────────────────────────────────────────────

def _validate_target(folder: str, script: str) -> None:
    if not folder or not os.path.isdir(folder):
        raise Invalid(f"Pasta não encontrada: {folder}")
    if not script.endswith(".py"):
        raise Invalid("O script precisa ser um arquivo .py")
    if not os.path.isfile(os.path.join(folder, script)):
        raise Invalid(f"Script não encontrado: {os.path.join(folder, script)}")


def create_agent(agent_id: str, name: str, folder: str, script: str,
                 description: str = "", args: str = "", auto_restart: bool = False,
                 start_with_panel: bool = False, advanced_args: str = "",
                 default_start: str = "normal") -> Dict:
    folder = os.path.normpath(folder)
    _validate_target(folder, script)
    _validate_start(advanced_args, default_start)
    with _lock:
        agents = _load()
        agents[agent_id] = {
            "id": agent_id,
            "name": name,
            "folder": folder,
            "script": script,
            "args": args,
            "description": description,
            "auto_restart": auto_restart,
            "start_with_panel": start_with_panel,
            "advanced_args": advanced_args,
            "default_start": default_start,
            "status": "stopped",
            "pid": None,
            "restarts": 0,
            "created_at": _now(),
            "started_at": "",
            "stopped_at": "",
        }
        _save(agents)
        return _public(agent_id, agents[agent_id], False)


_EDITABLE = ("name", "description", "folder", "script", "args", "auto_restart", "start_with_panel",
             "advanced_args", "default_start")

START_MODES = ("normal", "avancado")


def _validate_start(advanced_args: str, default_start: str) -> None:
    if default_start not in START_MODES:
        raise Invalid(f"Início padrão inválido: {default_start}")
    if default_start == "avancado" and not advanced_args.strip():
        raise Invalid("Defina os parâmetros do início avançado antes de usá-lo como padrão.")


def update_agent(agent_id: str, **fields) -> Dict:
    with _lock:
        agents = _load()
        data = _get(agents, agent_id)
        changes = {k: v for k, v in fields.items() if k in _EDITABLE and v is not None}
        if "folder" in changes:
            changes["folder"] = os.path.normpath(changes["folder"])
        if "folder" in changes or "script" in changes:
            _validate_target(changes.get("folder", data["folder"]),
                             changes.get("script", data["script"]))
        if "advanced_args" in changes or "default_start" in changes:
            _validate_start(changes.get("advanced_args", data.get("advanced_args", "")),
                            changes.get("default_start", data.get("default_start", "normal")))
        data.update(changes)
        _save(agents)
        return _public(agent_id, data, _is_alive(data))


def delete_agent(agent_id: str) -> None:
    with _lock:
        data = _get(_load(), agent_id)
        pid = data.get("pid") if _is_alive(data) else None
        _manual_stop.add(agent_id)
    if pid:
        _kill_tree(pid)
    with _lock:
        agents = _load()
        agents.pop(agent_id, None)
        _save(agents)
        _processes.pop(agent_id, None)
    for p in (log_path(agent_id), log_path(agent_id).with_suffix(".prev.log")):
        try:
            p.unlink()
        except OSError:
            pass


# ─── Start / stop ─────────────────────────────────────────────────────────────

def start_agent(agent_id: str, auto: bool = False, extra_args: str = "", mode: str = "normal") -> Dict:
    """Start the agent.

    mode "normal" runs the script with its saved args; "avancado" with its saved advanced
    args instead. `extra_args` go after them, for this run only.
    """
    if mode not in START_MODES:
        raise Invalid(f"Modo de início inválido: {mode}")
    with _lock:
        agents = _load()
        data = _get(agents, agent_id)
        if _is_alive(data):
            raise Conflict("O agente já está rodando")

        folder = data["folder"]
        script_path = os.path.join(folder, data["script"])
        if not os.path.isdir(folder):
            raise Invalid(f"Pasta não encontrada: {folder}")
        if not os.path.isfile(script_path):
            raise Invalid(f"Script não encontrado: {script_path}")

        base_args = data.get("advanced_args", "") if mode == "avancado" else data.get("args", "")
        if mode == "avancado" and not base_args.strip():
            raise Invalid("Defina os parâmetros do início avançado primeiro.")
        python = find_agent_python(folder, fresh=True)
        args = " ".join(a for a in (base_args.strip(), extra_args.strip()) if a)
        cmd = _build_cmd(python, script_path, args)

        # Keep the previous run's log as <id>.prev.log
        LOGS_DIR.mkdir(exist_ok=True)
        path = log_path(agent_id)
        if path.exists():
            try:
                os.replace(path, path.with_suffix(".prev.log"))
            except OSError:
                pass

        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"      # output reaches the log right away
        env["PYTHONIOENCODING"] = "utf-8"  # the log is read back as UTF-8
        shown = cmd if isinstance(cmd, str) else subprocess.list2cmdline(cmd)
        label = " (início avançado)" if mode == "avancado" else ""
        header = f"[dashboard] {_now()} iniciando{label}: {shown}\n"
        broken = broken_venv(folder) if python == paths.PYTHON else None
        if broken:
            header += (f"[dashboard] aviso: o venv {broken['path']} está quebrado (o Python base "
                       f"{broken['home']} não existe mais); usando o Python do dashboard. "
                       "Recrie o venv para usar as dependências do agente.\n")
        with open(path, "wb") as logf:
            logf.write(header.encode("utf-8"))
            logf.flush()
            proc = subprocess.Popen(
                cmd,
                cwd=folder,
                stdout=logf,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                env=env,
                creationflags=subprocess.CREATE_NO_WINDOW if IS_WINDOWS else 0,
            )

        _processes[agent_id] = proc
        _manual_stop.discard(agent_id)
        data.update(
            pid=proc.pid,
            pid_ctime=_ctime(proc.pid),
            status="running",
            started_at=_now(),
            python=python,
            exit_code=None,
            last_mode=mode,
        )
        if auto:
            data["restarts"] = data.get("restarts", 0) + 1
        else:
            data["crash_streak"] = 0
        _save(agents)
        result = _public(agent_id, data, True)

    threading.Thread(target=_watch, args=(agent_id, proc, time.time()), daemon=True,
                     name=f"agent-watch-{agent_id}").start()
    return result


def _watch(agent_id: str, proc: subprocess.Popen, started: float) -> None:
    """Wait for the process to exit, record how it ended, auto-restart if set."""
    code = proc.wait()
    ran = time.time() - started
    _append_log(agent_id, f"{_now()} processo encerrado (código {code}) após {_fmt_duration(ran)}")

    restart_in = None
    gave_up = False
    with _lock:
        if _processes.get(agent_id) is proc:
            del _processes[agent_id]
        manual = agent_id in _manual_stop
        _manual_stop.discard(agent_id)
        agents = _load()
        data = agents.get(agent_id)
        if not data or data.get("pid") != proc.pid:
            return  # deleted, or already settled by stop_agent
        data.update(pid=None, exit_code=code, stopped_at=_now())
        if manual or code == 0:
            data["status"] = "stopped"
        else:
            data["status"] = "crashed"
            if data.get("auto_restart"):
                streak = 1 if ran >= STABLE_AFTER_S else data.get("crash_streak", 0) + 1
                data["crash_streak"] = streak
                if streak <= MAX_CRASH_STREAK:
                    restart_in = min(2 ** streak, 30)
                else:
                    gave_up = True
        _save(agents)

    if restart_in:
        _append_log(agent_id, f"reiniciando automaticamente em {restart_in}s "
                              f"(tentativa {data['crash_streak']}/{MAX_CRASH_STREAK})")
        threading.Timer(restart_in, _auto_restart, args=(agent_id,)).start()
    elif gave_up:
        _append_log(agent_id, f"reinício automático desativado após {MAX_CRASH_STREAK} "
                              "falhas seguidas; inicie manualmente")


def _auto_restart(agent_id: str) -> None:
    with _lock:
        data = _load().get(agent_id)
        # The user may have stopped, started or deleted it in the meantime.
        if not data or data.get("status") != "crashed":
            return
    try:
        start_agent(agent_id, auto=True, mode=data.get("last_mode", "normal"))
    except Exception as e:  # noqa: BLE001 - log any failure, never crash the timer
        _append_log(agent_id, f"falha no reinício automático: {e}")


def stop_agent(agent_id: str) -> Dict:
    with _lock:
        data = _get(_load(), agent_id)
        alive = _is_alive(data)
        pid = data.get("pid")
        _manual_stop.add(agent_id)
    if alive:
        _kill_tree(pid)
        _append_log(agent_id, f"{_now()} parado pelo usuário")
    with _lock:
        agents = _load()
        data = _get(agents, agent_id)
        data.update(status="stopped", pid=None)
        if alive:
            data["stopped_at"] = _now()
        _save(agents)
        return _public(agent_id, data, False)


def restart_agent(agent_id: str) -> Dict:
    """Stop and start again the same way it last ran (normal or advanced)."""
    with _lock:
        mode = _get(_load(), agent_id).get("last_mode", "normal")
    stop_agent(agent_id)
    return start_agent(agent_id, mode=mode)


def start_default(agent_id: str) -> Dict:
    """Start the way the agent's "início padrão" says (used by automatic starts)."""
    with _lock:
        mode = _get(_load(), agent_id).get("default_start", "normal")
    return start_agent(agent_id, mode=mode)


def autostart_agents() -> list:
    """Start every agent marked "start with the panel" that isn't running yet."""
    with _lock:
        agents = _load()
        targets = [aid for aid, data in agents.items()
                   if data.get("start_with_panel") and not _is_alive(data)]
    started = []
    for agent_id in targets:
        try:
            start_default(agent_id)
            started.append(agent_id)
        except Exception as e:  # noqa: BLE001 - one bad agent must not block the others
            _append_log(agent_id, f"{_now()} falha no início automático com o painel: {e}")
    return started


# ─── File browser ─────────────────────────────────────────────────────────────

_HIDDEN_DIRS = {"__pycache__", ".git", "node_modules"}


def browse_folder(path: str = "") -> dict:
    """Return folder contents for the file picker."""
    if not path:
        if IS_WINDOWS:
            import string
            drives = [{"name": f"{l}:\\", "type": "drive", "path": f"{l}:\\"}
                      for l in string.ascii_uppercase if os.path.exists(f"{l}:\\")]
            return {"current": "", "parent": None, "entries": drives}
        path = "/"

    path = os.path.normpath(os.path.expanduser(path))
    if not os.path.isdir(path):
        return {"error": f"Pasta não encontrada: {path}"}

    p = Path(path)
    parent = str(p.parent) if p.parent != p else ""
    entries = []
    try:
        for entry in sorted(os.scandir(path), key=lambda e: (not e.is_dir(), e.name.lower())):
            try:
                is_dir = entry.is_dir()
            except OSError:
                continue
            if is_dir and entry.name in _HIDDEN_DIRS:
                continue
            entries.append({
                "name": entry.name,
                "type": "dir" if is_dir else "file",
                "path": entry.path,
                "is_python": not is_dir and entry.name.endswith(".py"),
                "is_venv": is_dir and os.path.isfile(os.path.join(entry.path, "pyvenv.cfg")),
            })
    except PermissionError:
        return {"current": path, "parent": parent, "entries": [], "error": "Sem permissão"}

    return {"current": path, "parent": parent, "entries": entries}
