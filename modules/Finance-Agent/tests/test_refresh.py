import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from financecore import config, refresh as r, store, view
from financecore.clock import BRT
from financecore.sources import History, Offline, Quote

AT = datetime(2027, 1, 4, 12, 0, tzinfo=BRT)
B3 = Quote("FII MAXI RENCI", 8.88, -0.4484305, "2027-01-04", "B3")
YAHOO = History([["2026-12-04", 8.96], ["2026-12-30", 8.92], ["2027-01-04", 8.85]],
                Quote("Maxi Renda", 8.85, -0.785, "2027-01-04", "Yahoo"))


def says(value):
    def source(code):
        if isinstance(value, Exception):
            raise value
        return value
    return source


def test_b3_price_with_yahoo_history():
    got = r.fetch("MXRF11", {}, AT, says(B3), says(YAHOO))
    assert (got["preco"], got["anterior"], got["fonte"], got["nome"], got["erro"]) == (8.88, 8.92, "B3", "Maxi Renda", None)
    assert got["historico"] == YAHOO.pontos


def test_history_is_asked_once_a_day():
    old = r.fetch("MXRF11", {}, AT, says(B3), says(YAHOO))
    got = r.fetch("MXRF11", old, AT, says(B3), says(AssertionError("não era para perguntar")))
    assert got["historico"] == YAHOO.pontos and got["nome"] == "Maxi Renda"


def test_offline_keeps_the_last_value():
    old = r.fetch("MXRF11", {}, AT, says(B3), says(YAHOO))
    got = r.fetch("MXRF11", old, AT + timedelta(days=1), says(Offline()), says(Offline()))
    assert got["preco"] == 8.88 and got["erro"] == r.OFFLINE and got["buscado"] == old["buscado"]


def test_only_yahoo_answers():
    assert r.fetch("MXRF11", {}, AT, says(Offline()), says(YAHOO))["fonte"] == "Yahoo"


def test_no_trades_today_keeps_the_newer_value():
    old = r.fetch("MXRF11", {}, AT, says(B3), says(YAHOO))
    got = r.fetch("MXRF11", old, AT + timedelta(hours=1), says(None), says(YAHOO))
    assert (got["preco"], got["fonte"], got["erro"]) == (8.88, "B3", None)
    assert got["buscado"] > old["buscado"]


def test_known():
    fake = lambda b, y: lambda c, old, at: r.fetch(c, old, at, says(b), says(y))  # noqa: E731
    assert r.known("MXRF11", AT, fake(B3, YAHOO))["preco"] == 8.88
    with pytest.raises(config.ConfigError, match="Confira o código"):
        r.known("XXXX11", AT, fake(None, None))
    with pytest.raises(Offline, match="Tente de novo"):
        r.known("MXRF11", AT, fake(Offline(), Offline()))


def record(price, percent):
    return lambda c, old, at: r.fetch(c, old, at, says(Quote(c, price[c], percent[c], "2027-01-04", "B3")), says(None))


def set_list(base, *codes):
    (base / "ativos.json").write_text(json.dumps({"ativos": list(codes)}), "utf-8")


def test_view_orders_counts_and_drops_removed(tmp_path):
    set_list(tmp_path, "AAAA3", "BBBB3", "CCCC3", "DDDD3")
    r.refresh(tmp_path, at=AT, fetch=record({"AAAA3": 9.0, "BBBB3": 11.0, "CCCC3": 10.0, "DDDD3": 1.0},
                                             {"AAAA3": -10.0, "BBBB3": 10.0, "CCCC3": 0.0, "DDDD3": 0.0}))
    config.remove("DDDD3", tmp_path)
    v = view.build(tmp_path, AT)
    assert [(a["codigo"], a["mudanca"], a["sentido"]) for a in v["ativos"]] == [
        ("BBBB3", 1.0, "subiu"), ("CCCC3", 0.0, "igual"), ("AAAA3", -1.0, "caiu")]
    assert v["resumo"] == {"subiu": 1, "caiu": 1, "igual": 1}
    r.refresh(tmp_path, ["AAAA3"], AT, record({"AAAA3": 9.0}, {"AAAA3": -10.0}))
    assert set(store.load(tmp_path)["ativos"]) == {"AAAA3", "BBBB3", "CCCC3"}


def test_view_30_days_ends_in_the_b3_price(tmp_path):
    set_list(tmp_path, "MXRF11")
    r.refresh(tmp_path, at=AT, fetch=lambda c, old, at: r.fetch(c, old, at, says(B3), says(YAHOO)))
    row = view.build(tmp_path, AT)["ativos"][0]
    assert row["historico"] == [8.96, 8.92, 8.88] and row["percentual_30d"] == -0.89
    assert row["mudanca"] == -0.04 and row["percentual"] == -0.45 and row["desatualizado"] is False
    assert view.build(tmp_path, AT + timedelta(hours=2, minutes=2))["ativos"][0]["desatualizado"] is True


def test_view_before_the_first_search_and_with_a_broken_file(tmp_path):
    set_list(tmp_path, "MXRF11")
    v = view.build(tmp_path, AT)
    assert v["ativos"][0]["preco"] is None and v["atualizado"] is None
    r.refresh(tmp_path, at=AT, fetch=record({"MXRF11": 8.88}, {"MXRF11": -0.45}))
    (tmp_path / "ativos.json").write_text('{"ativos": [', "utf-8")
    v = view.build(tmp_path, AT)
    assert v["ativos"][0]["preco"] == 8.88 and "erro de escrita" in v["problema"]


def test_damaged_results_are_redone(tmp_path):
    set_list(tmp_path, "MXRF11")
    store.path(tmp_path).parent.mkdir()
    store.path(tmp_path).write_text('{"versao": 1, "ativ', "utf-8")
    r.refresh(tmp_path, at=AT, fetch=record({"MXRF11": 8.88}, {"MXRF11": -0.45}))
    assert store.load(tmp_path)["ativos"]["MXRF11"]["preco"] == 8.88


def test_two_processes_writing_lose_nothing(tmp_path):
    set_list(tmp_path)
    code = ("import sys; from pathlib import Path; from financecore import config, view\n"
            "for i in range(10, 25):\n config.add(f'{sys.argv[2]}{i}', Path(sys.argv[1])); view.build(Path(sys.argv[1]))")
    procs = [subprocess.Popen([sys.executable, "-c", code, str(tmp_path), name], cwd=Path(__file__).parent.parent)
             for name in ("AAAA", "BBBB", "CCCC")]
    assert [p.wait(60) for p in procs] == [0, 0, 0]
    assert len(config.load(tmp_path).ativos) == 45


def test_include(tmp_path):
    set_list(tmp_path, "MXRF11")
    fetch = record({"PETR4": 41.73}, {"PETR4": -0.9})
    assert r.include("petr4", tmp_path, AT, fetch) == "PETR4"
    assert view.build(tmp_path, AT)["ativos"][0]["preco"] == 41.73
    with pytest.raises(config.ConfigError, match="já está"):
        r.include("PETR4", tmp_path, AT, fetch)
    with pytest.raises(config.ConfigError, match="Não há cotação"):
        r.include("XXXX11", tmp_path, AT, lambda c, old, at: r.fetch(c, old, at, says(None), says(None)))
    assert config.load(tmp_path).ativos == ["MXRF11", "PETR4"]


PAID = YAHOO._replace(proventos=[["2025-12-01", 9.0], ["2026-11-03", 0.1], ["2026-12-01", 0.095]])


def test_what_the_person_has(tmp_path):
    (tmp_path / "ativos.json").write_text(json.dumps({"ativos": [
        {"codigo": "MXRF11", "quantidade": 100}, {"codigo": "IVVB11", "quantidade": 2}, "PETR4"]}), "utf-8")
    paid = {"MXRF11": PAID, "IVVB11": YAHOO, "PETR4": PAID}
    r.refresh(tmp_path, at=AT, fetch=lambda c, old, at: r.fetch(c, old, at, says(B3), says(paid[c])))
    v = view.build(tmp_path, AT)
    row = {a["codigo"]: a for a in v["ativos"]}
    m = row["MXRF11"]
    assert (m["quantidade"], m["valor"], m["valor_dia"]) == (100, 888.0, -4.0)
    assert (m["provento_cota"], m["provento_em"], m["provento"], m["provento_12m"]) == (0.095, "2026-12-01", 9.5, 19.5)
    assert (row["IVVB11"]["provento"], row["IVVB11"]["provento_12m"], row["IVVB11"]["provento_em"]) == (0, 0, None)
    assert (row["PETR4"]["valor"], row["PETR4"]["provento"], row["PETR4"]["provento_12m_cota"]) == (None, None, 0.195)
    assert v["total"] == {"valor": 905.76, "valor_dia": -4.08, "provento": 9.5, "provento_12m": 19.5,
                          "ativos": 2, "sem_quantidade": 1, "sem_preco": 0, "sem_proventos": 0}


def test_no_quantity_no_total(tmp_path):
    set_list(tmp_path, "MXRF11")
    assert view.build(tmp_path, AT)["total"] is None


def test_what_is_not_known_is_told(tmp_path):
    (tmp_path / "ativos.json").write_text('{"ativos": [{"codigo": "MXRF11", "quantidade": 100}]}', "utf-8")
    v = view.build(tmp_path, AT)
    assert v["ativos"][0]["provento_12m"] is None and v["total"]["sem_preco"] == v["total"]["sem_proventos"] == 1


def test_results_of_version_1_get_the_dividends_the_same_day():
    old = r.fetch("MXRF11", {}, AT, says(B3), says(PAID))
    del old["proventos"]
    assert r.fetch("MXRF11", old, AT, says(B3), says(PAID))["proventos"] == PAID.proventos
