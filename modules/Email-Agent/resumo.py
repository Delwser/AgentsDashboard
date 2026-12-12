"""Resumo sob demanda: os e-mails prioritários, cada um com uma frase da IA local.

Uso: python resumo.py --conta <apelido|todas>

Formato:
    E-mails identificados como prioridade:
    1. [Conta] Remetente — Assunto (nota 92 · estudos)
       Frase da IA dizendo do que se trata e se pede ação.
    Demais e-mails novos: 37 (propaganda 20, notificacao 17).

A lista vem do código (regras de prioridade primeiro, depois a nota da IA, até 10 e-mails);
a IA só escreve a frase de cada um. O resumo só fala de e-mails novos: os já lidos no Gmail
ficam de fora (a visão os põe em "lidos") e os que um resumo anterior já mostrou também.
Cada resumo salvo guarda a lista dos e-mails que mostrou, para o próximo saber o que já foi dito.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from emailcore import store
from emailcore.config import BASE, load_filters, load_settings
from emailcore.llm import Ollama, OllamaUnavailable
from emailcore.prompts import describe_prompt
from emailcore.view import build_view

PRIORITY_MAX = 10
NOTHING_NEW = "Nenhum e-mail novo desde o último resumo — nada para resumir."
NO_PRIORITY = "Nenhum e-mail novo identificado como prioridade."
TITLE = "E-mails identificados como prioridade:"
OLLAMA_DOWN = "A IA local (Ollama) não está respondendo."


def _err(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


class PlainText:
    """Cleans the model's streamed text: drops markdown asterisks and blank lines.

    Works chunk by chunk, so a "**" or a blank line split across two chunks is still caught.
    """

    def __init__(self):
        self.at_line_start = True  # nothing written on the current line yet
        self.pending_newline = False

    def feed(self, chunk: str) -> str:
        out = []
        for ch in chunk.replace("*", ""):
            if ch == "\n":
                if not self.at_line_start:
                    self.pending_newline = True
                    self.at_line_start = True
                continue
            if self.at_line_start and ch in " \t":
                continue  # leading spaces of a line, or of a line that may turn out blank
            if self.pending_newline:
                out.append("\n")
                self.pending_newline = False
            out.append(ch)
            self.at_line_start = False
        return "".join(out)


def news_view(day: dict, conta: str, base: Path) -> tuple[dict, list[dict]]:
    """The view without mail already reported, and every new e-mail a summary of it covers."""
    view = build_view(day, load_filters(base), None if conta == "todas" else conta)
    reported = store.reported_ids(base)
    for key in ("prioridade", "relevantes", "outros"):
        view[key] = [m for m in view.get(key, []) if store.mail_key(m) not in reported]
    covered = view["prioridade"] + view["relevantes"] + view["outros"]
    return view, covered


def _item_line(n: int, m: dict) -> str:
    sender = m.get("de_nome") or m.get("de_email") or "(sem remetente)"
    nota = "sem nota" if m.get("nota") is None else f"nota {m['nota']}"
    tag = m.get("etiqueta") or "sem etiqueta"
    return f"{n}. [{m.get('conta', '')}] {sender} — {m.get('assunto') or '(sem assunto)'} ({nota} · {tag})"


def write_summary(day: dict, conta: str, *, base: Path, now, llm, out, header: bool = False) -> int:
    """Write the priority list, one AI sentence per e-mail, and save it. 0 = ok or nothing new, 3 = AI down."""
    view, covered = news_view(day, conta, base)
    if not covered:
        out.write(NOTHING_NEW + "\n")
        out.flush()
        return 0

    written: list[str] = []

    def emit(text: str) -> None:
        written.append(text)
        out.write(text)
        out.flush()

    if header:
        out.write("\n── Resumo da IA ──\n")
    priority = (view["prioridade"] + view["relevantes"])[:PRIORITY_MAX]
    emit(TITLE + "\n" if priority else NO_PRIORITY + "\n")
    try:
        for n, m in enumerate(priority, 1):
            emit(_item_line(n, m) + "\n   ")
            clean, said = PlainText(), False
            for chunk in llm.summarize(describe_prompt(m)):
                text = clean.feed(chunk).replace("\n", " ")
                if text:
                    emit(text)
                    said = True
            emit("\n" if said else "(sem descrição)\n")
    except OllamaUnavailable:
        out.write("\n")
        out.flush()
        return 3

    shown = {id(m) for m in priority}
    rest = [m for m in covered if id(m) not in shown]
    if rest:
        counts = Counter(m.get("etiqueta") or "sem etiqueta" for m in rest)
        by_label = ", ".join(f"{label} {n}" for label, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))
        emit(f"Demais e-mails novos: {len(rest)} ({by_label}).\n")

    # Re-read right before saving: the agent may have rewritten the file meanwhile.
    fresh = store.load_day(date.fromisoformat(day["data"]), base) or day
    fresh.setdefault("resumos", {})[conta] = {"texto": "".join(written).strip(),
                                              "gerado_em": now().isoformat(timespec="seconds"),
                                              "ids": [store.mail_key(m) for m in covered],
                                              # The dashboard turns each numbered line into a link.
                                              "itens": [{"n": n, "link": m.get("link")}
                                                        for n, m in enumerate(priority, 1)]}
    store.save_day(fresh, base)
    return 0


def run(argv: list[str], *, base: Path = BASE, now=datetime.now, llm=None, out=None) -> int:
    out = out or sys.stdout
    parser = argparse.ArgumentParser(description="Resumo dos e-mails")
    parser.add_argument("--conta", default="todas")
    conta = parser.parse_args(argv).conta

    day = store.latest_day(base)
    if day is None:
        _err("Nenhuma leitura disponível. Clique em Atualizar.")
        return 2
    aliases = [c.get("apelido") for c in day.get("contas", [])]
    if conta != "todas" and conta not in aliases:
        _err(f"Conta desconhecida: {conta}")
        return 2

    if llm is None:
        settings = load_settings(base)
        llm = Ollama(settings["ollama_url"], settings["modelo"])

    code = write_summary(day, conta, base=base, now=now, llm=llm, out=out)
    if code == 3:
        _err(OLLAMA_DOWN)
    return code


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(run(sys.argv[1:]))
