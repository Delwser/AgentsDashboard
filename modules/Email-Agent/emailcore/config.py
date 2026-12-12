"""Caminhos e arquivos de configuração do agente (contas, settings, filtros, perfil)."""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
REPLACE_ATTEMPTS = 10

DEFAULT_SETTINGS = {
    "modelo": "qwen2.5:3b",
    "ollama_url": "http://127.0.0.1:11434",
    "max_emails": 100,
    "dias_retencao": 7,
    "espera_max_s": 180,
}


@dataclass
class Account:
    apelido: str
    email: str
    cor: str


def _read_json(path: Path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def atomic_write_text(path: Path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    # Atomic: never leaves a half-written file. On Windows the swap fails while another
    # process (the dashboard reading the list) has the target open, so retry briefly.
    for attempt in range(REPLACE_ATTEMPTS):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == REPLACE_ATTEMPTS - 1:
                raise
            time.sleep(0.1 * (attempt + 1))


def atomic_write_json(path: Path, data) -> None:
    atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False))


def load_accounts(base: Path = BASE) -> list[Account]:
    raw = _read_json(Path(base) / "accounts.json", [])
    return [Account(a["apelido"], a["email"], a.get("cor", "#7c9dff")) for a in raw if isinstance(a, dict)]


def save_accounts(accounts: list[Account], base: Path = BASE) -> None:
    atomic_write_json(Path(base) / "accounts.json", [asdict(a) for a in accounts])


def load_settings(base: Path = BASE) -> dict:
    user = _read_json(Path(base) / "config.json", {})
    return {**DEFAULT_SETTINGS, **(user if isinstance(user, dict) else {})}


def load_filters(base: Path = BASE) -> dict:
    data = _read_json(Path(base) / "filtros.json", None)
    if not isinstance(data, dict):
        return {"versao": 1, "limite": 60, "regras": []}
    return {"versao": 1, "limite": data.get("limite", 60), "regras": list(data.get("regras", []))}


def save_filters(data: dict, base: Path = BASE) -> None:
    atomic_write_json(Path(base) / "filtros.json", data)


def load_profile(base: Path = BASE) -> str:
    try:
        return (Path(base) / "perfil.txt").read_text(encoding="utf-8")
    except OSError:
        return ""


def save_profile(text: str, base: Path = BASE) -> None:
    atomic_write_text(Path(base) / "perfil.txt", text)
