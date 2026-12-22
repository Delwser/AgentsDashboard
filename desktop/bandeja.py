"""The icon near the clock."""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

ICONES = Path(__file__).resolve().parent / "icones"
NOME = "Agents Dashboard"


def mic_open(snap: Dict) -> bool:
    """Whether someone's voice is being picked up right now."""
    state = snap.get("state")
    return state in ("waiting", "hearing", "thinking") or (state == "speaking" and bool(snap.get("wake")))


def _escutando(snap: Dict) -> bool:
    return bool(snap.get("enabled") and snap.get("wake"))


def itens(snap: Dict) -> List[Tuple[str, Optional[bool], bool]]:
    """(label, checked or None, enabled)"""
    return [("Abrir", None, True), ("Escuta por voz", _escutando(snap), bool(snap.get("installed"))), ("Sair", None, True)]


def mudanca(snap: Dict) -> Dict:
    """What clicking "Escuta por voz" changes. Turning it off keeps the microphone button working."""
    return {"wake": False} if _escutando(snap) else {"enabled": True, "wake": True}


def titulo(snap: Dict) -> str:
    return f"{NOME} — microfone ligado" if mic_open(snap) else NOME


class Bandeja:
    def __init__(self, abrir: Callable, sair: Callable, escuta: Callable[[Dict], None], snap: Dict):
        import pystray
        from PIL import Image

        self._snap = snap
        self._imagens = {mic: Image.open(ICONES / n) for mic, n in ((False, "relogio.png"), (True, "relogio-mic.png"))}
        rotulos = [i[0] for i in itens(snap)]
        self._icone = pystray.Icon("AgentsDashboard", self._imagens[mic_open(snap)], titulo(snap), pystray.Menu(
            pystray.MenuItem(rotulos[0], lambda: abrir(), default=True),
            pystray.MenuItem(rotulos[1], lambda: escuta(mudanca(self._snap)),
                             checked=lambda _: itens(self._snap)[1][1], enabled=lambda _: itens(self._snap)[1][2]),
            pystray.MenuItem(rotulos[2], lambda: sair())))

    def iniciar(self) -> None:
        self._icone.run_detached()

    def atualizar(self, snap: Dict) -> None:
        mudou = mic_open(snap) != mic_open(self._snap)
        self._snap = snap
        if mudou:
            self._icone.icon = self._imagens[mic_open(snap)]
            self._icone.title = titulo(snap)
        self._icone.update_menu()

    def avisar(self, texto: str) -> None:
        self._icone.notify(texto, NOME)

    def parar(self) -> None:
        self._icone.stop()
