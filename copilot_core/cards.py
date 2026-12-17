"""Project cards: what the copilot knows about each project, reviewed by the user."""

import datetime as dt
import re

CARD_SCHEMA = """{
  "name": "", "one_liner": "one sentence a candidate would say",
  "problem": "what problem it solves and for whom",
  "stack": {"languages": [], "frameworks": [], "infra": [], "data": []},
  "architecture": "how the parts fit together, in 3-6 sentences",
  "components": [{"name": "", "purpose": "", "key_files": []}],
  "candidate_role": "what the candidate personally did; say 'unknown' if the evidence doesn't show it",
  "candidate_contributions": [{"claim": "", "evidence": "commit or file that shows it"}],
  "hard_problems": [{"problem": "", "solution": "", "evidence": ""}],
  "design_decisions": [{"decision": "", "alternatives": "", "why": ""}],
  "metrics": [{"metric": "", "value": "", "source": "README / code / resume / unknown"}],
  "limitations_and_next_steps": [],
  "likely_questions": [{"question": "", "answer_points": [], "type": "overview|deep-dive|design|debugging|behavioral"}],
  "needs_confirmation": ["specific facts the candidate must confirm or fill in"]
}"""

SYSTEM = (
    "You prepare a candidate for interviews about their own project. Read the repository bundle "
    "and the candidate's resume entry, then write a project card.\n"
    "Rules:\n"
    "1. Ground every claim in the code, README, commits or resume. Put the source in 'evidence'.\n"
    "2. Separate what the CANDIDATE did from what the project does. Use the candidate's commits; "
    "if there are none, mark the role as unknown and add it to needs_confirmation.\n"
    "3. Never invent metrics, users, scale or results. If a number is not in the sources, list it "
    "under needs_confirmation instead.\n"
    "4. Write likely_questions the way a senior interviewer would ask them, with 3-5 short answer "
    "points each, in first person, based only on the evidence.\n"
    f"Use exactly this JSON shape:\n{CARD_SCHEMA}"
)


def card_id(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "project"


def match_resume_project(profile: dict, bundle_name: str) -> dict:
    """Find the resume project that matches this repo, if any."""
    short = bundle_name.split("/")[-1].lower().replace("-", " ").replace("_", " ")
    for p in (profile or {}).get("projects", []):
        n = p.get("name", "").lower()
        if n and (n in short or short in n or any(short in l.lower() for l in p.get("links", []))):
            return p
    return {}


def generate_card(llm, bundle, profile: dict | None = None) -> dict:
    from .llm import cached_text
    resume_entry = match_resume_project(profile, bundle.name)
    content = [
        cached_text(bundle.to_prompt()),
        {"type": "text", "text": "Resume entry for this project (may be empty):\n"
                                 f"{resume_entry or 'none found'}\n\n"
                                 f"Candidate name: {(profile or {}).get('name', 'unknown')}\n"
                                 "Write the project card."},
    ]
    card = llm.complete_json(SYSTEM, content, max_tokens=8000)
    card["id"] = card_id(card.get("name") or bundle.name)
    card["source"] = {"repo": bundle.url or bundle.name, "files_read": len(bundle.files),
                      "files_skipped_for_budget": bundle.skipped_for_budget,
                      "candidate_commits": len(bundle.user_commits)}
    card["created"] = dt.datetime.now().isoformat(timespec="seconds")
    card["confirmed_by_user"] = False
    return card


def render_card(card: dict) -> str:
    """Compact text used inside live-answer prompts."""
    lines = [f"## Project: {card.get('name')}", card.get("one_liner", ""),
             f"Problem: {card.get('problem', '')}",
             f"Stack: {card.get('stack', {})}",
             f"Architecture: {card.get('architecture', '')}",
             f"My role: {card.get('candidate_role', '')}"]
    for c in card.get("candidate_contributions", []):
        lines.append(f"- I {c.get('claim', '')}")
    for h in card.get("hard_problems", []):
        lines.append(f"- Hard problem: {h.get('problem')} -> {h.get('solution')}")
    for d in card.get("design_decisions", []):
        lines.append(f"- Decision: {d.get('decision')} (vs {d.get('alternatives')}) because {d.get('why')}")
    for m in card.get("metrics", []):
        if m.get("source") != "unknown":
            lines.append(f"- Metric: {m.get('metric')} = {m.get('value')}")
    if not card.get("confirmed_by_user"):
        lines.append("(Not yet confirmed by the candidate - prefer facts with evidence.)")
    return "\n".join(l for l in lines if l)
