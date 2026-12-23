from datetime import datetime

import pytest

from voice_when import clock, find_when, in_words, plural

NOW = datetime(2026, 12, 22, 10, 0)  # Tuesday


@pytest.mark.parametrize("text,date,time,left", [
    ("pagar a luz amanhã às 15h", "2026-12-23", "15:00", "pagar a luz"),
    ("pagar a luz amanhã às 15h30", "2026-12-23", "15:30", "pagar a luz"),
    ("pagar a luz às 15:30 de hoje", "2026-12-22", "15:30", "pagar a luz"),
    ("ligar pro João às 3 da tarde", "2026-12-22", "15:00", "ligar pro João"),
    ("ligar pro João às três da tarde", "2026-12-22", "15:00", "ligar pro João"),
    ("ligar pro João às 3", "2026-12-22", "15:00", "ligar pro João"),
    ("reunião às oito e meia", "2026-12-23", "08:30", "reunião"),       # 8:30 already went by today
    ("reunião às 8 da noite", "2026-12-22", "20:00", "reunião"),
    ("almoço ao meio-dia", "2026-12-22", "12:00", "almoço"),
    ("almoço depois de amanhã ao meio-dia e meia", "2026-12-24", "12:30", "almoço"),
    ("comprar pão na sexta", "2026-12-25", None, "comprar pão"),
    ("comprar pão sexta-feira às 10 horas", "2026-12-25", "10:00", "comprar pão"),
    ("comprar pão para terça", "2026-12-29", None, "comprar pão"),      # today is Tuesday: the next one
    ("pagar a segunda via do boleto", None, None, "pagar a segunda via do boleto"),
    ("pagar boleto dia 5", "2027-01-05", None, "pagar boleto"),
    ("pagar boleto dia 28", "2026-12-28", None, "pagar boleto"),
    ("viajar dia 3 de fevereiro", "2027-02-03", None, "viajar"),
    ("viajar 25 de dezembro", "2026-12-25", None, "viajar"),
    ("entregar relatório 30/12", "2026-12-30", None, "entregar relatório"),
    ("tirar o bolo daqui a 40 minutos", "2026-12-22", "10:40", "tirar o bolo"),
    ("ligar em duas horas", "2026-12-22", "12:00", "ligar"),
    ("revisar daqui a 3 dias", "2026-12-25", None, "revisar"),
    ("comprar 2 pães", None, None, "comprar 2 pães"),
    ("viajar dia 31 de fevereiro", None, None, "viajar dia 31 de fevereiro"),
    ("ver aula 25", None, None, "ver aula 25"),
])
def test_find_when(text, date, time, left):
    w = find_when(text, NOW)
    assert (w.date, w.time, w.left) == (date, time, left)


@pytest.mark.parametrize("text,said", [
    ("São 8 horas e 12 minutos", "São oito horas e doze minutos"), ("59 relevantes", "cinquenta e nove relevantes"),
    ("1 tarefa e 2 agentes", "uma tarefa e dois agentes"), ("22 tarefas", "vinte e duas tarefas"),
    ("300 e-mails", "trezentos e-mails"), ("100", "cem"), ("1250 linhas", "mil duzentas e cinquenta linhas"),
    ("dia 25", "dia vinte e cinco"), ("código 0", "código zero"), ("bot v2.0", "bot v2.0"),
    ("123456789", "123456789"), ("nada", "nada"),
])
def test_in_words(text, said):
    assert in_words(text) == said


def test_clock_and_plural():
    assert clock(8, 12) == "8 horas e 12 minutos" and clock(1, 0) == "1 hora" and clock(0, 5) == "meia-noite e 5 minutos"
    assert clock(12, 0) == "meio-dia" and clock(15, 30) == "15 horas e 30 minutos"
    assert plural(1, "agente") == "1 agente" and plural(3, "tarefa") == "3 tarefas"
