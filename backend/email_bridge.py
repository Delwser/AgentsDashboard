"""Ponte entre o painel e o Email-Agent.

Toda a lógica de e-mail (filtros, montagem da lista, formato dos arquivos) vive no
pacote `emailcore` dentro da pasta do agente. O painel importa esse pacote de lá, para
existir uma única implementação, e só dispara o agente pelo agent_manager.
"""
from __future__ import annotations

import importlib
import json
import os
import secrets
import subprocess
import sys
import threading
from pathlib import Path
from typing import Iterator

import agent_manager as am
import paths

CONFIG_FILE = paths.DATA / "email.json"
MAX_PROFILE = 4000

_lock = threading.RLock()
_loaded_from: str | None = None   # folder emailcore was imported from


class NotConfigured(Exception):
    pass


# ─── Configuration ────────────────────────────────────────────────────────────

def get_config() -> dict:
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    return {"agent_id": data.get("agent_id") if isinstance(data, dict) else None}


def _has_core(folder: str) -> bool:
    return os.path.isfile(os.path.join(folder, "emailcore", "view.py"))


def set_agent(agent_id: str) -> dict:
    agent = am.get_agent(agent_id)  # NotFound → 404
    if not _has_core(agent["folder"]):
        raise am.Invalid("Essa pasta não tem o Email-Agent (falta emailcore/view.py).")
    tmp = CONFIG_FILE.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"agent_id": agent_id}, f)
    os.replace(tmp, CONFIG_FILE)
    return get_config()


def _agent() -> dict:
    agent_id = get_config()["agent_id"]
    if not agent_id:
        raise NotConfigured()
    try:
        return am.get_agent(agent_id)
    except am.NotFound:
        raise NotConfigured() from None


def _folder() -> Path:
    return Path(_agent()["folder"])


def agent_folder() -> Path:
    return _folder()


def is_configured() -> bool:
    try:
        return bool(_agent())
    except NotConfigured:
        return False


def check_configured() -> None:
    _agent()


# ─── Importing emailcore from the agent's folder ─────────────────────────────

def _reset_import_state() -> None:
    global _loaded_from
    with _lock:
        for name in [n for n in sys.modules if n == "emailcore" or n.startswith("emailcore.")]:
            del sys.modules[name]
        if _loaded_from and _loaded_from in sys.path:
            sys.path.remove(_loaded_from)
        _loaded_from = None


def core():
    """Return a namespace with emailcore's config, store and view modules."""
    global _loaded_from
    folder = str(_folder())
    with _lock:
        if _loaded_from != folder:
            _reset_import_state()
            sys.path.insert(0, folder)
            _loaded_from = folder
            importlib.invalidate_caches()
        config = importlib.import_module("emailcore.config")
        store = importlib.import_module("emailcore.store")
        view = importlib.import_module("emailcore.view")
    return _Core(config, store, view)


class _Core:
    def __init__(self, config, store, view):
        self.config, self.store, self.view = config, store, view


# ─── Reading ──────────────────────────────────────────────────────────────────

def get_accounts() -> list[dict]:
    c, folder = core(), _folder()
    return [{"apelido": a.apelido, "email": a.email, "cor": a.cor} for a in c.config.load_accounts(folder)]


def get_view(conta: str | None = None) -> dict:
    c, folder = core(), _folder()
    result = c.view.build_view(c.store.latest_day(folder), c.config.load_filters(folder), conta or None)
    result["contas_cadastradas"] = get_accounts()
    return result


def is_unknown_format(exc: Exception) -> bool:
    mod = sys.modules.get("emailcore.view")
    return bool(mod) and isinstance(exc, getattr(mod, "UnknownFormat", ()))


# ─── Filters and profile ─────────────────────────────────────────────────────

def get_filters() -> dict:
    c = core()
    return c.config.load_filters(_folder())


def add_rule(tipo: str, alvo: str, valor: str, conta: str | None) -> dict:
    valor = (valor or "").strip()
    if not valor:
        raise am.Invalid("Informe o remetente ou a palavra.")
    c, folder = core(), _folder()
    with _lock:
        data = c.config.load_filters(folder)
        rule = {"id": secrets.token_hex(3), "tipo": tipo, "alvo": alvo, "valor": valor, "conta": conta or None}
        data["regras"].append(rule)
        c.config.save_filters(data, folder)
    return rule


def delete_rule(rule_id: str) -> None:
    c, folder = core(), _folder()
    with _lock:
        data = c.config.load_filters(folder)
        rest = [r for r in data["regras"] if r.get("id") != rule_id]
        if len(rest) == len(data["regras"]):
            raise am.NotFound("Regra não encontrada")
        data["regras"] = rest
        c.config.save_filters(data, folder)


def set_limit(limite: int) -> dict:
    c, folder = core(), _folder()
    with _lock:
        data = c.config.load_filters(folder)
        data["limite"] = int(limite)
        c.config.save_filters(data, folder)
    return data


def get_profile() -> str:
    return core().config.load_profile(_folder())


def save_profile(texto: str) -> None:
    core().config.save_profile(texto[:MAX_PROFILE], _folder())


# ─── Running the agent ───────────────────────────────────────────────────────

def refresh() -> dict:
    return am.start_agent(_agent()["id"], extra_args="--forcar")


def rescore(modo: str) -> dict:
    return am.start_agent(_agent()["id"], extra_args=f"--reavaliar {modo}")


def summary_stream(conta: str) -> Iterator[bytes]:
    """Run the agent's resumo.py and pass its output through as it is produced."""
    agent = _agent()
    folder = agent["folder"]
    python = am.find_agent_python(folder, fresh=True)
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    proc = subprocess.Popen(
        [python, "resumo.py", "--conta", conta],
        cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, env=env,
        creationflags=subprocess.CREATE_NO_WINDOW if am.IS_WINDOWS else 0,
    )
    stderr_parts: list[bytes] = []
    reader = threading.Thread(target=lambda: stderr_parts.append(proc.stderr.read()), daemon=True)
    reader.start()
    try:
        while True:
            chunk = proc.stdout.read1(1024) if hasattr(proc.stdout, "read1") else proc.stdout.read(1024)
            if not chunk:
                break
            yield chunk
        code = proc.wait()
        reader.join(timeout=5)
        if code != 0:
            err = b"".join(stderr_parts).decode("utf-8", errors="replace").strip()
            yield f"\n[erro] {err or f'resumo.py terminou com código {code}'}".encode("utf-8")
    finally:
        if proc.poll() is None:  # client went away mid-stream
            proc.kill()
