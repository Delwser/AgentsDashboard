"""The "Atualizar" button of the installed program: downloads the new version's installer, checks it and
lets it work. The installer closes the program, changes only the program's own folder (the data lives in
another one) and opens it again, new version or, if anything failed, the one that was there.
"""
from __future__ import annotations

import errno
import hashlib
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Dict, NamedTuple, Optional

import net
import paths
import program
import updates
from version import VERSION

FOLDER = paths.DATA / "atualizacao"
REASON = "motivo.txt"  # the installer leaves here why it gave up (installer/programa.iss)
LOG = "instalacao.log"
ROOM = 2_000_000_000   # the new version beside the old one while it installs, with some to spare
WAITS = (2, 5, 10, 20)  # seconds before each new attempt; moving forward starts the count again
STOPPED = "O download parou. Confira a internet e clique em Atualizar: ele continua de onde parou. " \
          "Se parar sempre no mesmo ponto, um antivírus ou firewall pode estar bloqueando."

_lock = threading.Lock()
_job: Optional["_Job"] = None
_after: Optional[Dict] = None  # how the last installation ended, told when the program opens again


class Setup(NamedTuple):
    version: str
    name: str
    url: str
    size: int
    sha: str


class _Problem(Exception):
    """A message for the person."""


def _said(state: str, step: str = "", percent: Optional[int] = None, error: Optional[str] = None) -> Dict:
    return {"state": state, "step": step, "percent": percent, "error": error}


def state() -> Dict:
    """state: idle | downloading | installing | done | error"""
    job = _job
    if job:
        return _said("error", error=job.error) if job.error else _said(job.state, job.step, job.percent)
    return _after or _said("idle")


def start() -> None:
    global _job, _after
    with _lock:
        if not (_job and _job.running):
            _after, _job = None, _Job()


def seen() -> None:
    """The person read how it ended."""
    global _job, _after
    with _lock:
        _after = None
        if _job and not _job.running:
            _job = None


# ─── Opening again ────────────────────────────────────────────────────────────

def resume() -> None:
    """When the program opens: tells how the installation ended, if there was one, and cleans up."""
    global _after
    asked = program.settings()["updating"]
    ok = bool(asked) and asked.get("version") == VERSION
    if asked:
        try:
            program.update_settings(updating=None)
        except OSError as e:  # a full disk must not keep the program from opening
            print(f"[versao] {e}")
        _after = (_said("done", f"Programa atualizado para a versão {VERSION}.") if ok else
                  _said("error", error=f"A atualização não foi instalada, e o programa continua na versão {VERSION}. {_reason()}".strip()))
    threading.Thread(target=_clean_when_possible, args=(not asked or ok,), daemon=True, name="update-clean").start()


def _reason() -> str:
    try:
        return (FOLDER / REASON).read_text("utf-8-sig", errors="replace").strip()[:500]
    except OSError:
        return ""


def _clean_when_possible(logs: bool) -> None:
    for _ in range(20):  # the installer that has just opened the program is still closing
        if _clean(logs):
            return
        time.sleep(3)


def _clean(logs: bool, only: str = "") -> bool:
    """Removes installers no longer needed. Half a download of a newer version stays, to go on from there."""
    try:
        for f in list(FOLDER.iterdir()):
            setup = re.search(r"-Setup-([0-9.]+)\.exe(\.parte)?$", f.name)
            if setup and not (setup[1] == only if only else updates.newer(setup[1], VERSION)) or logs and f.name in (REASON, LOG):
                f.unlink()
        if not any(FOLDER.iterdir()):
            FOLDER.rmdir()
    except FileNotFoundError:
        pass
    except OSError:
        return False
    return True


# ─── The update ───────────────────────────────────────────────────────────────

def _find(answer: Dict) -> Setup:
    """The installer of the latest release. Only ours: name and address are the ones we expect, and
    without the fingerprint GitHub gives there would be nothing to check the file against."""
    src, tag = updates.source(), answer["tag_name"]
    version = str(tag).removeprefix("v")
    if not updates.newer(tag, updates.VERSION):
        raise _Problem(f"O programa já está na última versão ({VERSION}).")
    name = f"{src.name}-Setup-{version}.exe"
    url = f"{src.pages}releases/download/{tag}/{name}"
    asset = next((a for a in answer["assets"] if a.get("name") == name), {})
    size, sha = asset.get("size"), re.fullmatch(r"sha256:([0-9a-f]{64})", str(asset.get("digest")))
    if asset.get("browser_download_url") != url or type(size) is not int or size <= 0 or not sha:
        raise _Problem(f"A versão {version} saiu, mas o instalador dela ainda não está no GitHub do jeito que o programa espera. "
                       "Tente mais tarde.")
    return Setup(version, name, url, size, sha[1])


def _run(setup: Path, folder: Path) -> subprocess.Popen:
    """A progress window and no questions. Not started from the program's folder, which it has to move."""
    return subprocess.Popen([str(setup), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL", "/SP-",
                             f"/ATUALIZAR={folder}", f"/LOG={folder / LOG}"], cwd=folder, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class _Job:
    def __init__(self):
        self.running, self.state, self.step, self.percent, self.error = True, "downloading", "Perguntando ao GitHub", None, None
        self._got = 0        # bytes of the file already here
        self._moved = False  # something arrived since the last attempt
        threading.Thread(target=self._work, daemon=True, name="update").start()

    def _work(self) -> None:
        try:
            setup = _find(updates._ask_github())
            self._install(setup, self._download(setup))
        except _Problem as e:
            self.error = str(e)
        except OSError as e:  # URLError is one too
            if e.filename or e.errno == errno.ENOSPC:  # not the network: this PC's disk
                self.error = f"Não deu para guardar o arquivo da atualização neste PC ({e.strerror}). Confira o espaço no disco e o antivírus."
                return
            self.error = STOPPED if self._got and net.reason(e) in ("dns", "refused", "timeout", "other") else updates.why(e)
        except Exception as e:  # noqa: BLE001 - shown on screen; the program goes on as it was
            print(f"[versao] {type(e).__name__}: {e}", flush=True)
            self.error = updates.why(e)
        finally:
            self.running = False

    # ── the file ──
    def _download(self, s: Setup) -> Path:
        _clean(True, only=s.version)
        FOLDER.mkdir(parents=True, exist_ok=True)
        target = FOLDER / s.name
        part = target.with_name(target.name + ".parte")
        if target.is_file():
            os.replace(target, part)  # checked again, like a new one
        have = part.stat().st_size if part.is_file() else 0
        if shutil.disk_usage(FOLDER).free < max(0, s.size - have) + ROOM:
            raise _Problem(f"Falta espaço no disco: são precisos {(max(0, s.size - have) + ROOM) / 1e9:.1f} GB livres para atualizar."
                           .replace(".", ",", 1))
        whole = have == s.size
        self._insist(s, part)
        if not self._same(s, part):
            part.unlink()
            if not whole:
                raise _Problem("O arquivo chegou diferente do que o GitHub publicou e foi descartado. Nada foi instalado. Tente de novo.")
            self._insist(s, part)  # what was here from before was damaged
            if not self._same(s, part):
                part.unlink()
                raise _Problem("O arquivo chegou diferente do que o GitHub publicou e foi descartado. Nada foi instalado. Tente de novo.")
        os.replace(part, target)
        return target

    def _same(self, s: Setup, part: Path) -> bool:
        self.step, self.percent = "Conferindo o arquivo", None
        with open(part, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest() == s.sha

    def _insist(self, s: Setup, part: Path) -> None:
        waits = list(WAITS)
        while True:
            self._moved = False
            try:
                return self._receive(s, part)
            except OSError as e:
                why = net.reason(e)
                print(f"[versao] download: {why}: {type(e).__name__}: {e}", flush=True)
                if self._moved:
                    waits = list(WAITS)
                if why in ("certificate", "blocked") or not waits:
                    raise
                self.step = f"A conexão falhou. Tentando de novo ({len(WAITS) - len(waits) + 1} de {len(WAITS)})"
                time.sleep(waits.pop(0))

    def _receive(self, s: Setup, part: Path) -> None:
        have = part.stat().st_size if part.is_file() else 0
        if have > s.size:
            have = 0
        self._count(s, have)
        if have == s.size:
            return
        with net.urlopen(s.url, {"Range": f"bytes={have}-"} if have else {}, timeout=30) as r:
            if r.status != 206:
                have = 0  # it cannot resume: starts again
            if r.length is not None and have + r.length != s.size:
                raise _Problem(updates.WHY["blocked"])  # a page of the network's filter, not the file
            self.step = f"Baixando a versão {s.version}"
            self._count(s, have)
            with open(part, "ab" if have else "wb") as f:
                while block := r.read(1 << 18):
                    f.write(block)
                    self._count(s, self._got + len(block))
                    self._moved = True
        if part.stat().st_size != s.size:
            raise OSError("a conexão caiu")

    def _count(self, s: Setup, got: int) -> None:
        self._got, self.percent = got, min(100, 100 * got // s.size)

    # ── the installer ──
    def _install(self, s: Setup, setup: Path) -> None:
        self.step, self.percent, self.state = f"Instalando a versão {s.version}. O programa fecha e abre de novo sozinho", None, "installing"
        program.update_settings(updating={"version": s.version})
        try:
            code = _run(setup, FOLDER).wait()  # it closes this program, so coming back from here is bad news
        except OSError as e:
            print(f"[versao] instalador: {e}", flush=True)
            raise _Problem("O Windows não deixou abrir o instalador. O antivírus deste PC pode ter bloqueado. Nada foi mudado.") from None
        finally:
            program.update_settings(updating=None)
        print(f"[versao] o instalador saiu com {code}", flush=True)
        raise _Problem(f"A atualização não foi instalada, e o programa continua na versão {VERSION}. {_reason()}".strip())
