from datetime import datetime

import reminders
import tasks

NOW = datetime(2026, 12, 11, 18, 0)


def test_sends_once_per_occurrence_with_link():
    t = tasks.create(title="E-mail do estágio", date="2026-12-11", time="18:00", note="Mandar currículo\nlinha 2")
    sent = []
    assert reminders.check(NOW, False, send=lambda *a: sent.append(a)) == 1
    assert sent == [("E-mail do estágio", "Hoje às 18:00\nMandar currículo",
                     f"http://localhost:51555/#/tarefas/{t['id']}")]
    assert reminders.check(NOW, False, send=lambda *a: sent.append(a)) == 0


def test_more_than_three_missed_on_start_become_one_summary():
    for i in range(4):
        tasks.create(title=f"t{i}", date="2026-12-10", time="10:00")
    sent = []
    assert reminders.check(NOW, True, send=lambda *a: sent.append(a)) == 1
    assert sent == [("Lembretes perdidos", "Você tem 4 lembretes perdidos", "http://localhost:51555/#/tarefas")]
    assert tasks.due_reminders(NOW) == []


def test_three_missed_on_start_are_sent_one_by_one():
    for i in range(3):
        tasks.create(title=f"t{i}", date="2026-12-10", time="10:00")
    assert reminders.check(NOW, True, send=lambda *a: None) == 3


def test_failing_toast_does_not_repeat():
    tasks.create(title="x", date="2026-12-11", time="18:00")

    def boom(*a):
        raise OSError("toast falhou")

    reminders.check(NOW, False, send=boom)
    assert tasks.due_reminders(NOW) == []


def test_when_text():
    def T(d, t="", o=""):
        return {"date": d, "time": t, "due_override": o}
    assert reminders.when_text(T("2026-12-11"), NOW) == "Hoje (dia inteiro)"
    assert reminders.when_text(T("2026-12-15"), NOW) == "15/12 (dia inteiro)"
    assert reminders.when_text(T("2026-12-15", "10:00"), NOW) == "15/12 às 10:00"
    assert reminders.when_text(T("2026-12-12", "09:00"), NOW) == "Amanhã às 09:00"
    assert reminders.when_text(T("2026-12-10", "20:00"), NOW) == "Ontem às 20:00"
    assert reminders.when_text(T("2026-12-10", "20:00", "2026-12-11T19:10"), NOW) == "Hoje às 19:10"
