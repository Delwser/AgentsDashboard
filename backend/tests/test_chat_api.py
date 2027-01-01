"""The routes of the Conversa page. The AI is the stand-in from test_chat."""
import threading

import pytest
from conftest import wait_for
from fastapi.testclient import TestClient
from test_chat import Rig

import main
import modules
import voice

c = TestClient(main.app, base_url="http://localhost")
EVIL = {"Origin": "https://evil.example"}


@pytest.fixture
def rig(tmp_path, monkeypatch):
    r = Rig(tmp_path, monkeypatch)
    monkeypatch.setattr(main, "chat_service", r.svc)
    monkeypatch.setattr(modules, "folder", lambda module_id: tmp_path)
    r.hushed = []
    monkeypatch.setattr(main.voice_service, "cancel", lambda: r.hushed.append(1))
    yield r
    r.svc.close()


def ready():
    assert wait_for(lambda: not c.get("/api/chat").json()["busy"])
    return c.get("/api/chat").json()


ROUTES = [("get", "", None), ("post", "/send", {"text": "oi"}), ("post", "/dictate", None), ("post", "/stop", None),
          ("post", "/new", None), ("post", "/check", None), ("post", "/login", {"provider": "claude"}),
          ("put", "/config", {"speak": False}), ("post", "/ask", {"tool": "Edit", "input": {}}), ("post", "/ask/x", {"allow": True})]


@pytest.mark.parametrize("method, path, body", ROUTES)
def test_without_the_module_there_is_nothing(method, path, body, monkeypatch):
    monkeypatch.setattr(modules, "folder", lambda module_id: None)
    r = c.request(method, f"/api/chat{path}", json=body)
    assert r.status_code == 404 and r.json()["detail"] == "Instale o módulo Conversa."


@pytest.mark.parametrize("method, path, body", ROUTES)
def test_another_site_can_do_nothing(rig, method, path, body):
    for headers in (EVIL, {"Sec-Fetch-Site": "cross-site"}):
        assert c.request(method, f"/api/chat{path}", json=body, headers=headers).status_code == 403
    assert rig.snap()["messages"] == [] and rig.logins == []


def test_talking(rig, capsys):
    snap = c.post("/api/chat/send", json={"text": "  segredo-da-pessoa "}).json()
    assert snap["busy"] and snap["messages"][0]["text"] == "segredo-da-pessoa"
    assert "segredo-da-pessoa" in ready()["messages"][-1]["text"]
    out = capsys.readouterr()
    assert "segredo" not in out.out + out.err


@pytest.mark.parametrize("text", ["", "   ", "x" * 8001])
def test_text_too_short_or_long(rig, text):
    assert c.post("/api/chat/send", json={"text": text}).status_code == 422


def test_busy_and_stop(rig):
    c.post("/api/chat/send", json={"text": "trava"})
    assert c.post("/api/chat/send", json={"text": "outra"}).status_code == 409
    assert not c.post("/api/chat/stop").json()["busy"] and rig.hushed
    assert c.post("/api/chat/new").json()["messages"] == []


def test_problem_reaches_the_person(rig):
    rig.states["claude"] = "missing"
    r = c.post("/api/chat/send", json={"text": "oi"})
    assert r.status_code == 409 and "Claude Code" in r.json()["detail"]


def test_configuration(rig):
    assert c.put("/api/chat/config", json={"level": "pastas", "folders": [str(rig.proj)]}).json()["folders"] == [str(rig.proj)]
    bad = c.put("/api/chat/config", json={"folders": ["C:/nao-existe"]})
    assert bad.status_code == 400 and "não encontrada" in bad.json()["detail"]
    assert c.put("/api/chat/config", json={"provider": "gpt"}).status_code == 400
    assert c.get("/api/chat").json()["folders"] == [str(rig.proj)]


def test_login_and_check(rig):
    assert c.post("/api/chat/login", json={"provider": "claude"}).json()["login"] == "opening"
    assert [i for i, _ in rig.logins] == ["claude"]
    assert c.post("/api/chat/login", json={"provider": "gpt"}).status_code == 404
    assert c.post("/api/chat/check").status_code == 200


def test_looking_again_only_forgives_when_the_person_says_so(rig):
    c.post("/api/chat/send", json={"text": "login"})
    assert ready()["login"] == "out"
    c.post("/api/chat/check", json={"forgive": False})
    assert wait_for(lambda: rig.svc._checking is None) and c.get("/api/chat").json()["login"] == "out"
    c.post("/api/chat/check")
    assert wait_for(lambda: c.get("/api/chat").json()["login"] == "ok")


def test_permission_only_from_our_bridge(rig):
    c.put("/api/chat/config", json={"level": "pastas", "folders": [str(rig.proj)]})
    c.post("/api/chat/send", json={"text": "trava"})
    ask = {"tool": "Edit", "input": {"file_path": str(rig.proj / "x.py"), "old_string": "a", "new_string": "b"}}
    assert c.post("/api/chat/ask", json=ask).status_code == 403
    assert c.post("/api/chat/ask", json=ask, headers={"X-Chat-Token": "errado"}).status_code == 403
    box = []
    t = threading.Thread(target=lambda: box.append(c.post("/api/chat/ask", json=ask, headers={"X-Chat-Token": rig.svc.token})))
    t.start()
    assert wait_for(lambda: c.get("/api/chat").json()["ask"])
    number = c.get("/api/chat").json()["ask"]["id"]
    assert c.post(f"/api/chat/ask/{number}", json={"allow": True}).json()["ask"] is None
    t.join(3)
    assert box[0].json()["behavior"] == "allow"
    assert c.post(f"/api/chat/ask/{number}", json={"allow": True}).status_code == 404


def test_the_page_never_gets_the_token(rig):
    c.post("/api/chat/send", json={"text": "trava"})
    assert rig.svc.token and rig.svc.token not in c.get("/api/chat").text


def test_dictation_is_sent(rig, monkeypatch):
    monkeypatch.setattr(main.voice_service, "dictate", lambda done, broke=None: done("olá"))
    assert c.post("/api/chat/dictate").status_code == 200
    assert "Você disse olá" in ready()["messages"][-1]["text"]


def test_dictation_that_cannot_be_sent_goes_to_the_box(rig, monkeypatch):
    monkeypatch.setattr(main.voice_service, "dictate", lambda done, broke=None: done("olá"))
    rig.states["claude"] = "missing"
    snap = c.post("/api/chat/dictate").json()
    assert snap["draft"] == "olá" and "Claude Code" in snap["error"]


def test_dictation_while_busy_waits_in_the_box(rig, monkeypatch):
    monkeypatch.setattr(main.voice_service, "dictate", lambda done, broke=None: done("olá"))
    c.post("/api/chat/send", json={"text": "trava"})
    snap = c.post("/api/chat/dictate").json()
    assert snap["busy"] and snap["draft"] == "olá"


def test_dictation_without_voice(rig, monkeypatch):
    def off(_done, _broke=None):
        raise voice.Unavailable("Ligue a voz na página Voz")
    monkeypatch.setattr(main.voice_service, "dictate", off)
    assert c.post("/api/chat/dictate").status_code == 409


def test_live_updates(tmp_path, monkeypatch):
    r = Rig(tmp_path, monkeypatch)
    monkeypatch.setattr(main, "chat_service", r.svc)
    monkeypatch.setattr(modules, "folder", lambda module_id: tmp_path)
    for name in ("start", "stop"):
        monkeypatch.setattr(main.voice_service, name, lambda *a: None)
    with TestClient(main.app, base_url="http://localhost") as live, live.websocket_connect("ws://localhost/ws") as ws:
        def chat():
            for _ in range(8):
                if (m := ws.receive_json())["type"] == "chat":
                    return m
            raise AssertionError("no news of the conversation")
        assert chat()["messages"] == []
        live.post("/api/chat/send", json={"text": "oi"})
        for _ in range(30):
            m = chat()
            if m["messages"] and not m["busy"]:
                break
        assert m["messages"][-1]["who"] == "ai"
    assert r.svc.token == ""  # closed with the dashboard


def test_voice_offers_the_page_only_with_the_module(tmp_path, monkeypatch):
    monkeypatch.setattr(modules, "FOLDER", tmp_path / "modulos")
    assert "#/conversa" not in c.get("/api/voice/commands").json()["pages"]
    monkeypatch.setattr(modules, "folder", lambda module_id: tmp_path)
    assert c.get("/api/voice/commands").json()["pages"]["#/conversa"] == "Conversa"


def test_removing_the_module_ends_the_conversation(rig, monkeypatch):
    rig.say("oi")
    main.chat_module_changed()
    assert rig.svc.token
    monkeypatch.setattr(modules, "folder", lambda module_id: None)
    main.chat_module_changed()
    assert rig.svc.token == "" and rig.snap()["messages"] == []


def test_a_failure_in_the_conversation_does_not_end_the_voice_ticker(monkeypatch):
    import asyncio
    ran = []

    async def quick(_s):
        if len(ran) > 2:
            raise asyncio.CancelledError
    monkeypatch.setattr(main.asyncio, "sleep", quick)
    monkeypatch.setattr(main.voice_service, "tick", lambda now: ran.append(1))
    monkeypatch.setattr(main.chat_service, "tick", lambda: 1 / 0)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(main.voice_ticker())
    assert len(ran) == 3


def test_new_conversation_also_stops_the_speech(rig, monkeypatch):
    hushed = []
    monkeypatch.setattr(main.voice_service, "cancel", lambda: hushed.append(1))
    assert c.post("/api/chat/new").status_code == 200
    assert hushed == [1]


def test_ctrl_c_does_not_wait_for_a_permission():
    from pathlib import Path
    assert "timeout_graceful_shutdown=" in Path(main.__file__).read_text("utf-8").split('uvicorn.run("main:app"')[1]


def test_computer(rig, monkeypatch):
    import computer
    monkeypatch.setattr(computer, "_nvidia", lambda: "NVIDIA GeForce RTX 3060 Ti, 37, 2048, 8192, 61\n")
    d = c.get("/api/chat/computer").json()
    assert 0 <= d["processador"]["uso_%"] <= 100 and d["memória"]["total_GB"] > 0 and d["discos"]
    assert d["placas_de_vídeo"] == [{"nome": "NVIDIA GeForce RTX 3060 Ti", "uso_%": 37, "memória_usada_GB": 2.0, "memória_total_GB": 8.0, "temperatura_°C": 61}]


@pytest.mark.parametrize("out", ["", "lixo", "Placa, [N/A], 1, 2, [N/A]"])
def test_computer_without_a_readable_card(monkeypatch, out):
    import computer
    monkeypatch.setattr(computer, "_nvidia", lambda: out)
    cards = computer.read()["placas_de_vídeo"]
    assert cards == [] or cards[0]["uso_%"] is None


def test_call_routes(rig, monkeypatch):
    done = []
    for name in ("call", "interrupt", "hang_up"):
        monkeypatch.setattr(main.chat_service, name, lambda name=name: done.append(name))
    for path in ("call", "interrupt", "hang-up"):
        assert c.post(f"/api/chat/{path}").status_code == 200
        assert c.post(f"/api/chat/{path}", headers={"Origin": "https://evil.example"}).status_code == 403
    assert done == ["call", "interrupt", "hang_up"]


def test_a_call_nobody_can_see_ends(monkeypatch):
    hung = []
    monkeypatch.setattr(main.chat_service, "hang_up", lambda: hung.append(1))
    monkeypatch.setattr(main.manager, "active", [])
    main.end_hidden_call()
    assert hung == [1]
    monkeypatch.setattr(main.manager, "active", ["page"])
    main.end_hidden_call()
    assert hung == [1]


def test_order_route(rig, monkeypatch):
    got = []
    monkeypatch.setattr(main.chat_service, "order", lambda token, text: got.append((token, text)) or {"ok": True, "text": "Feito."})
    assert c.post("/api/chat/order", json={"text": "parar tudo"}, headers={"X-Chat-Token": "t"}).json()["ok"]
    assert got == [("t", "parar tudo")]


def test_order_needs_the_token_of_the_open_conversation():
    assert c.post("/api/chat/order", json={"text": "parar tudo"}).status_code in (403, 404)
