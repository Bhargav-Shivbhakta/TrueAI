"""The debrief: per-answer metrics (computed in code), plain-language feedback and a stronger answer.

Numbers never come from a model. One Opus 5.5 call (profile cards in a prompt-cached block) writes the
feedback and the stronger version of each answer, built ONLY from the user's profile and cards under the
same tense rule the live engine uses. If that call fails, the debrief still ships with rule-based feedback.
"""

import json
import re
from dataclasses import asdict, dataclass, field

from copilot_core.llm import cached_text
from live.answerer import STYLE_GUIDE

from .analysis import AnswerMetrics, analyse_answer, rule_feedback
from .interviewer import SessionResult
from .models import Answer
from .pricing import worst_case_llm_usd
from .sources import flag_unsupported_lines

DEBRIEF_MAX_TOKENS = 4000  # about 7 answers of feedback and 3-6 lines each, with room to spare
DEBRIEF_MIN_TOKENS = 1200  # below this the reply would be cut off mid-JSON: use the rule feedback instead


def tense_rule() -> str:
    """The tense rule exactly as the live engine states it (live/answerer.py), so the two never drift apart."""
    m = re.search(r"The tense rule.*?(?=\n\n)", STYLE_GUIDE, re.DOTALL)
    if not m:  # live/answerer.py was reworded: fail loudly in tests rather than debrief without the rule
        raise RuntimeError("Could not find the tense rule in live/answerer.py")
    return m.group(0)


DEBRIEF_SYSTEM = f"""You review a practice job interview for the candidate. For each answer you write short
plain-language feedback and a stronger version of the answer the candidate could really give.

{tense_rule()}

Rules for the stronger answer:
- Build it ONLY from the candidate profile and project cards in the cached context. The candidate's own
  transcript is NOT evidence: if they claimed something the profile does not show, do not repeat it.
- 3 to 6 points, one line each, first person, plain spoken English, short sentences.
- knowledge questions: answer from expertise and tag [General knowledge]. hypothetical: "I would" form tagged
  [Approach]. views: a short draft starting "Make this yours:". experience: profile facts only, each tagged with
  its source; if the profile has nothing that fits, start with "Not in your profile:" and give one honest line.
- Experience answers follow situation, task, action, result, one point each, with a number only if the profile has one.

Rules for the feedback:
- 2 to 4 short sentences in plain language. Say what worked, then the one or two changes that matter most.
- The metrics you are given were computed in code. Quote them; never recompute or contradict them.
- No filler praise, no mention of being an AI.

Reply as JSON:
{{"overall": "2-3 sentences",
  "answers": [{{"index": 0, "feedback": "...", "stronger_answer": "..."}}]}}"""


@dataclass
class AnswerDebrief:
    index: int
    question: str
    grounding: str
    answer: str
    followups: list[dict]
    metrics: dict
    feedback: list[str]
    stronger_answer: str | None = None
    unsourced: list[str] = field(default_factory=list)   # lines of the stronger answer the profile does not back


@dataclass
class Debrief:
    overall: str
    summary: dict
    answers: list[AnswerDebrief]
    transcript: list[dict]
    feedback_source: str          # "model" or "rules"
    ended_reason: str
    elapsed_s: float
    plan: dict
    cost: dict

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False)


def _group(result: SessionResult) -> list[tuple[int, list[Answer]]]:
    by_q: dict[int, list[Answer]] = {}
    for a in result.answers:
        by_q.setdefault(a.question_index, []).append(a)
    return sorted(by_q.items())


def compute_metrics(result: SessionResult) -> list[AnswerDebrief]:
    out = []
    for qi, answers in _group(result):
        q = result.plan.questions[qi]
        text = " ".join(a.text for a in answers if a.text).strip()
        spoken = sum(a.spoken_s for a in answers)
        m: AnswerMetrics = analyse_answer(q.text, q.grounding, text, spoken)
        followups = [{"prompt": a.prompt, "answer": a.text} for a in answers if a.is_followup]
        main = next((a.text for a in answers if not a.is_followup), "")
        out.append(AnswerDebrief(qi, q.text, q.grounding, main, followups, m.to_dict(), rule_feedback(m, q.grounding)))
    return out


def summarise(items: list[AnswerDebrief]) -> dict:
    answered = [i for i in items if i.metrics["words"]]
    if not answered:
        return {"questions_answered": 0}
    mins = sum(i.metrics["spoken_s"] for i in answered) / 60
    paced = [i for i in answered if i.metrics["wpm"]]  # answers long enough to measure a pace
    paced_mins = sum(i.metrics["spoken_s"] for i in paced) / 60
    return {
        "questions_answered": len(answered),
        "total_words": sum(i.metrics["words"] for i in answered),
        "spoken_minutes": round(mins, 1),
        "avg_wpm": round(sum(i.metrics["words"] for i in paced) / paced_mins, 1) if paced_mins else None,
        "fillers_per_min": round(sum(i.metrics["fillers"] for i in answered) / mins, 1) if mins else None,
        "avg_structure": round(sum(i.metrics["structure"] for i in answered) / len(answered), 2),
        "avg_specificity": round(sum(i.metrics["specificity"] for i in answered) / len(answered), 2),
    }


def stronger_answer_prompt(items: list[AnswerDebrief], profile_context: str) -> tuple[str, list]:
    """The one Opus call: profile context cached, this session's answers and metrics after it."""
    blocks = []
    for i in items:
        followups = "".join(f"\n  follow-up asked: {f['prompt']}\n  candidate said: {f['answer']}" for f in i.followups)
        blocks.append(f"[{i.index}] ({i.grounding}) Question: {i.question}\n  Candidate said: {i.answer or '(nothing)'}"
                      f"{followups}\n  Metrics: {json.dumps(i.metrics)}")
    content = [cached_text(profile_context or "# Candidate profile\n(empty: the candidate has no profile yet)"),
               {"type": "text", "text": "Practice interview answers to review:\n\n" + "\n\n".join(blocks)}]
    return DEBRIEF_SYSTEM, content


def _apply_model(items: list[AnswerDebrief], out: dict, profile_context: str) -> str:
    by_index = {a.get("index"): a for a in out.get("answers", []) if isinstance(a, dict)}
    for i in items:
        a = by_index.get(i.index)
        if not a:
            continue
        if isinstance(a.get("feedback"), str) and a["feedback"].strip():
            i.feedback = [a["feedback"].strip()]
        stronger = a.get("stronger_answer")
        if isinstance(stronger, str) and stronger.strip():
            i.stronger_answer = stronger.strip()
            i.unsourced = flag_unsupported_lines(i.stronger_answer, profile_context)
    return str(out.get("overall") or "").strip()


def _rule_overall(summary: dict) -> str:
    if not summary.get("questions_answered"):
        return "No answers were captured, so there is nothing to review yet."
    n = summary["questions_answered"]
    return (f"You answered {n} {'question' if n == 1 else 'questions'} at about {summary['avg_wpm'] or 0:.0f} "
            f"words a minute with {summary['fillers_per_min'] or 0:.1f} filler words a minute.")


def debrief_max_tokens(model: str, system: str, content: list, headroom_usd: float | None) -> int:
    """Largest output budget whose worst-case bill fits in what is left under the cap (0: do not call)."""
    if headroom_usd is None:
        return DEBRIEF_MAX_TOKENS
    chars = len(system) + sum(len(b.get("text", "")) for b in content)
    read = worst_case_llm_usd(model, chars, 0)
    per_token = worst_case_llm_usd(model, chars, 1_000) / 1_000 - read / 1_000
    n = min(DEBRIEF_MAX_TOKENS, int((headroom_usd - read) / per_token)) if per_token > 0 else DEBRIEF_MAX_TOKENS
    return n if n >= DEBRIEF_MIN_TOKENS else 0


def build_debrief(result: SessionResult, profile_context: str, top_llm, meter=None) -> Debrief:
    items = compute_metrics(result)
    summary = summarise(items)
    overall, source = "", "rules"
    if top_llm is not None and any(i.metrics["words"] for i in items):
        system, content = stronger_answer_prompt(items, profile_context)
        max_tokens = debrief_max_tokens(getattr(top_llm, "model", ""), system, content,
                                        meter.headroom_usd() if meter is not None else None)
        try:
            if not max_tokens:
                raise RuntimeError("cost cap: no room left for the model debrief")
            reply = top_llm.complete_json(system, content, max_tokens=max_tokens, retries=0)
            overall = _apply_model(items, reply, profile_context)
            source = "model"
        except Exception:
            source = "rules"  # keep the code-computed metrics and rule feedback: the debrief still ships
        finally:
            if meter is not None:
                meter.sync_llm(top_llm)
    return Debrief(
        overall=overall or _rule_overall(summary), summary=summary, answers=items,
        transcript=[asdict(t) for t in result.turns], feedback_source=source,
        ended_reason=result.ended_reason, elapsed_s=result.elapsed_s, plan=result.plan.to_dict(),
        cost=meter.to_dict() if meter is not None else result.cost)


def format_debrief(d: Debrief) -> str:
    lines = [f"Debrief ({d.ended_reason}, {d.elapsed_s:.0f}s, feedback from {d.feedback_source})", d.overall, ""]
    for a in d.answers:
        m = a.metrics
        lines += [f"Q{a.index + 1} [{a.grounding}] {a.question}",
                  f"  words {m['words']} | {m['spoken_s']}s | wpm {m['wpm']} ({m['pace']}) | fillers {m['fillers']} "
                  f"| structure {m['structure']} | specificity {m['specificity']}",
                  *[f"  - {f}" for f in a.feedback]]
        if a.stronger_answer:
            flagged = set(a.unsourced)
            lines += ["  Stronger answer:", *[f"    {ln}" + ("   <- not in your profile: check it" if
                                                         ln.strip(" -*\t") in flagged else "")
                                          for ln in a.stronger_answer.splitlines()]]
        if a.unsourced:
            lines.append(f"  WARNING: {len(a.unsourced)} line(s) above are not backed by your profile. "
                         "Do not say them as fact.")
        lines.append("")
    return "\n".join(lines).rstrip()
