"""Claude Code, with the person's own plan."""
from __future__ import annotations

import contextlib
import json
import os
import secrets
import shutil
import subprocess
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

import chat_provider
import chat_rules
import paths

MODEL = "sonnet"
SERVER = "mcp__painel__"
ASK_MS = "600000"    # how long Claude Code waits for the bridge; a permission waits for a person
CMD_UNSAFE = set('&|<>^%"!')
QUERIES = ("agentes", "registro", "tarefas", "computador", "financas", "comando")


def find() -> Optional[str]:
    home, local, roaming = (os.environ.get(k, "") for k in ("USERPROFILE", "LOCALAPPDATA", "APPDATA"))
    places = (Path(home, ".local/bin/claude.exe"), Path(local, "Microsoft/WinGet/Links/claude.exe"), Path(roaming, "npm/claude.cmd"))
    return shutil.which("claude") or next((str(p) for p in places if p.is_file()), None)


def settings() -> Dict:
    return {"permissions": {"deny": [*(f"Read(//**/{f})" for f in chat_rules.SECRET_FILES),
                                     *(f"Read(//**/{f}/**)" for f in chat_rules.SECRET_FOLDERS)]}}


def argv(exe: str, level: str, folders: Sequence[str], mcp_file: str, settings_file: str, prompt_file: str,
         session: Optional[str]) -> List[str]:
    files = level == "pastas"
    out = [exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
           "--restricted", "--strict-mcp-config", "--mcp-config", mcp_file, "--settings", settings_file,
           "--append-system-prompt-file", prompt_file, "--permission-prompt-tool", f"{SERVER}aprovar",
           "--allowedTools", ",".join(SERVER + q for q in QUERIES), "--model", MODEL,
           "--tools", "Read,Edit,Write,Glob,Grep" if files else ""]
    for folder in folders if files else ():
        out += ["--add-dir", folder]
    return out + (["--resume", session] if session else [])


class _Session(chat_provider.Running):
    def __init__(self, exe: str, cfg: Dict, session: Optional[str], on_event: Callable, on_exit: Callable):
        self.token, self._event = secrets.token_urlsafe(32), on_event
        folder = chat_provider.FOLDER
        self._mcp = folder / f"mcp-{secrets.token_hex(4)}.json"
        rules, prompt = folder / "regras.json", folder / "instrucoes.txt"
        rules.write_text(json.dumps(settings()), "utf-8")
        prompt.write_text(chat_rules.PROMPT, "utf-8")
        self._mcp.write_text(json.dumps({"mcpServers": {"painel": {
            "command": paths.PYTHON, "args": [cfg["bridge"]],
            "env": {"PAINEL_URL": cfg["url"], "PAINEL_TOKEN": self.token, "PYTHONDONTWRITEBYTECODE": "1"}}}}), "utf-8")
        env = {**chat_provider.clean_env(os.environ), "MCP_TOOL_TIMEOUT": ASK_MS}
        try:
            super().__init__(argv(exe, cfg["level"], cfg["folders"], str(self._mcp), str(rules), str(prompt), session), env, on_exit)
        except OSError:
            self.closed()
            raise

    def send(self, text: str) -> None:
        self._out = False
        self.write({"type": "user", "message": {"role": "user", "content": text}})

    def receive(self, m: Dict) -> None:
        kind = m.get("type")
        if kind == "system" and m.get("subtype") == "init":
            self._event({"kind": "session", "id": m["session_id"]})
        elif kind == "stream_event":
            e = m["event"]
            if e.get("type") == "message_start":
                self._event({"kind": "start"})
            elif (e.get("delta") or {}).get("type") == "text_delta":
                self._event({"kind": "delta", "text": e["delta"]["text"]})
        elif kind == "assistant" and m.get("error") == "authentication_failed":
            self._out = True
        elif kind == "result":
            if self._out:
                self._event({"kind": "login"})
            else:
                self._event({"kind": "failed" if m.get("is_error") else "done", "text": str(m.get("result") or "")})

    def closed(self) -> None:
        with contextlib.suppress(OSError):  # held by something: the next one to open deletes it
            self._mcp.unlink()


class Claude(chat_provider.Provider):
    id, name, levels = "claude", "Claude Code", ("consultar", "pastas")
    site, note = "https://code.claude.com/docs", "Usa a sua conta do Claude."

    def find(self) -> Optional[str]:
        return find()

    def login_state(self, exe: str) -> str:
        r = subprocess.run([exe, "auth", "status"], capture_output=True, timeout=10, env=chat_provider.clean_env(os.environ),
                           stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        try:
            return "ok" if json.loads(r.stdout)["loggedIn"] is True else "out"
        except (ValueError, KeyError, TypeError):
            return "out"

    def login_argv(self, exe: str) -> List[str]:
        return [exe, "auth", "login", "--claudeai"]

    def open(self, exe: str, cfg: Dict, session: Optional[str], on_event: Callable, on_ask: Callable,
             on_exit: Callable) -> chat_provider.Running:
        if exe.lower().endswith((".cmd", ".bat")) and any(CMD_UNSAFE & set(f) for f in cfg["folders"]):
            # npm's shortcut goes through the command prompt, which would read these as orders
            raise chat_provider.Problem("O Claude Code instalado pelo npm não aceita pasta com & | < > ^ % ou ! no nome. "
                                        "Escolha outra pasta ou use o instalador oficial.")
        return _Session(exe, cfg, session, on_event, on_exit)
