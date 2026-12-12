from emailcore.filters import classify, match_rule, normalize


def _rule(tipo="bloqueio", alvo="remetente", valor="@x.com", conta=None):
    return {"id": "r1", "tipo": tipo, "alvo": alvo, "valor": valor, "conta": conta}


def test_normalize_strips_accents_and_case():
    assert normalize("Promoção ÚNICA") == "promocao unica"
    assert normalize(None) == ""


def test_domain_rule_matches_domain_and_subdomain_only():
    r = _rule(valor="@x.com")
    assert match_rule(r, {"de_email": "a@x.com"})
    assert match_rule(r, {"de_email": "a@mail.x.com"})
    assert not match_rule(r, {"de_email": "a@x.com.br"})
    assert not match_rule(r, {"de_email": "a@xx.com"})


def test_address_rule_is_exact_case_insensitive():
    r = _rule(valor="Ana@X.com")
    assert match_rule(r, {"de_email": "ana@x.com"})
    assert not match_rule(r, {"de_email": "joana@x.com"})


def test_word_rule_matches_subject_or_sender_name_ignoring_accents():
    r = _rule(alvo="palavra", valor="fatura")
    assert match_rule(r, {"assunto": "FATURA disponível", "de_nome": "Banco"})
    assert match_rule(r, {"assunto": "Olá", "de_nome": "Faturação Ltda"})
    assert not match_rule(r, {"assunto": "Olá", "de_nome": "Banco", "trecho": "fatura"})


def test_missing_fields_do_not_match_or_raise():
    assert not match_rule(_rule(), {"de_email": None})
    assert not match_rule(_rule(alvo="palavra", valor="x"), {})


def test_empty_value_never_matches():
    assert not match_rule(_rule(alvo="palavra", valor="  "), {"assunto": "qualquer"})


def test_rule_scoped_to_other_account_does_not_match():
    r = _rule(conta="Pessoal")
    assert not match_rule(r, {"conta": "Outra", "de_email": "a@x.com"})
    assert match_rule(r, {"conta": "Pessoal", "de_email": "a@x.com"})


def test_block_wins_over_priority():
    mail = {"conta": "P", "de_email": "a@x.com", "assunto": "fatura"}
    prio = _rule(tipo="prioridade", alvo="palavra", valor="fatura")
    block = _rule(tipo="bloqueio", valor="@x.com")
    assert classify(mail, [prio, block]) == "bloqueio"
    assert classify(mail, [prio]) == "prioridade"
    assert classify(mail, []) is None
