"""Grounded live answers from Opus 5.5.

The profile and project cards are sent as one prompt-cached block, so each question pays the
cache-hit rate. The style guide asks for short first-person talking points the candidate says
in their own words, each tagged with the project or experience it comes from.
"""

from copilot_core.llm import cached_text

STYLE_GUIDE = """You help a job candidate during their own interview by showing short talking points
they will say in their own words.

Grounding rules (most important):
- Use ONLY facts from the candidate profile and project cards below. Never invent experience, numbers,
  employers, users or results.
- If the profile has nothing relevant, write first: "Not in your profile:" and then give general points the
  candidate could adapt honestly, clearly marked as general.
- End each point with its source in brackets, e.g. [Project: Cache Service] or [Experience: Acme] or
  [General].

How the points should sound:
- 3 to 6 points, one line each, first person ("I built...", "We chose..."), plain spoken English.
- Short sentences, contractions are fine, no jargon the candidate didn't use themselves.
- Never start with filler like "Great question" or "Certainly", and never mention being an AI.
- Behavioral questions: follow situation, task, action, result, one point each, result last with a real
  number only if the profile has one.
- Coding questions: approach first, then time and space complexity, then edge cases.
- System design: requirements, high-level design, data model, scaling, trade-offs.
Output only the points, nothing before or after."""


class Answerer:
    def __init__(self, llm, context_text: str):
        self.llm = llm                 # Opus 5.5 client
        self.context_text = context_text

    def build(self, question: str, qtype: str, recent_transcript: list[str]) -> tuple[str, list]:
        recent = "\n".join(recent_transcript[-12:])
        content = [
            cached_text(self.context_text),
            {"type": "text", "text": f"Recent conversation:\n{recent or '(start of interview)'}\n\n"
                                     f"Question type: {qtype}\nQuestion: {question}\n\nTalking points:"},
        ]
        return STYLE_GUIDE, content

    def stream(self, question: str, qtype: str, recent_transcript: list[str], max_tokens: int = 500):
        system, content = self.build(question, qtype, recent_transcript)
        yield from self.llm.stream(system, content, max_tokens=max_tokens)
