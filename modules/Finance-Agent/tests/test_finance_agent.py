import json
from datetime import datetime, timedelta

import finance_agent as fa
from financecore import refresh as r
from financecore.clock import BRT
from financecore.sources import Quote

START = datetime(2027, 1, 4, 12, 0, tzinfo=BRT)


class Clock:
    def __init__(self, turns, actions=None):
        self.at, self.left, self.actions, self.turn = START, turns, actions or {}, 0

    def now(self):
        return self.at

    def sleep(self, _s):
        self.at += timedelta(minutes=1)

    def forever(self):
        self.actions.get(self.turn, lambda: None)()
        self.turn += 1
        self.left -= 1
        return self.left >= 0


def fake_refresh(calls, price=8.88):
    def fetch(code, old, at):
        return r.fetch(code, old, at, lambda c: Quote(c, price, -0.45, "2027-01-04", "B3"), lambda c: None)

    def refresh(base, at):
        calls.append(at)
        r.refresh(base, at=at, fetch=fetch)
    return refresh


def test_loop_searches_at_the_interval_and_when_the_list_changes(tmp_path, capsys):
    f = tmp_path / "ativos.json"
    f.write_text('{"ativos": ["MXRF11"], "intervalo_minutos": 5}', "utf-8")
    c = Clock(9, {2: lambda: f.write_text('{"ativos": ["MXRF11", "PETR4"], "intervalo_minutos": 5}', "utf-8")})
    calls = []
    fa.loop(tmp_path, c.now, c.sleep, fake_refresh(calls), c.forever)
    assert [(t - START).seconds // 60 for t in calls] == [0, 2, 7]
    out = capsys.readouterr().out
    assert out.count("MXRF11  R$ 8,88  ▼ -0,45%") == 1  # só quando muda
    assert "PETR4   R$ 8,88" in out


def test_loop_survives_a_broken_file_and_complains_once(tmp_path, capsys):
    f = tmp_path / "ativos.json"
    f.write_text("{", "utf-8")
    c = Clock(6, {4: lambda: f.write_text('{"ativos": ["MXRF11"]}', "utf-8")})
    calls = []
    fa.loop(tmp_path, c.now, c.sleep, fake_refresh(calls), c.forever)
    assert capsys.readouterr().out.count("Aviso") == 1 and len(calls) == 1


def test_loop_with_an_empty_list_is_quiet(tmp_path):
    (tmp_path / "ativos.json").write_text(json.dumps({"ativos": []}), "utf-8")
    c, calls = Clock(12), []
    fa.loop(tmp_path, c.now, c.sleep, fake_refresh(calls), c.forever)
    assert len(calls) == 1


def test_money():
    assert fa.brl(1234567.8) == "R$ 1.234.567,80" and fa.percent(1.234) == "+1,23%"


def test_the_log_never_tells_how_much_the_person_has(tmp_path, capsys):
    (tmp_path / "ativos.json").write_text('{"ativos": [{"codigo": "MXRF11", "quantidade": 7777}, {"codigo": "x", "quantidade": 7777}]}', "utf-8")
    c = Clock(2)
    fa.loop(tmp_path, c.now, c.sleep, fake_refresh([]), c.forever)
    out = capsys.readouterr().out
    assert "MXRF11" in out and "7777" not in out and "69" not in out
