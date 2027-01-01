"""Everything the assistant understands besides starting one agent (that is voice_text.py). Pure.

A sentence is read as a few ideas ("agente", "falha", "listar"), each with many words for it and some
tolerance to misspelling, so there is no fixed wording. When nothing fits but it looks like a known
sentence, the order comes back with sure=False and the assistant asks before doing it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from voice_text import (FILLER, MISHEARD, SURE_RATIO, VERB_RATIO, VERBS, Intent, VoiceAgent, _after_name, _best, _heard, _ratio,
                        norm, understand)


@dataclass(frozen=True)
class Command:
    id: str
    group: str
    title: str
    examples: Tuple[str, ...]
    step: bool = True  # may be a step of a routine


COMMANDS = (
    Command("overview", "Agentes", "Visão geral dos agentes", ("Overview de agentes", "Visão geral", "Status dos agentes")),
    Command("agents", "Agentes", "Listar agentes", ("Listar agentes", "Quais são os meus agentes?")),
    Command("running", "Agentes", "Agentes rodando", ("Quais agentes estão rodando?", "Quem está rodando?")),
    Command("stopped", "Agentes", "Agentes parados", ("Listar agentes parados",)),
    Command("failures", "Agentes", "Agentes com falha", ("Escanear falhas", "Listar agentes com erro", "Quem falhou?")),
    Command("why", "Agentes", "Motivo da falha", ("Por que o email falhou?", "Qual foi o erro?"), step=False),
    Command("start_all", "Agentes", "Iniciar todos os agentes", ("Iniciar todos os agentes", "Iniciar tudo")),
    Command("start_all_advanced", "Agentes", "Iniciar todos no modo avançado", ("Iniciar todos os agentes avançados",)),
    Command("stop", "Agentes", "Parar um agente", ("Parar o email",), step=False),
    Command("stop_all", "Agentes", "Parar todos os agentes", ("Parar todos os agentes", "Parar tudo")),
    Command("restart", "Agentes", "Reiniciar um agente", ("Reiniciar o email",), step=False),
    Command("goto", "Abas", "Mudar de aba", ("Mudar para escritório", "Abrir a aba tarefas"), step=False),
    Command("email_summary", "E-mails", "Resumo de e-mails", ("Resumo de e-mail", "Me fala o resumo dos e-mails")),
    Command("email_priority", "E-mails", "E-mails de prioridade", ("E-mails de prioridade", "E-mails importantes")),
    Command("email_total", "E-mails", "E-mail total (resumo e prioridade)", ("E-mail total", "Ler meus e-mails")),
    Command("tasks_today", "Tarefas", "Tarefas de hoje", ("Tarefas de hoje", "O que eu tenho para hoje?")),
    Command("tasks_all", "Tarefas", "Listar tarefas", ("Listar tarefas", "Quais são as minhas tarefas?")),
    Command("task_create", "Tarefas", "Criar tarefa", ("Criar tarefa pagar a luz amanhã às 15h, prioridade alta",
                                                       "Me lembra de pagar a luz sexta-feira"), step=False),
    Command("task_change", "Tarefas", "Ajustar data, horário, prioridade ou lembrete",
            ("Mudar a tarefa pagar a luz para sexta às 10h", "Ajustar a prioridade da tarefa pagar a luz para alta"), step=False),
    Command("task_done", "Tarefas", "Concluir tarefa", ("Concluir tarefa pagar a luz",), step=False),
    Command("task_snooze", "Tarefas", "Adiar tarefa", ("Adiar a tarefa pagar a luz uma hora",), step=False),
    Command("time", "Outros", "Dizer as horas", ("Que horas são?",)),
    Command("repeat", "Outros", "Repetir a última resposta", ("Pode repetir", "Repete"), step=False),
    Command("help", "Outros", "Dizer o que sabe fazer", ("O que você sabe fazer?",), step=False),
)
BY_ID = {c.id: c for c in COMMANDS}

PAGES = {"agentes": "#/", "escritorio": "#/escritorio", "emails": "#/emails", "tarefas": "#/tarefas",
         "financas": "#/financas", "conversa": "#/conversa", "terminal": "#/terminal", "modulos": "#/modulos",
         "personalizar": "#/personalizar",
         "voz": "#/voz"}
PAGE_TITLES = {"#/": "Agentes", "#/escritorio": "Escritório", "#/emails": "E-mails", "#/tarefas": "Tarefas",
               "#/financas": "Finanças", "#/conversa": "Conversa",
               "#/terminal": "Terminal", "#/modulos": "Módulos", "#/personalizar": "Personalizar", "#/voz": "Voz"}


@dataclass(frozen=True)
class Routine:
    id: str
    phrases: Tuple[str, ...]


@dataclass(frozen=True)
class Order:
    """`arg`: agent id, page, routine id, or the rest of the sentence as it was said (tasks)."""
    id: str
    arg: str = ""
    sure: bool = True
    options: Tuple[VoiceAgent, ...] = ()
    intent: Intent = field(default=Intent("unclear"))  # when id is "intent": what voice_text understood


IDEAS = {name: frozenset(words.split()) for name, words in {
    "agent": "agente agentes",
    "fail": "falha falhas falhou falharam falhando erro erros errado problema problemas quebrado quebrados quebrou caiu cairam",
    "scan": "escanear scanear escaneie escaneia scan procurar procure procura buscar busque busca verificar verifique verifica checar",
    "list": "listar liste lista listagem quais qual mostrar mostre mostra dizer diga diz falar fale fala informar informe trazer traga",
    "overview": "overview geral status situacao panorama resumo como",
    "running": "rodando ativo ativos ativa executando ligado ligados funcionando trabalhando",
    "stopped": "parado parados parada desligado desligados inativo inativos",
    "all": "todos todas tudo",
    "advanced": "avancado avancados avancada avancadas",
    "email": "email emails mail mails correio correios",
    "summary": "resumo resumos resumir resuma resume",
    "priority": "prioridade prioridades prioritario prioritarios importante importantes urgente urgentes",
    "total": "total totais completo completos completa geral todos todas tudo",
    "read": "ler leia le lendo ver veja checar cheque verificar verifica verifique conferir confere tem novo novos chegou",
    "task": "tarefa tarefas afazeres lembrete lembretes pendencias pendencia",
    "today": "hoje dia atrasada atrasadas atrasado atrasados vencidas",
}.items()}
LINKS = FILLER | frozenset(
    "de da do dos das em no na nos nas um uma uns meu minha meus minhas eu me que esta estao sao foi ta agora ai la aqui com ao "
    "aos pro pros pras tenho tem ha algum alguma voce modo quero quer gostaria saber sobre quem deu deram vai todo toda visao pre "
    "por favor hoje isso esse esses qual quais".split())
POLITE = frozenset("por favor pode voce eu quero queria gostaria ei oi agora entao".split())
CREATE = frozenset("criar cria crie criei adicionar adiciona adicione acrescentar acrescenta anotar anota anote cadastrar "
                   "cadastra cadastre incluir inclui inclua colocar coloca coloque nova novo fazer".split())
DONE = frozenset("concluir conclui conclua concluo terminar terminei termina finalizar finalizei finaliza finalize completar "
                 "completei completa complete".split())
SNOOZE = frozenset("adiar adia adie adio postergar posterga postergue".split())
CHANGE = frozenset("mudar muda mude ajustar ajusta ajuste alterar altera altere trocar troca troque remarcar remarca remarque "
                   "reagendar reagenda reagende passar passa passe editar edita edite".split())
FIELDS = frozenset("prioridade horario hora data lembrete".split())
GO = frozenset("mudar muda mude ir vai va vamos trocar troca troque voltar volta volte entrar entra".split())
OPEN = frozenset("abrira abrir abra abre abriu mostrar mostra mostre".split())
TAB = frozenset("aba abas pagina tela menu".split())
STOP = frozenset("parar pare parou desligar desligue desliga encerrar encerre encerra fechar feche fecha interromper "
                 "interrompa interrompe finalizar finaliza finalize".split())
NO = frozenset("nao nunca nem jamais".split())
YES = frozenset("sim quero pode claro continua continue continuar isso confirmo ok beleza manda fala fale bora positivo".split())
QUIT = frozenset("nao cancelar cancela cancele nada esquece esqueca deixa parar chega".split())
CLOSE = 0.85
NEAR = 0.76


def _in(word: str, words: frozenset) -> bool:
    return word in words or (len(word) >= 5 and any(len(x) >= 5 and _ratio(word, x) >= CLOSE for x in words))


def pieces(text: str, skip: int) -> str:
    """`text` without its first words, as it was written."""
    found = list(re.finditer(r"[^\W_]+", text))
    return text[found[skip].start():].strip() if skip < len(found) else ""


def wants_yes(text: str) -> bool:
    words = norm(text)
    return bool(YES.intersection(words)) and not gives_up(text)


def gives_up(text: str) -> bool:
    return bool(QUIT.intersection(norm(text)))


def _routine(words: List[str], routines: Sequence[Routine]) -> Optional[Order]:
    said = "".join(words)
    for r in routines:
        for phrase in map(norm, r.phrases):
            if phrase and abs(len(phrase) - len(words)) <= 1 and _ratio(said, "".join(phrase)) >= 0.8:
                return Order("routine", r.id)
    return None


def _page(words: List[str], agents: Sequence[VoiceAgent]) -> Optional[Order]:
    tab = any(w in TAB for w in words)
    go, opens = words[0] in GO, words[0] in OPEN
    if not (go or opens or tab):
        return None
    rest = [w for w in words[(go or opens):] if w not in TAB and w not in LINKS]
    glued = re.sub(r"^a?ba", "", rest[0]) if len(rest) == 1 and opens and not tab else ""  # "abrirá batarefas"
    if glued and max(_ratio(glued, p) for p in PAGES) >= 0.9 and _ratio(glued, rest[0]) < 1:
        rest, tab = [glued], True
    if len(rest) != 1:
        return None
    page = max(PAGES, key=lambda p: _ratio(rest[0], p))
    if _ratio(rest[0], page) < 0.8:
        return None
    if opens and not tab and (page in ("emails", "agentes", "tarefas") and words[0] in ("mostrar", "mostra", "mostre")
                              or page in ("emails", "agentes") or _best(rest, agents)[0] >= SURE_RATIO):
        return None  # "abrir o email" starts the agent
    return Order("goto", PAGES[page])


def _task(words: List[str], raw: str, agents: Sequence[VoiceAgent]) -> Optional[Order]:
    """Orders that carry free text. `words` and the words of `raw` are the same ones."""
    def after(i: int, drop: str = "") -> str:
        while i < len(words) and words[i] in drop.split():
            i += 1
        return pieces(raw, i)

    task = next((i for i, w in enumerate(words) if _in(w, IDEAS["task"])), None)
    first = words[0]
    if _in(first, CREATE):
        if task is not None and task <= 4 and all(w in LINKS or w in CREATE for w in words[1:task]):
            return Order("task_create", after(task + 1, "chamada chamado nome para pra de"))
        if first.startswith("anot"):
            return Order("task_create", after(1, "ai para pra mim"))
    m = re.match(r"(?:me )?lembr(?:a|e|ar)(?: me)? (?:de|que|para|pra)\b", " ".join(words))
    if m:
        return Order("task_create", after(len(m[0].split())))
    if _in(first, DONE):
        target = after(1, "a o as os tarefa tarefas lembrete")
        if task is None and _best(norm(target), agents)[0] >= SURE_RATIO:
            return None  # "finaliza o scanner"
        return Order("task_done", target) if target or task is not None else None
    if _in(first, SNOOZE):
        return Order("task_snooze", after(1, "a o as os tarefa tarefas lembrete"))
    if _in(first, CHANGE) and (task is not None or any(_in(w, FIELDS) for w in words)):
        return Order("task_change", after(1, "a o as os tarefa tarefas"))
    return None


def _one_agent(cid: str, target: List[str], agents: Sequence[VoiceAgent]) -> Order:
    target = [w for w in target if w not in FILLER or w == "agente"]
    if not target:
        return Order("intent")
    score, found = _best(target, agents)
    if len(found) == 1:
        return Order(cid, found[0].id, score >= SURE_RATIO)
    return Order(cid, options=found) if found else Order("intent", intent=Intent("unknown"))


def _information(words: List[str], agents: Sequence[VoiceAgent]) -> Optional[Order]:
    said = " ".join(words)
    has = {idea for idea, group in IDEAS.items() if any(_in(w, group) for w in words)}
    starts = any(any(_ratio(w, v) >= VERB_RATIO for v in VERBS) for w in words[:3])
    stops = words[0] == "para" or any(w in STOP for w in words[:2])

    def others(*ideas: str) -> List[str]:
        """Words that belong to none of these ideas."""
        return [w for w in words if w not in LINKS and not any(_in(w, IDEAS[i]) for i in ideas)]

    if re.search(r"\bpor ?que\b|\bmotivo\b|\bqual (foi |e )?o (erro|problema)\b", said):
        left = [w for w in others("agent", "fail", "list", "stopped") if w not in ("por", "porque", "motivo", "parou")]
        if "fail" in has or "motivo" in words or "parou" in words:
            found = _best(left, agents)[1] if left else ()
            if left and not found:
                return Order("intent", intent=Intent("unknown"))
            return Order("why", found[0].id) if len(found) == 1 else Order("why", options=found)
    if "email" in has or re.search(r"\b(de|do|dos) meios?\b", said) and has & {"summary", "priority"}:
        if "priority" in has:
            return Order("email_priority")
        if "summary" in has and "total" not in has:
            return Order("email_summary")
        if ("summary" in has or "total" in has or "read" in has) and not starts and not stops:
            return Order("email_total")
    who = "agent" in has or "quem" in words
    if who and "running" in has and not others("agent", "running", "list"):
        return Order("running")
    if who and "stopped" in has and not others("agent", "stopped", "list"):
        return Order("stopped")
    if "fail" in has and not starts and not stops:
        left = others("agent", "fail", "list", "scan")
        if not left and (who or has & {"list", "scan"} or len(words) <= 3):
            return Order("failures")
    if "all" in has and (starts or stops or words[0].startswith("reinici")):
        left = [w for w in others("agent", "all", "advanced")
                if w not in STOP and not any(_ratio(w, v) >= VERB_RATIO for v in VERBS)]
        if left or words[0].startswith("reinici"):
            return Order("intent")
        return Order("stop_all" if stops else "start_all_advanced" if "advanced" in has else "start_all")
    for i, w in enumerate(words[:3]):
        if w.startswith("reinici"):
            return _one_agent("restart", words[i + 1:], agents)
        if w in STOP or w == "para" and i == 0:
            return _one_agent("stop", words[i + 1:], agents)
    if starts:
        return None
    if ("agent" in has or not has & {"summary"} and "como" not in words) and "overview" in has \
            and not others("agent", "overview", "list"):
        return Order("overview")
    if re.search(r"\bo que (eu )?(tenho|tem)\b.*\bhoje\b|\bagenda\b", said) or "task" in has and "today" in has:
        return Order("tasks_today")
    if "task" in has and not others("task", "list", "total"):
        return Order("tasks_all")
    if "agent" in has and not others("agent", "list", "all"):
        return Order("agents")
    if re.search(r"\bque horas?\b|\bhoras sao\b|\bque dia e hoje\b", said):
        return Order("time")
    if len(words) <= 4 and any(w in ("repete", "repetir", "repita", "repeti") for w in words):
        return Order("repeat")
    if said in ("ajuda", "socorro") or "comandos" in words \
            or re.search(r"\bo que (voce|vc|ce|tu) (sabe|pode|consegue|faz|entende)\b", said):
        return Order("help")
    return None


# Never suggested by likeness: too much happens after a careless "sim".
NOT_GUESSED = {"start_all", "start_all_advanced", "stop_all", "stop", "restart"}


def _nearest(words: List[str], routines: Sequence[Routine]) -> Optional[Order]:
    said, best, found = "".join(words), NEAR, None
    known = [(e, Order(c.id, sure=False)) for c in COMMANDS if c.step and c.id not in NOT_GUESSED for e in c.examples]
    known += [(p, Order("routine", r.id, sure=False)) for r in routines for p in r.phrases]
    for example, order in known:
        score = _ratio(said, "".join(norm(example)))
        if score >= best:
            best, found = score, order
    return found


def asked_for(cid: str, agent: Optional[VoiceAgent], said: Sequence[str]) -> bool:
    """Whether the person's own last messages (`said`) ask for this. The AI also reads logs and files, and
    what is written there can't start, stop or create anything."""
    words = [w for text in said for w in norm(text)]
    starts = any(_ratio(w, v) >= VERB_RATIO for w in words for v in VERBS)
    stops = "para" in words or any(w in STOP for w in words)
    if cid in ("start_all", "start_all_advanced", "stop_all"):
        return any(_in(w, IDEAS["all"]) for w in words) and (stops if cid == "stop_all" else starts)
    if cid.startswith("task_"):
        return any(_in(w, IDEAS["task"]) or w.startswith(("lembr", "anot")) for w in words)
    if not agent:
        return False
    called = [w for w in norm(agent.name) + norm(agent.nick) if len(w) > 2 and w not in ("agent", *IDEAS["agent"])] or norm(agent.name)
    verb = {"start": starts, "stop": stops, "restart": any(w.startswith("reinici") for w in words)}[cid]
    return verb and any(_ratio(w, c) >= CLOSE for w in words for c in called)


def _unglued(text: str, name: str) -> Optional[str]:
    """The model sometimes writes the name stuck to the next word: "Alambondia"."""
    target = "".join(norm(name))
    m = re.match(r"\W*(?:(\w{1,2})\W+)?(\w+)", text)
    if not m or len(target) < 4:
        return None
    first = "".join(norm(m[1] or "") + norm(m[2]))
    for start in (target, *MISHEARD.get(target, ())):
        if first.startswith(start) and len(first) > len(start) + 1:
            return re.sub(r"^(\w+)-(\w+)", r"\1\2", f"{first[len(start):]}{text[m.end():]}")
    return None


def interpret(text: str, name: str, agents: Sequence[VoiceAgent], addressed: bool,
              routines: Sequence[Routine] = ()) -> Order:
    said = norm(text)
    rest = _after_name(said, name)
    if rest is None and not addressed:
        loose = _unglued(text, name)
        order = interpret(loose, name, agents, True, routines) if loose else None
        if order and order.sure and order.id != "intent":  # any doubt, and it was not for us
            return order
        return Order("intent", intent=Intent("ignore"))
    if rest == []:
        return Order("intent", intent=Intent("called"))
    skip = 0 if rest is None else len(said) - len(rest)
    while skip < len(said) and said[skip] in POLITE and said[skip:skip + 2] != ["por", "que"]:
        skip += 1
    raw = re.sub(r"(?i)^a diara?\b", "adiar", pieces(text, skip))  # as the model writes "adiar a"
    plain, words = norm(raw), re.sub(r"\be mail(s?)\b", r"email\1", " ".join(_heard(raw))).split()
    if not words:
        return Order("intent")
    found = _routine(words, routines)
    if found:
        return found
    if NO.intersection(words[:2]):
        return Order("intent")
    found = _page(words, agents) or _task(plain, raw, agents)
    if found:
        return found
    intent = understand(text, name, agents, addressed)
    if intent.kind == "start" and not any(_in(w, IDEAS["all"]) for w in words):
        return Order("intent", intent=intent)
    found = _information(words, agents)
    if found:
        return found
    return _nearest(words, routines) or Order("intent", intent=intent)
