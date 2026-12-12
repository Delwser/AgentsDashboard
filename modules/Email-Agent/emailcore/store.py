"""Arquivos diários `dados/AAAA-MM-DD.json`: o único dado de e-mail guardado em disco."""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path

from .config import atomic_write_json

FORMAT_VERSION = 1
DATA_DIR = "dados"
_DAY_FILE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})\.json$")


def day_path(d: date, base: Path) -> Path:
    return Path(base) / DATA_DIR / f"{d.isoformat()}.json"


def new_day(d: date, now: datetime) -> dict:
    return {"versao": FORMAT_VERSION, "data": d.isoformat(), "inicio": now.isoformat(timespec="seconds"),
            "fim": None, "ia": False, "contas": [], "emails": [], "resumos": {}}


def _read(path: Path) -> dict | None:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _day_files(base: Path) -> list[tuple[date, Path]]:
    """Daily files, newest first. Anything not named AAAA-MM-DD.json is ignored."""
    folder = Path(base) / DATA_DIR
    found = []
    try:
        entries = list(folder.iterdir())
    except OSError:
        return []
    for p in entries:
        m = _DAY_FILE.match(p.name)
        if not m or not p.is_file():
            continue
        try:
            found.append((date(int(m[1]), int(m[2]), int(m[3])), p))
        except ValueError:
            continue
    return sorted(found, reverse=True)


def load_day(d: date, base: Path) -> dict | None:
    return _read(day_path(d, base))


def latest_day(base: Path) -> dict | None:
    for _d, p in _day_files(base):
        day = _read(p)
        if day is not None:
            return day
    return None


def save_day(day: dict, base: Path) -> None:
    atomic_write_json(day_path(date.fromisoformat(day["data"]), base), day)


def purge_old(today: date, keep_days: int, base: Path) -> list[Path]:
    removed = []
    for d, p in _day_files(base):
        if (today - d).days >= keep_days:
            try:
                p.unlink()
                removed.append(p)
            except OSError:
                pass
    return removed


def known_scores(base: Path) -> dict[str, dict]:
    scores: dict[str, dict] = {}
    for _d, p in _day_files(base):  # newest first: the first score seen wins
        day = _read(p) or {}
        for e in day.get("emails", []):
            mid = e.get("message_id")
            if mid and e.get("nota") is not None and mid not in scores:
                scores[mid] = {"nota": e["nota"], "etiqueta": e.get("etiqueta")}
    return scores


def mail_key(m: dict) -> str:
    """Stable identity of an e-mail across days: its Message-ID, else "Conta:uid"."""
    return m.get("message_id") or m.get("id") or ""


def reported_ids(base: Path) -> set[str]:
    """E-mails already covered by a saved AI summary, in any kept daily file."""
    seen: set[str] = set()
    for _d, p in _day_files(base):
        day = _read(p) or {}
        for summary in (day.get("resumos") or {}).values():
            if isinstance(summary, dict):
                seen.update(i for i in summary.get("ids") or [] if isinstance(i, str))
    return seen


def day_was_read(day: dict | None) -> bool:
    return bool(day) and any(c.get("status") == "ok" for c in day.get("contas", []))
