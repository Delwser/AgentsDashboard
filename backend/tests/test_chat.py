"""The conversation itself, with a program that answers like Claude Code but isn't it."""
import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest
from conftest import wait_for

import agent_manager as am
import chat
import chat_claude
import chat_config
import chat_provider
import chat_tools

FAKE = str(Path(__file__).with_name("fake_claude.py"))


class Rig:
    def __init__(self, tmp_path, monkeypatch):
        self.spoken, self.shown, self.now, self.states, self.logins = [], [], [1000.0], {"claude": "ok"}, []
        real = chat_claude.argv
        monkeypatch.setattr(chat_config, "CONFIG_FILE", tmp_path / "conversa.json")
        monkeypatch.setattr(chat_provider, "FOLDER", tmp_path / "conversa")
        monkeypatch.setattr(chat_provider, "EMPTY", tmp_path / "conversa" / "vazia")
        monkeypatch.setattr(chat_claude, "argv", lambda *a: [sys.executable, FAKE, *real(*a)[1:]])
        monkeypatch.setattr(chat_claude, "find", lambda: None if self.states["claude"] == "missing" else "claude.exe")
        monkeypatch.setattr(chat_claude.Claude, "login_state", lambda _s, _exe: self.states["claude"])
        monkeypatch.setattr(chat_tools, "open_login", lambda p, done: self.logins.append((p.id, done)))
        for name in ("WINDIR", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA", "APPDATA", "LOCALAPPDATA"):
            monkeypatch.setenv(name, str(tmp_path / "pc" / "x"))
        chat_tools.forget()
        self.proj = tmp_path / "proj"
        self.proj.mkdir()
        self.obeyed, self.more = [], []
        self.calls, self.hung = [], 0  # each time the microphone opened in a call: (done, broke, gone, beep)
        self.svc = chat.ChatService(speak=self.spoken.append, hear=lambda *a: self.calls.append(a), hang=self._hang, obey=self._obey, more=self.more.append, bridge=lambda: "painel_mcp.py", clock=lambda: self.now[0], ask_s=5)
        self.svc.show = self.shown.append

    def _obey(self, text, said):
        self.obeyed.append((text, said))
        return "Feito."

    def _hang(self, _over):
        self.hung += 1

    def snap(self):
        return self.svc.snapshot()

    def call(self):
        self.svc.call()
        return self.calls[-1]

    def say(self, text):
        self.svc.send(text)
        assert wait_for(lambda: not self.snap()["busy"]), self.snap()
        return self.snap()

    def last(self):
        return self.snap()["messages"][-1]

    def ask(self, path=None, tool="Edit", token=None):
        """As the bridge does, from another thread."""
        box = []
        data = {"file_path": str(path or self.proj / "x.py"), "old_string": "um", "new_string": "dois"}
        token = token or self.svc.token
        t = threading.Thread(target=lambda: box.append(self.svc.ask(token, tool, data)), daemon=True)
        t.start()
        return t, box


@pytest.fixture
def rig(tmp_path, monkeypatch):
    r = Rig(tmp_path, monkeypatch)
    yield r
    r.svc.close()


@pytest.fixture
def editing(rig):
    """In the middle of an answer that wants to edit a file."""
    rig.svc.configure(level="pastas", folders=[str(rig.proj)])
    rig.svc.send("trava")
    assert wait_for(lambda: rig.snap()["partial"])
    return rig


# ─── Talking ──────────────────────────────────────────────────────────────────

def test_answer_is_shown_and_spoken_once(rig):
    snap = rig.say("olá, situação")
    assert [(m["who"], m["text"]) for m in snap["messages"]] == [
        ("me", "olá, situação"), ("ai", "Você disse olá, situação.\n\nAção feita.")]
    assert " ".join(rig.spoken) == "Você disse olá, situação. Ação feita." and snap["partial"] == "" and snap["error"] is None
    assert rig.shown[-1]["busy"] is False


def test_it_speaks_before_the_whole_answer_arrives(rig):
    rig.svc.send("devagar")
    assert wait_for(lambda: rig.spoken)
    assert rig.snap()["busy"] and rig.spoken == ["Já sei."]
    assert wait_for(lambda: not rig.snap()["busy"]) and len(rig.spoken) == 2


def test_it_can_be_silent(rig):
    rig.svc.configure(speak=False)
    rig.say("oi")
    assert rig.spoken == []


def test_what_it_said_before_using_a_tool_is_not_the_answer(rig):
    rig.say("duas")
    assert rig.last()["text"] == "Olhei.\n\nTudo aqui." and " ".join(rig.spoken) == "Olhei. Tudo aqui."


def test_two_messages_use_one_process(rig):
    first = rig.say("quem")["messages"][-1]["text"]
    assert rig.say("quem")["messages"][-1]["text"] == first and first.endswith("new")


def test_busy_refuses_a_second_message(rig):
    rig.svc.send("trava")
    with pytest.raises(am.Conflict):
        rig.svc.send("outra")


def test_after_stop_the_next_message_resumes_the_session(rig):
    session = rig.say("quem")["messages"][-1]["text"].split("\n")[-1].split("|")[0]
    rig.svc.send("trava")
    assert wait_for(lambda: rig.snap()["partial"])
    rig.svc.stop()
    assert not rig.snap()["busy"] and rig.last()["text"] == "Vou pensar"
    assert rig.say("quem")["messages"][-1]["text"].endswith(f"{session}|resumed")


def test_new_does_not_resume(rig):
    rig.say("quem")
    rig.svc.new()
    assert rig.snap()["messages"] == []
    assert rig.say("quem")["messages"][-1]["text"].endswith("|new")


def test_idle_for_10_minutes_closes_the_process(rig):
    first = rig.say("quem")["messages"][-1]["text"]
    rig.now[0] += 599
    rig.svc.tick()
    assert rig.svc.token
    rig.now[0] += 2
    rig.svc.tick()
    assert not rig.svc.token
    again = rig.say("quem")["messages"][-1]["text"]
    assert again != first and again.endswith("|resumed")


def test_only_the_last_100_messages_stay(rig, monkeypatch):
    monkeypatch.setattr(chat, "KEEP", 4)
    for i in range(4):
        rig.say(f"m{i}")
    assert [m["text"] for m in rig.snap()["messages"] if m["who"] == "me"] == ["m2", "m3"]


# ─── What goes wrong ──────────────────────────────────────────────────────────

def test_process_that_dies_frees_the_page(rig):
    snap = rig.say("morre")
    assert "Claude Code" in snap["error"] and "opção desconhecida" in snap["error"] and snap["draft"] == "morre"
    assert rig.say("oi")["error"] is None and rig.snap()["draft"] == ""


def test_other_errors_are_shown(rig):
    assert rig.say("limite")["error"] == "Claude Code não respondeu: You've hit your limit"


def test_program_that_does_not_open(rig, monkeypatch):
    monkeypatch.setattr(chat_claude, "argv", lambda *a: [str(rig.proj / "nada.exe")])
    with pytest.raises(chat_provider.Problem):
        rig.svc.send("oi")
    assert not rig.snap()["busy"] and rig.snap()["messages"] == []


def test_api_keys_never_reach_the_tool(rig, monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.setenv(k, "x")
    assert "API_KEY" not in rig.say("chave")["messages"][-1]["text"] and "AUTH" not in rig.last()["text"]


def test_token_file_goes_away_with_the_process(rig):
    rig.say("oi")
    files = list(chat_provider.FOLDER.glob("mcp-*.json"))
    env = json.loads(files[0].read_text("utf-8"))["mcpServers"]["painel"]["env"]
    assert len(files) == 1 and env["PAINEL_TOKEN"] == rig.svc.token and len(rig.svc.token) > 30
    rig.svc.stop()
    assert wait_for(lambda: not list(chat_provider.FOLDER.glob("mcp-*.json")))


# ─── Which AI, and its login ──────────────────────────────────────────────────

def test_expired_login_shows_the_button_even_if_status_says_ok(rig):
    rig.svc.check(wait=True)
    assert rig.snap()["login"] == "ok"
    snap = rig.say("login")
    assert snap["login"] == "out" and snap["draft"] == "login" and snap["messages"] == [] and snap["error"] is None
    assert snap["providers"][0]["state"] == "out"


def test_login_done_checks_again(rig):
    rig.states["claude"] = "out"
    rig.svc.check(wait=True)
    assert rig.snap()["login"] == "out"
    rig.svc.login("claude")
    rig.svc.login("claude")  # a second click opens nothing else
    assert rig.snap()["login"] == "opening" and [i for i, _ in rig.logins] == ["claude"]
    rig.logins[0][1]()  # window closed without signing in
    assert wait_for(lambda: rig.snap()["login"] == "out")
    rig.svc.login("claude")
    rig.states["claude"] = "ok"
    rig.logins[1][1]()
    assert wait_for(lambda: rig.snap()["login"] == "ok")


def test_nothing_installed_is_none_and_never_starts_a_process(rig):
    rig.states["claude"] = "missing"
    rig.svc.check(wait=True)
    assert rig.snap()["login"] == "none"
    with pytest.raises(chat_provider.Problem):
        rig.svc.send("oi")
    with pytest.raises(chat_provider.Problem):
        rig.svc.login("claude")
    assert rig.svc.token == "" and rig.snap()["messages"] == []


class Other(chat_claude.Claude):
    id, name, levels = "outra", "Outra", ("consultar",)

    def find(self):
        return "outra.exe"

    def login_state(self, _exe):
        return "ok"


def test_first_time_uses_the_first_ready_one(rig, monkeypatch):
    monkeypatch.setitem(chat_tools.ALL, "outra", Other())
    rig.states["claude"] = "out"
    rig.svc.check(wait=True)
    assert rig.snap()["provider"] == "outra" and rig.snap()["login"] == "ok"
    assert "Você disse" in rig.say("oi")["messages"][-1]["text"]


def test_chosen_one_missing_is_told_and_not_replaced(rig, monkeypatch):
    monkeypatch.setitem(chat_tools.ALL, "outra", Other())
    rig.svc.configure(provider="claude")
    rig.states["claude"] = "missing"
    rig.svc.check(wait=True)
    assert rig.snap()["provider"] == "claude" and rig.snap()["login"] == "missing"
    with pytest.raises(chat_provider.Problem, match="Claude Code"):
        rig.svc.send("oi")


def test_changing_provider_starts_a_new_conversation(rig, monkeypatch):
    monkeypatch.setitem(chat_tools.ALL, "outra", Other())
    rig.svc.configure(provider="claude")
    rig.say("oi")
    rig.svc.send("trava")
    with pytest.raises(am.Conflict):
        rig.svc.configure(provider="outra")
    rig.svc.stop()
    rig.svc.configure(provider="outra")
    assert rig.snap()["messages"] == [] and rig.say("quem")["messages"][-1]["text"].endswith("|new")


def test_look_checks_together_and_survives_a_stuck_program(rig, monkeypatch):
    class Slow(Other):
        def login_state(self, _exe):
            time.sleep(0.6)
            raise OSError("travou")
    monkeypatch.setattr(chat_tools, "ALL", {"a": Slow(), "b": Slow(), "c": Slow()})
    start = time.time()
    assert [i["state"] for i in chat_tools.look(fresh=True)] == ["out"] * 3
    assert time.time() - start < 1.5


@pytest.mark.parametrize("printed, state", [('{"loggedIn": true}', "ok"), ('{"loggedIn": false}', "out"), ("oops", "out")])
def test_claude_login_state_reads_the_official_command(tmp_path, printed, state):
    exe = tmp_path / "claude.cmd"
    exe.write_text(f"@echo {printed}\n")
    assert chat_claude.Claude().login_state(str(exe)) == state


# ─── Permission ───────────────────────────────────────────────────────────────

def test_ask_waits_for_the_click(editing):
    t, box = editing.ask()
    assert wait_for(lambda: editing.snap()["ask"])
    ask = editing.snap()["ask"]
    assert (ask["tool"], ask["path"], ask["before"], ask["after"]) == ("Edit", str(editing.proj / "x.py"), "um", "dois")
    assert not box
    editing.svc.answer(ask["id"], True)
    t.join(2)
    assert box[0]["behavior"] == "allow" and box[0]["updatedInput"]["new_string"] == "dois" and editing.snap()["ask"] is None


def test_no_is_no(editing):
    t, box = editing.ask()
    assert wait_for(lambda: editing.snap()["ask"])
    editing.svc.answer(editing.snap()["ask"]["id"], False)
    t.join(2)
    assert box[0]["behavior"] == "deny"


def test_two_asks_come_one_at_a_time(editing):
    a, b = editing.ask(editing.proj / "a.py"), editing.ask(editing.proj / "b.py")
    seen = []
    for _ in range(2):
        assert wait_for(lambda: editing.snap()["ask"] and editing.snap()["ask"]["path"] not in seen)
        ask = editing.snap()["ask"]
        seen.append(ask["path"])
        editing.svc.answer(ask["id"], True)
    a[0].join(2)
    b[0].join(2)
    assert len(set(seen)) == 2 and a[1][0]["behavior"] == b[1][0]["behavior"] == "allow"


def test_ask_without_answer_is_denied(editing):
    editing.svc.ask_s = 0.2
    t, box = editing.ask()
    t.join(3)
    assert box[0]["behavior"] == "deny" and editing.snap()["ask"] is None


def test_ask_with_wrong_token_is_refused(editing):
    for token in ("errado", ""):
        with pytest.raises(chat.Refused):
            editing.svc.ask(token, "Edit", {"file_path": str(editing.proj / "x.py")})
    editing.svc.stop()
    with pytest.raises(chat.Refused):
        editing.svc.ask("", "Edit", {})
    assert not any(s["ask"] for s in editing.shown)


def test_refused_by_the_rules_never_reaches_the_screen(editing):
    for tool, path in (("Edit", editing.proj / ".env"), ("Edit", editing.proj.parent / "x.py"), ("Bash", None)):
        t, box = editing.ask(path, tool)
        t.join(2)
        assert box[0]["behavior"] == "deny"
    assert not any(s["ask"] for s in editing.shown)


@pytest.mark.parametrize("act", ["stop", "new", "close", "configure"])
def test_stop_new_configure_and_close_deny_what_is_open(editing, act):
    t, box = editing.ask()
    assert wait_for(lambda: editing.snap()["ask"])
    getattr(editing.svc, act)(**({"level": "consultar"} if act == "configure" else {}))
    t.join(1)
    assert box and box[0]["behavior"] == "deny" and editing.snap()["ask"] is None and not editing.snap()["busy"]


def test_yes_after_the_folder_was_taken_away_is_no(editing):
    t, box = editing.ask()
    assert wait_for(lambda: editing.snap()["ask"])
    ask = editing.snap()["ask"]
    chat_config.update(level="consultar")
    editing.svc.answer(ask["id"], True)
    t.join(2)
    assert box[0]["behavior"] == "deny"


def test_answer_twice_or_unknown_is_not_found(editing):
    t, _ = editing.ask()
    assert wait_for(lambda: editing.snap()["ask"])
    number = editing.snap()["ask"]["id"]
    editing.svc.answer(number, True)
    for n in (number, "nada"):
        with pytest.raises(am.NotFound):
            editing.svc.answer(n, True)


# ─── Found in the review ──────────────────────────────────────────────────────

def asked(rig, tool, path, **data):
    """The card on the screen, and what the AI gets back."""
    box = []
    data = {"file_path": str(path), **data}
    t = threading.Thread(target=lambda: box.append(rig.svc.ask(rig.svc.token, tool, data)), daemon=True)
    t.start()
    assert wait_for(lambda: rig.snap()["ask"])
    return t, box, rig.snap()["ask"]


def test_the_card_says_when_every_occurrence_changes(editing):
    f = editing.proj / "x.py"
    f.write_text("a = 1\na = 2\na = 3\n", "utf-8")
    ask = asked(editing, "Edit", f, old_string="a", new_string="b", replace_all=True)[2]
    assert ask["note"] == "Muda todas as 3 ocorrências no arquivo."


def test_the_card_shows_what_a_write_erases(editing):
    f = editing.proj / "x.py"
    f.write_text("antigo\n", "utf-8")
    ask = asked(editing, "Write", f, content="novo\n")[2]
    assert ask["before"] == "antigo\n" and ask["after"] == "novo\n" and ask["note"] == "Substitui o arquivo inteiro."


def test_a_new_file_has_no_warning(editing):
    ask = asked(editing, "Write", editing.proj / "novo.py", content="x")[2]
    assert ask["before"] == "" and ask["note"] == "Arquivo novo."


def test_a_huge_file_is_told_and_not_sent_to_the_page(editing):
    f = editing.proj / "x.txt"
    f.write_text("x" * 300_000, "utf-8")
    ask = asked(editing, "Write", f, content="novo")[2]
    assert ask["before"] == "" and "grande demais" in ask["note"]


@pytest.mark.parametrize("change", [lambda f: f.write_text("outra coisa", "utf-8"), lambda f: f.unlink()])
def test_a_file_changed_while_the_person_decided_is_not_touched(editing, change):
    f = editing.proj / "x.py"
    f.write_text("um", "utf-8")
    t, box, ask = asked(editing, "Edit", f, old_string="um", new_string="dois")
    change(f)
    editing.svc.answer(ask["id"], True)
    t.join(2)
    assert box[0]["behavior"] == "deny" and "mudou" in box[0]["message"]


def test_a_file_still_held_by_the_last_ai_does_not_stop_the_next(rig):
    """Right after Parar, Windows may refuse to delete what the closing process has open."""
    rig.say("oi")
    chat_provider.FOLDER.joinpath("mcp-velho.json").write_text("{}")
    with open(chat_provider.FOLDER / "mcp-velho.json"):
        rig.svc.stop()
        rig.svc.new()
        assert rig.say("oi")["error"] is None


def test_a_folder_that_goes_away_closes_the_ai_that_could_read_it(rig):
    rig.svc.configure(level="pastas", folders=[str(rig.proj)])
    first = rig.say("quem")["messages"][-1]["text"].split("\n")[0]
    rig.proj.rename(rig.proj.with_name("longe"))
    assert rig.snap()["level"] == "consultar" and rig.snap()["missing"] == [str(rig.proj)]
    rig.svc.tick()
    assert rig.svc.token == ""
    assert rig.say("quem")["messages"][-1]["text"].split("\n")[0] != first


def test_the_next_message_never_uses_an_ai_opened_with_more(rig):
    rig.svc.configure(level="pastas", folders=[str(rig.proj)])
    first = rig.say("quem")["messages"][-1]["text"].split("\n")[0]
    rig.proj.rename(rig.proj.with_name("longe"))
    assert rig.say("quem")["messages"][-1]["text"].split("\n")[0] != first


def test_level_changed_during_the_first_check_counts(rig, monkeypatch):
    chat_config.update(level="pastas", folders=[str(rig.proj)])
    levels, real, look = [], chat_claude.argv, chat_tools.look
    monkeypatch.setattr(chat_claude, "argv", lambda *a: levels.append(a[1]) or real(*a))

    def slow(fresh=False):
        chat_config.update(level="consultar")
        return look(fresh)
    monkeypatch.setattr(chat_tools, "look", slow)
    rig.say("oi")
    assert levels == ["consultar"]


def test_a_program_that_does_not_read_never_freezes_the_page(rig, monkeypatch):
    monkeypatch.setenv("FAKE_DEAF", "1")
    start = time.time()
    rig.svc.send("x" * 8000)
    rig.svc.tick()
    rig.snap()
    rig.svc.stop()
    assert time.time() - start < 3 and not rig.snap()["busy"]


def test_a_conversation_that_cannot_go_on_starts_again(rig, monkeypatch):
    rig.say("oi")
    rig.svc.stop()
    monkeypatch.setenv("FAKE_LOST", "1")
    snap = rig.say("quem")
    assert snap["error"] and snap["draft"] == "quem"
    assert rig.say("quem")["messages"][-1]["text"].endswith("|new")


def test_a_folder_of_ours_that_cannot_be_made_is_told(rig, monkeypatch):
    (rig.proj / "arquivo").write_text("")
    monkeypatch.setattr(chat_provider, "EMPTY", rig.proj / "arquivo" / "vazia")
    with pytest.raises(chat_provider.Problem):
        rig.svc.send("oi")


@pytest.mark.parametrize("name", ["CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "ANTHROPIC_BASE_URL", "OPENAI_BASE_URL",
                                  "AGY_ADC_AUTH", "GOOGLE_GEMINI_BASE_URL", "GEMINI_API_KEY"])
def test_nothing_that_changes_who_pays_reaches_the_tool(name):
    assert chat_provider.clean_env({name: "x", "PATH": "y"}) == {"PATH": "y"}


def test_a_tool_that_answers_nonsense_does_not_hold_the_check_forever(rig, monkeypatch):
    def broken(exe):
        raise ValueError("saida estranha")
    monkeypatch.setattr(chat_tools.ALL["claude"], "login_state", broken)
    rig.svc.check(wait=True)
    snap = rig.snap()
    assert snap["login"] == "out" and snap["providers"][0]["state"] == "out"


def test_a_permission_is_told_aloud_once_per_answer(editing):
    f = editing.proj / "x.py"
    f.write_text("a", "utf-8")
    for _ in range(2):
        t, _box, ask = asked(editing, "Edit", f, old_string="a", new_string="b")
        editing.svc.answer(ask["id"], False)
        t.join(2)
    assert [s for s in editing.spoken if "permissão" in s] == ["Preciso da sua permissão, na página Conversa."]


def test_a_permission_is_not_told_aloud_when_answers_are_silent(editing):
    editing.svc.configure(speak=False)  # in the middle of the answer: it counts at once
    f = editing.proj / "x.py"
    f.write_text("a", "utf-8")
    asked(editing, "Edit", f, old_string="a", new_string="b")
    assert editing.spoken == []


def test_dictation_that_broke_goes_to_the_box(rig):
    rig.svc.keep("o que deu para ouvir")
    assert rig.snap()["draft"] == "o que deu para ouvir" and "microfone" in rig.snap()["error"] and not rig.snap()["busy"]


# ─── The whole answer aloud ───────────────────────────────────────────────────

def test_the_answer_is_spoken_while_it_arrives(rig):
    rig.svc.send("longa")
    assert wait_for(lambda: rig.spoken) and rig.snap()["busy"]
    assert wait_for(lambda: not rig.snap()["busy"]) and " ".join(rig.spoken) == "Um. Dois. Três."


def test_only_the_summary_when_the_person_prefers(rig):
    rig.svc.configure(aloud="resumo")
    rig.say("longa")
    assert rig.spoken == ["Um."] and rig.snap()["aloud"] == "resumo"


# ─── The call ─────────────────────────────────────────────────────────────────

def test_a_call_hears_answers_and_hears_again(rig):
    done, _broke, _gone, beep = rig.call()
    assert rig.snap()["call"] and beep
    done("olá")
    assert wait_for(lambda: len(rig.calls) == 2)
    assert rig.calls[1][3] is False and rig.last()["who"] == "ai" and rig.spoken
    assert rig.snap()["messages"][0]["text"] == "olá"  # without what was told to the AI about the call


def test_the_ai_knows_it_is_a_call(rig):
    rig.call()[0]("olá")
    assert wait_for(lambda: len(rig.calls) == 2)
    assert "Ligação" in rig.last()["text"]  # the fake repeats what it got
    rig.svc.hang_up()
    assert "Ligação" not in rig.say("oi")["messages"][-1]["text"]


def test_a_call_speaks_everything_even_if_only_the_summary_was_chosen(rig):
    rig.svc.configure(aloud="resumo")
    rig.call()[0]("longa")
    assert wait_for(lambda: len(rig.calls) == 2) and " ".join(rig.spoken) == "Um. Dois. Três."


def test_saying_so_ends_the_call(rig):
    rig.call()[0]("encerrar a chamada")
    assert not rig.snap()["call"] and rig.hung == 1 and rig.spoken == ["Até mais."] and rig.snap()["messages"] == []


def test_silence_ends_the_call(rig):
    rig.call()[2](False)
    assert not rig.snap()["call"] and rig.hung == 1 and "ninguém falou" in rig.spoken[0]


def test_hushing_the_speech_goes_back_to_hearing(rig):
    rig.call()[2](True)
    assert rig.snap()["call"] and len(rig.calls) == 2


def test_noise_without_words_is_not_sent(rig):
    rig.call()[0](" . ")
    assert rig.snap()["messages"] == [] and len(rig.calls) == 2


def test_interrupting_stops_the_answer_and_hears(rig):
    rig.call()[0]("trava")
    assert wait_for(lambda: rig.snap()["partial"])
    rig.svc.interrupt()
    snap = rig.snap()
    assert snap["call"] and not snap["busy"] and len(rig.calls) == 2 and rig.hung == 1


def test_what_an_old_turn_says_is_dropped(rig):
    done, broke, gone, _ = rig.call()
    rig.svc.interrupt()
    done("atrasado")
    broke("atrasado")
    gone(False)
    assert rig.snap()["call"] and rig.snap()["messages"] == [] and rig.snap()["draft"] == ""


def test_hanging_up_stops_the_answer(rig):
    rig.call()[0]("trava")
    assert wait_for(lambda: rig.snap()["partial"])
    rig.svc.hang_up()
    assert not rig.snap()["busy"] and not rig.snap()["call"] and rig.hung == 1


@pytest.mark.parametrize("text", ["login", "limite", "morre"])
def test_a_failure_ends_the_call_and_tells(rig, text):
    rig.call()[0](text)
    assert wait_for(lambda: not rig.snap()["call"]) and "ligação caiu" in rig.spoken[-1]
    assert rig.hung == 1 and rig.snap()["draft"] == text


def test_a_microphone_that_breaks_ends_the_call_and_keeps_the_text(rig):
    rig.call()[1]("meia frase")
    assert not rig.snap()["call"] and rig.snap()["draft"] == "meia frase"


def test_changing_what_it_may_touch_does_not_leave_the_call_hanging(rig):
    rig.call()[0]("trava")
    assert wait_for(lambda: rig.snap()["partial"])
    rig.svc.configure(level="pastas", folders=[str(rig.proj)])
    assert rig.snap()["call"] and len(rig.calls) == 2


@pytest.mark.parametrize("act", [lambda s: s.new(), lambda s: s.close(), lambda s: s.configure(provider="claude") and s.new()])
def test_these_end_the_call(rig, act):
    rig.call()
    act(rig.svc)
    assert not rig.snap()["call"] and rig.hung == 1


def test_a_call_needs_the_tool_ready(rig):
    rig.states["claude"] = "out"
    with pytest.raises(chat_provider.Problem):
        rig.svc.call()
    assert rig.calls == [] and not rig.snap()["call"]


def test_a_call_that_cannot_hear_does_not_start(rig, monkeypatch):
    import voice

    def off(*_a):
        raise voice.Unavailable("Ligue a voz na página Voz")
    monkeypatch.setattr(rig.svc, "_hear", off)
    with pytest.raises(voice.Unavailable):
        rig.svc.call()
    assert not rig.snap()["call"]


def test_nobody_writes_during_an_answer_of_the_call(rig):
    rig.call()[0]("trava")
    with pytest.raises(am.Conflict):
        rig.svc.send("oi")


def test_writing_during_the_call_is_answered_aloud_too(rig):
    rig.call()
    rig.say("oi")
    assert rig.hung == 1 and len(rig.calls) == 2 and rig.spoken  # the microphone closed while it thought


# ─── Asked through the voice assistant ────────────────────────────────────────

def test_asked_by_voice_is_answered_aloud_even_when_the_page_is_silent(rig):
    rig.svc.configure(speak=False)
    rig.svc.asked("olá")
    assert wait_for(lambda: not rig.snap()["busy"]) and "Ligação." in " ".join(rig.spoken)  # told it is by voice
    assert rig.snap()["messages"][0]["text"] == "olá" and rig.more == []
    rig.spoken.clear()
    rig.say("oi")
    assert rig.spoken == []  # the page itself goes on silent


def test_a_question_waits_for_the_answer(rig):
    rig.svc.asked("pergunta")
    assert wait_for(lambda: len(rig.more) == 1)
    rig.more[0]("olá")
    assert wait_for(lambda: len(rig.snap()["messages"]) == 4)


def test_typed_questions_do_not_open_the_microphone(rig):
    rig.say("pergunta")
    assert rig.more == []


def test_asked_by_voice_says_when_it_cannot(rig):
    rig.states["claude"] = "out"
    rig.svc.asked("olá")
    assert "página Conversa" in rig.spoken[-1] and rig.snap()["messages"] == []


@pytest.mark.parametrize("text", ["login", "limite", "morre"])
def test_asked_by_voice_tells_a_failure(rig, text):
    rig.svc.asked(text)
    assert wait_for(lambda: rig.spoken and "página Conversa" in rig.spoken[-1])


def test_asked_while_answering(rig):
    rig.svc.send("trava")
    rig.svc.asked("olá")
    assert "respondendo" in rig.spoken[-1] and len(rig.snap()["messages"]) == 1


def test_an_order_goes_with_what_the_person_said(rig):
    rig.say("um")
    rig.say("dois")
    rig.svc.send("trava")
    assert rig.svc.order(rig.svc.token, "iniciar Email-agent") == {"ok": True, "text": "Feito."}
    assert rig.obeyed == [("iniciar Email-agent", ["dois", "trava"])]
    with pytest.raises(chat.Refused):
        rig.svc.order("outro", "iniciar Email-agent")
    rig.svc.stop()
    with pytest.raises(chat.Refused):  # the conversation is over
        rig.svc.order(rig.svc.token, "iniciar Email-agent")


def test_an_order_that_was_refused_says_why(rig, monkeypatch):
    from voice_actions import Problem

    def no(_text, _said):
        raise Problem("A pessoa não pediu isso")
    monkeypatch.setattr(rig.svc, "_obey", no)
    rig.svc.send("trava")
    assert rig.svc.order(rig.svc.token, "parar tudo") == {"ok": False, "text": "A pessoa não pediu isso"}
