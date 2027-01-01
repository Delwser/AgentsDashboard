"""Which speech model hears, and whether it runs on the processor or on the video card.

Nothing of this comes in the installer, which would be five times bigger: the light model is downloaded by who wants
the voice, the precise one and NVIDIA's files for the card by who chooses them, all in the page Voz. While one of
these last two is missing, the assistant goes on with what works.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import NamedTuple, Optional, Sequence

import computer
import downloads
import paths

MODELS, DEVICES = ("leve", "preciso"), ("cpu", "gpu")
_HOME = paths.DATA if paths.PROGRAM else paths.MODELS  # an update replaces the program's own models/

# Whisper small (OpenAI, MIT), in the format faster-whisper reads. Without it there is no voice.
# In the browser mode it is where instalar_voz.bat puts it; programa.iss moves here the one of the versions until 2.5.
LEVE = downloads.Pack(_HOME / ("voz-leve" if paths.PROGRAM else "voz-small"), "huggingface.co",
                      "https://huggingface.co/Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120/", [
    ("config.json", 2370, "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
    ("vocabulary.txt", 459861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
    ("tokenizer.json", 2203239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
    ("model.bin", 483546902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
])
# Whisper large-v3-turbo (OpenAI, MIT), in the format faster-whisper reads.
PRECISE = downloads.Pack(_HOME / "voz-precisa", "huggingface.co",
                         "https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo/resolve/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf/", [
    ("config.json", 2263, "b0253ea6c0d3bea6b1e19e91a02acfd3b53f4467362efcb5a3e6b16c9b3a9b7e"),
    ("preprocessor_config.json", 340, "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
    ("vocabulary.json", 1068114, "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1"),
    ("tokenizer.json", 2710337, "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd"),
    ("model.bin", 1617884929, "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"),
])
# NVIDIA's math library (cuBLAS 12), from its own package. The rest of what the card needs comes with its driver.
GPU = downloads.Pack(_HOME / "voz-placa", "files.pythonhosted.org",
                     "https://files.pythonhosted.org/packages/45/a1/a17fade6567c57452cfc8f967a40d1035bb9301db52f27808167fbb2be2f/",
                     [("nvidia_cublas_cu12-12.9.1.4-py3-none-win_amd64.whl", 553153899,
                       "1e5fee10662e6e52bd71dec533fbbd4971bb70a5f24f3bc3793e5c2e9dc640bf")],
                     [("nvidia/cublas/bin/cublas64_12.dll", 102518272), ("nvidia/cublas/bin/cublasLt64_12.dll", 668669952)])
PACKS = {"leve": LEVE, "preciso": PRECISE, "placa": GPU}


class Choice(NamedTuple):
    model: str
    device: str

    @property
    def folder(self) -> Path:
        return (PRECISE if self.model == "preciso" else LEVE).folder

    @property
    def window(self) -> int:
        """Seconds of audio the model looks at. Less is faster, but the precise one repeats itself below its own 30.
        Longer speech gets the 30 anyway."""
        return 30 if self.model == "preciso" else 10


LIGHT = Choice("leve", "cpu")


@lru_cache(maxsize=1)
def card() -> Optional[str]:
    """The NVIDIA card of this PC."""
    return next((c["nome"] for c in computer.cards()), None)


def chosen(model: str, device: str) -> Choice:
    """What can be used now of what was chosen."""
    return Choice("preciso" if model == "preciso" and PRECISE.ready() else "leve",
                  "gpu" if device == "gpu" and GPU.ready() and card() else "cpu")


def from_args(args: Sequence[str]) -> Choice:
    return Choice(*args) if len(args) == 2 and args[0] in MODELS and args[1] in DEVICES else LIGHT
