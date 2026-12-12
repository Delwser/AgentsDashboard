from fastapi.testclient import TestClient

import main

c = TestClient(main.app, base_url="http://localhost")


def test_task_crud_flow():
    r = c.post("/api/tasks", json={"title": "Scan nmap", "date": "2026-12-11", "time": "14:30", "priority": "medium"})
    assert r.status_code == 201
    tid = r.json()["id"]
    assert c.patch(f"/api/tasks/{tid}", json={"remind": None}).json()["remind"] is None
    assert c.post(f"/api/tasks/{tid}/snooze", json={"mode": "1h"}).json()["due_override"]
    assert c.post(f"/api/tasks/{tid}/complete").json()["status"] == "done"
    assert c.post(f"/api/tasks/{tid}/reopen").json()["status"] == "open"
    assert c.post(f"/api/tasks/{tid}/complete").json()["status"] == "done"
    assert c.delete("/api/tasks/done").json() == {"removed": 1}
    assert c.get("/api/tasks").json()["tasks"] == []


def test_patch_repeat_and_delete():
    tid = c.post("/api/tasks", json={"title": "x"}).json()["id"]
    t = c.patch(f"/api/tasks/{tid}", json={"repeat": {"kind": "weekdays", "days": [0, 3]}, "date": "2026-12-11"}).json()
    assert t["repeat"] == {"kind": "weekdays", "days": [0, 3]} and t["date"] == "2026-12-14"
    assert c.delete(f"/api/tasks/{tid}").status_code == 204


def test_errors():
    assert c.post("/api/tasks", json={"title": ""}).status_code == 422
    assert c.post("/api/tasks", json={"title": "x", "time": "10:00"}).status_code == 400
    assert c.delete("/api/tasks/nope").status_code == 404
    assert c.post("/api/tasks/nope/snooze", json={"mode": "2h"}).status_code == 422
