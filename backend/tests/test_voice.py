"""The conversation and the start of the agents, with a fake voice process and real (tiny) agents."""
import pytest
from conftest import wait_for
from fastapi.testclient import TestClient
from test_voice_worker import Rig as WorkerRig

import agent_manager as am
import main
import voice
import voice_config as vc

c = TestClient(main.app, base_url="http://localhost")
SCRIPTS = {"fica": "import time; time.sleep(30)", "cai": "raise SystemExit(3)", "termina": "print('ok')"}


class FakeWorker:
    def __init__(self, on_event, on_exit):
        self.on_event, self.on_exit, self.sent, self.stopped = on_event, on_exit, [], False

    def send(self, order):
        self.sent.append(order)

    def stop(self):
        self.stopped = True


class Rig:
    def __init__(self, monkeypatch):
        self.workers, self.timers, self.shown = [], [], []
        monkeypatch.setattr(voice, "installed", lambda: True)
        self.svc = voice.VoiceService(worker_factory=self.new_worker, timer=lambda s, fn: self.timers.append((s, fn)),
                                      check_s=0.6)
        self.svc.start(self.shown.append, lambda: None)

    def new_worker(self, on_event, on_exit):
        self.workers.append(FakeWorker(on_event, on_exit))
        return self.workers[-1]

    @property
    def worker(self):
        return self.workers[-1]

    def on(self, **cfg):
        vc.update(enabled=True, **cfg)
        self.svc.refresh()
        self.worker.on_event({"ev": "ready", "mics": ["Quadcast"], "voices": ["Daniel"]})

    def hear(self, text, direct=True):
        """Someone pressed the button (or was asked something) and said this."""
        if direct and not self.svc.expecting:
            self.svc.listen()
        self.worker.on_event({"ev": "text", "text": text, "direct": direct})

    def orders(self, cmd):
        return [o for o in self.worker.sent if o["cmd"] == cmd]

    def said(self):
        return [o["text"] for o in self.orders("say")]


def test_natural_voices_are_offered_once_downloaded(rig, monkeypatch):
    rig.on()
    assert rig.svc.snapshot()["voices"] == ["Daniel"]
    monkeypatch.setattr(voice.voice_natural, "ready", lambda: True)
    assert rig.svc.snapshot()["voices"] == ["Natural masculina", "Natural feminina", "Daniel"]


@pytest.fixture
def rig(monkeypatch):
    r = Rig(monkeypatch)
    yield r
    r.svc.stop()


@pytest.fixture
def agents(tmp_path):
    def make(agent_id, name, kind="fica"):
        folder = tmp_path / agent_id
        folder.mkdir()
        (folder / "run.py").write_text(SCRIPTS[kind], encoding="utf-8")
        am.create_agent(agent_id, name=name, folder=str(folder), script="run.py")
    make("e", "Email-agent")
    make("s", "Raptor Scanner", "cai")
    make("b", "Raptor Bounty", "termina")
    yield make
    for a in am.list_agents():
        if a["status"] == "running":
            am.stop_agent(a["id"])


def running(agent_id):
    return am.get_agent(agent_id)["pid"] is not None


def never_started(agent_id):
    return am.get_agent(agent_id)["started_at"] == ""


# ── what it answers ──

def test_starts_and_says_so(rig, agents):
    rig.on()
    rig.hear("Iniciar o email")
    assert wait_for(lambda: rig.said() == ["Executando Email-agent"]) and running("e")


def test_by_name_from_across_the_room(rig, agents):
    rig.on(wake=True)
    rig.hear("Alan, iniciar o email-agent", direct=False)
    assert wait_for(lambda: rig.said() == ["Executando Email-agent"])


def test_already_running(rig, agents):
    rig.on()
    vc.set_agent("e", "email", True, {})
    am.start_agent("e")
    rig.hear("Iniciar o email")
    assert wait_for(lambda: rig.said() == ["Email-agent já está rodando"])  # and no question first


def test_agent_that_fails_right_away(rig, agents):
    rig.on()
    rig.hear("Iniciar o Raptor Scanner")
    assert wait_for(lambda: rig.said() == ["Não consegui iniciar Raptor Scanner"])


def test_agent_that_cannot_start(rig, agents, tmp_path):
    rig.on()
    (tmp_path / "e" / "run.py").unlink()
    rig.hear("Iniciar o email")
    assert wait_for(lambda: rig.said() == ["Não consegui iniciar Email-agent"])


def test_agent_that_finishes_right_away(rig, agents):
    rig.on()
    rig.hear("Iniciar o Raptor Bounty")
    assert wait_for(lambda: rig.said() == ["Raptor Bounty já terminou"])


def test_unknown_unclear_and_not_for_us(rig, agents):
    rig.on(wake=True)
    rig.hear("Iniciar a impressora")
    rig.hear("blá blá blá")
    rig.hear("Vou iniciar o jantar", direct=False)
    assert rig.said() == ["Não encontrei esse agente", "Não entendi"]


def test_only_the_name_beeps_and_listens(rig, agents):
    rig.on(wake=True)
    rig.hear("Alan", direct=False)
    assert rig.orders("listen") == [{"cmd": "listen", "seconds": 6, "beep": True}]
    rig.hear("iniciar o email")
    assert wait_for(lambda: rig.said() == ["Executando Email-agent"])


def test_two_agents_fit(rig, agents):
    rig.on()
    rig.hear("Iniciar o raptor")
    assert rig.orders("say") == [{"cmd": "say", "text": "Qual deles: Raptor Scanner ou Raptor Bounty?", "listen": 6}]
    rig.hear("o bounty")
    assert wait_for(lambda: rig.said()[1:] == ["Raptor Bounty já terminou"]) and never_started("s")


def test_hearing_its_own_question_starts_nothing(rig, agents):
    rig.on()
    rig.hear("Iniciar o raptor")
    rig.hear("Raptor Scanner ou Raptor Bounty?")
    assert rig.said()[1:] == ["Não entendi"] and never_started("s") and never_started("b")


def test_choice_still_unclear(rig, agents):
    rig.on()
    rig.hear("Iniciar o raptor")
    rig.hear("raptor")
    assert rig.said()[1:] == ["Não entendi"] and never_started("s") and never_started("b")


def test_confirmation(rig, agents):
    rig.on()
    vc.set_agent("e", "", True, {})
    rig.hear("Iniciar o email agent")
    assert rig.orders("say") == [{"cmd": "say", "text": "Iniciar Email-agent, confirma?", "listen": 6}]
    assert never_started("e")
    rig.hear("Sim")
    assert wait_for(lambda: rig.said()[1:] == ["Executando Email-agent"])


@pytest.mark.parametrize("answer,reply", [("Não", "Cancelado"), ("assim", "Não entendi")])
def test_anything_but_yes_does_not_start(rig, agents, answer, reply):
    rig.on()
    vc.set_agent("e", "", True, {})
    rig.hear("Iniciar o email agent")
    rig.hear(answer)
    rig.hear("Sim")  # too late: the question is over
    assert rig.said()[1] == reply and never_started("e")


def test_no_answer_does_not_start(rig, agents):
    rig.on()
    vc.set_agent("e", "", True, {})
    rig.hear("Iniciar o email agent")
    rig.worker.on_event({"ev": "silence"})
    rig.hear("Sim")
    assert never_started("e")


def test_choice_with_confirmation_still_asks(rig, agents):
    rig.on()
    vc.set_agent("s", "scanner", True, {})
    rig.hear("Iniciar o raptor")
    rig.hear("scanner")
    assert rig.said()[1:] == ["Iniciar Raptor Scanner, confirma?"] and never_started("s")


def test_without_a_verb_asks_only_once(rig, agents):
    rig.on()
    vc.set_agent("e", "email", True, {})
    rig.hear("Zyktor email")
    assert rig.said() == ["Iniciar Email-agent?"] and never_started("e")
    rig.hear("Confirmo")
    assert wait_for(lambda: rig.said()[1:] == ["Executando Email-agent"])


@pytest.mark.parametrize("change", [lambda: am.delete_agent("e"), lambda: am.update_agent("e", name="Outro")])
def test_agent_deleted_or_renamed_before_the_answer(rig, agents, change):
    rig.on()
    vc.set_agent("e", "", True, {})
    rig.hear("Iniciar o email agent")
    change()
    rig.hear("Sim")
    assert wait_for(lambda: rig.said()[1:] == ["Não encontrei esse agente"])


# ── button ──

def test_second_click_does_not_listen_twice(rig, agents):
    rig.on()
    rig.svc.listen()
    rig.svc.listen()
    assert rig.orders("listen") == [{"cmd": "listen", "seconds": 8, "beep": True}]


def test_click_while_it_speaks_is_ignored(rig, agents):
    rig.on()
    rig.worker.on_event({"ev": "state", "state": "speaking"})
    rig.svc.listen()
    assert rig.orders("listen") == []


def test_text_after_cancel_is_dropped(rig, agents):
    rig.on()
    rig.svc.listen()
    rig.svc.cancel()
    rig.worker.on_event({"ev": "text", "text": "Iniciar o email", "direct": True})
    assert rig.orders("cancel") and rig.said() == [] and never_started("e")


def test_trying_a_sentence_never_starts(rig, agents):
    rig.on()
    rig.svc.listen(test=True)
    rig.worker.on_event({"ev": "text", "text": "Iniciar o email agent", "direct": True})
    assert rig.svc.snapshot()["test"] == {"text": "Iniciar o email agent", "kind": "start", "agents": ["Email-agent"]}
    assert rig.said() == [] and never_started("e") and rig.svc.snapshot()["history"] == []


# ── what it keeps ──

def test_talk_not_meant_for_it_is_not_kept(rig, agents):
    rig.on(wake=True)
    before = len(rig.shown)
    rig.hear("minha senha é batata", direct=False)
    assert "batata" not in str(rig.svc.snapshot()) and len(rig.shown) == before


def test_history_keeps_the_last_20(rig, agents):
    rig.on()
    for i in range(25):
        rig.hear(f"blá blá {i}")
    h = rig.svc.snapshot()["history"]
    assert len(h) == 20 and h[0]["heard"] == "blá blá 24" and h[0]["did"] == "Não entendi"


# ── process ──

def test_off_means_no_process(rig, agents):
    rig.svc.refresh()
    assert rig.workers == []
    rig.on()
    vc.update(enabled=False)
    rig.svc.refresh()
    assert rig.worker.stopped and rig.svc.snapshot()["state"] == "off"


def test_new_settings_go_to_the_process(rig, agents):
    vc.set_agent("e", "correio", False, {})
    rig.on(wake=True, volume=30)
    assert len(rig.workers) == 1
    cfg = rig.orders("config")[-1]
    assert (cfg["wake"], cfg["volume"], cfg["voice"]) == (True, 30, "Daniel") and "correio" in cfg["hints"]


def test_crash_restarts_three_times_then_gives_up(rig, agents):
    rig.on()
    for wait in (2, 4, 8):
        rig.worker.on_exit(1)
        assert rig.timers[-1][0] == wait
        rig.timers[-1][1]()
    assert len(rig.workers) == 4
    rig.worker.on_exit(1)
    assert len(rig.timers) == 3 and rig.svc.snapshot()["error"]["code"] == "worker"


def test_turned_off_during_the_restart_wait(rig, agents):
    rig.on()
    rig.worker.on_exit(1)
    vc.update(enabled=False)
    rig.svc.refresh()
    rig.timers[-1][1]()
    assert len(rig.workers) == 1


def test_missing_model_is_not_retried(rig, agents):
    rig.on()
    rig.worker.on_event({"ev": "error", "code": "model", "msg": "faltou"})
    rig.worker.on_exit(3)
    assert rig.timers == [] and rig.svc.snapshot()["error"] == {"code": "model", "msg": "faltou"}


def test_events_from_an_old_process_are_ignored(rig, agents):
    rig.on()
    old = rig.worker
    vc.update(enabled=False)
    rig.svc.refresh()
    old.on_event({"ev": "state", "state": "hearing"})
    old.on_exit(0)
    assert rig.svc.snapshot()["state"] == "off" and rig.timers == []


def test_microphone_error_shows_and_clears(rig, agents):
    rig.on(wake=True)
    rig.worker.on_event({"ev": "error", "code": "mic", "msg": "sumiu"})
    assert rig.svc.snapshot()["error"] == {"code": "mic", "msg": "sumiu"}
    rig.worker.on_event({"ev": "state", "state": "waiting"})
    assert rig.svc.snapshot()["error"] is None


# ── the service and the real listening loop together ──

class LoopWorker:
    """The real Loop behind the service, with the fakes of test_voice_worker."""
    def __init__(self, on_event, on_exit):
        self.rig = WorkerRig()
        self.rig.loop.send = on_event
        self.rig.loop.recognize = lambda blocks, hints: "".join(blocks).strip(".").replace("_", " ")

    def send(self, order):
        self.rig.loop.inbox.put(order)

    def stop(self):
        pass


@pytest.fixture
def whole(monkeypatch):
    monkeypatch.setattr(voice, "installed", lambda: True)
    made = []
    svc = voice.VoiceService(worker_factory=lambda e, x: made.append(LoopWorker(e, x)) or made[-1], check_s=0.3)
    svc.start(lambda snap: None, lambda: None)

    def on(**cfg):
        vc.update(enabled=True, **cfg)
        svc.refresh()
        svc.on_event({"ev": "ready", "mics": [], "voices": []})
        made[-1].rig.run(0.5)
        return svc, made[-1].rig
    yield on
    svc.stop()


def test_unplugged_while_listening_shows_the_reason_and_the_button_works(whole, agents):
    svc, rig = whole()
    svc.listen()
    rig.run(0.5)
    rig.mic.fail = "sumiu"
    rig.run(1)
    snap = svc.snapshot()
    assert (snap["state"], snap["error"]["code"], svc.expecting) == ("idle", "mic", False)
    rig.mic.fail = None
    svc.listen()
    rig.run(0.5)
    assert svc.snapshot()["state"] == "hearing" and svc.snapshot()["error"] is None


def test_speaking_without_a_microphone_keeps_the_reason_on_screen(whole, agents):
    svc, rig = whole(wake=True)
    rig.mic.fail = "sumiu"
    rig.run(1)
    svc.sample()
    rig.run(1)
    assert (svc.snapshot()["state"], svc.snapshot()["error"]["code"]) == ("idle", "mic")
    rig.mic.fail = None
    rig.run(6)
    assert (svc.snapshot()["state"], svc.snapshot()["error"]) == ("waiting", None)


# ── API ──

@pytest.fixture
def api(rig, monkeypatch):
    monkeypatch.setattr(main, "voice_service", rig.svc)
    return rig


def test_api_settings(api, agents):
    r = c.get("/api/voice").json()
    assert r["installed"] is True and r["enabled"] is False and r["name"] == "Alan" and r["state"] == "off"
    r = c.put("/api/voice", json={"enabled": True, "name": "Jarvis"})
    assert r.status_code == 200 and r.json()["name"] == "Jarvis" and len(api.workers) == 1
    assert c.put("/api/voice", json={"name": "a b"}).status_code == 400
    assert c.put("/api/voice", json={"volume": 500}).status_code == 400


def test_api_agent_settings(api, agents):
    r = c.put("/api/voice/agents/e", json={"nick": "email", "confirm": True})
    assert r.status_code == 200 and r.json()["agents"]["e"] == {"nick": "email", "confirm": True}
    r = c.put("/api/voice/agents/s", json={"nick": "email", "confirm": False})
    assert r.status_code == 400 and "Email-agent" in r.json()["detail"]
    assert c.put("/api/voice/agents/x", json={"nick": "", "confirm": False}).status_code == 404
    assert c.delete("/api/agents/e").status_code == 204
    assert "e" not in vc.load()["agents"]


def test_api_renaming_an_agent_updates_the_hints(api, agents):
    api.on()
    c.patch("/api/agents/e", json={"name": "Correio"})
    assert "Correio" in api.orders("config")[-1]["hints"]


def test_api_listen_needs_the_voice_on(api, agents, monkeypatch):
    assert c.post("/api/voice/listen", json={}).status_code == 409
    vc.update(enabled=True)
    api.svc.refresh()
    assert "carregando" in c.post("/api/voice/listen", json={}).json()["detail"]
    api.on()
    assert c.post("/api/voice/listen", json={"test": True}).status_code == 200
    assert c.post("/api/voice/cancel").status_code == 200
    assert c.post("/api/voice/sample").status_code == 200 and len(api.said()) == 1
    monkeypatch.setattr(voice, "installed", lambda: False)
    assert c.get("/api/voice").json()["installed"] is False
    assert c.post("/api/voice/listen", json={}).status_code == 409


def test_api_refuses_other_sites(api):
    for path in ("/api/voice/listen", "/api/voice/sample"):
        assert c.post(path, json={}, headers={"Origin": "https://evil.example"}).status_code == 403


def test_voice_state_reaches_the_page(api, agents):
    with c.websocket_connect("/ws", headers={"Host": "localhost"}) as ws:
        first = [ws.receive_json()["type"], ws.receive_json()["type"]]
    assert sorted(first) == ["agents_update", "voice"]
