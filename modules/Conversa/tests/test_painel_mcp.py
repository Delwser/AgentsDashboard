"""The bridge, talked to as Claude Code does (JSON lines), with a small server in place of the dashboard."""
import http.server
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parent.parent / "painel_mcp.py"
AGENTS = [{"id": "a1", "name": "Email-Agent", "status": "running", "started_at": "2026-12-31T10:00:00", "stopped_at": None,
           "folder": "C:\\segredo", "args": "--senha x"},
          {"id": "b2", "name": "Finanças", "status": "crashed", "started_at": None, "stopped_at": None, "folder": "", "args": ""}]


class Panel:
    def __init__(self):
        self.asked, self.release, self.answer = [], threading.Event(), {"behavior": "allow", "updatedInput": {"a": 1}}
        self.finance = {"agent_id": None}
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def _send(self, data, status=200):
                body = json.dumps(data, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):  # noqa: N802
                outer.asked.append(self.path)
                if self.path == "/api/agents":
                    self._send(AGENTS)
                elif self.path.startswith("/api/agents/"):
                    self._send({"lines": [f"linha {i} situação" for i in range(500)], "running": True})
                elif self.path == "/api/chat/computer":
                    self._send({"processador": {"uso_%": 12}, "placas_de_vídeo": []})
                elif self.path == "/api/finance":
                    self._send(outer.finance)
                elif self.path == "/api/tasks":
                    self._send({"tasks": [{"id": "t", "title": "Pagar a luz", "date": "2026-12-31", "group": "today"}]})

            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.asked.append((self.path, self.headers.get("X-Chat-Token"), body))
                outer.release.wait(10)
                self._send(outer.answer)

            def log_message(self, *a):
                pass
        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()


class Bridge:
    def __init__(self, url):
        self.proc = subprocess.Popen([sys.executable, str(BRIDGE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     env={**os.environ, "PAINEL_URL": url, "PAINEL_TOKEN": "segredo"})
        self.n, self.got, self.arrived = 0, {}, threading.Condition()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            m = json.loads(line.decode("utf-8"))
            with self.arrived:
                self.got[m["id"]] = m
                self.arrived.notify_all()

    def send(self, method, **params):
        self.n += 1
        self.proc.stdin.write((json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params},
                                          ensure_ascii=False) + "\n").encode("utf-8"))
        self.proc.stdin.flush()
        return self.n

    def wait(self, n, seconds=8):
        with self.arrived:
            assert self.arrived.wait_for(lambda: n in self.got, seconds), "sem resposta"
        return self.got[n]

    def call(self, name, **args):
        return self.wait(self.send("tools/call", name=name, arguments=args))["result"]

    def text(self, name, **args):
        return self.call(name, **args)["content"][0]["text"]


@pytest.fixture
def panel():
    p = Panel()
    yield p
    p.release.set()
    p.http.shutdown()


@pytest.fixture
def bridge(panel):
    b = Bridge(panel.url)
    yield b
    b.proc.kill()


def test_introduces_itself_and_lists_the_six_tools(bridge):
    hello = bridge.wait(bridge.send("initialize", protocolVersion="2025-06-18"))["result"]
    assert hello["serverInfo"]["name"] == "painel" and hello["protocolVersion"] == "2025-06-18"
    tools = bridge.wait(bridge.send("tools/list"))["result"]["tools"]
    assert [t["name"] for t in tools] == ["agentes", "registro", "tarefas", "computador", "financas", "comando", "aprovar"]


def test_agents_come_without_folder_or_arguments(bridge):
    text = bridge.text("agentes")
    assert "Email-Agent" in text and "Finanças" in text
    assert "segredo" not in text and "--senha" not in text


@pytest.mark.parametrize("who", ["a1", "Email-Agent", "email-agent"])
def test_log_accepts_name_or_id(bridge, panel, who):
    assert "linha 499 situação" in bridge.text("registro", agente=who)
    assert panel.asked[-1] == "/api/agents/a1/logs"


@pytest.mark.parametrize("asked, got", [(None, 60), (5, 5), (9999, 200), (0, 1)])
def test_log_size(bridge, asked, got):
    args = {} if asked is None else {"linhas": asked}
    assert bridge.text("registro", agente="a1", **args).count("linha ") == got


def test_unknown_agent_is_an_error_with_the_names(bridge):
    r = bridge.call("registro", agente="nada")
    assert r["isError"] and "Email-Agent" in r["content"][0]["text"]


def test_tasks(bridge):
    assert "Pagar a luz" in bridge.text("tarefas")


def test_permission_goes_with_the_token_and_brings_the_answer(bridge, panel):
    panel.release.set()
    answer = json.loads(bridge.text("aprovar", tool_name="Edit", input={"file_path": "C:\\ação.py"}, tool_use_id="x"))
    assert answer == panel.answer
    assert panel.asked[-1] == ("/api/chat/ask", "segredo", {"tool": "Edit", "input": {"file_path": "C:\\ação.py"}})


def test_query_answers_while_a_permission_is_waiting(bridge, panel):
    waiting = bridge.send("tools/call", name="aprovar", arguments={"tool_name": "Edit", "input": {}})
    assert "Pagar a luz" in bridge.text("tarefas") and waiting not in bridge.got
    panel.release.set()
    bridge.wait(waiting)


def test_panel_closed_denies(panel):
    b = Bridge("http://127.0.0.1:9")
    try:
        assert json.loads(b.text("aprovar", tool_name="Edit", input={})) == {"behavior": "deny", "message": "O painel não respondeu."}
        assert b.call("agentes")["isError"]
    finally:
        b.proc.kill()


def test_unknown_method_and_garbage_do_not_stop_it(bridge):
    bridge.proc.stdin.write(b"isto nao e json\n[1]\n")
    assert bridge.wait(bridge.send("resources/list"))["error"]["code"] == -32601
    assert bridge.wait(bridge.send("ping"))["result"] == {}


def test_end_of_input_ends_it(bridge):
    bridge.proc.stdin.close()
    end = time.time() + 5
    while bridge.proc.poll() is None and time.time() < end:
        time.sleep(0.05)
    assert bridge.proc.poll() == 0


def test_computer(bridge, panel):
    assert '"uso_%": 12' in bridge.text("computador") and panel.asked == ["/api/chat/computer"]


def test_an_order_carries_the_token_and_says_how_it_went(bridge, panel):
    panel.release.set()
    panel.answer = {"ok": True, "text": "Email-Agent iniciado"}
    assert bridge.text("comando", pedido="iniciar Email-Agent") == "Email-Agent iniciado"
    assert panel.asked[-1] == ("/api/chat/order", "segredo", {"text": "iniciar Email-Agent"})
    panel.answer = {"ok": False, "text": "A pessoa não pediu isso"}
    r = bridge.call("comando", pedido="parar tudo")
    assert r["isError"] and "não pediu" in r["content"][0]["text"]


def test_finance_gives_the_numbers_and_not_the_rest(bridge, panel):
    panel.finance = {"agent_id": "x", "arquivo": "C:\\segredo", "aberto": False, "atualizado": "2026-12-31T23:48:09-03:00", "pregao": "2026-12-30", "problema": None,
                     "ativos": [{"codigo": "MXRF11", "nome": "Maxi Renda", "preco": 8.88, "percentual": -0.45, "percentual_30d": -0.89, "quantidade": 10, "valor": 88.8,
                                 "provento": 0.95, "provento_12m": 11.85, "historico": [8.9, 8.8], "fonte": "B3", "erro": None}],
                     "total": {"valor": 88.8, "provento": 0.95, "sem_preco": 0}}
    text = bridge.text("financas")
    assert panel.asked == ["/api/finance"]
    for piece in ("MXRF11", "8.88", "-0.45", '"cotas": 10', "88.8", "11.85", "2026-12-30"):
        assert piece in text
    assert "segredo" not in text and "historico" not in text


def test_finance_not_installed_or_empty(bridge, panel):
    r = bridge.call("financas")
    assert r["isError"] and "Módulos" in r["content"][0]["text"]
    panel.finance = {"agent_id": "x", "ativos": [], "total": {}, "problema": None}
    assert "nenhum ativo" in bridge.text("financas")
