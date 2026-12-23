from datetime import datetime

import pytest

from voice_tasks import change_of, describe, find, new_task, snooze_of

NOW = datetime(2026, 12, 22, 10, 0)


@pytest.mark.parametrize("text,title,date,time,priority,remind", [
    ("pagar a luz amanhã às 15h, prioridade alta", "Pagar a luz", "2026-12-23", "15:00", "high", 0),
    ("Ligar pro João sexta-feira.", "Ligar pro João", "2026-12-25", "", "none", 0),
    ("comprar pão", "Comprar pão", "", "", "none", 0),
    ("pagar boleto dia 28 com prioridade baixa e lembrete uma hora antes", "Pagar boleto", "2026-12-28", "", "low", 60),
    ("reunião amanhã às 9 horas me avisa dez minutos antes", "Reunião", "2026-12-23", "09:00", "none", 10),
    ("enviar relatório urgente", "Enviar relatório", "", "", "high", 0),
    ("para sexta 10h revisar o contrato", "Revisar o contrato", "2026-12-25", "10:00", "none", 0),
    ("estudar para a prova sem lembrete", "Estudar para a prova", "", "", "none", None),
    ("definir a prioridade do projeto", "Definir a prioridade do projeto", "", "", "none", 0),
])
def test_new_task(text, title, date, time, priority, remind):
    assert new_task(text, NOW) == {"title": title, "date": date, "time": time, "priority": priority, "remind": remind}


T = {"id": "1", "title": "Pagar a luz", "date": "2026-12-23", "time": "15:00", "priority": "none", "remind": 0}


@pytest.mark.parametrize("text,about,change", [
    ("pagar a luz para sexta às 10h", "pagar a luz", {"date": "2026-12-25", "time": "10:00"}),
    ("pagar a luz para sextas 10", "pagar a luz", {"date": "2026-12-25", "time": "10:00"}),
    ("prioridade da tarefa pagar a luz para alta", "pagar a luz", {"priority": "high"}),
    ("prioridade de pagar a luz para média", "pagar a luz", {"priority": "medium"}),
    ("horário de pagar a luz para as 10h", "pagar a luz", {"time": "10:00"}),
    ("data de pagar a luz para amanhã", "pagar a luz", {"date": "2026-12-23"}),
    ("lembrete da tarefa pagar a luz para uma hora antes", "pagar a luz", {"remind": 60}),
    ("lembrete de pagar a luz para dez minutos", "pagar a luz", {"remind": 10}),
    ("pagar a luz", "pagar a luz", {}), ("prioridade da tarefa pagar a luz", "pagar a luz", {}),
    ("para sexta", "", {"date": "2026-12-25"}), ("prioridade alta", "", {"priority": "high"}), ("alta", "", {"priority": "high"}),
])
def test_change(text, about, change):
    assert change_of(text, NOW) == (about, change)


def test_find():
    tasks = [T, {"id": "2", "title": "Pagar o aluguel"}, {"id": "3", "title": "Comprar pão de queijo"}]
    ids = lambda q: [t["id"] for t in find(q, tasks)]  # noqa: E731
    assert ids("pagar a luz") == ["1"] and ids("a luz") == ["1"] and ids("pagar aluguel") == ["2"]
    assert ids("pão") == ["3"] and ids("pagar") == ["1", "2"] and ids("lavar o carro") == [] and ids("") == []
    assert ids("pagar a lus") == ["1"]


@pytest.mark.parametrize("text,about,mode", [
    ("pagar a luz uma hora", "pagar a luz", "1h"), ("pagar a luz por 10 minutos", "pagar a luz", "10m"),
    ("pagar a luz para amanhã", "pagar a luz", "tomorrow"), ("pagar a luz", "pagar a luz", None), ("uma hora", "", "1h"),
    ("pagar a luz em dez minutos", "pagar a luz", "10m"), ("pagar a luz duas horas", "pagar a luz duas horas", None),
])
def test_snooze(text, about, mode):
    assert snooze_of(text) == (about, mode)


@pytest.mark.parametrize("change,said", [
    ({}, "Pagar a luz, amanhã às 15 horas"),
    ({"date": "2026-12-22", "time": "", "priority": "high"}, "Pagar a luz, hoje, prioridade alta"),
    ({"date": "2026-12-25", "time": "10:30"}, "Pagar a luz, sexta-feira às 10 horas e 30 minutos"),
    ({"date": "2027-02-03", "time": ""}, "Pagar a luz, dia 3 de fevereiro"), ({"date": "", "time": ""}, "Pagar a luz"),
    ({"date": "2026-12-21", "time": ""}, "Pagar a luz, ontem"),
    ({"date": "2026-12-23", "time": "13:00", "remind": 60}, "Pagar a luz, amanhã às 13 horas, lembrete uma hora antes"),
])
def test_describe(change, said):
    assert describe({**T, **change}, NOW) == said
