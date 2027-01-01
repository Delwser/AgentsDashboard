"""Ponte entre o painel e o Finance-Agent.

Como nos e-mails, a lógica (lista, fontes, visão) vive no pacote `financecore`, na pasta do agente, e o
painel o importa de lá. Não há o que configurar: vale o agente cadastrado que tiver esse pacote.
"""
from __future__ import annotations

import importlib
import sys
import threading
from pathlib import Path
from types import ModuleType
from typing import Dict, NamedTuple, Optional, Tuple

import agent_manager as am
import modules

_lock = threading.RLock()
_loaded_from: Optional[str] = None  # folder financecore was imported from


class NotConfigured(Exception):
    pass


class Unavailable(Exception):
    """The sources did not answer."""


class _Core(NamedTuple):
    config: ModuleType
    refresh: ModuleType
    sources: ModuleType
    view: ModuleType


def _find() -> Optional[Tuple[str, str]]:
    """(id, folder) of the finance agent, or None."""
    return modules.agent_with(modules.CATALOG["financas"].marker)


def _reset_import_state() -> None:
    global _loaded_from
    with _lock:
        for name in [n for n in sys.modules if n == "financecore" or n.startswith("financecore.")]:
            del sys.modules[name]
        if _loaded_from and _loaded_from in sys.path:
            sys.path.remove(_loaded_from)
        _loaded_from = None


modules.changed.append(_reset_import_state)


def _core(folder: str) -> _Core:
    global _loaded_from
    with _lock:
        if _loaded_from != folder:
            _reset_import_state()
            sys.path.insert(0, folder)
            _loaded_from = folder
            importlib.invalidate_caches()
        return _Core(*(importlib.import_module(f"financecore.{m}") for m in _Core._fields))


def _open() -> Tuple[str, _Core, Path]:
    found = _find()
    if not found:
        raise NotConfigured()
    agent_id, folder = found
    return agent_id, _core(folder), Path(folder)


def get_view() -> Dict:
    try:
        agent_id, core, folder = _open()
    except NotConfigured:
        return {"agent_id": None}
    # an installed module 1.0 has no quantities: the page asks to update it
    return {"agent_id": agent_id, "cotas": hasattr(core.config, "set_quantity"), **core.view.build(folder)}


def add(code: str) -> Dict:
    _, core, folder = _open()
    try:
        core.refresh.include(code, folder)
    except core.config.ConfigError as e:
        raise am.Invalid(str(e)) from None
    except core.sources.Offline as e:
        raise Unavailable(str(e)) from None
    return get_view()


def set_quantity(code: str, amount: int) -> Dict:
    _, core, folder = _open()
    if not hasattr(core.config, "set_quantity"):
        raise am.Conflict("Atualize o módulo Finanças, na aba Módulos, para informar as cotas.")
    try:
        if not core.config.set_quantity(code, amount, folder):
            raise am.NotFound(f"{code} não está na lista.")
    except core.config.ConfigError as e:
        raise am.Invalid(str(e)) from None
    return get_view()


def remove(code: str) -> Dict:
    _, core, folder = _open()
    try:
        if not core.config.remove(code, folder):
            raise am.NotFound(f"{code} não está na lista.")
    except core.config.ConfigError as e:
        raise am.Invalid(str(e)) from None
    return get_view()


def refresh() -> Dict:
    _, core, folder = _open()
    try:
        core.refresh.refresh(folder)
    except core.config.ConfigError as e:
        raise am.Invalid(str(e)) from None
    return get_view()
