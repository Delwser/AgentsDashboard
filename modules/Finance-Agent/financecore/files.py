"""Gravação que não deixa arquivo pela metade, e a trava entre o agente e o painel (dois processos)."""
from __future__ import annotations

import json
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

try:
    import msvcrt
except ImportError:  # fora do Windows só existe a trava entre threads
    msvcrt = None

WAIT_S = 10
_threads = threading.RLock()
_depth = 0


@contextmanager
def lock(base: Path):
    """Reentrante. O Windows solta a trava sozinho se o processo morrer."""
    global _depth
    with _threads:
        if _depth or msvcrt is None:
            _depth += 1
            try:
                yield
            finally:
                _depth -= 1
            return
        folder = base / "dados"
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / ".trava", "a+b") as f:
            _acquire(f)
            _depth = 1
            try:
                yield
            finally:
                _depth = 0
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def _acquire(f) -> None:
    end = time.monotonic() + WAIT_S
    while True:
        try:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            return
        except OSError:
            if time.monotonic() > end:
                raise
            time.sleep(0.05)


def write_json(target: Path, data) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", "utf-8")
    for attempt in range(40):  # no Windows a troca falha enquanto alguém está lendo o arquivo
        try:
            os.replace(tmp, target)
            return
        except PermissionError:
            if attempt == 39:
                raise
            time.sleep(0.05)
