import json

import pytest

import voice_config as vc


def test_defaults_when_there_is_no_file():
    assert {k: v for k, v in vc.load().items() if k not in ("routines", "alerts", "ran")} == {"enabled": False, "wake": False, "name": "Alan", "mic": "", "voice": "Daniel",
                         "volume": 80, "model": "leve", "device": "cpu", "brain": "local", "agents": {}}


@pytest.mark.parametrize("content", ["{ruim", "[1]", "", "null"])
def test_broken_file_is_ignored(content):
    vc.VOICE_FILE.write_text(content, encoding="utf-8")
    assert vc.load() == vc.DEFAULTS


def test_bad_fields_fall_back_one_by_one():
    vc.VOICE_FILE.write_text(json.dumps({
        "enabled": "sim", "wake": True, "name": "", "volume": 900, "mic": 3, "extra": 1,
        "agents": {"a": {"nick": "email", "confirm": True}, "b": "x", "c": {"nick": 5}},
    }), encoding="utf-8")
    cfg = vc.load()
    assert cfg == {**vc.DEFAULTS, "wake": True, "agents": {"a": {"nick": "email", "confirm": True}}}


def test_update_saves_and_keeps_the_rest():
    vc.update(name=" Jarvis ", volume=30)
    vc.update(enabled=True)
    assert vc.load() == {**vc.DEFAULTS, "name": "Jarvis", "volume": 30, "enabled": True}


def test_changing_what_load_returned_does_not_change_the_defaults():
    vc.load()["agents"]["a"] = {}
    assert vc.load()["agents"] == {}


@pytest.mark.parametrize("fields", [
    {"volume": -1}, {"volume": 101}, {"volume": True}, {"name": "Meu Alan"}, {"name": "Al"}, {"name": "---"},
    {"name": "Iniciar"}, {"name": "Parar"}, {"name": "x" * 21}, {"enabled": "sim"}, {"mic": 1}, {"outro": 1},
])
def test_invalid_values_are_refused(fields):
    with pytest.raises(vc.Invalid):
        vc.update(**fields)
    assert vc.load() == vc.DEFAULTS


OTHERS = {"e": "Email-agent", "s": "Raptor Scanner"}


def test_set_agent():
    vc.set_agent("e", " email ", False, OTHERS)
    vc.set_agent("s", "", True, OTHERS)
    assert vc.load()["agents"] == {"e": {"nick": "email", "confirm": False}, "s": {"nick": "", "confirm": True}}


def test_agent_can_keep_its_own_nick_or_name():
    vc.set_agent("e", "email", False, OTHERS)
    vc.set_agent("e", "E-mail", True, OTHERS)
    vc.set_agent("e", "email agent", True, OTHERS)
    assert vc.load()["agents"]["e"]["nick"] == "email agent"


@pytest.mark.parametrize("nick", ["Émail", "E-mail", "email agent", "raptor-scanner", "Alan", "---", "iniciar", "x" * 41])
def test_repeated_or_unusable_nick_is_refused(nick):
    vc.set_agent("e", "email", False, OTHERS)
    with pytest.raises(vc.Invalid):
        vc.set_agent("z", nick, False, {**OTHERS, "z": "Outro"})
    assert "z" not in vc.load()["agents"]


def test_name_equal_to_a_nick_is_refused():
    vc.set_agent("e", "Jarvis", False, OTHERS)
    with pytest.raises(vc.Invalid):
        vc.update(name="jarvis")


def test_remove_agent_drops_only_that_one():
    vc.set_agent("e", "email", False, OTHERS)
    vc.set_agent("s", "scanner", True, OTHERS)
    vc.remove_agent("e")
    vc.remove_agent("nope")
    assert list(vc.load()["agents"]) == ["s"]
