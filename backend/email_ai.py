"""The local AI (Ollama) that scores e-mails: is it there, and the "Instalar a IA" button.

The model and the address come from the e-mail agent's config.json. An Ollama on another computer is
only checked, never installed or changed.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from typing import Dict, List, Optional
from urllib.parse import urlsplit

import agent_manager as am
import email_bridge as eb

DOWNLOAD_PAGE = "https://ollama.com/download"
WAIT_AFTER_INSTALL = 10  # its installer opens Ollama by itself; only then we start it
WAIT_AFTER_START = 60
NO_WINDOW = subprocess.CREATE_NO_WINDOW if am.IS_WINDOWS else 0
# winget leaves the download to Windows (Delivery Optimization), which tells how much has arrived. The size
# of the file on disk does not: the pieces come out of order, so it looks almost complete from the start.
COUNTER = """while (Get-Process -Id %d -ErrorAction SilentlyContinue) {
  Get-DeliveryOptimizationStatus -WarningAction SilentlyContinue -ErrorAction SilentlyContinue |
    Where-Object { $_.SourceURL -like '*ollama*' } |
    Sort-Object { $_.Status -ne 'Downloading' } | Select-Object -First 1 |  # an old one may still be listed
    ForEach-Object { "$($_.TotalBytesDownloaded) $($_.FileSize) $($_.Status)" }
  Start-Sleep -Seconds 1
}"""
_clock = time.monotonic

_lock = threading.Lock()
_job: Optional["_Job"] = None


def _settings() -> Dict:
    return eb.core().config.load_settings(eb.agent_folder())


def _url(path: str) -> str:
    return _settings()["ollama_url"].rstrip("/") + path


def _is_local() -> bool:
    return urlsplit(_settings()["ollama_url"]).hostname in ("127.0.0.1", "localhost", "::1")


def _models() -> Optional[List[str]]:
    """Models Ollama has; None if it does not answer."""
    try:
        with urllib.request.urlopen(_url("/api/tags"), timeout=3) as r:
            return [m["name"] for m in json.load(r)["models"]]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _has_model(models: List[str]) -> bool:
    wanted = _settings()["modelo"]
    return wanted in models or (":" not in wanted and f"{wanted}:latest" in models)


def find_ollama() -> Optional[str]:
    # Right after installing, the new PATH is not visible to this process yet.
    own = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe")
    return shutil.which("ollama") or (own if os.path.isfile(own) else None)


def find_winget() -> Optional[List[str]]:
    exe = shutil.which("winget")
    return [exe] if exe else None


def _meter(pid: int) -> Optional[List[str]]:
    """Command that prints "downloaded total status" of Ollama's installer for as long as the process `pid` lives."""
    exe = shutil.which("powershell")
    return [exe, "-NoProfile", "-NonInteractive", "-Command", COUNTER % pid] if exe else None


def _situation() -> str:
    models = _models()
    if models is None:
        return "stopped" if find_ollama() else "missing"
    return "ready" if _has_model(models) else "no_model"


def state() -> Dict:
    job, local, model = _job, _is_local(), _settings()["modelo"]
    s = {"state": "installing", "step": "", "percent": None, "error": None, "installable": local, "model": model}
    if job and job.running:
        return {**s, "step": job.step, "percent": job.percent, "stage": job.stage, "stages": 2 if job.stage else None,
                "elapsed": int(_clock() - job.began)}
    now = _situation()
    if now == "ready":
        return {**s, "state": now}
    if not local:
        host = urlsplit(_settings()["ollama_url"]).hostname
        why = f"não tem o modelo {model}" if now == "no_model" else "não respondeu"
        return {**s, "state": "error", "error": f"A IA está configurada em outro computador ({host}), que {why}."}
    if job and job.error:
        return {**s, "state": "error", "error": job.error}
    return {**s, "state": now}


def install() -> None:
    global _job
    if not _is_local():
        raise am.Conflict("A IA está configurada em outro computador. Instale o modelo por lá.")
    with _lock:
        if not (_job and _job.running):
            _job = _Job()


def _serve(exe: str) -> None:
    # Stays open after the dashboard closes, like the one Ollama itself starts with Windows.
    subprocess.Popen([exe, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=NO_WINDOW | (subprocess.CREATE_NEW_PROCESS_GROUP if am.IS_WINDOWS else 0))


class _Problem(Exception):
    """A message for the person."""


class _Job:
    def __init__(self):
        self.running, self.step, self.percent, self.error = True, "Preparando", None, None
        self.stage: Optional[int] = None  # 1 Ollama, 2 the model; None when only one of them is needed
        self.began = _clock()
        threading.Thread(target=self._work, daemon=True).start()

    def _say(self, step: str, percent: Optional[int] = None) -> None:
        self.step, self.percent = step, percent

    def _work(self) -> None:
        try:
            now = _situation()
            if now == "missing":
                self.stage = 1
                self._install_ollama()
                now = "stopped"
            if now == "stopped":
                self._start()
                now = _situation()
            if now != "ready":
                self.stage = self.stage and 2
                self._pull()
        except _Problem as e:
            self.error = str(e)
        except Exception as e:  # noqa: BLE001 - shown on screen, with "Tentar de novo"
            self.error = f"A instalação parou ({e})."
        finally:
            self.running = False

    def _install_ollama(self) -> None:
        self._say("Baixando e instalando o Ollama")
        winget = find_winget()
        if not winget:
            raise _Problem(f"Este Windows não tem o instalador de aplicativos (winget). Baixe o Ollama em {DOWNLOAD_PAGE}, "
                           "instale e tente de novo.")
        proc = subprocess.Popen([*winget, "install", "-e", "--id", "Ollama.Ollama", "--accept-package-agreements",
                                 "--accept-source-agreements", "--disable-interactivity", "--source", "winget"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=NO_WINDOW)
        self._measure(proc.pid)
        code = proc.wait()
        if not find_ollama():
            raise _Problem(f"O Ollama não foi instalado (código {code}). Confira a internet e tente de novo, "
                           f"ou instale por {DOWNLOAD_PAGE}.")
        self._answers(WAIT_AFTER_INSTALL)

    def _measure(self, pid: int) -> None:
        """Shows the download while the process lives. Without a counter, the step stays without a percentage."""
        cmd = _meter(pid)
        if not cmd:
            return
        try:
            meter = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     encoding="ascii", errors="replace", creationflags=NO_WINDOW)
        except OSError:
            return
        downloading = False
        with meter:
            for line in meter.stdout:
                got, total, status = (line.split() + [""] * 3)[:3]
                if not (got.isdigit() and total.isdigit() and int(total)):
                    continue
                if status == "Downloading":
                    downloading = True
                    self._say("Baixando o Ollama", min(100, 100 * int(got) // int(total)))
                elif downloading:
                    self._say("Instalando o Ollama")

    def _answers(self, seconds: float) -> bool:
        end = time.time() + seconds
        while _models() is None:
            if time.time() > end:
                return False
            time.sleep(0.5)
        return True

    def _start(self) -> None:
        self._say("Ligando o Ollama")
        if _models() is not None:
            return
        _serve(find_ollama())
        if not self._answers(WAIT_AFTER_START):
            raise _Problem("O Ollama está instalado, mas não respondeu. Abra o Ollama pelo menu Iniciar e tente de novo.")

    def _pull(self) -> None:
        self._say("Baixando o modelo")
        model = _settings()["modelo"]
        req = urllib.request.Request(_url("/api/pull"), json.dumps({"model": model, "stream": True}).encode(),
                                     {"Content-Type": "application/json"})
        parts: Dict[str, tuple] = {}
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                for raw in r:
                    line = json.loads(raw) if raw.strip() else {}
                    if line.get("error"):
                        raise _Problem(f"O modelo não foi baixado: {line['error']}")
                    if str(line.get("status", "")).startswith("verifying"):
                        self._say("Conferindo o modelo")
                    if line.get("total"):
                        parts[line.get("digest", "")] = (line.get("completed", 0), line["total"])
                        self.percent = int(100 * sum(p[0] for p in parts.values()) / sum(p[1] for p in parts.values()))
        except (OSError, ValueError, urllib.error.URLError) as e:
            raise _Problem(f"O download do modelo parou no meio ({type(e).__name__}). Ao tentar de novo, ele continua "
                           "de onde estava.") from None
        if not _has_model(_models() or []):
            raise _Problem("O download do modelo parou no meio. Ao tentar de novo, ele continua de onde estava.")
