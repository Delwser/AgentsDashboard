"""Separate process that hears and speaks for the dashboard.

It talks to backend/voice.py through JSON lines: orders on stdin, events on stdout. It only turns
speech into text and text into speech; what to do with it is decided by the dashboard. Audio stays in
memory: nothing is written to disk or sent anywhere.
"""
from __future__ import annotations

import importlib.util
import json
import os
import queue
import re
import sys
import threading
import time
import types
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

import voice_models
import voice_natural
from voice_when import in_words

NATURAL_GAIN = 1.5   # they are recorded about 3 dB lower than the Windows voices
RATE = 16000
BLOCK_S = 0.1
SILENCE_S = 0.6      # silence that ends a sentence
EDGE_S = 0.3         # kept before and after the speech
KEEP_S = 1.0         # kept while nobody speaks, so the start of a sentence isn't lost
MAX_S = 9            # of one sentence: fits in what the light model looks at (voice_models)
WHOLE_S = 28         # of one piece of a long dictation: fits in the 30 s of any Whisper
LOOK_S = 5           # of the end of a long piece, to see if the speech stopped
PAUSE_S = 2          # silence that ends a long dictation
LONG_S = 120         # and the most it lasts
RETRY_MIC_S = 5
TAIL_S = 0.3         # silence after a sentence, so cutting the sound at its end cuts nothing
NO_LIBS = 3          # exit code


class MicError(Exception):
    pass


class VoiceError(Exception):
    pass


class Segmenter:
    """Blocks of audio in, whole sentences (lists of blocks) out.

    `speech(blocks)` returns (start, end) of the speech in seconds, or None."""

    def __init__(self, speech: Callable):
        self._speech, self.cut = speech, False
        self.reset()

    def reset(self) -> None:
        self._buf: List = []
        self._first = self._last = 0  # blocks with speech
        self.hearing = False

    def feed(self, block, silence: float = SILENCE_S, most: float = MAX_S) -> Optional[List]:
        """`silence` ends the sentence; `most` ends it anyway, and then `cut` is true."""
        self._buf.append(block)
        size = len(self._buf)
        if size > round(MAX_S / BLOCK_S):  # looking at all of it, ten times a second, would be too much for a slow PC
            skip = size - round(LOOK_S / BLOCK_S)
            found = self._speech(self._buf[skip:])
            if found:
                self._last = skip + round(found[1] / BLOCK_S)
        else:
            found = self._speech(self._buf)
            self.hearing = found is not None
            if not found:
                self._buf = self._buf[-round(KEEP_S / BLOCK_S):]
                return None
            self._first, self._last = (round(s / BLOCK_S) for s in found)
        over = size - self._last >= round(silence / BLOCK_S)
        if not over and size < round(most / BLOCK_S):
            return None
        edge = round(EDGE_S / BLOCK_S)
        out = self._buf[max(0, self._first - edge):self._last + edge]
        self.reset()
        self.cut = not over
        return out


class Loop:
    """One thread: takes orders, reads the microphone, recognizes and speaks."""

    def __init__(self, mic, recognize: Callable, speaker, send: Callable, segmenter: Segmenter,
                 clock: Callable = time.monotonic, idle_wait: float = 0.2):
        self.inbox: queue.Queue = queue.Queue()  # orders; None = the dashboard is gone
        self.mic, self.recognize, self.speaker, self.send = mic, recognize, speaker, send
        self.seg, self.clock, self.idle_wait = segmenter, clock, idle_wait
        self.cfg = {"wake": False, "mic": "", "voice": "", "volume": 80, "hints": ""}
        self.direct_until: Optional[float] = None  # set while a `listen` is open
        self._long_until: Optional[float] = None   # and this, when it goes on until a longer pause
        self._hints = True
        self._retry_at: Optional[float] = None     # set while the microphone is failing
        self._state = "idle"
        self._hushed = threading.Event()

    def order(self, o: Optional[dict]) -> None:
        """From the thread that reads the dashboard. Someone wanting silence can't wait for the queue."""
        if o is None or o.get("cmd") == "cancel":
            self._hushed.set()
            self.speaker.hush()
        self.inbox.put(o)

    def run(self) -> None:
        while self.step():
            pass

    def step(self) -> bool:
        try:
            order = self.inbox.get_nowait() if self.mic.is_open else self.inbox.get(timeout=self.idle_wait)
        except queue.Empty:
            order = {}
        if order is None:
            self.mic.close()
            return False
        if order:
            handler = getattr(self, f"_do_{order.get('cmd')}", None)
            if handler:
                handler(order)
            return True
        if self.mic.is_open:
            self._hear()
        elif self._retry_at is not None and self.clock() >= self._retry_at:
            self._rest()
        return True

    # ── orders ──
    def _do_config(self, o: dict) -> None:
        new = {k: o.get(k, v) for k, v in self.cfg.items()}
        if new["mic"] != self.cfg["mic"]:
            self.mic.close()
            self.seg.reset()
        self.cfg = new
        self.speaker.prepare(new["voice"])
        if self.direct_until is None:
            self._rest()
        else:
            self._open()  # someone is being heard: go on with the new microphone

    def _do_listen(self, o: dict) -> None:
        self._listen(o.get("seconds", 8), bool(o.get("beep")), bool(o.get("long")),
                     o.get("pause", PAUSE_S), o.get("most", LONG_S), o.get("hints", True))

    def _do_cancel(self, _o: dict) -> None:
        self._hushed.clear()
        self.speaker.unhush()
        self.direct_until = None
        self.seg.reset()
        self._rest()

    def _do_say(self, o: dict) -> None:
        self.direct_until = None
        self._show("speaking")
        parts, problem = sentences(o.get("text", "")), None
        for part, then in zip(parts, [*parts[1:], ""]):
            if self._hushed.is_set():
                break
            try:
                self.speaker.say(part, self.cfg["voice"], self.cfg["volume"], then)
            except VoiceError as e:
                problem = problem or str(e)
        if problem:
            self._error("voice", problem)
        if self.mic.is_open:
            self.mic.drain()  # what it just heard was itself
        self.seg.reset()
        if o.get("listen") and not self._hushed.is_set():
            self._listen(o["listen"], beep=False)
        else:
            self._rest()

    # ── microphone ──
    def _listen(self, seconds: float, beep: bool, long: bool = False, pause: float = PAUSE_S, most: float = LONG_S,
                hints: bool = True) -> None:
        self.seg.reset()
        self._retry_at = None  # someone is waiting: tell them again if it still fails
        if not self._open():
            return
        self.direct_until = self.clock() + seconds
        self._long_until, self._pause = self.clock() + most if long else None, pause
        self._hints = hints
        self._show("hearing")
        if beep:
            self.speaker.beep(self.cfg["volume"])

    def _rest(self) -> None:
        """Back to waiting for the name, or microphone off."""
        if self.cfg["wake"]:
            if self._open():
                self._show("waiting")
        else:
            self._retry_at = None
            self.mic.close()
            self._show("idle")

    def _open(self) -> bool:
        if self.mic.is_open:
            return True
        try:
            self.mic.open(self.cfg["mic"])
        except MicError as e:
            self._mic_failed(e)
            return False
        self._retry_at = None
        return True

    def _mic_failed(self, e: MicError) -> None:
        known = self._retry_at is not None
        self.mic.close()
        self.direct_until = None
        self.seg.reset()
        self._retry_at = self.clock() + RETRY_MIC_S if self.cfg["wake"] else None
        if self._state or not known:  # empty = the screen already shows this error
            self._show("idle")
            self._error("mic", str(e))
            self._state = ""  # the next state is always sent, and clears the error on screen

    def _hear(self) -> None:
        direct = self.direct_until is not None
        long = direct and self._long_until is not None
        try:
            block = self.mic.read()
            # whole, not sentence by sentence: in pieces, each one loses the sense of the others
            sentence = self.seg.feed(block, self._pause, min(WHOLE_S, self._long_until - self.clock())) if long else self.seg.feed(block)
        except MicError as e:
            self._mic_failed(e)
            return
        if sentence and long:
            goes_on = self.seg.cut and self.clock() < self._long_until
            self.send({"ev": "text", "text": self._text(sentence, True), "direct": True, "more": True})
            self.direct_until = self.clock() + (self._pause if goes_on else 0)
        elif sentence:
            if direct:
                self.direct_until = None
                self._show("thinking")
            self.send({"ev": "text", "text": self._text(sentence), "direct": direct})
            if direct:
                self._rest()
        elif direct and not self.seg.hearing and self.clock() >= self.direct_until:
            self.direct_until = None
            self.send({"ev": "silence"})
            self._rest()

    def _text(self, sentence: List, careful: bool = False) -> str:
        try:
            return self.recognize(sentence, "" if careful and not self._hints else self.cfg["hints"], careful)
        except Exception as e:  # noqa: BLE001 - one bad sentence must not stop the listening
            print(f"[voz] reconhecimento falhou: {type(e).__name__}", file=sys.stderr)
            return ""

    # ── events ──
    def _show(self, state: str) -> None:
        if state != self._state:
            self._state = state
            self.send({"ev": "state", "state": state})

    def _error(self, code: str, msg: str) -> None:
        self.send({"ev": "error", "code": code, "msg": msg})


def sentences(text: str) -> List[str]:
    """Said one at a time: the first comes out sooner, and it can be stopped in between."""
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


def choose_voice(wanted: str, voices: Sequence[Tuple[str, str]]) -> Optional[str]:
    """The wanted one if it exists, else any Portuguese one. `voices`: (name, language)."""
    names = [n for n, _ in voices]
    if wanted in names:
        return wanted
    return next((n for n, lang in voices if lang.lower().startswith("pt")), None)


# ─── Real pieces (need requirements-voice.txt) ────────────────────────────────

class Mic:
    def __init__(self, sd):
        self._sd, self._stream, self._blocks = sd, None, queue.Queue()

    @property
    def is_open(self) -> bool:
        return self._stream is not None

    def _inputs(self) -> dict:
        """name -> index. MME, because it converts any microphone to 16 kHz."""
        api = next((i for i, a in enumerate(self._sd.query_hostapis()) if a["name"] == "MME"), 0)
        found = {d["name"]: i for i, d in enumerate(self._sd.query_devices())
                 if d["hostapi"] == api and d["max_input_channels"] > 0}
        default = self._sd.query_hostapis(api)["default_input_device"]
        return {n: i for n, i in found.items() if i == default or "Sound Mapper" not in n}

    def names(self) -> List[str]:
        try:
            return list(self._inputs())
        except Exception:  # noqa: BLE001 - no audio at all on this machine
            return []

    def open(self, name: str) -> None:
        try:
            self._sd._terminate()  # PortAudio only sees plugged/unplugged devices when it restarts
            self._sd._initialize()
            device = None
            if name:
                device = self._inputs().get(name)
                if device is None:
                    raise MicError(f"Microfone não encontrado: {name}")
            self._blocks = blocks = queue.Queue()
            stream = self._sd.InputStream(
                samplerate=RATE, channels=1, dtype="float32", blocksize=round(RATE * BLOCK_S), device=device,
                callback=lambda data, *_: blocks.put(data[:, 0].copy()))
            stream.start()
        except MicError:
            raise
        except Exception as e:
            raise MicError("Não consegui abrir o microfone. Veja se ele está conectado e liberado no "
                           f"Windows ({type(e).__name__})") from e
        self._stream = stream

    def close(self) -> None:
        stream, self._stream = self._stream, None
        if stream:
            try:
                stream.abort()
                stream.close()
            except Exception:  # noqa: BLE001 - it may already be unplugged
                pass

    def read(self):
        try:
            return self._blocks.get(timeout=2)
        except queue.Empty:
            raise MicError("O microfone parou de responder") from None

    def drain(self) -> None:
        while not self._blocks.empty():
            self._blocks.get_nowait()


def _allow_no_av() -> None:
    """faster-whisper imports "av" only to open audio files, which we never do. The installed program
    leaves it out (its codecs are GPL), so an empty module stands in for it."""
    if "av" not in sys.modules and importlib.util.find_spec("av") is None:
        sys.modules["av"] = types.ModuleType("av")


class Recognizer:
    def __init__(self, choice: voice_models.Choice = voice_models.LIGHT):
        model_dir, gpu = choice.folder, choice.device == "gpu"
        if gpu:  # found by its folder, and before the library is loaded
            os.add_dll_directory(str(voice_models.GPU.folder))
            os.environ["PATH"] = f"{voice_models.GPU.folder}{os.pathsep}{os.environ['PATH']}"
        _allow_no_av()
        os.environ["HF_HUB_OFFLINE"] = "1"  # the model is already here; never look for it online
        import faster_whisper.transcribe as ft
        import numpy as np
        from faster_whisper import WhisperModel
        from faster_whisper.vad import VadOptions, get_speech_timestamps
        if not (model_dir / "model.bin").exists():
            raise FileNotFoundError("O modelo de voz não foi baixado")
        pad = ft.pad_or_trim = getattr(ft, "_whole_pad", ft.pad_or_trim)
        ft._whole_pad = pad
        self._usual = self._window = choice.window
        ft.pad_or_trim = lambda a, length=3000, *, axis=-1: pad(a, self._window * 100, axis=axis)
        self._np, self._vad = np, get_speech_timestamps
        self._vad_options = VadOptions(min_silence_duration_ms=300, speech_pad_ms=0)
        self._model = WhisperModel(str(model_dir), device="cuda" if gpu else "cpu",
                                   compute_type="int8_float16" if gpu else "int8",
                                   cpu_threads=min(6, os.cpu_count() or 4), local_files_only=True)
        self([np.zeros(RATE, np.float32)], "")  # the first run is slower: do it now

    def speech(self, blocks: List) -> Optional[Tuple[float, float]]:
        if len(blocks) * BLOCK_S < 0.5:
            return None
        found = self._vad(self._np.concatenate(blocks), self._vad_options)
        return (found[0]["start"] / RATE, found[-1]["end"] / RATE) if found else None

    def __call__(self, blocks: List, hints: str, careful: bool = False) -> str:
        """`careful`: free speech, maybe long. It weighs more guesses, and tries again if it starts to repeat itself."""
        audio = self._np.concatenate(blocks)
        self._window = self._usual if len(audio) <= (self._usual - 1) * RATE else 30
        parts, _ = self._model.transcribe(
            audio, language="pt", beam_size=5 if careful else 1, temperature=(0.0, 0.4) if careful else 0.0, without_timestamps=True,
            condition_on_previous_text=False, hotwords=hints or None)
        return " ".join(p.text.strip() for p in parts)


def open_recognizer(choice: voice_models.Choice) -> Tuple[Recognizer, voice_models.Choice]:
    """And what was really opened: a card without free memory can't leave the person without the assistant."""
    try:
        return Recognizer(choice), choice
    except Exception as e:  # noqa: BLE001 - whatever the card complains about
        if choice.device != "gpu":
            raise
        print(f"[voz] placa de vídeo: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        return Recognizer(voice_models.LIGHT), voice_models.LIGHT


def _synth(folder: Path):
    from voice_synth import Synth
    return Synth(folder)


def play(wav: bytes, stop: threading.Event) -> None:
    """Until the end, or until `stop`. (winsound can't be interrupted when playing from memory.)"""
    import ctypes
    import io
    import wave
    with wave.open(io.BytesIO(wav)) as r:
        seconds = r.getnframes() / r.getframerate()
    memory, now, no_default = 0x4, 0x1, 0x2
    sound = ctypes.WinDLL("winmm").PlaySoundW
    sound.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_uint32]
    if not sound(wav, None, memory | now | no_default):
        raise RuntimeError("PlaySound")
    try:
        stop.wait(seconds)
    finally:
        sound(None, None, 0)  # before `wav` goes away


class Speaker:
    """Windows voices and, once downloaded, the natural ones; works offline."""

    def __init__(self, np):
        self._np, self._natural = np, None
        self._stop, self._ahead = threading.Event(), None
        # Opening the microphone restarts PortAudio, which releases COM on this thread. The voices need it:
        # without a hold of our own, the next sentence kills the process. Same mode as PortAudio (2 = STA).
        import ctypes
        ctypes.windll.ole32.CoInitializeEx(None, 2)

    def voices(self) -> List[Tuple[str, str]]:
        try:
            from winrt.windows.media.speechsynthesis import SpeechSynthesizer
            return [(v.display_name.removeprefix("Microsoft "), v.language) for v in SpeechSynthesizer.all_voices]
        except Exception:  # noqa: BLE001 - Windows without speech
            return []

    async def _wav(self, text: str, voice: str) -> bytes:
        from winrt.windows.media.speechsynthesis import SpeechSynthesizer
        from winrt.windows.storage.streams import DataReader
        synth = SpeechSynthesizer()
        synth.voice = next(v for v in SpeechSynthesizer.all_voices
                           if v.display_name.removeprefix("Microsoft ") == voice)
        stream = await synth.synthesize_text_to_stream_async(text)
        reader = DataReader(stream.get_input_stream_at(0))
        await reader.load_async(stream.size)
        data = bytearray(stream.size)
        reader.read_bytes(data)
        return bytes(data)

    def _louder(self, wav: bytes, volume: int) -> bytes:
        import io
        import wave
        with wave.open(io.BytesIO(wav)) as r:
            params, frames = r.getparams(), r.readframes(r.getnframes())
        samples = self._np.frombuffer(frames, self._np.int16) * (volume / 100)
        samples = self._np.clip(samples, -32768, 32767).astype(self._np.int16)
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setparams(params)
            w.writeframes(samples.tobytes() + bytes(int(params.framerate * TAIL_S) * params.nchannels * 2))
        return out.getvalue()

    def hush(self) -> None:
        self._stop.set()

    def unhush(self) -> None:
        self._stop.clear()

    def prepare(self, voice: str) -> None:
        """Opens the natural voice ahead of the first answer (it takes about 1 s), or lets go of its memory."""
        if not (voice_natural.find(voice) and voice_natural.ready()):
            self._natural = None
        elif self._natural is None:
            try:
                self._natural = _synth(voice_natural.PACK.folder)
            except Exception as e:  # noqa: BLE001 - the next answer tries again and tells
                print(f"[voz] voz natural: {type(e).__name__}: {e}", file=sys.stderr)

    def _play(self, wav: bytes, volume: float) -> None:
        play(self._louder(wav, volume), self._stop)

    def _natural_wav(self, text: str, style: str) -> bytes:
        """The one being made since the last sentence, if it is this one."""
        ahead, self._ahead = self._ahead, None
        if ahead:
            ahead[1].join()
            if ahead[0] == (text, style) and ahead[2]:
                return ahead[2][0]
        return self._natural.wav(in_words(text), style)

    def _make_ahead(self, text: str, style: str) -> None:
        """While one sentence plays, make the next: no pause between them."""
        made, synth = [], self._natural

        def work() -> None:
            try:
                made.append(synth.wav(in_words(text), style))
            except Exception:  # noqa: BLE001 - it is tried again, and told, when its turn comes
                pass
        t = threading.Thread(target=work, daemon=True)
        t.start()
        self._ahead = ((text, style), t, made)

    def say(self, text: str, voice: str, volume: int, then: str = "") -> None:
        """`then`: the sentence that comes next, if any."""
        import asyncio
        natural, problem = voice_natural.find(voice), None
        if natural:
            voice = natural.windows
            if voice_natural.ready():
                try:
                    self._natural = self._natural or _synth(voice_natural.PACK.folder)
                    wav = self._natural_wav(text, natural.style)
                    if then:
                        self._make_ahead(then, natural.style)
                except Exception as e:  # noqa: BLE001 - whatever happened, someone still has to speak
                    print(f"[voz] voz natural: {type(e).__name__}: {e}", file=sys.stderr)
                    self._natural, problem = None, type(e).__name__
                else:
                    return self._try(lambda: self._play(wav, volume * NATURAL_GAIN))
        name = choose_voice(voice, self.voices())
        if name is None:
            raise VoiceError("O Windows não tem nenhuma voz em português instalada")
        self._try(lambda: self._play(asyncio.run(self._wav(text, name)), volume))
        if problem:
            raise VoiceError(f"A voz natural falhou ({problem}), então usei a voz do Windows")

    @staticmethod
    def _try(speak: Callable[[], None]) -> None:
        try:
            speak()
        except Exception as e:
            raise VoiceError(f"Não consegui falar ({type(e).__name__})") from e

    def beep(self, volume: int) -> None:
        """Doesn't wait: the microphone is already recording."""
        import io
        import math
        import wave
        import winsound
        t = self._np.arange(int(RATE * 0.12)) / RATE
        tone = self._np.sin(2 * math.pi * 880 * t) * self._np.minimum(1, (0.12 - t) * 50) * 0.25 * volume / 100
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes((tone * 32767).astype(self._np.int16).tobytes())

        def play() -> None:
            try:
                winsound.PlaySound(out.getvalue(), winsound.SND_MEMORY)
            except RuntimeError:
                pass  # a missing beep is no reason to stop
        threading.Thread(target=play, daemon=True).start()


def build(send: Callable, choice: voice_models.Choice = voice_models.LIGHT) -> Loop:
    """The loop with the real pieces; raises when the voice libraries or the model are missing."""
    import numpy as np
    import sounddevice as sd
    (recognizer, choice), speaker, mic = open_recognizer(choice), Speaker(np), Mic(sd)
    loop = Loop(mic, recognizer, speaker, send, Segmenter(recognizer.speech))
    send({"ev": "ready", "mics": mic.names(), "model": choice.model, "device": choice.device,
          "voices": [n for n, lang in speaker.voices() if lang.lower().startswith("pt")]})
    return loop


def main() -> int:
    # Libraries sometimes print: keep stdout only for our JSON lines.
    out = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1)
    os.dup2(2, 1)

    def send(event: dict) -> None:
        try:
            out.write(json.dumps(event, ensure_ascii=False) + "\n")
        except OSError:
            os._exit(0)  # the dashboard is gone

    try:
        loop = build(send, voice_models.from_args(sys.argv[1:]))
    except Exception as e:  # noqa: BLE001 - whatever is missing, the dashboard shows how to install
        send({"ev": "error", "code": "model", "msg": f"A voz não está instalada direito ({type(e).__name__}: {e})"})
        return NO_LIBS

    def read_orders() -> None:
        for line in open(0, encoding="utf-8", closefd=False):
            try:
                order = json.loads(line)
            except ValueError:
                continue
            if isinstance(order, dict):
                loop.order(order)
        loop.order(None)

    threading.Thread(target=read_orders, daemon=True).start()
    loop.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
