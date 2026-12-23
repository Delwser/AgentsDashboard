"""What each sentence means. The examples of the catalog are the first tests: the page shows them."""
import pytest

from voice_commands import COMMANDS, Routine, interpret, pieces, wants_yes
from voice_text import VoiceAgent

E = VoiceAgent("e", "Email-agent", "email")
S = VoiceAgent("s", "Raptor Scanner", "scanner")
B = VoiceAgent("b", "Raptor Bounty", "")
AGENTS = [E, S, B]
BOM_DIA = Routine("r1", ("bom dia", "começar o dia"))


def order(text, addressed=True):
    return interpret(text, "Alan", AGENTS, addressed, [BOM_DIA])


@pytest.mark.parametrize("cid,example", [(c.id, e) for c in COMMANDS for e in c.examples])
def test_every_example_on_the_page_works(cid, example):
    for text in (example, f"Alan, {example[0].lower()}{example[1:]}."):
        got = order(text)
        assert (got.id, got.sure) == (cid, True), text


@pytest.mark.parametrize("text,cid,arg", [
    # said another way
    ("Como estão os agentes?", "overview", ""), ("Me dá uma visão geral", "overview", ""), ("status dos agentes", "overview", ""),
    ("quem está rodando agora", "running", ""), ("quais agentes estão ativos", "running", ""),
    ("agentes parados", "stopped", ""), ("lista os agentes", "agents", ""), ("quais são os meus agentes?", "agents", ""),
    ("quem falhou", "failures", ""), ("algum agente deu erro?", "failures", ""), ("procurar falhas", "failures", ""),
    ("agentes com problema", "failures", ""), ("escanear falhas", "failures", ""),
    ("inicie todos os agentes", "start_all", ""), ("rodar tudo", "start_all", ""), ("liga todos", "start_all", ""),
    ("iniciar todos os agentes no modo avançado", "start_all_advanced", ""),
    ("para todos os agentes", "stop_all", ""), ("encerrar tudo", "stop_all", ""),
    ("para o scanner", "stop", "s"), ("desliga o raptor bounty", "stop", "b"), ("reinicia o e-mail", "restart", "e"),
    ("por que o scanner falhou?", "why", "s"), ("qual foi o erro do bounty", "why", "b"), ("por que falhou?", "why", ""),
    ("vai para a aba tarefas", "goto", "#/tarefas"), ("mudar para o escritório", "goto", "#/escritorio"),
    ("abrir a aba de e-mails", "goto", "#/emails"), ("ir para terminal", "goto", "#/terminal"),
    ("abre o escritório", "goto", "#/escritorio"), ("muda pra personalizar", "goto", "#/personalizar"),
    ("me fala o resumo dos e-mails", "email_summary", ""), ("resumo do e meio", "email_summary", ""), ("resumido de meio", "email_summary", ""),
    ("e-mails importantes", "email_priority", ""), ("resumo dos e-mails de prioridade", "email_priority", ""),
    ("e-mails prioritários", "email_priority", ""),
    ("ler meus e-mails", "email_total", ""), ("tem e-mail novo?", "email_total", ""), ("e-mail completo", "email_total", ""),
    ("o que eu tenho para hoje", "tasks_today", ""), ("quais são as minhas tarefas de hoje", "tasks_today", ""),
    ("tarefas atrasadas", "tasks_today", ""), ("minhas tarefas", "tasks_all", ""),
    ("que horas são agora?", "time", ""), ("pode repetir", "repeat", ""), ("ajuda", "help", ""),
    ("quais comandos você entende", "help", ""),
    ("bom dia", "routine", "r1"), ("Bom dia!", "routine", "r1"), ("Bom dias", "routine", "r1"), ("começa o dia", "routine", "r1"),
])
def test_other_ways_of_saying(text, cid, arg):
    got = order(text)
    assert (got.id, got.arg, got.sure) == (cid, arg, True)


@pytest.mark.parametrize("text,cid,arg", [
    ("criar tarefa pagar a luz amanhã às 15h", "task_create", "pagar a luz amanhã às 15h"),
    ("Cria uma tarefa: comprar pão", "task_create", "comprar pão"),
    ("nova tarefa chamada Ligar pro João", "task_create", "Ligar pro João"),
    ("me lembra de tomar o remédio às 20h", "task_create", "tomar o remédio às 20h"),
    ("criar tarefa", "task_create", ""),
    ("criar tarefa não esquecer o bolo", "task_create", "não esquecer o bolo"),
    ("criar tarefa iniciar todos os agentes", "task_create", "iniciar todos os agentes"),
    ("concluir tarefa pagar a luz", "task_done", "pagar a luz"), ("terminei a tarefa pagar a luz", "task_done", "pagar a luz"),
    ("adiar pagar a luz uma hora", "task_snooze", "pagar a luz uma hora"),
    ("adia a tarefa pagar a luz para amanhã", "task_snooze", "pagar a luz para amanhã"),
    ("mudar a tarefa pagar a luz para sexta", "task_change", "pagar a luz para sexta"),
    ("ajustar tarefa pagar a luz", "task_change", "pagar a luz"),
    ("mudar a prioridade da tarefa pagar a luz para alta", "task_change", "prioridade da tarefa pagar a luz para alta"),
    ("ajustar o horário de pagar a luz para as 10h", "task_change", "horário de pagar a luz para as 10h"),
])
def test_tasks_keep_what_was_said(text, cid, arg):
    got = order(text)
    assert (got.id, got.arg) == (cid, arg)


@pytest.mark.parametrize("text,kind,ids", [
    ("iniciar o email", "start", ["e"]), ("abrir o e-mail", "start", ["e"]), ("iniciar o raptor", "choose", ["s", "b"]),
    ("iniciar a impressora", "unknown", []), ("rodar o scanner", "start", ["s"]),
])
def test_starting_one_agent_is_still_as_before(text, kind, ids):
    got = order(text)
    assert got.id == "intent" and (got.intent.kind, [a.id for a in got.intent.agents]) == (kind, ids)


@pytest.mark.parametrize("text", [
    "não iniciar todos os agentes", "não para o scanner", "nunca pare tudo", "iniciar todos os jogos", "blá blá blá",
    "parar", "reiniciar todos os agentes", "não quero o resumo de e-mail",
])
def test_nothing_is_done_when_in_doubt(text):
    got = order(text)
    assert got.id == "intent" and got.intent.kind in ("unclear", "unknown")


@pytest.mark.parametrize("text,cid", [("parar o raptor", "stop"), ("reinicia o raptor", "restart")])
def test_two_agents_fit(text, cid):
    got = order(text)
    assert got.id == cid and got.arg == "" and [a.id for a in got.options] == ["s", "b"]


@pytest.mark.parametrize("text,cid", [("lustrar agentes", "agents"),
                                      ("over vil de agentes", "overview")])
def test_almost_a_command_asks(text, cid):
    got = order(text)
    assert (got.id, got.sure) == (cid, False)


@pytest.mark.parametrize("text", ["bom dia pessoal, tudo bem", "Fala galera, listar agentes", "mudar para escritório", ""])
def test_talk_not_meant_for_us_is_ignored(text):
    assert order(text, addressed=False).intent.kind == "ignore"
    assert order("Alan", addressed=False).intent.kind == "called"


def test_piece_after_a_word_keeps_accents_and_case():
    assert pieces("Criar Tarefa: Ligar pro João!", 2) == "Ligar pro João!"


def test_yes_that_is_easier_than_the_one_that_starts_agents():
    assert all(wants_yes(t) for t in ("sim", "Quero.", "pode falar", "continua", "claro", "isso mesmo"))
    assert not any(wants_yes(t) for t in ("não", "não quero", "sim não", "", "cancela", "batata"))


@pytest.mark.parametrize("text,cid,arg", [
    # what the model wrote when it heard these said aloud
    ("Alam parar tudo.", "stop_all", ""), ("a Lamparar todos os agentes.", "stop_all", ""), ("Alampar-ar tudo", "stop_all", ""),
    ("Alan abrirá batarefas.", "goto", "#/tarefas"), ("Alan abrirá a tarefa.", "goto", "#/tarefas"),
    ("Alan mudar pre-mails.", "goto", "#/emails"), ("Alan resumo de mail.", "email_summary", ""),
    ("Alan, a Diara tarefa pagar a luz uma hora.", "task_snooze", "pagar a luz uma hora."), ("Alambondia", "routine", "r1"), ("Alam, bom dia.", "routine", "r1"),
])
def test_heard_by_the_real_recognizer(text, cid, arg):
    got = order(text, addressed=False)
    assert (got.id, got.arg, got.sure) == (cid, arg, True)


@pytest.mark.parametrize("text", ["alameda santos", "a lâmpada queimou", "alambique bom", "Alan Turing nasceu em Londres"])
def test_words_that_only_start_like_the_name(text):
    got = order(text, addressed=False)
    assert got.id == "intent" and (got.intent.kind == "ignore" or text.startswith("Alan "))
