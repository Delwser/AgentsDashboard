"""Speaks with the Supertonic 3 model. Runs in the voice process.

Adapted from the sample code of github.com/supertone-inc/supertonic, MIT License, Copyright (c) 2025
Supertone Inc. (text in installer/licencas/supertonic.txt).
"""
from __future__ import annotations

import io
import json
import re
import wave
from pathlib import Path
from unicodedata import normalize

import numpy as np

STEPS = 8        # quality; each one costs about 0.06 s
SPEED = 1.05
THREADS = 4
SEED = 7         # the same sentence always sounds the same
PARTS = ("duration_predictor", "text_encoder", "vector_estimator", "vocoder")


def _session(path: Path):
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.intra_op_num_threads = THREADS
    return ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


class Synth:
    def __init__(self, folder: Path):
        self._folder, self._styles = folder, {}
        cfg = self._json("onnx/tts.json")
        self._index = self._json("onnx/unicode_indexer.json")
        self._rate = cfg["ae"]["sample_rate"]
        self._chunk = cfg["ae"]["base_chunk_size"] * cfg["ttl"]["chunk_compress_factor"]
        self._dim = cfg["ttl"]["latent_dim"] * cfg["ttl"]["chunk_compress_factor"]
        self._duration, self._encoder, self._estimator, self._vocoder = (
            _session(folder / "onnx" / f"{p}.onnx") for p in PARTS)

    def _json(self, name: str):
        return json.loads((self._folder / name).read_text("utf-8"))

    def _style(self, name: str) -> dict:
        if name not in self._styles:
            raw = self._json(f"voice_styles/{name}.json")
            self._styles[name] = {k: np.array(raw[k]["data"], np.float32).reshape(raw[k]["dims"])
                                  for k in ("style_ttl", "style_dp")}
        return self._styles[name]

    def _ids(self, text: str) -> np.ndarray:
        # "<" and ">" would be read as commands to the model (<laugh>, <pt>)
        text = re.sub(r"[_/\\|#<>\[\]]", " ", normalize("NFKD", text.replace("@", " arroba ")))
        text = "".join(ch for ch in text if ord(ch) < len(self._index) and self._index[ord(ch)] >= 0)
        text = re.sub(r"\s+", " ", text).strip()
        if not re.search(r"[.!?;:,]$", text):
            text += "."
        return np.array([[self._index[ord(ch)] for ch in f"<pt>{text}</pt>"]], np.int64)

    def wav(self, text: str, style: str) -> bytes:
        ids, voice = self._ids(text), self._style(style)
        mask = np.ones((1, 1, ids.shape[1]), np.float32)
        seconds = self._duration.run(None, {"text_ids": ids, "style_dp": voice["style_dp"], "text_mask": mask})[0] / SPEED
        emb = self._encoder.run(None, {"text_ids": ids, "style_ttl": voice["style_ttl"], "text_mask": mask})[0]
        samples = int(seconds[0] * self._rate)
        size = (samples + self._chunk - 1) // self._chunk
        latent = np.random.RandomState(SEED).randn(1, self._dim, size).astype(np.float32)
        latent_mask = np.ones((1, 1, size), np.float32)
        for step in range(STEPS):
            latent = self._estimator.run(None, {
                "noisy_latent": latent, "text_emb": emb, "style_ttl": voice["style_ttl"], "text_mask": mask,
                "latent_mask": latent_mask, "current_step": np.array([step], np.float32),
                "total_step": np.array([STEPS], np.float32)})[0]
        sound = self._vocoder.run(None, {"latent": latent})[0].ravel()[:samples]
        if not np.isfinite(sound).all():
            raise ValueError("áudio inválido")
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(self._rate)
            w.writeframes((np.clip(sound, -1, 1) * 32767).astype(np.int16).tobytes())
        return out.getvalue()
