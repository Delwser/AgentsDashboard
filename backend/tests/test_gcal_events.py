from datetime import date, datetime

import gcal_events as g
import tasks


def T(**kw):
    base = {"id": "a1", "title": "Scan nmap", "note": "", "date": "2026-12-11", "time": "18:00",
            "repeat": {"kind": "none", "days": []}, "remind": 60, "priority": "high",
            "status": "open", "due_override": "", "series_start": ""}
    base.update(kw)
    return base


def test_rrules():
    s = date(2026, 12, 11)
    assert g.rrule({"kind": "daily", "days": []}, s) == "RRULE:FREQ=DAILY"
    assert g.rrule({"kind": "weekdays", "days": [3, 0]}, s) == "RRULE:FREQ=WEEKLY;BYDAY=MO,TH"
    assert g.rrule({"kind": "weekly", "days": []}, s) == "RRULE:FREQ=WEEKLY"
    assert g.rrule({"kind": "monthly", "days": []}, s) == "RRULE:FREQ=MONTHLY;BYMONTHDAY=11"
    assert g.rrule({"kind": "monthly", "days": []}, date(2027, 1, 31)) == "RRULE:FREQ=MONTHLY;BYMONTHDAY=28,29,30,31;BYSETPOS=-1"
    assert g.rrule({"kind": "monthly", "days": []}, date(2027, 4, 30)) == "RRULE:FREQ=MONTHLY;BYMONTHDAY=28,29,30;BYSETPOS=-1"
    assert g.rrule({"kind": "none", "days": []}, s) is None


def test_timed_body():
    b = g.event_body(T())
    assert b["start"] == {"dateTime": "2026-12-11T18:00:00", "timeZone": "America/Sao_Paulo"}
    assert b["end"] == {"dateTime": "2026-12-11T18:30:00", "timeZone": "America/Sao_Paulo"}
    assert b["reminders"] == {"useDefault": False, "overrides": [{"method": "popup", "minutes": 60}]}
    assert b["colorId"] == "11" and b["description"] == "Criada pelo AgentsDashboard"
    assert b["summary"] == "Scan nmap" and b["extendedProperties"] == {"private": {"task_id": "a1"}}
    assert "recurrence" not in b


def test_note_goes_before_footer():
    assert g.event_body(T(note="Rede do lab"))["description"] == "Rede do lab\n\nCriada pelo AgentsDashboard"


def test_all_day_and_no_reminder():
    b = g.event_body(T(time="", remind=None, priority="none"))
    assert b["start"] == {"date": "2026-12-11"} and b["end"] == {"date": "2026-12-12"}
    assert b["reminders"] == {"useDefault": False, "overrides": []} and "colorId" not in b
    assert g.event_body(T(time="", remind=0))["reminders"] == {"useDefault": True}


def test_recurring_keeps_series_start_and_single_uses_snooze():
    b = g.event_body(T(date="2026-12-12", series_start="2026-12-11", repeat={"kind": "daily", "days": []}))
    assert b["start"]["dateTime"] == "2026-12-11T18:00:00" and b["recurrence"] == ["RRULE:FREQ=DAILY"]
    assert g.event_body(T(due_override="2026-12-11T19:10"))["start"]["dateTime"] == "2026-12-11T19:10:00"


def test_template_url():
    u = g.template_url(T(repeat={"kind": "daily", "days": []}, series_start="2026-12-11"))
    assert u.startswith("https://calendar.google.com/calendar/render?")
    assert "action=TEMPLATE" in u and "dates=20261211T180000%2F20261211T183000" in u
    assert "ctz=America%2FSao_Paulo" in u and "recur=RRULE%3AFREQ%3DDAILY" in u
    assert "dates=20261211%2F20261212" in g.template_url(T(time=""))
    assert g.template_url(T(date="", time="")) == ""
    assert not g.should_have_event(T(status="done")) and not g.should_have_event(T(date="", time=""))
    assert g.should_have_event(T())


def test_list_view_carries_template_url():
    tasks.create(title="x", date="2026-12-11", time="18:00")
    [item] = tasks.list_view(datetime(2026, 12, 11, 12, 0))["tasks"]
    assert item["gcal_url"].startswith("https://calendar.google.com/calendar/render?")
