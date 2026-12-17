"""Fakes for the on-device voice tests: a tiny dictionary G2P and a model that makes a tone per phoneme."""

import re
from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from mock_interview.local_backends import FRAMES_PER_SECOND, SAMPLE_RATE, Synth, encode

GOLDS = {"hello": "həlˈO", "world": "wˈɜɹld", "tell": "tˈɛl", "me": "mˌi", "about": "əbˈWt", "walk": "wˈɔk",
         "through": "θɹˈu", "back": "bˈæk", "pressure": "pɹˈɛʃəɹ", "q": "kjˈu", "p": "pˈi", "c": "sˈi",
         "r": "ˈɑɹ", "a": "ɐ", "time": "tˈIm", "you": "ju", "led": "lˈɛd", "team": "tˈim", "and": "ænd"}
_MARKUP = re.compile(r"\[([^\]]*)\]\(/([^)]*)/\)")
_WORD = re.compile(r"\[[^\]]*\]\(/[^)]*/\)|[\w']+(?:[-/][\w']+)+|[\w']+|[^\w\s]")
UNK = "❓"


@dataclass
class FakeToken:
    text: str
    phonemes: str | None
    whitespace: str = ""


class FakeLexicon:
    golds: ClassVar[dict] = GOLDS
    silvers: ClassVar[dict] = {}


class FakeG2P:
    """Looks words up in GOLDS, honours `[word](/phonemes/)` markup, returns None for unknown words.

    Like misaki, a word joined by "-" or "/" is one token whose phonemes are its parts' phonemes run together,
    with the unk marker standing in for each part it cannot read ("walk-zorb" -> walk's phonemes + marker), never None.
    """

    lexicon = FakeLexicon()

    def __init__(self):
        self.seen = []

    def __call__(self, text):
        self.seen.append(text)
        tokens = []
        for m in _WORD.finditer(text):
            w = m.group(0)
            end = m.end()
            ws = " " if text[end:end + 1].isspace() else ""
            mk = _MARKUP.fullmatch(w)
            if mk:
                tokens.append(FakeToken(mk.group(1), mk.group(2), ws))
            elif w in ".,!?;:":
                tokens.append(FakeToken(w, w, ws))
            elif len(w) > 1 and re.search(r"[-/]", w):
                tokens.append(FakeToken(w, "".join(GOLDS.get(x.lower(), UNK) for x in re.split(r"[-/]", w)), ws))
            else:
                tokens.append(FakeToken(w, GOLDS.get(w.lower()), ws))
        return "".join((t.phonemes or UNK) + t.whitespace for t in tokens), tokens


class FakeBackend:
    """One duration frame per phoneme character; audio is a quiet tone of exactly that length."""

    def __init__(self, with_durations=True):
        self.vocab = {c: i + 1 for i, c in enumerate("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
                                                   "əɛɪɔʊʌɑæɜɹʃʒθðŋɡʤʧˈˌᵊᵻɐ .,!?;:'-")}
        self.with_durations = with_durations
        self.calls = []

    def synthesize(self, phonemes, voice, speed):
        self.calls.append((phonemes, voice, speed))
        _, kept = encode(phonemes, self.vocab)
        n = len(kept)
        frames = np.array([3] + [1] * n + [1], dtype=np.int64)
        samples = int(frames.sum() * SAMPLE_RATE / FRAMES_PER_SECOND)
        audio = (0.1 * np.sin(np.arange(samples) * 0.05)).astype(np.float32)
        return Synth(audio, frames if self.with_durations else None)
