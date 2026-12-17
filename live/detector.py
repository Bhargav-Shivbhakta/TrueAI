"""Question detection: a free heuristic filter first, then Haiku 5.5 for the decision and type.

The heuristic skips the model call for obvious non-questions ("okay", "great, thanks"),
which saves cost and keeps the p95 detection time low.
"""

import re
from dataclasses import dataclass

QTYPES = ["behavioral", "project", "technical", "coding", "system_design", "logistics", "other"]

# How an answer may use facts. This is separate from the format (QTYPES) and it is the safety rule:
#   knowledge    - general know-how ("design a rate limiter"): answer fully from the model.
#   hypothetical - "how would you handle...": a full answer about judgment, plus a real story if one fits.
#   views        - the candidate's own opinions, goals, logistics: drafted from what they told us, theirs to own.
#   experience   - what they actually did: profile facts only; if missing, an honest line, never invented.
GROUNDINGS = ["knowledge", "hypothetical", "views", "experience"]

_EXPERIENCE = re.compile(
    r"\b(have you (ever )?[\w-]+ed|tell me about a time|a time (when |where )?you|give me an example of (a time|when)|"
    r"describe a (time|situation)|"
    r"did you|have you (ever )?(worked|used|built|led|had|dealt|done|been|managed|shipped|written|debugged|run|"
    r"migrated|deployed|tested|automated|trained|analy[sz]ed|handled|faced)|how did you|why did you|what did you|"
    r"when did you|your (last|previous) (role|job|team|company|project|internship)|at your (last|current) job|"
    r"your project|did your|"
    r"projects? on your resume|on your resume|you built|you worked on|you mentioned|walk me through (your|the)|"
    r"about yourself|tell me about your|what was your|what were (your|the) (results|metrics)|how many .* did|"
    r"most (challenging|difficult) (project|bug|problem) you|biggest (mistake|failure|challenge) you|"
    r"proudest|proud of|how long have you)\b", re.IGNORECASE)
_HYPOTHETICAL = re.compile(
    r"\b(how would you (handle|deal|approach|respond|react|prioriti[sz]e|manage|convince|tell|explain|deal with|"
    r"give|push back|onboard|mentor|work with|communicate)|what would you do|what would you say|"
    r"how do you (handle|deal with|prioriti[sz]e|approach|manage|give|take|stay|keep|decide|balance|work with|"
    r"respond|resolve)|imagine|suppose|let's say|say you|what if|if you (were|had|found|joined|disagreed|"
    r"discovered|noticed|got)|if your (manager|lead|teammate|team|stakeholder|pm|product manager|boss|client)|"
    r"in a situation where|your first (30|60|90) days|first thing you would do|"
    r"how would you (?!design|implement|build|architect|scale|write|code|set up|secure|test|model|structure|"
    r"optimi[sz]e|store|detect|use|choose|pick)\w+)\b", re.IGNORECASE)
# "you handled", "you've debugged", "you were part of": a claim about the past, unless the question is
# plainly hypothetical ("if you found...", "suppose you joined...").
_NOT_PAST = (r"(?!(?:interested|authori[sz]ed|located|based|qualified|excited|prepared|required|expected|allowed|"
             r"need|feed|speed|bleed|proceed|succeed|exceed|concerned|committed|motivated|supposed|used to)\b)")
_PAST_YOU = re.compile(r"\byou(?:'ve| have)?(?: ever)?\s+" + _NOT_PAST +
                       r"(?:[\w-]{2,}ed|built|ran|led|found|wrote|made|did|took|were|"
                       r"had|got|saw|taught|caught|fought|chose|grew|cut|drove|shipped|began|kept)\b", re.IGNORECASE)
_SITUATION = re.compile(r"\b(if|suppose|imagine|say|let's say|what would|would you|in a situation)\b",
                        re.IGNORECASE)
_VIEWS = re.compile(
    r"\b(why (do|would) you want|why (are you|you're) interested|why this (company|role|team|job)|why us\b|"
    r"why (are you )?(leaving|looking)|what are you looking for|where do you see yourself|weakness|strengths?\b|"
    r"what motivates you|what do you (enjoy|like|love|dislike)|what kind of (team|manager|culture|work)|"
    r"your (ideal|dream)|what do you think (about|of)|your (opinion|take) on|favou?rite|do you prefer|"
    r"would you prefer|career goals?|how would you describe yourself|what makes you|why should we hire|"
    r"salary (are you|expect|range)|expected salary|compensation|start date|when can you start|notice period|"
    r"relocat|visa|sponsorship|your availability|availability for (on-?call|work|interviews|a call|weekends|nights)|"
    r"open to|excites? you|do you think|are you (comfortable|willing|able|okay|ok|available|open)|"
    r"can you work (nights|weekends|overtime|holidays|shifts)|willing to (travel|relocate|work)|"
    r"questions for (us|me)|hear me|see my screen|work authori[sz]ation|authori[sz]ed to work)\b", re.IGNORECASE)


def guess_grounding(text: str) -> str:
    """Offline grounding: the trained classifier (grounding_model.json) when present, else the rules.

    An explicit "what you did" match always wins, because guessing wrong there invites invention.
    """
    if _EXPERIENCE.search(text):
        return "experience"
    from .grounding_model import default_model  # local import: grounding_model imports this module's rules
    model = default_model()
    if model is not None:
        return model.predict(text)
    return rule_grounding(text)


def rule_grounding(text: str) -> str:
    """The keyword rules alone. Rule order matters: what you did beats everything."""
    if _EXPERIENCE.search(text):
        return "experience"
    if _PAST_YOU.search(text) and not _SITUATION.search(text):
        return "experience"
    if _VIEWS.search(text):
        return "views"
    if _HYPOTHETICAL.search(text):
        return "hypothetical"
    return "knowledge"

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
    "Also pick its grounding: knowledge (general know-how, e.g. explain or design something), hypothetical "
    "(how they would act in a situation), views (their opinions, goals, preferences or logistics), or "
    "experience (anything they actually did or have). When in doubt between experience and anything else, "
    "pick experience. "
    'Reply as JSON: {"is_question": true|false, "type": "...", "grounding": "...", "question": "..."}'
)


@dataclass
class Detection:
    is_question: bool
    qtype: str
    question: str
    score: float
    used_llm: bool
    grounding: str = "knowledge"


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
            return Detection(score >= self.heuristic_threshold, guess_type(text), text, score, used_llm=False,
                             grounding=guess_grounding(text))
        context = "\n".join(f"- {r}" for r in (recent or [])[-3:])
        content = [{"type": "text", "text": f"Recent interviewer lines:\n{context or '(none)'}\n\n"
                                            f"Utterance: {text}"}]
        try:
            out = self.llm.complete_json(SYSTEM, content, max_tokens=150, retries=0)
        except Exception:
            # Never block the live flow on a classifier error: fall back to the heuristic
            return Detection(score >= self.heuristic_threshold, guess_type(text), text, score, used_llm=False,
                             grounding=guess_grounding(text))
        qtype = out.get("type") if out.get("type") in QTYPES else guess_type(text)
        grounding = out.get("grounding") if out.get("grounding") in GROUNDINGS else guess_grounding(text)
        if guess_grounding(text) == "experience":
            grounding = "experience"  # the safe direction always wins: never loosen a claim about the past
        return Detection(bool(out.get("is_question")), qtype, out.get("question") or text, score, used_llm=True,
                         grounding=grounding)
