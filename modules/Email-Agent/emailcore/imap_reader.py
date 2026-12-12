"""Leitura IMAP **somente leitura** da Caixa de entrada do Gmail.

Regras que nunca mudam: a pasta é aberta com readonly=True, o corpo só é lido com
BODY.PEEK (não marca como lido) e nenhum comando que altera a caixa é enviado.
FLAGS só é consultado, para saber se o e-mail já foi lido no Gmail (flag \\Seen).
"""
from __future__ import annotations

import email
import email.policy
import imaplib
import re
import ssl
from email.utils import parseaddr, parsedate_to_datetime
from html.parser import HTMLParser

HOST = "imap.gmail.com"
PORT = 993
PEEK_BYTES = 65536
BATCH = 25

CATEGORIAS = {
    "principal": "category:primary",
    "promocoes": "category:promotions",
    "social": "category:social",
    "atualizacoes": "category:updates",
    "foruns": "category:forums",
}


TIMEOUT_S = 30


class LoginError(Exception):
    pass


def connect(imap_factory=imaplib.IMAP4_SSL):
    """Open the IMAP connection with certificate checking and a socket timeout.

    imaplib's default TLS context does NOT verify the server certificate, which would let
    anyone on the network pose as Gmail and capture the app password.
    """
    return imap_factory(HOST, PORT, ssl_context=ssl.create_default_context(), timeout=TIMEOUT_S)


class _TextExtractor(HTMLParser):
    _SKIP = {"script", "style", "head", "title"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP:
            self._skip += 1
        elif tag in ("br", "p", "div", "li", "tr"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in self._SKIP and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def _collapse(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # malformed HTML: keep what was parsed
        pass
    return _collapse("".join(parser.parts))


def _part_text(part) -> str:
    try:
        return part.get_content()
    except Exception:
        payload = part.get_payload(decode=True) or b""
        if isinstance(payload, str):
            return payload
        return payload.decode("utf-8", errors="replace")


def _body_text(msg) -> str:
    plain = html = None
    parts = msg.walk() if msg.is_multipart() else [msg]
    for part in parts:
        if part.is_multipart():
            continue
        if part.get_content_disposition() == "attachment":
            continue
        ctype = part.get_content_type()
        if ctype == "text/plain" and plain is None:
            plain = _part_text(part)
        elif ctype == "text/html" and html is None:
            html = _part_text(part)
    if plain and plain.strip():
        return _collapse(plain)
    if html:
        return html_to_text(html)
    return ""


def _header(msg, name: str) -> str:
    try:
        value = msg.get(name)
        return str(value) if value is not None else ""
    except Exception:
        raw = msg.get_all(name, failobj=[""])
        return str(raw[0]) if raw else ""


def _date_iso(value: str) -> str | None:
    if not value:
        return None
    try:
        return parsedate_to_datetime(value).isoformat()
    except (TypeError, ValueError, IndexError):
        return None


def parse_message(raw: bytes, max_chars: int = 2000) -> dict:
    result = {"message_id": None, "de_nome": "", "de_email": "", "assunto": "", "data": None, "trecho": ""}
    try:
        msg = email.message_from_bytes(raw, policy=email.policy.default)
    except Exception:
        return result
    name, addr = parseaddr(_header(msg, "From"))
    result["de_nome"] = name.strip()
    result["de_email"] = addr.strip().lower()
    result["assunto"] = _collapse(_header(msg, "Subject"))
    result["message_id"] = _header(msg, "Message-ID").strip() or None
    result["data"] = _date_iso(_header(msg, "Date"))
    try:
        result["trecho"] = _body_text(msg)[:max_chars]
    except Exception:
        result["trecho"] = ""
    return result


def _uids(data) -> list[str]:
    if not data or not data[0]:
        return []
    return data[0].decode().split()


def _fetch_raw(conn, uids: list[str]) -> dict[str, tuple[bytes, bool]]:
    """uid -> (start of the raw message, already read in Gmail)."""
    out: dict[str, tuple[bytes, bool]] = {}
    for i in range(0, len(uids), BATCH):
        chunk = uids[i:i + BATCH]
        typ, data = conn.uid("FETCH", ",".join(chunk), f"(FLAGS BODY.PEEK[]<0.{PEEK_BYTES}>)")
        if typ != "OK":
            continue
        # UID and FLAGS may come before the literal (in the tuple's header) or after it (in
        # the next plain bytes element), depending on the server.
        for i, item in enumerate(data):
            if not isinstance(item, tuple):
                continue
            meta = item[0]
            if i + 1 < len(data) and isinstance(data[i + 1], bytes):
                meta += b" " + data[i + 1]
            m = re.search(rb"UID (\d+)", meta)
            if m:
                flags = re.search(rb"FLAGS \(([^)]*)\)", meta)
                seen = bool(flags) and rb"\seen" in flags.group(1).lower()
                out[m.group(1).decode()] = (item[1], seen)
    return out


def fetch_latest(email_addr: str, password: str, n: int = 100, imap_factory=imaplib.IMAP4_SSL) -> list[dict]:
    conn = connect(imap_factory)
    try:
        try:
            conn.login(email_addr, password)
        except imaplib.IMAP4.error:
            raise LoginError("Falha de login — confira a senha de app") from None
        conn.select("INBOX", readonly=True)
        typ, data = conn.uid("SEARCH", None, "ALL")
        uids = sorted(_uids(data), key=int)[-n:] if typ == "OK" else []
        if not uids:
            return []
        wanted = set(uids)
        category: dict[str, str] = {}
        for name, query in CATEGORIAS.items():
            typ, data = conn.uid("SEARCH", None, "X-GM-RAW", f'"{query}"')
            if typ == "OK":
                for u in _uids(data):
                    if u in wanted:
                        category.setdefault(u, name)
        raw = _fetch_raw(conn, uids)
        items = []
        for u in uids:
            if u not in raw:
                continue
            body, seen = raw[u]
            item = parse_message(body)
            item["uid"] = u
            item["lido"] = seen
            item["categoria"] = category.get(u)
            items.append(item)
        return items
    finally:
        try:
            conn.logout()
        except Exception:
            pass
