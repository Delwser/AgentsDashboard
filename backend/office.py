"""Looks of the agents' characters in the "Escritório" page.

Only looks the user saved are stored; the page draws a fixed random look (seeded
by the agent id) for everyone else.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Dict

OFFICE_FILE = Path(__file__).resolve().parent / "office.json"

_lock = threading.RLock()


def _load() -> Dict:
    try:
        with open(OFFICE_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(data: Dict) -> None:
    tmp = OFFICE_FILE.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, OFFICE_FILE)


def list_looks() -> Dict:
    with _lock:
        return _load()


def set_look(agent_id: str, look: Dict) -> Dict:
    with _lock:
        data = _load()
        data[agent_id] = look
        _save(data)
    return look


def remove(agent_id: str) -> None:
    with _lock:
        data = _load()
        if data.pop(agent_id, None) is not None:
            _save(data)
