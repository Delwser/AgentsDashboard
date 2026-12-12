from datetime import date, datetime

import pytest

import email_agent
from emailcore.config import Account, save_accounts, save_filters, save_profile
from emailcore.imap_reader import LoginError
from emailcore.llm import OllamaUnavailable
from emailcore.store import load_day, new_day, save_day

NOW = datetime(2026, 12, 7, 8, 0, 0)
TODAY = date(2026, 12, 7)


def _item(uid, de="r@x.com", assunto="oi", mid=None):
    return {"uid": str(uid), "message_id": mid or f"<{uid}@m>", "de_nome": "R", "de_email": de,
            "assunto": assunto, "data": "2026-12-06T10:00:00", "trecho": "t", "categoria": "principal"}


class FakeFetch:
    def __init__(self, boxes):
        self.boxes = boxes  # email -> list | Exception | list of (Exception|list) per attempt
        self.calls = []

    def __call__(self, email, password, n=100):
        self.calls.append((email, password, n))
        box = self.boxes[email]
        if isinstance(box, tuple):  # one outcome per attempt
            box = box[min(len([c for c in self.calls if c[0] == email]) - 1, len(box) - 1)]
        if isinstance(box, Exception):
            raise box
        return [dict(i) for i in box]


class FakeLLM:
    def __init__(self, up=True, nota=75, summary=("Resumo da IA.",), summary_down=False):
        self.up = up
        self.nota = nota
        self.scored = []
        self.summary = summary
        self.summary_down = summary_down
        self.summary_prompts = []

    def summarize(self, prompt):
        self.summary_prompts.append(prompt)
        if self.summary_down:
            raise OllamaUnavailable("fora")
        yield from self.summary

    def wait(self, timeout_s, sleep=None):
        return self.up

    def score(self, mail, profile):
        self.scored.append(mail["message_id"])
        return {"nota": self.nota, "etiqueta": "trabalho"}


ACCS = [Account("A", "a@gmail.com", "#1"), Account("B", "b@gmail.com", "#2"), Account("C", "c@gmail.com", "#3")]
PASSWORDS = {"a@gmail.com": "pa", "b@gmail.com": "pb", "c@gmail.com": "pc"}


def _run(tmp_path, argv=(), fetch=None, llm=None, passwords=PASSWORDS, sleeps=None, now=NOW):
    return email_agent.run(list(argv), base=tmp_path, now=lambda: now,
                           fetch=fetch, get_password=passwords.get, llm=llm or FakeLLM(),
                           sleep=(sleeps.append if sleeps is not None else (lambda s: None)))


@pytest.fixture
def base(tmp_path):
    save_accounts(ACCS, tmp_path)
    save_profile("me importam prazos", tmp_path)
    return tmp_path


def _boxes(**over):
    boxes = {"a@gmail.com": [_item(1)], "b@gmail.com": [_item(2)], "c@gmail.com": [_item(3)]}
    boxes.update({f"{k}@gmail.com": v for k, v in over.items()})
    return boxes


def test_reads_all_accounts_and_writes_day(base):
    fetch = FakeFetch(_boxes())
    assert _run(base, fetch=fetch) == 0
    day = load_day(TODAY, base)
    assert [c["status"] for c in day["contas"]] == ["ok", "ok", "ok"]
    assert sorted(e["id"] for e in day["emails"]) == ["A:1", "B:2", "C:3"]
    assert all(e["nota"] == 75 and e["etiqueta"] == "trabalho" for e in day["emails"])
    assert day["ia"] is True and day["fim"] is not None
    assert fetch.calls[0][2] == 100


def test_second_run_same_day_skips_without_forcar(base, capsys):
    _run(base, fetch=FakeFetch(_boxes()))
    fetch = FakeFetch(_boxes())
    assert _run(base, fetch=fetch) == 0
    assert fetch.calls == []
    assert "Já lido hoje" in capsys.readouterr().out


def test_day_with_all_accounts_failed_is_not_considered_read(base):
    bad = LoginError("Falha de login — confira a senha de app")
    _run(base, fetch=FakeFetch(_boxes(a=bad, b=bad, c=bad)))
    fetch = FakeFetch(_boxes())
    _run(base, fetch=fetch)
    assert len(fetch.calls) == 3


def test_forcar_rereads_and_keeps_summaries(base):
    _run(base, fetch=FakeFetch(_boxes()))
    day = load_day(TODAY, base)
    day["resumos"] = {"todas": {"texto": "x", "gerado_em": "g"}}
    save_day(day, base)
    fetch = FakeFetch(_boxes(a=[_item(1), _item(9)]))
    assert _run(base, ["--forcar"], fetch=fetch) == 0
    day = load_day(TODAY, base)
    assert len(fetch.calls) == 3
    assert "A:9" in {e["id"] for e in day["emails"]}
    assert day["resumos"] == {"todas": {"texto": "x", "gerado_em": "g"}}


def test_login_error_in_one_account_others_continue(base):
    fetch = FakeFetch(_boxes(b=LoginError("Falha de login — confira a senha de app")))
    assert _run(base, fetch=fetch) == 0
    contas = {c["apelido"]: c for c in load_day(TODAY, base)["contas"]}
    assert contas["A"]["status"] == "ok" and contas["C"]["status"] == "ok"
    assert contas["B"]["status"] == "erro"
    assert contas["B"]["erro"] == "Falha de login — confira a senha de app"
    assert len([c for c in fetch.calls if c[0] == "b@gmail.com"]) == 1  # no retry on login error


def test_failed_account_keeps_its_previous_emails_from_today(base):
    _run(base, fetch=FakeFetch(_boxes()))
    _run(base, ["--forcar"], fetch=FakeFetch(_boxes(b=LoginError("Falha de login — confira a senha de app"))))
    assert "B:2" in {e["id"] for e in load_day(TODAY, base)["emails"]}


def test_missing_password_marks_error(base):
    pw = {k: v for k, v in PASSWORDS.items() if k != "c@gmail.com"}
    fetch = FakeFetch(_boxes())
    _run(base, fetch=fetch, passwords=pw)
    contas = {c["apelido"]: c for c in load_day(TODAY, base)["contas"]}
    assert contas["C"]["status"] == "erro"
    assert "configurar.py" in contas["C"]["erro"]
    assert all(c[0] != "c@gmail.com" for c in fetch.calls)


def test_password_never_printed(base, capsys):
    _run(base, fetch=FakeFetch(_boxes(b=LoginError("Falha de login — confira a senha de app"))))
    out = capsys.readouterr()
    for pw in PASSWORDS.values():
        assert pw not in out.out + out.err
    raw = (base / "dados" / "2026-12-07.json").read_text(encoding="utf-8")
    assert '"pa"' not in raw and '"pb"' not in raw


def test_network_error_retries_with_backoff_until_limit(base):
    sleeps = []
    fetch = FakeFetch(_boxes(a=OSError("rede fora")))
    _run(base, fetch=fetch, sleeps=sleeps)
    assert sleeps == [5, 10, 20, 40, 80]
    assert len([c for c in fetch.calls if c[0] == "a@gmail.com"]) == 6
    contas = {c["apelido"]: c for c in load_day(TODAY, base)["contas"]}
    assert contas["A"]["status"] == "erro"


def test_network_error_recovers(base):
    sleeps = []
    fetch = FakeFetch(_boxes(a=(OSError("x"), OSError("x"), [_item(1)])))
    _run(base, fetch=fetch, sleeps=sleeps)
    assert sleeps == [5, 10]
    contas = {c["apelido"]: c for c in load_day(TODAY, base)["contas"]}
    assert contas["A"]["status"] == "ok"


def test_ollama_down_saves_emails_without_scores(base):
    llm = FakeLLM(up=False)
    assert _run(base, fetch=FakeFetch(_boxes()), llm=llm) == 0
    day = load_day(TODAY, base)
    assert day["ia"] is False
    assert all(e["nota"] is None for e in day["emails"])
    assert llm.scored == []


def test_blocked_emails_not_sent_to_llm(base):
    save_filters({"versao": 1, "limite": 60, "regras": [
        {"id": "1", "tipo": "bloqueio", "alvo": "remetente", "valor": "@spam.com", "conta": None}]}, base)
    llm = FakeLLM()
    _run(base, fetch=FakeFetch(_boxes(a=[_item(1, de="x@spam.com"), _item(4)])), llm=llm)
    assert "<1@m>" not in llm.scored and "<4@m>" in llm.scored
    blocked = next(e for e in load_day(TODAY, base)["emails"] if e["id"] == "A:1")
    assert blocked["nota"] is None


def test_known_scores_reused_only_new_sent_to_llm(base):
    old = new_day(date(2026, 12, 6), datetime(2026, 12, 6, 8))
    old["contas"] = [{"apelido": "A", "status": "ok"}]
    old["emails"] = [{"message_id": "<1@m>", "nota": 33, "etiqueta": "pessoal"}]
    save_day(old, base)
    llm = FakeLLM()
    _run(base, fetch=FakeFetch(_boxes()), llm=llm)
    assert sorted(llm.scored) == ["<2@m>", "<3@m>"]
    e1 = next(e for e in load_day(TODAY, base)["emails"] if e["id"] == "A:1")
    assert (e1["nota"], e1["etiqueta"]) == (33, "pessoal")


def test_purges_files_older_than_7_days(base):
    old = new_day(date(2026, 11, 30), datetime(2026, 11, 30, 8))
    save_day(old, base)
    _run(base, fetch=FakeFetch(_boxes()))
    assert not (base / "dados" / "2026-11-30.json").exists()


def test_reavaliar_sem_nota_does_not_touch_imap(base):
    _run(base, fetch=FakeFetch(_boxes()), llm=FakeLLM(up=False))
    day = load_day(TODAY, base)
    day["emails"][0]["nota"] = 12
    day["emails"][0]["etiqueta"] = "outros"
    save_day(day, base)
    fetch = FakeFetch(_boxes())
    llm = FakeLLM(nota=88)
    assert _run(base, ["--reavaliar", "sem-nota"], fetch=fetch, llm=llm) == 0
    assert fetch.calls == []
    assert len(llm.scored) == 2
    notas = sorted(e["nota"] for e in load_day(TODAY, base)["emails"])
    assert notas == [12, 88, 88]
    assert load_day(TODAY, base)["ia"] is True


def test_reavaliar_todas_rescores_all_unblocked(base):
    _run(base, fetch=FakeFetch(_boxes()))
    llm = FakeLLM(nota=5)
    _run(base, ["--reavaliar", "todas"], fetch=FakeFetch(_boxes()), llm=llm)
    assert len(llm.scored) == 3
    assert all(e["nota"] == 5 for e in load_day(TODAY, base)["emails"])


def test_reavaliar_without_any_day_returns_1(base, capsys):
    assert _run(base, ["--reavaliar", "todas"], fetch=FakeFetch(_boxes())) == 1


class FlakyLLM(FakeLLM):
    def score(self, mail, profile):
        if mail["message_id"] == "<2@m>":
            raise ValueError("resposta estranha do Ollama")
        return super().score(mail, profile)


def test_unexpected_scoring_error_keeps_the_run(base):
    assert _run(base, fetch=FakeFetch(_boxes()), llm=FlakyLLM()) == 0
    notas = {e["id"]: e["nota"] for e in load_day(TODAY, base)["emails"]}
    assert notas == {"A:1": 75, "B:2": None, "C:3": 75}


def test_password_lookup_error_marks_only_that_account(base):
    def get_password(email):
        if email == "b@gmail.com":
            raise RuntimeError("cofre indisponível")
        return PASSWORDS[email]

    fetch = FakeFetch(_boxes())
    assert email_agent.run([], base=base, now=lambda: NOW, fetch=fetch, get_password=get_password,
                           llm=FakeLLM(), sleep=lambda s: None) == 0
    contas = {c["apelido"]: c for c in load_day(TODAY, base)["contas"]}
    assert contas["A"]["status"] == "ok" and contas["C"]["status"] == "ok"
    assert contas["B"]["status"] == "erro"
    assert "Cofre" in contas["B"]["erro"]


def test_all_accounts_fail_returns_1(base):
    bad = LoginError("Falha de login — confira a senha de app")
    assert _run(base, fetch=FakeFetch(_boxes(a=bad, b=bad, c=bad))) == 1


def test_no_accounts_returns_1(tmp_path, capsys):
    assert _run(tmp_path, fetch=FakeFetch({})) == 1
    assert "configurar.py" in capsys.readouterr().out


def test_mail_already_read_in_gmail_is_not_scored(base):
    llm = FakeLLM()
    boxes = _boxes(a=[dict(_item(1), lido=True), _item(4)])
    assert _run(base, fetch=FakeFetch(boxes), llm=llm) == 0
    by_id = {e["id"]: e for e in load_day(TODAY, base)["emails"]}
    assert "<1@m>" not in llm.scored and "<4@m>" in llm.scored
    assert by_id["A:1"]["lido"] is True and by_id["A:1"]["nota"] is None


def test_rescore_skips_mail_already_read(base):
    for mode in ("todas", "sem-nota"):
        day = new_day(TODAY, NOW)
        day["contas"] = [{"apelido": "A", "email": "a@gmail.com", "cor": "#1", "status": "ok", "erro": None,
                          "total": 2}]
        day["emails"] = [dict(_item(1), id="A:1", conta="A", nota=None, etiqueta=None, lido=True),
                         dict(_item(2), id="A:2", conta="A", nota=None, etiqueta=None, lido=False)]
        save_day(day, base)
        llm = FakeLLM()
        assert _run(base, argv=["--reavaliar", mode], llm=llm) == 0
        assert llm.scored == ["<2@m>"]


# ─── --resumo (início avançado) ──────────────────────────────────────────────

def test_without_resumo_flag_no_summary_is_written(base):
    llm = FakeLLM()
    assert _run(base, fetch=FakeFetch(_boxes()), llm=llm) == 0
    assert llm.summary_prompts == []
    assert load_day(TODAY, base)["resumos"] == {}


def test_resumo_flag_prints_the_priority_list_after_the_reading(base, capsys):
    llm = FakeLLM(summary=("Lembrete da prova.",))
    boxes = _boxes(a=[_item(1, assunto="Prova de calculo"), dict(_item(5, assunto="Lido antes"), lido=True)])
    assert _run(base, argv=["--resumo"], fetch=FakeFetch(boxes), llm=llm) == 0
    out = capsys.readouterr().out
    assert "Prova de calculo" in out and "Lido antes" not in out
    assert out.index("Leitura concluída.") < out.index("E-mails identificados como prioridade:")
    assert "   Lembrete da prova." in out
    saved = load_day(TODAY, base)["resumos"]["todas"]
    assert "Prova de calculo" in saved["texto"]
    assert sorted(saved["ids"]) == ["<1@m>", "<2@m>", "<3@m>"]


def test_resumo_when_already_read_today_uses_the_saved_reading(base, capsys):
    fetch = FakeFetch(_boxes())
    assert _run(base, fetch=fetch) == 0
    llm = FakeLLM()
    assert _run(base, argv=["--resumo"], fetch=fetch, llm=llm) == 0
    assert len(fetch.calls) == 3  # the second run did not read Gmail again
    assert "E-mails identificados como prioridade:" in capsys.readouterr().out


def test_resumo_twice_reports_nothing_new_the_second_time(base, capsys):
    fetch = FakeFetch(_boxes())
    assert _run(base, argv=["--resumo"], fetch=fetch, llm=FakeLLM()) == 0
    capsys.readouterr()
    llm = FakeLLM()
    assert _run(base, argv=["--resumo"], fetch=fetch, llm=llm) == 0
    assert llm.summary_prompts == []
    assert "Nenhum e-mail novo" in capsys.readouterr().out


def test_resumo_with_ollama_down_still_keeps_the_reading(base, capsys):
    llm = FakeLLM(summary_down=True)
    assert _run(base, argv=["--resumo"], fetch=FakeFetch(_boxes()), llm=llm) == 0
    assert "não está respondendo" in capsys.readouterr().out
    day = load_day(TODAY, base)
    assert len(day["emails"]) == 3 and day["resumos"] == {}
