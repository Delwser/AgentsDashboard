"""Big optional files the person asks for: downloaded once, file by file, each one checked.

Goes on by itself after the connection drops, and from where it stopped.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import threading
import time
import urllib.error
import zipfile
from pathlib import Path
from typing import Callable, Dict, Optional, Sequence, Tuple

import net

SPARE = 200_000_000  # disk to leave free
WAITS = (2, 5, 10, 20)  # seconds before each new attempt; moving forward starts the count again
WHY = {
    "certificate": "Este PC não reconheceu o certificado do site do download (SITE). Confira a data e a hora do Windows. "
                   "Em PC de empresa, o antivírus ou a rede pode estar no caminho.",
    "blocked": "A rede ou o antivírus deste PC bloqueou o site do download (SITE). Em PC de empresa, peça a liberação.",
    "server": "O site do download (SITE) não respondeu direito. Tente de novo daqui a pouco.",
    "dns": "Este PC não encontrou o site do download (SITE). Confira a internet; se ela funciona, a rede pode bloquear o site.",
    "refused": "A conexão com o site do download (SITE) foi derrubada. Um antivírus ou firewall pode estar bloqueando.",
}
STOPPED = "O download parou. Confira a internet e tente de novo: ele continua de onde parou. " \
          "Se parar sempre no mesmo ponto, um antivírus ou firewall pode estar bloqueando."


class _Problem(Exception):
    """A message for the person."""


def _last(name: str) -> str:
    return name.rsplit("/", 1)[-1]


class Pack:
    """`files`: (name, size, sha256). `inside`: (name, size) of what is kept, when the only file is a package."""

    def __init__(self, folder: Path, site: str, source: str, files: Sequence[Tuple[str, int, str]],
                 inside: Sequence[Tuple[str, int]] = ()):
        self.folder, self.site, self.source, self.files, self.inside = folder, site, source, files, inside
        self._lock = threading.Lock()
        self._job: Optional[_Job] = None

    def ready(self) -> bool:
        want = [(_last(name), size) for name, size in self.inside] or [(name, size) for name, size, _ in self.files]
        try:
            return all((self.folder / name).stat().st_size == size for name, size in want)
        except OSError:
            return False

    def state(self) -> Dict:
        job = self._job
        if job and job.running:
            return {"state": "downloading", "step": job.step, "percent": job.percent, "error": None}
        if self.ready():
            return {"state": "ready", "step": "", "percent": None, "error": None}
        if job and job.error:
            return {"state": "error", "step": "", "percent": None, "error": job.error}
        return {"state": "missing", "step": "", "percent": None, "error": None}

    def install(self, changed: Callable[[], None] = lambda: None, done: Callable[[], None] = lambda: None) -> None:
        """`changed`: something new to show. `done`: they can be used."""
        with self._lock:
            if not (self._job and self._job.running):
                self._job = _Job(self, changed, done)


class _Job:
    def __init__(self, pack: "Pack", changed: Callable, done: Callable):
        self.pack = pack
        self.running, self.step, self.percent, self.error = True, "Conectando", None, None
        self._got = 0       # bytes in place, of all the files
        self._moved = False  # something arrived since the last attempt
        self._changed, self._done = changed, done
        threading.Thread(target=self._work, daemon=True, name="voice-download").start()

    def _work(self) -> None:
        try:
            self._room()
            if not self.pack.ready():
                for name, size, sha in self.pack.files:
                    self._insist(name, size, sha)
                self._unpack()
            self._done()
        except _Problem as e:
            self.error = str(e)
        except (urllib.error.URLError, OSError) as e:
            why = net.reason(e)
            self.error = STOPPED if self._got and why in ("dns", "refused") else self._why(why)
        except Exception as e:  # noqa: BLE001 - shown on screen, with "Tentar de novo"
            self.error = f"O download parou ({type(e).__name__}: {e})."
        finally:
            self.running = False
            self._changed()

    def _why(self, why: str) -> str:
        return WHY.get(why, STOPPED).replace("SITE", self.pack.site)

    def _unpack(self) -> None:
        """Takes the few files that matter out of the package, and throws the package away."""
        for name, size in self.pack.inside:
            self._say("Preparando os arquivos")
            archive, target = self.pack.folder / self.pack.files[0][0], self.pack.folder / _last(name)
            part = target.with_name(target.name + ".parte")
            try:
                with zipfile.ZipFile(archive) as z, z.open(name) as r, open(part, "wb") as w:
                    shutil.copyfileobj(r, w, 1 << 20)
            except (KeyError, zipfile.BadZipFile):
                raise _Problem("O pacote baixado não tem o que o painel precisa.") from None
            if part.stat().st_size != size:
                raise _Problem("O pacote baixado não tem o que o painel precisa.")
            os.replace(part, target)
        if self.pack.inside:
            for name, _, _ in self.pack.files:
                (self.pack.folder / name).unlink()

    def _room(self) -> None:
        folder = self.pack.folder
        folder.mkdir(parents=True, exist_ok=True)
        missing = sum(size for name, size, _ in self.pack.files if not (folder / name).is_file())
        missing += sum(size for name, size in self.pack.inside if not (folder / _last(name)).is_file())
        if missing and shutil.disk_usage(folder).free < missing + SPARE:
            raise _Problem(f"Falta espaço no disco: são precisos {(missing + SPARE) // 1_000_000} MB livres.")

    def _insist(self, name: str, size: int, sha: str) -> None:
        before, waits = self._got, list(WAITS)
        while True:
            self._moved = False
            try:
                return self._file(name, size, sha)
            except OSError as e:  # URLError is one too
                why = net.reason(e)
                print(f"[download] {name}: {why}: {type(e).__name__}: {e}", flush=True)
                if self._moved:
                    waits = list(WAITS)
                if why in ("certificate", "blocked") or not waits:
                    raise
                self._got = before
                self._say(f"A conexão falhou. Tentando de novo ({len(WAITS) - len(waits) + 1} de {len(WAITS)})")
                time.sleep(waits.pop(0))

    def _say(self, step: str) -> None:
        if step != self.step:
            self.step = step
            self._changed()

    def _count(self, size: int) -> None:
        self._got += size
        percent = min(100, 100 * self._got // sum(s for _, s, _ in self.pack.files))
        if percent != self.percent:
            self.percent = percent
            self._changed()

    def _file(self, name: str, size: int, sha: str) -> None:
        target = self.pack.folder / name
        if target.is_file() and target.stat().st_size == size:
            return self._count(size)
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + ".parte")
        have = part.stat().st_size if part.is_file() else 0
        if have > size:
            have = 0
        if have < size:
            with net.urlopen(self.pack.source + name, {"Range": f"bytes={have}-"} if have else {}, timeout=30) as r:
                if r.status != 206:
                    have = 0  # it cannot resume: this file starts again
                if r.length is not None and have + r.length != size:
                    raise _Problem(self._why("blocked"))  # a page of the network's filter, not the file
                self._say("Baixando")
                self._count(have)
                with open(part, "ab" if have else "wb") as f:
                    while block := r.read(1 << 18):
                        f.write(block)
                        self._count(len(block))
                        self._moved = True
            if part.stat().st_size < size:
                raise OSError("a conexão caiu")
        else:
            self._count(have)
        with open(part, "rb") as f:
            same = hashlib.file_digest(f, "sha256").hexdigest() == sha
        if not same:
            part.unlink()
            raise _Problem("Um arquivo chegou diferente do esperado e foi descartado. Tente de novo.")
        os.replace(part, target)
