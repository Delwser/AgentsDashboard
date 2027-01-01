from datetime import datetime, timedelta

from financecore.clock import BRT, due, is_open, last_close, stale


def at(day, hour, minute=0):  # janeiro de 2027: dia 4 é segunda
    return datetime(2027, 1, day, hour, minute, tzinfo=BRT)


def test_open_hours():
    assert [is_open(t) for t in (at(4, 9, 59), at(4, 10), at(4, 18, 29), at(4, 18, 30), at(9, 12))] == [False, True, True, False, False]


def test_last_close_skips_the_weekend():
    assert last_close(at(4, 9)) == at(1, 18, 30)
    assert last_close(at(4, 19)) == at(4, 18, 30)
    assert last_close(at(10, 12)) == at(8, 18, 30)


def test_due():
    noon = at(4, 12)
    assert due(noon, noon - timedelta(minutes=6), noon - timedelta(minutes=6), 5)
    assert not due(noon, noon - timedelta(minutes=4), noon - timedelta(minutes=4), 5)
    assert due(at(4, 18, 31), at(4, 18, 25), at(4, 18, 25), 5)          # a última do dia
    assert not due(at(4, 22), at(4, 18, 31), at(4, 18, 31), 5)
    assert due(at(5, 7), at(4, 15), at(4, 15), 5)                        # o PC dormiu no fechamento
    assert not due(at(10, 12), at(8, 18, 31), at(8, 18, 31), 5)          # fim de semana
    assert due(at(10, 12), None, None, 5)
    assert not due(at(10, 12), None, at(10, 11, 58), 5)                  # sem internet: espera o intervalo


def test_stale():
    assert stale(at(4, 12), None, 5)
    assert not stale(at(4, 12), at(4, 11, 55), 5)
    assert stale(at(4, 12), at(4, 11), 5)
    assert not stale(at(4, 10, 5), at(1, 18, 31), 5)                     # acabou de abrir
    assert stale(at(4, 20), at(4, 15), 5)
    assert not stale(at(10, 12), at(8, 18, 31), 5)


def test_a_failure_does_not_wait_the_whole_hour():
    noon = at(4, 12)
    assert not due(noon, noon - timedelta(minutes=50), noon - timedelta(minutes=50), 60)
    assert due(noon, noon - timedelta(minutes=60), noon - timedelta(minutes=60), 60)
    assert due(noon, noon - timedelta(minutes=71), noon - timedelta(minutes=11), 60)      # a última tentativa falhou
    assert not due(noon, noon - timedelta(minutes=69), noon - timedelta(minutes=9), 60)
    assert due(noon, None, noon - timedelta(minutes=11), 60)
    tried = at(4, 11, 40).replace(microsecond=900)                       # o que fica gravado não tem os milésimos
    assert not due(noon, tried.replace(microsecond=0), tried, 60)
