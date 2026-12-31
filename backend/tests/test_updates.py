"""Asking GitHub, once a day, whether there is a newer version."""
import http.client
import socket
import ssl
import urllib.error

import pytest
from fastapi.testclient import TestClient

import main
import paths
import program
import updates
from version import VERSION

c = TestClient(main.app, base_url="http://localhost")
DAY = 86400
PAGE = "https://github.com/Delwser/AgentsDashboard/releases/tag/v99.0.0"


@pytest.fixture(autouse=True)
def installed(monkeypatch):
    monkeypatch.setattr(paths, "PROGRAM", True)


class GitHub:
    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.asked = answer or {"tag_name": "v99.0.0", "html_url": PAGE}, error, 0

    def __call__(self):
        self.asked += 1
        if self.error:
            raise self.error
        return self.answer


def shown():
    return c.get("/api/app").json()["update"]


@pytest.mark.parametrize("tag,current,expected", [
    ("2.10.0", "2.9.0", True), ("v2.1.1", "2.1.0", True), ("3.0.0", "2.9.9", True), ("v2.1.0", "2.1.0", False),
    ("2.0.9", "2.1.0", False), ("", "2.1.0", False), ("nightly", "2.1.0", False), ("v3", "2.1.0", False),
    ("3.0.0-beta", "2.1.0", False), ("9" * 5000 + ".0.0", "2.1.0", False), (None, "2.1.0", False), ("٣.0.0", "2.1.0", False),
])
def test_newer(tag, current, expected):
    assert updates.newer(tag, current) is expected


def test_new_version_is_shown():
    assert shown() is None
    updates.check(DAY * 10, GitHub())
    assert shown() == {"version": "99.0.0", "url": PAGE}


def test_asks_once_a_day_even_after_reopening():
    g = GitHub()
    for hour in range(0, 49):
        updates.check(DAY * 10 + hour * 3600, g)
    assert g.asked == 3


def test_clock_that_went_back_does_not_stop_it():
    updates.check(DAY * 1000, GitHub())
    g = GitHub()
    updates.check(DAY * 10, g)
    assert g.asked == 1


@pytest.mark.parametrize("error", [urllib.error.HTTPError("u", 404, "Not Found", {}, None), ValueError("json"),
                                   urllib.error.URLError("sem internet"), TimeoutError()])
def test_failures_are_silent(error, capsys):
    updates.check(DAY * 10, GitHub(error=error))
    assert shown() is None and capsys.readouterr().out == ""


def test_without_internet_tries_again_later_the_same_day():
    updates.check(DAY * 10, GitHub(error=urllib.error.URLError("sem internet")))
    updates.check(DAY * 10 + 3600, GitHub())
    assert shown()


@pytest.mark.parametrize("answer", [[], {"tag_name": "v99.0.0"}, {"tag_name": 5, "html_url": PAGE}, {"x": 1},
                                    {"tag_name": "v99.0.0", "html_url": "https://evil.example/AgentsDashboard/"},
                                    {"tag_name": "v99.0.0", "html_url": "https://github.com/Delwser/AgentsDashboard.evil/x"},
                                    {"tag_name": "v99.0.0", "html_url": "javascript:alert(1)"}])
def test_strange_answers_show_nothing(answer):
    g = GitHub()
    g.answer = answer
    updates.check(DAY * 10, g)
    assert shown() is None


def test_after_updating_the_notice_goes_away(monkeypatch):
    updates.check(DAY * 10, GitHub({"tag_name": "v" + VERSION, "html_url": PAGE}))
    assert shown() is None


def test_turned_off_or_in_browser_mode_never_asks(monkeypatch):
    updates.check(DAY * 10, GitHub())
    program.update_settings(check_updates=False)
    g = GitHub()
    updates.check(DAY * 20, g)
    assert g.asked == 0 and shown() is None
    program.update_settings(check_updates=True)
    monkeypatch.setattr(paths, "PROGRAM", False)
    updates.check(DAY * 20, g)
    assert g.asked == 0 and shown() is None


def test_request_carries_nothing_about_the_person(monkeypatch):
    sent = []

    class Answer:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def read(self, limit):
            return b'{"tag_name": "v1.0.0"}'
    monkeypatch.setattr(updates.net, "urlopen", lambda *a, **k: sent.append((a, k)) or Answer())
    assert updates._ask_github() == {"tag_name": "v1.0.0"}
    assert sent == [(("https://api.github.com/repos/Delwser/AgentsDashboard/releases/latest",), {"timeout": 10})]


# ─── "Verificar agora" ────────────────────────────────────────────────────────

def now(monkeypatch, github):
    monkeypatch.setattr(updates, "_ask_github", github)
    return c.post("/api/app/update/check").json()


def test_button_finds_a_new_version_even_with_the_daily_check_off(monkeypatch):
    program.update_settings(check_updates=False)
    assert now(monkeypatch, GitHub()) == {"state": "new", "version": "99.0.0", "url": PAGE, "error": None}
    assert shown() is None  # the notice stays off
    program.update_settings(check_updates=True)
    assert shown() == {"version": "99.0.0", "url": PAGE}


def test_button_asks_every_time(monkeypatch):
    g = GitHub()
    now(monkeypatch, g)
    now(monkeypatch, g)
    assert g.asked == 2


def test_button_says_it_is_the_latest(monkeypatch):
    got = now(monkeypatch, GitHub({"tag_name": "v" + VERSION, "html_url": PAGE}))
    assert got["state"] == "latest" and got["version"] == VERSION and got["error"] is None


def http_error(code, **headers):
    return urllib.error.HTTPError("u", code, "x", headers, None)


@pytest.mark.parametrize("error,said", [
    (urllib.error.URLError(socket.gaierror()), "internet"), (TimeoutError(), "demorou"),
    (urllib.error.URLError(ssl.SSLCertVerificationError("x")), "certificado"), (ConnectionResetError(), "derrubada"),
    (http_error(403), "bloqueou"), (http_error(403, **{"X-RateLimit-Remaining": "0"}), "uma hora"), (http_error(404), "nenhuma versão"),
    (http_error(503), "não respondeu"), (ValueError("json"), "não entendeu"), (http.client.IncompleteRead(b""), "não entendeu")])
def test_button_says_why_it_could_not_ask(monkeypatch, error, said):
    updates.check(DAY * 10, GitHub())
    got = now(monkeypatch, GitHub(error=error))
    assert got["state"] == "error" and said in got["error"]
    assert shown()  # what was already known is not forgotten


def test_button_in_browser_mode_answers_but_saves_nothing(monkeypatch):
    monkeypatch.setattr(paths, "PROGRAM", False)
    assert now(monkeypatch, GitHub())["state"] == "new" and not program.SETTINGS_FILE.exists()
