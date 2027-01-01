"""De onde vêm os números: B3 (preço do dia) e Yahoo (histórico, e preço quando a B3 não tem).

São consultas públicas, sem cadastro e sem garantia: tudo que chega é conferido antes de usar.
"""
from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from typing import NamedTuple, Optional

from .clock import BRT

B3 = "https://cotacao.b3.com.br/mds/api/v1/"
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/"
TIMEOUT = 15
CHART_DAYS = 31


class Offline(Exception):
    """A fonte não respondeu, ou respondeu algo que não dá para entender."""


class Quote(NamedTuple):
    nome: str
    preco: float
    percentual: float        # contra o fechamento anterior
    pregao: Optional[str]    # AAAA-MM-DD
    fonte: str


class History(NamedTuple):
    pontos: list             # [["AAAA-MM-DD", fechamento], ...]
    quote: Optional[Quote]
    proventos: list = []     # [["AAAA-MM-DD" (data ex), valor por cota], ...] de um ano


def _context() -> ssl.SSLContext:
    try:
        import truststore  # vem com o painel: usa a lista de certificados do Windows
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except ImportError:
        return ssl.create_default_context()


def get_json(url: str):
    """A resposta, ou None se a fonte diz que não conhece o endereço (404)."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=_context()) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise Offline(f"erro {e.code}") from None
    except (OSError, ValueError) as e:
        raise Offline(e.__class__.__name__) from None


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def b3(code: str, get=get_json) -> Optional[Quote]:
    """None: a B3 não tem cotação para o código (não existe, ou não teve negócio)."""
    data = get(f"{B3}instrumentQuotation/{code}")
    try:
        if data is None or data["BizSts"]["cd"] != "OK":
            return None
        security = data["Trad"][0]["scty"]
        q = security["SctyQtn"]
        price, change = q.get("curPrc"), q.get("prcFlcn")
        if not _number(price) or price <= 0 or not _number(change) or change <= -100:
            return None
        name = " ".join(str(security.get("desc") or code).split())
    except (KeyError, IndexError, TypeError, AttributeError):
        raise Offline("resposta da B3 em outro formato") from None
    return Quote(name, float(price), float(change), _b3_day(code, get), "B3")


def _b3_day(code: str, get) -> Optional[str]:
    """A cotação não diz de que dia é; o histórico do dia diz. Sem ele o preço ainda vale."""
    try:
        day = get(f"{B3}DailyFluctuationHistory/{code}")["TradgFlr"]["date"]
        return datetime.strptime(day, "%Y-%m-%d").date().isoformat()
    except (Offline, KeyError, TypeError, ValueError):
        return None


def yahoo(code: str, get=get_json) -> Optional[History]:
    data = get(f"{YAHOO}{code}.SA?range=1y&interval=1d&events=div")
    if data is None:
        return None
    try:
        result = data["chart"]["result"][0]
        meta = result["meta"]
        closes = result["indicators"]["quote"][0].get("close") or []
        points = [[datetime.fromtimestamp(t, BRT).date().isoformat(), round(float(c), 4)]
                  for t, c in zip(result.get("timestamp") or [], closes) if _number(c)]
        paid = (result.get("events") or {}).get("dividends") or {}
        paid = sorted([datetime.fromtimestamp(p["date"], BRT).date().isoformat(), float(p["amount"])]
                      for p in paid.values() if _number(p["amount"]) and p["amount"] > 0)
        price = meta.get("regularMarketPrice")
        name = " ".join(str(meta.get("longName") or meta.get("shortName") or code).split())
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, OSError, OverflowError):
        raise Offline("resposta do Yahoo em outro formato") from None
    quote = None
    if _number(price) and price > 0 and len(points) >= 2:
        quote = Quote(name, float(price), (price / points[-2][1] - 1) * 100, points[-1][0], "Yahoo")
    if points:
        first = (datetime.fromisoformat(points[-1][0]) - timedelta(days=CHART_DAYS)).date().isoformat()
        points = [p for p in points if p[0] >= first]
    return History(points, quote, paid)
