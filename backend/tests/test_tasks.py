from datetime import datetime, date

import pytest

import tasks

NOW = datetime(2026, 12, 11, 20, 0)


def test_create_defaults():
    t = tasks.create(title="  Ler sobre Kerberos ")
    assert t["title"] == "Ler sobre Kerberos"
    assert (t["priority"], t["remind"], t["status"]) == ("none", 0, "open")
    assert t["repeat"] == {"kind": "none", "days": []}
    assert t["gcal"]["dirty"] is True and t["gcal"]["event_id"] == ""


def test_blank_title_and_time_without_date_are_invalid():
    with pytest.raises(tasks.Invalid):
        tasks.create(title="   ")
    with pytest.raises(tasks.Invalid):
        tasks.create(title="x", time="10:00")


def test_repeat_without_date_starts_today():
    t = tasks.create(title="x", repeat={"kind": "daily", "days": []})
    assert t["date"] == date.today().isoformat() and t["series_start"] == t["date"]


def test_weekdays_start_is_normalized():
    t = tasks.create(title="x", date="2026-12-11", repeat={"kind": "weekdays", "days": [0]})
    assert t["date"] == t["series_start"] == "2026-12-14"


def test_update_can_turn_reminder_off():
    t = tasks.create(title="x", date="2026-12-11", time="18:00")
    assert tasks.update(t["id"], remind=None)["remind"] is None


def test_complete_single_and_reopen():
    t = tasks.create(title="x", date="2026-12-11")
    done = tasks.complete(t["id"], now=NOW)
    assert done["status"] == "done" and done["done_at"]
    assert tasks.reopen(t["id"])["status"] == "open"


def test_complete_recurring_advances_without_dirty():
    t = tasks.create(title="Remédio", date="2026-12-11", time="21:00", repeat={"kind": "daily", "days": []})
    tasks.mark_synced(t["id"], t["gcal"]["rev"], "ev1")
    c = tasks.complete(t["id"], now=NOW)
    assert (c["status"], c["date"], c["series_start"]) == ("open", "2026-12-12", "2026-12-11")
    assert c["gcal"]["dirty"] is False


def test_snooze_modes():
    t = tasks.create(title="x", date="2026-12-10", time="20:00")
    assert tasks.snooze(t["id"], "10m", now=NOW)["due_override"] == "2026-12-11T20:10"
    assert tasks.snooze(t["id"], "tomorrow", now=datetime(2026, 12, 11, 8, 0))["due_override"] == "2026-12-12T20:00"
    d = tasks.create(title="y", date="2026-12-10")
    assert tasks.snooze(d["id"], "tomorrow", now=NOW)["due_override"] == "2026-12-12T09:00"


def test_reminder_rearms_after_edit():
    t = tasks.create(title="x", date="2026-12-11", time="18:00")
    [due] = tasks.due_reminders(NOW)
    tasks.mark_notified(t["id"], "2026-12-11T18:00")
    assert tasks.due_reminders(NOW) == []
    tasks.update(t["id"], time="19:00")
    assert [x["id"] for x in tasks.due_reminders(NOW)] == [t["id"]]


def test_delete_with_event_leaves_tombstone():
    t = tasks.create(title="x", date="2026-12-11")
    tasks.mark_synced(t["id"], t["gcal"]["rev"], "ev9")
    tasks.delete(t["id"])
    assert tasks.pending_deletes() == ["ev9"]
    tasks.ack_delete("ev9")
    assert tasks.pending_deletes() == []


def test_stale_rev_keeps_dirty():
    t = tasks.create(title="x", date="2026-12-11")
    rev = t["gcal"]["rev"]
    tasks.update(t["id"], title="y")
    tasks.mark_synced(t["id"], rev, "ev1")
    assert tasks.get(t["id"])["gcal"] == {"event_id": "ev1", "dirty": True, "rev": rev + 1}


def test_mark_synced_on_deleted_task_queues_event_delete():
    t = tasks.create(title="x", date="2026-12-11")
    tasks.delete(t["id"])
    tasks.mark_synced(t["id"], 1, "ev-late")
    assert tasks.pending_deletes() == ["ev-late"]


def test_corrupt_file_reads_as_empty():
    tasks.TASKS_FILE.write_text("{not json", encoding="utf-8")
    assert tasks.list_view(NOW) == {"tasks": [], "counts": {"overdue": 0}}


def test_clear_done_and_sorting():
    tasks.create(title="tarde", date="2026-12-11", time="21:00", priority="high")
    tasks.create(title="cedo", date="2026-12-11", time="20:30")
    tasks.create(title="ontem", date="2026-12-10")
    tasks.complete(tasks.create(title="feita")["id"], now=NOW)
    view = tasks.list_view(datetime(2026, 12, 11, 12, 0))
    assert [t["title"] for t in view["tasks"]] == ["ontem", "tarde", "cedo", "feita"]
    assert [t["group"] for t in view["tasks"]] == ["overdue", "today", "today", "done"]
    assert view["counts"]["overdue"] == 1
    assert tasks.clear_done() == 1 and len(tasks.list_view()["tasks"]) == 3


def test_file_with_bad_encoding_reads_as_empty_and_is_kept_aside():
    tasks.TASKS_FILE.write_bytes(b'{"tasks": {"a": {"title": "Revis\xe3o"}}}')
    assert tasks.list_view(NOW)["tasks"] == []
    tasks.create(title="nova")
    bad = tasks.TASKS_FILE.with_name("tasks.json.bad")
    assert bad.read_bytes().startswith(b'{"tasks"')


def test_file_with_wrong_shape_reads_as_empty():
    tasks.TASKS_FILE.write_text('{"tasks": [], "gcal_deletes": {}}', encoding="utf-8")
    assert tasks.list_view(NOW) == {"tasks": [], "counts": {"overdue": 0}}
    assert tasks.pending_deletes() == []


def test_broken_record_is_skipped_and_good_ones_kept():
    good = tasks.create(title="boa")
    import json
    data = json.loads(tasks.TASKS_FILE.read_text(encoding="utf-8"))
    data["tasks"]["zz"] = {"title": "sem campos"}
    tasks.TASKS_FILE.write_text(json.dumps(data), encoding="utf-8")
    assert [t["id"] for t in tasks.list_view(NOW)["tasks"]] == [good["id"]]
    assert tasks.TASKS_FILE.with_name("tasks.json.bad").exists()
