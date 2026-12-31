"""The "Instalar bibliotecas" button: an environment in the agent's folder with what its
requirements.txt asks for.

Runs only when the person clicks. While it is not complete, the environment carries a mark and nobody
uses it, so closing the dashboard (or the PC) halfway leaves nothing half-working behind.
"""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

import agent_manager as am
import paths

MARK = am.VENV_MARK
MAX_OUTPUT = 1_000_000  # characters kept per install
_clock = time.monotonic

_lock = threading.RLock()
_jobs: Dict[str, "_Job"] = {}


def _key(folder: str) -> str:
    return os.path.normcase(os.path.abspath(folder))


def _situation(folder: str) -> str:
    """none | needed | rebuild | blocked, looking only at the disk."""
    base = Path(folder)
    if not (os.path.isabs(folder) and (base / "requirements.txt").is_file()):
        return "none"
    if am.find_agent_python(folder, fresh=True) != paths.PYTHON:
        return "none"
    venv = base / ".venv"
    if not os.path.lexists(venv):
        return "needed"
    # A link would make us delete someone else's folder.
    linked = os.path.normcase(os.path.realpath(venv)) != os.path.normcase(os.path.join(os.path.realpath(base), ".venv"))
    if linked or not venv.is_dir():
        return "blocked"
    if (venv / MARK).is_file():
        return "needed"
    return "rebuild" if (venv / "pyvenv.cfg").is_file() else "blocked"


def state(folder: str, offset: int = 0) -> Dict:
    with _lock:
        job = _jobs.get(_key(folder)) if folder else None
    if not job:
        return {"state": _situation(folder), "offset": 0, "output": ""}
    now = "running" if job.running else _situation(folder)
    if now == "needed" and job.failed:
        now = "error"
    output = job.output
    shown = {"state": now, "offset": len(output), "output": output[max(0, offset):]}
    return {**shown, "step": job.step, "elapsed": int(_clock() - job.began)} if now == "running" else shown


def install(folder: str, rebuild: bool = False) -> None:
    with _lock:
        job = _jobs.get(_key(folder)) if folder else None
        if job and job.running:
            return
        if not (os.path.isabs(folder) and os.path.isfile(os.path.join(folder, "requirements.txt"))):
            raise am.Invalid("Essa pasta não tem um requirements.txt")
        now = _situation(folder)
        if now == "none":
            raise am.Conflict("O agente já tem um ambiente que funciona")
        if now == "blocked":
            raise am.Conflict("Já existe algo chamado .venv na pasta, e não é um ambiente Python. "
                              "Renomeie ou apague antes de instalar.")
        if now == "rebuild" and not rebuild:
            raise am.Conflict("O ambiente .venv está quebrado. Confirme para refazer.")
        _jobs[_key(folder)] = _Job(folder)


def stop_all() -> None:
    """Called when the dashboard closes: stops what is running and removes the unfinished part."""
    with _lock:
        jobs = [j for j in _jobs.values() if j.running]
    for job in jobs:
        job.stop()


def _remove(venv: Path, seconds: float = 6) -> None:
    """Deletes an environment, insisting while Windows still holds a file of a process that just ended."""
    end = time.time() + seconds
    while True:
        try:
            return _remove_once(venv)
        except PermissionError:
            if time.time() > end:
                raise
            time.sleep(0.3)


def _remove_once(venv: Path) -> None:
    """The mark goes last, so an interrupted deletion is still not used."""
    def writable(func, path, _exc):
        os.chmod(path, stat.S_IWRITE)
        func(path)
    handler = {"onexc" if sys.version_info >= (3, 12) else "onerror": writable}
    (venv / MARK).touch()
    for item in venv.iterdir():
        if item.name == MARK:
            continue
        if item.is_dir():
            shutil.rmtree(item, **handler)
        else:
            os.chmod(item, stat.S_IWRITE)
            item.unlink()
    (venv / MARK).unlink()
    venv.rmdir()


class _Job:
    def __init__(self, folder: str):
        self.folder, self.venv = folder, Path(folder) / ".venv"
        self.output, self.failed, self.running = "", False, True
        self.step, self.began = "Preparando", _clock()
        self._stopped = False
        self._proc: Optional[subprocess.Popen] = None
        self._proc_lock = threading.Lock()
        self._thread = threading.Thread(target=self._work, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        with self._proc_lock:
            self._stopped = True
            if self._proc:
                am._kill_tree(self._proc.pid)
        self._thread.join(15)

    def _say(self, text: str) -> None:
        if len(self.output) < MAX_OUTPUT:
            self.output += text

    def _run(self, cmd: List[str], cwd: str) -> None:
        env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
        env.pop("PYTHONHOME", None)
        env.pop("PYTHONPATH", None)
        with self._proc_lock:
            if self._stopped:
                raise RuntimeError("interrompido")
            self._proc = subprocess.Popen(
                cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                encoding="utf-8", errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
        with self._proc.stdout:
            for line in self._proc.stdout:
                self._say(line)
        code = self._proc.wait()
        with self._proc_lock:
            self._proc = None
        if code or self._stopped:
            raise RuntimeError(f"terminou com o código {code}")

    def _work(self) -> None:
        # -P: a file of the agent called logging.py or email.py must not be taken for the real one
        safe = ["-P"] if sys.version_info >= (3, 11) else []
        try:
            if self.venv.exists():
                _remove(self.venv)
            self.venv.mkdir()
            (self.venv / MARK).touch()
            self.step = "Criando o ambiente"
            self._say("Criando o ambiente em .venv…\n")
            self._run([paths.PYTHON, *safe, "-m", "venv", str(self.venv)], str(paths.ROOT))
            self.step = "Baixando e instalando as bibliotecas"
            self._say("Instalando o que o requirements.txt pede…\n")
            exe = next(p for p in (self.venv / "Scripts" / "python.exe", self.venv / "bin" / "python") if p.exists())
            self._run([str(exe), *safe, "-m", "pip", "install", "--no-input", "--disable-pip-version-check",
                       "-r", "requirements.txt"], self.folder)
            (self.venv / MARK).unlink()
            self._say("Pronto.\n")
        except Exception as e:  # noqa: BLE001 - whatever happened, the person sees it and can try again
            self.failed = not self._stopped
            self._say(f"\nNão deu certo: {e}\n")
            try:
                if self.venv.exists():
                    _remove(self.venv)
            except OSError as left:
                self._say(f"Sobrou parte do ambiente ({left}); ela não será usada.\n")
        finally:
            am.forget_python(self.folder)
            self.running = False
