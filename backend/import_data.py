"""Brings the data of the browser mode (a dashboard folder the person picks) into the program.

All or nothing: every file is read and checked before anything is written, what was here goes to a copy
first, and a failure in the middle puts everything back. The old folder is only read.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Dict, Optional

import agent_manager as am
import commands
import email_bridge as eb
import gcal_sync
import modules
import office
import paths
import program
import tasks
import voice_config

# file -> (module, attribute that holds its path, lock its writers use)
TARGETS = {
    "agents.json": (am, "AGENTS_FILE", am._lock),
    "tasks.json": (tasks, "TASKS_FILE", tasks._lock),
    "commands.json": (commands, "COMMANDS_FILE", commands._lock),
    "office.json": (office, "OFFICE_FILE", office._lock),
    "voice.json": (voice_config, "VOICE_FILE", voice_config._lock),
    "gcal.json": (gcal_sync, "CONFIG_FILE", gcal_sync._lock),
    "google_client.json": (gcal_sync, "CLIENT_FILE", gcal_sync._lock),
    "google_token.json": (gcal_sync, "TOKEN_FILE", gcal_sync._lock),
    "email.json": (eb, "CONFIG_FILE", eb._lock),
}


def _target(name: str) -> Path:
    module, attr, _ = TARGETS[name]
    return getattr(module, attr)


def _same(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _source(folder: str) -> Path:
    """The backend folder of the dashboard the person picked."""
    if folder and os.path.isabs(folder):
        for d in (Path(folder), Path(folder) / "backend"):
            if (d / "agent_manager.py").is_file() and (d / "main.py").is_file():
                if _same(d, paths.ROOT / "backend") or _same(d, paths.DATA):
                    raise am.Invalid("Essa é a pasta do próprio programa. Escolha a pasta do modo navegador.")
                return d
    raise am.Invalid("Essa não é a pasta do Agents Dashboard. Escolha a pasta onde está o start.bat.")


def _parse(name: str, raw: bytes) -> Dict:
    try:
        data = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError
        if name in ("agents.json", "commands.json") and not all(isinstance(v, dict) for v in data.values()):
            raise ValueError
        if name == "agents.json" and not all(isinstance(v.get("folder"), str) for v in data.values()):
            raise ValueError
        if name == "tasks.json" and not isinstance(data.get("tasks", {}), dict):
            raise ValueError
    except ValueError:
        raise am.Invalid(f"O arquivo {name} dessa pasta está danificado. Nada foi mudado.") from None
    return data


def _read(folder: str) -> Dict[str, bytes]:
    source, found = _source(folder), {}
    for name in TARGETS:
        try:
            found[name] = (source / name).read_bytes()
        except FileNotFoundError:
            continue
        except OSError as e:
            raise am.Invalid(f"Não foi possível ler {name} ({e.strerror}). Nada foi mudado.") from None
        _parse(name, found[name])
    if not found:
        raise am.Invalid("Essa pasta é do Agents Dashboard, mas ainda não tem dados.")
    return found


def _bundled(agents: Dict) -> Dict:
    """The entries of the e-mail agent that came with the program and of the modules, if still on the list."""
    own = [paths.DATA / "email-agent", *(modules.FOLDER / m for m in modules.CATALOG)]
    return {i: a for i, a in agents.items() if any(_same(Path(a.get("folder", "")), f) for f in own)}


def _has_current_data() -> bool:
    agents = am._load()
    return (len(agents) > len(_bundled(agents)) or bool(tasks._load()["tasks"])
            or gcal_sync.TOKEN_FILE.exists() or (paths.DATA / "email-agent" / "accounts.json").exists())


def look(folder: str) -> Dict:
    out = {"ok": False, "error": None, "agents": 0, "tasks": 0, "commands": 0, "has_current_data": _has_current_data()}
    try:
        data = {name: _parse(name, raw) for name, raw in _read(folder).items()}
    except am.Invalid as e:
        return {**out, "error": str(e)}
    return {**out, "ok": True, "agents": len(data.get("agents.json", {})),
            "tasks": len(data.get("tasks.json", {}).get("tasks", {})), "commands": len(data.get("commands.json", {}))}


def _write(name: str, raw: Optional[bytes]) -> None:
    path = _target(name)
    with TARGETS[name][2]:
        if raw is None:
            path.unlink(missing_ok=True)
            return
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(raw)
        try:
            os.replace(tmp, path)
        except OSError:
            tmp.unlink(missing_ok=True)
            raise


def run(folder: str) -> Optional[Path]:
    """Returns the folder of the copy of what was here before (None if there was nothing)."""
    new = _read(folder)
    with am._lock:  # nobody starts or adds an agent meanwhile
        if any(a["pid"] for a in am.list_agents()):
            raise am.Conflict("Pare os agentes antes de trazer os dados.")

        agents = _parse("agents.json", new.get("agents.json", b"{}"))
        linked = agents.get(_parse("email.json", new.get("email.json", b"{}")).get("agent_id"))
        own_mail = bool(linked and eb._has_core(linked["folder"]))
        if not own_mail:
            new.pop("email.json", None)  # keeps the link to the agent that came with the program
            if "agents.json" in new:
                new["agents.json"] = json.dumps({**agents, **_bundled(am._load())}, indent=2, ensure_ascii=False).encode()

        before = {name: _target(name).read_bytes() if _target(name).exists() else None for name in TARGETS}
        backup = None
        if any(raw is not None for raw in before.values()):
            backup = paths.DATA / time.strftime("copia-%Y%m%d-%H%M%S")
            n = 1
            while backup.exists():
                n += 1
                backup = backup.with_name(time.strftime("copia-%Y%m%d-%H%M%S") + f"-{n}")
            backup.mkdir()
            for name, raw in before.items():
                if raw is not None:
                    (backup / name).write_bytes(raw)

        written = []
        try:
            for name, raw in new.items():
                written.append(name)
                _write(name, raw)
        except OSError as e:
            for name in written:
                try:
                    _write(name, before[name])
                except OSError:
                    print(f"[dados] {name} não voltou ao que era; a cópia está em {backup}")
            raise am.Conflict(f"Não foi possível gravar os dados ({e.strerror or e}). Nada foi mudado.") from None
    program.update_settings(import_offered=True, **({"email_autostart_pending": False} if own_mail else {}))
    return backup
