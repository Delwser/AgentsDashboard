"""Talking to a site whose certificate only one of the lists of authorities knows."""
import datetime
import http.server
import socket
import ssl
import threading
import urllib.error

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

import net


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """(address, file with its certificate)"""
    folder = tmp_path_factory.mktemp("site")
    key, name = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(7)
            .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), False)
            .add_extension(x509.BasicConstraints(True, None), True).sign(key, hashes.SHA256()))
    pem = folder / "site.pem"
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(200)
            self.end_headers()
            self.wfile.write((self.headers["X-Teste"] or "").encode())

        def log_message(self, *a):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(pem)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"https://localhost:{server.server_port}/", pem
    server.shutdown()


def knows(pem=None):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    if pem:
        ctx.load_verify_locations(pem)
    return ctx


def test_second_list_of_authorities_is_tried(site, monkeypatch):
    url, pem = site
    monkeypatch.setattr(net, "_contexts", lambda: [knows(), knows(pem)])
    with net.urlopen(url, {"X-Teste": "oi"}, timeout=5) as r:
        assert r.read() == b"oi"


def test_certificate_nobody_knows_is_never_accepted(site, monkeypatch):
    monkeypatch.setattr(net, "_contexts", lambda: [knows(), knows()])
    with pytest.raises(urllib.error.URLError) as e:
        net.urlopen(site[0], timeout=5)
    assert net.reason(e.value) == "certificate"


def test_windows_is_asked_first_and_everyone_checks():
    first, *others = net._contexts()
    assert type(first).__module__.startswith("truststore") and others
    assert all(ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname for ctx in (first, *others))


def test_address_that_does_not_answer_does_not_hold_the_others(monkeypatch):
    """A computer with half-working IPv6: the common address goes first, and none holds the line for long."""
    tried = []

    class Sock:
        def __init__(self, family, *_a):
            self.family = family

        def settimeout(self, seconds):
            self.timeout = seconds

        def setsockopt(self, *_a):
            pass

        def connect(self, addr):
            tried.append((addr[0], self.timeout))
            if addr[0] == "1.1.1.1":
                raise TimeoutError

        def close(self):
            pass
    monkeypatch.setattr(net.socket, "getaddrinfo", lambda *a, **k: [
        (socket.AF_INET6, 1, 6, "", ("::1", 443, 0, 0)), (socket.AF_INET, 1, 6, "", ("1.1.1.1", 443)),
        (socket.AF_INET, 1, 6, "", ("2.2.2.2", 443))])
    monkeypatch.setattr(net.socket, "socket", Sock)
    assert net._connect(("x", 443), 30).timeout == 30
    assert tried == [("1.1.1.1", net.CONNECT_S), ("2.2.2.2", net.CONNECT_S)]


@pytest.mark.parametrize("error,why", [
    (urllib.error.HTTPError("u", 403, "", None, None), "blocked"), (urllib.error.HTTPError("u", 407, "", None, None), "blocked"),
    (urllib.error.HTTPError("u", 503, "", None, None), "server"), (urllib.error.HTTPError("u", 404, "", None, None), "server"),
    (urllib.error.URLError(socket.gaierror(11001, "x")), "dns"), (TimeoutError(), "timeout"),
    (urllib.error.URLError(ConnectionRefusedError()), "refused"), (ConnectionResetError(), "refused"), (OSError("x"), "other")])
def test_reason(error, why):
    assert net.reason(error) == why
