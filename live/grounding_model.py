"""A small trained classifier for answer grounding, used when the live model (Haiku 5.5) is unavailable.

Logistic regression over TF-IDF word 1-2 grams, TF-IDF character 3-5 grams (within words) and the rule
matches from detector.py. It is trained with scikit-learn by eval/train_grounding.py, which saves plain
numbers to grounding_model.json; this module re-implements the transform so the app only needs numpy.

Safety bias: "experience" is chosen whenever its probability passes `experience_threshold`, even if another
label scores higher, because calling a question about the candidate's past anything else is the costly mistake.
"""

from __future__ import annotations

import json
import math
import re
from itertools import pairwise
from pathlib import Path

import numpy as np

LABELS = ["knowledge", "hypothetical", "views", "experience"]
MODEL_PATH = Path(__file__).with_name("grounding_model.json")
WORD_PATTERN = r"(?u)\b[\w']+\b"
_WORD = re.compile(WORD_PATTERN)
_SPACES = re.compile(r"\s\s+")


def word_terms(text: str) -> list[str]:
    """The same terms as TfidfVectorizer(ngram_range=(1, 2), token_pattern=WORD_PATTERN)."""
    words = _WORD.findall(text.lower())
    return words + [f"{a} {b}" for a, b in pairwise(words)]


def char_terms(text: str, lo: int = 3, hi: int = 5) -> list[str]:
    """The same terms as TfidfVectorizer(analyzer="char_wb", ngram_range=(lo, hi))."""
    out = []
    for w in _SPACES.sub(" ", text.lower()).split():
        w = f" {w} "
        for n in range(lo, hi + 1):
            offset = 0
            out.append(w[offset:offset + n])
            while offset + n < len(w):
                offset += 1
                out.append(w[offset:offset + n])
            if offset == 0:
                break
    return out


def rule_features(text: str) -> list[str]:
    from .detector import _EXPERIENCE, _HYPOTHETICAL, _PAST_YOU, _SITUATION, _VIEWS  # local import: no cycle
    out = []
    if _EXPERIENCE.search(text):
        out.append("rule:experience")
    if _PAST_YOU.search(text):
        out.append("rule:past_you")
    if _SITUATION.search(text):
        out.append("rule:situation")
    if _VIEWS.search(text):
        out.append("rule:views")
    if _HYPOTHETICAL.search(text):
        out.append("rule:hypothetical")
    if re.search(r"\b(you|your|you're|you've|yours)\b", text, re.IGNORECASE):
        out.append("rule:second_person")
    if re.search(r"\b(that|this|the) (\w+ )?(project|patient|outage|engine|study|case|job|client|incident|test|"
                 r"design|team|rewrite|campaign|analysis|survey|launch|role|program|deal|account|redesign)\b",
                 text, re.IGNORECASE):
        out.append("rule:refers_back")
    return out


class _Tfidf:
    def __init__(self, terms_fn, weights: dict[str, list[float]], idf: dict[str, float]):
        self.terms_fn, self.weights, self.idf = terms_fn, weights, idf

    def logits(self, text: str) -> np.ndarray:
        counts: dict[str, int] = {}
        for t in self.terms_fn(text):
            if t in self.idf:
                counts[t] = counts.get(t, 0) + 1
        vals = {t: (1.0 + math.log(c)) * self.idf[t] for t, c in counts.items()}
        norm = math.sqrt(sum(v * v for v in vals.values())) or 1.0
        z = np.zeros(len(LABELS))
        for t, v in vals.items():
            w = self.weights.get(t)
            if w is not None:
                z += (v / norm) * np.asarray(w)
        return z


class GroundingModel:
    def __init__(self, data: dict):
        self.word = _Tfidf(word_terms, data["word"]["weights"], data["word"]["idf"])
        self.char = _Tfidf(char_terms, data["char"]["weights"], data["char"]["idf"])
        self.rules = {k: np.asarray(v) for k, v in data["rules"].items()}
        self.bias = np.asarray(data["bias"])
        self.experience_threshold = float(data["experience_threshold"])
        self.meta = data.get("meta", {})

    def proba(self, text: str) -> dict[str, float]:
        z = self.bias + self.word.logits(text) + self.char.logits(text)
        for r in rule_features(text):
            if r in self.rules:
                z = z + self.rules[r]
        e = np.exp(z - z.max())
        return dict(zip(LABELS, (e / e.sum()).tolist(), strict=True))

    def predict(self, text: str) -> str:
        p = self.proba(text)
        if p["experience"] >= self.experience_threshold:
            return "experience"
        return max(p, key=p.get)

    @classmethod
    def load(cls, path: Path = MODEL_PATH) -> GroundingModel | None:
        if not path.exists():
            return None
        return cls(json.loads(path.read_text(encoding="utf-8")))


_cached: GroundingModel | None = None
_loaded = False


def default_model() -> GroundingModel | None:
    global _cached, _loaded
    if not _loaded:
        _cached, _loaded = GroundingModel.load(), True
    return _cached
