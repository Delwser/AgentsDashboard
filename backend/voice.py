"""The voice assistant: keeps the voice process alive, leads the conversation and starts the agents.

The process (voice_worker.py) only hears and speaks. What it hears is only ever used to pick one of
the registered agents. Talk that isn't addressed to the assistant is dropped: not kept, not logged.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import subprocess
import sys
import threading
import time
from collections import deque
from typing import Callable, Dict, List, Optional

import agent_manager as am
import paths
import voice_config
import voice_natural
from voice_text import VoiceAgent, hints, is_yes, norm, pick, refuses, understand

MODEL_FILE = paths.MODELS / "voz-small" / "model.bin"
LIBRARIES = ("faster_whisper", "sounddevice", "winrt")
BUTTON_S = 8          # to start speaking after the click
ANSWER_S = 6          # to answer a question, or to give the order after the name
CHECK_S = 1.5         # the agent must survive this long before we say it is running
RESTART_S = (2, 4, 8)
STABLE_S = 60
HISTORY = 20
NO_LIBS = 3           # exit code of voice_worker.py
_installed = False


class Unavailable(Exception):
    """The voice can't be used right now; the message says why."""


def installed() -> bool:
    global _installed
    if not _installed:
        importlib.invalidate_caches()  # it may have been installed with the dashboard open
        _installed = MODEL_FILE.exists() and all(importlib.util.find_spec(m) for m in LIBRARIES)
    return _installed


class WorkerProcess:
    def __init__(self, on_event: Callable, on_exit: Callable):
        self._lock = threading.Lock()
        self._proc = subprocess.Popen(
            [paths.PYTHON, str(paths.ROOT / "backend" / "voice_worker.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
        threading.Thread(target=self._read, args=(on_event, on_exit), daemon=True, name="voice-reader").start()

    def _read(self, on_event: Callable, on_exit: Callable) -> None:
        for line in self._proc.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue  # a library printing something
            if isinstance(event, dict) and "ev" in event:
                try:
                    on_event(event)
                except Exception as e:  # noqa: BLE001 - keep hearing whatever happens
                    print(f"[voz] {type(e).__name__}: {e}")
        on_exit(self._proc.wait())

    def send(self, order: Dict) -> None:
        with self._lock:
            try:
                self._proc.stdin.write(json.dumps(order, ensure_ascii=False) + "\n")
                self._proc.stdin.flush()
            except (OSError, ValueError):
                pass  # it died; on_exit takes care

    def stop(self) -> None:
        """End of input is the order to quit; whoever doesn't obey is killed."""
        with self._lock:
            try:
                self._proc.stdin.close()
            except OSError:
                pass

        def finish() -> None:
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        threading.Thread(target=finish, daemon=True, name="voice-stop").start()


def _timer(seconds: float, fn: Callable) -> None:
    t = threading.Timer(seconds, fn)
    t.daemon = True
    t.start()


class VoiceService:
    def __init__(self, worker_factory: Callable = WorkerProcess, timer: Callable = _timer, check_s: float = CHECK_S):
        self._factory, self._timer, self._check_s = worker_factory, timer, check_s
        self._lock = threading.RLock()
        self._show: Callable = lambda snap: None
        self._agents_changed: Callable = lambda: None
        self._started = False
        self._worker = None
        self._run = 0                       # number of the current process: events from older ones are dropped
        self._failures, self._ready_at, self._restarting, self._dead = 0, None, False, False
        self._state = "off"
        self._error: Optional[Dict] = None
        self._mics: List[str] = []
        self._voices: List[str] = []
        self._history: deque = deque(maxlen=HISTORY)
        self.expecting = False              # an answer to a `listen` is on its way
        self._testing = False
        self._test: Optional[Dict] = None
        self._question = None               # ("choose", [agents]) | ("confirm", agent)
        self._starting = False

    # ── for the dashboard ──
    def start(self, show: Callable, agents_changed: Callable) -> None:
        self._show, self._agents_changed, self._started = show, agents_changed, True
        self.refresh()

    def stop(self) -> None:
        with self._lock:
            self._started = False
            self._close()

    def refresh(self) -> None:
        """Settings or agents changed: match the process to them."""
        with self._lock:
            if not self._started:
                return
            cfg = voice_config.load()
            if not cfg["enabled"] or not installed():
                self._close()
            else:
                if self._worker is None and not self._restarting and not self._dead:
                    self._open()
                self._send_config(cfg)
            self._changed()

    def listen(self, test: bool = False) -> None:
        if not installed():
            raise Unavailable("A voz ainda não foi instalada. Rode o instalar_voz.bat")
        with self._lock:
            if not voice_config.load()["enabled"]:
                raise Unavailable("Ligue a voz na página Voz")
            if self._worker is None and self._dead:
                raise Unavailable((self._error or {}).get("msg", "A voz não está funcionando"))
            if self._ready_at is None:
                raise Unavailable("A voz ainda está carregando")
            if self.expecting or self._starting or self._state in ("hearing", "thinking", "speaking"):
                return
            self._question, self._testing = None, test
            if test:
                self._test = None
            self._listen(BUTTON_S)
            self._changed()

    def cancel(self) -> None:
        with self._lock:
            self._forget()
            if self._worker:
                self._worker.send({"cmd": "cancel"})
            self._changed()

    def sample(self) -> None:
        with self._lock:
            if self._ready_at is None:
                raise Unavailable("Ligue a voz para ouvir")
            self._say(f"Olá, eu sou o {voice_config.load()['name']}")

    def download_natural(self) -> None:
        def done() -> None:
            voice_config.update(voice=voice_natural.VOICES[0].name)  # who asked for it wants to hear it
            self.refresh()
        voice_natural.install(self._changed, done)

    def snapshot(self) -> Dict:
        cfg = voice_config.load()
        with self._lock:
            state = self._state
            if self._starting:
                state = "thinking"
            voices = list(self._voices)
            if voice_natural.ready() and (voices or self._ready_at is not None):
                voices = [v.name for v in voice_natural.VOICES] + voices
            return {**cfg, "installed": installed(), "state": state, "error": self._error, "mics": list(self._mics),
                    "voices": voices, "natural": voice_natural.state(), "history": list(self._history), "test": self._test}

    # ── process ──
    def _open(self) -> None:
        self._run += 1
        run = self._run
        self._state, self._ready_at = "loading", None
        try:
            self._worker = self._factory(lambda ev: self.on_event(ev, run), lambda code: self._on_exit(code, run))
        except OSError as e:
            self._worker, self._dead, self._state = None, True, "off"
            self._error = {"code": "worker", "msg": f"Não consegui abrir a voz ({type(e).__name__})"}

    def _close(self) -> None:
        self._run += 1
        if self._worker:
            self._worker.stop()
        self._worker, self._ready_at, self._state, self._error = None, None, "off", None
        self._failures, self._restarting, self._dead = 0, False, False
        self._forget()

    def _forget(self) -> None:
        self.expecting, self._testing, self._question = False, False, None

    def _send_config(self, cfg: Dict) -> None:
        if self._worker:
            self._worker.send({"cmd": "config", "wake": cfg["wake"], "mic": cfg["mic"], "voice": cfg["voice"],
                               "volume": cfg["volume"], "hints": hints(cfg["name"], self._agents(cfg))})

    def _on_exit(self, code: int, run: int) -> None:
        with self._lock:
            if run != self._run:
                return  # we closed it
            if self._ready_at and time.monotonic() - self._ready_at >= STABLE_S:
                self._failures = 0
            self._worker, self._ready_at = None, None
            self._forget()
            if code == NO_LIBS or self._failures >= len(RESTART_S):
                self._dead, self._state = True, "off"
                if code != NO_LIBS:
                    self._error = {"code": "worker", "msg": "A voz parou de funcionar. Desligue e ligue de novo"}
            else:
                self._restarting, self._state = True, "loading"
                wait = RESTART_S[self._failures]
                self._failures += 1
                self._timer(wait, lambda: self._restart(run))
            self._changed()

    def _restart(self, run: int) -> None:
        with self._lock:
            if run != self._run:
                return  # switched off meanwhile
            self._restarting = False
            self.refresh()

    # ── events ──
    def on_event(self, ev: Dict, run: Optional[int] = None) -> None:
        with self._lock:
            if run is not None and run != self._run:
                return
            kind = ev["ev"]
            if kind == "text":
                self._on_text(ev.get("text", ""), bool(ev.get("direct")))
                return
            if kind == "ready":
                self._mics, self._voices = ev.get("mics", []), ev.get("voices", [])
                self._ready_at, self._error = time.monotonic(), None
                if self._state == "loading":
                    self._state = "idle"
            elif kind == "state":
                self._state = ev.get("state", "idle")
                if self._error and self._error["code"] == ("voice" if self._state == "speaking" else "mic"):
                    self._error = None
            elif kind == "silence":
                if self._testing:
                    self._test = {"text": "", "kind": "silence", "agents": []}
                self._forget()
            elif kind == "error":
                self._error = {"code": ev.get("code", ""), "msg": ev.get("msg", "")}
                if self._error["code"] == "mic":
                    self._forget()
            self._changed()

    def _on_text(self, text: str, direct: bool) -> None:
        if direct != self.expecting or self._starting:
            return  # answer to something already cancelled, or talk caught in the middle of a conversation
        testing, question = self._testing, self._question
        self._forget()
        cfg = voice_config.load()
        if question and not testing:
            self._on_answer(text, question, cfg)
            return
        intent = understand(text, cfg["name"], self._agents(cfg), addressed=direct)
        if testing:
            self._test = {"text": text, "kind": intent.kind, "agents": [a.name for a in intent.agents]}
            self._changed()
        elif intent.kind == "called":
            self._listen(ANSWER_S)
            self._changed()
        elif intent.kind == "unclear":
            self._say("Não entendi", text)
        elif intent.kind == "unknown":
            self._say("Não encontrei esse agente", text)
        elif intent.kind == "choose":
            names = [a.name for a in intent.agents]
            if len(names) > 4:
                self._say("Vários agentes combinam. Diga o nome completo", text)
            else:
                self._ask(f"Qual deles: {', '.join(names[:-1])} ou {names[-1]}?", ("choose", intent.agents), text)
        elif intent.kind in ("start", "ask"):
            self._propose(intent.agents[0], text, cfg, asked=intent.kind == "ask")

    def _on_answer(self, text: str, question, cfg: Dict) -> None:
        kind, about = question
        if refuses(norm(text), about if kind == "choose" else (about,)):
            self._say("Cancelado", text)
        elif kind == "choose":
            agent = pick(text, about)
            if agent:
                self._propose(agent, text, cfg, asked=False)
            else:
                self._say("Não entendi", text)
        elif is_yes(text):
            self._start_agent(about, text)
        else:
            self._say("Não entendi", text)

    # ── agents ──
    def _agents(self, cfg: Dict) -> List[VoiceAgent]:
        return [VoiceAgent(a["id"], a["name"], cfg["agents"].get(a["id"], {}).get("nick", ""))
                for a in am.list_agents()]

    def _current(self, agent: VoiceAgent) -> Optional[Dict]:
        """The agent as it is now, or None if it was deleted or renamed since it was spoken of."""
        try:
            now = am.get_agent(agent.id)
        except am.NotFound:
            return None
        return now if now["name"] == agent.name else None

    def _propose(self, agent: VoiceAgent, heard: str, cfg: Dict, asked: bool) -> None:
        now = self._current(agent)
        if now is None:
            self._say("Não encontrei esse agente", heard)
        elif now["pid"] is not None:
            self._say(f"{agent.name} já está rodando", heard)
        elif asked:
            self._ask(f"Iniciar {agent.name}?", ("confirm", agent), heard)
        elif cfg["agents"].get(agent.id, {}).get("confirm"):
            self._ask(f"Iniciar {agent.name}, confirma?", ("confirm", agent), heard)
        else:
            self._start_agent(agent, heard)

    def _start_agent(self, agent: VoiceAgent, heard: str) -> None:
        self._starting = True
        self._changed()
        threading.Thread(target=self._start_and_tell, args=(agent, heard), daemon=True, name="voice-start").start()

    def _start_and_tell(self, agent: VoiceAgent, heard: str) -> None:
        try:
            reply = self._try_start(agent)
        except Exception as e:  # noqa: BLE001 - the person is waiting for an answer
            print(f"[voz] início falhou: {type(e).__name__}: {e}")
            reply = f"Não consegui iniciar {agent.name}"
        with self._lock:
            self._starting = False
            self._say(reply, heard)
        self._agents_changed()

    def _try_start(self, agent: VoiceAgent) -> str:
        if self._current(agent) is None:
            return "Não encontrei esse agente"
        try:
            am.start_default(agent.id)
        except am.Conflict:
            return f"{agent.name} já está rodando"
        self._agents_changed()
        end = time.monotonic() + self._check_s
        while time.monotonic() < end:
            time.sleep(0.05)
            now = am.get_agent(agent.id)
            if now["pid"] is None and now["status"] != "running":  # ended, and its watcher noted how
                ok = now["status"] == "stopped" and now["exit_code"] == 0
                return f"{agent.name} já terminou" if ok else f"Não consegui iniciar {agent.name}"
        return f"Executando {agent.name}" if now["pid"] is not None else f"Não consegui iniciar {agent.name}"

    # ── talking ──
    def _listen(self, seconds: float) -> None:
        self.expecting = True
        self._worker.send({"cmd": "listen", "seconds": seconds, "beep": True})

    def _ask(self, text: str, question, heard: str) -> None:
        self._say(text, heard, listen=ANSWER_S)
        self._question = question

    def _say(self, text: str, heard: Optional[str] = None, listen: int = 0) -> None:
        self._question, self.expecting = None, bool(listen and self._worker)
        if heard is not None:
            self._history.appendleft({"at": time.strftime("%H:%M"), "heard": heard, "did": text})
        if self._worker:
            self._worker.send({"cmd": "say", "text": text, "listen": listen})
        self._changed()

    def _changed(self) -> None:
        self._show(self.snapshot())
