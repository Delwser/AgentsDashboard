from fastapi.testclient import TestClient

import main

c = TestClient(main.app, base_url="http://localhost")


def test_cross_site_post_is_refused():
    r = c.post("/api/gcal/clear", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_cross_site_fetch_without_origin_is_refused():
    r = c.post("/api/gcal/connect", headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403


def test_same_origin_post_is_allowed():
    r = c.post("/api/tasks", json={"title": "x"}, headers={"Origin": "http://localhost:51555", "Sec-Fetch-Site": "same-origin"})
    assert r.status_code == 201


def test_reads_from_other_origins_still_work():
    # the Chrome extension polls the status with its own origin
    assert c.get("/api/status", headers={"Origin": "chrome-extension://abc"}).status_code == 200
