"""The new commands from the sentence to the answer, with real tasks, real tiny agents and a fake mailbox."""
import threading
from datetime import date, datetime, timedelta

import pytest
from conftest import wait_for
from test_voice import agents, api, c, never_started, rig, running  # noqa: F401 - fixtures

import agent_manager as am
import email_bridge as eb
import main
import tasks as tk
import voice_actions as va
import voice_config as vc
import voice_routines as vr


def reply(rig, text, n=1):
    """What it answers to `text` (the last of n new sentences)."""
    before = len(rig.said())
    rig.hear(text)
    assert wait_for(lambda: len(rig.said()) == before + n and not rig.svc.snapshot()["state"] == "thinking"), rig.said()[before:]
    return rig.said()[-1]


# ── agents ──

def test_reports(rig, agents):
    rig.on()
    assert reply(rig, "Overview de agentes") == "Você tem 3 agentes. Nenhum rodando. Nenhuma falha. 3 parados: Email-agent, Raptor Scanner e Raptor Bounty."
    assert reply(rig, "Escanear falhas") == "Nenhum agente com falha."
    assert reply(rig, "listar agentes") == "Você tem 3 agentes. Email-agent, parado. Raptor Scanner, parado. Raptor Bounty, parado."


def test_why_reads_the_log(rig, agents, tmp_path):
    (tmp_path / "s" / "run.py").write_text("raise SystemExit('Erro: escopo vazio')", encoding="utf-8")
    rig.on()
    reply(rig, "Iniciar o Raptor Scanner")
    assert "O motivo: escopo vazio." in reply(rig, "Por que o scanner falhou?") and "Raptor Scanner falhou hoje" in rig.said()[-1]
    assert "escopo vazio" in reply(rig, "por que falhou?")


def test_start_all_asks_once_and_tells_who_failed(rig, agents):
    rig.on()
    assert reply(rig, "Iniciar todos os agentes") == "Iniciar 3 agentes: Email-agent, Raptor Scanner e Raptor Bounty. Confirma?"
    assert never_started("e")
    assert reply(rig, "Sim") == "Iniciei Email-agent e Raptor Bounty. Raptor Scanner não iniciou."
    assert running("e")


def test_start_all_needs_a_clear_yes(rig, agents):
    rig.on()
    reply(rig, "Iniciar tudo")
    assert reply(rig, "pode ser que sim, não sei bem") == "Não entendi" and never_started("e")
    reply(rig, "Iniciar tudo")
    assert reply(rig, "Não") == "Cancelado" and never_started("e")


def test_start_all_advanced_says_who_stays_out(rig, agents):
    rig.on()
    assert reply(rig, "Iniciar todos os agentes avançados") == "Nenhum agente parado tem modo avançado configurado."
    am.update_agent("e", advanced_args="--x")
    assert reply(rig, "Iniciar todos os agentes avançados") == (
        "Iniciar no modo avançado: Email-agent. Raptor Scanner e Raptor Bounty não têm esse modo. Confirma?")
    assert reply(rig, "sim") == "Iniciei Email-agent." and am.get_agent("e")["last_mode"] == "avancado"


def test_stop_and_restart(rig, agents):
    rig.on()
    assert reply(rig, "parar o email") == "Email-agent já está parado"
    am.start_agent("e")
    assert reply(rig, "parar o email") == "Parei Email-agent" and not running("e")
    assert reply(rig, "reiniciar o email") == "Reiniciei Email-agent" and running("e")
    assert reply(rig, "parar tudo") == "Parar 1 agente: Email-agent. Confirma?"
    assert reply(rig, "confirmo") == "Parei Email-agent." and not running("e")
    assert reply(rig, "parar tudo") == "Nenhum agente rodando."


def test_stop_an_agent_that_asks_for_confirmation(rig, agents):
    rig.on()
    vc.set_agent("e", "", True, {})
    am.start_agent("e")
    assert reply(rig, "parar o email-agent") == "Parar Email-agent, confirma?" and running("e")
    assert reply(rig, "sim") == "Parei Email-agent"


def test_stop_which_one(rig, agents, tmp_path):
    rig.on()
    assert reply(rig, "parar o raptor") == "Qual deles: Raptor Scanner ou Raptor Bounty?"
    assert reply(rig, "o bounty") == "Raptor Bounty já está parado"


def test_almost_a_command_asks_first(rig, agents):
    rig.on()
    assert reply(rig, "lustrar agentes") == "Você quis dizer: listar agentes?"
    assert reply(rig, "isso").startswith("Você tem 3 agentes.")


def test_long_lists_come_in_parts(rig, agents):
    for i in range(6):
        agents(f"x{i}", f"Robô {'abcdef'[i]}")
    rig.on()
    said = reply(rig, "listar agentes")
    assert said.count("parado") == 3 and said.endswith("Quer ouvir mais 6?")
    said = reply(rig, "quero")
    assert said.count("parado") == 6 and "Quer ouvir" not in said  # one left over is said right away
    reply(rig, "listar agentes")
    assert reply(rig, "não") == "Certo."


def test_repeat_help_time(rig, agents):
    rig.on()
    assert reply(rig, "repete") == "Ainda não falei nada."
    said = reply(rig, "que horas são")
    assert said.split()[0] in ("São", "É") and reply(rig, "repete") == said
    assert "página Voz" in reply(rig, "o que você sabe fazer?")


def test_change_of_tab(rig, agents):
    went = []
    rig.svc.actions.navigate = went.append
    rig.on()
    assert reply(rig, "Mudar para escritório") == "Escritório" and went == ["#/escritorio"]


# ── tasks ──

def titles():
    return [t["title"] for t in tk.list_view()["tasks"] if t["group"] != "done"]


def test_task_from_beginning_to_end(rig, agents):
    changed = []
    rig.svc.actions.tasks_changed = lambda: changed.append(1)
    rig.on()
    assert reply(rig, "Criar tarefa pagar a luz amanhã às 15h, prioridade alta") == (
        "Tarefa criada: Pagar a luz, amanhã às 15 horas, prioridade alta.")
    assert reply(rig, "Mudar a prioridade da tarefa pagar a luz para baixa").endswith("prioridade baixa.")
    assert reply(rig, "ajustar o horário de pagar a luz para as 10h") == "Pronto: Pagar a luz, amanhã às 10 horas, prioridade baixa."
    assert reply(rig, "adiar pagar a luz uma hora") == "Adiada: Pagar a luz, amanhã às 11 horas."
    assert reply(rig, "concluir pagar a luz") == "Concluída: Pagar a luz." and titles() == [] and len(changed) == 5


def test_snoozing_counts_from_the_task_when_it_is_still_ahead(rig, agents):
    today = date.today()
    day = lambda n: (today + timedelta(days=n)).isoformat()  # noqa: E731
    late = tk.create("Regar as plantas", date=day(-1), time="10:00")
    ahead, whole = tk.create("Pagar a luz", date=day(2), time="23:30"), tk.create("Ir ao banco", date=day(3))
    rep = tk.create("Tomar o remédio", date=day(1), time="08:00", repeat={"kind": "daily", "days": []})
    now = lambda t: tk._get(tk._load(), t["id"])  # noqa: E731
    rig.on()
    reply(rig, "adiar regar as plantas uma hora")
    assert now(late)["due_override"] > datetime.now().isoformat()
    reply(rig, "adiar pagar a luz uma hora")
    assert (now(ahead)["date"], now(ahead)["time"]) == (day(3), "00:30")
    reply(rig, "adiar ir ao banco para amanhã")
    assert now(whole)["date"] == day(4)
    assert reply(rig, "adiar ir ao banco uma hora") == "Ir ao banco não tem horário. Diga para que dia ou que horas mudar."
    assert reply(rig, "adiar tomar o remédio uma hora") == "Tomar o remédio se repete e ainda não chegou a hora. Só dá para adiar depois."
    assert now(rep)["due_override"] == ""


def test_task_asks_what_is_missing(rig, agents):
    rig.on()
    assert reply(rig, "criar tarefa") == "Qual é a tarefa?"
    assert reply(rig, "não esquecer o bolo") == "Tarefa criada: Não esquecer o bolo."
    assert reply(rig, "ajustar tarefa não esquecer o bolo") == "O que eu mudo em Não esquecer o bolo: data, horário, prioridade ou lembrete?"
    assert reply(rig, "prioridade") == "Qual prioridade: alta, média ou baixa?"
    assert reply(rig, "alta") == "Pronto: Não esquecer o bolo, prioridade alta."
    assert reply(rig, "ajustar o horário da tarefa não esquecer o bolo") == "Para que horas?"
    assert "23 horas" in reply(rig, "às 23h") and tk.list_view()["tasks"][0]["date"]
    assert reply(rig, "criar tarefa") and reply(rig, "cancela") == "Cancelado" and len(titles()) == 1


def test_task_not_found_or_many(rig, agents):
    rig.on()
    assert reply(rig, "concluir tarefa lavar o carro") == "Não encontrei essa tarefa."
    tk.create("Pagar a luz")
    tk.create("Pagar o aluguel")
    assert reply(rig, "concluir tarefa pagar") == "Qual delas: Pagar a luz ou Pagar o aluguel?"
    assert reply(rig, "o aluguel") == "Concluída: Pagar o aluguel." and titles() == ["Pagar a luz"]
    assert reply(rig, "adiar pagar a luz uma hora") == "Só dá para adiar tarefas com data."


# ── e-mails ──

VIEW = {"vazio": False, "fim": "2020-01-01T00:00:00", "prioridade": [{"de_nome": "Banco", "assunto": "Fatura"}],
        "relevantes": [{"de_nome": "Ana", "assunto": "Oi"}], "outros": [], "resumos": {}, "contas_cadastradas": [{}]}
SUMMARY = "1. [P] Banco — Fatura (nota 9 · x)\n   Vence dia 5.\n"


@pytest.fixture
def mailbox(monkeypatch, agents):
    """Reads when `gate` opens."""
    class Box:
        gate, reads, view, summary, error = threading.Event(), 0, dict(VIEW), SUMMARY, None
    box = Box()
    box.gate = threading.Event()

    def read():
        box.reads += 1
        box.gate.wait(10)
        if box.error:
            raise box.error
    monkeypatch.setattr(va, "read_mail", read)
    monkeypatch.setattr(eb, "check_configured", lambda: None)
    monkeypatch.setattr(eb, "get_accounts", lambda: [{}])
    monkeypatch.setattr(eb, "get_view", lambda conta=None: box.view)
    monkeypatch.setattr(eb, "summary_stream", lambda conta: iter([box.summary.encode()]))
    yield box
    box.gate.set()


def idle(rig):
    rig.worker.on_event({"ev": "state", "state": "idle"})


def told(rig, text):
    """Said in the end, once each sentence before it is spoken."""
    return wait_for(lambda: idle(rig) or rig.said()[-1:] == [text])


def test_email_answers_now_and_again_when_it_is_read(rig, mailbox):
    rig.on()
    assert reply(rig, "resumo de e-mail") == "Lendo seus e-mails, já te aviso."
    assert reply(rig, "e-mails de prioridade") == "Ainda estou lendo seus e-mails, já te aviso." and mailbox.reads == 1
    mailbox.gate.set()
    assert told(rig, "1 e-mail de prioridade. Banco: Fatura.")


def test_email_total(rig, mailbox):
    mailbox.gate.set()
    rig.on()
    rig.hear("e-mail total")
    assert told(rig, "1 e-mail de prioridade e 1 relevante. Banco: Vence dia 5. Ana: Oi.")


def test_recent_mail_is_not_read_again(rig, mailbox):
    mailbox.view["fim"] = datetime.now().isoformat()
    rig.on()
    rig.hear("e-mails de prioridade")
    assert wait_for(lambda: rig.said() == ["1 e-mail de prioridade. Banco: Fatura."]) and mailbox.reads == 0


def test_email_news_waits_for_the_conversation_to_end(rig, mailbox):
    rig.on()
    reply(rig, "e-mails de prioridade")
    rig.hear("criar tarefa")
    assert wait_for(lambda: rig.said()[-1] == "Qual é a tarefa?")
    mailbox.gate.set()
    assert not wait_for(lambda: "Banco" in rig.said()[-1], 0.5)
    assert reply(rig, "comprar pão") == "Tarefa criada: Comprar pão."
    idle(rig)
    assert wait_for(lambda: "Banco" in rig.said()[-1])


def test_email_that_fails(rig, mailbox, monkeypatch):
    mailbox.error = va.Problem("A leitura dos e-mails falhou. O motivo: sem rede.")
    mailbox.gate.set()
    rig.on()
    rig.hear("resumo de e-mail")
    assert told(rig, "A leitura dos e-mails falhou. O motivo: sem rede.")
    monkeypatch.setattr(eb, "check_configured", lambda: (_ for _ in ()).throw(eb.NotConfigured()))
    assert reply(rig, "resumo de e-mail") == "Escolha o agente de e-mail na aba E-mails."
    monkeypatch.setattr(eb, "check_configured", lambda: None)
    monkeypatch.setattr(eb, "get_accounts", lambda: [])
    assert reply(rig, "resumo de e-mail") == "Nenhuma conta de e-mail cadastrada. Cadastre na aba E-mails."


def test_reading_waits_for_the_agent(monkeypatch, agents, tmp_path):
    (tmp_path / "e" / "run.py").write_text("import time; time.sleep(.4); raise SystemExit('Erro: senha errada')", encoding="utf-8")
    monkeypatch.setattr(eb, "refresh", lambda: am.start_agent("e"))
    monkeypatch.setattr(eb, "get_config", lambda: {"agent_id": "e"})
    with pytest.raises(va.Problem, match="senha errada"):
        va.read_mail()


# ── routines ──

def routine(*steps, **kw):
    return {"id": "r", "phrases": ["bom dia"], "steps": [{"do": s, "arg": a} for s, a in steps], "at": "", "days": [], **kw}


def test_good_morning_comes_ready(rig, mailbox):
    rig.on()
    tk.create("Pagar a luz", date=datetime.now().date().isoformat())
    said = reply(rig, "Bom dia")
    assert said.startswith("Bom dia! ") and "Você tem 3 agentes." in said and "Você tem 1 tarefa para hoje." in said
    assert said.endswith("Lendo seus e-mails, já te aviso.")
    mailbox.gate.set()
    assert wait_for(lambda: idle(rig) or "Banco" in rig.said()[-1])


def test_own_routine(rig, agents):
    went = []
    rig.svc.actions.navigate = went.append
    rig.on()
    rig.svc.set_routines([routine(("say", "Vamos lá."), ("goto", "#/tarefas"), ("start", "e"), phrases=["modo trabalho"])])
    assert reply(rig, "modo trabalho") == "Vamos lá. Tarefas. Executando Email-agent." and went == ["#/tarefas"]


def test_routine_that_starts_things_asks_when_spoken(rig, agents):
    vc.set_agent("b", "", True, {})
    rig.on()
    rig.svc.set_routines([routine(("start", "b"))])
    assert reply(rig, "bom dia") == "Essa rotina inicia ou para agentes. Confirma?" and never_started("b")
    assert reply(rig, "sim") == "Bom dia! Raptor Bounty já terminou."


def test_scheduled_routine_runs_once_without_asking(rig, agents):
    rig.on()
    rig.svc.set_routines([routine(("stop_all", ""), ("say", "Fim."), at="08:00", days=[1])])
    at = datetime(2030, 1, 1, 8, 20)  # a Tuesday
    rig.svc.tick(at)
    assert wait_for(lambda: rig.said() == ["Bom dia! Nenhum agente rodando. Fim."])
    rig.svc.tick(at)
    rig.svc.tick(datetime(2030, 1, 2, 8, 0))  # Wednesday: not its day
    rig.svc.tick(datetime(2030, 1, 8, 9, 1))  # too late
    assert not wait_for(lambda: len(rig.said()) > 1, 0.4)


@pytest.mark.parametrize("change,problem", [
    ({"phrases": []}, "frase"), ({"phrases": ["listar agentes"]}, "já é um comando"), ({"phrases": ["iniciar o email"]}, "já é um comando"),
    ({"phrases": ["!!"]}, "frase"), ({"steps": []}, "passo"), ({"steps": [{"do": "xyz", "arg": ""}]}, "Passo"),
    ({"steps": [{"do": "say", "arg": " "}]}, "texto"), ({"steps": [{"do": "goto", "arg": "#/x"}]}, "aba"),
    ({"at": "25:00", "days": [1]}, "Horário"), ({"at": "08:00", "days": []}, "dia"), ({"days": [9]}, "Dia"),
])
def test_bad_routines_are_explained(rig, agents, change, problem):
    with pytest.raises(vc.Invalid, match=problem):
        rig.svc.set_routines([{**routine(("time", "")), **change}])


def test_two_routines_with_the_same_phrase(rig, agents):
    with pytest.raises(vc.Invalid, match="duas rotinas"):
        rig.svc.set_routines([routine(("time", "")), routine(("time", ""), id="r2", phrases=["Bom dia!"])])


def test_a_time_that_already_passed_waits_for_tomorrow():
    before, now = [], datetime(2026, 12, 22, 8, 30)
    r = routine(("time", ""), at="08:00", days=[0, 1, 2])
    assert vr.passed(before, [r], now) == ["r"] and vr.passed([r], [r], now) == []
    assert vr.passed(before, [{**r, "at": "09:00"}], now) == []


# ── speaking on its own ──

def test_tells_when_an_agent_fails(rig, agents, monkeypatch):
    monkeypatch.setattr(am, "_now", lambda: datetime.now().isoformat())  # twice in the same second
    rig.on()
    noon = datetime.now().replace(hour=12)
    am.start_agent("s")
    assert wait_for(lambda: am.get_agent("s")["status"] == "crashed")
    rig.svc.tick(noon)  # the first look only takes note
    assert rig.said() == []
    am.start_agent("s")
    assert wait_for(lambda: am.get_agent("s")["status"] == "crashed")
    am.start_agent("b")  # ends well
    rig.svc.tick(noon)
    assert wait_for(lambda: rig.said() == ["Atenção: Raptor Scanner falhou."])
    rig.svc.tick(noon)
    assert len(rig.said()) == 1


@pytest.mark.parametrize("alerts,hour", [({"failures": False}, 12), ({}, 23), ({}, 3)])
def test_quiet_when_asked(rig, agents, alerts, hour):
    vc.update(alerts={**vc.DEFAULTS["alerts"], **alerts})
    rig.on()
    now = datetime.now().replace(hour=hour)
    rig.svc.tick(now)
    am.start_agent("s")
    assert wait_for(lambda: am.get_agent("s")["status"] == "crashed")
    rig.svc.tick(now)
    rig.svc.reminder([{"title": "Luz", "date": "", "priority": "none", "remind": 0}], now) if hour != 12 else None
    assert rig.said() == []


def test_failure_it_already_told_is_not_told_again(rig, agents):
    rig.on()
    noon = datetime.now().replace(hour=12)
    rig.svc.tick(noon)
    assert reply(rig, "iniciar o raptor scanner") == "Não consegui iniciar Raptor Scanner"
    rig.svc.tick(noon)
    assert len(rig.said()) == 1


def test_reminder_is_spoken(rig, agents):
    rig.on()
    now = datetime(2026, 12, 22, 14, 0)
    t = {"title": "Pagar a luz", "date": "2026-12-22", "time": "15:00", "priority": "high", "remind": 60}
    rig.svc.reminder([t], now)
    assert rig.said() == ["Lembrete: Pagar a luz, hoje às 15 horas."]
    rig.svc.reminder([t] * 5, now)
    assert rig.said()[-1] == "Você tem 5 lembretes de tarefas."


# ── API ──

def test_api(api, agents):  # noqa: F811
    api.on()
    got = c.get("/api/voice").json()
    assert got["routines"][0]["phrases"] == ["bom dia"] and got["alerts"]["failures"] is True and "ran" not in got
    r = c.put("/api/voice/routines", json={"routines": [routine(("time", ""), phrases=["oi sumido"])]})
    assert r.status_code == 200 and r.json()["routines"][0]["phrases"] == ["oi sumido"]
    assert c.put("/api/voice/routines", json={"routines": [routine()]}).status_code == 400
    assert c.put("/api/voice", json={"alerts": {"failures": False, "tasks": True, "quiet_from": "", "quiet_to": ""}}).json()["alerts"]["failures"] is False
    assert c.put("/api/voice", json={"alerts": {"failures": 3}}).status_code == 400
    cat = c.get("/api/voice/commands").json()
    assert any(x["id"] == "email_total" and x["examples"] for x in cat["commands"]) and cat["pages"]["#/voz"] == "Voz"
    assert c.put("/api/voice/routines", json={"routines": []}, headers={"Origin": "https://evil.example"}).status_code == 403


def test_trying_a_command_only_says_what_it_would_do(rig, agents):
    rig.on()
    rig.svc.listen(test=True)
    rig.worker.on_event({"ev": "text", "text": "Mudar para escritório", "direct": True})
    assert rig.svc.snapshot()["test"] == {"text": "Mudar para escritório", "kind": "command", "agents": [], "title": "Mudar para Escritório"}
    assert rig.said() == []
