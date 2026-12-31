"""A lista de ativos (ativos.json), editada pela página do painel ou à mão."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import NamedTuple

from . import files

BASE = Path(__file__).resolve().parent.parent
NAME = "ativos.json"
DEFAULT = {"ativos": ["MXRF11"], "intervalo_minutos": 5}
MAX_ASSETS = 60
CODE = re.compile(r"[A-Z0-9]{4}[0-9]{1,2}[A-Z]?")


class ConfigError(Exception):
    """O arquivo ou o código digitado tem um problema; o texto já explica qual."""


class Settings(NamedTuple):
    ativos: list[str]
    intervalo: int           # minutos
    ignorados: list[str]     # escritos à mão e que não parecem código de ativo


def normalize(code) -> str:
    code = str(code).strip().upper().removesuffix(".SA")
    if not CODE.fullmatch(code):
        raise ConfigError("Use o código de negociação da B3, como MXRF11 ou PETR4.")
    return code


def path(base: Path = BASE) -> Path:
    return base / NAME


def _read(base: Path) -> dict:
    try:
        text = path(base).read_text("utf-8-sig")  # o Bloco de Notas pode gravar com BOM
    except FileNotFoundError:
        return json.loads(json.dumps(DEFAULT))
    except UnicodeDecodeError:
        raise ConfigError(f"O {NAME} não está em UTF-8. Salve de novo escolhendo essa codificação.") from None
    try:
        data = json.loads(text)
    except ValueError as e:
        raise ConfigError(f"O {NAME} tem um erro de escrita perto da linha {getattr(e, 'lineno', '?')}. "
                          "Confira vírgulas e aspas.") from None
    if not isinstance(data, dict) or not isinstance(data.get("ativos"), list):
        raise ConfigError(f'O {NAME} precisa ter uma lista, como {{"ativos": ["MXRF11"]}}.')
    return data


def load(base: Path = BASE) -> Settings:
    data = _read(base)
    codes, ignored = [], []
    for item in data["ativos"]:
        try:
            code = normalize(item)
        except ConfigError:
            ignored.append(str(item)[:20])
            continue
        if code not in codes:
            codes.append(code)
    every = data.get("intervalo_minutos")
    every = every if isinstance(every, (int, float)) and not isinstance(every, bool) else DEFAULT["intervalo_minutos"]
    return Settings(codes[:MAX_ASSETS], int(min(max(every, 1), 240)), ignored)


def ensure(base: Path = BASE) -> None:
    """Na primeira vez, cria o arquivo para a pessoa ter o que editar."""
    with files.lock(base):
        if not path(base).exists():
            files.write_json(path(base), DEFAULT)


def add(code: str, base: Path = BASE) -> str:
    code = normalize(code)
    with files.lock(base):
        data, now = _read(base), load(base).ativos
        if code in now:
            raise ConfigError(f"{code} já está na lista.")
        if len(now) >= MAX_ASSETS:
            raise ConfigError(f"A lista vai até {MAX_ASSETS} ativos.")
        data["ativos"].append(code)
        files.write_json(path(base), data)
    return code


def remove(code: str, base: Path = BASE) -> bool:
    code = normalize(code)

    def same(item) -> bool:
        try:
            return normalize(item) == code
        except ConfigError:
            return False

    with files.lock(base):
        data = _read(base)
        rest = [i for i in data["ativos"] if not same(i)]
        if len(rest) == len(data["ativos"]):
            return False
        data["ativos"] = rest
        files.write_json(path(base), data)
    return True
