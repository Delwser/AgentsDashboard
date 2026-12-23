from datetime import datetime

import pytest

import voice_reports as vr

NOW = datetime(2026, 12, 22, 16, 0)


def agent(name, status="stopped", code=0, stopped="2026-12-22T14:30:00", started="2026-12-22T14:00:00"):
    return {"id": name, "name": name, "status": status, "pid": 9 if status == "running" else None, "exit_code": code,
            "stopped_at": stopped, "started_at": started}


A = [agent("Email"), agent("Scanner", "crashed", 2), agent("Bounty", "crashed", 1, "2026-12-06T03:33:15"), agent("Bot", "running")]


def test_agents():
    assert vr.overview(A).text == "Você tem 4 agentes. 1 rodando: Bot. 2 com falha: Scanner e Bounty. 1 parado: Email."
    assert vr.overview([]).text == "Nenhum agente cadastrado."
    assert vr.overview(A[:1]).text == "Você tem 1 agente. Nenhum rodando. Nenhuma falha. 1 parado: Email."
    assert vr.running(A, NOW).text == "1 agente rodando: Bot, há 2 horas." and vr.running(A[:3]).text == "Nenhum agente rodando."
    assert vr.stopped(A).text == "1 agente parado: Email."
    assert vr.agents(A) == vr.Tell("Você tem 4 agentes.", ("Email, parado.", "Scanner, com falha.", "Bounty, com falha.", "Bot, rodando."))
    assert vr.failures(A, NOW) == vr.Tell("2 agentes com falha.", (
        "Scanner, hoje às 14 horas e 30 minutos.", "Bounty, dia 6 de dezembro às 3 horas e 33 minutos."))
    assert vr.failures(A[:1], NOW).text == "Nenhum agente com falha."


@pytest.mark.parametrize("lines,said", [
    (["[dashboard] iniciando", "Erro: escopo vazio (scope.txt). Cole o escopo do programa no arquivo (modelo: x).", "[dashboard] fim"],
     "escopo vazio. Cole o escopo do programa no arquivo"),
    (["usage: Raptor.py [-h] target", "Raptor.py: error: the following arguments are required: target"], "falta informar target nos argumentos"),
    (["Traceback (most recent call last):", '  File "x.py", line 3', "ModuleNotFoundError: No module named 'requests'"],
     "falta a biblioteca requests. Dá para instalar na página do agente"),
    (["FileNotFoundError: [Errno 2] No such file or directory: 'C:\\\\a\\\\b.txt'"], "não achou o arquivo b.txt"),
    (["requests.exceptions.ConnectionError: HTTPSConnectionPool(host='x')"], "não conseguiu se conectar"),
    (["ok", "ValueError: valor ruim https://x.com/abc"], "valor ruim"), (["só isso"], "só isso"), ([], None), (["[dashboard] a"], None),
])
def test_reason(lines, said):
    assert vr.reason(lines) == said


def test_why():
    assert vr.why(A[1], ["Erro: sem rede"], NOW).text == "Scanner falhou hoje às 14 horas e 30 minutos. O motivo: sem rede."
    assert vr.why(A[1], [], NOW).text == "Scanner falhou hoje às 14 horas e 30 minutos, com código 2, sem dizer o motivo."
    assert vr.why(A[0], [], NOW).text == "Email não falhou na última vez que rodou."


def task(title, group, priority="none", due="2026-12-22T00:00", **kw):
    return {"id": title, "title": title, "group": group, "priority": priority, "date": "2026-12-22", "time": "", "remind": 0, **kw}


def test_tasks():
    t = [task("Luz", "overdue", date="2026-12-21"), task("Pão", "today"), task("Relatório", "today", "high", time="18:00"), task("Um dia", "nodate", date="")]
    assert vr.tasks_today(t, NOW) == vr.Tell("Você tem 2 tarefas para hoje e 1 atrasada. Comece por Relatório, que tem prioridade alta.", (
        "Atrasada: Luz, ontem.", "Relatório, hoje às 18 horas, prioridade alta.", "Pão, hoje."))
    assert vr.tasks_today(t[3:], NOW).text == "Nenhuma tarefa para hoje."
    assert vr.tasks_all(t, NOW).text == "Você tem 4 tarefas abertas." and len(vr.tasks_all(t, NOW).items) == 4
    assert vr.tasks_all([task("X", "done")], NOW).text == "Nenhuma tarefa aberta."


SUMMARY = """E-mails identificados como prioridade:
1. [Pessoal] Banco — Fatura fechada (nota 92 · contas)
   A fatura vence dia 5. Pede pagamento.
2. [Trabalho] Ana — Reunião — pauta (sem nota · trabalho)
   (sem descrição)
Demais e-mails novos: 37 (propaganda 20, notificacao 17)."""


def mail(sender, subject):
    return {"de_nome": sender, "assunto": subject, "de_email": "x@y.z"}


VIEW = {"prioridade": [mail("Banco", "🔥 Fatura fechada [ref 123] https://x.y/z")], "relevantes": [mail("Ana", "Reunião — pauta"), mail("", "Oi")],
        "outros": [1] * 40, "vazio": False, "resumos": {"todas": {"texto": SUMMARY}}}


def test_emails():
    assert vr.email_priority(VIEW) == vr.Tell("1 e-mail de prioridade.", ("Banco: Fatura fechada.",))
    assert vr.email_priority({**VIEW, "prioridade": []}).text == "Nenhum e-mail de prioridade."
    assert vr.email_summary(VIEW, SUMMARY) == vr.Tell("Resumo dos e-mails novos. 2 merecem atenção.", (
        "Banco: A fatura vence dia 5. Pede pagamento.", "Ana: Reunião — pauta."))
    assert vr.email_summary(VIEW, "Nenhum e-mail novo desde o último resumo — nada para resumir.").text == "Nenhum e-mail novo desde o último resumo."
    down = vr.email_summary(VIEW, "[erro] A IA local (Ollama) não está respondendo.")
    assert down.text == "A IA não respondeu, então vou ler só os assuntos. 1 e-mail de prioridade e 2 relevantes." and len(down.items) == 3
    total = vr.email_total(VIEW, SUMMARY)
    assert total.text == "1 e-mail de prioridade e 2 relevantes."
    assert total.items == ("Banco: A fatura vence dia 5. Pede pagamento.", "Ana: Reunião — pauta.", "x@y.z: Oi.")
    many = {**VIEW, "relevantes": [mail(f"R{i}", "x") for i in range(30)] + VIEW["relevantes"]}  # the summed up ones come first
    assert vr.email_total(many, SUMMARY).items[1] == "Ana: Reunião — pauta." and len(vr.email_total(many, SUMMARY).items) == 11
    assert vr.email_total({**VIEW, "prioridade": [], "relevantes": []}, "").text == "Nenhum e-mail importante."


def test_time():
    assert vr.time_now(datetime(2026, 12, 22, 8, 12)) == "São 8 horas e 12 minutos."
    assert vr.time_now(datetime(2026, 12, 22, 1, 0)) == "É 1 hora." and vr.time_now(datetime(2026, 12, 22, 12, 0)) == "É meio-dia."


def test_long_things_are_cut_at_a_word():
    said = vr.clean("palavra " * 60, 50)
    assert len(said) <= 50 and said.endswith("palavra")
