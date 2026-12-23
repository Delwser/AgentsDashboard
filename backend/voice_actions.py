"""Does what was asked and says how it went. Runs in a thread of its own: it may take a while."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable, Dict, List, Optional, Sequence

import agent_manager as am
import email_bridge as eb
import task_rules
import tasks as tk
import voice_config
import voice_reports as say
import voice_tasks
from voice_commands import BY_ID, PAGE_TITLES, Order, gives_up, wants_yes
from voice_reports import Tell, names
from voice_routines import EMAIL_STEPS
from voice_text import VoiceAgent, is_yes, norm, pick
from voice_when import find_when, plural

FIRST, NEXT = 3, 5          # items of a list said at a time
FRESH_S = 5 * 60            # e-mails read less than this ago are not read again
READ_LIMIT_S = 30 * 60
GREETINGS = {"bomdia": "Bom dia!", "boatarde": "Boa tarde!", "boanoite": "Boa noite!"}
HELP = ("Eu cuido dos agentes, dos e-mails e das tarefas. Por exemplo: listar agentes, escanear falhas, resumo de e-mail, "
        "tarefas de hoje, criar tarefa, ou mudar para escritório. A lista completa está na página Voz.")


@dataclass(frozen=True)
class Reply:
    """What to say. With `answer` it is a question: it gets what the person said, and gives the next
    reply, or None if it made no sense."""
    text: str
    answer: Optional[Callable[[str], Optional["Reply"]]] = None
    no: str = "Cancelado"


class Problem(Exception):
    """Something the person should hear."""


def in_parts(tell: Tell, size: int = FIRST) -> Reply:
    size = size if len(tell.items) > size + 1 else len(tell.items)  # one left over isn't worth a question
    shown, rest = tell.items[:size], tell.items[size:]
    text = " ".join(x for x in (tell.text, *shown) if x)
    if not rest:
        return Reply(text)

    def more(answer: str) -> Optional[Reply]:
        return in_parts(Tell("", rest), NEXT) if wants_yes(answer) else Reply("Certo.") if gives_up(answer) else None
    return Reply(f"{text} Quer ouvir mais {len(rest)}?", more, no="Certo.")


def in_short(tell: Tell) -> str:
    left = len(tell.items) - FIRST
    return " ".join([tell.text, *tell.items[:FIRST]] + ([f"E mais {left}."] if left > 0 else []))


def confirm(question: str, do: Callable[[], Reply]) -> Reply:
    return Reply(question, lambda answer: do() if is_yes(answer) else None)


def _agent_log(agent_id: str) -> List[str]:
    return am.get_logs(agent_id)["lines"]


def read_mail() -> None:
    """Runs the e-mail agent and waits for it to end."""
    try:
        eb.refresh()
    except am.Conflict:
        pass  # it is already reading: just wait
    except (am.Invalid, am.NotFound) as e:
        raise Problem(f"Não consegui ler os e-mails. {e}.") from e
    agent_id, end = eb.get_config()["agent_id"], time.monotonic() + READ_LIMIT_S
    while True:
        time.sleep(0.2)
        now = am.get_agent(agent_id)
        if now["pid"] is None and now["status"] != "running":
            break
        if time.monotonic() > end:
            raise Problem("A leitura dos e-mails está demorando demais. Veja o agente de e-mail.")
    if now["status"] == "crashed":
        why = say.reason(_agent_log(agent_id))
        raise Problem("A leitura dos e-mails falhou." + (f" O motivo: {why}." if why else ""))


class Actions:
    """`announce(reply)`: something to say when nobody is talking."""

    def __init__(self, announce: Callable[[Reply], None], check_s: float):
        self._announce, self._check_s = announce, check_s
        self.navigate: Callable[[str], None] = lambda route: None
        self.agents_changed: Callable[[], None] = lambda: None
        self.tasks_changed: Callable[[], None] = lambda: None
        self.failure_told: Callable[[str], None] = lambda agent_id: None
        self._mail_lock = threading.Lock()
        self._mail: Optional[str] = None  # what was asked about the e-mails being read

    # ── from what was understood to who does it ──
    def do(self, order: Order) -> Reply:
        try:
            if order.id in EMAIL_STEPS:
                return Reply(self._emails(order.id))
            special = getattr(self, f"_do_{order.id}", None)
            return special(order) if special else in_parts(self._report(order.id))
        except (tk.Invalid, tk.NotFound, am.Invalid, am.NotFound, am.Conflict, Problem) as e:
            return Reply(str(e).rstrip(".") + ".")

    def _report(self, cid: str) -> Tell:
        now = datetime.now()
        if cid == "time":
            return Tell(say.time_now(now))
        if cid in ("tasks_today", "tasks_all"):
            return getattr(say, cid)(tk.list_view(now)["tasks"], now)
        agents = am.list_agents()
        return say.failures(agents, now) if cid == "failures" else getattr(say, cid)(agents)

    @staticmethod
    def title(order: Order) -> str:
        """What the order does, in a few words."""
        if order.id == "routine":
            r = next((r for r in voice_config.load()["routines"] if r["id"] == order.arg), None)
            return f"Rotina {r['phrases'][0]}" if r else "Rotina"
        if order.id == "goto":
            return f"Mudar para {PAGE_TITLES[order.arg]}"
        if order.id in ("stop", "restart") and order.arg:
            return f"{'Parar' if order.id == 'stop' else 'Reiniciar'} {am.get_agent(order.arg)['name']}"
        return BY_ID[order.id].title

    def _do_help(self, _o: Order) -> Reply:
        return Reply(HELP)

    def _do_goto(self, o: Order) -> Reply:
        self.navigate(o.arg)
        return Reply(PAGE_TITLES[o.arg])

    # ── agents ──
    def _which_agent(self, options: Sequence[VoiceAgent], then: Callable[[str], Reply]) -> Reply:
        if len(options) > 4:
            return Reply("Vários agentes combinam. Diga o nome completo")

        def answer(text: str) -> Optional[Reply]:
            agent = pick(text, options)
            return then(agent.id) if agent else None
        return Reply(f"Qual deles: {names([a.name for a in options], 'ou')}?", answer)

    def _do_why(self, o: Order) -> Reply:
        def tell(agent_id: str) -> Reply:
            return Reply(say.why(am.get_agent(agent_id), _agent_log(agent_id), datetime.now()).text)
        if o.arg:
            return tell(o.arg)
        bad = o.options or [VoiceAgent(a["id"], a["name"]) for a in am.list_agents()
                            if a["pid"] is None and a["status"] == "crashed"]
        if not bad:
            return Reply("Nenhum agente com falha.")
        return tell(bad[0].id) if len(bad) == 1 else self._which_agent(bad, tell)

    def _outcomes(self, ids: Sequence[str]) -> Dict[str, str]:
        """running | ended (well) | failed, a moment after starting."""
        time.sleep(self._check_s)
        out = {}
        for agent_id in ids:
            now = am.get_agent(agent_id)
            ended = now["status"] == "stopped" and now["exit_code"] == 0
            out[agent_id] = "running" if now["pid"] is not None else "ended" if ended else "failed"
        return out

    def _start_many(self, chosen: Sequence[Dict], advanced: bool) -> Reply:
        started = []
        for a in chosen:
            try:
                am.start_agent(a["id"], mode="avancado") if advanced else am.start_default(a["id"])
                started.append(a["id"])
            except am.Conflict:
                started.append(a["id"])
            except Exception as e:  # noqa: BLE001 - the others still start
                print(f"[voz] {a['name']}: {type(e).__name__}: {e}")
        self.agents_changed()
        how = self._outcomes(started) if started else {}
        self.agents_changed()
        good = [a["name"] for a in chosen if how.get(a["id"]) in ("running", "ended")]
        bad = [a["name"] for a in chosen if a["name"] not in good]
        return Reply(" ".join(x for x in (
            f"Iniciei {names(good)}." if good else "",
            f"{names(bad)} não {'iniciou' if len(bad) == 1 else 'iniciaram'}." if bad else "") if x))

    def _startable(self, advanced: bool) -> List[Dict]:
        return [a for a in am.list_agents() if a["pid"] is None and (not advanced or a["advanced_args"].strip())]

    def _do_start_all(self, _o: Order) -> Reply:
        if not am.list_agents():
            return Reply("Nenhum agente cadastrado.")
        chosen = self._startable(False)
        if not chosen:
            return Reply("Todos os agentes já estão rodando.")
        return confirm(f"Iniciar {plural(len(chosen), 'agente')}: {names([a['name'] for a in chosen])}. Confirma?",
                       lambda: self._start_many(chosen, False))

    def _do_start_all_advanced(self, _o: Order) -> Reply:
        chosen = self._startable(True)
        if not chosen:
            return Reply("Nenhum agente parado tem modo avançado configurado.")
        out = [a["name"] for a in self._startable(False) if a not in chosen]
        left = f" {names(out)} não {'tem' if len(out) == 1 else 'têm'} esse modo." if out else ""
        return confirm(f"Iniciar no modo avançado: {names([a['name'] for a in chosen])}.{left} Confirma?",
                       lambda: self._start_many(chosen, True))

    def _stop_many(self) -> Reply:
        on = [a for a in am.list_agents() if a["pid"] is not None]
        for a in on:
            am.stop_agent(a["id"])
        self.agents_changed()
        return Reply(f"Parei {names([a['name'] for a in on])}." if on else "Nenhum agente rodando.")

    def _do_stop_all(self, _o: Order) -> Reply:
        on = [a["name"] for a in am.list_agents() if a["pid"] is not None]
        if not on:
            return Reply("Nenhum agente rodando.")
        return confirm(f"Parar {plural(len(on), 'agente')}: {names(on)}. Confirma?", self._stop_many)

    def _one(self, o: Order, verb: str, do: Callable[[str], Reply]) -> Reply:
        def go(agent_id: str) -> Reply:
            asks = voice_config.load()["agents"].get(agent_id, {}).get("confirm")
            agent = am.get_agent(agent_id)
            if o.id == "stop" and agent["pid"] is None:
                return Reply(f"{agent['name']} já está parado")
            if asks or not o.sure:
                return confirm(f"{verb} {agent['name']}{', confirma' if o.sure else ''}?", lambda: do(agent_id))
            return do(agent_id)
        return go(o.arg) if o.arg else self._which_agent(o.options, go)

    def _stop(self, agent_id: str) -> Reply:
        name = am.get_agent(agent_id)["name"]
        am.stop_agent(agent_id)
        self.agents_changed()
        return Reply(f"Parei {name}")

    def _restart(self, agent_id: str) -> Reply:
        name = am.get_agent(agent_id)["name"]
        am.restart_agent(agent_id)
        self.agents_changed()
        how = self._outcomes([agent_id])[agent_id]
        self.agents_changed()
        return Reply({"running": f"Reiniciei {name}", "ended": f"{name} já terminou"}.get(how, f"Não consegui reiniciar {name}"))

    def _do_stop(self, o: Order) -> Reply:
        return self._one(o, "Parar", self._stop)

    def _do_restart(self, o: Order) -> Reply:
        return self._one(o, "Reiniciar", self._restart)

    # ── tasks ──
    def _do_task_create(self, o: Order) -> Reply:
        now = datetime.now()
        new = voice_tasks.new_task(o.arg, now)
        if not new["title"]:
            return Reply("Qual é a tarefa?", lambda text: self.do(Order("task_create", text)))
        made = tk.create(**new)
        self.tasks_changed()
        return Reply(f"Tarefa criada: {voice_tasks.describe(made, now)}.")

    def _which_task(self, about: str, then: Callable[[Dict], Reply], among: Optional[List[Dict]] = None) -> Reply:
        open_ = among or [t for t in tk.list_view()["tasks"] if t["group"] != "done"]
        if not about:
            return Reply("Qual tarefa?", lambda text: self._which_task(text, then))
        found = voice_tasks.find(about, open_)
        if not found:
            return Reply("Não encontrei essa tarefa.")
        if len(found) == 1:
            return self._safely(lambda: then(found[0]))
        if len(found) > 3 or among:
            return Reply("Várias tarefas combinam. Diga o nome completo.")
        return Reply(f"Qual delas: {names([t['title'] for t in found], 'ou')}?", lambda text: self._which_task(text, then, found))

    def _safely(self, do: Callable[[], Reply]) -> Reply:
        try:
            return do()
        except (tk.Invalid, tk.NotFound) as e:
            return Reply(str(e).rstrip(".") + ".")

    def _do_task_done(self, o: Order) -> Reply:
        def done(t: Dict) -> Reply:
            after, now = tk.complete(t["id"]), datetime.now()
            self.tasks_changed()
            again = "" if after["status"] == "done" else f" A próxima: {voice_tasks.describe(after, now)}."
            return Reply(f"Concluída: {t['title']}.{again}")
        return self._which_task(o.arg, done)

    def _do_task_snooze(self, o: Order) -> Reply:
        about, mode = voice_tasks.snooze_of(o.arg)

        def snooze(t: Dict, mode: Optional[str] = mode) -> Reply:
            if not t["date"]:
                raise tk.Invalid("Só dá para adiar tarefas com data")
            if not mode:
                def answer(text: str) -> Optional[Reply]:
                    said = voice_tasks.snooze_of(text)[1]
                    return self._safely(lambda: snooze(t, said)) if said else None
                return Reply("Adiar quanto: dez minutos, uma hora ou até amanhã?", answer)
            after = self._postpone(t, mode)
            self.tasks_changed()
            return Reply(f"Adiada: {voice_tasks.describe({**after, 'priority': 'none', 'remind': 0}, datetime.now())}.")
        return self._which_task(about, snooze)

    @staticmethod
    def _postpone(t: Dict, mode: str) -> Dict:
        """tk.snooze() counts from now, which would bring forward a task that is still ahead."""
        due, now = task_rules.scheduled_at(t), datetime.now()
        whole_day = task_rules.is_all_day(t)
        if (due.date() <= now.date()) if whole_day else due <= now:
            return tk.snooze(t["id"], mode)
        if t["repeat"]["kind"] != "none":
            raise tk.Invalid(f"{t['title']} se repete e ainda não chegou a hora. Só dá para adiar depois")
        if whole_day and mode != "tomorrow":
            raise tk.Invalid(f"{t['title']} não tem horário. Diga para que dia ou que horas mudar")
        due += {"10m": timedelta(minutes=10), "1h": timedelta(hours=1), "tomorrow": timedelta(days=1)}[mode]
        return tk.update(t["id"], date=due.date().isoformat(), time="" if whole_day else due.strftime("%H:%M"))

    QUESTIONS = {"prioridade": "Qual prioridade: alta, média ou baixa?", "horario": "Para que horas?", "hora": "Para que horas?",
                 "data": "Para que dia?", "lembrete": "Quanto tempo antes: dez minutos, uma hora ou um dia?"}

    def _field(self, text: str) -> str:
        words = [w for w in norm(text)[:2] if w in self.QUESTIONS]
        return words[0] if words else ""

    def _do_task_change(self, o: Order) -> Reply:
        now = datetime.now()
        about, change = voice_tasks.change_of(o.arg, now)

        def ask(t: Dict, field: str) -> Reply:
            def answer(text: str) -> Optional[Reply]:
                said = voice_tasks.change_of(f"{field} {text}".strip() if self._field(text) != field else text, now)[1]
                if said:
                    return self._safely(lambda: apply(t, said))
                return ask(t, self._field(text)) if not field and self._field(text) else None
            return Reply(self.QUESTIONS.get(field) or f"O que eu mudo em {t['title']}: data, horário, prioridade ou lembrete?", answer)

        def apply(t: Dict, change: Dict) -> Reply:
            if not change:
                return ask(t, self._field(o.arg))
            change = dict(change)
            if "time" in change and "date" not in change and not t["date"]:
                change["date"] = find_when(f"às {change['time']}", now).date
            after = tk.update(t["id"], **change)
            self.tasks_changed()
            return Reply(f"Pronto: {voice_tasks.describe(after, now)}.")
        return self._which_task(about, lambda t: apply(t, change))

    # ── e-mails ──
    def _emails(self, kind: str) -> str:
        """The answer comes later, through announce()."""
        try:
            eb.check_configured()
        except eb.NotConfigured:
            return "Escolha o agente de e-mail na aba E-mails."
        if not eb.get_accounts():
            return "Nenhuma conta de e-mail cadastrada. Cadastre na aba E-mails."
        with self._mail_lock:
            busy, self._mail = self._mail, kind
        if busy:
            return "Ainda estou lendo seus e-mails, já te aviso."
        fresh = self._is_fresh()
        threading.Thread(target=self._read_and_tell, args=(fresh,), daemon=True, name="voice-mail").start()
        return "" if fresh and kind == "email_priority" else "Lendo seus e-mails, já te aviso."

    @staticmethod
    def _is_fresh() -> bool:
        try:
            return 0 <= (datetime.now() - datetime.fromisoformat(eb.get_view()["fim"])).total_seconds() < FRESH_S
        except Exception:  # noqa: BLE001 - nothing read yet, or an odd file: read again
            return False

    def _read_and_tell(self, fresh: bool) -> None:
        summary, kind = None, ""
        try:
            if not fresh:
                read_mail()
                self.agents_changed()
            view = eb.get_view()
            while True:  # what is wanted may change while the summary is written
                with self._mail_lock:
                    kind = self._mail
                    if kind == "email_priority" or summary is not None or view["vazio"]:
                        self._mail = None
                        break
                summary = b"".join(eb.summary_stream("todas")).decode("utf-8", "replace")
            if view["vazio"]:
                reply = Reply("Nenhum e-mail foi lido ainda.")
            else:
                reply = in_parts(say.email_priority(view) if kind == "email_priority" else getattr(say, kind)(view, summary))
        except Problem as e:
            reply = Reply(str(e))
            self.failure_told(eb.get_config()["agent_id"])
        except Exception as e:  # noqa: BLE001 - the person is waiting for an answer
            print(f"[voz] e-mails: {type(e).__name__}: {e}")
            reply = Reply("Não consegui ler os e-mails.")
        finally:
            with self._mail_lock:
                self._mail = None
        self._announce(reply)

    # ── routines ──
    def routine(self, routine: Dict, spoken: bool) -> Reply:
        asks = voice_config.load()["agents"]
        risky = any(s["do"] in ("start_all", "start_all_advanced", "stop_all")
                    or s["do"] in ("start", "stop") and asks.get(s["arg"], {}).get("confirm") for s in routine["steps"])
        if spoken and risky:
            return confirm("Essa rotina inicia ou para agentes. Confirma?", lambda: self._run(routine))
        return self._run(routine)

    def _run(self, routine: Dict) -> Reply:
        said = [next((g for g in (GREETINGS.get("".join(norm(p))) for p in routine["phrases"]) if g), "")]
        steps = routine["steps"]
        for step in steps:
            if step["do"] not in EMAIL_STEPS:
                try:
                    said.append(self._step(step["do"], step["arg"]))
                except Exception as e:  # noqa: BLE001 - the other steps still run
                    print(f"[voz] rotina, {step['do']}: {type(e).__name__}: {e}")
                    said.append(f"Não consegui: {step['do'] in BY_ID and BY_ID[step['do']].title.lower() or 'um dos passos'}.")
        mail = {s["do"] for s in steps}.intersection(EMAIL_STEPS)
        if mail:  # they take minutes: told apart, at the end
            said.append(self._emails(mail.pop() if len(mail) == 1 else "email_total"))
        return Reply(" ".join(x if x[-1] in ".!?" else f"{x}." for x in said if x))

    def _step(self, do: str, arg: str) -> str:
        if do == "say":
            return arg
        if do == "goto":
            return self._do_goto(Order("goto", arg)).text
        if do in ("start", "stop"):
            try:
                name = am.get_agent(arg)["name"]
            except am.NotFound:
                return "Um agente da rotina não existe mais"
            if do == "stop":
                return self._stop(arg).text
            return self.start_one(VoiceAgent(arg, name))
        if do in ("start_all", "start_all_advanced"):
            chosen = self._startable(do == "start_all_advanced")
            return self._start_many(chosen, do == "start_all_advanced").text if chosen else "Nenhum agente para iniciar"
        if do == "stop_all":
            return self._stop_many().text
        return in_short(self._report(do))

    # ── one agent, as it always was ──
    def start_one(self, agent: VoiceAgent) -> str:
        try:
            am.start_default(agent.id)
        except am.Conflict:
            return f"{agent.name} já está rodando"
        except (am.Invalid, OSError):
            return f"Não consegui iniciar {agent.name}"
        self.agents_changed()
        end = time.monotonic() + self._check_s
        while time.monotonic() < end:
            time.sleep(0.05)
            now = am.get_agent(agent.id)
            if now["pid"] is None and now["status"] != "running":  # ended, and its watcher noted how
                ok = now["status"] == "stopped" and now["exit_code"] == 0
                return f"{agent.name} já terminou" if ok else f"Não consegui iniciar {agent.name}"
        return f"Executando {agent.name}" if now["pid"] is not None else f"Não consegui iniciar {agent.name}"
