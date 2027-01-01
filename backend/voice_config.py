"""Settings of the voice assistant (backend/voice.json). Everything starts switched off."""
from __future__ import annotations

import copy
import json
import os
import re
import threading
from typing import Dict

import paths
import voice_models
import voice_routines
from voice_text import FILLER, OTHER_ORDERS, VERBS, norm

VOICE_FILE = paths.DATA / "voice.json"
DEFAULTS: Dict = {"enabled": False, "wake": False, "name": "Alan", "mic": "", "voice": "Daniel",
                  "volume": 80, "model": "leve", "device": "cpu", "brain": "local", "agents": {}, "routines": voice_routines.DEFAULT,
                  "alerts": {"failures": True, "tasks": True, "quiet_from": "22:00", "quiet_to": "07:00"},
                  "ran": {}}  # the day each routine last ran by itself
MAX_NICK = 40
BRAINS = ("local", "hibrido", "nuvem")  # who answers: only this PC, this PC and then the AI, or only the AI

_lock = threading.RLock()


class Invalid(Exception):
    """A setting that can't be saved; the message is shown to the user."""


def _reserved(words: list) -> bool:
    return all(w in VERBS or w in OTHER_ORDERS or w in FILLER for w in words)


def _check(field: str, value):
    """The value ready to be saved, or Invalid."""
    if field in ("enabled", "wake"):
        if not isinstance(value, bool):
            raise Invalid("Valor inválido")
        return value
    if field == "volume":
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
            raise Invalid("O volume vai de 0 a 100")
        return value
    if field in ("model", "device", "brain"):
        if value not in {"model": voice_models.MODELS, "device": voice_models.DEVICES, "brain": BRAINS}[field]:
            raise Invalid("Valor inválido")
        return value
    if field == "routines":
        try:
            return voice_routines.check(value)
        except voice_routines.Bad as e:
            raise Invalid(str(e)) from None
    if field == "alerts":
        return _alerts(value)
    if field == "ran":
        if not isinstance(value, dict) or not all(isinstance(v, str) for v in value.values()):
            raise Invalid("Valor inválido")
        return value
    if field not in ("name", "mic", "voice"):
        raise Invalid(f"Configuração desconhecida: {field}")
    if not isinstance(value, str) or len(value) > 200:
        raise Invalid("Valor inválido")
    value = value.strip()
    if field == "name":
        words = norm(value)
        if len(words) != 1 or not 3 <= len(words[0]) <= 20:
            raise Invalid("O nome precisa ser uma palavra só, com 3 a 20 letras")
        if _reserved(words):
            raise Invalid("Esse nome é uma palavra de comando. Escolha outro")
    return value


def _alerts(value) -> Dict:
    if not isinstance(value, dict) or set(value) - set(DEFAULTS["alerts"]):
        raise Invalid("Valor inválido")
    value = {**DEFAULTS["alerts"], **value}
    if not isinstance(value["failures"], bool) or not isinstance(value["tasks"], bool):
        raise Invalid("Valor inválido")
    for end in ("quiet_from", "quiet_to"):
        if not isinstance(value[end], str) or value[end] and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value[end]):
            raise Invalid("Horário de silêncio inválido")
    return value


def _agent(value) -> Dict:
    if not isinstance(value, dict):
        raise Invalid("Valor inválido")
    nick, confirm = value.get("nick", ""), value.get("confirm", False)
    if not isinstance(nick, str) or not isinstance(confirm, bool):
        raise Invalid("Valor inválido")
    return {"nick": nick, "confirm": confirm}


def _read() -> Dict:
    try:
        with open(VOICE_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(cfg: Dict) -> None:
    tmp = VOICE_FILE.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    os.replace(tmp, VOICE_FILE)


def load() -> Dict:
    """Always complete: a missing or bad value falls back to its default."""
    with _lock:
        raw = _read()
    cfg = copy.deepcopy(DEFAULTS)
    for field in DEFAULTS:
        if field == "agents" or field not in raw:
            continue
        try:
            cfg[field] = _check(field, raw[field])
        except Invalid:
            pass
    agents = raw.get("agents")
    for agent_id, value in (agents.items() if isinstance(agents, dict) else ()):
        try:
            cfg["agents"][agent_id] = _agent(value)
        except Invalid:
            pass
    return cfg


def update(**fields) -> Dict:
    checked = {k: _check(k, v) for k, v in fields.items()}
    with _lock:
        cfg = load()
        if "name" in checked and any(norm(a["nick"]) == norm(checked["name"]) for a in cfg["agents"].values()):
            raise Invalid("Um agente já usa esse nome como apelido")
        cfg.update(checked)
        _save(cfg)
        return cfg


def set_agent(agent_id: str, nick: str, confirm: bool, others: Dict[str, str]) -> Dict:
    """`others`: id -> name of the registered agents (may include this one)."""
    nick = nick.strip()
    said = "".join(norm(nick))
    with _lock:
        cfg = load()
        if nick:
            if len(nick) > MAX_NICK:
                raise Invalid(f"O apelido pode ter até {MAX_NICK} letras")
            if not said or _reserved(norm(nick)):
                raise Invalid("Esse apelido não dá para chamar por voz. Escolha outro")
            if said == "".join(norm(cfg["name"])):
                raise Invalid(f"{cfg['name']} já é o nome do assistente")
            for other_id, name in others.items():
                other_nick = cfg["agents"].get(other_id, {}).get("nick", "")
                if other_id != agent_id and said in ("".join(norm(name)), "".join(norm(other_nick))):
                    raise Invalid(f"Esse apelido já é usado por {name}")
        cfg["agents"][agent_id] = _agent({"nick": nick, "confirm": confirm})
        _save(cfg)
        return cfg


def remove_agent(agent_id: str) -> None:
    with _lock:
        cfg = load()
        if cfg["agents"].pop(agent_id, None) is not None:
            _save(cfg)
