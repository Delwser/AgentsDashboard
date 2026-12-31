"""O último resultado (dados/cotacoes.json)."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from . import files
from .config import BASE

VERSION = 1


def path(base: Path = BASE) -> Path:
    return base / "dados" / "cotacoes.json"


def load(base: Path = BASE) -> dict:
    try:
        data = json.loads(path(base).read_text("utf-8"))
        if data["versao"] == VERSION and isinstance(data["ativos"], dict):
            return data
    except (OSError, ValueError, KeyError, TypeError):
        pass  # danificado ou de outra versão: a próxima busca refaz
    return {"versao": VERSION, "ativos": {}}


def update(base: Path, change: Callable[[dict], None]) -> dict:
    with files.lock(base):
        data = load(base)
        change(data)
        files.write_json(path(base), data)
    return data


def when(text) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
