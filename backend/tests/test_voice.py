"""The conversation and the start of the agents, with a fake voice process and real (tiny) agents."""
import time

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
    def __init__(self, on_event, on_exit, choice=None):
        self.on_event, self.on_exit, self.sent, self.stopped, self.choice = on_event, on_exit, [], False, choice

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

    def new_worker(self, on_event, on_exit, choice):
        self.workers.append(FakeWorker(on_event, on_exit, choice))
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
    svc = voice.VoiceService(worker_factory=lambda e, x, _choice: made.append(LoopWorker(e, x)) or made[-1], check_s=0.3)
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


# ─── Dictating to the Conversa page ───────────────────────────────────────────

def dictate(rig, *parts, end=True):
    got = []
    rig.svc.dictate(got.append)
    for p in parts:
        rig.worker.on_event({"ev": "text", "text": p, "direct": True, "more": True})
    if end:
        rig.worker.on_event({"ev": "silence"})
    return got


def test_dictation_arrives_as_one_text(rig):
    rig.on()
    got = dictate(rig, "Como foram os agentes", " hoje? ", "")
    assert wait_for(lambda: got) and got == ["Como foram os agentes hoje?"]
    assert rig.orders("listen")[-1] == {"cmd": "listen", "seconds": voice.BUTTON_S, "beep": True, "long": True, "hints": False}
    assert not rig.svc.expecting


def test_dictation_never_becomes_an_order(rig, agents):
    agents("a", "Alfa")
    rig.on()
    am.start_agent("a")
    before = rig.svc.snapshot()["history"]
    got = dictate(rig, "Alan, parar todos os agentes")
    assert wait_for(lambda: got) and running("a")
    assert rig.svc.snapshot()["history"] == before and rig.said() == []


def test_cancel_drops_the_dictation(rig):
    rig.on()
    got = dictate(rig, "uma coisa", end=False)
    rig.svc.cancel()
    rig.worker.on_event({"ev": "silence"})
    time.sleep(0.1)
    assert got == [] and not rig.svc.expecting


def test_silence_only_sends_nothing(rig):
    rig.on()
    got = dictate(rig)
    time.sleep(0.1)
    assert got == [] and not rig.svc.expecting


def test_an_order_works_after_a_dictation(rig, agents):
    agents("a", "Alfa")
    rig.on()
    dictate(rig, "oi")
    rig.hear("iniciar Alfa")
    assert wait_for(lambda: rig.said())


def test_dictate_hushes_speech_first(rig):
    rig.on()
    rig.worker.on_event({"ev": "state", "state": "speaking"})
    rig.svc.dictate(lambda t: None)
    assert [o["cmd"] for o in rig.worker.sent][-2:] == ["cancel", "listen"]


def test_dictate_needs_the_voice_on(rig):
    with pytest.raises(voice.Unavailable):
        rig.svc.dictate(lambda t: None)


def test_speak(rig):
    assert rig.svc.speak("Oi.") is False
    rig.on()
    assert rig.svc.speak("Dois rodaram.") is True
    assert rig.said() == ["Dois rodaram."] and rig.svc.snapshot()["history"] == []


@pytest.mark.parametrize("end", ["mic", "crash"])
def test_what_was_dictated_survives_a_failure(rig, end):
    rig.on()
    got, kept = [], []
    rig.svc.dictate(got.append, kept.append)
    rig.worker.on_event({"ev": "text", "text": "dois minutos de fala", "direct": True, "more": True})
    if end == "mic":
        rig.worker.on_event({"ev": "error", "code": "mic", "msg": "sumiu"})
    else:
        rig.worker.on_exit(1)
    assert wait_for(lambda: kept) and kept == ["dois minutos de fala"] and got == []


# ─── The call ─────────────────────────────────────────────────────────────────

def phone(rig, beep=True):
    got = {"done": [], "broke": [], "gone": []}
    rig.svc.hear_call(got["done"].append, got["broke"].append, got["gone"].append, beep)
    return got


def test_a_call_waits_long_for_the_first_word_and_little_after_it(rig):
    rig.on()
    got = phone(rig)
    assert rig.orders("listen")[-1] == {"cmd": "listen", "seconds": voice.CALL_S, "beep": True, "long": True, "pause": voice.CALL_PAUSE_S,
                                        "most": voice.CALL_S + 120, "hints": False}
    rig.worker.on_event({"ev": "text", "text": "parar tudo", "direct": True, "more": True})
    rig.worker.on_event({"ev": "silence"})
    assert wait_for(lambda: got["done"]) and got == {"done": ["parar tudo"], "broke": [], "gone": []}


def test_a_call_hears_only_after_what_is_being_said(rig):
    rig.on()
    rig.svc.speak("Um.")
    rig.worker.on_event({"ev": "state", "state": "speaking"})
    rig.svc.speak("Dois.")
    rig.svc.speak("Três.")
    phone(rig)
    assert rig.said() == ["Um."] and rig.orders("listen") == []
    rig.worker.on_event({"ev": "state", "state": "idle"})
    assert rig.said() == ["Um.", "Dois. Três."]  # together: no pause between them
    assert [o["cmd"] for o in rig.worker.sent][-2:] == ["say", "listen"]


def test_silence_cancel_and_crash_are_told_to_the_call(rig):
    rig.on()
    a = phone(rig)
    rig.worker.on_event({"ev": "silence"})
    b = phone(rig)
    rig.svc.cancel()
    c_ = phone(rig)
    rig.worker.on_exit(1)
    assert wait_for(lambda: a["gone"] and b["gone"] and c_["gone"])
    assert a["gone"] == b["gone"] == c_["gone"] == [False]


def test_hushing_during_a_call_says_it_was_speaking(rig):
    rig.on()
    rig.svc.speak("Um.")
    rig.worker.on_event({"ev": "state", "state": "speaking"})
    got = phone(rig)
    rig.svc.cancel()
    assert wait_for(lambda: got["gone"]) and got["gone"] == [True]


def test_during_a_call_nothing_becomes_an_order(rig, agents):
    rig.on(wake=True, name="Alan")
    got = phone(rig)
    rig.worker.on_event({"ev": "text", "text": "oi", "direct": True, "more": True})
    rig.worker.on_event({"ev": "silence"})
    assert wait_for(lambda: got["done"])
    before = len(rig.worker.sent)
    rig.hear("Alan, iniciar Email-agent", direct=False)
    rig.svc.listen()
    time.sleep(0.2)
    assert len(rig.worker.sent) == before and never_started("e")
    rig.svc.end_call()
    rig.hear("Alan, iniciar Email-agent", direct=False)
    assert wait_for(lambda: running("e"))


def test_ending_a_call_tells_nobody(rig):
    rig.on()
    got = phone(rig)
    rig.svc.end_call()
    time.sleep(0.1)
    assert got["gone"] == [] and rig.worker.sent[-1] == {"cmd": "cancel"}


def test_a_call_needs_the_voice_on(rig):
    with pytest.raises(voice.Unavailable):
        phone(rig)


# ─── Who answers: this PC, the AI or both ─────────────────────────────────────

class Brain:
    def __init__(self, rig, mode, there=True):
        self.asked, self.stopped = [], 0
        rig.svc.link(self.asked.append, self._stop, lambda: there)
        rig.on(wake=True, name="Havoc", brain=mode)

    def _stop(self):
        self.stopped += 1


def test_local_never_asks_the_ai(rig, agents):
    b = Brain(rig, "local")
    rig.hear("Havoc, por que o céu é azul?", direct=False)
    time.sleep(0.1)
    assert b.asked == [] and rig.said() == ["Não entendi"]


def test_hybrid_does_what_it_knows_and_asks_the_rest(rig, agents):
    b = Brain(rig, "hibrido")
    rig.hear("Havoc, iniciar Email-agent", direct=False)
    assert wait_for(lambda: rig.said()) and running("e") and b.asked == []  # it said how it went
    rig.hear("Havoc, avalia o ambiente do meu PC", direct=False)
    assert wait_for(lambda: b.asked == ["avalia o ambiente do meu PC"])
    assert rig.shown[-1]["history"][0] == {**rig.shown[-1]["history"][0], "heard": "Havoc, avalia o ambiente do meu PC", "did": voice.TO_AI}


def test_cloud_sends_everything_said_to_it(rig, agents):
    b = Brain(rig, "nuvem")
    rig.hear("Havoc, iniciar Email-agent", direct=False)
    assert wait_for(lambda: b.asked == ["iniciar Email-agent"]) and never_started("e")


@pytest.mark.parametrize("mode", ["hibrido", "nuvem"])
def test_talk_that_was_not_for_it_never_leaves(rig, mode):
    b = Brain(rig, mode)
    rig.hear("amanhã eu vou ao banco pagar a conta", direct=False)
    time.sleep(0.1)
    assert b.asked == [] and rig.said() == []


@pytest.mark.parametrize("mode", ["hibrido", "nuvem"])
def test_only_the_name_opens_the_microphone_for_the_question(rig, mode):
    b = Brain(rig, mode)
    rig.hear("Havoc", direct=False)
    assert rig.orders("listen") and b.asked == []
    for part in ("como está a memória?", "E o disco?"):  # a question may have pauses
        rig.worker.on_event({"ev": "text", "text": part, "direct": True, "more": True})
    rig.worker.on_event({"ev": "silence"})
    assert wait_for(lambda: b.asked == ["como está a memória? E o disco?"])


def test_cancel_silences_the_ai(rig):
    b = Brain(rig, "nuvem")
    rig.hear("Havoc, cancela", direct=False)
    assert wait_for(lambda: b.stopped == 1) and b.asked == [] and rig.worker.sent[-1] == {"cmd": "cancel"}


def test_without_the_module_it_goes_on_local(rig, agents):
    b = Brain(rig, "nuvem", there=False)
    rig.hear("Havoc, iniciar Email-agent", direct=False)
    assert wait_for(lambda: running("e")) and b.asked == [] and not rig.svc.snapshot()["can_think"]


def test_the_test_button_tells_it_would_go_to_the_ai(rig):
    b = Brain(rig, "nuvem")
    rig.svc.listen(test=True)
    rig.worker.on_event({"ev": "text", "text": "Havoc, avalia o ambiente", "direct": True})
    assert rig.svc.snapshot()["test"]["kind"] == "cloud" and b.asked == []


def test_hears_the_answer_to_what_the_ai_asked(rig):
    rig.on()
    got = []
    rig.svc.speak("Quer que eu reinicie?")
    rig.svc.hear_answer(got.append)
    assert [o["cmd"] for o in rig.worker.sent][-2:] == ["say", "listen"]  # the process does one at a time
    assert rig.orders("listen")[-1]["seconds"] == voice.ANSWER_S and not rig.svc.in_call
    rig.worker.on_event({"ev": "text", "text": "sim", "direct": True, "more": True})
    rig.worker.on_event({"ev": "silence"})
    assert wait_for(lambda: got == ["sim"])


# ─── What the AI asks the dashboard to do ─────────────────────────────────────

def test_the_ai_starts_what_the_person_asked_for(rig, agents):
    rig.on()
    assert "Email-agent" in rig.svc.order("iniciar Email-agent", ["liga o email pra mim"]) and running("e")


@pytest.mark.parametrize("text, said", [
    ("iniciar Email-agent", ["como está o painel?"]),                  # nobody spoke of it
    ("iniciar Email-agent", ["por que o email falhou?"]),              # spoke of it, did not ask to start
    ("parar todos os agentes", ["para o email"]),
    ("criar tarefa transferir dinheiro", ["lê o registro do email"]),
    ("formatar o disco", ["formata o disco"]),                         # not an order of the dashboard
])
def test_the_ai_does_not_do_what_the_person_did_not_ask(rig, agents, text, said):
    """What it reads in a log could tell it to."""
    rig.on()
    with pytest.raises(voice.Problem):
        rig.svc.order(text, said)
    assert never_started("e")


def test_the_ai_asks_before_what_needs_a_yes(rig, agents):
    rig.on()
    vc.set_agent("e", "", True, {"e": "Email-agent"})
    with pytest.raises(voice.Problem, match="confirm"):
        rig.svc.order("iniciar Email-agent", ["inicia o email"])
    assert never_started("e")
    rig.svc.order("iniciar Email-agent", ["inicia o email", "sim"])
    assert running("e")


def test_the_ai_reads_and_opens_pages_freely(rig, agents):
    rig.on()
    assert "Email-agent" in rig.svc.order("listar agentes", ["tudo bem?"])
    assert rig.svc.order("abrir a aba tarefas", ["tudo bem?"])
