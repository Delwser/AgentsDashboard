"""Gmail accounts from the screen, and the e-mail agent that comes with the installed program.

The rules (login test, vault, accounts.json) live in the agent's own contas.py. The app password goes to
it through standard input only: never in an argument, a file, a log or an answer.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import uuid
from pathlib import Path
from typing import Dict, List, Tuple

import agent_manager as am
import email_bridge as eb
import paths
import program

# What belongs to the person inside the agent's folder: an update never touches it.
PERSONAL = {"accounts.json", "filtros.json", "perfil.txt", "config.json", "dados"}
TIMEOUT = 90

_lock = threading.Lock()


# ─── Registering the agent ────────────────────────────────────────────────────

def _same(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def register(folder: Path, start_with_panel: bool = True) -> Tuple[str, bool]:
    """Puts the e-mail agent on the list and links it to the E-mails page: (agent id, created?)."""
    where = str(Path(folder).resolve())
    if not (Path(where) / "emailcore" / "view.py").is_file():
        raise am.Invalid(f"Essa pasta não tem o Email-Agent: {where}")
    existing = next((a for a in am.list_agents() if _same(a["folder"], where)), None)
    if existing:
        agent_id, created = existing["id"], False
    else:
        agent_id, created = uuid.uuid4().hex[:8], True
        am.create_agent(agent_id, name="Email-agent", folder=where, script="email_agent.py",
                        start_with_panel=start_with_panel, advanced_args="--resumo", default_start="avancado")
    eb.set_agent(agent_id)
    return agent_id, created


def _own_folder() -> Path:
    return paths.DATA / "email-agent"


def seed(source: Path) -> None:
    """Copies the program's e-mail agent to the data folder (it writes next to itself) and, the first
    time, puts it on the list. It only starts by itself after the first account."""
    if not (source / "emailcore" / "view.py").is_file():
        return
    target = _own_folder()
    for item in source.rglob("*"):
        rel = item.relative_to(source)
        if rel.parts[0] in PERSONAL or "__pycache__" in rel.parts or not item.is_file():
            continue
        dest, new = target / rel, item.read_bytes()
        if dest.is_file() and dest.read_bytes() == new:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".tmp")
        tmp.write_bytes(new)
        os.replace(tmp, dest)
    if not program.settings()["email_seeded"]:
        if not eb.is_configured():
            register(target, start_with_panel=False)
            program.update_settings(email_autostart_pending=True)
        program.update_settings(email_seeded=True)


# ─── Accounts ─────────────────────────────────────────────────────────────────

def supported() -> bool:
    """An older Email-Agent has no contas.py: its accounts are still managed by configurar.py."""
    try:
        return (eb.agent_folder() / "contas.py").is_file()
    except eb.NotConfigured:
        return False


def _ask(folder: Path, request: Dict) -> None:
    try:
        r = subprocess.run([am.find_agent_python(str(folder), fresh=True), "contas.py"], cwd=folder,
                           input=json.dumps(request).encode("ascii"), capture_output=True, timeout=TIMEOUT,
                           creationflags=subprocess.CREATE_NO_WINDOW if am.IS_WINDOWS else 0)
    except subprocess.TimeoutExpired:
        raise am.Invalid("O Gmail demorou demais para responder. Tente de novo.") from None
    try:
        answer = json.loads(r.stdout)
        ok, problem = answer["ok"], answer.get("erro")
    except (ValueError, KeyError, TypeError, AttributeError):
        # Its error output is not repeated anywhere: it could carry what was typed.
        print(f"[emails] contas.py terminou com o código {r.returncode} e sem resposta")
        raise am.Invalid("O agente de e-mail não respondeu. Confira se as bibliotecas dele estão instaladas.") from None
    if ok is not True:
        raise am.Invalid(problem or "Não foi possível salvar a conta.")


def _folder_with_accounts() -> Path:
    if not supported():
        eb.check_configured()
        raise am.Conflict("Este agente de e-mail é de uma versão antiga: use o configurar.py da pasta dele.")
    return eb.agent_folder()


def add_account(apelido: str, email: str, cor: str, senha: str) -> None:
    folder = _folder_with_accounts()
    with _lock:
        _ask(folder, {"acao": "adicionar", "apelido": apelido, "email": email, "cor": cor, "senha": senha})
    if program.settings()["email_autostart_pending"]:
        am.update_agent(eb.get_config()["agent_id"], start_with_panel=True)
        program.update_settings(email_autostart_pending=False)


def remove_account(apelido: str) -> None:
    folder = _folder_with_accounts()
    with _lock:
        _ask(folder, {"acao": "remover", "apelido": apelido})


def _own_accounts() -> List[str]:
    try:
        saved = json.loads((_own_folder() / "accounts.json").read_text("utf-8"))
        return [a["apelido"] for a in saved]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def forget_passwords() -> None:
    """Uninstalling with "apagar os dados": takes the program's own accounts out of the Windows vault.
    An agent in another folder belongs to the browser mode and is left alone."""
    for apelido in _own_accounts():
        try:
            _ask(_own_folder(), {"acao": "remover", "apelido": apelido})
        except (am.Invalid, OSError) as e:
            print(f"[emails] conta não removida: {type(e).__name__}")
