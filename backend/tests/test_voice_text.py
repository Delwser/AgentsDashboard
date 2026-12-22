import pytest

from voice_text import VoiceAgent, hints, is_yes, pick, understand

E = VoiceAgent("e", "Email-agent", "email")
S = VoiceAgent("s", "Raptor Scanner", "scanner")
B = VoiceAgent("b", "Raptor Bounty", "bounty")
AGENTS = [E, S, B]


def ids(intent):
    return [a.id for a in intent.agents]


# Most of these texts are what the model really heard in the user's voice test.
@pytest.mark.parametrize("text,addressed,kind,expected", [
    ("Alan, iniciar o email.", False, "start", ["e"]),
    ("Alan, inicio o email-agent.", False, "start", ["e"]),
    ("Alan, liga o email, por favor.", False, "start", ["e"]),
    ("Alan, abriu o Raptor Bounty", False, "start", ["b"]),
    ("Alan, Iniciado Raptor Scanner", False, "start", ["s"]),
    ("Alun, iniciar o email", False, "start", ["e"]),
    ("Alan, iniciar o email", True, "start", ["e"]),
    ("Iniciando Bounty", True, "start", ["b"]),
    ("Inici o email-agent.", True, "start", ["e"]),
    ("Iniciar o e-mail.", True, "start", ["e"]),
    ("o Daryl Scanner", True, "ask", ["s"]),
    ("Zyktor Raptor Scanner", True, "ask", ["s"]),
    ("Alan, iniciar o Raptor", False, "choose", ["s", "b"]),
    ("Alan.", False, "called", []),
    ("Iniciar a impressora.", True, "unknown", []),
    ("Alan, iniciar", False, "unclear", []),
    ("Alan, que horas são", False, "unclear", []),
    ("Iniciar o email", False, "ignore", []),
    ("Fala galera, bem-vindos a mais um vídeo", False, "ignore", []),
    ("A aula vai iniciar às oito", False, "ignore", []),
    ("", False, "ignore", []),
    ("", True, "unclear", []),
])
def test_understand(text, addressed, kind, expected):
    intent = understand(text, "Alan", AGENTS, addressed)
    assert (intent.kind, ids(intent)) == (kind, expected)


@pytest.mark.parametrize("text,addressed,kind", [
    ("Alan, abrou e meio.", False, "ask"), ("Iniciar e meio", True, "start"), ("Alan, abriu e meio.", False, "start"),
    ("Abrir o emeio", True, "start"), ("Iniciar e meio", False, "ignore"),
])
def test_email_heard_as_e_meio(text, addressed, kind):
    """How the Portuguese pronunciation of "email" was written by the model, three times."""
    intent = understand(text, "Alan", AGENTS, addressed)
    assert (intent.kind, ids(intent)) == (kind, [] if kind == "ignore" else ["e"])


@pytest.mark.parametrize("text", [
    "Alan, não inicie o email", "Alan, reiniciar o email", "Alan, reinicie o email", "Alan, parar o email",
    "Alan, para o email", "Alan, pare o scanner", "Alan, desligar o email", "Alan, fechar o email",
])
def test_opposite_or_other_orders_never_start(text):
    assert understand(text, "Alan", AGENTS, False).kind == "unclear"


def test_agent_without_nick_uses_its_name():
    plain = [VoiceAgent("e", "Email-agent"), VoiceAgent("s", "Raptor Scanner")]
    assert ids(understand("Rodar o raptor scanner", "Alan", plain, True)) == ["s"]


def test_other_assistant_name():
    assert understand("Jarvis, iniciar o email", "Jarvis", AGENTS, False).kind == "start"
    assert understand("Alan, iniciar o email", "Jarvis", AGENTS, False).kind == "ignore"


def test_same_name_twice_asks():
    twins = [VoiceAgent("1", "Bot"), VoiceAgent("2", "Bot")]
    intent = understand("Iniciar o bot", "Alan", twins, True)
    assert (intent.kind, ids(intent)) == ("choose", ["1", "2"])


def test_name_without_letters_never_matches():
    odd = [VoiceAgent("x", "---", "")]
    for text in ("Iniciar", "Iniciar o", "Iniciar a impressora", "impressora"):
        assert understand(text, "Alan", odd, True).agents == ()


def test_no_agents():
    assert understand("Iniciar o email", "Alan", [], True).kind == "unknown"


def test_hint_repeated_by_the_model_starts_nothing():
    text = hints("Alan", AGENTS)
    for addressed in (True, False):
        assert understand(text, "Alan", AGENTS, addressed).kind not in ("start", "ask")


def test_hints_have_every_name_and_no_verb():
    text = hints("Alan", AGENTS + [VoiceAgent("p", "Outro")])
    for name in ("Email-agent", "email", "Raptor Scanner", "bounty", "Outro"):
        assert name in text
    assert text.endswith("Alan") and "inici" not in text.lower()


@pytest.mark.parametrize("text,yes", [
    ("Sim.", True), ("Confirmo", True), ("Sim, confirmo!", True), ("não", False), ("sim, não", False),
    ("assim", False), ("", False), ("Alan, sim", True),
])
def test_yes(text, yes):
    assert is_yes(text) is yes


def test_pick_one_of_the_options():
    assert pick("o scanner", [S, B]) == S
    assert pick("Bounty.", [S, B]) == B
    assert pick("iniciar o raptor bounty", [S, B]) == B
    assert pick("raptor", [S, B]) is None
    assert pick("o email", [S, B]) is None
    assert pick("", [S, B]) is None


# ── found by the final review ──

@pytest.mark.parametrize("answer", [
    hints("Alan", AGENTS), "Qual deles: Raptor Scanner ou Raptor Bounty?", "Raptor Scanner ou Raptor Bounty?",
    "ou Raptor Bounty", "nem o scanner nem o bounty", "nenhum, bounty", "quanto custa um bounty", "scanner bounty",
])
def test_pick_refuses_echo_hint_list_and_other_talk(answer):
    assert pick(answer, [S, B]) is None


def test_pick_still_takes_polite_answers():
    assert pick("quero o raptor bounty por favor", [S, B]) == B


@pytest.mark.parametrize("text", [
    "Alan, iniciar o email não", "Alan, iniciar o bounty, não", "Alan, inicia o email não, para",
    "Alan, iniciar o raptor scanner, cancela", "Alan, inicia o email, para", "Alan, reiniciou o email",
    "Alan, reinicio o email", "Alan, reiniciado o email", "Alan, reinício do email",
])
def test_giving_up_in_the_same_sentence(text):
    assert understand(text, "Alan", AGENTS, False).kind == "unclear"


def test_para_mim_is_not_an_order_to_stop():
    assert ids(understand("Alan, inicia o scanner para mim", "Alan", AGENTS, False)) == ["s"]


def test_agent_whose_name_has_such_a_word():
    home = VoiceAgent("h", "Para Casa")
    assert understand("Alan, iniciar o para casa", "Alan", [home, E], False).kind == "start"


@pytest.mark.parametrize("registered,said", [
    ("Bot 1", "iniciar o bot 2"), ("Bot 1", "iniciar o bot 12"), ("Backup fotos", "iniciar backup notas"),
])
def test_almost_the_name_asks_first(registered, said):
    assert understand(said, "Alan", [VoiceAgent("x", registered)], True).kind in ("ask", "unknown")


def test_numbered_agents_are_told_apart():
    bots = [VoiceAgent("1", "Bot 1"), VoiceAgent("2", "Bot 2")]
    intent = understand("iniciar o bot 2", "Alan", bots, True)
    assert (intent.kind, ids(intent)) == ("start", ["2"])


@pytest.mark.parametrize("name,text", [("Ana", "Na sala, liga o scanner"), ("Eva", "Leva e liga o scanner")])
def test_short_names_need_an_exact_match(name, text):
    assert understand(text, name, AGENTS, False).kind == "ignore"
    assert understand(f"{name}, liga o scanner", name, AGENTS, False).kind == "start"
