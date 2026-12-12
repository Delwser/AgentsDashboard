import json

import pytest

from emailcore.llm import Ollama, OllamaUnavailable
from emailcore.prompts import SCORE_SCHEMA

MAIL = {"conta": "P", "de_nome": "Banco", "de_email": "a@banco.com", "assunto": "Fatura",
        "data": None, "categoria": "principal", "trecho": "vence amanhã"}


class FakePost:
    def __init__(self, *contents):
        self.contents = list(contents)
        self.calls = []

    def __call__(self, url, payload):
        self.calls.append((url, payload))
        content = self.contents.pop(0)
        if isinstance(content, Exception):
            raise content
        return {"message": {"content": content}}


def test_score_valid():
    post = FakePost('{"nota": 87, "etiqueta": "financeiro"}')
    llm = Ollama("http://h:1", "m", post=post)
    assert llm.score(MAIL, "perfil") == {"nota": 87, "etiqueta": "financeiro"}
    assert post.calls[0][0] == "http://h:1/api/chat"


def test_score_request_has_explicit_num_ctx_and_schema():
    post = FakePost('{"nota": 1, "etiqueta": "outros"}')
    Ollama("http://h:1", "qwen2.5:3b", post=post).score(MAIL, "")
    payload = post.calls[0][1]
    assert payload["model"] == "qwen2.5:3b"
    assert payload["stream"] is False
    assert payload["format"] == SCORE_SCHEMA
    assert payload["options"]["num_ctx"] == 4096
    assert payload["options"]["temperature"] == 0


def test_score_retries_once_then_none():
    post = FakePost("isso nao e json", '{"nota": "alta"}')
    assert Ollama("http://h:1", "m", post=post).score(MAIL, "") is None
    assert len(post.calls) == 2


def test_score_retry_succeeds_second_time():
    post = FakePost("{quebrado", '{"nota": 40, "etiqueta": "pessoal"}')
    assert Ollama("http://h:1", "m", post=post).score(MAIL, "") == {"nota": 40, "etiqueta": "pessoal"}


@pytest.mark.parametrize("content", ['{"nota": 150, "etiqueta": "outros"}',
                                     '{"nota": -1, "etiqueta": "outros"}',
                                     '{"nota": 50, "etiqueta": "xyz"}',
                                     '{"nota": true, "etiqueta": "outros"}',
                                     '[1, 2]'])
def test_score_rejects_out_of_range_and_unknown_label(content):
    post = FakePost(content, content)
    assert Ollama("http://h:1", "m", post=post).score(MAIL, "") is None


def test_score_unavailable_propagates():
    post = FakePost(OllamaUnavailable("fora"))
    with pytest.raises(OllamaUnavailable):
        Ollama("http://h:1", "m", post=post).score(MAIL, "")


def test_summarize_yields_stream_chunks():
    calls = []

    def stream(url, payload):
        calls.append((url, payload))
        yield {"response": "Olá "}
        yield {"response": "mundo"}
        yield {"response": "", "done": True}

    chunks = list(Ollama("http://h:1", "m", stream=stream).summarize("prompt"))
    assert "".join(chunks) == "Olá mundo"
    url, payload = calls[0]
    assert url == "http://h:1/api/generate"
    assert payload["stream"] is True and payload["prompt"] == "prompt"
    assert payload["options"] == {"temperature": 0.3, "num_ctx": 16384, "num_predict": 600}


def test_wait_gives_up_after_timeout():
    sleeps = []
    llm = Ollama("http://h:1", "m")
    llm.available = lambda: False
    assert llm.wait(10, sleep=sleeps.append) is False
    assert sum(sleeps) >= 10 and all(s == 5 for s in sleeps)


def test_wait_returns_true_when_up():
    llm = Ollama("http://h:1", "m")
    answers = iter([False, True])
    llm.available = lambda: next(answers)
    assert llm.wait(60, sleep=lambda s: None) is True


def test_timeout_allows_cold_model_load():
    # loading qwen2.5:3b cold took ~85 s on this PC; boot can be slower
    from emailcore import llm
    assert llm.TIMEOUT_S >= 300


def test_available_false_when_connection_refused():
    # nothing listens on port 9 locally
    assert Ollama("http://127.0.0.1:9", "m").available() is False
