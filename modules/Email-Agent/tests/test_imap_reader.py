import imaplib

import pytest

from emailcore.imap_reader import (CATEGORIAS, LoginError, fetch_latest, html_to_text,
                                   parse_message)


def _raw(headers: str, body: str = "corpo") -> bytes:
    return (headers.strip().replace("\n", "\r\n") + "\r\n\r\n" + body).encode("utf-8")


PLAIN = _raw("""
From: =?UTF-8?B?Sm/Do28=?= <joao@x.com>
To: me@gmail.com
Subject: =?UTF-8?B?UmV1bmnDo28gYW1hbmjDow==?=
Date: Sat, 06 Dec 2026 18:20:00 -0300
Message-ID: <abc@mail>
Content-Type: text/plain; charset=utf-8
""", "Oi, tudo bem? Vamos marcar.")

HTML_ONLY = _raw("""
From: Loja <loja@shop.com>
Subject: Oferta
Content-Type: text/html; charset=utf-8
""", "<html><head><style>p{color:red}</style><script>alert('x')</script></head>"
     "<body><p>Compre <b>agora</b>&nbsp;mesmo</p></body></html>")

MULTIPART = _raw("""
From: Ana <ana@x.com>
Subject: Relatorio
Date: Fri, 05 Dec 2026 10:00:00 +0000
Message-ID: <multi@mail>
MIME-Version: 1.0
Content-Type: multipart/alternative; boundary="BOUND"
""", "--BOUND\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nTexto simples aqui\r\n"
     "--BOUND\r\nContent-Type: text/html; charset=utf-8\r\n\r\n<p>Texto html</p>\r\n--BOUND--\r\n")


def test_parse_encoded_subject_and_sender():
    m = parse_message(PLAIN)
    assert m["assunto"] == "Reunião amanhã"
    assert m["de_nome"] == "João"
    assert m["de_email"] == "joao@x.com"
    assert m["message_id"] == "<abc@mail>"
    assert m["data"] == "2026-12-06T18:20:00-03:00"
    assert m["trecho"].startswith("Oi, tudo bem?")


def test_parse_html_only_uses_text_without_tags_or_scripts():
    m = parse_message(HTML_ONLY)
    assert "<" not in m["trecho"]
    assert "alert" not in m["trecho"] and "color" not in m["trecho"]
    assert m["trecho"] == "Compre agora mesmo"


def test_parse_multipart_prefers_plain():
    assert parse_message(MULTIPART)["trecho"] == "Texto simples aqui"


def test_parse_missing_date_and_message_id():
    m = parse_message(HTML_ONLY)
    assert m["data"] is None and m["message_id"] is None


def test_parse_bad_charset_does_not_raise():
    raw = _raw("""
From: a@x.com
Subject: x
Content-Type: text/plain; charset="x-invalido"
""", "texto")
    assert isinstance(parse_message(raw)["trecho"], str)


def test_parse_bad_date_does_not_raise():
    raw = _raw("From: a@x.com\nSubject: x\nDate: ontem de tarde", "t")
    assert parse_message(raw)["data"] is None


def test_parse_truncated_multipart_does_not_raise():
    m = parse_message(MULTIPART[:260])
    assert isinstance(m, dict) and isinstance(m["trecho"], str)


def test_parse_garbage_does_not_raise():
    m = parse_message(b"\x00\xff\xfe nada disso e email")
    assert set(m) >= {"message_id", "de_nome", "de_email", "assunto", "data", "trecho"}


def test_trecho_respects_max_chars():
    raw = _raw("From: a@x.com\nSubject: x\nContent-Type: text/plain", "palavra " * 500)
    assert len(parse_message(raw, max_chars=50)["trecho"]) <= 50


def test_html_to_text_collapses_whitespace():
    assert html_to_text("<div>a\n\n   b</div><br>c") == "a b c"


class FakeIMAP:
    """Records every command; answers SEARCH/FETCH from a dict of uid -> raw message."""

    def __init__(self, messages, categories=None, fail_login=False, uid_after_literal=False, seen=(),
                 no_flags=False):
        self.messages = messages
        self.seen = set(seen)
        self.no_flags = no_flags
        self.categories = categories or {}
        self.fail_login = fail_login
        self.uid_after_literal = uid_after_literal
        self.calls = []
        self.connect_kwargs = None
        self.logged_out = False

    def __call__(self, host, port, **kwargs):
        self.calls.append(("connect", host, port))
        self.connect_kwargs = kwargs
        return self

    def login(self, user, password):
        self.calls.append(("login", user))
        if self.fail_login:
            raise imaplib.IMAP4.error("[AUTHENTICATIONFAILED] Invalid credentials")
        return "OK", [b"ok"]

    def select(self, mailbox="INBOX", readonly=False):
        self.calls.append(("select", mailbox, readonly))
        return "OK", [str(len(self.messages)).encode()]

    def uid(self, command, *args):
        self.calls.append(("uid", command.upper()) + args)
        command = command.upper()
        if command == "SEARCH":
            if "X-GM-RAW" in args:
                query = args[-1].strip('"')
                uids = [u for u, q in self.categories.items() if q == query]
            else:
                uids = sorted(self.messages, key=int)
            return "OK", [" ".join(uids).encode()]
        if command == "FETCH":
            uidset, spec = args
            data = []
            for u in uidset.split(","):
                flags = "" if self.no_flags else (" FLAGS (\\Seen)" if u in self.seen else " FLAGS ()")
                if self.uid_after_literal:
                    data.append((f"{u} (BODY[]<0> {{{len(self.messages[u])}}}".encode(), self.messages[u]))
                    data.append(f" UID {u}{flags})".encode())
                else:
                    data.append((f"{u} (UID {u}{flags} BODY[]<0> {{{len(self.messages[u])}}}".encode(),
                                 self.messages[u]))
                    data.append(b")")
            return "OK", data
        raise AssertionError(f"unexpected command {command}")

    def logout(self):
        self.logged_out = True
        return "BYE", [b""]

    def __getattr__(self, name):  # any other IMAP command is a violation
        raise AssertionError(f"unexpected IMAP call: {name}")


def _box(n):
    return {str(u): _raw(f"From: a{u}@x.com\nSubject: m{u}\nMessage-ID: <{u}@m>", "t") for u in range(1, n + 1)}


def test_fetch_latest_is_read_only():
    fake = FakeIMAP(_box(3))
    fetch_latest("me@gmail.com", "pw", imap_factory=fake)
    assert ("connect", "imap.gmail.com", 993) in fake.calls
    assert ("select", "INBOX", True) in fake.calls
    commands = [c[1] for c in fake.calls if c[0] == "uid"]
    assert set(commands) <= {"SEARCH", "FETCH"}
    fetches = [c for c in fake.calls if c[0] == "uid" and c[1] == "FETCH"]
    assert fetches and all("BODY.PEEK" in c[3] for c in fetches)
    assert fake.logged_out


def test_fetch_latest_takes_last_n_uids():
    fake = FakeIMAP(_box(150))
    items = fetch_latest("me@gmail.com", "pw", n=100, imap_factory=fake)
    assert sorted(int(i["uid"]) for i in items) == list(range(51, 151))
    assert {i["assunto"] for i in items} >= {"m51", "m150"}


def test_fetch_latest_sets_category_from_x_gm_raw():
    fake = FakeIMAP(_box(3), categories={"1": CATEGORIAS["promocoes"], "2": CATEGORIAS["principal"]})
    items = {i["uid"]: i for i in fetch_latest("me@gmail.com", "pw", imap_factory=fake)}
    assert items["1"]["categoria"] == "promocoes"
    assert items["2"]["categoria"] == "principal"
    assert items["3"]["categoria"] is None


def _assert_verifying_tls_and_timeout(kwargs):
    import ssl
    ctx = kwargs["ssl_context"]
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname is True
    assert kwargs["timeout"] == 30


def test_fetch_latest_verifies_certificate_and_sets_timeout():
    fake = FakeIMAP(_box(1))
    fetch_latest("me@gmail.com", "pw", imap_factory=fake)
    _assert_verifying_tls_and_timeout(fake.connect_kwargs)


def test_fetch_latest_reads_uid_placed_after_literal():
    fake = FakeIMAP(_box(3), uid_after_literal=True)
    items = fetch_latest("me@gmail.com", "pw", imap_factory=fake)
    assert sorted(i["uid"] for i in items) == ["1", "2", "3"]


def test_fetch_latest_empty_inbox():
    assert fetch_latest("me@gmail.com", "pw", imap_factory=FakeIMAP({})) == []


def test_fetch_latest_login_failure_raises_loginerror_and_logs_out():
    fake = FakeIMAP(_box(1), fail_login=True)
    with pytest.raises(LoginError) as e:
        fetch_latest("me@gmail.com", "segredo", imap_factory=fake)
    assert str(e.value) == "Falha de login — confira a senha de app"
    assert "segredo" not in str(e.value)
    assert fake.logged_out


def test_fetch_marks_read_mail_from_seen_flag():
    items = fetch_latest("me@gmail.com", "pw", imap_factory=FakeIMAP(_box(3), seen={"2"}))
    assert [(i["uid"], i["lido"]) for i in items] == [("1", False), ("2", True), ("3", False)]


def test_read_flag_found_after_the_literal():
    fake = FakeIMAP(_box(2), seen={"1"}, uid_after_literal=True)
    items = fetch_latest("me@gmail.com", "pw", imap_factory=fake)
    assert [(i["uid"], i["lido"]) for i in items] == [("1", True), ("2", False)]


def test_fetch_asks_flags_but_still_only_peeks():
    fake = FakeIMAP(_box(1))
    fetch_latest("me@gmail.com", "pw", imap_factory=fake)
    spec = [c for c in fake.calls if c[0] == "uid" and c[1] == "FETCH"][0][3]
    assert "FLAGS" in spec and "BODY.PEEK" in spec and "BODY[" not in spec.replace("BODY.PEEK[", "")


def test_missing_flags_means_not_read():
    items = fetch_latest("me@gmail.com", "pw", imap_factory=FakeIMAP(_box(1), no_flags=True))
    assert items[0]["lido"] is False
