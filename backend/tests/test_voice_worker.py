"""The listening loop with fake microphone, recognizer and speaker (no voice library needed).

A block is one character: "." is silence, anything else is speech."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import voice_worker as vw

BACKEND = Path(vw.__file__).parent


def speech(blocks):
    loud = [i for i, b in enumerate(blocks) if b != "."]
    return (loud[0] * vw.BLOCK_S, (loud[-1] + 1) * vw.BLOCK_S) if loud else None


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


class FakeMic:
    def __init__(self, clock):
        self.clock, self.blocks, self.is_open, self.fail, self.log = clock, [], False, None, []

    def open(self, name):
        if self.fail:
            raise vw.MicError(self.fail)
        self.is_open = True
        self.log.append(f"open {name}".strip())

    def close(self):
        if self.is_open:
            self.log.append("close")
        self.is_open = False

    def read(self):
        if self.fail:
            raise vw.MicError(self.fail)
        self.clock.now += vw.BLOCK_S
        return self.blocks.pop(0) if self.blocks else "."

    def drain(self):
        self.log.append("drain")
        self.blocks.clear()


class FakeSpeaker:
    def __init__(self, log):
        self.log, self.fail, self.during = log, None, lambda: None

    def hush(self):
        self.log.append("hush")

    def unhush(self):
        self.log.append("unhush")

    def beep(self, volume):
        self.log.append("beep")

    def prepare(self, voice):
        self.prepared = voice

    def say(self, text, voice, volume, then=""):
        self.during()
        if self.fail:
            raise vw.VoiceError(self.fail)
        self.log.append(f"say {text} [{voice} {volume}]")


class Rig:
    def __init__(self):
        self.clock, self.sent = Clock(), []
        self.mic = FakeMic(self.clock)
        self.speaker = FakeSpeaker(self.mic.log)
        self.loop = vw.Loop(self.mic, lambda blocks, hints, careful=False: f"{''.join(blocks).strip('.')}|{hints}{'!' if careful else ''}",
                            self.speaker, self.sent.append, vw.Segmenter(speech), clock=self.clock, idle_wait=0)
        self.cmd("config", wake=False, mic="", voice="Daniel", volume=80, hints="H")

    def cmd(self, name, **fields):
        self.loop.inbox.put({"cmd": name, **fields})
        self.loop.step()

    def run(self, seconds):
        end = self.clock.now + seconds
        while self.clock.now < end:
            before = self.clock.now
            self.loop.step()
            if self.clock.now == before:
                self.clock.now += vw.BLOCK_S  # microphone closed: only time goes by

    def events(self, kind):
        return [e for e in self.sent if e["ev"] == kind]

    def states(self):
        return [e["state"] for e in self.events("state")]


@pytest.fixture
def rig():
    return Rig()


def feed(seg, text):
    return [out for out in (seg.feed(b) for b in text) if out is not None]


def test_segmenter_cuts_on_silence_and_keeps_the_edges():
    out = feed(vw.Segmenter(speech), "." * 20 + "aaaa" + "." * 4 + "bb" + "." * 6)
    assert ["".join(x) for x in out] == ["...aaaa....bb..."]


def test_segmenter_splits_two_sentences():
    out = feed(vw.Segmenter(speech), "aaa" + "." * 8 + "bbb" + "." * 8)
    assert ["".join(x).strip(".") for x in out] == ["aaa", "bbb"]


def test_segmenter_never_grows_past_the_model_window():
    out = feed(vw.Segmenter(speech), "a" * 200)
    assert len(out) == 2 and all(len(x) <= vw.MAX_S / vw.BLOCK_S for x in out)


def test_segmenter_looks_only_at_the_end_of_a_long_speech():
    """The whole of it every 0.1 s would be too much for a slow PC."""
    seen = []
    seg = vw.Segmenter(lambda blocks: (seen.append(len(blocks)), speech(blocks))[1])
    out = [x for x in (seg.feed(b, 1.5, 28) for b in "." * 20 + "a" * 120 + "." * 10 + "b" * 30 + "." * 20) if x]
    assert ["".join(x) for x in out] == ["..." + "a" * 120 + "." * 10 + "b" * 30 + "..."]
    assert max(seen) <= vw.MAX_S / vw.BLOCK_S and not seg.cut


def test_microphone_is_closed_until_asked(rig):
    rig.run(3)
    assert rig.mic.log == [] and rig.events("text") == []


def test_listen_records_from_the_click_even_during_the_beep(rig):
    rig.mic.blocks = list("abc" + "." * 10)  # speech right away
    rig.cmd("listen", seconds=8, beep=True)
    rig.run(2)
    assert rig.events("text") == [{"ev": "text", "text": "abc|H", "direct": True}]
    assert rig.mic.log == ["open", "beep", "close"]
    assert rig.states() == ["hearing", "thinking", "idle"]


def test_listen_gives_up_in_silence(rig):
    rig.cmd("listen", seconds=8, beep=False)
    rig.run(7.5)
    assert rig.events("silence") == []
    rig.run(1)
    assert rig.events("silence") == [{"ev": "silence"}] and not rig.mic.is_open


def test_speech_that_starts_in_time_can_finish_late(rig):
    rig.mic.blocks = list("." * 78 + "a" * 15)
    rig.cmd("listen", seconds=8, beep=False)
    rig.run(11)
    assert [e["text"] for e in rig.events("text")] == ["a" * 15 + "|H"] and rig.events("silence") == []


def test_cancel_closes_the_microphone_without_text(rig):
    rig.mic.blocks = list("aaaaaaaaaaaaaaaaaaaaaaaaaaa")
    rig.cmd("listen", seconds=8, beep=False)
    rig.run(1)
    rig.cmd("cancel")
    rig.run(2)
    assert not rig.mic.is_open and rig.events("text") == [] and rig.states()[-1] == "idle"


def test_wake_mode_keeps_listening_and_marks_text_as_not_direct(rig):
    rig.cmd("config", wake=True, mic="Quadcast", voice="Daniel", volume=80, hints="H")
    rig.mic.blocks = list("aa" + "." * 8 + "bb" + "." * 8)
    rig.run(3)
    assert [(e["text"], e["direct"]) for e in rig.events("text")] == [("aa|H", False), ("bb|H", False)]
    assert rig.mic.log == ["open Quadcast"] and rig.states() == ["waiting"]


def test_turning_wake_off_closes_the_microphone(rig):
    rig.cmd("config", wake=True, mic="", voice="Daniel", volume=80, hints="H")
    rig.run(1)
    rig.cmd("config", wake=False, mic="", voice="Daniel", volume=80, hints="H")
    rig.run(1)
    assert not rig.mic.is_open and rig.states()[-1] == "idle"


def test_changing_the_microphone_reopens_it(rig):
    for name in ("A", "B"):
        rig.cmd("config", wake=True, mic=name, voice="Daniel", volume=80, hints="H")
        rig.run(1)
    assert rig.mic.log == ["open A", "close", "open B"]


def test_it_does_not_hear_itself(rig):
    rig.cmd("config", wake=True, mic="", voice="Daniel", volume=80, hints="H")
    rig.run(1)
    rig.speaker.during = lambda: rig.mic.blocks.extend("eco" + "." * 8)
    rig.cmd("say", text="Executando X", listen=0)
    rig.run(3)
    assert rig.events("text") == [] and "say Executando X [Daniel 80]" in rig.mic.log
    assert rig.states() == ["waiting", "speaking", "waiting"]


def test_say_can_listen_for_the_answer(rig):
    rig.cmd("say", text="Qual deles?", listen=6)
    rig.mic.blocks = list("sim" + "." * 8)
    rig.run(2)
    assert rig.events("text") == [{"ev": "text", "text": "sim|H", "direct": True}]
    assert not rig.mic.is_open


def test_microphone_failure_is_reported_once_and_recovers(rig):
    rig.cmd("config", wake=True, mic="", voice="Daniel", volume=80, hints="H")
    rig.run(1)
    rig.mic.fail = "sumiu"
    rig.run(12)
    assert rig.events("error") == [{"ev": "error", "code": "mic", "msg": "sumiu"}]
    rig.mic.fail = None
    rig.run(6)
    assert rig.states()[-1] == "waiting" and rig.sent[-1]["ev"] == "state" and rig.mic.is_open


def test_microphone_failure_on_the_button(rig):
    rig.mic.fail = "sem microfone"
    rig.cmd("listen", seconds=8, beep=True)
    rig.run(10)
    assert rig.events("error") == [{"ev": "error", "code": "mic", "msg": "sem microfone"}]
    rig.mic.fail = None
    rig.mic.blocks = list("aa" + "." * 8)
    rig.cmd("listen", seconds=8, beep=False)
    rig.run(2)
    assert len(rig.events("text")) == 1


def test_click_while_the_microphone_is_missing_always_gets_an_answer(rig):
    rig.cmd("config", wake=True, mic="", voice="Daniel", volume=80, hints="H")
    rig.mic.fail = "sumiu"
    rig.run(1)
    rig.cmd("listen", seconds=8, beep=True)
    assert len(rig.events("error")) == 2  # the dashboard is waiting: silence would leave it stuck


def test_microphone_lost_while_listening_is_not_shown_as_listening(rig):
    rig.cmd("listen", seconds=8, beep=False)
    rig.run(1)
    rig.mic.fail = "sumiu"
    rig.run(1)
    assert len(rig.events("error")) == 1 and rig.states()[-1] == "idle"


def test_speaking_without_a_microphone_ends(rig):
    rig.cmd("config", wake=True, mic="", voice="Daniel", volume=80, hints="H")
    rig.mic.fail = "sumiu"
    rig.run(1)
    rig.cmd("say", text="Olá", listen=0)
    rig.run(1)
    assert rig.states()[-2:] == ["speaking", "idle"]


@pytest.mark.parametrize("wake", [False, True])
def test_changing_the_microphone_while_listening_goes_on_with_the_new_one(rig, wake):
    rig.cmd("listen", seconds=8, beep=False)
    rig.run(1)
    rig.cmd("config", wake=wake, mic="B", voice="Daniel", volume=80, hints="H")
    rig.mic.blocks = list("aa" + "." * 8)
    rig.run(2)
    assert "open B" in rig.mic.log and [e["text"] for e in rig.events("text")] == ["aa|H"]


def test_changing_the_microphone_keeps_the_time_limit(rig):
    rig.cmd("listen", seconds=8, beep=False)
    rig.run(1)
    rig.cmd("config", wake=False, mic="B", voice="Daniel", volume=80, hints="H")
    rig.run(9)
    assert len(rig.events("silence")) == 1 and not rig.mic.is_open


def test_no_voice_is_reported_and_the_answer_is_still_heard(rig):
    rig.speaker.fail = "nenhuma voz"
    rig.cmd("say", text="Qual deles?", listen=6)
    rig.mic.blocks = list("sim" + "." * 8)
    rig.run(2)
    assert rig.events("error") == [{"ev": "error", "code": "voice", "msg": "nenhuma voz"}]
    assert len(rig.events("text")) == 1


def test_recognizer_crash_does_not_stop_the_loop(rig):
    def boom(*_):
        raise RuntimeError("x")
    rig.loop.recognize = boom
    rig.mic.blocks = list("aa" + "." * 8)
    rig.cmd("listen", seconds=8, beep=False)
    rig.run(2)
    assert rig.events("text") == [{"ev": "text", "text": "", "direct": True}]


def test_end_of_input_stops_and_closes(rig):
    rig.cmd("config", wake=True, mic="", voice="Daniel", volume=80, hints="H")
    rig.run(1)
    rig.loop.inbox.put(None)
    assert rig.loop.step() is False and not rig.mic.is_open


def test_the_voice_is_made_ready_before_it_is_needed(rig):
    rig.cmd("config", wake=True, mic="", voice="Natural feminina", volume=80, hints="H")
    assert rig.speaker.prepared == "Natural feminina"


class FakeSynth:
    fail = None

    def __init__(self, folder):
        if FakeSynth.fail == "abrir":
            raise MemoryError

    def wav(self, text, style):
        if FakeSynth.fail == "falar":
            raise RuntimeError("onnx")
        return f"{style}:{text}".encode()


@pytest.fixture
def speaker(monkeypatch):
    s, played = object.__new__(vw.Speaker), []
    s._natural, s.played, s._ahead = None, played, None

    async def windows(text, voice):
        return f"{voice}:{text}".encode()
    monkeypatch.setattr(s, "voices", lambda: [("Maria", "pt-BR"), ("Daniel", "pt-BR")], raising=False)
    monkeypatch.setattr(s, "_wav", windows, raising=False)
    monkeypatch.setattr(s, "_play", lambda wav, volume: played.append((wav.decode(), volume)), raising=False)
    monkeypatch.setattr(vw.voice_natural, "ready", lambda: True)
    monkeypatch.setattr(vw, "_synth", FakeSynth)
    monkeypatch.setattr(FakeSynth, "fail", None)
    return s


def test_natural_voices_speak(speaker):
    speaker.say("Oi", "Natural masculina", 80)
    speaker.say("Oi", "Natural feminina", 80)
    speaker.say("Oi", "Maria", 80)
    assert [p[0] for p in speaker.played] == ["M5:Oi", "F5:Oi", "Maria:Oi"]
    assert speaker.played[0][1] > 80 == speaker.played[2][1]  # they are recorded lower


@pytest.mark.parametrize("fail", ["abrir", "falar"])
@pytest.mark.parametrize("voice,instead", [("Natural masculina", "Daniel"), ("Natural feminina", "Maria")])
def test_broken_natural_voice_never_leaves_it_silent(speaker, monkeypatch, fail, voice, instead):
    monkeypatch.setattr(FakeSynth, "fail", fail)
    speaker.prepare(voice)
    with pytest.raises(vw.VoiceError, match="voz do Windows"):
        speaker.say("Oi", voice, 80)
    assert [p[0] for p in speaker.played] == [f"{instead}:Oi"]


def test_natural_voice_without_the_files_uses_windows_quietly(speaker, monkeypatch):
    monkeypatch.setattr(vw.voice_natural, "ready", lambda: False)
    speaker.say("Oi", "Natural masculina", 80)
    assert [p[0] for p in speaker.played] == ["Daniel:Oi"]


def test_leaving_the_natural_voice_frees_its_memory(speaker):
    speaker.prepare("Natural masculina")
    assert speaker._natural
    speaker.prepare("Daniel")
    assert speaker._natural is None


# ── long answers, and making it stop ──

def test_long_answers_are_said_one_sentence_at_a_time(rig):
    rig.cmd("say", text="Bom dia! São 8 horas. Raptor v2.0 parou: erro 3.", listen=0)
    assert [x for x in rig.mic.log if x.startswith("say")] == [
        "say Bom dia! [Daniel 80]", "say São 8 horas. [Daniel 80]", "say Raptor v2.0 parou: erro 3. [Daniel 80]"]


def test_cancel_stops_the_answer_and_the_question(rig):
    def click():
        rig.loop.order({"cmd": "cancel"})
    rig.speaker.during = click
    rig.cmd("say", text="Um. Dois. Três. Quer ouvir o resto?", listen=6)
    rig.run(1)
    assert sum(x.startswith("say") for x in rig.mic.log) == 1 and rig.mic.log[-1] == "unhush"
    assert not rig.mic.is_open and rig.states()[-1] == "idle"
    rig.speaker.during = lambda: None
    rig.cmd("say", text="De novo.", listen=0)
    assert rig.mic.log[-1] == "say De novo. [Daniel 80]"


def test_closing_the_dashboard_stops_the_answer(rig):
    rig.speaker.during = lambda: rig.loop.order(None)
    rig.loop.order({"cmd": "say", "text": "Um. Dois.", "listen": 0})
    assert rig.loop.step() and not rig.loop.step()
    assert sum(x.startswith("say") for x in rig.mic.log) == 1


def test_natural_voice_gets_the_numbers_in_words(speaker):
    speaker.say("Você tem 59 e-mails", "Natural masculina", 80)
    speaker.say("Você tem 59 e-mails", "Daniel", 80)
    assert [p[0] for p in speaker.played] == ["M5:Você tem cinquenta e nove e-mails", "Daniel:Você tem 59 e-mails"]


def test_sound_can_be_cut_short(monkeypatch):
    """The real player, silent: a click must not wait for the end of the sentence."""
    np = pytest.importorskip("numpy")
    if sys.platform != "win32":
        pytest.skip("Windows")
    import io
    import threading
    import time
    import wave
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(np.zeros(16000 * 5, np.int16).tobytes())
    stop = threading.Event()
    threading.Timer(0.3, stop.set).start()
    start = time.monotonic()
    vw.play(out.getvalue(), stop)
    assert 0.2 < time.monotonic() - start < 1.5


def test_choose_voice():
    voices = [("Zira", "en-US"), ("Maria", "pt-BR"), ("Daniel", "pt-BR")]
    assert vw.choose_voice("Daniel", voices) == "Daniel"
    assert vw.choose_voice("Alguém", voices) == "Maria"
    assert vw.choose_voice("Alguém", voices[:1]) is None


def test_without_the_libraries_it_says_so_and_exits(tmp_path):
    for name in ("numpy", "sounddevice", "faster_whisper"):
        (tmp_path / f"{name}.py").write_text("raise ImportError('faltando')", encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(tmp_path), "PYTHONIOENCODING": "utf-8"}
    res = subprocess.run([sys.executable, str(BACKEND / "voice_worker.py")], input="", capture_output=True,
                         text=True, encoding="utf-8", env=env, timeout=30)
    ev = json.loads(res.stdout.splitlines()[0])
    assert ev["ev"] == "error" and ev["code"] == "model" and res.returncode == 3


def test_works_without_the_video_library(monkeypatch):
    """The program leaves "av" out (GPL codecs); faster-whisper only imports it, to open audio files."""
    import importlib.util
    import sys
    monkeypatch.delitem(sys.modules, "av", raising=False)
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    vw._allow_no_av()
    assert "av" in sys.modules
    monkeypatch.setitem(sys.modules, "av", "de verdade")
    vw._allow_no_av()
    assert sys.modules["av"] == "de verdade"


def test_speaking_still_works_after_the_microphone_was_opened():
    """Opening it restarts PortAudio, which used to shut down the part of Windows that speaks: the process
    died in the middle of the answer and nobody heard it."""
    pytest.importorskip("winrt.windows.media.speechsynthesis")
    pytest.importorskip("sounddevice")
    code = """if 1:
        import asyncio, numpy, sounddevice, voice_worker as w
        speaker, mic = w.Speaker(numpy), w.Mic(sounddevice)
        voices = speaker.voices()
        for _ in range(3):
            try:
                mic.open("um microfone que nao existe")
            except w.MicError:
                pass
            assert speaker.voices() == voices
            if voices:
                assert len(asyncio.run(speaker._wav("Oi", voices[0][0]))) > 1000
        print("falou")"""
    r = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "falou" in r.stdout, f"{r.returncode & 0xffffffff:#x} {r.stderr[-300:]}"


# ─── A long dictation (the Conversa page) ─────────────────────────────────────

def test_long_listen_is_heard_whole_until_the_pause(rig):
    """In pieces, each one loses the sense of the others and comes out worse."""
    rig.mic.blocks = list("aa" + "." * 12 + "bb" + "." * 12 + "cc" + "." * 60)
    rig.cmd("listen", seconds=8, beep=False, long=True)
    rig.run(8)
    gap = "." * 12
    assert rig.events("text") == [{"ev": "text", "text": f"aa{gap}bb{gap}cc|H!", "direct": True, "more": True}]
    assert rig.events("silence") == [{"ev": "silence"}] and not rig.mic.is_open
    assert rig.states() == ["hearing", "idle"]


def test_long_listen_takes_speech_without_a_pause(rig):
    rig.mic.blocks = list("a" * 400 + "." * 60)
    rig.cmd("listen", seconds=8, beep=False, long=True)
    rig.run(46)
    assert sum(e["text"].count("a") for e in rig.events("text")) == 400 and len(rig.events("silence")) == 1


def test_long_listen_stops_at_120_seconds(rig):
    rig.mic.blocks = list(("a" * 10 + "." * 10) * 100)
    rig.cmd("listen", seconds=8, beep=False, long=True)
    rig.run(119)
    assert rig.events("silence") == []
    rig.run(12)
    assert len(rig.events("silence")) == 1 and not rig.mic.is_open


def test_a_conversation_goes_without_the_names_as_hints(rig):
    """In the measures they pulled the words to them when the voice came from far."""
    rig.mic.blocks = list("aa" + "." * 30)
    rig.cmd("listen", seconds=8, beep=False, long=True, hints=False)
    rig.run(4)
    assert [e["text"] for e in rig.events("text")] == ["aa|!"]


def test_long_listen_gives_up_when_nobody_speaks(rig):
    rig.cmd("listen", seconds=8, beep=False, long=True)
    rig.run(9)
    assert rig.events("text") == [] and len(rig.events("silence")) == 1


def test_the_next_listen_is_short_again(rig):
    rig.cmd("listen", seconds=8, beep=False, long=True)
    rig.cmd("cancel")
    rig.mic.blocks = list("aa" + "." * 12 + "bb" + "." * 12)
    rig.cmd("listen", seconds=8, beep=False)
    rig.run(3)
    assert rig.events("text") == [{"ev": "text", "text": "aa|H", "direct": True}]
