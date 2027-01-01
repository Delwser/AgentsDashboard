"""Agents Dashboard as a Windows program: the same server, in a window of its own.

python desktop/programa.py [--relogio | --sair | --apagar-dados | agentsdashboard:<page>]
  --relogio       starts only near the clock (used when it starts with Windows)
  --sair          closes the open program and the agents that use its Python (used by the installer)
  --apagar-dados  deletes the data folder (used by the uninstaller)
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
from ctypes import wintypes
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

RAIZ = Path(__file__).resolve().parent.parent
for _pasta in (RAIZ / "backend", RAIZ / "desktop"):
    if str(_pasta) not in sys.path:
        sys.path.insert(0, str(_pasta))

try:
    import paths  # noqa: E402
    import porta  # noqa: E402
except Exception as _e:  # noqa: BLE001 - there is no log yet, and without a console nobody would know
    if __name__ != "__main__":
        raise
    _texto = f"O Agents Dashboard não conseguiu abrir ({type(_e).__name__}: {_e}).\n\nInstale o programa de novo."
    if {"--sem-janela", "--sair", "--apagar-dados"} & set(sys.argv):
        print(f"[programa] {_texto}")
    else:
        ctypes.windll.user32.MessageBoxW(None, _texto, "Agents Dashboard", 0x10030)
    sys.exit(1)

NOME = "Agents Dashboard"
LOG = paths.DATA / "programa.log"
PROTOCOLO = "agentsdashboard:"
ESPERA = 15          # seconds a second start waits for the first one to be ready
MINIMO = (1000, 640)
PADRAO = (1280, 800)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateMutexW.restype = kernel32.OpenMutexW.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_sem_janela = False


def esperar(pronto: Callable, segundos: float) -> bool:
    fim = time.time() + segundos
    while not pronto():
        if time.time() > fim:
            return False
        time.sleep(0.1)
    return True


# ─── Messages of Windows ──────────────────────────────────────────────────────

def _caixa(texto: str, tipo: int) -> int:
    if _sem_janela:
        print(f"[programa] {texto}")
        return 0
    return user32.MessageBoxW(None, texto, NOME, tipo | 0x10000)  # MB_SETFOREGROUND


def avisar(texto: str) -> None:
    _caixa(texto, 0x30)  # MB_ICONWARNING


def perguntar(texto: str) -> bool:
    return _caixa(texto, 0x4 | 0x20) == 6  # MB_YESNO | MB_ICONQUESTION, IDYES


def perguntar_saida(texto: str) -> Optional[bool]:
    return {6: True, 7: False}.get(_caixa(texto, 0x3 | 0x20))  # MB_YESNOCANCEL


# ─── Command line and log ─────────────────────────────────────────────────────

def opcoes(argv: Sequence[str]) -> argparse.Namespace:
    # Any web page can open our links, and a badly quoted one arrives as several arguments. Whatever comes
    # after the link is not ours: --apagar-dados there would delete everything.
    fim = next((i for i, a in enumerate(argv) if a.lower().startswith(PROTOCOLO)), len(argv))
    argv = list(argv[:fim + 1])
    p = argparse.ArgumentParser(allow_abbrev=False)
    p.add_argument("--relogio", action="store_true")
    p.add_argument("--sair", action="store_true")
    p.add_argument("--apagar-dados", action="store_true")
    p.add_argument("--sem-janela", action="store_true", help="só para os testes")
    p.add_argument("--porta", type=int, default=porta.PORT, help="só para os testes")
    p.add_argument("link", nargs="?", default="")
    o = p.parse_args(argv)
    o.rota = ""
    if o.link.lower().startswith(PROTOCOLO):  # only a plain page of ours gets through
        rota = o.link[len(PROTOCOLO):].lstrip("/")
        if re.fullmatch(r"#/[A-Za-z0-9_/-]{0,190}", rota):
            o.rota = rota
    return o


def preparar_log(arquivo: Path) -> None:
    """Without a console there is no output: everything goes to a file, renewed after 1 MB."""
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    try:
        if arquivo.stat().st_size > 1_000_000:
            os.replace(arquivo, arquivo.with_suffix(".log.1"))
    except OSError:
        pass  # first run, or open in the program that is already running
    sys.stdout = sys.stderr = open(arquivo, "a", encoding="utf-8", errors="replace", buffering=1)


# ─── One program at a time ────────────────────────────────────────────────────

class Trava:
    """Named mutex: held from the first instant, long before the port is open."""
    def __init__(self, port: int):
        self._h = kernel32.CreateMutexW(None, False, self.nome(port))
        self.minha = ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS

    @staticmethod
    def nome(port: int) -> str:
        return f"Local\\AgentsDashboard-{port}"

    @classmethod
    def existe(cls, port: int) -> bool:
        h = kernel32.OpenMutexW(0x100000, False, cls.nome(port))  # SYNCHRONIZE
        if h:
            kernel32.CloseHandle(h)
        return bool(h)

    def soltar(self) -> None:
        kernel32.CloseHandle(self._h)


def pedir(port: int, rota: str, corpo: dict) -> None:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{rota}", json.dumps(corpo).encode(),
                                 {"Content-Type": "application/json"})
    # No proxy: this never leaves the machine.
    urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=30).close()


def mostrar_aberto(port: int, rota: str) -> Optional[int]:
    """Exit code, or None if the other program has just closed and this one can open."""
    fim = time.time() + ESPERA
    while time.time() < fim:
        if not Trava.existe(port):
            return None
        quem = porta.dono(port)
        if quem.tipo == "programa":
            try:
                # Windows only lets the program the person just clicked bring a window to the front.
                user32.AllowSetForegroundWindow(quem.pid or 0)
                pedir(port, "/api/app/show", {"route": rota})
                return 0
            except OSError:
                pass  # it is closing
        time.sleep(0.2)
    avisar("O Agents Dashboard está abrindo ou fechando e ainda não respondeu. Espere um pouco e tente de novo.")
    return 1


def preparar_porta(port: int, *, dono: Callable, perguntar: Callable, avisar: Callable,
                   encerrar: Callable, mostrar: Callable) -> Optional[int]:
    """None = free to open here; otherwise the exit code."""
    quem = dono(port)
    if quem.tipo == "navegador":
        if not perguntar("O modo navegador do Agents Dashboard está aberto, e os dois não funcionam ao mesmo tempo.\n\n"
                         "Fechar o modo navegador e abrir o programa? Os agentes que ele iniciou continuam rodando."):
            return 0
        agora = dono(port)
        if agora == quem:
            encerrar(quem.pid)
            esperar(lambda: dono(port).tipo != "navegador", 5)
            agora = dono(port)
        quem = agora
    if quem.tipo == "programa":
        mostrar()
        return 0
    if quem.tipo != "livre":
        avisar(f"Outro programa está usando a porta {port}, que o Agents Dashboard precisa.\n\n"
               "Feche esse programa e abra de novo. Se outra pessoa entrou neste PC com a conta dela, "
               "o Agents Dashboard pode estar aberto lá.")
        return 1
    return None


# ─── Window ───────────────────────────────────────────────────────────────────

def cabe(pos, telas: Sequence[Tuple[int, int, int, int]]) -> bool:
    """Whether enough of the title bar shows on some screen for the window to be dragged."""
    if not isinstance(pos, list) or len(pos) != 4 or not all(type(v) is int for v in pos):
        return False
    x, y, w, _h = pos
    return any(min(x + w, sx + sw) - max(x, sx) >= 100 and sy - 10 <= y and y + 30 <= sy + sh
               for sx, sy, sw, sh in telas)


def telas() -> List[Tuple[int, int, int, int]]:
    achadas = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    def uma(_m, _dc, r, _d):
        r = r.contents
        achadas.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
        return True
    user32.EnumDisplayMonitors(None, None, uma, 0)
    return achadas


def ao_fechar(saindo: bool, esconder: Callable, desligando: Callable[[], bool]) -> bool:
    """The X: True lets the window close. Windows shutting down must never be held."""
    if saindo or desligando():
        return True
    esconder()
    return False


def pedir_saida(agentes: List[str], na_tela: Callable, caixa: Callable, parar: Callable, encerrar: Callable) -> None:
    if agentes and na_tela(agentes):
        return  # the dashboard asks, and its answer comes back through /api/app/quit
    if agentes:
        resposta = caixa(f"Ainda rodando: {', '.join(agentes)}.\n\nParar antes de sair?\n\n"
                         "Sim: para todos.\nNão: deixa rodando.")
        if resposta is None:
            return
        if resposta:
            parar()
    encerrar()


def tarefa_do_navegador() -> bool:
    return subprocess.run(["schtasks", "/query", "/tn", "AgentsDashboard"], stdin=subprocess.DEVNULL,
                          capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW).returncode == 0


def avisar_tarefa(existe: Callable[[], bool] = tarefa_do_navegador, dizer: Callable[[str], None] = avisar) -> None:
    import program
    if program.settings()["task_notice_shown"] or not existe():
        return
    program.update_settings(task_notice_shown=True)
    dizer("O modo navegador também está marcado para iniciar com o Windows, e os dois não funcionam ao mesmo tempo.\n\n"
          "Para ficar só com o programa, abra a pasta do modo navegador, clique com o botão direito em "
          "remover_tarefa.bat e escolha Executar como administrador.")


class Janela:
    """The window and the icon. Everything here runs on the main thread or is safe from any other."""

    def __init__(self, port: int, relogio: bool, rota: str):
        import webview

        import agent_manager as am
        import bandeja
        import main
        import program
        import voice_config
        self._am, self._program, self._webview = am, program, webview
        self._origem, self._saindo = f"http://localhost:{port}/", False

        def escuta(mudar):
            try:
                voice_config.update(**mudar)
                main.voice_service.refresh()
            except Exception as e:  # noqa: BLE001 - shown to the person, e.g. no name chosen yet
                self._icone.avisar(str(e))
        self._icone = bandeja.Bandeja(self.mostrar, self.sair, escuta, main.voice_service.snapshot())
        program.on_voice(self._icone.atualizar)

        import webview.platforms.winforms  # noqa: F401 - makes the process DPI aware before measuring anything
        self._escala = user32.GetDpiForSystem() / 96
        onde = {"width": PADRAO[0], "height": PADRAO[1]}
        salvo = program.settings()["window"]
        if cabe(salvo, telas()):
            x, y, w, h = (round(v / self._escala) for v in salvo)
            onde = {"x": x, "y": y, "width": max(w, MINIMO[0]), "height": max(h, MINIMO[1])}
        webview.settings["ALLOW_DOWNLOADS"] = True
        self._w = webview.create_window(NOME, self._origem + rota, min_size=MINIMO, hidden=relogio, **onde)
        self._w.events.closing += self._fechando
        self._w.events.loaded += self._carregou
        self._pronta = False

    def rodar(self) -> None:
        import bandeja
        self._icone.iniciar()
        try:
            # only now, and in a thread of its own: what was asked while opening needs the window running
            self._webview.start(lambda: self._program.attach(show=self.mostrar, quit=self.encerrar), private_mode=False, storage_path=str(paths.DATA / "janela"),
                                icon=str(bandeja.ICONES / "AgentsDashboard.ico"))
        finally:
            self._icone.parar()

    # ── events ──
    def _carregou(self) -> None:
        if self._pronta:
            return
        self._pronta = True
        from System import Action

        def liga():
            self._w.native.browser.webview.CoreWebView2.PermissionRequested += self._permissao
        self._w.native.Invoke(Action(liga))

    def _permissao(self, _sender, pedido) -> None:
        """Pasting in the terminal reads the clipboard; without an answer the page waits forever."""
        from Microsoft.Web.WebView2.Core import CoreWebView2PermissionKind, CoreWebView2PermissionState
        if pedido.PermissionKind == CoreWebView2PermissionKind.ClipboardRead and str(pedido.Uri).startswith(self._origem):
            pedido.State = CoreWebView2PermissionState.Allow

    def _fechando(self) -> bool:
        return ao_fechar(self._saindo, self._esconder, lambda: bool(user32.GetSystemMetrics(0x2000)))  # SM_SHUTTINGDOWN

    def _esconder(self) -> None:
        import main
        main.chat_service.hang_up()  # with the window closed nobody sees that the microphone is open
        self._guardar_posicao()
        self._w.hide()
        if not self._program.settings()["tray_notice_shown"]:
            self._guardar(tray_notice_shown=True)
            self._icone.avisar("O Agents Dashboard continua aqui, perto do relógio.")

    def _hwnd(self) -> int:
        return self._w.native.Handle.ToInt64()

    def _guardar(self, **mudou) -> None:
        """Remembering things must never hold the X or the exit (full disk, file held by an antivirus)."""
        try:
            self._program.update_settings(**mudou)
        except OSError as e:
            print(f"[programa] não guardou {', '.join(mudou)}: {e}")

    def _guardar_posicao(self) -> None:
        try:
            h, r = wintypes.HWND(self._hwnd()), wintypes.RECT()
        except AttributeError:
            return  # asked to leave while the window was still being made
        if user32.IsWindowVisible(h) and not user32.IsIconic(h) and not user32.IsZoomed(h) and user32.GetWindowRect(h, ctypes.byref(r)):
            self._guardar(window=[r.left, r.top, r.right - r.left, r.bottom - r.top])

    # ── from the icon and from the server ──
    def mostrar(self, rota: str = "") -> None:
        self._w.show()
        h = wintypes.HWND(self._hwnd())
        if user32.IsIconic(h):
            user32.ShowWindow(h, 9)  # SW_RESTORE
        user32.SetForegroundWindow(h)
        if rota:
            self._js(f"location.hash = {json.dumps(rota)}")

    def _js(self, codigo: str, segundos: float = 3):
        """Runs in the page; None if it does not answer (still loading, or it broke)."""
        if not self._pronta:
            return None
        volta = []
        t = threading.Thread(target=lambda: volta.append(self._w.evaluate_js(codigo)), daemon=True)
        t.start()
        t.join(segundos)
        return volta[0] if volta else None

    def sair(self) -> None:
        def na_tela(nomes):
            self.mostrar()
            return self._js(f"!!window.askQuit && (window.askQuit({json.dumps(nomes)}), true)") is True

        nomes = [a["name"] for a in self._am.list_agents() if a["pid"]]
        pedir_saida(nomes, na_tela, perguntar_saida, lambda: self._program.request_quit("stop"), self.encerrar)

    def encerrar(self) -> None:
        if not self._saindo:
            self._guardar_posicao()
            self._saindo = True
            self._w.destroy()


# ─── Server ───────────────────────────────────────────────────────────────────

class Servidor:
    def __init__(self, port: int):
        import uvicorn

        import main
        main.ALLOWED_ORIGINS.update(f"http://{h}:{port}" for h in ("localhost", "127.0.0.1"))
        main.chat_service.url = f"http://127.0.0.1:{port}"
        self._srv = uvicorn.Server(uvicorn.Config(main.app, host=main.HOST, port=port, log_level="warning",
                                                  timeout_graceful_shutdown=5))
        self._t = threading.Thread(target=self._srv.run, daemon=True)
        self._t.start()
        esperar(lambda: self._srv.started or not self._t.is_alive(), 60)
        if not self._srv.started:
            raise RuntimeError("o servidor não subiu")

    def parar(self) -> None:
        self._srv.should_exit = True
        self._t.join(20)


# ─── Commands ─────────────────────────────────────────────────────────────────

def sair(port: int) -> int:
    if Trava.existe(port):
        esperar(lambda: porta.dono(port).tipo == "programa" or not Trava.existe(port), ESPERA)
    quem = porta.dono(port)
    if quem.tipo != "programa":
        if Trava.existe(port):
            return 1
        import program
        program.request_quit("bundled")  # agents left running when the program was closed
        return 0
    pedir(port, "/api/app/quit", {"agents": "bundled"})
    return 0 if esperar(lambda: not porta.psutil.pid_exists(quem.pid), 30) else 1


def apagar_dados(port: int) -> int:
    casa = Path.home().resolve()
    alvo = paths.DATA.resolve()
    if not paths.PROGRAM or alvo in (casa, RAIZ) or alvo in casa.parents or alvo in RAIZ.parents:
        avisar("Só o programa instalado apaga os próprios dados.")
        return 1
    if Trava.existe(port):
        avisar("Feche o Agents Dashboard antes de apagar os dados.")
        return 1

    try:
        import email_setup
        email_setup.forget_passwords()
    except Exception as e:  # noqa: BLE001 - a problem in the vault must not keep the data here
        print(f"[programa] senhas: {type(e).__name__}")

    def apagou():
        shutil.rmtree(alvo, ignore_errors=True)
        return not alvo.exists()
    return 0 if esperar(apagou, 10) else 1  # the window's own files take a moment to be released


def _versao_webview2(raiz: str, caminho: str) -> str:
    import winreg
    chave = winreg.HKEY_LOCAL_MACHINE if raiz == "HKLM" else winreg.HKEY_CURRENT_USER
    with winreg.OpenKey(chave, caminho, 0, winreg.KEY_READ | winreg.KEY_WOW64_32KEY) as k:
        return winreg.QueryValueEx(k, "pv")[0]


def tem_webview2() -> bool:
    """The part of Windows that shows the page. The installer adds it, but that needs the internet."""
    for raiz, pasta in (("HKLM", "SOFTWARE"), ("HKCU", "Software")):
        try:
            if _versao_webview2(raiz, pasta + r"\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}") not in ("", "0.0.0.0"):
                return True
        except OSError:
            continue
    avisar("Falta no Windows o WebView2, da Microsoft, que mostra a janela do programa.\n\n"
           "Com a internet ligada, instale o Agents Dashboard de novo: o instalador cuida disso.")
    return False


def abrir(o: argparse.Namespace) -> int:
    if not paths.PROGRAM:
        avisar("Este arquivo é do programa instalado. No modo navegador, use o start.bat.")
        return 1
    if o.sair:
        return sair(o.porta)
    if not o.sem_janela and not tem_webview2():
        return 1
    while not (trava := Trava(o.porta)).minha:
        trava.soltar()  # keeping it would hold the name after the first one leaves
        codigo = mostrar_aberto(o.porta, o.rota)
        if codigo is not None:
            return codigo
    codigo = preparar_porta(o.porta, dono=porta.dono, perguntar=perguntar, avisar=avisar,
                            encerrar=lambda pid: porta.psutil.Process(pid).kill(),
                            mostrar=lambda: mostrar_aberto(o.porta, o.rota))
    if codigo is not None:
        return codigo
    import program
    servidor = Servidor(o.porta)
    try:
        if o.sem_janela:
            fim = threading.Event()
            program.attach(show=lambda rota: print(f"[programa] mostrar {rota}"), quit=fim.set)
            print("[programa] pronto")
            fim.wait()
        else:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AgentsDashboard")
            janela = Janela(o.porta, o.relogio, o.rota)
            print("[programa] pronto")
            if not o.relogio:
                threading.Thread(target=avisar_tarefa, daemon=True).start()
            janela.rodar()
    finally:
        program.attach(None, None)
        program.on_voice(None)
        servidor.parar()
    return 0


def main(argv: Sequence[str]) -> int:
    global _sem_janela
    o = opcoes(argv)
    _sem_janela = o.sem_janela or o.sair or o.apagar_dados  # the installer does the talking for these two
    if o.apagar_dados:
        return apagar_dados(o.porta)  # no log: it would be inside the folder being deleted
    try:
        if paths.PROGRAM:
            preparar_log(LOG)
        return abrir(o)
    except Exception as e:  # noqa: BLE001 - last stop before the person sees nothing at all
        traceback.print_exc()
        avisar(f"O Agents Dashboard não conseguiu abrir ({type(e).__name__}: {e}).\n\nOs detalhes ficam em:\n{LOG}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
