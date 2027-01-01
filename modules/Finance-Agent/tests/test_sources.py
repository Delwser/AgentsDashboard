import pytest

from financecore import sources
from financecore.sources import Offline, b3, yahoo

QUOTE = {"BizSts": {"cd": "OK"}, "Trad": [{"scty": {"SctyQtn": {"curPrc": 8.88, "prcFlcn": -0.4484305},
                                                   "symb": "MXRF11", "desc": "FII MAXI RENCI  ER"}}]}
DAY = {"TradgFlr": {"date": "2026-12-30"}}


def answers(quote, day=DAY):
    def get(url):
        found = quote if "instrumentQuotation" in url else day
        if isinstance(found, Exception):
            raise found
        return found
    return get


def test_b3():
    assert b3("MXRF11", answers(QUOTE)) == ("FII MAXI RENCI ER", 8.88, -0.4484305, "2026-12-30", "B3")


def test_b3_without_the_day_keeps_the_price():
    assert b3("MXRF11", answers(QUOTE, Offline("x"))).pregao is None
    assert b3("MXRF11", answers(QUOTE, {"TradgFlr": {}})).pregao is None


def test_b3_has_no_quote():
    assert b3("XXXX11", answers({"BizSts": {"cd": "NOK", "desc": "Quotation not available."}})) is None
    before_opening = {"BizSts": {"cd": "OK"}, "Trad": [{"scty": {"SctyQtn": {}, "desc": "X"}}]}
    assert b3("MXRF11", answers(before_opening)) is None


@pytest.mark.parametrize("odd", [{}, [], {"BizSts": {"cd": "OK"}}, {"BizSts": {"cd": "OK"}, "Trad": []}, "oi"])
def test_b3_in_another_format(odd):
    with pytest.raises(Offline):
        b3("MXRF11", answers(odd))


def chart(closes, price=8.85, events=None):
    stamps = [1798462800 + 86400 * i for i in range(len(closes))]
    return {"chart": {"result": [{"meta": {"regularMarketPrice": price, "longName": "Maxi  Renda"}, "timestamp": stamps, "events": events,
                                  "indicators": {"quote": [{"close": closes}]}}]}}


def test_yahoo():
    h = yahoo("MXRF11", lambda url: chart([8.83, None, 8.92, 8.85]))
    assert [p[1] for p in h.pontos] == [8.83, 8.92, 8.85]
    assert h.pontos[0][0] == "2026-12-28"
    assert (h.quote.nome, h.quote.preco, round(h.quote.percentual, 3), h.quote.fonte) == ("Maxi Renda", 8.85, -0.785, "Yahoo")


def test_yahoo_dividends():
    paid = {"dividends": {"2": {"date": 1796130000, "amount": 0.095}, "1": {"date": 1793624400, "amount": 0.1},
                          "3": {"date": 1796130000, "amount": 0}}}
    assert yahoo("MXRF11", lambda url: chart([8.83, 8.92], events=paid)).proventos == [["2026-11-02", 0.1], ["2026-12-01", 0.095]]
    assert yahoo("IVVB11", lambda url: chart([8.83, 8.92])).proventos == []
    with pytest.raises(Offline):
        yahoo("MXRF11", lambda url: chart([8.83, 8.92], events={"dividends": [1]}))


def test_yahoo_chart_keeps_only_the_last_month():
    points = yahoo("MXRF11", lambda url: chart([8.0] * 60)).pontos
    assert len(points) == 32


def test_yahoo_new_asset_or_unknown():
    assert yahoo("NOVO11", lambda url: chart([8.83])).quote is None
    assert yahoo("XXXX11", lambda url: None) is None
    with pytest.raises(Offline):
        yahoo("MXRF11", lambda url: {"chart": {"result": None}})


def test_get_json_network_failure(monkeypatch):
    def down(*a, **k):
        raise TimeoutError
    monkeypatch.setattr(sources.urllib.request, "urlopen", down)
    with pytest.raises(Offline):
        sources.get_json("https://x.invalid/")
