"""The only place that decides where files live and which Python runs things.

Browser mode (the repository): data next to the code, as always. Installed program: the installer
leaves a file called PROGRAMA in the root, and everything that changes goes to the user's data folder,
so an update can replace the program without touching it.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Mapping, NamedTuple


class Paths(NamedTuple):
    ROOT: Path          # holds backend/, frontend/, models/
    PROGRAM: bool       # running as the installed program
    DATA: Path          # settings files
    LOGS: Path
    MODELS: Path
    PYTHON: str         # interpreter for agents, voice, terminal and new environments
    DEFAULT_CWD: str    # where a new terminal opens


def resolve(root: Path, env: Mapping[str, str], executable: str) -> Paths:
    program = (root / "PROGRAMA").is_file()
    models = root / "models"
    if not program:
        # The folder that holds the dashboard (e.g. C:\Projetos) is where the projects live.
        return Paths(root, False, root / "backend", root / "logs", models, executable, str(root.parent))
    home = env.get("USERPROFILE") or str(Path.home())
    local = env.get("LOCALAPPDATA") or str(Path(home) / "AppData" / "Local")
    # PROVA is left by the proof installer (/DTeste), so testing it never reaches the real data.
    name = "AgentsDashboardProva" if (root / "PROVA").is_file() else "AgentsDashboard"
    data = Path(env.get("AGENTS_DASHBOARD_DATA") or Path(local) / name)
    # The program itself runs on pythonw.exe, which has no output: children need the console one.
    exe = Path(executable)
    python = str(exe.with_name("python.exe")) if exe.name.lower() == "pythonw.exe" else executable
    return Paths(root, True, data, data / "logs", models, python, home)


ROOT, PROGRAM, DATA, LOGS, MODELS, PYTHON, DEFAULT_CWD = resolve(
    Path(__file__).resolve().parent.parent, os.environ, sys.executable)
if PROGRAM:
    DATA.mkdir(parents=True, exist_ok=True)
