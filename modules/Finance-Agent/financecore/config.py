"""A lista de ativos (ativos.json), editada pela página do painel ou à mão.

Um item é só o código, "MXRF11", ou o código e quantas cotas a pessoa tem:
{"codigo": "MXRF11", "quantidade": 100}.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import NamedTuple

from . import files

BASE = Path(__file__).resolve().parent.parent
NAME = "ativos.json"
DEFAULT = {"ativos": ["MXRF11"], "intervalo_minutos": 60}
MAX_ASSETS = 60
MAX_QUANTITY = 1_000_000_000
CODE = re.compile(r"[A-Z0-9]{4}[0-9]{1,2}[A-Z]?")


class ConfigError(Exception):
    """O arquivo ou o código digitado tem um problema; o texto já explica qual."""


class Settings(NamedTuple):
    ativos: list[str]
    intervalo: int           # minutos
    ignorados: list[str]     # escritos à mão e que não parecem código de ativo
    quantidades: dict[str, int] = {}
    sem_quantidade: tuple = ()  # a quantidade escrita à mão não é um número inteiro


def normalize(code) -> str:
    code = str(code).strip().upper().removesuffix(".SA")
    if not CODE.fullmatch(code):
        raise ConfigError("Use o código de negociação da B3, como MXRF11 ou PETR4.")
    return code


def _code(item):
    return item.get("codigo") if isinstance(item, dict) else item


def quantity(value) -> int:
    """Cotas inteiras; vazio é zero."""
    text = "" if value is None else str(value).strip()
    if isinstance(value, float) and value.is_integer():
        text = str(int(value))
    if isinstance(value, bool) or not re.fullmatch(r"[0-9]{0,10}", text) or int(text or 0) > MAX_QUANTITY:
        raise ConfigError("A quantidade precisa ser um número inteiro, como 100.")
    return int(text or 0)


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
    codes, ignored, amounts, odd = [], [], {}, []
    for item in data["ativos"]:
        try:
            code = normalize(_code(item))
        except ConfigError:
            ignored.append(str(_code(item))[:20])
            continue
        if code in codes:
            continue
        codes.append(code)
        try:
            if isinstance(item, dict) and (amount := quantity(item.get("quantidade"))):
                amounts[code] = amount
        except ConfigError:
            odd.append(code)
    every = data.get("intervalo_minutos")
    every = every if isinstance(every, (int, float)) and not isinstance(every, bool) else DEFAULT["intervalo_minutos"]
    return Settings(codes[:MAX_ASSETS], int(min(max(every, 1), 240)), ignored, amounts, tuple(odd))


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


def _same(item, code: str) -> bool:
    try:
        return normalize(_code(item)) == code
    except ConfigError:
        return False


def set_quantity(code: str, value, base: Path = BASE) -> bool:
    """False se o ativo não está na lista. Zero ou vazio tira a quantidade."""
    code, amount = normalize(code), quantity(value)
    with files.lock(base):
        data = _read(base)
        spot = next((i for i, item in enumerate(data["ativos"]) if _same(item, code)), None)
        if spot is None:
            return False
        old = data["ativos"][spot]
        item = {**(old if isinstance(old, dict) else {}), "codigo": code, "quantidade": amount}
        if not amount:
            del item["quantidade"]
        data["ativos"][spot] = item if len(item) > 1 else code
        files.write_json(path(base), data)
    return True


def remove(code: str, base: Path = BASE) -> bool:
    code = normalize(code)
    with files.lock(base):
        data = _read(base)
        rest = [i for i in data["ativos"] if not _same(i, code)]
        if len(rest) == len(data["ativos"]):
            return False
        data["ativos"] = rest
        files.write_json(path(base), data)
    return True
