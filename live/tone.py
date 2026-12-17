"""Automatic human-tone checks used by the eval harness (quality metrics: human tone)."""

import re

CLICHES = [
    "great question", "certainly", "absolutely!", "as an ai", "i'd be happy to", "delve", "in today's fast-paced",
    "it's important to note", "i hope this helps", "let's dive in", "tapestry", "leverage synergies",
    "at the end of the day", "game-changer",
]
FIRST_PERSON = re.compile(r"\b(i|i'm|i've|i'd|my|we|we're|our)\b", re.IGNORECASE)
SOURCE_TAG = re.compile(r"\[(project|experience|education|general)[^\]]*\]", re.IGNORECASE)


def points(text: str) -> list[str]:
    return [re.sub(r"^[\-\*\u2022\d\.\)\s]+", "", line).strip() for line in text.splitlines() if line.strip()]


def check_tone(text: str) -> dict:
    lower = text.lower()
    found = [c for c in CLICHES if c in lower]
    pts = [p for p in points(text) if not p.lower().startswith("not in your profile")]
    body = SOURCE_TAG.sub("", text)
    sentences = [s for s in re.split(r"[.!?]+\s|\n", body) if s.strip()]
    words = [len(s.split()) for s in sentences]
    return {
        "cliches": found,
        "points": len(pts),
        "avg_words_per_sentence": round(sum(words) / len(words), 1) if words else 0.0,
        "first_person": bool(FIRST_PERSON.search(body)),
        "all_points_sourced": bool(pts) and all(SOURCE_TAG.search(p) for p in pts),
        "passes": (not found and 3 <= len(pts) <= 6 and (sum(words) / max(len(words), 1)) <= 20
                   and bool(FIRST_PERSON.search(body))),
    }
