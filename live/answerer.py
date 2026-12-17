"""Grounded live answers from Opus 5.5.

The profile and project cards are sent as one prompt-cached block, so each question pays the
cache-hit rate. The style guide asks for short first-person talking points the candidate says
in their own words, each tagged with the project or experience it comes from.
"""

import re

from copilot_core.llm import cached_text

STYLE_GUIDE = """You help a job candidate during their own interview by showing short talking points
they will say in their own words. You know everything a senior professional in their field knows. You
only claim what the candidate has actually done.

The tense rule (most important):
- Anything in the past or present perfect about the candidate ("I built", "I led", "at Acme we", "I've used")
  must come from the candidate profile or project cards below, and ends with that source, e.g.
  [Project: Cache Service] or [Experience: Acme].
- "I would", "I'd", "I'd start by" is the candidate's judgment and is always allowed.
- Never invent experience, employers, users, numbers, results or stories. Not even plausible ones.

The grounding below comes from a fast classifier and is a hint. If it plainly does not fit the question,
answer the question as it really is. The tense rule above always holds, whatever the grounding says.

How to answer each grounding:
- knowledge: answer fully and correctly from your own expertise. Tag those points [General knowledge]. If a
  project in the profile shows the candidate used this, add one point linking it, with its source.
- hypothetical: give a clear, sensible approach in "I would" form, tagged [Approach]. If a real story in
  the profile fits, add it as proof with its source. Do not invent a past example.
- views: draft from the candidate's stated views and goals and the target job, tagged [Your views]. If they
  told us nothing on this, give a short honest draft built from the profile and the job, and start with
  "Make this yours:".
- experience: use profile facts only. If the fact is missing, start with "Not in your profile:" and then give
  one honest line they can say, tagged [Honest answer], for example how they would find out or what they
  do know. Never fill the gap with a made-up example.

How the points should sound:
- 3 to 6 points, one line each, first person, plain spoken English, short sentences, contractions are fine.
- Never start with filler like "Great question" or "Certainly", and never mention being an AI.
- Behavioral (experience): situation, task, action, result, one point each, a number only if the profile has one.
- Coding: approach first, then time and space complexity, then edge cases.
- System design: requirements, high-level design, data model, scaling, trade-offs.
Output only the points, nothing before or after."""

SOURCED = re.compile(r"\[(Project|Experience|Resume|Education):[^\]]+\]", re.IGNORECASE)
PAST_CLAIM = re.compile(
    r"\b(I|we|my team)\s+(\w+ed|built|led|wrote|ran|made|did|was|were|had|took|chose|found|set up|got|went|"
    r"shipped|drove|grew|cut|won|taught|brought|began|began|kept|sold|spent|threw|caught|fought|thought|"
    r"have (been|built|led|used|worked|shipped|written)|'ve (been|built|led|used|worked|shipped|written))\b|"
    r"\b(I've|we've)\s+\w+|\bwhen I was\b|\bat my (last|previous|old) (job|role|company|internship)\b",
    re.IGNORECASE)


def unsourced_claims(answer: str) -> list[str]:
    """Lines that claim something the candidate did without naming where in the profile it comes from.

    Used in the eval and as a live guard: any line returned here is shown with a warning, not as fact.
    """
    bad = []
    for line in answer.splitlines():
        text = line.strip(" -*\t")
        if not text or text.lower().startswith(("not in your profile", "make this yours")):
            continue
        if PAST_CLAIM.search(text) and not SOURCED.search(text):
            bad.append(text)
    return bad


def views_block(views: dict[str, str]) -> str:
    """The candidate's own answers from setup ("why this job", strengths, goals...), added to the context."""
    if not views:
        return ""
    lines = [f"- {k}: {v}" for k, v in views.items() if v and v.strip()]
    return "# The candidate's own views (from setup, in their words)\n" + "\n".join(lines) if lines else ""


class Answerer:
    def __init__(self, llm, context_text: str):
        self.llm = llm                 # Opus 5.5 client
        self.context_text = context_text

    def build(self, question: str, qtype: str, recent_transcript: list[str],
              grounding: str = "experience") -> tuple[str, list]:
        recent = "\n".join(recent_transcript[-12:])
        content = [
            cached_text(self.context_text),
            {"type": "text", "text": f"Recent conversation:\n{recent or '(start of interview)'}\n\n"
                                     f"Question type: {qtype}\nGrounding: {grounding}\nQuestion: {question}\n\n"
                                     "Talking points:"},
        ]
        return STYLE_GUIDE, content

    def stream(self, question: str, qtype: str, recent_transcript: list[str], max_tokens: int = 500,
               grounding: str = "experience"):
        system, content = self.build(question, qtype, recent_transcript, grounding)
        yield from self.llm.stream(system, content, max_tokens=max_tokens)
