"""Who is using the dashboard's port. `python desktop/porta.py [porta]` prints the kind."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import NamedTuple, Optional

import psutil

PORT = 51555
# script -> a file that must be beside it, so a stranger's main.py is never taken for ours
OURS = {"navegador": ("backend", "main.py", "agent_manager.py"), "programa": ("desktop", "programa.py", "bandeja.py")}


class Dono(NamedTuple):
    tipo: str            # livre | programa | navegador | outro
    pid: Optional[int]


def _kind(proc: psutil.Process) -> str:
    try:
        args, cwd = proc.cmdline()[1:], proc.cwd()
    except (psutil.Error, OSError):
        return "outro"
    for arg in args:
        script = Path(cwd, arg)
        for kind, (folder, name, beside) in OURS.items():
            if (script.name.lower(), script.parent.name.lower()) == (name, folder) and script.with_name(beside).is_file():
                return kind
    return "outro"


def dono(port: int = PORT) -> Dono:
    for c in psutil.net_connections("tcp"):
        if c.status == psutil.CONN_LISTEN and c.laddr.port == port:
            if not c.pid:
                return Dono("outro", None)
            try:
                return Dono(_kind(psutil.Process(c.pid)), c.pid)
            except psutil.NoSuchProcess:
                return Dono("livre", None)
    return Dono("livre", None)


if __name__ == "__main__":
    print(dono(int(sys.argv[1]) if len(sys.argv) > 1 else PORT).tipo)
