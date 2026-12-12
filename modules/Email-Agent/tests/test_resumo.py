import io
from datetime import date, datetime

import resumo
from emailcore.config import save_filters
from emailcore.llm import OllamaUnavailable
from emailcore.store import load_day, new_day, save_day

NOW = datetime(2026, 12, 7, 9, 30, 0)
TODAY = date(2026, 12, 7)


def _setup_day(base):
    day = new_day(TODAY, datetime(2026, 12, 7, 8))
    day["contas"] = [{"apelido": "P", "email": "p@gmail.com", "cor": "#1", "status": "ok", "erro": None, "total": 1}]
    day["emails"] = [{"id": "P:1", "conta": "P", "uid": "1", "message_id": "<1@m>", "de_nome": "Ana",
                      "de_email": "ana@x.com", "assunto": "Reunião", "data": "2026-12-06T10:00:00",
                      "categoria": "principal", "trecho": "t", "nota": 80, "etiqueta": "trabalho"}]
    save_day(day, base)


def _extra(base, mails=(), resumos=None):
    day = load_day(TODAY, base)
    for uid, assunto, extra in mails:
        day["emails"].append({"id": f"P:{uid}", "conta": "P", "uid": str(uid), "message_id": f"<{uid}@m>",
                              "de_nome": "Bia", "de_email": "bia@x.com", "assunto": assunto,
                              "data": "2026-12-06T11:00:00", "categoria": "principal", "trecho": "t",
                              "nota": 85, "etiqueta": "pessoal", **extra})
    day["resumos"].update(resumos or {})
    save_day(day, base)


class FakeLLM:
    """One summarize() call per described e-mail; `reply` picks the chunks from the prompt."""

    def __init__(self, chunks=("Descrição curta.",), reply=None, fail=False, on_stream=None):
        self.reply = reply or (lambda prompt: chunks)
        self.fail = fail
        self.prompts = []
        self.on_stream = on_stream

    def summarize(self, prompt):
        self.prompts.append(prompt)
        if self.fail:
            raise OllamaUnavailable("fora")
        for c in self.reply(prompt):
            if self.on_stream:
                self.on_stream()
            yield c


def _run(base, argv=(), llm=None, out=None):
    return resumo.run(list(argv), base=base, now=lambda: NOW, llm=llm or FakeLLM(), out=out or io.StringIO())


def test_lists_priority_mail_each_with_a_short_description(tmp_path):
    _setup_day(tmp_path)
    _extra(tmp_path, mails=[(3, "Prova amanhã", {"nota": 95, "etiqueta": "estudos"}),
                            (4, "Oferta", {"nota": 20, "etiqueta": "propaganda"})])
    out = io.StringIO()
    llm = FakeLLM(reply=lambda p: ("Lembrete da prova.",) if "Prova amanhã" in p else ("Marca a reunião.",))
    assert _run(tmp_path, llm=llm, out=out) == 0
    assert out.getvalue() == (
        "E-mails identificados como prioridade:\n"
        "1. [P] Bia — Prova amanhã (nota 95 · estudos)\n"
        "   Lembrete da prova.\n"
        "2. [P] Ana — Reunião (nota 80 · trabalho)\n"
        "   Marca a reunião.\n"
        "Demais e-mails novos: 1 (propaganda 1).\n")
    assert len(llm.prompts) == 2  # one description per listed e-mail; the rest is only counted
    saved = load_day(TODAY, tmp_path)["resumos"]["todas"]
    assert saved["texto"] == out.getvalue().strip()
    assert saved["gerado_em"] == "2026-12-07T09:30:00"
    assert sorted(saved["ids"]) == ["<1@m>", "<3@m>", "<4@m>"]


def test_priority_rules_come_before_the_ai_score(tmp_path):
    _setup_day(tmp_path)
    _extra(tmp_path, mails=[(3, "Boleto vence hoje", {"nota": 10, "etiqueta": "financeiro"})])
    save_filters({"versao": 1, "limite": 60, "regras": [
        {"id": "aaaaaa", "tipo": "prioridade", "alvo": "palavra", "valor": "boleto", "conta": None}]}, tmp_path)
    out = io.StringIO()
    _run(tmp_path, out=out)
    lines = out.getvalue().splitlines()
    assert lines[1].startswith("1. [P] Bia — Boleto vence hoje")
    assert lines[3].startswith("2. [P] Ana — Reunião")


def test_priority_list_is_capped_at_ten(tmp_path):
    _setup_day(tmp_path)
    _extra(tmp_path, mails=[(10 + i, f"Assunto {i}", {"nota": 70 + i, "etiqueta": "estudos"}) for i in range(11)])
    out, llm = io.StringIO(), FakeLLM()
    _run(tmp_path, llm=llm, out=out)
    numbered = [line for line in out.getvalue().splitlines() if line[:3].rstrip(". ").isdigit()]
    assert len(numbered) == 10 and len(llm.prompts) == 10
    # Ana (nota 80) ties for the top; the two left over are the lowest scores, 71 and 70.
    assert out.getvalue().endswith("Demais e-mails novos: 2 (estudos 2).\n")


def test_without_priority_mail_only_the_count_is_shown(tmp_path):
    _setup_day(tmp_path)
    day = load_day(TODAY, tmp_path)
    day["emails"][0].update(nota=20, etiqueta="propaganda")
    save_day(day, tmp_path)
    out, llm = io.StringIO(), FakeLLM()
    assert _run(tmp_path, llm=llm, out=out) == 0
    assert out.getvalue() == ("Nenhum e-mail novo identificado como prioridade.\n"
                              "Demais e-mails novos: 1 (propaganda 1).\n")
    assert llm.prompts == []


def test_description_is_one_clean_line(tmp_path):
    _setup_day(tmp_path)
    out = io.StringIO()
    _run(tmp_path, llm=FakeLLM(chunks=("**Pede**", "\n\n", " resposta *hoje*.\n")), out=out)
    assert out.getvalue().splitlines()[2] == "   Pede resposta hoje."


def test_empty_description_is_marked(tmp_path):
    _setup_day(tmp_path)
    out = io.StringIO()
    _run(tmp_path, llm=FakeLLM(chunks=("  \n",)), out=out)
    assert out.getvalue().splitlines()[2] == "   (sem descrição)"


def test_description_prompt_carries_the_mail(tmp_path):
    _setup_day(tmp_path)
    llm = FakeLLM()
    _run(tmp_path, llm=llm)
    assert "Reunião" in llm.prompts[0] and "ana@x.com" in llm.prompts[0]


def test_default_account_is_todas(tmp_path):
    _setup_day(tmp_path)
    _run(tmp_path)
    assert "todas" in load_day(TODAY, tmp_path)["resumos"]


def test_single_account_summary_saved_under_alias(tmp_path):
    _setup_day(tmp_path)
    _run(tmp_path, ["--conta", "P"])
    assert set(load_day(TODAY, tmp_path)["resumos"]) == {"P"}


def test_rereads_day_before_saving(tmp_path):
    _setup_day(tmp_path)

    def other_process_writes():
        d = load_day(TODAY, tmp_path)
        d["resumos"]["P"] = {"texto": "outro", "gerado_em": "x"}
        save_day(d, tmp_path)

    _run(tmp_path, ["--conta", "todas"], llm=FakeLLM(on_stream=other_process_writes))
    resumos = load_day(TODAY, tmp_path)["resumos"]
    assert resumos["P"] == {"texto": "outro", "gerado_em": "x"}
    assert "todas" in resumos


def test_no_day_returns_2(tmp_path, capsys):
    assert _run(tmp_path) == 2
    assert "Nenhuma leitura disponível. Clique em Atualizar." in capsys.readouterr().err


def test_ollama_down_returns_3(tmp_path, capsys):
    _setup_day(tmp_path)
    assert _run(tmp_path, llm=FakeLLM(fail=True)) == 3
    assert "A IA local (Ollama) não está respondendo." in capsys.readouterr().err
    assert load_day(TODAY, tmp_path)["resumos"] == {}


def test_unknown_account_returns_2(tmp_path, capsys):
    _setup_day(tmp_path)
    assert _run(tmp_path, ["--conta", "Zeta"]) == 2
    assert "Zeta" in capsys.readouterr().err


def test_summary_leaves_out_read_and_already_reported_mail(tmp_path):
    _setup_day(tmp_path)
    _extra(tmp_path, mails=[(2, "Ja lido", {"lido": True}), (3, "Novidade", {})],
           resumos={"P": {"texto": "antigo", "gerado_em": "g", "ids": ["<1@m>"]}})
    out, llm = io.StringIO(), FakeLLM()
    assert _run(tmp_path, ["--conta", "todas"], llm=llm, out=out) == 0
    text = out.getvalue()
    assert "Novidade" in text and "Reunião" not in text and "Ja lido" not in text
    assert len(llm.prompts) == 1 and "Novidade" in llm.prompts[0]
    assert load_day(TODAY, tmp_path)["resumos"]["todas"]["ids"] == ["<3@m>"]


def test_nothing_new_skips_the_ai_and_keeps_the_saved_summary(tmp_path):
    _setup_day(tmp_path)
    _extra(tmp_path, resumos={"todas": {"texto": "antigo", "gerado_em": "g", "ids": ["<1@m>"]}})
    out, llm = io.StringIO(), FakeLLM()
    assert _run(tmp_path, llm=llm, out=out) == 0
    assert llm.prompts == []
    assert "Nenhum e-mail novo" in out.getvalue()
    assert load_day(TODAY, tmp_path)["resumos"]["todas"]["texto"] == "antigo"


def test_saved_summary_keeps_the_gmail_link_of_each_listed_mail(tmp_path):
    from emailcore.view import gmail_link
    _setup_day(tmp_path)
    _extra(tmp_path, mails=[(3, "Prova amanhã", {"nota": 95}), (4, "Oferta", {"nota": 20})])
    _run(tmp_path)
    saved = load_day(TODAY, tmp_path)["resumos"]["todas"]
    assert saved["itens"] == [{"n": 1, "link": gmail_link("p@gmail.com", "<3@m>")},
                              {"n": 2, "link": gmail_link("p@gmail.com", "<1@m>")}]
