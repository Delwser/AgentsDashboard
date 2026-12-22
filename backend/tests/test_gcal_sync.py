import pytest

import gcal_sync as s
import tasks


class Fake:
    def __init__(self, on_upsert=None, fail=None):
        self.calls, self.on_upsert, self.fail, self.n = [], on_upsert, fail, 0

    def create_calendar(self, name, tz):
        self.calls.append(("cal", name))
        return "cal1"

    def upsert_event(self, cal, eid, body):
        if self.fail:
            raise self.fail
        self.calls.append(("up", eid, body["summary"]))
        if self.on_upsert:
            self.on_upsert()
        self.n += 1
        return eid or f"ev{self.n}"

    def delete_event(self, cal, eid):
        self.calls.append(("del", eid))

    def delete_calendar(self, cal):
        self.calls.append(("delcal", cal))


def test_creates_calendar_once_and_uploads_dated_tasks_only():
    a = tasks.create(title="Com data", date="2026-12-11")
    tasks.create(title="Sem data")
    f = Fake()
    s.sync_once(f)
    s.sync_once(f)
    assert f.calls == [("cal", "Tarefas do painel"), ("up", "", "Com data")]
    assert tasks.get(a["id"])["gcal"]["event_id"] == "ev1" and tasks.pending_sync() == []


def test_edit_updates_the_same_event():
    a = tasks.create(title="x", date="2026-12-11")
    f = Fake()
    s.sync_once(f)
    tasks.update(a["id"], title="y")
    s.sync_once(f)
    assert f.calls[-1] == ("up", "ev1", "y")


def test_completed_single_task_removes_event():
    a = tasks.create(title="x", date="2026-12-11")
    f = Fake()
    s.sync_once(f)
    tasks.complete(a["id"])
    s.sync_once(f)
    assert f.calls[-1] == ("del", "ev1") and tasks.get(a["id"])["gcal"]["event_id"] == ""


def test_deleted_task_event_is_removed():
    a = tasks.create(title="x", date="2026-12-11")
    f = Fake()
    s.sync_once(f)
    tasks.delete(a["id"])
    s.sync_once(f)
    assert f.calls[-1] == ("del", "ev1") and tasks.pending_deletes() == []


def test_edit_during_upload_stays_dirty():
    a = tasks.create(title="x", date="2026-12-11")
    s.sync_once(Fake(on_upsert=lambda: tasks.update(a["id"], title="y")))
    assert [t["id"] for t in tasks.pending_sync()] == [a["id"]]


def test_delete_during_upload_queues_event_delete():
    a = tasks.create(title="x", date="2026-12-11")
    s.sync_once(Fake(on_upsert=lambda: tasks.delete(a["id"])))
    assert tasks.pending_deletes() == ["ev1"]


def test_offline_keeps_everything_pending():
    tasks.create(title="x", date="2026-12-11")
    with pytest.raises(s.Offline):
        s.sync_once(Fake(fail=s.Offline()))
    assert len(tasks.pending_sync()) == 1


def test_enable_marks_all_dirty_and_clear_forgets_events():
    a = tasks.create(title="x", date="2026-12-11")
    f = Fake()
    s.sync_once(f)
    s.set_enabled(True)
    assert len(tasks.pending_sync()) == 1
    s.clear_calendar(f)
    assert ("delcal", "cal1") in f.calls and tasks.get(a["id"])["gcal"]["event_id"] == ""
    assert s.status()["enabled"] is False


def test_status_states():
    assert s.status()["state"] == "no_client"
    s.CLIENT_FILE.write_text("{}", encoding="utf-8")
    assert s.status()["state"] == "disconnected"
    s.TOKEN_FILE.write_text("{}", encoding="utf-8")
    assert s.status()["state"] == "off"
    s.set_enabled(True)
    tasks.create(title="x", date="2026-12-11")
    st = s.status()
    assert (st["state"], st["pending"], st["enabled"]) == ("syncing", 1, True)
    assert "token" not in str(st).lower()


def test_connect_without_client_file_is_refused():
    with pytest.raises(s.Invalid):
        s.start_connect()


def test_status_says_where_the_credentials_file_goes(monkeypatch):
    import paths
    assert s.status()["client_file"] == "backend/google_client.json"
    assert s.status()["guide"] == "docs/google-agenda.md"
    monkeypatch.setattr(paths, "PROGRAM", True)
    assert s.status()["client_file"] == str(s.CLIENT_FILE)
    assert s.status()["guide"] == "https://github.com/Delwser/AgentsDashboard/blob/main/docs/google-agenda.md"


def test_gcal_routes_without_login():
    from fastapi.testclient import TestClient
    import main
    c = TestClient(main.app, base_url="http://localhost")
    assert c.get("/api/gcal").json()["state"] == "no_client"
    assert c.put("/api/gcal", json={"enabled": True}).status_code == 409
    assert c.post("/api/gcal/connect").status_code == 400
    r = c.post("/api/gcal/clear")
    assert r.status_code == 200 and r.json()["enabled"] is False


def test_bad_config_file_reads_as_defaults():
    s.CONFIG_FILE.write_bytes(b"[1, 2]")
    assert s.status()["enabled"] is False
    s.CONFIG_FILE.write_bytes(b'{"enabled": "\xff"}')
    assert s.status()["enabled"] is False


def test_sync_step_survives_any_error(monkeypatch):
    import asyncio

    def boom():
        raise RuntimeError("disco cheio")
    monkeypatch.setattr(s, "_load_config", boom)
    delay = asyncio.run(s._sync_step(0))
    assert delay >= 30 and "disco cheio" in s._runtime["error"]
