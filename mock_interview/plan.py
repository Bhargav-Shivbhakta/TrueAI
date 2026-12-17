"""The interview plan: which questions to ask, in what order. Deterministic for a given seed."""

import json
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

from live.detector import guess_grounding

from .models import GROUNDINGS, LEVELS, ROUNDS

DATA_DIR = Path(__file__).resolve().parents[1] / "eval" / "data"
MAX_GENERATED = 2
MINUTES_PER_QUESTION = 3  # 15 minutes -> 5 main questions

# Share of main questions drawn from each grounding, per round type.
MIX = {
    "behavioral": {"experience": 0.55, "hypothetical": 0.35, "views": 0.10},
    "technical": {"knowledge": 0.75, "hypothetical": 0.10, "experience": 0.15},
    "mixed": {"knowledge": 0.40, "experience": 0.30, "hypothetical": 0.20, "views": 0.10},
    "live_coding": {"knowledge": 1.0},
}
_CODING = re.compile(r"\b(write|implement|code|query|function|algorithm|reverse|sort|parse)\b", re.IGNORECASE)


class PlanError(ValueError):
    pass


@dataclass(frozen=True)
class PlannedQuestion:
    text: str
    grounding: str            # how an answer may use facts; the debrief scores STAR for "experience"
    source: str = "bank"      # bank | job_description


@dataclass
class InterviewPlan:
    area: str
    area_title: str
    level: str
    round_type: str
    minutes: int
    seed: int
    questions: list[PlannedQuestion] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"area": self.area, "area_title": self.area_title, "level": self.level,
                "round_type": self.round_type, "minutes": self.minutes, "seed": self.seed,
                "questions": [{"text": q.text, "grounding": q.grounding, "source": q.source}
                              for q in self.questions]}


def area_slugs(data_dir: Path = DATA_DIR) -> list[str]:
    areas = json.loads((data_dir / "job_areas.json").read_text(encoding="utf-8"))
    return [a["slug"] for g in areas["groups"] for a in g["areas"]]


def load_area(slug: str, data_dir: Path = DATA_DIR) -> dict:
    if slug not in area_slugs(data_dir):
        raise PlanError(f"Unknown job area '{slug}'. Pick one from eval/data/job_areas.json.")
    path = data_dir / "questions" / f"{slug}.json"
    if not path.exists():
        raise PlanError(f"No question file for '{slug}' yet ({path.name}).")
    return json.loads(path.read_text(encoding="utf-8"))


def main_question_count(minutes: int) -> int:
    return max(2, min(12, round(minutes / MINUTES_PER_QUESTION)))


def allocate(n: int, weights: dict[str, float]) -> dict[str, int]:
    """Split n questions across groundings by weight (largest remainder; ties go to the heavier weight)."""
    raw = {g: n * w for g, w in weights.items()}
    counts = {g: int(v) for g, v in raw.items()}
    order = sorted(weights, key=lambda g: (raw[g] - counts[g], weights[g]), reverse=True)
    for g in order[: n - sum(counts.values())]:
        counts[g] += 1
    return counts


def _pick(rng: random.Random, pool: list[str], n: int, live_coding: bool) -> list[str]:
    pool = list(pool)
    if live_coding:
        coding = [q for q in pool if _CODING.search(q)]
        rest = [q for q in pool if q not in coding]
        rng.shuffle(coding)
        rng.shuffle(rest)
        return (coding + rest)[:n]
    rng.shuffle(pool)
    return pool[:n]


GENERATE_SYSTEM = (
    "You write interview questions for a practice interview. Use the job description and the candidate's "
    "background to write questions a real interviewer for this job would ask. Rules: each question is one "
    "sentence, plain spoken English, under 30 words; it is legal for a US employer to ask; it does not name "
    "or assume facts that are not in the background. Pick a grounding for each: knowledge (general know-how), "
    "hypothetical (what they would do), views (opinions, goals) or experience (what they actually did).\n"
    'Reply as JSON: {"questions": [{"text": "...", "grounding": "..."}]}'
)


def generate_questions(fast_llm, job_description: str, profile_context: str, level: str, area_title: str,
                       n: int = MAX_GENERATED) -> list[PlannedQuestion]:
    """Up to n extra questions from the job description and the user's profile cards (Haiku 5.5).

    A failure here never blocks the interview: the plan simply uses bank questions instead.
    """
    if n <= 0 or fast_llm is None or not (job_description.strip() or profile_context.strip()):
        return []
    content = [{"type": "text", "text": f"Area: {area_title}\nLevel: {level}\n\n"
                                        f"Job description:\n{job_description.strip() or '(none)'}\n\n"
                                        f"Candidate background:\n{profile_context.strip()[:6000] or '(none)'}\n\n"
                                        f"Write {n} questions."}]
    try:
        out = fast_llm.complete_json(GENERATE_SYSTEM, content, max_tokens=500, retries=0)
    except Exception:
        return []
    result = []
    for item in (out.get("questions") or [])[:n]:
        text = str(item.get("text", "")).strip()
        if not text or len(text.split()) > 40:
            continue
        grounding = item.get("grounding") if item.get("grounding") in GROUNDINGS else "experience"
        if guess_grounding(text) == "experience":
            grounding = "experience"  # same safe direction as the live detector: never loosen a past-tense ask
        result.append(PlannedQuestion(text, grounding, "job_description"))
    return result


def build_plan(area: str, level: str = "mid", round_type: str = "behavioral", minutes: int = 15,
               job_description: str = "", profile_context: str = "", seed: int = 0, fast_llm=None,
               data_dir: Path = DATA_DIR) -> InterviewPlan:
    if level not in LEVELS:
        raise PlanError(f"Level must be one of {', '.join(LEVELS)}.")
    if round_type not in ROUNDS:
        raise PlanError(f"Round type must be one of {', '.join(ROUNDS)}.")
    if minutes < 5:
        raise PlanError("A mock interview needs at least 5 minutes.")
    bank = load_area(area, data_dir)
    rng = random.Random(f"{area}|{level}|{round_type}|{minutes}|{seed}")  # str seeds hash stably
    n = main_question_count(minutes)

    generated = generate_questions(fast_llm, job_description, profile_context, level, bank["title"])
    generated = generated[: max(0, n - 1)]  # always keep at least one bank question
    counts = allocate(n - len(generated), MIX[round_type])

    picked: list[PlannedQuestion] = []
    seen: set[str] = {q.text.lower() for q in generated}
    for grounding, want in counts.items():
        pool = [q for q in bank["questions"].get(grounding, []) if q.lower() not in seen]
        for text in _pick(rng, pool, want, round_type == "live_coding"):
            picked.append(PlannedQuestion(text, grounding))
            seen.add(text.lower())
    # A thin bank section: top up from the other groundings the round allows, then from any.
    for grounding in [*MIX[round_type], *GROUNDINGS]:
        if len(picked) + len(generated) >= n:
            break
        pool = [q for q in bank["questions"].get(grounding, []) if q.lower() not in seen]
        for text in _pick(rng, pool, n - len(picked) - len(generated), False):
            picked.append(PlannedQuestion(text, grounding))
            seen.add(text.lower())

    questions = picked
    rng.shuffle(questions)
    for i, g in enumerate(generated):  # spread generated questions after the opener
        questions.insert(min(1 + 2 * i, len(questions)), g)
    return InterviewPlan(area, bank["title"], level, round_type, minutes, seed, questions)


__all__ = ["InterviewPlan", "PlanError", "PlannedQuestion", "build_plan"]
