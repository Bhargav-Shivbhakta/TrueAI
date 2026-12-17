"""Question detection: a free heuristic filter first, then Haiku 5.5 for the decision and type.

The heuristic skips the model call for obvious non-questions ("okay", "great, thanks"),
which saves cost and keeps the p95 detection time low.
"""

import re
from dataclasses import dataclass

QTYPES = ["behavioral", "project", "technical", "coding", "system_design", "logistics", "other"]

STARTERS = re.compile(
    r"^(what|why|how|when|where|which|who|can you|could you|would you|will you|do you|did you|have you|"
    r"are you|is there|tell me|walk me through|describe|explain|talk about|give me|share|imagine|suppose|"
    r"design|implement|write|let's say|say you|what if)\b", re.IGNORECASE)
IMPERATIVE_INSIDE = re.compile(r"\b(tell me|walk me through|can you|could you|how would you|what would you|"
                               r"explain|describe)\b", re.IGNORECASE)
LEAD_IN = re.compile(r"^((so|and|okay|ok|alright|now|well|great|cool|right)[,\s]+|to start[,\s]+|"
                     r"first(ly)?[,\s]+|next[,\s]+)+", re.IGNORECASE)
FILLER = re.compile(r"^(ok(ay)?|yeah|yes|no|right|sure|great|cool|got it|thanks|thank you|mm+|uh+|um+|"
                    r"alright|perfect|nice)[.!,\s]*$", re.IGNORECASE)

TYPE_HINTS = [
    ("coding", r"\b(code|implement|function|algorithm|array|string|complexity|leetcode|write a)\b"),
    ("system_design", r"\b(design (a|an|the)|scale|architecture|throughput|load balanc|database schema|"
                      r"distributed)\b"),
    ("behavioral", r"\b(time when|tell me about a time|conflict|challenge you faced|mistake|disagree|"
                   r"teammate|leadership|proud|failure|weakness|strength|about yourself)\b"),
    ("logistics", r"\b(start date|notice period|salary|relocat|visa|availability|next steps|questions for us|"
                  r"hear me|see my screen|share your screen)\b"),
    ("project", r"\b(your project|you built|you worked on|walk me through|on your resume|tell me about your|"
                r"why did you|how did you|did you (pick|choose|decide|use|measure))\b"),
    ("system_design", r"\b(goes down|fail ?over|replica|node(s)? (go|goes|fail)|single point of failure)\b"),
]

SYSTEM = (
    "You classify one interviewer utterance from a live job interview. Decide if it asks the candidate to "
    "answer something (a question or a request like 'walk me through'). Small talk, acknowledgements and "
    "statements are not questions. If it is a question, rewrite it as one clear question using the recent "
    "context, and pick its type from: " + ", ".join(QTYPES) + ". "
    'Reply as JSON: {"is_question": true|false, "type": "...", "question": "..."}'
)


@dataclass
class Detection:
    is_question: bool
    qtype: str
    question: str
    score: float
    used_llm: bool


def heuristic_score(text: str) -> float:
    t = LEAD_IN.sub("", text.strip()) or text.strip()
    if not t or FILLER.match(t):
        return 0.0
    score = 0.0
    if t.endswith("?"):
        score += 0.6
    if STARTERS.match(t) or STARTERS.match(text.strip()):
        score += 0.4
    elif IMPERATIVE_INSIDE.search(t):
        score += 0.3
    if len(t.split()) >= 6:
        score += 0.1
    return min(score, 1.0)


def guess_type(text: str) -> str:
    for qtype, pattern in TYPE_HINTS:
        if re.search(pattern, text, re.IGNORECASE):
            return qtype
    return "technical" if text.strip().endswith("?") else "other"


class QuestionDetector:
    def __init__(self, llm=None, skip_below: float = 0.15, heuristic_threshold: float = 0.5):
        self.llm = llm                    # Haiku 5.5 client; None = heuristic only (tests, offline)
        self.skip_below = skip_below
        self.heuristic_threshold = heuristic_threshold

    def detect(self, text: str, recent: list[str] | None = None) -> Detection:
        score = heuristic_score(text)
        if score < self.skip_below:
            return Detection(False, "other", text, score, used_llm=False)
        if self.llm is None:
            return Detection(score >= self.heuristic_threshold, guess_type(text), text, score, used_llm=False)
        context = "\n".join(f"- {r}" for r in (recent or [])[-3:])
        content = [{"type": "text", "text": f"Recent interviewer lines:\n{context or '(none)'}\n\n"
                                            f"Utterance: {text}"}]
        try:
            out = self.llm.complete_json(SYSTEM, content, max_tokens=150, retries=0)
        except Exception:
            # Never block the live flow on a classifier error: fall back to the heuristic
            return Detection(score >= self.heuristic_threshold, guess_type(text), text, score, used_llm=False)
        qtype = out.get("type") if out.get("type") in QTYPES else guess_type(text)
        return Detection(bool(out.get("is_question")), qtype, out.get("question") or text, score, used_llm=True)
