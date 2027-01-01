"""The Conversa page: one conversation at a time with the AI tool the person chose.

The messages live only here, in memory; nothing of what is said goes to the log. Whatever the AI wants to
change waits for a click, and the rules in chat_rules.py come before the click.
"""
from __future__ import annotations

import contextlib
import os
import re
import secrets
import threading
import time
import uuid
from collections import deque
from typing import Callable, Dict, List, Optional

import agent_manager as am
import chat_config
import chat_provider
import chat_rules
import chat_tools
import voice_actions
from chat_provider import Problem

KEEP = 100           # messages
ASK_S = 300          # without an answer, it is a no
IDLE_S = 600         # the program closes by itself; the conversation goes on when someone speaks
SHOW_S = 0.2         # between two pieces of an answer on the screen
ASKING = "Preciso da sua permissão, na página Conversa."
FELL = "A ligação caiu. O motivo está na página Conversa."
NO_ANSWER = "Não consegui responder. O motivo está na página Conversa."
STILL = "Ainda estou respondendo. Para parar, diga cancela."
NOBODY = "Encerrei a ligação, porque ninguém falou."
NO_TOOL = "A Conversa precisa de uma destas ferramentas no PC: {}. A voz do assistente continua funcionando sem elas."


class Refused(Exception):
    """A permission asked by someone who isn't the AI we opened."""


def _stamp(path: str) -> Optional[tuple]:
    """Changes when the file does."""
    try:
        s = os.stat(path)
        return s.st_mtime_ns, s.st_size
    except OSError:
        return None


def _reach(cfg: Dict) -> tuple:
    """What a program opened with this configuration may read."""
    return (cfg["level"], *(cfg["folders"] if cfg["level"] == "pastas" else ()))


class _Ask:
    def __init__(self, tool: str, data: Dict):
        self.data, self.tool, self.event, self.allowed = data, tool, threading.Event(), False
        self.stamp = _stamp(data["file_path"])  # before looking inside
        before, after, note = chat_rules.change(tool, data)
        self.shown = {"id": uuid.uuid4().hex, "tool": tool, "path": data["file_path"], "before": before, "after": after,
                      "note": note}


class ChatService:
    def __init__(self, speak: Callable = lambda text: None, hear: Callable = lambda done, broke, gone, beep: None,
                 hang: Callable = lambda over: None, obey: Callable = lambda text, said: "", more: Callable = lambda done: None,
                 bridge: Callable[[], Optional[str]] = lambda: None,
                 url: str = "", clock: Callable[[], float] = time.monotonic, ask_s: float = ASK_S):
        self._obey, self._more = obey, more  # what the AI asks the dashboard to do; the answer to a question of its
        self._by_voice = False             # this answer was asked through the voice assistant
        self._hear, self._hang = hear, hang  # the microphone of a call: VoiceService.hear_call and end_call
        self._speak, self._bridge, self.url, self._clock, self.ask_s = speak, bridge, url, clock, ask_s
        self.show: Callable[[Dict], None] = lambda snap: None
        self._lock = threading.RLock()
        self._running: Optional[chat_provider.Running] = None
        self._run = 0                       # number of the current process: events from older ones are dropped
        self._session: Optional[str] = None
        self._opened: tuple = ()            # what the current process may read
        self._resuming = False              # until it shows it found the conversation
        self._messages: deque = deque()
        self._busy, self._partial, self._spoken, self._draft = False, "", False, ""
        self._aloud, self._told = "", 0     # "tudo", "resumo" or nothing; sentences of this answer already spoken
        self._calling, self._line = False, 0  # in a call; number of the turn: what an older one hears is dropped
        self._called = False                # already said aloud that it needs the person
        self._error: Optional[str] = None
        self._asks: List[_Ask] = []
        self._tools: List[Dict] = []
        self._checking: Optional[threading.Thread] = None
        self._again, self._forgive, self._opening = False, False, ""
        self._expired: set = set()          # tools that said no, whatever their "status" says
        self._used_at = self._shown_at = 0.0

    # ── for the dashboard ──
    @property
    def token(self) -> str:
        running = self._running
        return running.token if running else ""

    def snapshot(self) -> Dict:
        cfg = chat_config.load()
        with self._lock:
            tools = [{**t, "state": "out" if t["state"] == "ready" and t["id"] in self._expired else t["state"]} for t in self._tools]
            chosen = self._choose(cfg, tools)
            return {"provider": chosen, "providers": tools, "login": self._login(chosen, tools), "busy": self._busy,
                    "partial": chat_rules.split(self._partial)[1], "messages": list(self._messages),
                    "ask": self._asks[0].shown if self._asks else None, "error": self._error, "draft": self._draft,
                    "level": cfg["level"], "folders": cfg["folders"], "missing": cfg["missing"], "speak": cfg["speak"],
                    "aloud": cfg["aloud"], "call": self._calling}

    @staticmethod
    def _choose(cfg: Dict, tools: List[Dict]) -> str:
        """Whoever the person chose; before that, the first one ready."""
        if cfg["provider"]:
            return cfg["provider"]
        return next((t["id"] for state in ("ready", "out") for t in tools if t["state"] == state), "")

    def _login(self, chosen: str, tools: List[Dict]) -> str:
        if self._opening:
            return "opening"
        if not tools:
            return "checking"
        if all(t["state"] == "missing" for t in tools):
            return "none"
        state = next((t["state"] for t in tools if t["id"] == chosen), "missing")
        return "ok" if state == "ready" else state

    def check(self, wait: bool = False, forgive: bool = True) -> None:
        """Looks at the PC again. `forgive`: the person says they signed in; believe the tools until one says no."""
        with self._lock:
            self._forgive |= forgive
            self._again = True  # one already looking may have asked before the news
            if self._checking is None:
                self._checking = threading.Thread(target=self._look, daemon=True, name="chat-check")
                self._checking.start()
            checking = self._checking
        if wait:
            checking.join()

    def _look(self) -> None:
        while True:
            with self._lock:
                self._again = False
            tools = chat_tools.look(fresh=True)
            with self._lock:
                self._tools = tools
                if self._forgive and not self._again:
                    self._expired.clear()
                    self._forgive = False
                if not self._again:
                    self._checking = None
                self._changed()
                if not self._again:
                    return

    def login(self, provider_id: str) -> None:
        tool = chat_tools.ALL.get(provider_id)
        if not tool:
            raise am.NotFound("Essa IA não existe aqui.")
        with self._lock:
            if self._opening:
                return
            if not tool.find():
                raise Problem(chat_tools.missing(tool))
            self._opening = tool.id
            try:
                chat_tools.open_login(tool, self._login_closed)
            except Problem:
                self._opening = ""
                raise
            self._changed()

    def _login_closed(self) -> None:
        with self._lock:
            self._end()
            self._close()  # it may still hold the old login
            self._opening = ""
        self.check()

    def configure(self, **fields) -> Dict:
        with self._lock:
            before = chat_config.load()
            new_tool = "provider" in fields and fields["provider"] != (before["provider"] or self._choose(before, self._tools))
            if new_tool and self._busy:
                raise am.Conflict("Espere a resposta ou toque em Parar.")
            after = chat_config.update(**fields)
            if new_tool:
                self.new()
            elif self._running and self._opened != _reach(after):
                self.stop()  # what it may touch is decided when the program opens
            if not self._calling:
                self._aloud = after["aloud"] if after["speak"] else ""
            self._changed()
        return after

    # ── talking ──
    def send(self, text: str, heard: bool = False, by_voice: bool = False) -> None:
        text = text.strip()
        if not text:
            return
        if not chat_config.load()["provider"] and not self._tools:
            self.check(wait=True, forgive=False)
        with self._lock:
            if self._busy:
                raise am.Conflict("Espere a resposta ou toque em Parar.")
            cfg = chat_config.load()
            if self._running and self._opened != _reach(cfg):
                self._close()  # a folder went away: never go on with one that may read more than the page says
            if self._running is None:
                self._open(cfg)
            if self._calling and not heard:  # written during a call: the microphone waits for the answer
                self._line += 1
                self._hang(False)
            self._add("me", text)
            self._busy, self._partial, self._spoken, self._error, self._draft = True, "", False, None, ""
            self._used_at, self._called, self._told = self._clock(), False, 0
            self._by_voice, spoken = by_voice, by_voice or self._calling
            self._aloud = "tudo" if spoken else cfg["aloud"] if cfg["speak"] else ""
            self._running.send(text + chat_rules.CALL_NOTE if spoken else text)
            self._changed()

    def asked(self, text: str) -> None:
        """From the voice assistant: nobody may be looking at the page, so everything is told aloud."""
        try:
            if not self._tools:
                self.check(wait=True, forgive=False)
            with self._lock:
                if self._calling:
                    return
                if self._busy:
                    self._speak(STILL)
                    return
                if self.snapshot()["login"] != "ok":
                    raise Problem("A IA ainda não está pronta. Veja o aviso na página Conversa.")
                self.send(text, by_voice=True)
        except (Problem, am.Conflict) as e:
            self._error = str(e)
            self._speak(NO_ANSWER)
            self._changed()

    def order(self, token: str, text: str) -> Dict:
        """From the bridge: the AI wants the dashboard to do something the person asked for."""
        self._check_token(token)
        with self._lock:
            if not self._busy:
                return {"ok": False, "text": "A pessoa parou esta conversa."}
            said = [m["text"] for m in self._messages if m["who"] == "me"][-2:]
        try:
            return {"ok": True, "text": self._obey(text, said) or "Feito."}
        except (voice_actions.Problem, am.Conflict, am.Invalid, am.NotFound) as e:
            return {"ok": False, "text": str(e)}

    def hear(self, text: str) -> None:
        """What was dictated: sent, or left in the box with the reason."""
        try:
            self.send(text)
        except (Problem, am.Conflict) as e:
            self.keep(text, str(e))

    def keep(self, text: str, why: str = "O microfone parou no meio da fala. Confira o texto antes de enviar.") -> None:
        with self._lock:
            self._draft, self._error = text, why
            self._changed()

    # ── the call: hear, answer, hear again ──
    def call(self) -> None:
        if not self._tools:
            self.check(wait=True, forgive=False)
        with self._lock:
            if self._calling:
                return
            if self._busy:
                raise am.Conflict("Espere a resposta ou toque em Parar.")
            if self.snapshot()["login"] != "ok":
                raise Problem("A IA ainda não está pronta para a ligação. Veja o aviso na página Conversa.")
            self._calling, self._error = True, None
            try:
                self._listen(beep=True)
                if self._running is None:
                    self._open(chat_config.load())  # now, so the first answer comes sooner
            except Exception:
                self._end()
                raise
            self._changed()

    def _listen(self, beep: bool = False) -> None:
        self._line += 1
        line = self._line
        self._hear(lambda text: self._heard(text, line), lambda text: self._broke(text, line),
                   lambda spoke: self._gone(spoke, line), beep)

    def _again_or_end(self) -> None:
        try:
            self._listen()
        except Exception as e:  # noqa: BLE001 - the voice was switched off or died: no call without it
            self._error = str(e)
            self._end()

    def _heard(self, text: str, line: int) -> None:
        with self._lock:
            if line != self._line or not self._calling:
                return
            if chat_rules.ends_call(text):
                self._end("Até mais.")
            elif not re.search(r"\w", text):
                self._again_or_end()
            else:
                try:
                    self.send(text, heard=True)
                except (Problem, am.Conflict) as e:
                    self._end(FELL)
                    self.keep(text, str(e))

    def _broke(self, text: str, line: int) -> None:
        with self._lock:
            if line == self._line and self._calling:
                self._end()
                self.keep(text)

    def _gone(self, spoke: bool, line: int) -> None:
        """Nothing was heard. `spoke`: the person only hushed the answer."""
        with self._lock:
            if line != self._line or not self._calling:
                return
            if spoke:
                self._again_or_end()
            else:
                self._end(NOBODY)

    def _end(self, last_words: str = "") -> None:
        if not self._calling:
            return
        self._calling = False
        self._line += 1
        self._hang(True)
        if last_words:
            self._speak(last_words)
        self._changed()

    def interrupt(self) -> None:
        with self._lock:
            if self._calling:
                self._line += 1
                self._hang(False)
                if self._busy:
                    self.stop()  # which hears again
                else:
                    self._again_or_end()
                self._changed()

    def hang_up(self) -> None:
        with self._lock:
            if self._calling:
                self._end()
                if self._busy:
                    self.stop()

    def _open(self, cfg: Dict) -> None:
        tool = chat_tools.ALL.get(self._choose(cfg, self._tools))
        exe, bridge = tool and tool.find(), self._bridge()
        if not tool:
            raise Problem(NO_TOOL.format(" ou ".join(t.name for t in chat_tools.ALL.values())))
        if not exe:
            raise Problem(chat_tools.missing(tool))
        if not bridge:
            raise Problem("Instale o módulo Conversa.")
        self._run += 1
        run = self._run
        self._opened, self._resuming = _reach(cfg), self._session is not None
        try:
            chat_provider.EMPTY.mkdir(parents=True, exist_ok=True)
            for old in chat_provider.FOLDER.glob("mcp-*.json"):
                with contextlib.suppress(OSError):  # the last one may still be closing: next time, then
                    old.unlink()  # left by a dashboard that was closed by force
            self._running = tool.open(exe, {**cfg, "bridge": bridge, "url": self.url}, self._session,
                                      lambda ev: self._on_event(ev, run, tool), self._decide,
                                      lambda errors: self._on_exit(errors, run, tool))
        except OSError as e:
            raise Problem(f"Não consegui abrir {tool.name} ({type(e).__name__}).") from None

    def stop(self) -> None:
        """Stops the answer. The next message goes on from here."""
        with self._lock:
            text, busy = chat_rules.split(self._partial)[1], self._busy
            if busy and text:
                self._add("ai", text)
            self._close()
            if busy and self._calling:
                self._again_or_end()
            self._changed()

    def new(self) -> None:
        with self._lock:
            self._end()
            self._close()
            self._session, self._error, self._draft = None, None, ""
            self._messages.clear()
            self._changed()

    def close(self) -> None:
        with self._lock:
            self._end()
            self._close()

    def tick(self) -> None:
        with self._lock:
            if self._running and not self._busy and self._clock() - self._used_at > IDLE_S:
                self._close()
            elif self._running and self._opened != _reach(chat_config.load()):
                self.stop()

    def _close(self) -> None:
        self._run += 1
        running, self._running = self._running, None
        self._busy, self._partial = False, ""
        self._deny_all()
        if running:
            running.stop()

    def _add(self, who: str, text: str) -> None:
        self._messages.append({"who": who, "text": text, "at": time.strftime("%H:%M")})
        while len(self._messages) > KEEP:
            self._messages.popleft()

    def _give_back(self) -> None:
        """What the person wrote goes back to the box, to be sent again."""
        if self._messages and self._messages[-1]["who"] == "me":
            self._draft = self._messages.pop()["text"]

    # ── from the program ──
    def _on_event(self, ev: Dict, run: int, tool: chat_provider.Provider) -> None:
        with self._lock:
            if run != self._run:
                return
            kind = ev["kind"]
            if kind == "session":
                self._session, self._resuming = ev["id"], False
            elif kind == "start":
                self._partial, self._told = "", 0
            elif kind == "delta":
                self._partial += ev["text"]
                self._tell(self._partial, False)
                if self._clock() - self._shown_at >= SHOW_S:
                    self._changed()
            elif kind == "done":
                self._add("ai", chat_rules.split(ev["text"])[1] or "Pronto.")
                self._tell(ev["text"], True)
                self._finish()
                if self._calling:
                    self._again_or_end()
                elif self._by_voice and " ".join(chat_rules.aloud(ev["text"], True)).endswith("?"):
                    try:
                        self._more(self.asked)
                    except Exception as e:  # noqa: BLE001 - the microphone went away: the answer was given all the same
                        print(f"[conversa] {type(e).__name__}: {e}", flush=True)
            elif kind == "login":
                self._expired.add(tool.id)
                self._give_back()
                self._close()
                self._fell()
                self._changed()
            elif kind == "failed":
                lost = self._lost()
                self._error = lost or f"{tool.name} não respondeu: {ev['text'] or 'sem explicação'}"
                self._give_back()
                if lost:
                    self._close()  # it is leaving: the next message needs another one
                self._fell()
                self._finish()

    def _lost(self) -> Optional[str]:
        """The tool no longer has the conversation: without this, every message after it would fail too."""
        if not self._resuming:
            return None
        self._session, self._resuming = None, False
        return "Não deu para continuar a conversa anterior. Envie de novo para começar outra."

    def _fell(self) -> None:
        """The answer will not come."""
        if self._by_voice and not self._calling:
            self._speak(NO_ANSWER)
        self._end(FELL)

    def _finish(self) -> None:
        self._busy, self._partial, self._used_at = False, "", self._clock()
        self._deny_all()
        self._changed()

    def _on_exit(self, errors: str, run: int, tool: chat_provider.Provider) -> None:
        with self._lock:
            if run != self._run:
                return  # we closed it
            if self._busy:
                self._error = self._lost() or f"{tool.name} fechou no meio da resposta. {errors}".strip()
                self._give_back()
                self._fell()
            self._close()
            self._changed()

    def _tell(self, text: str, done: bool) -> None:
        """Speaks what is ready of the answer and was not spoken yet."""
        if self._aloud == "tudo":
            ready = chat_rules.aloud(text, done)
            new, self._told = ready[self._told:], max(self._told, len(ready))
            if new:
                self._speak(" ".join(new))
        elif self._aloud and not self._spoken:
            said = chat_rules.split(text)[0] if done else chat_rules.spoken_ready(text)
            if said:
                self._spoken = True
                self._speak(said)

    # ── permission ──
    def ask(self, token: str, tool: str, data: Dict) -> Dict:
        """Called by the bridge; waits for the person."""
        self._check_token(token)
        return self._decide(tool, data)

    def _check_token(self, token: str) -> None:
        if not token or not secrets.compare_digest(token.encode(), self.token.encode()):
            raise Refused

    def _decide(self, tool: str, data: Dict) -> Dict:
        why = self._judge(tool, data)
        if why != "ask":
            return _no(why)
        ask = _Ask(tool, data)
        with self._lock:
            if not self._busy:
                return _no("A pessoa parou esta conversa.")
            self._asks.append(ask)
            if not self._called and self._aloud:
                self._called = True
                self._speak(ASKING)
            self._changed()
        ask.event.wait(self.ask_s)
        with self._lock:
            if ask in self._asks:  # nobody answered
                self._asks.remove(ask)
                self._changed()
        if not ask.allowed:
            return _no("A pessoa não permitiu.")
        if _stamp(data["file_path"]) != ask.stamp:
            return _no("O arquivo mudou enquanto a pessoa decidia. Leia de novo antes de pedir.")
        why = self._judge(tool, data)  # the folders may have changed while it waited
        return {"behavior": "allow", "updatedInput": data} if why == "ask" else _no(why)

    @staticmethod
    def _judge(tool: str, data: Dict) -> str:
        cfg = chat_config.load()
        return chat_rules.judge(tool, data, cfg["level"], cfg["folders"])

    def answer(self, ask_id: str, allow: bool) -> None:
        with self._lock:
            ask = next((a for a in self._asks if a.shown["id"] == ask_id), None)
            if not ask:
                raise am.NotFound("Esse pedido já foi respondido.")
            self._asks.remove(ask)
            ask.allowed = allow
            ask.event.set()
            self._changed()

    def _deny_all(self) -> None:
        asks, self._asks = self._asks, []
        for ask in asks:
            ask.event.set()

    def _changed(self) -> None:
        self._shown_at = self._clock()
        self.show(self.snapshot())


def _no(why: str) -> Dict:
    return {"behavior": "deny", "message": why}
