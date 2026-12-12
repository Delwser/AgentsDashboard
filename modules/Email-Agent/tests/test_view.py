import pytest

from emailcore.view import UnknownFormat, build_view, gmail_link

FILTERS = {"versao": 1, "limite": 60, "regras": []}


def _mail(id, conta="P", nota=None, data="2026-12-06T10:00:00", de="a@y.com", assunto="oi", mid=None):
    return {"id": id, "conta": conta, "uid": id, "message_id": mid or f"<{id}@m>", "de_nome": "N",
            "de_email": de, "assunto": assunto, "data": data, "categoria": "principal",
            "trecho": "t", "nota": nota, "etiqueta": None}


def _day(emails, contas=None):
    return {"versao": 1, "data": "2026-12-07", "inicio": "i", "fim": "f", "ia": True,
            "contas": contas or [{"apelido": "P", "email": "p@gmail.com", "cor": "#111", "status": "ok",
                                  "erro": None, "total": 1},
                                 {"apelido": "Q", "email": "q@gmail.com", "cor": "#222", "status": "ok",
                                  "erro": None, "total": 1}],
            "emails": emails, "resumos": {"todas": {"texto": "x", "gerado_em": "g"},
                                          "P": {"texto": "p", "gerado_em": "g"}}}


def _ids(items):
    return [m["id"] for m in items]


def test_build_view_sections_and_order():
    emails = [
        _mail("a", nota=70, data="2026-12-06T10:00:00"),
        _mail("b", nota=90, data="2026-12-05T10:00:00"),
        _mail("c", nota=70, data="2026-12-06T12:00:00"),
        _mail("d", nota=30),
        _mail("e", nota=95, de="spam@bad.com", data="2026-12-01T00:00:00"),
        _mail("f", nota=10, assunto="URGENTE prazo", data="2026-12-04T00:00:00"),
        _mail("g", nota=20, assunto="prazo final", data="2026-12-06T00:00:00"),
    ]
    filters = {"versao": 1, "limite": 60, "regras": [
        {"id": "1", "tipo": "bloqueio", "alvo": "remetente", "valor": "@bad.com", "conta": None},
        {"id": "2", "tipo": "prioridade", "alvo": "palavra", "valor": "prazo", "conta": None},
    ]}
    v = build_view(_day(emails), filters)
    assert v["vazio"] is False
    assert v["limite"] == 60
    assert _ids(v["prioridade"]) == ["g", "f"]
    assert _ids(v["relevantes"]) == ["b", "c", "a"]
    assert _ids(v["outros"]) == ["d"]
    assert _ids(v["bloqueados"]) == ["e"]


def test_build_view_sorts_dates_across_timezones():
    # 10:00-03:00 is 13:00 UTC, later than 12:00+00:00
    emails = [_mail("utc", nota=70, data="2026-12-06T12:00:00+00:00"),
              _mail("brt", nota=70, data="2026-12-06T10:00:00-03:00"),
              _mail("none", nota=70, data=None)]
    v = build_view(_day(emails), FILTERS)
    assert _ids(v["relevantes"]) == ["brt", "utc", "none"]


def test_build_view_adds_link_and_color():
    v = build_view(_day([_mail("a", nota=80, conta="Q")]), FILTERS)
    m = v["relevantes"][0]
    assert m["cor"] == "#222"
    assert m["link"].startswith("https://mail.google.com/mail/?authuser=q%40gmail.com")


def test_build_view_null_score_goes_to_outros_last():
    v = build_view(_day([_mail("a", nota=None), _mail("b", nota=10)]), FILTERS)
    assert _ids(v["outros"]) == ["b", "a"]


def test_build_view_filters_by_account_and_hides_todas_summary():
    v = build_view(_day([_mail("a", nota=80, conta="P"), _mail("b", nota=80, conta="Q")]), FILTERS, conta="P")
    assert _ids(v["relevantes"]) == ["a"]
    assert [c["apelido"] for c in v["contas"]] == ["P"]
    assert set(v["resumos"]) == {"P"}
    v_all = build_view(_day([_mail("a", nota=80)]), FILTERS)
    assert set(v_all["resumos"]) == {"todas", "P"}


def test_build_view_none_day_is_vazio():
    v = build_view(None, FILTERS)
    assert v["vazio"] is True
    assert v["prioridade"] == [] and v["relevantes"] == [] and v["sem_nota"] == 0


def test_build_view_sem_nota_counts_only_unblocked():
    filters = {"versao": 1, "limite": 60, "regras": [
        {"id": "1", "tipo": "bloqueio", "alvo": "remetente", "valor": "@bad.com", "conta": None}]}
    v = build_view(_day([_mail("a"), _mail("b", de="x@bad.com"), _mail("c", nota=50)]), filters)
    assert v["sem_nota"] == 1


def test_build_view_unknown_version_raises():
    day = _day([])
    day["versao"] = 2
    with pytest.raises(UnknownFormat):
        build_view(day, FILTERS)


def test_build_view_does_not_mutate_input():
    day = _day([_mail("a", nota=80)])
    build_view(day, FILTERS)
    assert "link" not in day["emails"][0]


def test_gmail_link():
    assert gmail_link("x@gmail.com", "<a+b@m>") == \
        "https://mail.google.com/mail/?authuser=x%40gmail.com#search/rfc822msgid%3A%3Ca%2Bb%40m%3E"
    assert gmail_link("x@gmail.com", None) is None


def test_mail_already_read_goes_to_lidos():
    emails = [_mail("a", nota=90), dict(_mail("b", nota=90, data="2026-12-05T00:00:00"), lido=True),
              dict(_mail("c", nota=None, data="2026-12-06T12:00:00"), lido=True), _mail("d", nota=None)]
    v = build_view(_day(emails), FILTERS)
    assert _ids(v["relevantes"]) == ["a"]
    assert _ids(v["lidos"]) == ["c", "b"]
    assert _ids(v["outros"]) == ["d"]
    assert v["sem_nota"] == 1  # read mail is never scored, so it does not count as missing


def test_read_mail_leaves_priority_but_blocked_stays_blocked():
    filters = {"versao": 1, "limite": 60, "regras": [
        {"id": "1", "tipo": "bloqueio", "alvo": "remetente", "valor": "@bad.com", "conta": None},
        {"id": "2", "tipo": "prioridade", "alvo": "palavra", "valor": "prazo", "conta": None}]}
    emails = [dict(_mail("p", assunto="prazo"), lido=True), dict(_mail("x", de="s@bad.com"), lido=True)]
    v = build_view(_day(emails), filters)
    assert v["prioridade"] == [] and _ids(v["lidos"]) == ["p"] and _ids(v["bloqueados"]) == ["x"]


def test_empty_view_has_no_lidos():
    assert build_view(None, FILTERS)["lidos"] == []


def test_view_does_not_send_reported_ids():
    day = _day([_mail("a", nota=90)])
    day["resumos"]["todas"]["ids"] = ["<a@m>"]
    assert build_view(day, FILTERS)["resumos"]["todas"] == {"texto": "x", "gerado_em": "g"}


def test_view_passes_summary_links_only_to_gmail():
    day = _day([_mail("a", nota=90)])
    day["resumos"]["todas"]["itens"] = [{"n": 1, "link": "https://mail.google.com/mail/?authuser=p#search/x"},
                                        {"n": 2, "link": "javascript:alert(1)"},
                                        {"n": 3, "link": None}, "lixo"]
    assert build_view(day, FILTERS)["resumos"]["todas"] == {
        "texto": "x", "gerado_em": "g", "itens": [{"n": 1, "link": "https://mail.google.com/mail/?authuser=p#search/x"}]}
