"""Asking things of other sites in a way that works on other people's computers.

Python only knows the authorities already kept in Windows, and a new Windows has few: it fetches each one
the first time a program that uses its own check needs it (the browser does). So the check is left to
Windows, and the list that comes with the program (certifi) is the second chance. Nobody skips the check.
"""
from __future__ import annotations

import http.client
import socket
import ssl
import urllib.error
import urllib.request
from typing import Dict, List, Optional

CONNECT_S = 10  # for each address of the site
AGENT = "AgentsDashboard"


def _contexts() -> List[ssl.SSLContext]:
    out = []
    try:
        import truststore
        out.append(truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT))
    except ImportError:
        pass  # browser mode installed before this existed
    try:
        import certifi
        out.append(ssl.create_default_context(cafile=certifi.where()))
    except (ImportError, OSError):
        pass
    return out or [ssl.create_default_context()]


def _connect(address, timeout=None, _source=None, **_kw):
    """Like socket.create_connection, but IPv4 first and without waiting long for each address."""
    found = socket.getaddrinfo(*address, 0, socket.SOCK_STREAM)
    error: OSError = OSError("sem endereço")
    for family, kind, proto, _name, addr in sorted(found, key=lambda f: f[0] != socket.AF_INET):
        s = socket.socket(family, kind, proto)
        try:
            s.settimeout(CONNECT_S)
            s.connect(addr)
            s.settimeout(timeout)
            return s
        except OSError as e:
            error = e
            s.close()
    raise error


class _Connection(http.client.HTTPSConnection):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._create_connection = _connect


class _Handler(urllib.request.HTTPSHandler):
    def __init__(self, context: ssl.SSLContext):
        super().__init__(context=context)
        self._ctx = context

    def https_open(self, req):
        return self.do_open(_Connection, req, context=self._ctx)


def urlopen(url: str, headers: Optional[Dict[str, str]] = None, timeout: float = 30):
    """The answer, to be used with `with`. Raises what urllib raises; reason() says what it means."""
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, **(headers or {})})
    contexts = _contexts()
    for i, context in enumerate(contexts):
        try:
            return urllib.request.build_opener(_Handler(context)).open(req, timeout=timeout)
        except urllib.error.URLError as e:
            if reason(e) != "certificate" or i == len(contexts) - 1:
                raise


def reason(e: BaseException) -> str:
    """certificate | blocked | server | dns | timeout | refused | other"""
    if isinstance(e, urllib.error.HTTPError):
        return "blocked" if e.code in (401, 403, 407, 451) else "server"
    if isinstance(e, urllib.error.URLError) and isinstance(e.reason, BaseException):
        e = e.reason
    for kind, name in ((ssl.SSLCertVerificationError, "certificate"), (socket.gaierror, "dns"), (TimeoutError, "timeout"),
                       (ConnectionError, "refused")):
        if isinstance(e, kind):
            return name
    return "other"
