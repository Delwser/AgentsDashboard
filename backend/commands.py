"""Saved commands ("snippets") that run in a terminal with one click.

A command can have parameters written as {{name}} or {{name:default}}; the
page asks for their values before running it.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Dict

COMMANDS_FILE = Path(__file__).resolve().parent / "commands.json"
PARAM_RE = re.compile(r"\{\{\s*([\w-]+)\s*(?::([^}]*))?\}\}")

_lock = threading.RLock()


class NotFound(Exception):
    pass


_EXAMPLES = [
    {
        "name": "Ping",
        "description": "Testa se um host responde.",
        "command": "ping -n {{vezes:4}} {{host:8.8.8.8}}",
        "shell": "powershell",
    },
    {
        "name": "Portas em uso",
        "description": "Lista as portas TCP abertas e o PID de cada uma.",
        "command": "netstat -ano | findstr LISTENING",
        "shell": "cmd",
    },
    {
        "name": "Versões do Python e pip",
        "description": "Mostra qual python/pip estão no PATH deste terminal.",
        "command": "python --version\nwhere.exe python\npip --version",
        "shell": "powershell",
    },
]


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _load() -> Dict:
    if not COMMANDS_FILE.exists():
        # First run: a few examples showing how parameters work
        data = {}
        for ex in _EXAMPLES:
            cid = uuid.uuid4().hex[:8]
            data[cid] = _record(cid, **ex)
        _save(data)
        return data
    try:
        with open(COMMANDS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def _save(data: Dict) -> None:
    tmp = COMMANDS_FILE.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, COMMANDS_FILE)


def _record(cid: str, name: str, command: str, shell: str = "powershell",
            description: str = "", cwd: str = "", agent_id: str = "") -> Dict:
    return {
        "id": cid,
        "name": name,
        "description": description,
        "command": command,
        "shell": shell,
        "cwd": cwd,
        "agent_id": agent_id,
        "created_at": _now(),
        "last_run": "",
        "runs": 0,
    }


def params_of(command: str) -> list:
    """[{name, default}] in order of first appearance."""
    seen, out = set(), []
    for m in PARAM_RE.finditer(command):
        if m.group(1) not in seen:
            seen.add(m.group(1))
            out.append({"name": m.group(1), "default": (m.group(2) or "").strip()})
    return out


def _public(rec: Dict) -> Dict:
    return {**rec, "params": params_of(rec.get("command", ""))}


def list_commands() -> list:
    with _lock:
        data = _load()
    return sorted((_public(r) for r in data.values()), key=lambda r: r["name"].lower())


def create(**fields) -> Dict:
    with _lock:
        data = _load()
        cid = uuid.uuid4().hex[:8]
        data[cid] = _record(cid, **fields)
        _save(data)
        return _public(data[cid])


_EDITABLE = ("name", "description", "command", "shell", "cwd", "agent_id")


def update(cid: str, **fields) -> Dict:
    with _lock:
        data = _load()
        rec = data.get(cid)
        if not rec:
            raise NotFound("Comando não encontrado")
        rec.update({k: v for k, v in fields.items() if k in _EDITABLE and v is not None})
        _save(data)
        return _public(rec)


def delete(cid: str) -> None:
    with _lock:
        data = _load()
        if data.pop(cid, None) is None:
            raise NotFound("Comando não encontrado")
        _save(data)


def mark_run(cid: str) -> Dict:
    with _lock:
        data = _load()
        rec = data.get(cid)
        if not rec:
            raise NotFound("Comando não encontrado")
        rec["runs"] = rec.get("runs", 0) + 1
        rec["last_run"] = _now()
        _save(data)
        return _public(rec)
