"""Spoken text -> what to do. Pure: no microphone, no model, no agent is started here.

The limits (0.75, 0.83, 0.72, 0.08) were tuned on real recognition of the user's voice; see
docs/superpowers/specs/2026-12-22-voz-design.md.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class VoiceAgent:
    id: str
    name: str
    nick: str = ""


@dataclass(frozen=True)
class Intent:
    """kind: ignore (not talking to us) | called (only the name) | start | ask (agent clear, verb
    not) | choose (more than one agent fits) | unknown (no such agent) | unclear."""
    kind: str
    agents: Tuple[VoiceAgent, ...] = ()


VERBS = frozenset(
    "iniciar inicie inicia inicio iniciando iniciou iniciado inici "
    "executar execute executa executando executou executado rodar rode roda rodando rodou "
    "abrir abra abre abrindo abriu ligar ligue liga ligando ligou".split())
# Orders we don't take. "reiniciar" is close enough to "iniciar" to be mistaken for it.
OTHER_ORDERS = frozenset(
    "nao nunca parar pare para parou reiniciar reinicie reinicia reiniciando desligar desligue desliga "
    "encerrar encerre encerra fechar feche fecha cancelar cancele cancela".split())
FILLER = frozenset("o a os as e ei oi por favor pra para mim ai agente".split())
NOT_AN_ANSWER = frozenset("ou nem nenhum nenhuma".split())  # "Raptor A ou Raptor B" is our own question
# Ways the model misheard a name, seen in the voice test.
MISHEARD = {"alan": {"alun", "alam"}}

NAME_RATIO = 0.75
VERB_RATIO = 0.83
AGENT_RATIO = 0.72
SURE_RATIO = 0.85  # below this it is almost the name ("backup notas" for "Backup fotos"): ask first
TIE = 0.08
MAX_WORDS_IN_ANSWER = 3
MAX_WORDS_WITHOUT_VERB = 5  # longer than that is the model repeating the hint, or other talk


def norm(text: str) -> List[str]:
    """Lower-case words without accents or punctuation."""
    t = unicodedata.normalize("NFD", text.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", t).split()


def _heard(text: str) -> List[str]:
    """norm(), undoing how the model writes "email" said in Portuguese: "e meio"."""
    return re.sub(r"\be ?meio\b", "email", " ".join(norm(text))).split()


def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def refuses(words: Sequence[str], agents: Sequence[VoiceAgent] = ()) -> bool:
    """Someone giving up, or asking for something we don't do. Words that are part of the names of
    `agents` don't count, and neither does "para mim"."""
    names = {w for a in agents for w in norm(a.name) + norm(a.nick)}
    words = re.sub(r"\bpara (mim|nos)\b", "", " ".join(words)).split()
    return any(w not in names and (w in OTHER_ORDERS or w.startswith("reinici")) for w in words)


def _after_name(words: List[str], name: str) -> Optional[List[str]]:
    """Words after the assistant's name, or None when the sentence doesn't start by calling it."""
    target = "".join(norm(name))
    for i, w in enumerate(words[:3]):
        # With 3 letters, one wrong letter is already another word: "Ana" and "na".
        close = w == target if len(target) <= 3 else _ratio(w, target) > NAME_RATIO
        if close or w in MISHEARD.get(target, ()):
            return words[i + 1:]
        if w not in FILLER:
            return None
    return None


def _match(words: Sequence[str], agents: Sequence[VoiceAgent]) -> Tuple[VoiceAgent, ...]:
    """Agents that fit these words: none, one, or the tied ones."""
    return _best(words, agents)[1]


def _best(words: Sequence[str], agents: Sequence[VoiceAgent]) -> Tuple[float, Tuple[VoiceAgent, ...]]:
    """How well the best one fits, and _match()."""
    words = list(words)
    while words and words[0] in FILLER:
        words.pop(0)
    while words and words[-1] in FILLER - {"agente"}:  # "email agente" is how "email-agent" sounds
        words.pop()
    if not words:
        return 0, ()
    spoken = "".join(words)
    number = _digits(spoken)
    scores = []
    for a in agents:
        aliases = [x for x in (norm(a.name), norm(a.nick)) if x]
        if not aliases:
            continue
        # "bot 2" is never "Bot 1", however alike they are.
        score = max((_ratio(spoken, "".join(x)) for x in aliases if not number or _digits("".join(x)) == number),
                    default=0)
        if all(any(_ratio(w, part) >= 0.8 for part in aliases[0]) for w in words):
            score = max(score, 0.85)  # a piece of the name: "raptor"
        scores.append((score, a))
    best = max((s for s, _ in scores), default=0)
    if best < AGENT_RATIO:
        return best, ()
    return best, tuple(a for s, a in scores if best - s < TIE)


def understand(text: str, name: str, agents: Sequence[VoiceAgent], addressed: bool) -> Intent:
    """`addressed`: the person is surely talking to us (microphone button, or right after the name)."""
    words = _heard(text)
    rest = _after_name(words, name)
    if rest is None:
        if not addressed:
            return Intent("ignore")
        rest = words
    elif not rest:
        return Intent("called")

    for i, w in enumerate(rest[:4]):
        if refuses([w]):
            return Intent("unclear")
        if any(_ratio(w, v) >= VERB_RATIO for v in VERBS):
            target = [x for x in rest[i + 1:] if x not in FILLER]
            if not target:
                return Intent("unclear")
            score, found = _best(rest[i + 1:], agents)
            if refuses(rest[i + 1:], found):
                return Intent("unclear")
            if len(found) == 1:
                return Intent("start" if score >= SURE_RATIO else "ask", found)
            return Intent("choose" if found else "unknown", found)

    if len(rest) <= MAX_WORDS_WITHOUT_VERB and not refuses(rest):
        for size in (1, 2, 3):
            found = _match(rest[-size:], agents) if len(rest) >= size else ()
            if len(found) == 1:
                return Intent("ask", found)
    return Intent("unclear")


def pick(text: str, options: Sequence[VoiceAgent]) -> Optional[VoiceAgent]:
    """The answer to "Qual deles?", or None if it still isn't clear."""
    words = _heard(text)
    if refuses(words, options) or NOT_AN_ANSWER.intersection(words):
        return None
    words = [w for w in words if w not in VERBS and w not in FILLER]
    whole = _match(words, options)
    # A piece of the answer is enough only when it is short: a long one is other talk, or the hint list.
    pieces = [_match(words[i:i + size], options) for size in (1, 2) for i in range(len(words) - size + 1)]
    named = {m[0] for m in pieces if len(m) == 1}
    if len(named) > 1:
        return None
    if len(whole) == 1:
        return whole[0]
    return named.pop() if named and len(words) <= MAX_WORDS_IN_ANSWER else None


def is_yes(text: str) -> bool:
    words = norm(text)
    return bool({"sim", "confirmo"}.intersection(words)) and not refuses(words)


def hints(name: str, agents: Sequence[VoiceAgent]) -> str:
    """Words for the model to expect. No verbs: if it repeats them in silence, it isn't an order."""
    words: List[str] = []
    for a in agents:
        words += [a.name] if not a.nick else [a.name, a.nick]
    return ", ".join([*words, name])
