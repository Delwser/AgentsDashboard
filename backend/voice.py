"""The voice assistant: keeps the voice process alive, leads the conversation and starts the agents.

The process (voice_worker.py) only hears and speaks. What it hears only picks one of the known orders
(voice_commands.py), done by voice_actions.py. Talk that isn't addressed to the assistant is dropped:
not kept, not logged.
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
from datetime import datetime
from typing import Callable, Dict, List, Optional, Sequence

import agent_manager as am
import paths
import voice_config
import voice_models
import voice_natural
import voice_routines
import voice_tasks
from voice_actions import Actions, Problem, Reply
from voice_commands import QUIT, Order, asked_for, interpret, pieces, wants_yes
from voice_reports import names
from voice_text import FILLER, Intent, VoiceAgent, _after_name, hints, is_yes, norm, pick, refuses

LIBRARIES = ("faster_whisper", "sounddevice", "winrt")
BUTTON_S = 8          # to start speaking after the click
CALL_S = 120          # of silence end a call
CALL_PAUSE_S = 1.5    # of silence end a turn of it
ANSWER_S = 6          # to answer a question, or to give the order after the name
CHECK_S = 1.5         # the agent must survive this long before we say it is running
RESTART_S = (2, 4, 8)
STABLE_S = 60
HISTORY = 20
ALERT_S = 600         # the same agent failing over and over is told once in this long
PENDING = 5           # things to say later, at most
NO_LIBS = 3           # exit code of voice_worker.py
NO_CARD = "A placa de vídeo não deu certo. Por enquanto, quem ouve é o modelo leve, no processador."
TO_AI = "Enviado para a IA"
ACTS = ("start_all", "start_all_advanced", "stop_all", "stop", "restart", "task_create", "task_change", "task_done", "task_snooze")
_libraries = False


class Unavailable(Exception):
    """The voice can't be used right now; the message says why."""


def libraries() -> bool:
    """They come with the program; in the browser mode, with instalar_voz.bat."""
    global _libraries
    if not _libraries:
        importlib.invalidate_caches()  # they may have been installed with the dashboard open
        _libraries = all(importlib.util.find_spec(m) for m in LIBRARIES)
    return _libraries


def installed() -> bool:
    return voice_models.LEVE.ready() and libraries()


class WorkerProcess:
    def __init__(self, on_event: Callable, on_exit: Callable, choice: voice_models.Choice):
        self._lock = threading.Lock()
        self._proc = subprocess.Popen(
            [paths.PYTHON, str(paths.ROOT / "backend" / "voice_worker.py"), *choice], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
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
        self._question = None               # ("choose", [agents]) | ("confirm", agent) | ("reply", Reply)
        self._dictation: Optional[tuple] = None  # (who gets the text, what was said so far, who gets it if it breaks,
                                                 #  who is told that nothing was heard)
        self._ask_ai: Callable[[str], None] = lambda text: None
        self._hush_ai: Callable[[], None] = lambda: None
        self._has_ai: Callable[[], bool] = lambda: False
        self._choice = voice_models.LIGHT   # what the process was opened with
        self._no_card = False               # the card failed: the light model, until the choice changes
        self._using: Optional[Dict] = None  # what it says it opened
        self.in_call = False                # the Conversa page is in a call: nothing becomes an order
        self._then: Optional[Dict] = None   # the order to listen, once everything has been spoken
        self._starting = False              # an order is being carried out
        self._pending: deque = deque(maxlen=PENDING)  # replies waiting for the conversation to end
        self._last = ""                     # what "repete" repeats
        self._crashes: Optional[Dict[str, tuple]] = None  # failures already seen; None until the first look
        self._alerted: Dict[str, datetime] = {}
        self.actions = Actions(self._announce, check_s)
        self.actions.agents_changed = lambda: self._agents_changed()
        self.actions.failure_told = self._failure_told

    # ── for the dashboard ──
    def start(self, show: Callable, agents_changed: Callable) -> None:
        self._show, self._agents_changed, self._started = show, agents_changed, True
        self.refresh()

    def stop(self) -> None:
        with self._lock:
            self._started = False
            self._close()

    def link(self, ask: Callable[[str], None], hush: Callable[[], None], there: Callable[[], bool]) -> None:
        """The AI of the Conversa page. `there`: the module is installed."""
        self._ask_ai, self._hush_ai, self._has_ai = ask, hush, there

    def _brain(self, cfg: Dict) -> str:
        return cfg["brain"] if self._has_ai() else "local"

    def refresh(self) -> None:
        """Settings or agents changed: match the process to them."""
        with self._lock:
            if not self._started:
                return
            cfg = voice_config.load()
            if not cfg["enabled"] or not installed():
                self._close()
            else:
                choice = voice_models.chosen(cfg["model"], cfg["device"])
                if choice != self._choice:
                    self._choice, self._no_card = choice, False
                    self._close()
                if self._worker is None and not self._restarting and not self._dead:
                    self._open()
                self._send_config(cfg)
            self._changed()

    def _need_microphone(self) -> None:
        if not installed():
            raise Unavailable("Falta baixar a voz. O botão está na página Voz" if libraries()
                              else "A voz ainda não foi instalada. Rode o instalar_voz.bat")
        if not voice_config.load()["enabled"]:
            raise Unavailable("Ligue a voz na página Voz")
        if self._worker is None and self._dead:
            raise Unavailable((self._error or {}).get("msg", "A voz não está funcionando"))
        if self._ready_at is None:
            raise Unavailable("A voz ainda está carregando")

    def listen(self, test: bool = False) -> None:
        with self._lock:
            self._need_microphone()
            if self.in_call or self.expecting or self._starting or self._state in ("hearing", "thinking", "speaking"):
                return
            self._question, self._testing = None, test
            if test:
                self._test = None
            self._listen(BUTTON_S)
            self._changed()

    def dictate(self, done: Callable[[str], None], broke: Callable[[str], None] = lambda text: None) -> None:
        """Hears until a pause and gives the whole text to `done`, or to `broke` what was heard before a failure.
        Never an order, and not kept here."""
        with self._lock:
            self._need_microphone()
            if self.in_call or self.expecting or self._starting:
                return
            if self._state == "speaking":
                self.cancel()
            self._forget()
            self.expecting, self._dictation = True, (done, [], broke, lambda spoke: None)
            self._worker.send({"cmd": "listen", "seconds": BUTTON_S, "beep": True, "long": True, "hints": False})
            self._changed()

    def hear_call(self, done: Callable[[str], None], broke: Callable[[str], None], gone: Callable[[bool], None], beep: bool) -> None:
        """One turn of a call: hears as soon as everything has been spoken. `gone`: nothing came; True if it was
        the speech that was hushed."""
        with self._lock:
            self._need_microphone()
            self._forget()
            self.in_call, self._dictation = True, (done, [], broke, gone)
            self._then = {"cmd": "listen", "seconds": CALL_S, "beep": beep, "long": True, "pause": CALL_PAUSE_S, "most": CALL_S + 120, "hints": False}
            self._flush()
            self._changed()

    def hear_answer(self, done: Callable[[str], None]) -> None:
        """What the person says to a question of the AI, as soon as it has been spoken."""
        with self._lock:
            self._need_microphone()
            self._forget()
            self._dictation = (done, [], lambda text: None, lambda spoke: None)
            self._then = {"cmd": "listen", "seconds": ANSWER_S, "beep": True, "long": True, "pause": CALL_PAUSE_S}
            self._flush()

    def order(self, text: str, said: Sequence[str]) -> str:
        """Something the AI wants the dashboard to do, in words; `said`: the person's last messages. Runs in the
        caller's thread, and tells how it went."""
        cfg = voice_config.load()
        agents = self._agents(cfg)
        order = interpret(text, cfg["name"], agents, True)
        intent, yes = order.intent, bool(said) and is_yes(said[-1])
        starts = order.id == "intent" and intent.kind in ("start", "ask")
        agent = intent.agents[0] if starts else next((a for a in agents if a.id == order.arg), None)
        if not starts and (order.id in ("intent", "repeat", "help", "why") or not order.sure):
            raise Problem("O painel não conhece esse pedido. Use, por exemplo: iniciar, parar ou reiniciar e o nome do agente; "
                          "abrir a aba tarefas; criar tarefa pagar a luz amanhã às 15h")
        if (starts or order.id in ACTS) and not asked_for("start" if starts else order.id, agent, said):
            raise Problem("A pessoa não pediu isso nas últimas mensagens. Pergunte a ela antes")
        if starts:
            if cfg["agents"].get(agent.id, {}).get("confirm") and not yes:
                raise Problem(f"Precisa de confirmação. Pergunte à pessoa: Iniciar {agent.name}, confirma?")
            reply = self.actions.start_one(agent)
            reply = reply if isinstance(reply, Reply) else Reply(reply)
        else:
            reply = self.actions.do(order)
            if order.id in ACTS and reply.answer:
                if not yes:
                    raise Problem(f"Precisa de confirmação. Pergunte à pessoa: {reply.text}")
                reply = reply.answer(said[-1]) or reply
        self._agents_changed()
        return reply.text

    def end_call(self, over: bool = True) -> None:
        """Silence, without telling the call. `over` = False: it goes on in a moment."""
        with self._lock:
            self.in_call = not over
            self._dictation = None
            self.cancel()

    def speak(self, text: str) -> bool:
        """Says it when nobody is talking. False if the voice is off."""
        with self._lock:
            if not self._worker or self._ready_at is None:
                return False
            if self._pending and self._pending[-1][1] is None:  # more of the same answer: in one go, without pauses
                text = f"{self._pending.pop()[0].text} {text}"
            self._pending.append((Reply(text), None))
            self._flush()
            return True

    def cancel(self) -> None:
        with self._lock:
            self._gone(self._state == "speaking" or self._then is not None)
            self._forget()
            self._pending.clear()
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

    def download(self, what: str) -> None:
        voice_models.PACKS[what].install(self._changed, self.refresh)

    def set_routines(self, value) -> None:
        with self._lock:
            before = voice_config.load()
            try:
                routines = voice_routines.check(value)
            except voice_routines.Bad as e:
                raise voice_config.Invalid(str(e)) from None
            for phrase in (p for r in routines for p in r["phrases"]):
                order = interpret(phrase, before["name"], self._agents(before), addressed=True)
                if order.sure and (order.id != "intent" or order.intent.kind in ("start", "choose")):
                    raise voice_config.Invalid(f"“{phrase}” já é um comando. Escolha outra frase")
            now, ids = datetime.now(), {r["id"] for r in routines}
            ran = {k: v for k, v in before["ran"].items() if k in ids}
            ran.update({rid: now.date().isoformat() for rid in voice_routines.passed(before["routines"], routines, now)})
            voice_config.update(routines=routines, ran=ran)
            self._changed()

    # ── speaking on its own ──
    def tick(self, now: datetime) -> None:
        """Every few seconds: routines whose time has come, and agents that failed."""
        with self._lock:
            cfg = voice_config.load()
            self._tell_failures(cfg, now)
            if self.in_call or not self._free():
                return
            due = voice_routines.due(cfg["routines"], cfg["ran"], now)
            if due:
                routine = due[0]  # the next one waits for the next tick
                voice_config.update(ran={**cfg["ran"], routine["id"]: now.date().isoformat()})
                self._work(lambda: self.actions.routine(routine, spoken=False), "")

    def reminder(self, tasks: Sequence[Dict], now: datetime) -> None:
        """Tasks whose reminder has just gone out as a notification."""
        alerts = voice_config.load()["alerts"]
        if not tasks or not alerts["tasks"] or voice_routines.is_quiet(alerts, now):
            return
        said = [voice_tasks.describe({**t, "priority": "none", "remind": 0}, now) for t in tasks]
        self._announce(Reply(f"Lembrete: {'; '.join(said)}." if len(said) <= 3 else f"Você tem {len(said)} lembretes de tarefas."))

    @staticmethod
    def _crashed_now() -> Dict[str, tuple]:
        return {a["id"]: (a["name"], a["started_at"], a["stopped_at"]) for a in am.list_agents()
                if a["pid"] is None and a["status"] == "crashed"}

    def _tell_failures(self, cfg: Dict, now: datetime) -> None:
        seen, self._crashes = self._crashes, self._crashed_now()
        if seen is None or not cfg["alerts"]["failures"] or voice_routines.is_quiet(cfg["alerts"], now):
            return
        new = {k: v[0] for k, v in self._crashes.items() if seen.get(k) != v
               and (k not in self._alerted or (now - self._alerted[k]).total_seconds() >= ALERT_S)}
        if new:
            self._alerted.update({k: now for k in new})
            self._announce(Reply(f"Atenção: {names(list(new.values()))} {'falhou' if len(new) == 1 else 'falharam'}."))

    def _failure_told(self, agent_id: str) -> None:
        """The person already heard about this one."""
        with self._lock:
            crash = self._crashed_now().get(agent_id)
            if crash and self._crashes is not None:
                self._crashes[agent_id] = crash

    def _announce(self, reply: Reply) -> None:
        with self._lock:
            if self._worker and reply.text:
                self._pending.append((reply, ""))
                self._flush()

    def _free(self) -> bool:
        """Nobody is talking, and nothing is being done."""
        return bool(self._worker and self._ready_at is not None and not self.expecting and not self._starting
                    and self._state in ("idle", "waiting"))

    def _flush(self) -> None:
        if self._pending and self._free():
            self._tell(*self._pending.popleft())
        if self._then and not self._pending and self._free():
            order, self._then, self.expecting = self._then, None, True
            self._worker.send(order)  # the process does one thing at a time: after what it was just told to say

    def snapshot(self) -> Dict:
        cfg = voice_config.load()
        cfg.pop("ran")
        with self._lock:
            state = self._state
            if self._starting:
                state = "thinking"
            voices = list(self._voices)
            if voice_natural.ready() and (voices or self._ready_at is not None):
                voices = [v.name for v in voice_natural.VOICES] + voices
            return {**cfg, "installed": installed(), "libraries": libraries(), "can_think": self._has_ai(), "state": state, "error": self._error, "mics": list(self._mics),
                    "voices": voices, "natural": voice_natural.state(),
                    "card": voice_models.card(), "packs": {k: p.state() for k, p in voice_models.PACKS.items()},
                    "using": self._using, "model_problem": NO_CARD if self._no_card else "",
                    "dictating": self._dictation is not None, "history": list(self._history), "test": self._test}

    # ── process ──
    def _open(self) -> None:
        self._run += 1
        run = self._run
        self._state, self._ready_at = "loading", None
        try:
            self._worker = self._factory(lambda ev: self.on_event(ev, run), lambda code: self._on_exit(code, run),
                                         voice_models.LIGHT if self._no_card else self._choice)
        except OSError as e:
            self._worker, self._dead, self._state = None, True, "off"
            self._error = {"code": "worker", "msg": f"Não consegui abrir a voz ({type(e).__name__})"}

    def _close(self) -> None:
        self._run += 1
        if self._worker:
            self._worker.stop()
        self._worker, self._ready_at, self._state, self._error, self._using = None, None, "off", None, None
        self._failures, self._restarting, self._dead = 0, False, False
        self._pending.clear()
        self._gone(False)
        self._forget()
        self.in_call = False

    def _forget(self) -> None:
        self.expecting, self._testing, self._question, self._dictation = False, False, None, None
        self._then = None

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
            if self._ready_at is None and self._choice.device == "gpu":
                self._no_card = True  # it died opening the card, without a word
            self._worker, self._ready_at = None, None
            self._deliver(broke=True)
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
                self._using = {"model": ev.get("model", self._choice.model), "device": ev.get("device", self._choice.device)}
                self._no_card = self._no_card or self._using["device"] != self._choice.device
                if self._state == "loading":
                    self._state = "idle"
            elif kind == "state":
                self._state = ev.get("state", "idle")
                if self._error and self._error["code"] == ("voice" if self._state == "speaking" else "mic"):
                    self._error = None
            elif kind == "silence":
                if self._testing:
                    self._test = {"text": "", "kind": "silence", "agents": []}
                self._deliver()
                self._forget()
            elif kind == "error":
                self._error = {"code": ev.get("code", ""), "msg": ev.get("msg", "")}
                if self._error["code"] == "mic":
                    self._deliver(broke=True)
                    self._forget()
            self._changed()
            if kind in ("ready", "state"):
                self._flush()

    def _deliver(self, broke: bool = False) -> None:
        if not self._dictation:
            return
        done, parts, failed, _gone = self._dictation
        text = " ".join(p.strip() for p in parts if p.strip())
        if text:
            threading.Thread(target=failed if broke else done, args=(text,), daemon=True, name="voice-dictation").start()
        else:
            self._gone(False)

    def _gone(self, spoke: bool) -> None:
        if self._dictation:
            threading.Thread(target=self._dictation[3], args=(spoke,), daemon=True, name="voice-dictation").start()

    def _on_text(self, text: str, direct: bool) -> None:
        if direct != self.expecting or self._starting or self.in_call and not direct:
            return  # answer to something already cancelled, or talk caught in the middle of a conversation
        if self._dictation:
            self._dictation[1].append(text)
            return
        self._understand(text, direct)

    def _said(self, text: str) -> None:
        with self._lock:
            self._understand(text, True)

    def _understand(self, text: str, direct: bool) -> None:
        testing, question = self._testing, self._question
        self._forget()
        cfg = voice_config.load()
        if question and not testing:
            self._on_answer(text, question, cfg)
            return
        order = interpret(text, cfg["name"], self._agents(cfg), direct, voice_routines.spoken(cfg["routines"]))
        intent = order.intent
        brain = self._brain(cfg)
        if brain != "local" and intent.kind not in ("ignore", "called") and order.id != "routine":
            words, rest = norm(text), _after_name(norm(text), cfg["name"])
            left = words if rest is None else rest
            if not testing and left and all(w in QUIT or w in FILLER for w in left):
                self.cancel()
                threading.Thread(target=self._hush_ai, daemon=True, name="voice-ai").start()
                return
            if brain == "nuvem" or not order.sure or order.id == "intent" and intent.kind in ("unclear", "unknown"):
                if testing:
                    self._test = {"text": text, "kind": "cloud", "agents": []}
                else:
                    self._note(text, TO_AI)
                    threading.Thread(target=self._ask_ai, args=(pieces(text, len(words) - len(left)),), daemon=True, name="voice-ai").start()
                self._changed()
                return
        if testing:
            self._test = {"text": text, "kind": intent.kind, "agents": [a.name for a in intent.agents]}
            if order.id != "intent":
                self._test = {"text": text, "kind": "command" if order.sure else "maybe",
                              "agents": [a.name for a in order.options], "title": self.actions.title(order)}
            self._changed()
        elif order.id == "repeat":
            self._tell(Reply(self._last or "Ainda não falei nada."), text)
        elif order.id != "intent":
            self._obey(order, text)
        else:
            self._on_intent(intent, text, cfg)

    def _obey(self, order: Order, heard: str) -> None:
        def do() -> Reply:
            if order.id != "routine":
                return self.actions.do(order)
            routine = next((r for r in voice_config.load()["routines"] if r["id"] == order.arg), None)
            return self.actions.routine(routine, spoken=True) if routine else Reply("Essa rotina não existe mais.")
        if order.sure or order.id in ("stop", "restart", "why"):  # these ask about the agent themselves
            self._work(do, heard)
        else:
            title = self.actions.title(order)
            self._tell(Reply(f"Você quis dizer: {title[:1].lower()}{title[1:]}?", lambda said: do() if wants_yes(said) else None), heard)

    def _on_intent(self, intent: Intent, text: str, cfg: Dict) -> None:
        if intent.kind == "called":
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
        if kind == "reply":
            words = norm(text)
            drops = words and all(w in QUIT or w in FILLER or w in ("nenhum", "nenhuma", "la", "pra", "obrigado", "obrigada") for w in words)
            if drops:
                self._say(about.no, text)
            else:
                self._work(lambda: about.answer(text) or Reply(about.no if words[:1] == ["nao"] else "Não entendi"), text)
        elif refuses(norm(text), about if kind == "choose" else (about,)):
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
        def start() -> Reply:
            return Reply("Não encontrei esse agente" if self._current(agent) is None else self.actions.start_one(agent))
        self._work(start, heard, f"Não consegui iniciar {agent.name}")

    def _work(self, do: Callable[[], Reply], heard: str, failed: str = "Não consegui fazer isso") -> None:
        """Out of the way of the voice process: it may take a while."""
        self._starting = True
        self._changed()

        def run() -> None:
            try:
                reply = do()
            except (am.NotFound, am.Conflict, am.Invalid, Problem) as e:
                reply = Reply(str(e).rstrip(".") + ".")
            except Exception as e:  # noqa: BLE001 - the person is waiting for an answer
                print(f"[voz] {type(e).__name__}: {e}")
                reply = Reply(failed)
            for agent_id, crash in self._crashed_now().items():
                if crash[0] in reply.text:
                    self._failure_told(agent_id)
            with self._lock:
                self._starting = False
                self._tell(reply, heard)
                if not reply.text:
                    self._flush()  # otherwise, once this one is spoken
            self._agents_changed()
        threading.Thread(target=run, daemon=True, name="voice-order").start()

    # ── talking ──
    def _listen(self, seconds: float) -> None:
        self.expecting, order = True, {"cmd": "listen", "seconds": seconds, "beep": True}
        if not self._testing and self._brain(voice_config.load()) != "local":  # what is said to the AI may have pauses
            self._dictation = (self._said, [], lambda text: None, lambda spoke: None)
            order.update(long=True, pause=CALL_PAUSE_S)
        self._worker.send(order)

    def _tell(self, reply: Reply, heard: Optional[str]) -> None:
        if not reply.text:
            self._changed()  # the answer comes by itself in a moment
        elif reply.answer:
            self._ask(reply.text, ("reply", reply), heard)
        else:
            self._say(reply.text, heard)

    def _ask(self, text: str, question, heard: Optional[str]) -> None:
        self._say(text, heard, listen=ANSWER_S)
        self._question = question

    def _say(self, text: str, heard: Optional[str] = None, listen: int = 0) -> None:
        self._question, self.expecting, self._last = None, bool(listen and self._worker), text
        if heard is not None:
            self._note(heard, text)
        if self._worker:
            self._worker.send({"cmd": "say", "text": text, "listen": listen})
        self._changed()

    def _note(self, heard: str, did: str) -> None:
        self._history.appendleft({"at": time.strftime("%H:%M"), "heard": heard, "did": did})

    def _changed(self) -> None:
        self._show(self.snapshot())
