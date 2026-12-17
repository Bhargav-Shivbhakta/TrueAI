"""Answer metrics computed in plain code, with no model: fillers, pace, length, STAR, specificity."""

import re
from dataclasses import asdict, dataclass

_NOT_FILLER_BEFORE_KIND = "".join(f"(?<!\\b{w} )" for w in ("a", "the", "this", "that", "what", "which", "any",
                                                              "some", "every", "one", "no", "same", "my", "our"))
FILLER_PATTERNS = [
    r"(?<![\w-])(?:um+|uh+|erm?|ah+|hmm+)(?![\w-])",   # not the backchannels uh-huh, uh-uh, mhmm
    r"(?<!\bdo )(?<!\bif )(?<!\bdid )(?<!\bas )\byou know\b",   # not "do you know", "as you know"
    r"\bi mean\b", r"\bbasically\b", r"\bliterally\b",
    _NOT_FILLER_BEFORE_KIND + r"\b(?:sort|kind) of\b",      # not "what kind of database"
    r"(?:[,.]\s*)like\b(?=\s*,)|\blike\s*,",   # "like" only when it is clearly a filler: ", like,"
]
_FILLER_RE = re.compile("|".join(f"(?:{p})" for p in FILLER_PATTERNS), re.IGNORECASE)

PACE_SLOW, PACE_FAST = 110, 170        # words per minute: below is slow, above is fast
SHORT_S, LONG_S = 30.0, 120.0           # answer length bounds in spoken seconds

_STAR = {
    # A time and place: not just any "at" or "when" ("I'm good at Python" is not a situation).
    "situation": re.compile(r"\b(last (?:year|quarter|summer|semester|month|spring|fall)|(?-i:[Aa]t [A-Z]\w+)|"
                            r"(?:at|in) my (?:last|previous|first|old|current) (?:job|role|company|internship|team)|"
                            r"during (?:my|our|the)|when (?:i|we) (?:was|were)|we were|there was|"
                            r"our (?:team|app|system|class|company|product|service)|i was working|working on|"
                            r"one (?:time|day)|back (?:then|when))\b", re.I),
    "task": re.compile(r"\b(my (?:job|role|task|goal|responsibility)|i was (?:responsible|asked|supposed|tasked)|"
                       r"i needed to|i had to|we needed to|we had to|the goal|the problem was|the challenge was)\b",
                       re.I),
    # Something the candidate did: feelings and wishes ("I liked", "I learned", "I wanted") are not actions.
    "action": re.compile(r"\bI\s+(?!(?:liked|learned|wanted|needed|enjoyed|loved|hoped|guessed|believed|feared|"
                         r"seemed|used to)\b)(?:\w+ed|built|wrote|led|ran|made|chose|decided|set up|took|started|"
                         r"split|proposed|reached out|talked|met|fixed|found|taught|sat down|brought|"
                         r"set)\b", re.I),
    "result": re.compile(r"\b(result(?:ed|s)?|as a result|in the end|ended up|outcome|reduced|increased|improved|"
                         r"saved|cut|grew|dropped|went from|so we (?:shipped|launched|hit|met)|shipped|launched)\b"
                         r"|\d+\s?(?:%|percent\b)", re.I),
}
_REASONING = re.compile(r"\b(first|second|then|next|after that|because|so that|trade-?off|on the other hand|"
                        r"finally|if .* then|the reason|that way)\b", re.I)
_NUMBER = re.compile(r"\d[\d,.]*\s?(?:%|percent|ms|s|k|m|x|users|requests|people|hours|days|weeks|months)?|"
                     r"\b(?:two|three|four|five|six|seven|eight|nine|ten|twenty|thirty|fifty|hundred|"
                     r"thousand|million|half|double|triple)\b", re.I)
_FIRST_PERSON_ACTION = _STAR["action"]
@dataclass
class AnswerMetrics:
    words: int
    spoken_s: float
    wpm: float | None
    pace: str                      # slow | good | fast | n/a
    length: str                    # none | too_short | good | long
    fillers: int
    fillers_per_min: float | None
    structure: float               # 0..1: STAR coverage for experience questions, reasoning signposts otherwise
    star: dict | None              # {"situation": bool, ...} for experience questions
    specificity: float             # 0..1
    numbers: int

    def to_dict(self) -> dict:
        return asdict(self)


def count_words(text: str) -> int:
    return len(re.findall(r"[\w'’-]+", text))


def count_fillers(text: str) -> int:
    return len(_FILLER_RE.findall(text))


def detect_star(text: str) -> dict:
    flags = {k: bool(p.search(text)) for k, p in _STAR.items()}
    flags["score"] = sum(flags.values()) / 4
    return flags


def specificity(text: str) -> tuple[float, int]:
    numbers = len(_NUMBER.findall(text))
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    named = sum(1 for s in sentences for w in s.split()[1:] if re.match(r"[A-Z][a-zA-Z0-9+#.-]+$", w) and w != "I")
    actions = len(_FIRST_PERSON_ACTION.findall(text))
    score = (2 * min(numbers, 2) + min(named, 3) + min(actions, 3)) / 10
    return round(min(1.0, score), 2), numbers


def analyse_answer(question: str, grounding: str, text: str, spoken_s: float) -> AnswerMetrics:
    words = count_words(text)
    wpm = round(words / (spoken_s / 60), 1) if spoken_s >= 5 and words else None
    pace = "n/a" if wpm is None else "slow" if wpm < PACE_SLOW else "fast" if wpm > PACE_FAST else "good"
    length = "none" if not words else "too_short" if spoken_s < SHORT_S else "long" if spoken_s > LONG_S else "good"
    fillers = count_fillers(text)
    star = detect_star(text) if grounding == "experience" else None
    structure = star["score"] if star else min(1.0, len(_REASONING.findall(text)) / 3)
    spec, numbers = specificity(text)
    return AnswerMetrics(words, round(spoken_s, 1), wpm, pace, length, fillers,
                         round(fillers / (spoken_s / 60), 1) if spoken_s >= 5 else None,
                         round(structure, 2), star, spec, numbers)


def rule_feedback(m: AnswerMetrics, grounding: str) -> list[str]:
    """Plain-language notes straight from the numbers: used on their own if the model is unavailable."""
    if m.length == "none":
        return ["No answer was captured for this question."]
    notes = []
    if m.length == "too_short":
        notes.append(f"Your answer was short ({m.spoken_s:.0f} seconds). Aim for 30 to 120 seconds.")
    elif m.length == "long":
        notes.append(f"Your answer ran long ({m.spoken_s:.0f} seconds). Try to land the point within two minutes.")
    if m.pace == "fast":
        notes.append(f"You spoke fast ({m.wpm:.0f} words a minute). Slow down a little so each point lands.")
    elif m.pace == "slow":
        notes.append(f"You spoke slowly ({m.wpm:.0f} words a minute). A little more energy would help.")
    if m.fillers_per_min is not None and m.fillers_per_min > 4:
        notes.append(f"About {m.fillers_per_min:.0f} filler words a minute. Pause silently instead.")
    if m.star is not None:
        missing = [k for k in ("situation", "task", "action", "result") if not m.star[k]]
        if missing:
            notes.append("The story was missing its " + ", ".join(missing) + ".")
    if m.specificity < 0.3:
        notes.append("Add something concrete: a number, a tool, or exactly what you did.")
    return notes or ["Solid answer on the measurable basics."]


__all__ = ["AnswerMetrics", "analyse_answer", "count_fillers", "count_words", "detect_star", "rule_feedback"]
