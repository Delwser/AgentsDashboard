"""The natural voices (Supertonic 3): which ones, where they live and the "Baixar vozes naturais" button.

They are optional, so the installer does not carry their 400 MB. After the download nothing else uses
the internet. Speaking with them is voice_synth.py, in the voice process.
"""
from __future__ import annotations

from typing import NamedTuple, Optional

import downloads
import paths


class Voice(NamedTuple):
    name: str      # shown in the list and saved in voice.json
    style: str     # its file in the model
    windows: str   # who speaks if it fails


VOICES = (Voice("Natural masculina", "M5", "Daniel"), Voice("Natural feminina", "F5", "Maria"))

# The authors closed the project: this exact version, checked file by file.
REVISION = "3cadd1ee6394adea1bd021217a0e650ede09a323"
_SOURCE = f"https://huggingface.co/Supertone/supertonic-3/resolve/{REVISION}/"
_FILES = [
    ("onnx/tts.json", 8253, "42078d3aef1cd43ab43021f3c54f47d2d75ceb4e75f627f118890128b06a0d09"),
    ("onnx/unicode_indexer.json", 277676, "9bf7346e43883a81f8645c81224f786d43c5b57f3641f6e7671a7d6c493cb24f"),
    ("voice_styles/M5.json", 291469, "dd22b92740314321f8ae11c5e87f8dd60d060f15dd3a632b5adf77f471f77af2"),
    ("voice_styles/F5.json", 291479, "45966e73316415626cf41a7d1c6f3b4c70dbc1ba2bee5c1978ef0ce33244fc8d"),
    ("onnx/duration_predictor.onnx", 3700147, "c3eb91414d5ff8a7a239b7fe9e34e7e2bf8a8140d8375ffb14718b1c639325db"),
    ("onnx/text_encoder.onnx", 36416150, "c7befd5ea8c3119769e8a6c1486c4edc6a3bc8365c67621c881bbb774b9902ff"),
    ("onnx/vocoder.onnx", 101424195, "085de76dd8e8d5836d6ca66826601f615939218f90e519f70ee8a36ed2a4c4ba"),
    ("onnx/vector_estimator.onnx", 256534781, "883ac868ea0275ef0e991524dc64f16b3c0376efd7c320af6b53f5b780d7c61c"),
]
# An update replaces the program's own models/ folder, so there it goes with the person's data.
PACK = downloads.Pack((paths.DATA if paths.PROGRAM else paths.MODELS) / "voz-natural", "huggingface.co", _SOURCE, _FILES)
ready, state, install = PACK.ready, PACK.state, PACK.install


def find(name: str) -> Optional[Voice]:
    return next((v for v in VOICES if v.name == name), None)
