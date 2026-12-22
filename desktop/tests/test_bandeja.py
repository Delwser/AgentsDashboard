"""The icon near the clock: with the window hidden, it is all the person sees."""
import pytest

import bandeja


def snap(state="idle", **f):
    return {"state": state, "wake": False, "enabled": True, "installed": True, **f}


@pytest.mark.parametrize("voice,open_", [
    (snap("waiting", wake=True), True), (snap("hearing"), True), (snap("thinking"), True),
    (snap("speaking", wake=True), True), (snap("speaking"), False),
    (snap("idle"), False), (snap("off"), False), (snap("loading", wake=True), False), ({}, False),
])
def test_mic_open(voice, open_):
    assert bandeja.mic_open(voice) is open_


def test_menu():
    assert bandeja.itens(snap(wake=True)) == [("Abrir", None, True), ("Escuta por voz", True, True), ("Sair", None, True)]
    assert bandeja.itens(snap())[1] == ("Escuta por voz", False, True)
    assert bandeja.itens(snap(wake=True, enabled=False))[1] == ("Escuta por voz", False, True)
    assert bandeja.itens(snap(installed=False))[1] == ("Escuta por voz", False, False)


def test_turning_the_listening_on_turns_the_voice_on_too():
    assert bandeja.mudanca(snap(enabled=False)) == {"enabled": True, "wake": True}
    assert bandeja.mudanca(snap()) == {"enabled": True, "wake": True}
    assert bandeja.mudanca(snap(wake=True)) == {"wake": False}  # the button goes on working


def test_title_says_the_microphone_is_open():
    assert bandeja.titulo(snap()) == "Agents Dashboard"
    assert "microfone ligado" in bandeja.titulo(snap("waiting", wake=True))


def test_icons_exist_and_differ():
    normal, mic = (bandeja.ICONES / n for n in ("relogio.png", "relogio-mic.png"))
    assert normal.read_bytes()[:4] == b"\x89PNG" and normal.read_bytes() != mic.read_bytes()
    assert (bandeja.ICONES / "AgentsDashboard.ico").read_bytes()[:4] == b"\x00\x00\x01\x00"
