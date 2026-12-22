"""Once a day, the installed program asks GitHub what the latest version is. Nothing is downloaded, and
the question carries nothing about the person. It can be turned off in Personalizar."""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from typing import Callable, Dict, Optional

import paths
import program
from version import VERSION

REPO = "Delwser/AgentsDashboard"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGES = f"https://github.com/{REPO}/"
DAY = 24 * 3600


def _parts(tag) -> Optional[tuple]:
    m = re.fullmatch(r"v?([0-9]{1,6})\.([0-9]{1,6})\.([0-9]{1,6})", tag) if isinstance(tag, str) else None
    return tuple(int(n) for n in m.groups()) if m else None


def newer(tag: str, current: str) -> bool:
    a, b = _parts(tag), _parts(current)
    return bool(a and b and a > b)


def _ask_github() -> Dict:
    with urllib.request.urlopen(urllib.request.Request(LATEST, headers={"User-Agent": "AgentsDashboard"}), timeout=10) as r:
        return json.loads(r.read(1_000_000))


def check(now: float, fetch: Callable[[], Dict] = _ask_github) -> None:
    s = program.settings()
    if not paths.PROGRAM or not s["check_updates"] or 0 <= now - s["last_update_check"] < DAY:
        return
    latest = None
    try:
        answer = fetch()
        if _parts(answer["tag_name"]) and str(answer["html_url"]).startswith(PAGES):
            latest = {"version": answer["tag_name"].lstrip("v"), "url": answer["html_url"]}
    except urllib.error.HTTPError:
        pass  # 404: no version published yet
    except OSError:
        return  # no internet: the next hour tries again
    except (ValueError, KeyError, TypeError):
        pass
    program.update_settings(last_update_check=int(now), latest=latest)


def available() -> Optional[Dict]:
    s = program.settings()
    latest = s["latest"]
    if (paths.PROGRAM and s["check_updates"] and latest and newer(latest.get("version"), VERSION)
            and str(latest.get("url")).startswith(PAGES)):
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
