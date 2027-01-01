"""Settings of the Conversa page (conversa.json): which AI, what it may touch and whether it speaks."""
from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import PurePath
from typing import Dict, List

import chat_rules
import chat_tools
import paths

CONFIG_FILE = paths.DATA / "conversa.json"
DEFAULTS: Dict = {"provider": "", "level": "consultar", "folders": [], "speak": True, "aloud": "tudo"}  # no provider: the first one ready
LEVELS = ("consultar", "pastas")
ALOUD = ("tudo", "resumo")  # how much of an answer is spoken
MAX_FOLDERS = 10
SYSTEM = ("WINDIR", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA", "APPDATA", "LOCALAPPDATA")

_lock = threading.RLock()


class Invalid(Exception):
    """A setting that can't be saved; the message is shown to the person."""


def _folder(value) -> str:
    if not isinstance(value, str) or not value or not os.path.isabs(value) or not os.path.isdir(value):
        raise Invalid(f"Pasta não encontrada: {value}")
    path = os.path.normpath(value)
    real = os.path.normcase(os.path.realpath(path))

    def within(top: str) -> bool:
        top = os.path.normcase(os.path.realpath(top))
        return real == top or real.startswith(top.rstrip("\\/") + os.sep)
    if os.path.dirname(real) == real:
        raise Invalid("Escolha uma pasta, não o disco inteiro")
    home = os.path.normcase(os.path.realpath(os.environ.get("USERPROFILE") or os.path.expanduser("~")))
    if home == real or home.startswith(real + os.sep):
        raise Invalid("Escolha uma pasta dentro da sua, não a pasta do usuário inteira")
    if any(p.lower() in chat_rules.SECRET_FOLDERS for p in (*PurePath(real).parts, *PurePath(path).parts)):
        raise Invalid("Essa pasta guarda logins e chaves, e não pode ser liberada")
    system = [os.environ[k] for k in SYSTEM if os.environ.get(k)]
    # inside one of them, or holding one (AppData holds Local and Roaming)
    if any(within(top) or os.path.normcase(os.path.realpath(top)).startswith(real + os.sep) for top in system):
        raise Invalid("Essa pasta é do Windows ou de programas instalados, e não pode ser liberada")
    return path


def _check(field: str, value):
    if field == "speak":
        if not isinstance(value, bool):
            raise Invalid("Valor inválido")
    elif field == "aloud":
        if value not in ALOUD:
            raise Invalid("Valor inválido")
    elif field == "provider":
        if value != "" and value not in chat_tools.ALL:
            raise Invalid("Essa IA não existe aqui")
    elif field == "level":
        if value not in LEVELS:
            raise Invalid("Nível desconhecido")
    elif field == "folders":
        if not isinstance(value, list) or len(value) > MAX_FOLDERS:
            raise Invalid(f"Escolha até {MAX_FOLDERS} pastas")
        folders: List[str] = []
        for v in value:
            folder = _folder(v)
            if os.path.normcase(folder) not in map(os.path.normcase, folders):
                folders.append(folder)
        return folders
    else:
        raise Invalid(f"Configuração desconhecida: {field}")
    return value


def _whole(cfg: Dict) -> None:
    if cfg["level"] == "pastas":
        if not cfg["folders"]:
            raise Invalid("Escolha pelo menos uma pasta")
        tool = chat_tools.ALL.get(cfg["provider"])
        if tool and "pastas" not in tool.levels:
            raise Invalid(f"Com {tool.name} só dá para consultar")


def _saved() -> Dict:
    """What the file says. Its folders may be gone for now: a USB drive, a network drive, another name."""
    with _lock:
        try:
            raw = json.loads(CONFIG_FILE.read_text("utf-8"))
        except (OSError, ValueError):
            raw = {}
    cfg = copy.deepcopy(DEFAULTS)
    for field in DEFAULTS if isinstance(raw, dict) else ():
        if field == "folders":
            folders = raw.get(field)
            cfg[field] = [f for f in folders if isinstance(f, str) and f][:MAX_FOLDERS] if isinstance(folders, list) else []
        elif field in raw:
            try:
                cfg[field] = _check(field, raw[field])
            except (Invalid, TypeError):
                pass
    return cfg


def load() -> Dict:
    """Always complete, with only what may be used right now; whatever is wrong falls back to the safest.
    `missing`: chosen folders that aren't there; they count again when they come back."""
    cfg = _saved()
    folders, cfg["folders"], cfg["missing"] = cfg["folders"], [], []
    for f in folders:
        try:
            cfg["folders"].append(_folder(f))
        except Invalid:
            if not os.path.isdir(f):
                cfg["missing"].append(f)
    try:
        _whole(cfg)
    except Invalid:
        cfg["level"] = "consultar"
    return cfg


def update(**fields) -> Dict:
    with _lock:
        cfg = _saved()
        gone = {f for f in cfg["folders"] if not os.path.isdir(f)}
        checked = dict(fields)
        kept: List[str] = []
        if isinstance(fields.get("folders"), list):  # a known folder that is away for now may stay on the list
            kept = [f for f in fields["folders"] if isinstance(f, str) and f in gone]
            checked["folders"] = [f for f in fields["folders"] if f not in kept]
        cfg.update({k: _check(k, v) for k, v in checked.items()})
        if kept:
            cfg["folders"] = [*cfg["folders"], *kept]
        if len(cfg["folders"]) > MAX_FOLDERS:
            raise Invalid(f"Escolha até {MAX_FOLDERS} pastas")
        if set(fields) - {"speak", "aloud"}:
            _whole(cfg)
        tmp = CONFIG_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), "utf-8")
        os.replace(tmp, CONFIG_FILE)
        return load()
