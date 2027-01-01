"""Ponte entre a IA da página Conversa e o AgentsDashboard (servidor MCP, por stdin e stdout).

A própria ferramenta de IA abre este programa. Ele lê agentes, registros, tarefas, finanças e o uso do PC pelo painel, entrega
ao painel os pedidos da pessoa (o painel confere se foi ela que pediu) e leva até a página o pedido de permissão para mudar um arquivo. Só usa a biblioteca padrão do Python.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import urllib.request
from typing import Any, Dict, List

URL = os.environ.get("PAINEL_URL", "http://127.0.0.1:51555")
TOKEN = os.environ.get("PAINEL_TOKEN", "")
QUICK_S = 15
ASK_S = 330   # the dashboard itself gives up at 300
MAX_LINES = 200
STATUS = {"running": "rodando", "stopped": "parado", "crashed": "falhou"}

_write = threading.Lock()


class Problem(Exception):
    """A message for the AI."""


def _panel(path: str, body: Any = None, timeout: float = QUICK_S) -> Any:
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(URL + path, data, {"Content-Type": "application/json", "X-Chat-Token": TOKEN} if data else {})
    # never through a proxy: the dashboard is on this computer
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def agentes(_args: Dict) -> str:
    return _lines([{"nome": a["name"], "situação": STATUS.get(a["status"], a["status"]),
                    "iniciou": a.get("started_at"), "parou": a.get("stopped_at")} for a in _panel("/api/agents")])


def registro(args: Dict) -> str:
    who, agents = str(args.get("agente", "")).strip(), _panel("/api/agents")
    found = [a for a in agents if a["id"] == who] or [a for a in agents if a["name"].casefold() == who.casefold()]
    if not found:
        raise Problem(f"Não existe agente com esse nome. Os que existem: {', '.join(a['name'] for a in agents) or 'nenhum'}.")
    try:
        size = max(1, min(MAX_LINES, int(args.get("linhas", 60))))
    except (TypeError, ValueError):
        size = 60
    lines = _panel(f"/api/agents/{found[0]['id']}/logs")["lines"]
    return "\n".join(lines[-size:]) or "O registro está vazio."


def tarefas(_args: Dict) -> str:
    keep = ("title", "note", "date", "time", "priority", "group")
    return _lines([{k: t[k] for k in keep if t.get(k)} for t in _panel("/api/tasks")["tasks"]])


def computador(_args: Dict) -> str:
    return json.dumps(_panel("/api/chat/computer"), ensure_ascii=False)


def financas(_args: Dict) -> str:
    v = _panel("/api/finance")
    if not v.get("agent_id"):
        raise Problem("O módulo Finanças não está instalado. A pessoa pode instalar na aba Módulos.")
    if not v["ativos"]:
        return "A pessoa não cadastrou nenhum ativo."
    names = {"codigo": "código", "nome": "nome", "preco": "preço", "mudanca": "variação_no_dia", "percentual": "variação_no_dia_%",
             "percentual_30d": "variação_30_dias_%", "quantidade": "cotas", "valor": "valor_total", "provento_cota": "último_provento_por_cota",
             "provento_em": "data_do_último_provento", "provento": "último_provento_total", "provento_12m": "proventos_12_meses_total",
             "desatualizado": "desatualizado", "erro": "erro"}
    total = {names[k]: x for k, x in v["total"].items() if k in names}
    return _lines([{"pregão": v.get("pregao"), "buscado": v.get("atualizado"), "bolsa_aberta": v.get("aberto"), "soma": total, "aviso": v.get("problema")},
                   *({names[k]: a[k] for k in names if a.get(k) not in (None, "", False)} for a in v["ativos"])])


def comando(args: Dict) -> str:
    done = _panel("/api/chat/order", {"text": str(args.get("pedido", ""))[:500]}, ASK_S)
    if not done["ok"]:
        raise Problem(done["text"])
    return done["text"]


def aprovar(args: Dict) -> str:
    try:
        answer = _panel("/api/chat/ask", {"tool": args.get("tool_name", ""), "input": args.get("input") or {}}, ASK_S)
    except (OSError, ValueError):
        answer = {"behavior": "deny", "message": "O painel não respondeu."}
    return json.dumps(answer, ensure_ascii=False)


def _lines(items: List[Dict]) -> str:
    return "\n".join(json.dumps(i, ensure_ascii=False) for i in items) or "Nada por aqui."


def _tool(name: str, about: str, properties: Dict = {}, required: List[str] = []) -> Dict:  # noqa: B006 - never changed
    return {"name": name, "description": about, "inputSchema": {"type": "object", "properties": properties, "required": required}}


DO = {"agentes": agentes, "registro": registro, "tarefas": tarefas, "computador": computador, "financas": financas, "comando": comando, "aprovar": aprovar}
TOOLS = [
    _tool("agentes", "Lista os agentes do painel: nome, situação, quando iniciou e quando parou."),
    _tool("registro", "Últimas linhas do registro (log) de um agente.",
          {"agente": {"type": "string", "description": "Nome do agente"},
           "linhas": {"type": "integer", "description": f"Quantas linhas, até {MAX_LINES}. O padrão é 60"}}, ["agente"]),
    _tool("tarefas", "Lista as tarefas da pessoa, com data, prioridade e grupo (overdue = atrasada, done = feita)."),
    _tool("computador", "Uso do PC agora: processador, memória, discos e placa de vídeo NVIDIA. Só os números; lista vazia = placa não lida."),
    _tool("financas", "Aba Finanças: os ativos da B3 que a pessoa acompanha, com preço em reais, variação, cotas, valor e proventos aproximados "
          "(em valor bruto). São os últimos valores buscados; \"pregão\" é o dia deles."),
    _tool("comando", "Faz algo no painel que a pessoa pediu: iniciar, parar ou reiniciar um agente (com o nome dele), iniciar ou parar todos, "
          "abrir uma aba, criar, mudar, concluir ou adiar uma tarefa, resumo de e-mails. Responde o que aconteceu.",
          {"pedido": {"type": "string", "description": "O pedido em português, como: iniciar Email-agent; criar tarefa pagar a luz amanhã às 15h"}}, ["pedido"]),
    _tool("aprovar", "Uso interno: pede à pessoa permissão para mudar um arquivo.",
          {"tool_name": {"type": "string"}, "input": {"type": "object"}}, ["tool_name", "input"]),
]


def _send(message: Dict) -> None:
    data = (json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False) + "\n").encode("utf-8")
    with _write:
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()


def _call(number: Any, params: Dict) -> None:
    failed = False
    try:
        text = DO[params["name"]](params.get("arguments") or {})
    except Problem as e:
        text, failed = str(e), True
    except KeyError:
        text, failed = "Essa ferramenta não existe.", True
    except (OSError, ValueError):
        text, failed = "O painel não respondeu.", True
    _send({"id": number, "result": {"content": [{"type": "text", "text": text}], "isError": failed}})


def _receive(message: Dict) -> None:
    number, method, params = message.get("id"), message.get("method"), message.get("params") or {}
    if number is None:
        return  # a notice: nothing to answer
    if method == "initialize":
        _send({"id": number, "result": {"protocolVersion": params.get("protocolVersion", "2025-06-18"),
                                        "capabilities": {"tools": {}}, "serverInfo": {"name": "painel", "version": "1.0.0"}}})
    elif method == "tools/list":
        _send({"id": number, "result": {"tools": TOOLS}})
    elif method == "tools/call":
        # on its own thread: a permission waits for a click, and the queries can't wait with it
        threading.Thread(target=_call, args=(number, params), daemon=True).start()
    elif method == "ping":
        _send({"id": number, "result": {}})
    else:
        _send({"id": number, "error": {"code": -32601, "message": "Método desconhecido"}})


def main() -> int:
    for line in sys.stdin.buffer:
        try:
            message = json.loads(line.decode("utf-8"))
        except ValueError:
            continue
        if isinstance(message, dict):
            _receive(message)
    return 0


if __name__ == "__main__":
    sys.exit(main())
