"""The natural voices (Supertonic 3): which ones, where they live and the "Baixar vozes naturais" button.

They are optional, so the installer does not carry their 400 MB. After the download nothing else uses
the internet. Speaking with them is voice_synth.py, in the voice process.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import threading
import time
import urllib.error
from pathlib import Path
from typing import Callable, Dict, NamedTuple, Optional

import net
import paths


class Voice(NamedTuple):
    name: str      # shown in the list and saved in voice.json
    style: str     # its file in the model
    windows: str   # who speaks if it fails


VOICES = (Voice("Natural masculina", "M5", "Daniel"), Voice("Natural feminina", "F5", "Maria"))

# The authors closed the project: this exact version, checked file by file.
REVISION = "3cadd1ee6394adea1bd021217a0e650ede09a323"
SOURCE = f"https://huggingface.co/Supertone/supertonic-3/resolve/{REVISION}/"
FILES = [
    ("onnx/tts.json", 8253, "42078d3aef1cd43ab43021f3c54f47d2d75ceb4e75f627f118890128b06a0d09"),
    ("onnx/unicode_indexer.json", 277676, "9bf7346e43883a81f8645c81224f786d43c5b57f3641f6e7671a7d6c493cb24f"),
    ("voice_styles/M5.json", 291469, "dd22b92740314321f8ae11c5e87f8dd60d060f15dd3a632b5adf77f471f77af2"),
    ("voice_styles/F5.json", 291479, "45966e73316415626cf41a7d1c6f3b4c70dbc1ba2bee5c1978ef0ce33244fc8d"),
    ("onnx/duration_predictor.onnx", 3700147, "c3eb91414d5ff8a7a239b7fe9e34e7e2bf8a8140d8375ffb14718b1c639325db"),
    ("onnx/text_encoder.onnx", 36416150, "c7befd5ea8c3119769e8a6c1486c4edc6a3bc8365c67621c881bbb774b9902ff"),
    ("onnx/vocoder.onnx", 101424195, "085de76dd8e8d5836d6ca66826601f615939218f90e519f70ee8a36ed2a4c4ba"),
    ("onnx/vector_estimator.onnx", 256534781, "883ac868ea0275ef0e991524dc64f16b3c0376efd7c320af6b53f5b780d7c61c"),
]
# An update replaces the program's own models/ folder, so there it goes with the person's data.
FOLDER = (paths.DATA if paths.PROGRAM else paths.MODELS) / "voz-natural"
SPARE = 200_000_000  # disk to leave free
WAITS = (2, 5, 10, 20)  # seconds before each new attempt; moving forward starts the count again
WHY = {
    "certificate": "Este PC não reconheceu o certificado do site das vozes (huggingface.co). Confira a data e a hora do Windows. "
                   "Em PC de empresa, o antivírus ou a rede pode estar no caminho.",
    "blocked": "A rede ou o antivírus deste PC bloqueou o site das vozes (huggingface.co). Em PC de empresa, peça a liberação.",
    "server": "O site das vozes (huggingface.co) não respondeu direito. Tente de novo daqui a pouco.",
    "dns": "Este PC não encontrou o site das vozes (huggingface.co). Confira a internet; se ela funciona, a rede pode bloquear o site.",
    "refused": "A conexão com o site das vozes (huggingface.co) foi derrubada. Um antivírus ou firewall pode estar bloqueando.",
}
STOPPED = "O download parou. Confira a internet e tente de novo: ele continua de onde parou. " \
          "Se parar sempre no mesmo ponto, um antivírus ou firewall pode estar bloqueando."

_lock = threading.Lock()
_job: Optional["_Job"] = None


def find(name: str) -> Optional[Voice]:
    return next((v for v in VOICES if v.name == name), None)


def ready() -> bool:
    try:
        return all((FOLDER / name).stat().st_size == size for name, size, _ in FILES)
    except OSError:
        return False


def state() -> Dict:
    job = _job
    if job and job.running:
        return {"state": "downloading", "step": job.step, "percent": job.percent, "error": None}
    if ready():
        return {"state": "ready", "step": "", "percent": None, "error": None}
    if job and job.error:
        return {"state": "error", "step": "", "percent": None, "error": job.error}
    return {"state": "missing", "step": "", "percent": None, "error": None}


def install(changed: Callable[[], None] = lambda: None, done: Callable[[], None] = lambda: None) -> None:
    """`changed`: something new to show. `done`: they can be used."""
    global _job
    with _lock:
        if not (_job and _job.running):
            _job = _Job(changed, done)


class _Problem(Exception):
    """A message for the person."""


class _Job:
    def __init__(self, changed: Callable, done: Callable):
        self.running, self.step, self.percent, self.error = True, "Conectando", None, None
        self._got = 0       # bytes in place, of all the files
        self._moved = False  # something arrived since the last attempt
        self._changed, self._done = changed, done
        threading.Thread(target=self._work, daemon=True, name="voice-download").start()

    def _work(self) -> None:
        try:
            self._room()
            for name, size, sha in FILES:
                self._insist(name, size, sha)
            self._done()
        except _Problem as e:
            self.error = str(e)
        except (urllib.error.URLError, OSError) as e:
            why = net.reason(e)
            self.error = STOPPED if self._got and why in ("dns", "refused") else WHY.get(why, STOPPED)
        except Exception as e:  # noqa: BLE001 - shown on screen, with "Tentar de novo"
            self.error = f"O download parou ({type(e).__name__}: {e})."
        finally:
            self.running = False
            self._changed()

    def _room(self) -> None:
        FOLDER.mkdir(parents=True, exist_ok=True)
        missing = sum(size for name, size, _ in FILES if not (FOLDER / name).is_file())
        if missing and shutil.disk_usage(FOLDER).free < missing + SPARE:
            raise _Problem(f"Falta espaço no disco: são precisos {(missing + SPARE) // 1_000_000} MB livres.")

    def _insist(self, name: str, size: int, sha: str) -> None:
        before, waits = self._got, list(WAITS)
        while True:
            self._moved = False
            try:
                return self._file(name, size, sha)
            except OSError as e:  # URLError is one too
                why = net.reason(e)
                print(f"[voz] download de {name}: {why}: {type(e).__name__}: {e}", flush=True)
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
        percent = min(100, 100 * self._got // sum(s for _, s, _ in FILES))
        if percent != self.percent:
            self.percent = percent
            self._changed()

    def _file(self, name: str, size: int, sha: str) -> None:
        target = FOLDER / name
        if target.is_file() and target.stat().st_size == size:
            return self._count(size)
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + ".parte")
        have = part.stat().st_size if part.is_file() else 0
        if have > size:
            have = 0
        if have < size:
            with net.urlopen(SOURCE + name, {"Range": f"bytes={have}-"} if have else {}, timeout=30) as r:
                if r.status != 206:
                    have = 0  # it cannot resume: this file starts again
                if r.length is not None and have + r.length != size:
                    raise _Problem(WHY["blocked"])  # a page of the network's filter, not the file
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
