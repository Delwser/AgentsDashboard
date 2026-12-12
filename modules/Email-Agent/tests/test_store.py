from datetime import date, datetime

from emailcore.store import (mail_key, reported_ids, day_path, day_was_read, known_scores, latest_day, load_day,
                             new_day, purge_old, save_day)


def _write_day(base, d, emails=(), contas=()):
    day = new_day(d, datetime(d.year, d.month, d.day, 8, 0, 0))
    day["emails"] = list(emails)
    day["contas"] = list(contas)
    save_day(day, base)
    return day


def test_day_path(tmp_path):
    p = day_path(date(2026, 12, 7), tmp_path)
    assert p == tmp_path / "dados" / "2026-12-07.json"


def test_new_day_skeleton():
    day = new_day(date(2026, 12, 7), datetime(2026, 12, 7, 8, 1, 10))
    assert day == {"versao": 1, "data": "2026-12-07", "inicio": "2026-12-07T08:01:10",
                   "fim": None, "ia": False, "contas": [], "emails": [], "resumos": {}}


def test_save_and_load_day(tmp_path):
    day = _write_day(tmp_path, date(2026, 12, 7))
    assert load_day(date(2026, 12, 7), tmp_path) == day
    assert load_day(date(2026, 12, 6), tmp_path) is None


def test_latest_day_picks_newest_and_skips_corrupt_and_foreign_files(tmp_path):
    good = _write_day(tmp_path, date(2026, 12, 5))
    (tmp_path / "dados" / "2026-12-06.json").write_text("{quebrado", encoding="utf-8")
    (tmp_path / "dados" / "notas.json").write_text("{}", encoding="utf-8")
    assert latest_day(tmp_path) == good


def test_latest_day_none_when_empty(tmp_path):
    assert latest_day(tmp_path) is None


def test_purge_old_deletes_7_days_or_older(tmp_path):
    for d in (date(2026, 11, 29), date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 7)):
        _write_day(tmp_path, d)
    (tmp_path / "dados" / "notas.json").write_text("{}", encoding="utf-8")
    removed = purge_old(date(2026, 12, 7), 7, tmp_path)
    assert sorted(p.name for p in removed) == ["2026-11-29.json", "2026-11-30.json"]
    left = sorted(p.name for p in (tmp_path / "dados").iterdir())
    assert left == ["2026-12-01.json", "2026-12-07.json", "notas.json"]


def test_known_scores_newest_wins_and_ignores_null(tmp_path):
    _write_day(tmp_path, date(2026, 12, 5), emails=[
        {"message_id": "<a>", "nota": 10, "etiqueta": "outros"},
        {"message_id": "<b>", "nota": 50, "etiqueta": "pessoal"},
    ])
    _write_day(tmp_path, date(2026, 12, 6), emails=[
        {"message_id": "<a>", "nota": 90, "etiqueta": "trabalho"},
        {"message_id": "<b>", "nota": None, "etiqueta": None},
        {"message_id": None, "nota": 70, "etiqueta": "outros"},
    ])
    scores = known_scores(tmp_path)
    assert scores == {"<a>": {"nota": 90, "etiqueta": "trabalho"},
                      "<b>": {"nota": 50, "etiqueta": "pessoal"}}


def test_day_was_read():
    assert day_was_read(None) is False
    assert day_was_read({"contas": [{"status": "erro"}]}) is False
    assert day_was_read({"contas": [{"status": "erro"}, {"status": "ok"}]}) is True


def test_reported_ids_gathers_every_saved_summary(tmp_path):
    d1 = new_day(date(2026, 12, 6), datetime(2026, 12, 6, 8))
    d1["resumos"] = {"todas": {"texto": "t", "gerado_em": "g", "ids": ["<1@m>"]}}
    d2 = new_day(date(2026, 12, 7), datetime(2026, 12, 7, 8))
    d2["resumos"] = {"P": {"texto": "t", "gerado_em": "g", "ids": ["<2@m>", "P:3"]},
                     "Q": {"texto": "t", "gerado_em": "g"}}
    save_day(d1, tmp_path)
    save_day(d2, tmp_path)
    assert reported_ids(tmp_path) == {"<1@m>", "<2@m>", "P:3"}


def test_mail_key_prefers_message_id():
    assert mail_key({"id": "P:1", "message_id": "<1@m>"}) == "<1@m>"
    assert mail_key({"id": "P:1", "message_id": None}) == "P:1"
