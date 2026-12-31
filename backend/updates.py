"""Asking GitHub what the latest version is: once a day in the installed program (it can be turned off in
Personalizar) and whenever someone clicks "Verificar agora". The question carries nothing about the person.
Downloading and installing it is update_install.py."""
from __future__ import annotations

import http.client
import json
import re
import time
import urllib.error
from typing import Callable, Dict, NamedTuple, Optional

import net
import paths
import program
from version import VERSION

REPO = "Delwser/AgentsDashboard"
DAY = 24 * 3600
WHY = {
    "certificate": "Este PC não reconheceu o certificado do GitHub. Confira a data e a hora do Windows. "
                   "Em PC de empresa, o antivírus ou a rede pode estar no caminho.",
    "blocked": "A rede ou o antivírus deste PC bloqueou o GitHub. Em PC de empresa, peça a liberação.",
    "server": "O GitHub não respondeu direito. Tente de novo daqui a pouco.",
    "dns": "Este PC não encontrou o GitHub. Confira a internet; se ela funciona, a rede pode bloquear o site.",
    "timeout": "O GitHub demorou demais para responder. Confira a internet e tente de novo.",
    "refused": "A conexão com o GitHub foi derrubada. Um antivírus ou firewall pode estar bloqueando.",
    "other": "Não deu para falar com o GitHub. Confira a internet e tente de novo.",
}
STRANGE = "O GitHub respondeu algo que o programa não entendeu. Tente de novo mais tarde."


class Source(NamedTuple):
    latest: str   # answers which release is the latest
    pages: str    # everything we link to or download starts with this
    name: str     # how the installer's file name starts


def source() -> Source:
    """GitHub, always. The proof install (/DTeste leaves the file PROVA in the program's folder) never takes
    the real installer, and may ask a server on this same PC instead: its address goes inside PROVA. Who can
    write there could already change the program itself, so this opens no door."""
    real = Source(f"https://api.github.com/repos/{REPO}/releases/latest", f"https://github.com/{REPO}/", "AgentsDashboard")
    proof = paths.ROOT / "PROVA"
    if not proof.is_file():
        return real
    here = proof.read_text("utf-8", errors="replace")
    if re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}/", here):
        return Source(here + "latest", here, "AgentsDashboardProva")
    return real._replace(name="AgentsDashboardProva")


def _parts(tag) -> Optional[tuple]:
    m = re.fullmatch(r"v?([0-9]{1,6})\.([0-9]{1,6})\.([0-9]{1,6})", tag) if isinstance(tag, str) else None
    return tuple(int(n) for n in m.groups()) if m else None


def newer(tag: str, current: str) -> bool:
    a, b = _parts(tag), _parts(current)
    return bool(a and b and a > b)


def _ask_github() -> Dict:
    with net.urlopen(source().latest, timeout=10) as r:
        return json.loads(r.read(1_000_000))


def _release(answer: Dict) -> Optional[Dict]:
    if _parts(answer["tag_name"]) and str(answer["html_url"]).startswith(source().pages):
        return {"version": answer["tag_name"].lstrip("v"), "url": answer["html_url"]}
    return None


def why(e: BaseException) -> str:
    """What to tell the person when a question to GitHub failed."""
    if isinstance(e, urllib.error.HTTPError):
        if e.code == 404:
            return "O GitHub ainda não tem nenhuma versão publicada."
        if e.code == 429 or (e.code == 403 and e.headers.get("X-RateLimit-Remaining") == "0"):
            return "O GitHub recebeu perguntas demais desta internet. Tente de novo daqui a uma hora."
    return WHY[net.reason(e)] if isinstance(e, OSError) else STRANGE


def check(now: float, fetch: Callable[[], Dict] = _ask_github) -> None:
    s = program.settings()
    if not paths.PROGRAM or not s["check_updates"] or 0 <= now - s["last_update_check"] < DAY:
        return
    latest = None
    try:
        latest = _release(fetch())
    except urllib.error.HTTPError:
        pass  # 404: no version published yet
    except OSError:
        return  # no internet: the next hour tries again
    except (ValueError, KeyError, TypeError, http.client.HTTPException):
        pass
    program.update_settings(last_update_check=int(now), latest=latest)


def check_now() -> Dict:
    """The "Verificar agora" button: {state: new | latest | error, version, url, error}."""
    def said(state, latest=None, error=None):
        return {"state": state, "version": latest and latest["version"], "url": latest and latest["url"], "error": error}
    try:
        latest = _release(_ask_github())
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as e:
        return said("error", error=why(e))
    if not latest:
        return said("error", error=STRANGE)
    if paths.PROGRAM:
        program.update_settings(last_update_check=int(time.time()), latest=latest)
    if newer(latest["version"], VERSION):
        return said("new", latest)
    return said("latest", {**latest, "version": VERSION})


def available() -> Optional[Dict]:
    s = program.settings()
    latest = s["latest"]
    if (paths.PROGRAM and s["check_updates"] and latest and newer(latest.get("version"), VERSION)
            and str(latest.get("url")).startswith(source().pages)):
        return {"version": latest["version"], "url": latest["url"]}
    return None


def check_forever(stopped: Callable[[float], bool]) -> None:
    """Runs in its own thread; `stopped(seconds)` waits and says whether the server is closing."""
    while not stopped(0 if program.settings()["last_update_check"] else 5):
        try:
            check(time.time())
        except Exception as e:  # noqa: BLE001 - never worth disturbing anyone for
            print(f"[versao] {type(e).__name__}")
        if stopped(3600):
            return
