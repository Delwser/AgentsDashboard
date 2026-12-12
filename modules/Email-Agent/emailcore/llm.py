"""Cliente mínimo do Ollama local (só urllib). Nenhum dado vai para fora da máquina."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Iterator

from .prompts import ETIQUETAS, SCORE_SCHEMA, score_messages

TIMEOUT_S = 300  # the first call loads the model cold (~85 s measured here; slower right after boot)


class OllamaUnavailable(Exception):
    pass


def _open(url: str, payload: dict | None, timeout: float):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except (urllib.error.URLError, OSError) as e:
        raise OllamaUnavailable(str(e)) from None


def _post_json(url: str, payload: dict) -> dict:
    with _open(url, payload, TIMEOUT_S) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _post_stream(url: str, payload: dict) -> Iterator[dict]:
    with _open(url, payload, TIMEOUT_S) as resp:
        for line in resp:
            line = line.strip()
            if line:
                yield json.loads(line.decode("utf-8"))


def _valid_score(content: str) -> dict | None:
    try:
        data = json.loads(content)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    nota, etiqueta = data.get("nota"), data.get("etiqueta")
    if isinstance(nota, bool) or not isinstance(nota, int) or not 0 <= nota <= 100:
        return None
    if etiqueta not in ETIQUETAS:
        return None
    return {"nota": nota, "etiqueta": etiqueta}


class Ollama:
    def __init__(self, url: str, model: str, post=_post_json, stream=_post_stream):
        self.url = url.rstrip("/")
        self.model = model
        self._post = post
        self._stream = stream

    def available(self) -> bool:
        try:
            with _open(self.url + "/api/version", None, 3):
                return True
        except OllamaUnavailable:
            return False

    def wait(self, timeout_s: float, sleep=time.sleep) -> bool:
        waited = 0.0
        while True:
            if self.available():
                return True
            if waited >= timeout_s:
                return False
            sleep(5)
            waited += 5

    def score(self, mail: dict, profile: str) -> dict | None:
        payload = {"model": self.model, "messages": score_messages(mail, profile), "stream": False,
                   "format": SCORE_SCHEMA, "options": {"temperature": 0, "num_ctx": 4096}}
        for _attempt in range(2):
            reply = self._post(self.url + "/api/chat", payload)
            result = _valid_score((reply.get("message") or {}).get("content"))
            if result is not None:
                return result
        return None

    def summarize(self, prompt: str) -> Iterator[str]:
        payload = {"model": self.model, "prompt": prompt, "stream": True,
                   "options": {"temperature": 0.3, "num_ctx": 16384, "num_predict": 600}}
        for chunk in self._stream(self.url + "/api/generate", payload):
            text = chunk.get("response")
            if text:
                yield text
