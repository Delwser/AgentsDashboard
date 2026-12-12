from datetime import datetime, date

import task_rules as r


def T(**kw):
    base = {"date": "", "time": "", "repeat": {"kind": "none", "days": []}, "remind": 0,
            "status": "open", "due_override": "", "series_start": ""}
    base.update(kw)
    return base


NOW = datetime(2026, 12, 11, 20, 0)  # a Friday
DAILY = {"kind": "daily", "days": []}


def test_daily_completed_early_goes_to_tomorrow():
    t = T(date="2026-12-11", time="21:00", repeat=DAILY, series_start="2026-12-01")
    assert r.next_occurrence(t, NOW) == ("2026-12-12", "21:00")


def test_daily_overdue_five_days_jumps_to_today_in_one_step():
    t = T(date="2026-12-06", time="21:00", repeat=DAILY, series_start="2026-12-01")
    assert r.next_occurrence(t, datetime(2026, 12, 11, 10, 0)) == ("2026-12-11", "21:00")
    assert r.next_occurrence(t, datetime(2026, 12, 11, 22, 0)) == ("2026-12-12", "21:00")


def test_all_day_daily_overdue_jumps_to_today_and_today_to_tomorrow():
    assert r.next_occurrence(T(date="2026-12-08", repeat=DAILY, series_start="2026-12-08"), NOW) == ("2026-12-11", "")
    assert r.next_occurrence(T(date="2026-12-11", repeat=DAILY, series_start="2026-12-08"), NOW) == ("2026-12-12", "")


def test_weekdays_mon_thu():
    rep = {"kind": "weekdays", "days": [0, 3]}
    t = T(date="2026-12-10", time="09:00", repeat=rep, series_start="2026-12-10")
    assert r.next_occurrence(t, datetime(2026, 12, 10, 10, 0)) == ("2026-12-14", "09:00")


def test_weekly_keeps_weekday_of_series_start():
    t = T(date="2026-12-11", time="08:00", repeat={"kind": "weekly", "days": []}, series_start="2026-12-11")
    assert r.next_occurrence(t, datetime(2026, 12, 11, 9, 0)) == ("2026-12-18", "08:00")


def test_monthly_31_clamps_to_month_end_then_returns_to_31():
    rep = {"kind": "monthly", "days": []}
    t = T(date="2027-01-31", time="10:00", repeat=rep, series_start="2027-01-31")
    assert r.next_occurrence(t, datetime(2027, 1, 31, 12, 0)) == ("2027-02-28", "10:00")
    t["date"] = "2027-02-28"
    assert r.next_occurrence(t, datetime(2027, 2, 28, 12, 0)) == ("2027-03-31", "10:00")


def test_monthly_29_on_leap_year():
    t = T(date="2028-01-29", time="10:00", repeat={"kind": "monthly", "days": []}, series_start="2028-01-29")
    assert r.next_occurrence(t, datetime(2028, 1, 29, 12, 0)) == ("2028-02-29", "10:00")


def test_next_occurrence_ignores_snooze_and_uses_rule():
    t = T(date="2026-12-11", time="21:00", repeat=DAILY, series_start="2026-12-01",
          due_override="2026-12-11T23:30")
    assert r.next_occurrence(t, NOW) == ("2026-12-12", "21:00")


def test_groups():
    now = datetime(2026, 12, 11, 14, 31)
    assert r.group_of(T(date="2026-12-11", time="14:30"), now) == "overdue"
    assert r.group_of(T(date="2026-12-11", time="18:00"), now) == "today"
    assert r.group_of(T(date="2026-12-11"), datetime(2026, 12, 11, 23, 0)) == "today"
    assert r.group_of(T(date="2026-12-10"), now) == "overdue"
    assert r.group_of(T(date="2026-12-12", time="09:00"), now) == "tomorrow"
    assert r.group_of(T(date="2026-12-15"), now) == "upcoming"
    assert r.group_of(T(), now) == "nodate"
    assert r.group_of(T(date="2026-12-10", status="done"), now) == "done"
    assert r.group_of(T(date="2026-12-10", time="20:00", due_override="2026-12-11T15:00"), now) == "today"


def test_remind_at():
    assert r.remind_at(T(date="2026-12-11", time="18:00", remind=60)) == datetime(2026, 12, 11, 17, 0)
    assert r.remind_at(T(date="2026-12-11", remind=0)) == datetime(2026, 12, 11, 9, 0)
    assert r.remind_at(T(date="2026-12-11", remind=1440)) == datetime(2026, 12, 10, 9, 0)
    assert r.remind_at(T(date="2026-12-11", time="18:00", remind=None)) is None
    assert r.remind_at(T(time="", remind=0)) is None
    assert r.remind_at(T(date="2026-12-11", time="18:00", remind=60, due_override="2026-12-11T15:10")) == datetime(2026, 12, 11, 15, 10)
    assert r.remind_at(T(date="2026-12-11", time="18:00", status="done")) is None


def test_occurrence_key_changes_with_date_time_and_snooze():
    assert r.occurrence_key(T(date="2026-12-11", time="18:00")) == "2026-12-11T18:00"
    assert r.occurrence_key(T(date="2026-12-11")) == "2026-12-11Tdia"
    assert r.occurrence_key(T(date="2026-12-11", due_override="2026-12-11T19:00")) == "2026-12-11T19:00"
    assert r.occurrence_key(T()) == ""


def test_first_on_or_after_normalizes_weekdays_start():
    rep = {"kind": "weekdays", "days": [0]}
    assert r.first_on_or_after(rep, date(2026, 12, 11), date(2026, 12, 11)) == date(2026, 12, 14)
